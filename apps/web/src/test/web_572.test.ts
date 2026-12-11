/**
 * Testes da 5.72.0 (UX-01 a UX-07): telas mais enxutas, pedidas pelo titular em 11/12/2026.
 * - UX-01: linha da válvula sem a latência do ACK; com a válvula aberta, "Regando até HH:MM:SS".
 * - UX-02: display com um botão só (Acender 5 min / Apagar) e o padrão numa chave liga/desliga.
 * - UX-03: saúde da estação compacta; o que não está verde aparece com o card fechado.
 * - UX-04: "Agora na estação" numa faixa fina também no computador.
 * - UX-05: cards de sensor menores; o clique abre o gráfico daquele sensor.
 * - UX-07 / SEC-UI-01: sem jargão nem nomes internos na tela inicial.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { resolveValveStatusLine } from '../features/irrigation/components/valveControlView';
import { isDisplayEffectivelyOn } from '../features/telemetry/model/localControls';
import type { StationLocalControls } from '../features/telemetry/model/telemetry.types';
import { StationHealthCard } from '../features/telemetry/components/StationHealthCard';
import { SensorSummaryGrid } from '../features/telemetry/components/SensorSummaryGrid';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import { DISPLAY_ON_MINUTES } from '../features/station-settings/components/LocalControlsCard';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

const SENSORS = {
  air_temp: '22.30', air_humidity: '68.66', soil_moisture: 39, soil_raw: 1362, soil_fault: false,
  light_level: 0, rain_raw: 4095, rain_pct: 0, rain_detected: false, uv_index: '0.00', pressure_hpa: '1004.03',
};
function sys(extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    fw: '5.32.2', part: 'app0', schema: 3, health: 'ok', uptime_s: 183, heap: 45784, rssi: -58,
    boot_count: 2487, reset_reason: 'poweron', tele_int_ms: 30000, soil_dry: 1487, soil_wet: 1167,
    ack_outbox_free: 7, ack_outbox_fault: false, flood_rejects: 0, nvs_free: 310,
    sd_ok: true, rtc_ok: true, aht_ok: true, soil_fault: false, sd_free_mb: 229, sd_used_pct: 3, hist_days: 158,
    valve_state: 0, battery_present: false, pending_bytes: 0,
    ...extra,
  };
}
const item = (s: Record<string, unknown>) =>
  parseTelemetryItem({ device_id: 'ESP32-AgroSmart-Station-V5', timestamp: 1796958503, telemetry_seq: 255094, sensors: SENSORS, sys: s });

const base = { isBusy: false, isOnline: true, otaActive: false, confirmationUncertain: false, feedback: null, formatTime: () => '00:09:30' };

describe('UX-01 — linha de status da válvula', () => {
  it('WEB-572-01 válvula aberta com prazo conhecido: "Regando até", sem latência', () => {
    const l = resolveValveStatusLine({ ...base, lastConfirmation: { action: 'ligar', atMs: 0 }, isValveOpen: true, valveEndsAtMs: 1 });
    expect(l).toEqual({ tone: 'success', text: 'Regando até 00:09:30.' });
  });

  it('WEB-572-02 aberta pela agenda: diz que é a agenda; sem prazo cai na última confirmação', () => {
    expect(resolveValveStatusLine({ ...base, lastConfirmation: null, isValveOpen: true, valveEndsAtMs: 1, isLockedBySchedule: true }).text)
      .toBe('Regando até 00:09:30 (agenda).');
    expect(resolveValveStatusLine({ ...base, lastConfirmation: { action: 'ligar', atMs: 0 }, isValveOpen: true, valveEndsAtMs: null }).text)
      .toBe('Rega confirmada pela estação às 00:09:30.');
  });

  it('WEB-572-03 erros continuam na frente do "Regando até"; durante a espera não muda', () => {
    expect(resolveValveStatusLine({ ...base, isOnline: false, lastConfirmation: null, isValveOpen: true, valveEndsAtMs: 1 }).tone).toBe('error');
    const busy = resolveValveStatusLine({ ...base, isBusy: true, lastConfirmation: null, isValveOpen: true, valveEndsAtMs: 1 });
    expect(busy.text).not.toContain('Regando até');
  });

  it('WEB-572-04 card: sem cronômetro de latência e sem o aviso fixo de vazão (foi para o glossário)', () => {
    const card = src('features/irrigation/components/ValveControlCard.tsx');
    expect(card).not.toContain('latencyMs');
    expect(card).not.toContain('performance.now()');
    expect(card).not.toContain('A vazão de água não é monitorada');
    expect(src('shared/glossary.ts')).toContain('A vazão de água não é medida');
  });
});

describe('UX-02 — display com um botão só', () => {
  const lc = (over: Partial<StationLocalControls> = {}): StationLocalControls => ({
    displayOn: true, displayDefaultOn: false, displayLeftS: 300, btnIrrigMin: 5, btnFault: 0, displayTapIgnored: 0, displayPauses: 0, ...over,
  });

  it('WEB-572-05 acesa com prazo: ligada; prazo vencido pela idade da leitura: apagada (no padrão apagado)', () => {
    expect(isDisplayEffectivelyOn(lc(), 10)).toBe(true);
    expect(isDisplayEffectivelyOn(lc(), 400)).toBe(false);
    expect(isDisplayEffectivelyOn(lc({ displayDefaultOn: true }), 400)).toBe(true);
    expect(isDisplayEffectivelyOn(lc({ displayLeftS: 0 }), 9999)).toBe(true);
    expect(isDisplayEffectivelyOn(lc({ displayOn: false }), 0)).toBe(false);
  });

  it('WEB-572-06 card: um botão que alterna, 5 min como o toque físico, chave acessível para o padrão', () => {
    const card = src('features/station-settings/components/LocalControlsCard.tsx');
    expect(DISPLAY_ON_MINUTES).toBe(5);
    expect(card).toContain('data-testid="display-toggle"');
    expect(card).toContain('aria-pressed={screenOn}');
    expect(card).toContain('role="switch"');
    expect(card).toContain('aria-checked={defaultOn}');
    expect(card).not.toContain('Ligar 30 min');
    expect(card).not.toContain("'on30'");
    expect(card).toContain("displayMinutes: DISPLAY_ON_MINUTES");
  });
});

describe('UX-03 — saúde da estação compacta', () => {
  const render = (s: Record<string, unknown>) =>
    renderToStaticMarkup(createElement(StationHealthCard, { telemetry: item(s), timezoneOffset: -3 }));

  it('WEB-572-07 tudo verde: resumo "Tudo certo" com Wi-Fi, cartão e fila; detalhes fechados', () => {
    const html = render(sys());
    expect(html).toContain('Tudo certo');
    expect(html).toContain('3% usado'); // v5.73.0: em quadros (Wi-Fi, Cartão, Fila de envio, Firmware)
    expect(html).toContain('em dia');
    expect(html).toContain('aria-expanded="false"');
    expect(html).toMatch(/<div id="[^"]+" hidden=""/);
    expect(html).not.toContain('data-testid="health-attention"');
  });

  it('WEB-572-08 cartão com erro: aparece com o card fechado (alerta nunca fica escondido)', () => {
    const html = render(sys({ sd_ok: false }));
    expect(html).toContain('Atenção:');
    expect(html).toContain('data-testid="health-attention"');
    expect(html).toContain('Cartão MicroSD indisponível'); // o alerta de hardware já fala do cartão (sem repetir)
  });

  it('WEB-572-09 detalhes técnicos dentro do próprio card (v5.73.0: sem janela à parte)', () => {
    const card = src('features/telemetry/components/StationHealthCard.tsx');
    expect(card).toContain('<StationTechDetails');
    expect(card).not.toContain('FreeRtosInspectModal');
    expect(card).not.toContain('Inspecionar RAM & FreeRTOS');
    expect(card).toContain('aria-controls={detailsId}');
  });
});

describe('UX-04/05/07 — Monitor mais enxuto', () => {
  it('WEB-572-10 cards de sensor: sem gráfico rápido, cada um leva à página de gráficos da sua série', () => {
    const html = renderToStaticMarkup(
      createElement(MemoryRouter, null, createElement(SensorSummaryGrid, {
        telemetry: item(sys()), isLoading: false, capabilities: ['air', 'soil', 'rain', 'uv'], targetSoilMoisture: 60,
      })),
    );
    expect(html).toContain('href="/charts?serie=soil"');
    expect(html).toContain('href="/charts?serie=temp"');
    expect(html).not.toContain('xl:grid-cols-6'); // v5.73.0: 2 linhas de 3
  });

  it('WEB-572-11 gráficos: série da URL só vale se existir na lista (nada de texto livre)', () => {
    const chart = src('features/telemetry/components/TelemetryChartCard.tsx');
    expect(chart).toContain('initialSeries && SENSOR_SERIES.some((c) => c.key === initialSeries) ? [initialSeries] : [\'soil\']');
    expect(src('pages/ChartsPage.tsx')).toContain("initialSeries={searchParams.get('serie')}");
  });

  it('WEB-572-12 "Agora na estação": faixa fina em todas as telas, detalhes só ao abrir', () => {
    const card = src('features/monitor/components/StationNowCard.tsx');
    expect(card).toContain('lg:flex-row');
    expect(card).not.toContain('lg:hidden');
    expect(card).not.toContain('hidden lg:grid');
  });
});
