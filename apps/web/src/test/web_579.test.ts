/**
 * Testes da 5.79.0: Configurações em abas (UX-19), títulos sem jargão (UX-20), Leituras em tabela
 * no computador (UX-21), tela inicial mais limpa (UX-22), card do display sem mensagem
 * contraditória (UX-23) e resumo só leitura do convidado (UX-24). Pedido do titular, 11/12/2026.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  SETTINGS_ANCHOR_TAB,
  formatSendInterval,
  nextSettingsTabIndex,
  parseSettingsTab,
  settingsHref,
  visibleSettingsTabs,
} from '../features/station-settings/model/settingsTabs';
import { isFirmwareAtLeast } from '../features/station-settings/components/LocalControlsCard';
import { readSavedReadingsView, saveReadingsView, showFirmwareAt, READINGS_VIEW_STORAGE_KEY } from '../features/telemetry/model/readingsView';
import { translateOtaStatus } from '../features/events/model/event.types';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '').replace(/\{\/\*[\s\S]*?\*\/\}/g, '');

describe('WEB-579 UX-19: Configurações em abas', () => {
  it('WEB-579-01 titular vê 5 abas; convidado não vê a aba Convidado', () => {
    expect(visibleSettingsTabs(false).map((t) => t.id)).toEqual(['rega', 'local', 'estacao', 'firmware', 'convidado']);
    expect(visibleSettingsTabs(true).map((t) => t.id)).not.toContain('convidado');
  });

  it('WEB-579-02 aba da URL: desconhecida ou proibida cai em Rega', () => {
    expect(parseSettingsTab('firmware', false)).toBe('firmware');
    expect(parseSettingsTab(null, false)).toBe('rega');
    expect(parseSettingsTab('<script>', false)).toBe('rega');
    expect(parseSettingsTab('convidado', true)).toBe('rega');
  });

  it('WEB-579-03 links: Rega sem parâmetro; outras com ?aba=', () => {
    expect(settingsHref('rega')).toBe('/settings');
    expect(settingsHref('firmware')).toBe('/settings?aba=firmware');
  });

  it('WEB-579-04 as âncoras antigas do sininho apontam para a aba onde o cartão mora', () => {
    expect(SETTINGS_ANCHOR_TAB).toEqual({ 'tempo-padrao-rega': 'rega', localizacao: 'local', 'display-botoes': 'estacao', firmware: 'firmware' });
    const notif = src('features/notifications/model/notifications.ts');
    expect(notif).not.toMatch(/to: '\/settings'/);
    expect(notif).toContain("to: settingsHref('firmware'), label: 'Atualizar firmware', anchors: ['firmware']");
    expect(notif).toContain("to: settingsHref('estacao'), label: 'Ver display e botões', anchors: ['display-botoes']");
    expect(src('features/irrigation/components/ValveControlCard.tsx')).toContain("to={settingsHref('rega')}");
    const page = src('pages/SettingsPage.tsx');
    expect(page).toContain('<div id="firmware" className="scroll-mt-40">');
    expect(page).toContain('<div id="localizacao" className="scroll-mt-40">');
    expect(page).toContain('<div id="display-botoes" className="scroll-mt-40">');
  });

  it('WEB-579-05 abas acessíveis: tablist, tab com aria-selected/aria-controls e setas circulares', () => {
    const page = src('pages/SettingsPage.tsx');
    for (const t of ['role="tablist"', 'role="tab"', 'aria-selected={on}', 'aria-controls={settingsPanelId(t.id)}', 'role="tabpanel"']) expect(page).toContain(t);
    expect(nextSettingsTabIndex(4, 'ArrowRight', 5)).toBe(0);
    expect(nextSettingsTabIndex(0, 'ArrowLeft', 5)).toBe(4);
    expect(nextSettingsTabIndex(2, 'End', 5)).toBe(4);
    expect(nextSettingsTabIndex(2, 'a', 5)).toBe(2);
  });
});

describe('WEB-579 UX-20: títulos em português simples', () => {
  it('WEB-579-06 sem jargão nos títulos dos cartões e no menu', () => {
    const textos = [
      'features/station-settings/components/DemoAccessManagerCard.tsx',
      'features/firmware-update/components/OtaExecutivePanel.tsx',
      'features/station-settings/components/NvsCalibrationCard.tsx',
      'features/station-settings/components/OperationalSettingsCard.tsx',
      'pages/SettingsPage.tsx',
      'app/layouts/AppShell.tsx',
    ].map((p) => semComentarios(src(p))).join('\n');
    for (const j of ['Zero-Credential', 'Painel Executivo', 'Dual-Bank OTA', 'Flash NVS ESP32', 'Instant Wakeup', 'Graceful Drain', 'Lock ACID', 'Stress Test', 'Configurações & OTA', 'Zero-Trust Ativa', 'Delta ADC']) {
      expect(textos).not.toContain(j);
    }
    expect(textos).toContain('Acesso de convidado');
    expect(textos).toContain('Atualização do firmware');
    expect(textos).toContain('Sensor de solo e envio de leituras');
  });

  it('WEB-579-07 as 4 etapas do firmware ficam fechadas, e abertas durante uma atualização ou erro', () => {
    const ota = src('features/firmware-update/components/OtaExecutivePanel.tsx');
    // v5.80.1 (UX-30): virou botão com estado; abre sozinho durante a atualização ou erro
    expect(ota).toContain("const otaInProgress = stateTone === 'active' || stateTone === 'error';");
    expect(ota).toContain('useState(otaInProgress)');
    expect(ota).toContain('Como a atualização funciona (4 etapas)');
    expect(translateOtaStatus('idle')).toBe('Parada');
  });
});

describe('WEB-579 UX-21: histórico de leituras', () => {
  it('WEB-579-08 a visão escolhida é lembrada; valor estranho é ignorado', () => {
    const mem = new Map<string, string>();
    const st = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => { mem.set(k, v); } };
    expect(readSavedReadingsView(st)).toBeNull();
    saveReadingsView('cards', st);
    expect(mem.get(READINGS_VIEW_STORAGE_KEY)).toBe('cards');
    expect(readSavedReadingsView(st)).toBe('cards');
    mem.set(READINGS_VIEW_STORAGE_KEY, 'tudo');
    expect(readSavedReadingsView(st)).toBeNull();
    expect(readSavedReadingsView({ getItem: () => { throw new Error('bloqueado'); } })).toBeNull();
  });

  it('WEB-579-09 firmware só na 1ª linha e quando muda', () => {
    const rows = [{ fw: '5.33.0' }, { fw: '5.33.0' }, { fw: '5.32.2' }, { fw: '5.32.2' }, { fw: null }];
    expect(rows.map((_, i) => showFirmwareAt(rows, i))).toEqual([true, false, true, false, false]);
  });
});

describe('WEB-579 UX-22/23: tela inicial e card do display', () => {
  it('WEB-579-10 chuva sem valor bruto do sensor; previsão indisponível em uma linha; saúde 2×2', () => {
    const grid = semComentarios(src('features/telemetry/components/SensorSummaryGrid.tsx'));
    expect(grid).not.toContain('ADC Chuva');
    expect(grid).not.toContain('Edge Rain Interlock');
    expect(grid).toContain("'Sem chuva'");
    const banner = src('features/weather/components/WeatherSummaryBanner.tsx');
    expect(banner).toContain('Previsão do tempo indisponível agora.');
    expect(banner).not.toContain('Open-Meteo temporariamente');
    expect(src('features/telemetry/components/StationHealthCard.tsx')).toContain('className="grid grid-cols-2 gap-2" data-testid="health-tiles"');
  });

  it('WEB-579-11 comparação de versão do firmware', () => {
    expect(isFirmwareAtLeast('5.32.2', '5.27.0')).toBe(true);
    expect(isFirmwareAtLeast('5.27.0', '5.27.0')).toBe(true);
    expect(isFirmwareAtLeast('v5.27.1', '5.27.0')).toBe(true);
    expect(isFirmwareAtLeast('5.26.9', '5.27.0')).toBe(false);
    expect(isFirmwareAtLeast('5.100.0', '5.27.0')).toBe(true);
    expect(isFirmwareAtLeast('', '5.27.0')).toBe(false);
    expect(isFirmwareAtLeast(null, '5.27.0')).toBe(false);
    expect(isFirmwareAtLeast('abc', '5.27.0')).toBe(false);
  });

  it('WEB-579-12 firmware novo sem estado da tela: "aguardando", não "atualize"', () => {
    const card = src('features/station-settings/components/LocalControlsCard.tsx');
    expect(card).toContain('isFirmwareAtLeast(telemetry?.fw, LOCAL_CONTROLS_MIN_FW) ? (');
    expect(card).toContain('A estação ainda não informou o estado da tela.');
  });
});

describe('WEB-579 UX-24: convidado em Configurações', () => {
  it('WEB-579-13 convidado vê só o resumo (sem cartões de ajuste nem passe)', () => {
    const page = src('pages/SettingsPage.tsx');
    const guestBranch = page.slice(page.indexOf('if (isDemoUser) {'), page.indexOf('const tabs = visibleSettingsTabs(false)'));
    expect(guestBranch).toContain('<GuestSettingsSummary device={selectedDevice} />');
    for (const c of ['OtaExecutivePanel', 'NvsCalibrationCard', 'DemoAccessManagerCard', 'StationLocationCard', 'OperationalSettingsCard', 'LocalControlsCard']) {
      expect(guestBranch).not.toContain(c);
    }
  });

  it('WEB-579-14 resumo do convidado sem nome do local, coordenadas ou dados do passe', () => {
    const s = semComentarios(src('features/station-settings/components/GuestSettingsSummary.tsx'));
    for (const proibido of ['locationLabel', 'latitude', 'longitude', 'demo', 'token']) expect(s).not.toContain(proibido);
    expect(formatSendInterval(30000)).toBe('30 s');
    expect(formatSendInterval(600000)).toBe('10 min');
    expect(formatSendInterval(5400000)).toBe('1 h 30 min');
    expect(formatSendInterval(undefined)).toBe('não informado');
  });
});
