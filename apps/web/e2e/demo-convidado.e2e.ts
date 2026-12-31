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
 *
 * web 5.83.0 (revisão de UX): UX-32 (sino: marcar como lidas, dispensar, limpar, trazer de volta e
 * clicar para ir ao problema), UX-31 (menu lateral recolhível, só no computador) e UX-33 (a página
 * Sobre avisa que os infográficos são clicáveis).
 *
 * web 5.85.0 (WEB-WATER-01/03): card "Água" no Monitor (titular e convidado, sem gravar nada) e os
 * litros na linha da rega em Logs.
 *
 * web 5.87.0 (auditoria do front de 21/12, TA-59): WEB-NAV-ACK-01 (sair do Monitor durante a espera e
 * voltar com a rega confirmada, 1 comando só), WEB-ERR-STATUS-01 (sessão vencida não culpa a estação) e
 * WEB-NULL-ZERO-01 (leitura sem a umidade do solo mostra "Sem leitura", nunca 0 %).
 *
 * web 5.91.0: WEB-BAT-01, WEB-PWR-TXT-01 e WEB-WDX-01 (estação na bateria com o firmware 5.36.0: o Monitor
 * avisa, a recusa aparece em português e o card não estoura no celular).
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
  /** web 5.82.1 (WEB-STALE-FOCUS-01): relógio da estação de mentira (s) e atraso da resposta da API (ms). */
  stationNowS: () => number;
  telemetryDelayMs: number;
  telemetryGets: number;
  /** web 5.87.0: código HTTP do GET /telemetry (padrão 200) e ajuste da leitura mais nova antes de responder. */
  telemetryStatus: number;
  telemetryPatch: ((sensors: Record<string, unknown>, sys: Record<string, unknown>) => void) | null;
}

const json = (status: number, body: unknown) => ({
  status,
  contentType: 'application/json',
  headers: { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*' },
  body: JSON.stringify(body),
});

/** web 5.83.0: `mutate` ajusta os dados de exemplo antes de a página abrir (ex.: estação offline). */
async function setup(context: BrowserContext, role: Role, mutate?: (store: ReturnType<typeof buildStore>) => void): Promise<Station> {
  const st: Station = {
    valveOpen: false,
    seq: 1000,
    commands: [],
    claims: 0,
    external: [],
    commandReply: (b) => ({ status: 200, body: { ok: true, command_id: b.command_id, message: 'Comando enviado.' } }),
    telemetryFrozen: false,
    stationNowS: () => Math.floor(Date.now() / 1000),
    telemetryDelayMs: 0,
    telemetryGets: 0,
    telemetryStatus: 200,
    telemetryPatch: null,
  };

  const store = buildStore();
  mutate?.(store);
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
    [store, role, DEVICE] as const,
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
      st.telemetryGets += 1;
      const nowS = st.stationNowS();
      if (st.telemetryDelayMs > 0) await new Promise((r) => setTimeout(r, st.telemetryDelayMs));
      if (st.telemetryStatus !== 200) return route.fulfill(json(st.telemetryStatus, { message: 'Recusado no teste.' }));
      const reply = st.telemetryFrozen ? telemetry(req.url(), false, 1000, nowS) : telemetry(req.url(), st.valveOpen, st.seq, nowS);
      if (st.telemetryPatch) for (const item of reply.data) st.telemetryPatch(item.sensors, item.sys);
      return route.fulfill(json(200, reply));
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

/**
 * web 5.87.0: troca de tela pelo menu do próprio site, sem recarregar a página (menu lateral no
 * computador, barra de baixo no celular; o menu que não vale para o tamanho fica fora da árvore).
 */
async function goByMenu(page: Page, name: RegExp) {
  await page.getByRole('link', { name }).first().click();
}

test('WEB-NAV-ACK-01: sair do Monitor durante a espera e voltar mostra a rega confirmada, com 1 comando só', async ({ page, context }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (e) => pageErrors.push(e.message));
  const st = await setup(context, 'owner');
  st.telemetryFrozen = true; // só o documento do comando pode confirmar
  await page.goto('/monitor');
  await skipTour(page);
  await expect(page.getByTestId('valve-pill')).toHaveText(/Válvula desligada/);

  await page.getByRole('group', { name: 'Tempo desta rega' }).getByRole('button', { name: '30 s' }).click();
  await page.getByRole('button', { name: /^Iniciar irrigação/ }).click();
  const on = await waitForCommand(st, 'on');
  await expect(page.getByTestId('station-now-card')).toContainText('Aguardando a estação');

  // A pessoa vai para Gráficos antes de a estação responder; a estação confirma com ela lá.
  await goByMenu(page, /Gráficos/);
  await expect(page).toHaveURL(/\/(analytics|graficos|charts)/);
  await stationAcks(page, st, on);

  // De volta ao Monitor: nada de "Estado não confirmado" preso na tela.
  await goByMenu(page, /^Monitor/);
  await expect(page.getByTestId('valve-pill')).toHaveText(/Irrigando/, { timeout: 8_000 });
  const top = page.getByTestId('station-now-card');
  await expect(top).toContainText('Regando agora');
  await expect(top).not.toContainText('não confirmado');
  await expect(page.getByTestId('station-now-stop-link')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Parar irrigação' })).toBeEnabled();

  expect(st.commands.filter((c) => c.action === 'on'), 'o pedido de ligar saiu uma vez só').toHaveLength(1);
  expect(st.commands, 'nenhuma parada automática').toHaveLength(1);
  expect(await fakeErrors(page)).toEqual([]);
  expect(pageErrors).toEqual([]);
  expect(st.external).toEqual([]);
});

test('WEB-NAV-ACK-01: se a estação não respondeu, voltar ao Monitor mantém a dúvida e a parada de segurança', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  st.telemetryFrozen = true;
  await page.goto('/monitor');
  await skipTour(page);
  await page.getByRole('group', { name: 'Tempo desta rega' }).getByRole('button', { name: '30 s' }).click();
  await page.getByRole('button', { name: /^Iniciar irrigação/ }).click();
  await waitForCommand(st, 'on');

  await goByMenu(page, /Gráficos/);
  await goByMenu(page, /^Monitor/);

  await expect(page.getByTestId('valve-pill')).toHaveText(/Estado não confirmado/);
  await expect(page.getByTestId('station-now-card')).toContainText('Estado da válvula não confirmado');
  await expect(page.getByTestId('station-now-stop-link')).toBeVisible();
  expect(st.commands, 'voltar à tela nunca reenvia o comando').toHaveLength(1);
  expect(st.external).toEqual([]);
});

test('WEB-ERR-STATUS-01: sessão vencida ao buscar as leituras diz a causa e não culpa a estação', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  st.telemetryStatus = 401;
  await page.goto('/monitor');
  await skipTour(page);

  const banner = page.getByTestId('telemetry-fetch-error');
  await expect(banner).toBeVisible({ timeout: 20_000 });
  await expect(banner).toHaveAttribute('data-kind', 'session');
  await expect(banner).toContainText('Sua sessão venceu');
  await expect(banner.getByRole('button', { name: 'Entrar de novo' })).toBeVisible();

  const top = page.getByTestId('station-now-card');
  await expect(top).toContainText('Sessão vencida');
  await expect(top).not.toContainText(/Leitura atrasada|Tudo certo/);
  expect(st.external).toEqual([]);
});

test('WEB-NULL-ZERO-01: leitura sem a umidade do solo mostra "Sem leitura", nunca 0 %', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  st.telemetryPatch = (sensors) => {
    delete sensors.soil_moisture;
  };
  await page.goto('/monitor');
  await skipTour(page);

  const top = page.getByTestId('station-now-card');
  await expect(top).toContainText('Solo sem leitura');
  await expect(top).not.toContainText('Tudo certo');
  await expect(top).not.toContainText(/\b0\s?%/);
  await expect(top).not.toContainText('abaixo da meta');
  expect(st.external).toEqual([]);
});

test('WEB-BAT-01: na bateria o Monitor avisa que a válvula não abre, e a recusa da estação aparece em português', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  st.telemetryPatch = (_sensors, sys) => {
    Object.assign(sys, {
      fw: '5.36.0', pwr_armed: 1, mains_v: 0.03, pwr_src: 'battery', battery_present: true, battery_v: 3.81, battery_pct: 56,
      wdx: 'ok', wdx_n: 2,
    });
  };
  await page.goto('/monitor');
  await skipTour(page);

  await expect(page.getByTestId('station-now-card')).toContainText('Estação na bateria');
  await expect(page.getByTestId('health-tiles')).toContainText('cerca de 56% (3,81 V)');
  await page.getByTestId('health-toggle').click();
  await expect(page.getByTestId('health-power')).toContainText('Energia: na bateria');
  await expect(page.getByTestId('health-supervisor')).toContainText('Já reiniciou a estação 2 vezes');
  const valve = page.locator('#controle-irrigacao');
  await expect(valve.getByRole('status')).toContainText('Estação na bateria');
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);

  expect(await seriousAxeProblems(page, '/monitor (na bateria)')).toEqual([]);

  // o botão continua livre (a leitura pode ser velha); quem recusa é a estação
  await valve.getByRole('button', { name: /Iniciar irrigação/ }).click();
  const cmd = await waitForCommand(st, 'on');
  await page.evaluate(
    ([dev, id]) => {
      const e2e = (window as unknown as { __E2E__: { write: (p: string, d: unknown, m?: boolean) => void } }).__E2E__;
      e2e.write(`devices/${dev}/commands/${id}`, {
        command_id: id, device_id: dev, requested_action: 'on', action: 'on', status: 'failed', last_status: 'failed',
        result: 'failed', reason: 'mains_power_lost', error: 'valve_failed_to_start',
        last_status_at: { __ts: new Date().toISOString() }, ack_protocol: 2,
      });
    },
    [DEVICE, cmd.command_id] as const,
  );
  await expect(valve.getByRole('status')).toContainText('A estação está sem tomada, na bateria');
  await expect(valve.getByRole('button', { name: /Iniciar irrigação/ })).toBeVisible();
  expect(st.external).toEqual([]);
});

/** web 5.82.1 (WEB-STALE-FOCUS-01): simula a aba indo para o segundo plano e voltando. */
async function setTabHidden(page: Page, hidden: boolean) {
  await page.evaluate((h) => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (h ? 'hidden' : 'visible') });
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => h });
    // como o navegador: o evento sobe do document até a window (é lá que o TanStack escuta)
    document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
  }, hidden);
}

/** Anota todo título que o topo "Agora na estação" e o selo da coleta mostrarem (mesmo por um instante). */
async function recordTopTexts(page: Page) {
  await page.evaluate(() => {
    const w = window as unknown as { __seenTop: string[] };
    w.__seenTop = [];
    const grab = () => {
      const t = document.querySelector('[data-testid="station-now-card"] h2, [data-testid="station-now-card"] #station-now-title');
      const badge = document.querySelector('[data-testid="telemetry-freshness-badge"]');
      const line = `${t?.textContent ?? ''} | ${badge?.textContent ?? ''}`;
      if (w.__seenTop.at(-1) !== line) w.__seenTop.push(line);
    };
    grab();
    new MutationObserver(grab).observe(document.body, { subtree: true, childList: true, characterData: true });
  });
}

const BAD_TOP = /Sem leituras recentes|Leitura atrasada|Amostra antiga|Na janela/;

test('WEB-STALE-FOCUS-01: voltar à aba depois de 10 min não mostra "sem leitura recente" com a estação no ar', async ({ page, context }) => {
  test.setTimeout(90_000);
  const st = await setup(context, 'owner');
  let skewS = 0; // o relógio da estação de mentira anda junto com o do navegador
  st.stationNowS = () => Math.floor(Date.now() / 1000) + skewS;
  await page.clock.install();
  await page.goto('/monitor');
  await skipTour(page);
  const top = page.getByTestId('station-now-card');
  await expect(top).toContainText('Tudo certo');
  await recordTopTexts(page);

  // A pessoa vai para outro aplicativo por 10 min; a estação continua mandando leituras.
  await setTabHidden(page, true);
  skewS += 600;
  await page.clock.fastForward('10:00');
  // Enquanto isso o Firestore avisa algo da estação (presença), e a tela redesenha com o cache antigo.
  await page.evaluate((dev) => {
    const e2e = (window as unknown as { __E2E__: { write: (p: string, d: unknown, m?: boolean) => void } }).__E2E__;
    e2e.write(`devices/${dev}`, { connection: { online: true, updated_at: { __ts: new Date().toISOString() } } }, true);
  }, DEVICE);
  // Celular com rede lenta: a leitura nova demora 1,5 s para chegar.
  st.telemetryDelayMs = 1_500;
  const getsBefore = st.telemetryGets;

  const back = Date.now();
  await setTabHidden(page, false);
  await expect.poll(() => st.telemetryGets, { timeout: 40_000 }).toBeGreaterThan(getsBefore);
  const waitedMs = Date.now() - back;
  await expect(top).toContainText('Tudo certo', { timeout: 10_000 });
  // Em nenhum instante o topo disse que a leitura era antiga...
  const seen = await page.evaluate(() => (window as unknown as { __seenTop: string[] }).__seenTop);
  expect(seen.filter((l) => BAD_TOP.test(l)), `textos vistos: ${seen.join(' || ')}`).toEqual([]);
  // ...e a leitura foi conferida logo ao voltar (sem esperar a próxima rodada de 30 s).
  expect(waitedMs, 'conferência ao voltar para a aba').toBeLessThan(5_000);
  expect(await fakeErrors(page)).toEqual([]);
  expect(st.external).toEqual([]);
});

test('WEB-STALE-FOCUS-01: se a estação parou enquanto a aba estava fora, o alerta aparece ao voltar', async ({ page, context }) => {
  test.setTimeout(90_000);
  const st = await setup(context, 'owner');
  let skewS = 0;
  let stoppedAtS: number | null = null; // a estação para de mandar leituras
  st.stationNowS = () => stoppedAtS ?? Math.floor(Date.now() / 1000) + skewS;
  await page.clock.install();
  await page.goto('/monitor');
  await skipTour(page);
  const top = page.getByTestId('station-now-card');
  await expect(top).toContainText('Tudo certo');

  await setTabHidden(page, true);
  stoppedAtS = Math.floor(Date.now() / 1000) + skewS;
  skewS += 600;
  await page.clock.fastForward('10:00');
  await setTabHidden(page, false);
  // A conferência ao voltar traz a mesma leitura de 10 min atrás: aí sim é problema.
  await expect(top).toContainText('Sem leituras recentes', { timeout: 10_000 });
  await expect(page.getByTestId('telemetry-freshness-badge').first()).toContainText('Amostra antiga');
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

// ---------------------------------------------------------------------------------------------
// web 5.83.0 — revisão de UX (pedido do titular, 17/12/2026)
// ---------------------------------------------------------------------------------------------

/** Estação offline + uma falha há 20 min: dois avisos no sino (um de situação, um de evento). */
function withTwoWarnings(store: ReturnType<typeof buildStore>) {
  const dev = store[`devices/${DEVICE}`] as { connection: { online: boolean }; online: boolean };
  dev.connection.online = false;
  dev.online = false;
  store[`devices/${DEVICE}/history/h2`] = {
    timestamp: { __ts: new Date(Date.now() - 20 * 60_000).toISOString() }, station_tz_offset: -3, type: 'error', source: 'system',
    message: 'Estação reiniciou depois de queda de energia', result: 'failed', reason: 'power_loss_reset',
  };
}

test('UX-32: sino marca como lidas, dispensa, limpa, traz de volta e leva ao problema', async ({ page, context }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (e) => pageErrors.push(e.message));
  const st = await setup(context, 'owner', withTwoWarnings);
  await page.goto('/monitor');
  await skipTour(page);

  const bell = page.getByTestId('notification-bell');
  await expect(page.getByTestId('notification-count')).toHaveText('2');
  await bell.click();
  await expect(page.getByTestId('notification-summary')).toHaveText('2 novas');
  await expect(page.getByTestId('notification-fresh').getByTestId('notification-item')).toHaveCount(2);

  // "Marcar todas como lidas" agora mostra o que fez: os avisos mudam de grupo e o número some.
  await page.getByTestId('notification-mark-all').click();
  await expect(page.getByTestId('notification-feedback')).toHaveText('2 avisos marcados como lidos.');
  await expect(page.getByTestId('notification-seen').getByTestId('notification-item')).toHaveCount(2);
  await expect(page.getByTestId('notification-fresh')).toHaveCount(0);
  await expect(page.getByTestId('notification-count')).toHaveCount(0);
  await expect(page.getByTestId('notification-mark-all')).toBeDisabled();

  // Dispensar um aviso (X) tira só ele do painel.
  await page.getByTestId('notification-dismiss').first().click();
  await expect(page.getByTestId('notification-seen').getByTestId('notification-item')).toHaveCount(1);
  await expect(page.getByTestId('notification-toggle-dismissed')).toContainText('1 dispensado');

  // "Limpar tudo" esvazia o painel; nada é apagado do servidor (só a marca neste navegador).
  await page.getByTestId('notification-clear-all').click();
  await expect(page.getByTestId('notification-item')).toHaveCount(0);
  await expect(page.getByText('Painel limpo')).toBeVisible();
  const saved = await page.evaluate((dev) => JSON.parse(localStorage.getItem(`agrosmart.notif.read.${dev}`) ?? '{}') as { ids?: string[]; dismissed?: string[] }, DEVICE);
  expect([...(saved.dismissed ?? [])].sort()).toEqual(['log:h2', 'state:offline']);
  expect(Object.keys(saved).sort()).toEqual(['dismissed', 'ids']);

  // Continua dispensado depois de recarregar a página.
  await page.reload();
  await expect(bell).toBeVisible();
  await expect(page.getByTestId('notification-count')).toHaveCount(0);
  await bell.click();
  await expect(page.getByTestId('notification-item')).toHaveCount(0);

  // Trazer de volta e clicar: leva à tela de Logs e destaca o evento.
  await page.getByTestId('notification-toggle-dismissed').click();
  await expect(page.getByTestId('notification-dismissed').getByTestId('notification-item')).toHaveCount(2);
  await page.getByTestId('notification-restore').last().click();
  const failure = page.getByTestId('notification-seen').getByTestId('notification-item');
  await expect(failure).toHaveCount(1);
  await failure.getByRole('button', { name: /^Aviso lido\. .*Falha na estação/ }).click();
  await expect(page).toHaveURL(/\/logs/);
  await expect(page.locator('#evento-h2')).toBeVisible();

  expect(st.commands, 'o sino nunca manda comando para a estação').toEqual([]);
  expect(pageErrors).toEqual([]);
  expect(await fakeErrors(page), 'nenhum erro dentro do Firebase falso').toEqual([]);
  expect(st.external, 'nenhum pedido pode sair para um endereço real').toEqual([]);
});

test('UX-31: menu lateral recolhe, lembra a escolha e volta com a tecla [', async ({ page, context }, testInfo) => {
  test.skip(testInfo.project.name !== 'computador', 'o menu lateral só existe no computador (no celular é a barra de baixo)');
  const pageErrors: string[] = [];
  page.on('pageerror', (e) => pageErrors.push(e.message));
  const st = await setup(context, 'owner');
  await page.goto('/charts');
  await skipTour(page);

  const sidebar = page.getByTestId('sidebar');
  const toggle = page.getByTestId('sidebar-toggle');
  await expect(sidebar).toHaveAttribute('data-collapsed', 'false');
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  const openWidth = (await sidebar.boundingBox())?.width ?? 0;
  const mainOpen = (await page.locator('main').first().boundingBox())?.width ?? 0;

  await toggle.click();
  await expect(sidebar).toHaveAttribute('data-collapsed', 'true');
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect.poll(async () => (await sidebar.boundingBox())?.width).toBe(72);
  expect(openWidth).toBe(288);
  // a tela ganhou a largura que o menu devolveu
  await expect.poll(async () => ((await page.locator('main').first().boundingBox())?.width ?? 0) - mainOpen).toBeGreaterThanOrEqual(200);
  // recolhido, os links continuam com nome (leitor de tela) e funcionam
  await expect(sidebar.getByRole('link', { name: 'Agendamentos' })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem('agrosmart.sidebar'))).toBe('collapsed');

  await page.reload();
  await expect(sidebar).toHaveAttribute('data-collapsed', 'true');

  await sidebar.getByRole('link', { name: 'Agendamentos' }).click();
  await expect(page).toHaveURL(/\/schedules/);
  await expect(sidebar, 'trocar de tela não mexe no menu').toHaveAttribute('data-collapsed', 'true');

  await page.keyboard.press('[');
  await expect(sidebar).toHaveAttribute('data-collapsed', 'false');
  expect(await page.evaluate(() => localStorage.getItem('agrosmart.sidebar'))).toBe('expanded');

  expect(pageErrors).toEqual([]);
  expect(st.external, 'nenhum pedido pode sair para um endereço real').toEqual([]);
});

test('UX-33: a página Sobre avisa que os infográficos são clicáveis e mostra a ficha da peça tocada', async ({ page, context }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (e) => pageErrors.push(e.message));
  const st = await setup(context, 'owner');
  await page.goto('/about');
  await skipTour(page);

  await expect(page.getByTestId('interactive-badge')).toHaveCount(3);
  const hint = page.getByTestId('arch-hint');
  await expect(hint).toHaveAttribute('data-done', 'false');
  await expect(page.getByTestId('flow-hint')).toBeVisible();
  await expect(page.getByTestId('failure-hint')).toBeVisible();

  const explorer = page.getByTestId('architecture-explorer');
  await explorer.getByRole('button', { name: /Função de comandos/ }).first().click();
  await expect(hint).toHaveAttribute('data-done', 'true');
  const detail = page.getByTestId('arch-detail');
  await expect(detail).toContainText('Função de comandos');
  await expect(detail).toContainText('Mesmo número de comando nunca aciona duas vezes');
  await expect(detail).toBeInViewport();

  // Listas longas: "Ver tudo" abre e "Ocultar" fecha.
  const more = page.getByTestId('about-decisions-toggle');
  await expect(more).toHaveAttribute('aria-expanded', 'false');
  await more.click();
  await expect(more).toHaveAttribute('aria-expanded', 'true');
  await expect(more).toContainText('Ocultar');

  expect(pageErrors).toEqual([]);
  expect(st.external, 'nenhum pedido pode sair para um endereço real').toEqual([]);
});

// ---------------------------------------------------------------------------------------------
// web 5.84.0 — SCH-OVERLAP-01: agendas não podem se sobrepor nem ficar "coladas" (pedido do
// titular, 17/12/2026). Exemplo do armazenamento: "Rega da manhã" às 06:30, todos os dias, 10 min
// → o próximo horário livre é 06:45 (06:30 + 10 min + 5 min de intervalo).
// ---------------------------------------------------------------------------------------------

type Write = { op: string; path: string; data?: Record<string, unknown> };
async function scheduleWrites(page: Page): Promise<Write[]> {
  const all = await page.evaluate(() => (window as unknown as { __E2E__: { writes?: Write[] } }).__E2E__.writes ?? []);
  return all.filter((w) => w.path.includes('/schedules/'));
}

async function setFormTime(page: Page, hh: string, mm: string) {
  await page.getByTestId('time-h').fill(hh);
  await page.getByTestId('time-m').fill(mm);
  await page.getByTestId('time-m').press('Enter');
}

test('SCH-OVERLAP-01: titular vê o conflito ao vivo, não salva em cima e usa o horário livre sugerido', async ({ page, context }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (e) => pageErrors.push(e.message));
  const st = await setup(context, 'owner');
  await page.goto('/schedules');
  await skipTour(page);
  await expect(page.getByRole('heading', { name: 'Rega da manhã' })).toBeVisible();

  await page.getByRole('button', { name: 'Novo agendamento' }).first().click();
  await page.locator('#schedule-label-input').fill('Rega extra');
  await setFormTime(page, '06', '35');

  // conflito aparece antes de salvar, com o nome da outra agenda e os dias marcados
  const clash = page.getByTestId('schedule-clash');
  await expect(clash).toBeVisible();
  await expect(clash).toContainText('“Rega da manhã” às 06:30');
  await expect(page.locator('button[data-clash="true"]')).toHaveCount(7);

  // salvar ativa em conflito: recusado, nada gravado
  await page.getByRole('button', { name: 'Criar agendamento' }).click();
  await expect(page.getByRole('alert')).toContainText('Não dá para salvar ativa');
  expect(await scheduleWrites(page)).toEqual([]);

  // "Usar 06:45" resolve
  await page.getByTestId('schedule-use-free-time').click();
  await expect(clash).toHaveCount(0);
  await expect(page.getByTestId('time-m')).toHaveValue('45');
  await expect(page.locator('button[data-clash="true"]')).toHaveCount(0);
  await page.getByRole('button', { name: 'Criar agendamento' }).click();
  await expect(page.getByRole('heading', { name: 'Rega extra' })).toBeVisible();
  const writes = await scheduleWrites(page);
  expect(writes).toHaveLength(1);
  expect(writes[0]).toMatchObject({ op: 'add', data: { label: 'Rega extra', time: '06:45', enabled: true } });
  // depois de salvar, nenhuma faixa de conflito
  await expect(page.getByText(/rotina\(s\) ativas em conflito/)).toHaveCount(0);

  expect(st.commands, 'agenda não manda comando para a estação').toEqual([]);
  expect(pageErrors).toEqual([]);
  expect(await fakeErrors(page)).toEqual([]);
  expect(st.external).toEqual([]);
});

test('SCH-OVERLAP-01: "Duplicar" abre a cópia já no próximo horário livre', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  await page.goto('/schedules');
  await skipTour(page);
  await page.getByRole('button', { name: 'Duplicar agendamento Rega da manhã' }).click();
  await expect(page.locator('#schedule-label-input')).toHaveValue('Rega da manhã (cópia)');
  await expect(page.getByTestId('time-h')).toHaveValue('06');
  await expect(page.getByTestId('time-m')).toHaveValue('45');
  await expect(page.getByTestId('schedule-clash')).toHaveCount(0);
  await page.getByRole('button', { name: 'Criar agendamento' }).click();
  await expect(page.getByRole('heading', { name: 'Rega da manhã (cópia)' })).toBeVisible();
  expect((await scheduleWrites(page))[0]).toMatchObject({ op: 'add', data: { time: '06:45' } });
  expect(st.external).toEqual([]);
});

test('SCH-OVERLAP-01: agenda pausada em conflito não ativa pelo card; conflito antigo aparece com "Resolver"', async ({ page, context }) => {
  const st = await setup(context, 'owner', (store) => {
    store[`devices/${DEVICE}/schedules/a2`] = { label: 'Pausada colada', time: '06:42', days: [1], duration_minutes: 1, duration_s: 60, enabled: false };
    store[`devices/${DEVICE}/schedules/a3`] = { label: 'Antiga sobreposta', time: '06:35', days: [3], duration_minutes: 1, duration_s: 60, enabled: true };
  });
  await page.goto('/schedules');
  await skipTour(page);
  // conflito que já existia (antes da 5.84.0): faixa + botão Resolver no card
  await expect(page.getByText(/2 rotina\(s\) ativas em conflito/)).toBeVisible();
  await expect(page.getByTestId('schedule-resolve')).toHaveCount(2);

  // ativar a pausada: recusado com a frase do conflito, nada gravado
  await page.getByLabel('Ativar Pausada colada').click({ force: true });
  await expect(page.getByTestId('toast').getByText(/Não dá para ativar “Pausada colada”/)).toBeVisible();
  expect(await scheduleWrites(page)).toEqual([]);

  // "Resolver" abre a edição da antiga, que só salva ativa fora do conflito
  await page.locator('#agenda-a3').getByTestId('schedule-resolve').click();
  await expect(page.locator('#schedule-label-input')).toHaveValue('Antiga sobreposta');
  await expect(page.getByTestId('schedule-clash')).toBeVisible();
  await page.getByTestId('schedule-use-free-time').click();
  await page.getByRole('button', { name: 'Salvar alterações' }).click();
  await expect(page.getByText(/rotina\(s\) ativas em conflito/)).toHaveCount(0);
  const w = await scheduleWrites(page);
  expect(w).toHaveLength(1);
  expect(w[0]).toMatchObject({ op: 'update', path: `devices/${DEVICE}/schedules/a3`, data: { time: '06:45' } });
  expect(st.external).toEqual([]);
});

test('SCH-OVERLAP-01: convidado não cruza com a agenda do administrador', async ({ page, context }) => {
  const st = await setup(context, 'guest');
  await page.goto('/schedules');
  await skipTour(page);
  await expect(page.getByRole('heading', { name: 'Rega da manhã' })).toBeVisible();
  await page.getByRole('button', { name: 'Novo agendamento' }).first().click();
  await page.locator('#schedule-label-input').fill('Teste do recrutador');
  await setFormTime(page, '06', '40');
  await expect(page.getByTestId('schedule-clash')).toContainText('(do administrador)');
  await page.getByRole('button', { name: 'Criar agendamento' }).click();
  await expect(page.getByRole('alert')).toContainText('Não dá para salvar ativa');
  expect(await scheduleWrites(page)).toEqual([]);
  // no horário sugerido, cria na vaga da sessão
  await page.getByTestId('schedule-use-free-time').click();
  await page.getByRole('button', { name: 'Criar agendamento' }).click();
  await expect(page.getByRole('heading', { name: 'Teste do recrutador' })).toBeVisible();
  const w = await scheduleWrites(page);
  expect(w).toHaveLength(1);
  expect(w[0]).toMatchObject({ op: 'set', path: `devices/${DEVICE}/schedules/demo-sessao-e2e-0`, data: { time: '06:45', created_by_demo: true } });
  expect(st.commands).toEqual([]);
  expect(st.external).toEqual([]);
});

/** web 5.85.0: dia AAAA-MM-DD no fuso da estação (-3), como a AckToFirestore grava o `water_daily`. */
const dayKey = (msAgo: number) => new Date(Date.now() - msAgo - 3 * 3_600_000).toISOString().slice(0, 10);

function seedWater(store: ReturnType<typeof buildStore>) {
  const iso = (min: number) => ({ __ts: new Date(Date.now() - min * 60_000).toISOString() });
  store[`devices/${DEVICE}`] = {
    ...store[`devices/${DEVICE}`],
    water_config: { flow_lpm: 6, calibration_id: 'cal-20261212T0152Z', uncertainty_pct: 25, provisional: true, method: 'provisorio' },
  };
  store[`devices/${DEVICE}/water_daily/${dayKey(0)}`] = { schema: 1, irrigations: 2, open_seconds: 90, liters_est_total: 9, by_origin: { manual: 9 } };
  store[`devices/${DEVICE}/water_daily/${dayKey(2 * 86_400_000)}`] = {
    schema: 1, irrigations: 1, open_seconds: 300, liters_est_total: 30, by_origin: { schedule: 30 },
    avoided_l: { soil_wet: 30 }, avoided_count: 1,
  };
  store[`devices/${DEVICE}/history/h-agua`] = {
    timestamp: iso(5), station_tz_offset: -3, type: 'info', source: 'command',
    message: 'Rega manual de 60 s concluída', result: 'success', command_id: 'cmd-agua-1',
    water: { schema: 1, valve_open_s: 60, duration_source: 'station_clock', origin_class: 'manual', flow_lpm: 6,
      calibration_id: 'cal-20261212T0152Z', liters_est: 6, uncertainty_pct: 25, calibration_provisional: true, liters_measured: null },
  };
}

test('WEB-WATER-01: titular vê o consumo de água estimado, a explicação da vazão e os litros no histórico', async ({ page, context }) => {
  const st = await setup(context, 'owner', seedWater);
  await page.goto('/');
  await skipTour(page);
  const card = page.getByTestId('water-card');
  await expect(card).toContainText('6 L/min · provisória · ±25 %');
  await expect(card).toContainText('≈ 9,0 L');      // hoje
  await expect(card).toContainText('≈ 39 L');       // 7 dias
  await expect(card).toContainText('≈ 30 L');       // não usada (solo úmido)
  await expect(page.getByTestId('water-last')).toContainText('≈ 6,0 L em 1 min');
  await expect(page.getByTestId('water-bench-note')).toBeVisible();
  await card.getByRole('button', { name: 'De onde vem esse número?' }).click();
  await expect(page.getByTestId('water-explanation')).toContainText('torneira da casa');
  await expect(page.getByTestId('water-explanation')).toContainText('Agendas');

  await page.goto('/logs');
  await expect(page.getByTestId('water-log-chip').first()).toContainText('≈ 6,0 L em 1 min');
  expect(await page.evaluate(() => (window as unknown as { __E2E__: { writes?: unknown[] } }).__E2E__.writes ?? [])).toEqual([]);
  expect(await fakeErrors(page)).toEqual([]);
  expect(st.external).toEqual([]);
});

test('WEB-WATER-03: convidado vê os mesmos totais e a vazão vinda do histórico, sem a calibração do titular', async ({ page, context }) => {
  const st = await setup(context, 'guest', seedWater);
  await page.goto('/');
  await skipTour(page);
  const card = page.getByTestId('water-card');
  await expect(card).toContainText('≈ 9,0 L');
  await expect(card).toContainText('6 L/min · provisória · ±25 %');
  await expect(page.getByTestId('water-no-calibration')).toHaveCount(0);
  await card.getByRole('button', { name: 'De onde vem esse número?' }).click();
  await expect(page.getByTestId('water-explanation')).toContainText('medida pelo dono da estação');
  expect(await fakeErrors(page)).toEqual([]);
  expect(st.commands).toEqual([]);
  expect(st.external).toEqual([]);
});

// ---------------------------------------------------------------------------------------------
// web 5.88.0: rajada de toques (teste TB-63 de 24/12) e acabamento da auditoria do front (pacote B)
// ---------------------------------------------------------------------------------------------

test('WEB-TAP-BURST-01: toques em sequência rápida abrem a válvula uma vez e não a fecham em seguida', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  await page.goto('/monitor');
  await skipTour(page);
  const start = page.getByRole('button', { name: /^Iniciar irrigação/ });
  await start.click(); // 1º toque: vale
  const on = await waitForCommand(st, 'on');

  // A pessoa continua tocando no mesmo lugar, a cada 150 ms, enquanto a estação confirma.
  const main = page.locator('button.h-14');
  const box = await main.boundingBox();
  if (!box) throw new Error('botão da válvula fora da tela');
  const tap = () => page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  for (let i = 0; i < 11; i += 1) {
    await tap();
    if (i === 1) await stationAcks(page, st, on);
    await page.waitForTimeout(150);
  }
  await expect(page.getByTestId('valve-pill')).toHaveText(/Irrigando/);
  expect(st.commands.map((c) => c.action), 'a sequência não pode virar parada nem segunda rega').toEqual(['on']);

  // Parou de tocar por um instante: agora "Parar" vale no primeiro toque (a parada nunca fica presa).
  await page.waitForTimeout(900);
  await page.getByRole('button', { name: 'Parar irrigação' }).click();
  const off = await waitForCommand(st, 'off');
  await stationAcks(page, st, off);
  await expect(page.getByTestId('valve-pill')).toHaveText(/Válvula desligada/);

  // Depois da parada, continuar tocando nunca inicia outra rega.
  for (let i = 0; i < 16; i += 1) {
    await tap();
    await page.waitForTimeout(150);
  }
  expect(st.commands.map((c) => c.action)).toEqual(['on', 'off']);
  expect(await fakeErrors(page)).toEqual([]);
  expect(st.external).toEqual([]);
});

test('WEB-FOCUS-RET-01: fechar a janela da agenda e o seletor de estação devolve o foco a quem abriu', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  await page.goto('/schedules');
  await skipTour(page);
  await expect(page.getByRole('heading', { name: 'Rega da manhã' })).toBeVisible();

  const nova = page.getByRole('button', { name: 'Novo agendamento' }).first();
  await nova.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('dialog[open]')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await expect(nova).toBeFocused();

  const seletor = page.getByRole('button', { name: /Trocar de estação/ }).first();
  await seletor.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('dialog[open]')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await expect(seletor).toBeFocused();
  expect(st.external).toEqual([]);
});

test('WEB-DEEPLINK-01 e WEB-A11Y-05: link direto sem sessão passa pelo login (com região principal e título) e volta ao destino', async ({ page, context }) => {
  const st = await setup(context, 'public');
  await page.goto('/charts');
  await expect(page).toHaveURL(/\/login$/);

  // WEB-A11Y-05: a primeira tela do recrutador tem região principal e um título de nível 1 visível
  await expect(page.getByRole('main')).toBeVisible();
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByRole('heading', { level: 1 })).toHaveCount(1);

  await page.getByRole('button', { name: 'Convidado', exact: true }).click();
  await page.locator('#login-invite').fill('AGRO-TEST-ABCD');
  await page.getByRole('button', { name: 'Validar código e entrar' }).click();
  await expect.poll(() => st.claims).toBe(1);
  await expect(page).toHaveURL(/\/charts$/);
  await skipTour(page);
  await expect(page.getByRole('heading', { name: 'Gráficos analíticos' })).toBeVisible();
  expect(st.external).toEqual([]);
});

// web 5.89.0 (WEB-LOGIN-GUEST-01): o login abre em "Convidado"; o navegador do titular abre em "Titular".
test('WEB-LOGIN-GUEST-01: o login abre em Convidado para o visitante e em Titular no navegador em que o titular já entrou', async ({ page, context }) => {
  const st = await setup(context, 'public');
  await page.goto('/login');
  await expect(page.locator('#login-invite')).toBeVisible(); // já abre em Convidado, sem clicar em nada
  const guestTab = await page.getByTestId('login-tab-guest').boundingBox();
  const operatorTab = await page.getByTestId('login-tab-operator').boundingBox();
  expect(guestTab!.x).toBeLessThan(operatorTab!.x);

  // o visitante entra direto, sem escolher aba
  await page.locator('#login-invite').fill('AGRO-TEST-ABCD');
  await page.getByRole('button', { name: 'Validar código e entrar' }).click();
  await expect.poll(() => st.claims).toBe(1);
  await expect(page).toHaveURL(/\/monitor$/);

  // navegador em que o titular já entrou: abre na aba dele; o convite por link continua em Convidado
  const owner = await context.newPage();
  await owner.addInitScript(() => localStorage.setItem('agro:last-login-kind', 'operator'));
  await owner.goto('/login');
  await expect(owner.getByTestId('login-tab-operator')).toBeVisible();
  await expect(owner.locator('#login-invite')).toHaveCount(0);
  await owner.getByTestId('login-tab-guest').click();
  await expect(owner.locator('#login-invite')).toBeVisible();
  await owner.close();
  expect(st.external).toEqual([]);
});

// web 5.89.0 (CI-08): duas guardas que rodam em toda mudança do site. Antes eram medidas só em auditoria.
import AxeBuilder from '@axe-core/playwright';

const OWNER_SCREENS = ['/monitor', '/charts', '/readings', '/schedules', '/logs', '/settings', '/about', '/design'] as const;
const PUBLIC_SCREENS = ['/login', '/sobre'] as const;

async function waitScreenReady(page: Page) {
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  // Sem animação: uma entrada com transparência pela metade faria o axe medir uma cor que ninguém vê.
  await page.addStyleTag({ content: '*,*::before,*::after{animation:none!important;transition:none!important}' });
  // Mede a tela pronta, não o "carregando": espera os esqueletos sumirem (os cards de sensor do Monitor
  // chegam depois da primeira leitura) e dá um instante para o último desenho.
  await expect(page.locator('.animate-pulse')).toHaveCount(0, { timeout: 15_000 });
  await page.waitForTimeout(400);
}

/** Rolagem lateral da página: quantos px sobram e quais elementos passam da borda (para a falha dizer onde é). */
async function sidewaysOverflow(page: Page, path: string): Promise<string[]> {
  const found = await page.evaluate(() => {
    const doc = document.documentElement;
    const extra = doc.scrollWidth - doc.clientWidth;
    if (extra <= 0) return null;
    const culprits: string[] = [];
    for (const el of Array.from(document.body.querySelectorAll<HTMLElement>('*'))) {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.right > doc.clientWidth + 1 && !Array.from(el.children).some((c) => c.getBoundingClientRect().right > doc.clientWidth + 1)) {
        culprits.push(`${el.tagName.toLowerCase()}.${String(el.className).slice(0, 60)} (até ${Math.round(r.right)} px)`);
      }
      if (culprits.length >= 3) break;
    }
    return { extra, culprits };
  });
  return found ? [`${path}: rolagem lateral de ${found.extra} px | ${found.culprits.join(' ; ')}`] : [];
}

/** Violações "sérias" ou "críticas" do axe (WCAG 2.1 A e AA), uma linha por elemento, para a falha já dizer onde é. */
async function seriousAxeProblems(page: Page, path: string): Promise<string[]> {
  const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  const out: string[] = [];
  for (const v of axe.violations) {
    if (v.impact !== 'serious' && v.impact !== 'critical') continue;
    for (const n of v.nodes) {
      const why = (n.any[0]?.message ?? n.failureSummary ?? '').replace(/\s+/g, ' ').slice(0, 150);
      out.push(`${path}: ${v.id} | ${n.html.replace(/\s+/g, ' ').slice(0, 140)} | ${why}`);
    }
  }
  return out;
}

test('CI-08: nenhuma tela tem rolagem lateral a 320 px de largura', async ({ page, context }, testInfo) => {
  test.skip(testInfo.project.name !== 'celular', 'a largura é fixada no próprio teste; basta rodar uma vez');
  test.setTimeout(120_000);
  const st = await setup(context, 'owner');
  await page.setViewportSize({ width: 320, height: 640 });
  const overflow: string[] = [];
  const measure = async (path: string) => {
    await page.goto(path);
    await waitScreenReady(page);
    overflow.push(...(await sidewaysOverflow(page, path)));
  };
  for (const path of OWNER_SCREENS) await measure(path);
  expect(overflow).toEqual([]);
  expect(st.external).toEqual([]);
});

test('CI-08: telas públicas a 320 px sem rolagem lateral e sem violação séria de acessibilidade (axe)', async ({ page, context }, testInfo) => {
  test.skip(testInfo.project.name !== 'celular', 'a largura é fixada no próprio teste; basta rodar uma vez');
  test.setTimeout(120_000);
  const st = await setup(context, 'public');
  await page.setViewportSize({ width: 320, height: 640 });
  const problems: string[] = [];
  for (const path of PUBLIC_SCREENS) {
    await page.goto(path);
    await waitScreenReady(page);
    problems.push(...(await sidewaysOverflow(page, path)));
    problems.push(...(await seriousAxeProblems(page, path)));
  }
  expect(problems).toEqual([]);
  expect(st.external).toEqual([]);
});

async function ownerScreensAxe(page: Page, context: BrowserContext, theme: 'dark' | 'light'): Promise<{ problems: string[]; st: Station }> {
  const st = await setup(context, 'owner');
  await context.addInitScript((t) => {
    try { localStorage.setItem('agrosmart.theme', t); } catch { /* sem armazenamento */ }
  }, theme);
  const problems: string[] = [];
  for (const path of OWNER_SCREENS) {
    await page.goto(path);
    await waitScreenReady(page);
    // a guarda só vale se olhar a tela com dados: no Monitor, os cards de sensor já chegaram
    if (path === '/monitor') await expect(page.getByTestId('sensor-card-pressure')).toBeVisible();
    problems.push(...(await seriousAxeProblems(page, path)));
  }
  return { problems, st };
}

test('CI-08: telas do titular sem violação séria de acessibilidade (axe), tema escuro', async ({ page, context }, testInfo) => {
  test.skip(testInfo.project.name !== 'computador', 'o axe olha a marcação e as cores; basta um tamanho de tela');
  test.setTimeout(180_000);
  const { problems, st } = await ownerScreensAxe(page, context, 'dark');
  expect(problems).toEqual([]);
  expect(st.external).toEqual([]);
});

test('CI-08: telas do titular sem violação séria de acessibilidade (axe), tema claro', async ({ page, context }, testInfo) => {
  test.skip(testInfo.project.name !== 'computador', 'o axe olha a marcação e as cores; basta um tamanho de tela');
  test.setTimeout(180_000);
  const { problems, st } = await ownerScreensAxe(page, context, 'light');
  expect(problems).toEqual([]);
  expect(st.external).toEqual([]);
});

// web 5.89.0 (WEB-DRAFT-01): trocar de aba em Configurações não descarta calado o que foi digitado.
test('WEB-DRAFT-01: trocar de aba em Configurações com alteração não salva pergunta antes de descartar', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  await page.goto('/settings');
  const nome = page.locator('#op-device-name');
  await expect(nome).toBeVisible();
  const salvo = await nome.inputValue();

  // sem alteração: troca direto, sem pergunta
  await page.getByRole('tab', { name: 'Local e previsão' }).click();
  await expect(page.getByTestId('settings-panel-local')).toBeVisible();
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await page.getByRole('tab', { name: 'Rega' }).click();
  await expect(page.getByTestId('settings-panel-rega')).toBeVisible();

  // com alteração: pergunta; "Continuar editando" mantém a aba e o que foi digitado
  await nome.fill('Estação renomeada no teste');
  await page.getByRole('tab', { name: 'Local e previsão' }).click();
  const pergunta = page.locator('dialog[open]');
  await expect(pergunta).toContainText('Descartar as alterações não salvas?');
  await pergunta.getByRole('button', { name: 'Continuar editando' }).click();
  await expect(page.getByTestId('settings-panel-rega')).toBeVisible();
  await expect(nome).toHaveValue('Estação renomeada no teste');

  // "Descartar e trocar de aba" troca; ao voltar, o campo mostra o valor salvo (nada foi gravado)
  await page.getByRole('tab', { name: 'Local e previsão' }).click();
  await page.locator('dialog[open]').getByRole('button', { name: 'Descartar e trocar de aba' }).click();
  await expect(page.getByTestId('settings-panel-local')).toBeVisible();
  await page.getByRole('tab', { name: 'Rega' }).click();
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await expect(page.locator('#op-device-name')).toHaveValue(salvo);
  expect(await fakeErrors(page)).toEqual([]);
  expect(st.external).toEqual([]);
});

test('WEB-DRAFT-01: sair de Configurações por um link do menu com alteração não salva pergunta antes', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  await page.goto('/settings');
  const nome = page.locator('#op-device-name');
  await expect(nome).toBeVisible();
  // o mesmo link serve no computador (menu lateral) e no celular (barra de baixo)
  const linkMonitor = page.locator('a[href="/monitor"]:visible').first();

  // com alteração: o clique no menu pergunta; "Continuar editando" mantém a página e o que foi digitado
  await nome.fill('Estação renomeada no teste');
  await linkMonitor.click();
  const pergunta = page.locator('dialog[open]');
  await expect(pergunta).toContainText('Sair sem salvar?');
  await pergunta.getByRole('button', { name: 'Continuar editando' }).click();
  await expect(page).toHaveURL(/\/settings/);
  await expect(nome).toHaveValue('Estação renomeada no teste');

  // "Descartar e sair" vai para o destino do link; nada foi gravado
  await linkMonitor.click();
  await page.locator('dialog[open]').getByRole('button', { name: 'Descartar e sair' }).click();
  await expect(page).toHaveURL(/\/monitor/);
  await expect(page.getByTestId('sensor-card-pressure')).toBeVisible();

  // de volta a Configurações, sem alteração: o menu troca de página sem perguntar
  await page.goto('/settings');
  await expect(page.locator('#op-device-name')).not.toHaveValue('Estação renomeada no teste');
  await page.locator('a[href="/monitor"]:visible').first().click();
  await expect(page).toHaveURL(/\/monitor/);
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  expect(await fakeErrors(page)).toEqual([]);
  expect(st.external).toEqual([]);
});

test('WEB-EDIT-CONC-01: agenda alterada em outro aparelho enquanto a janela de edição está aberta avisa antes de gravar por cima', async ({ page, context }) => {
  const st = await setup(context, 'owner');
  await page.goto('/schedules');
  await skipTour(page);
  await expect(page.getByRole('heading', { name: 'Rega da manhã' })).toBeVisible();
  await page.getByRole('button', { name: 'Editar agendamento Rega da manhã' }).first().click();
  await page.locator('#schedule-label-input').fill('Rega da manhã (ajustada)');

  // "outro aparelho" muda o horário da mesma agenda enquanto esta janela está aberta
  await page.evaluate((dev) => {
    const e2e = (window as unknown as { __E2E__: { write: (p: string, d: unknown, m?: boolean) => void } }).__E2E__;
    e2e.write(`devices/${dev}/schedules/a1`, { time: '18:00' }, true);
  }, DEVICE);

  // 1ª tentativa: aviso com o que mudou, nada gravado, a janela continua aberta com o que foi digitado
  await page.getByRole('button', { name: 'Salvar alterações' }).click();
  const aviso = page.locator('dialog[open]').getByRole('alert');
  await expect(aviso).toContainText('alterada em outro aparelho');
  await expect(aviso).toContainText('mudou o horário');
  expect(await scheduleWrites(page)).toEqual([]);
  await expect(page.locator('#schedule-label-input')).toHaveValue('Rega da manhã (ajustada)');

  // 2ª tentativa, já sabendo: grava os valores desta janela
  await page.getByRole('button', { name: 'Salvar alterações' }).click();
  await expect(page.getByRole('heading', { name: 'Rega da manhã (ajustada)' })).toBeVisible();
  const writes = await scheduleWrites(page);
  expect(writes).toHaveLength(1);
  expect(writes[0]).toMatchObject({ op: 'update', data: { label: 'Rega da manhã (ajustada)', time: '06:30' } });

  expect(st.commands, 'agenda não manda comando para a estação').toEqual([]);
  expect(await fakeErrors(page)).toEqual([]);
  expect(st.external).toEqual([]);
});
