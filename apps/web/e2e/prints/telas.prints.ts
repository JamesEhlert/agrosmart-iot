/**
 * DOC-PRINTS-01 (repo 1.16.x): prints das telas do site GERADOS POR CÓDIGO.
 *
 * Em vez de tirar print do site no ar, o Playwright abre o MESMO site com o Firebase e a API de
 * mentira do teste de ponta a ponta (TA-06) e os dados fictícios de `dados.ts`, e fotografa cada
 * tela no computador e no celular. Nada sai da máquina: todo pedido para fora do `localhost` é
 * bloqueado, e o teste falha se algum tentar sair.
 *
 *   cd web-app && npm run prints              (as duas telas)
 *   npm run prints -- --project=celular       (só celular)
 *   npm run prints -- -g "Agendas"            (só as cenas com "Agendas" no nome)
 *
 * Saída: `public-docs/docs/images/telas/<computador|celular>/<nn-nome>.png` + `telas.json`
 * (lista usada pela galeria `docs/telas.md`). Depois de gerar, no repositório de origem,
 * `python -I tools/docs/prints_telas.py` deixa os PNGs leves e sem metadados, atualiza a galeria e os
 * hashes aprovados para o público; a aprovação de verdade é a revisão das imagens no diff do PR.
 * Não roda no CI (economia de minutos, CI-ECO-01): é rodado à mão quando a tela muda.
 */
import { expect, test, type BrowserContext, type Page, type TestInfo } from '@playwright/test';
import { mkdirSync, writeFileSync, readFileSync, existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { DEVICE, FAKE_API } from '../fixtures';
import { AGORA, buildPrintStore, printForecast, printTelemetry } from './dados';

type Role = 'public' | 'owner' | 'guest';
type Sent = { action: string; duration: number; command_id: string };

const HERE = dirname(fileURLToPath(import.meta.url));
export const OUT_DIR = join(HERE, '..', '..', '..', 'public-docs', 'docs', 'images', 'telas');

const json = (status: number, body: unknown) => ({
  status,
  contentType: 'application/json',
  headers: { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*' },
  body: JSON.stringify(body),
});

interface Ctx {
  external: string[];
  commands: Sent[];
}

async function setup(context: BrowserContext, page: Page, role: Role, theme: 'dark' | 'light' = 'dark'): Promise<Ctx> {
  const ctx: Ctx = { external: [], commands: [] };
  const store = buildPrintStore();
  const t0 = Date.now();
  const nowS = () => Math.floor((AGORA + (Date.now() - t0)) / 1000);

  await page.clock.install({ time: AGORA });
  await context.addInitScript(
    ([store, role, dev, theme]) => {
      (window as unknown as { __E2E__: unknown }).__E2E__ = { store, role, deviceId: dev };
      try {
        localStorage.setItem('agrosmart_v5_selected_device_id', dev as string);
        localStorage.setItem('agrosmart.theme', theme as string);
      } catch {
        /* sem armazenamento */
      }
    },
    [store, role, DEVICE, theme] as const,
  );

  await context.route(/^https?:\/\//, (route) => {
    const url = route.request().url();
    if (url.startsWith('http://localhost:5199')) return route.continue();
    if (url.startsWith(FAKE_API)) return route.fallback();
    if (url.startsWith('https://api.open-meteo.com/')) return route.fulfill(json(200, printForecast()));
    if (url.startsWith('https://geocoding-api.open-meteo.com/')) return route.fulfill(json(200, { results: [] }));
    ctx.external.push(url);
    return route.abort();
  });

  await context.route(`${FAKE_API}/**`, async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (req.method() === 'OPTIONS') return route.fulfill(json(204, {}));
    if (url.pathname.endsWith('/telemetry')) return route.fulfill(json(200, printTelemetry(req.url(), nowS())));
    if (url.pathname.endsWith('/demo/claim')) return route.fulfill(json(403, { message: 'Código de convite inválido, expirado ou já utilizado.' }));
    if (url.pathname.endsWith('/command')) {
      const body = req.postDataJSON() as Sent;
      ctx.commands.push(body);
      return route.fulfill(json(200, { ok: true, command_id: body.command_id, message: 'Comando enviado.' }));
    }
    return route.fulfill(json(404, { message: 'Rota desconhecida nos prints.' }));
  });
  return ctx;
}

async function skipTour(page: Page) {
  const skip = page.getByRole('button', { name: 'Pular', exact: true });
  try {
    await skip.waitFor({ state: 'visible', timeout: 3_000 });
    await skip.click();
  } catch {
    /* sem tour */
  }
}

/** Espera a tela assentar (dados, gráficos e transições) antes da foto. */
async function settle(page: Page, ms = 1_200) {
  await page.waitForLoadState('networkidle').catch(() => undefined);
  await page.waitForTimeout(ms);
}

interface Shot {
  arquivo: string;
  titulo: string;
  descricao: string;
  inteira?: boolean;
}

const SHOTS_FILE = (project: string) => join(OUT_DIR, project, 'telas.json');

function record(info: TestInfo, shot: Shot) {
  const file = SHOTS_FILE(info.project.name);
  const list: Shot[] = existsSync(file) ? (JSON.parse(readFileSync(file, 'utf8')) as Shot[]) : [];
  const next = list.filter((s) => s.arquivo !== shot.arquivo).concat(shot).sort((a, b) => a.arquivo.localeCompare(b.arquivo));
  writeFileSync(file, `${JSON.stringify(next, null, 2)}\n`);
}

async function snap(page: Page, info: TestInfo, ctx: Ctx, shot: Shot) {
  const dir = join(OUT_DIR, info.project.name);
  mkdirSync(dir, { recursive: true });
  await page.screenshot({
    path: join(dir, `${shot.arquivo}.png`),
    fullPage: shot.inteira ?? false,
    animations: 'disabled',
    caret: 'hide',
  });
  record(info, shot);
  expect(ctx.external, 'nenhum pedido pode sair para um endereço real').toEqual([]);
}

const isMobile = (info: TestInfo) => info.project.name === 'celular';

/** A estação confirma o comando (como a AckToFirestore faria). */
async function stationAcks(page: Page, cmd: Sent) {
  const on = cmd.action === 'on';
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

// ---------------------------------------------------------------- visitante (sem login)

test.describe('Visitante', () => {
  test('Login do titular', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'public');
    await page.goto('/login');
    await expect(page.getByRole('button', { name: 'Convidado', exact: true })).toBeVisible();
    // web 5.89.0 (WEB-LOGIN-GUEST-01): a tela abre em "Convidado"; este print mostra a aba do titular
    await page.getByTestId('login-tab-operator').click();
    await settle(page);
    await snap(page, info, ctx, { arquivo: '01-login', titulo: 'Entrar', descricao: 'Tela de entrada, aba Titular: o titular entra com a conta Google. A tela abre na aba Convidado, que é a que recrutadores e convidados usam.' });
  });

  test('Login do convidado', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'public');
    await page.goto('/login');
    // web 5.89.0: a aba Convidado já vem aberta (sem clicar)
    await page.locator('#login-invite').fill('AGRO-TEST-KX7P');
    await settle(page, 500);
    await snap(page, info, ctx, { arquivo: '02-login-convidado', titulo: 'Entrar como convidado', descricao: 'É assim que a tela abre: o convidado digita o código do passe temporário gerado pelo titular (acesso limitado e com prazo).' });
  });

  test('Sobre o projeto (pública)', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'public');
    await page.goto('/sobre');
    await settle(page);
    await snap(page, info, ctx, { arquivo: '03-sobre-publica', titulo: 'Sobre o projeto (página pública)', descricao: 'Página aberta sem login, com as provas, as decisões e a linha do tempo do projeto.' });
  });
});

// ---------------------------------------------------------------- titular

test.describe('Titular', () => {
  test('Monitor', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/monitor');
    await skipTour(page);
    await expect(page.getByTestId('valve-pill')).toHaveText(/Válvula desligada/);
    await settle(page, 2_000);
    await snap(page, info, ctx, { arquivo: '10-monitor', titulo: 'Monitor', descricao: 'Painel em tempo real: situação da estação, controle da válvula, sensores, previsão do tempo e água.' });
    await snap(page, info, ctx, { arquivo: '11-monitor-inteiro', titulo: 'Monitor (página inteira)', descricao: 'O Monitor de cima a baixo, com a saúde da estação e o consumo de água.', inteira: true });
  });

  test('Monitor com rega em andamento', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/monitor');
    await skipTour(page);
    await page.getByRole('group', { name: 'Tempo desta rega' }).getByRole('button', { name: '30 s' }).click();
    await page.getByRole('button', { name: /^Iniciar irrigação/ }).click();
    await expect.poll(() => ctx.commands.length).toBeGreaterThan(0);
    await stationAcks(page, ctx.commands[0]);
    await expect(page.getByTestId('valve-pill')).toHaveText(/Irrigando/);
    await page.clock.runFor(4_000);
    await settle(page, 800);
    await snap(page, info, ctx, { arquivo: '12-monitor-regando', titulo: 'Rega em andamento', descricao: 'Depois de "Iniciar irrigação", a tela só diz "Irrigando" quando a própria estação confirma (ACK).' });
  });

  test('Detalhe de um sensor', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/monitor');
    await skipTour(page);
    await page.getByTestId('sensor-grid').getByRole('button').first().click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await settle(page, 1_500);
    await snap(page, info, ctx, { arquivo: '13-sensor-24h', titulo: 'Gráfico rápido de um sensor', descricao: 'Tocar num card de sensor abre o gráfico das últimas 24 h sem sair do Monitor.' });
  });

  test('Previsão do tempo', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/monitor');
    await skipTour(page);
    await page.getByRole('button', { name: /previsão/i }).first().click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await settle(page);
    await snap(page, info, ctx, { arquivo: '14-previsao', titulo: 'Previsão do tempo', descricao: 'Previsão de 7 dias e chance de chuva nas próximas horas (dados de exemplo).' });
  });

  test('Gráficos', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/charts');
    await skipTour(page);
    await page.getByRole('button', { name: /^Últimas 24h|^24 ?h$/ }).first().click();
    const legend = page.getByRole('group', { name: /Sensores no gráfico/ });
    await legend.getByRole('button', { name: /^Temperatura do Ar/ }).click();
    await settle(page, 2_000);
    await snap(page, info, ctx, { arquivo: '20-graficos', titulo: 'Gráficos', descricao: 'Gráficos por sensor e período, com última leitura, mínima, média e máxima.' });
  });

  test('Leituras', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/readings');
    await skipTour(page);
    await settle(page, 1_500);
    await snap(page, info, ctx, { arquivo: '21-leituras', titulo: 'Histórico de leituras', descricao: 'Tabela das leituras da estação, com filtros de período e exportação.' });
  });

  test('Agendas', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/schedules');
    await skipTour(page);
    await settle(page);
    await snap(page, info, ctx, { arquivo: '30-agendas', titulo: 'Agendas', descricao: 'Regas agendadas por dia da semana, com pausa, filtros e resumo.' });
    await page.getByRole('button', { name: 'Novo agendamento' }).first().click();
    await settle(page, 800);
    await snap(page, info, ctx, { arquivo: '31-agenda-nova', titulo: 'Nova agenda', descricao: 'Formulário da agenda: horário, dias, duração e aviso de agenda sobreposta.' });
  });

  test('Logs e auditoria', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/logs');
    await skipTour(page);
    await page.getByRole('button', { name: '7 dias', exact: true }).first().click();
    await settle(page);
    await snap(page, info, ctx, { arquivo: '40-logs', titulo: 'Logs', descricao: 'Tudo o que a estação fez, por dia: regas, regas puladas (solo úmido, chuva), botão da caixa, ajustes e OTA.' });
    await page.getByText('Rega manual de 60 s concluída').first().click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await settle(page, 800);
    await snap(page, info, ctx, { arquivo: '41-auditoria', titulo: 'Auditoria de uma operação', descricao: 'Linha do tempo de um comando, do pedido no servidor à confirmação da estação, com os litros estimados.' });
  });

  const TABS: Array<[string, string, string, string]> = [
    ['rega', '50-config-rega', 'Configurações: Rega', 'Meta de umidade do solo, tempo padrão da rega e regras automáticas.'],
    ['local', '51-config-local', 'Configurações: Local e previsão', 'Local da estação (fictício) usado na previsão do tempo.'],
    ['estacao', '52-config-estacao', 'Configurações: Sensor e display', 'Calibração do sensor de solo, display e botão da caixa.'],
    ['firmware', '53-config-firmware', 'Configurações: Firmware', 'Versão da estação e atualização remota assinada (OTA).'],
    ['convidado', '54-config-convidado', 'Configurações: Convidado', 'O titular gera e revoga o passe temporário do convidado.'],
  ];
  for (const [tab, arquivo, titulo, descricao] of TABS) {
    test(`Configurações ${tab}`, async ({ page, context }, info) => {
      const ctx = await setup(context, page, 'owner');
      await page.goto(tab === 'rega' ? '/settings' : `/settings?aba=${tab}`);
      await skipTour(page);
      await settle(page);
      await snap(page, info, ctx, { arquivo, titulo, descricao });
    });
  }

  test('Avisos e busca', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/monitor');
    await skipTour(page);
    await settle(page);
    await page.getByTestId('notification-bell').first().click();
    await expect(page.getByTestId('notification-panel')).toBeVisible();
    await settle(page, 600);
    await snap(page, info, ctx, { arquivo: '60-avisos', titulo: 'Avisos', descricao: 'Sino de avisos: marcar como lidos, dispensar e ir direto ao problema.' });
    await page.keyboard.press('Escape');
    if (isMobile(info)) {
      await page.getByTestId('bottom-more').click();
      await settle(page, 600);
      await snap(page, info, ctx, { arquivo: '61-menu-mais', titulo: 'Menu "Mais"', descricao: 'No celular, as páginas menos usadas ficam no menu "Mais" da barra inferior.' });
    } else {
      await page.getByTestId('open-command-palette').first().click();
      await settle(page, 600);
      await snap(page, info, ctx, { arquivo: '61-busca', titulo: 'Busca rápida (Ctrl K)', descricao: 'Paleta de comandos para ir a qualquer tela ou ação pelo teclado.' });
    }
  });

  test('Sobre o projeto', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner');
    await page.goto('/about');
    await skipTour(page);
    await settle(page);
    await snap(page, info, ctx, { arquivo: '70-sobre', titulo: 'Sobre o projeto', descricao: 'Arquitetura, provas e decisões, dentro do próprio site.' });
  });

  test('Tema claro', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'owner', 'light');
    await page.goto('/monitor');
    await skipTour(page);
    await expect(page.getByTestId('valve-pill')).toHaveText(/Válvula desligada/);
    await settle(page, 2_000);
    await snap(page, info, ctx, { arquivo: '90-monitor-tema-claro', titulo: 'Monitor no tema claro', descricao: 'O mesmo Monitor no tema claro.' });
  });
});

// ---------------------------------------------------------------- convidado

test.describe('Convidado', () => {
  test('Monitor do convidado', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'guest');
    await page.goto('/monitor');
    await settle(page, 1_000);
    await snap(page, info, ctx, { arquivo: '80-convidado-tour', titulo: 'Convidado: boas-vindas', descricao: 'Na primeira entrada, o convidado recebe um tour curto do que pode fazer.' });
    await skipTour(page);
    await settle(page, 1_500);
    await snap(page, info, ctx, { arquivo: '81-convidado-monitor', titulo: 'Convidado: Monitor', descricao: 'O convidado vê a estação e pode regar por pouco tempo; não vê o nome do local nem dados pessoais.' });
  });

  test('Configurações do convidado', async ({ page, context }, info) => {
    const ctx = await setup(context, page, 'guest');
    await page.goto('/settings');
    await skipTour(page);
    await settle(page);
    await snap(page, info, ctx, { arquivo: '82-convidado-config', titulo: 'Convidado: Configurações', descricao: 'Para o convidado, as configurações são só leitura.' });
  });
});
