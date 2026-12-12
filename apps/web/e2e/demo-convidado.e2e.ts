/**
 * TA-06 (web 5.81.0): teste de ponta a ponta da demonstração do convidado.
 *
 * O que o recrutador faz, do começo ao fim, com o Firebase e a API de mentira:
 *   entra com o código do passe → vê a estação → liga a válvula por 30 s → a confirmação da
 *   estação chega → desliga → confirmado. Roda no computador e no celular (playwright.config.ts).
 * Também confere: código recusado, Configurações do convidado só leitura e sem o nome do local,
 * o aviso do servidor ao ajustar o display depressa demais (WEB-59) e que nenhum pedido saiu
 * para um endereço real.
 *
 * web 5.81.3 (auditoria externa de 12/12): E2E-FAKE-SNAP-01 (a confirmação tem de chegar pelo
 * ouvinte em tempo real, sem a consulta de reserva; nenhum erro dentro do Firebase falso) e
 * WEB-NOW-UNCERT-01 (sem resposta da estação, o topo do Monitor nunca diz "Tudo certo").
 */
import { expect, test, type BrowserContext, type Page } from '@playwright/test';
import { DEVICE, FAKE_API, buildStore, telemetry } from './fixtures';

type Role = 'public' | 'owner' | 'guest';
type Sent = { action: string; duration: number; command_id: string; [k: string]: unknown };

interface Station {
  valveOpen: boolean;
  seq: number;
  commands: Sent[];
  claims: number;
  /** pedidos que tentaram sair para fora do localhost e da API de mentira */
  external: string[];
  /** resposta do POST /command (padrão: aceito) */
  commandReply: (body: Sent) => { status: number; body: Record<string, unknown> };
  /** web 5.81.3: a leitura da AWS não muda (só o documento do comando pode confirmar). */
  telemetryFrozen: boolean;
}

const json = (status: number, body: unknown) => ({
  status,
  contentType: 'application/json',
  headers: { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*' },
  body: JSON.stringify(body),
});

async function setup(context: BrowserContext, role: Role): Promise<Station> {
  const st: Station = {
    valveOpen: false,
    seq: 1000,
    commands: [],
    claims: 0,
    external: [],
    commandReply: (b) => ({ status: 200, body: { ok: true, command_id: b.command_id, message: 'Comando enviado.' } }),
    telemetryFrozen: false,
  };

  await context.addInitScript(
    ([store, role, dev]) => {
      (window as unknown as { __E2E__: unknown }).__E2E__ = { store, role, deviceId: dev };
      try {
        localStorage.setItem('agrosmart_v5_selected_device_id', dev as string);
        localStorage.setItem('agrosmart.theme', 'dark');
      } catch {
        /* sem armazenamento */
      }
    },
    [buildStore(), role, DEVICE] as const,
  );

  // Tudo que não é o próprio site nem a API de mentira é bloqueado e anotado.
  await context.route(/^https?:\/\//, (route) => {
    const url = route.request().url();
    if (url.startsWith('http://localhost:5199')) return route.continue();
    if (url.startsWith(FAKE_API)) return route.fallback();
    // Previsão do tempo (serviço público de terceiros): responde "indisponível" sem sair da máquina.
    if (url.startsWith('https://api.open-meteo.com/')) return route.fulfill(json(503, { reason: 'teste' }));
    st.external.push(url);
    return route.abort();
  });

  await context.route(`${FAKE_API}/**`, async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (req.method() === 'OPTIONS') return route.fulfill(json(204, {}));
    if (url.pathname.endsWith('/telemetry')) {
      return route.fulfill(json(200, st.telemetryFrozen ? telemetry(req.url(), false, 1000) : telemetry(req.url(), st.valveOpen, st.seq)));
    }
    if (url.pathname.endsWith('/demo/claim')) {
      st.claims += 1;
      const body = req.postDataJSON() as { demo_pass_token?: string };
      if (body.demo_pass_token !== 'AGRO-TEST-ABCD') {
        return route.fulfill(json(403, { message: 'Código de convite inválido, expirado ou já utilizado.' }));
      }
      return route.fulfill(json(200, { custom_token: 'token-de-exemplo', demo_session_id: 'sessao-e2e' }));
    }
    if (url.pathname.endsWith('/command')) {
      const body = req.postDataJSON() as Sent;
      st.commands.push(body);
      const reply = st.commandReply(body);
      return route.fulfill(json(reply.status, reply.body));
    }
    return route.fulfill(json(404, { message: 'Rota desconhecida no teste.' }));
  });
  return st;
}

/** A estação confirma o comando: grava o ACK e o estado, como a AckToFirestore faria. */
async function stationAcks(page: Page, st: Station, cmd: Sent) {
  const on = cmd.action === 'on';
  st.valveOpen = on;
  st.seq += 1;
  await page.evaluate(
    ([dev, cmd, on]) => {
      const e2e = (window as unknown as { __E2E__: { write: (p: string, d: unknown, m?: boolean) => void } }).__E2E__;
      const now = new Date().toISOString();
      e2e.write(`devices/${dev}/commands/${cmd.command_id}`, {
        command_id: cmd.command_id, device_id: dev, requested_action: cmd.action, action: cmd.action,
        status: on ? 'started' : 'done', last_status: on ? 'started' : 'done', result: 'success',
        duration: cmd.duration, last_status_at: { __ts: now }, ack_protocol: 2,
      });
      const state = { valve_open: on, last_command: on ? 'ON' : 'OFF', updated_at: { __ts: now } };
      e2e.write(`devices/${dev}`, { state }, true);
      e2e.write(`devices/${dev}/demo_view/current`, { state }, true);
    },
    [DEVICE, cmd, on] as const,
  );
}

/** web 5.81.3: erros dentro do Firebase falso (antes sumiam no console). */
async function fakeErrors(page: Page): Promise<string[]> {
  return page.evaluate(() => (window as unknown as { __E2E__: { fakeErrors?: string[] } }).__E2E__.fakeErrors ?? []);
}

/** web 5.81.3: quantas vezes o site leu o documento direto do "servidor" (consulta de reserva). */
async function serverReads(page: Page, path: string): Promise<number> {
  return page.evaluate((p) => (window as unknown as { __E2E__: { serverReads?: Record<string, number> } }).__E2E__.serverReads?.[p] ?? 0, path);
}

async function skipTour(page: Page) {
  const skip = page.getByRole('button', { name: 'Pular', exact: true });
  try {
    await skip.waitFor({ state: 'visible', timeout: 4_000 });
    await skip.click();
  } catch {
    /* tour não apareceu (já visto ou desligado) */
  }
}

async function waitForCommand(st: Station, action: string): Promise<Sent> {
  await expect.poll(() => st.commands.filter((c) => c.action === action).length).toBeGreaterThan(0);
  return st.commands.filter((c) => c.action === action).at(-1) as Sent;
}

test('convidado entra com o passe, liga e desliga a válvula com confirmação', async ({ page, context }) => {
  const st = await setup(context, 'public');
  await page.goto('/');

  await page.getByRole('button', { name: 'Convidado', exact: true }).click();
  await page.locator('#login-invite').fill('AGRO-TEST-ABCD');
  await page.getByRole('button', { name: 'Validar código e entrar' }).click();
  await expect.poll(() => st.claims).toBe(1);

  await skipTour(page);
  await expect(page.getByTestId('valve-pill')).toHaveText(/Válvula desligada/);

  // Liga por 30 s (atalho), dentro do limite do convidado.
  await page.getByRole('group', { name: 'Tempo desta rega' }).getByRole('button', { name: '30 s' }).click();
  await page.getByRole('button', { name: /^Iniciar irrigação/ }).click();
  const on = await waitForCommand(st, 'on');
  expect(on.duration).toBe(30);
  expect(on.device_id).toBe(DEVICE);
  expect(on.command_id).toMatch(/^app-/);

  await stationAcks(page, st, on);
  await expect(page.getByTestId('valve-pill')).toHaveText(/Irrigando/);
  await expect(page.getByRole('status').filter({ hasText: /Rega confirmada pela estação às \d{2}:\d{2}/ })).toBeVisible();

  // Desliga e a estação confirma.
  await page.getByRole('button', { name: 'Parar irrigação' }).click();
  const off = await waitForCommand(st, 'off');
  expect(off.duration).toBe(0);
  await stationAcks(page, st, off);
  await expect(page.getByTestId('valve-pill')).toHaveText(/Válvula desligada/);

  expect(await fakeErrors(page), 'nenhum erro dentro do Firebase falso').toEqual([]);
  expect(st.external, 'nenhum pedido pode sair para um endereço real').toEqual([]);
});

test('E2E-FAKE-SNAP-01: a confirmação chega pelo ouvinte em tempo real, sem a consulta de reserva', async ({ page, context }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (e) => pageErrors.push(e.message));
  const st = await setup(context, 'owner');
  st.telemetryFrozen = true; // a leitura da AWS não confirma nada: só o documento do comando
  await page.goto('/monitor');
  await skipTour(page);
  await expect(page.getByTestId('valve-pill')).toHaveText(/Válvula desligada/);

  await page.getByRole('group', { name: 'Tempo desta rega' }).getByRole('button', { name: '30 s' }).click();
  await page.getByRole('button', { name: /^Iniciar irrigação/ }).click();
  const on = await waitForCommand(st, 'on');
  await stationAcks(page, st, on);
  // A consulta direta só começa 5 s depois (ACK_SERVER_CHECK_FIRST_MS): em 3 s, só o ouvinte confirma.
  // (O selo "Irrigando" não serve de prova: ele também muda pelo documento da estação.)
  await expect(page.getByRole('status').filter({ hasText: /Rega confirmada pela estação às \d{2}:\d{2}/ })).toBeVisible({ timeout: 3_000 });
  expect(await serverReads(page, `devices/${DEVICE}/commands/${on.command_id}`), 'confirmado sem a consulta de reserva').toBe(0);

  expect(await fakeErrors(page)).toEqual([]);
  expect(pageErrors).toEqual([]);
  expect(st.external).toEqual([]);
});

test('WEB-NOW-UNCERT-01: sem resposta da estação, o topo do Monitor fica em dúvida junto com o card', async ({ page, context }) => {
  test.setTimeout(75_000);
  const st = await setup(context, 'owner');
  st.telemetryFrozen = true;
  await page.goto('/monitor');
  await skipTour(page);
  const top = page.getByTestId('station-now-card');
  await expect(top).toContainText('Tudo certo');

  await page.getByRole('group', { name: 'Tempo desta rega' }).getByRole('button', { name: '30 s' }).click();
  await page.getByRole('button', { name: /^Iniciar irrigação/ }).click();
  const on = await waitForCommand(st, 'on');

  // Durante a espera: o topo diz que aguarda a estação.
  await expect(top).toContainText('Aguardando a estação');
  await expect(top).not.toContainText('Tudo certo');

  // Prazo de 20 s sem resposta: card e topo em dúvida, com o atalho para a parada.
  await expect(page.getByTestId('valve-pill')).toHaveText(/Estado não confirmado/, { timeout: 30_000 });
  await expect(top).toContainText('Estado da válvula não confirmado');
  await expect(top).not.toContainText('Tudo certo');
  await expect(page.getByTestId('station-now-stop-link')).toBeVisible();

  // A confirmação real chega depois do prazo (estação reconectou): a tela inteira volta ao normal.
  await stationAcks(page, st, on);
  await expect(page.getByTestId('valve-pill')).toHaveText(/Irrigando/, { timeout: 5_000 });
  await expect(top).toContainText('Regando agora');
  await expect(page.getByTestId('station-now-stop-link')).toHaveCount(0);

  expect(await fakeErrors(page)).toEqual([]);
  expect(st.external).toEqual([]);
});

test('código do passe recusado mostra o aviso e não entra', async ({ page, context }) => {
  const st = await setup(context, 'public');
  await page.goto('/');
  await page.getByRole('button', { name: 'Convidado', exact: true }).click();
  await page.locator('#login-invite').fill('AGRO-ERRA-DXXX');
  await page.getByRole('button', { name: 'Validar código e entrar' }).click();
  await expect(page.getByText('Código de convite inválido, expirado ou já utilizado.')).toBeVisible();
  await expect(page.locator('#login-invite')).toBeVisible();
  expect(st.commands).toEqual([]);
  expect(st.external).toEqual([]);
});

test('Configurações do convidado: só leitura e sem o nome do local', async ({ page, context }) => {
  const st = await setup(context, 'guest');
  await page.goto('/settings');
  await skipTour(page);
  await expect(page.getByRole('heading', { name: /Configurações/ }).first()).toBeVisible();
  await expect(page.getByRole('tablist')).toHaveCount(0);
  await expect(page.getByText('Sítio Exemplo')).toHaveCount(0);
  await expect(page.locator('input:not([type="hidden"]):not([disabled])')).toHaveCount(0);
  expect(st.external).toEqual([]);
});

test('WEB-59: display ajustado depressa demais mostra a frase do servidor', async ({ page, context }) => {
  const msg = 'Muitos ajustes do display em pouco tempo. Tente de novo em 1 minuto.';
  const st = await setup(context, 'owner');
  st.commandReply = (b) =>
    b.action === 'config'
      ? { status: 429, body: { message: msg, error: 'rate_limited', retry_after_sec: 60 } }
      : { status: 200, body: { ok: true, command_id: b.command_id } };
  await page.goto('/settings?aba=estacao');
  const card = page.getByTestId('local-controls-card');
  await card.scrollIntoViewIfNeeded();
  await card.getByRole('button', { name: /^(Acender|Apagar)/ }).first().click();
  await waitForCommand(st, 'config');
  await expect(page.getByText(msg)).toBeVisible();
  expect(st.external).toEqual([]);
});
