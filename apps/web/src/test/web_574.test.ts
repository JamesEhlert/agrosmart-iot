/**
 * Testes da 5.74.0: retorno do titular depois da 5.72.0/5.73.0 (11/12/2026).
 * - UX-08: sensores em 2 linhas de 3; o clique abre o gráfico rápido das últimas 24 h.
 * - UX-09: saúde da estação num card só (sem a janela técnica à parte).
 * - UX-10: previsão diz que é do local da estação; o nome do local só o titular vê.
 * - UX-11: na tela inicial, atalhos de tempo (30 s, 1, 5, 10, 15 min) só para aquela rega.
 */
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { parseDeviceFromFirestore } from '../features/devices/model/device.schema';
import { manualShortcuts } from '../features/irrigation/model/manualDuration';
import { SensorSummaryGrid } from '../features/telemetry/components/SensorSummaryGrid';
import { StationHealthCard } from '../features/telemetry/components/StationHealthCard';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import {
  QUICK_CHART_POINTS,
  QUICK_CHART_STALE_MS,
  QUICK_CHART_WINDOW_MS,
  formatQuickValue,
  quickChartQueryKey,
  quickChartStats,
} from '../features/telemetry/model/quickChart';
import { STATION_PLACE_FALLBACK, STATION_PLACE_GUEST, stationPlaceLabel } from '../features/weather/model/stationPlace';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

const SENSORS = {
  air_temp: '22.30', air_humidity: '68.66', soil_moisture: 39, soil_raw: 1362, soil_fault: false,
  light_level: 0, rain_raw: 4095, rain_pct: 0, rain_detected: false, uv_index: '0.00', pressure_hpa: '1004.03',
};
const SYS = {
  fw: '5.32.2', part: 'app0', schema: 3, health: 'ok', uptime_s: 183, heap: 45784, rssi: -58,
  boot_count: 2487, reset_reason: 'poweron', tele_int_ms: 30000, soil_dry: 1487, soil_wet: 1167,
  ack_outbox_free: 7, ack_outbox_fault: false, flood_rejects: 0, nvs_free: 310,
  sd_ok: true, rtc_ok: true, aht_ok: true, soil_fault: false, sd_free_mb: 229, sd_used_pct: 3, hist_days: 158,
  valve_state: 0, battery_present: false, pending_bytes: 0,
};
const tel = (extra: Record<string, unknown> = {}) =>
  parseTelemetryItem({ device_id: 'ESP32-AgroSmart-Station-V5', timestamp: 1796958503, telemetry_seq: 1, sensors: SENSORS, sys: { ...SYS, ...extra } });

describe('WEB-574 UX-08: sensores em 2 linhas e gráfico rápido de 24 h', () => {
  it('WEB-574-14 com o gráfico rápido, os cards viram botões (sem trocar de página)', () => {
    const chamadas: string[] = [];
    const html = renderToStaticMarkup(
      createElement(MemoryRouter, null, createElement(SensorSummaryGrid, {
        telemetry: tel(), isLoading: false, capabilities: ['air', 'soil', 'rain', 'uv'], targetSoilMoisture: 60,
        onOpenChart: (k: string) => chamadas.push(k),
      })),
    );
    expect(html).not.toContain('href="/charts');
    expect(html).toContain('Ver as últimas 24 horas');
    expect(html).toContain('grid grid-cols-2 sm:grid-cols-3 gap-2.5');
    expect(html).not.toContain('xl:grid-cols-6');
  });

  it('WEB-574-15 uma consulta de 24 h por estação serve aos 6 sensores e vale 5 min', () => {
    expect(QUICK_CHART_WINDOW_MS).toBe(24 * 3600 * 1000);
    expect(QUICK_CHART_POINTS).toBe(144);
    expect(QUICK_CHART_STALE_MS).toBe(5 * 60 * 1000);
    expect(quickChartQueryKey('est-1')).toEqual(['telemetry', 'last-24h', 'est-1']);
    const dlg = src('features/telemetry/components/SensorQuickChartDialog.tsx');
    expect(dlg).toContain('queryKey: quickChartQueryKey(deviceId)');
    expect(dlg).toContain('downsample: QUICK_CHART_POINTS');
    expect(dlg).toContain('/charts?serie=');
  });

  it('WEB-574-16 mínimo, média e máximo só das leituras válidas', () => {
    const itens = [{ v: 10, ok: true }, { v: 30, ok: true }, { v: 999, ok: false }, { v: 20, ok: true }];
    expect(quickChartStats(itens, (i) => i.ok, (i) => i.v)).toEqual({ count: 3, min: 10, max: 30, avg: 20 });
    expect(quickChartStats(itens, () => false, (i) => i.v)).toEqual({ count: 0, min: null, max: null, avg: null });
    expect(formatQuickValue(22.44, '°C')).toBe('22,4 °C');
    expect(formatQuickValue(68.6, '%')).toBe('69 %');
    expect(formatQuickValue(null, '%')).toBe('--');
  });

  it('WEB-574-17 a janela carrega sob demanda (o ECharts fica fora do pacote inicial)', () => {
    const page = src('pages/MonitorPage.tsx');
    expect(page).toContain("lazy(() => import('../features/telemetry/components/SensorQuickChartDialog'))");
    expect(page).toContain('onOpenChart={setQuickChartKey}');
    expect(page).not.toMatch(/^import .*SensorQuickChartDialog/m);
  });
});

describe('WEB-574 UX-09: saúde da estação num card só', () => {
  it('WEB-574-18 resumo com 4 quadros e detalhes técnicos dentro do card, fechados', () => {
    const html = renderToStaticMarkup(createElement(StationHealthCard, { telemetry: tel(), timezoneOffset: -3 }));
    for (const k of ['Wi-Fi', 'Cartão', 'Fila de envio', 'Firmware', 'v5.32.2']) expect(html).toContain(k);
    expect(html).toContain('Ver todos os detalhes');
    expect(html).toContain('data-testid="health-tech"');
    expect(html).toMatch(/<div id="[^"]+" hidden=""/);
    expect(html).not.toContain('Inspeção de telemetria');
    expect(existsSync(resolve(__dirname, '../features/telemetry/components/FreeRtosInspectModal.tsx'))).toBe(false);
  });

  it('WEB-574-19 detalhes técnicos sem jargão e sem a tensão da bateria', () => {
    const full = src('features/telemetry/components/StationTechDetails.tsx');
    const t = full.slice(full.indexOf('*/') + 2); // só o código (o cabeçalho conta a história)
    expect(t).not.toMatch(/battery(Voltage|Pct)/);
    expect(t).not.toMatch(/FreeRTOS|mTLS|Write-Ahead/);
  });
});

describe('WEB-574 UX-10: previsão do local da estação', () => {
  it('WEB-574-20 titular vê o nome que salvou; convidado só a região aproximada', () => {
    expect(stationPlaceLabel('Jardim de casa', false)).toBe('Jardim de casa');
    expect(stationPlaceLabel('', false)).toBe(STATION_PLACE_FALLBACK);
    expect(stationPlaceLabel('Jardim de casa', true)).toBe(STATION_PLACE_GUEST);
    expect(stationPlaceLabel('x'.repeat(80), false)).toHaveLength(60);
  });

  it('WEB-574-21 o nome do local vem só de settings.location_label (texto até 60)', () => {
    const d = parseDeviceFromFirestore({ settings: { location_label: '  Jardim de casa  ' } }, 'est-1');
    expect(d.settings.locationLabel).toBe('Jardim de casa');
    expect(parseDeviceFromFirestore({ settings: { location_label: 42 } }, 'est-1').settings.locationLabel).toBe('');
    expect(src('features/devices/api/deviceRepository.ts')).toContain("'settings.location_label'");
    // a projeção do convidado (SendCommand) não copia o nome
    const demo = readFileSync(resolve(__dirname, '..', '..', '..', 'backend/LambdasFuncs/AgroSmart_V5_SendCommand/sendcommand/demo_view.py'), 'utf8');
    expect(demo).not.toContain('location_label');
  });

  it('WEB-574-22 banner e janela dizem de onde é a previsão', () => {
    const banner = src('features/weather/components/WeatherSummaryBanner.tsx');
    expect(banner).toContain('Previsão do local da estação');
    expect(banner).toContain('stationPlaceLabel(locationLabel, isDemoUser)');
    const modal = src('features/weather/components/WeatherForecastModal.tsx');
    expect(modal).toContain('não de onde você está agora');
    expect(modal).toContain('{placeLabel}');
    const rules = readFileSync(resolve(__dirname, '..', '..', 'firestore.rules'), 'utf8');
    expect(rules).toMatch(/location_label is string && s\.location_label\.size\(\) <= 60/);
  });
});

describe('WEB-574 UX-11: atalhos de tempo na tela inicial', () => {
  it('WEB-574-23 atalhos 30 s, 1, 5, 10 e 15 min; o padrão entra na lista quando é outro', () => {
    expect(manualShortcuts(300, false).map((o) => o.label)).toEqual(['30 s', '1 min', '5 min', '10 min', '15 min']);
    expect(manualShortcuts(300, false).find((o) => o.isDefault)?.seconds).toBe(300);
    const comPadrao = manualShortcuts(45, false);
    expect(comPadrao.map((o) => o.seconds)).toEqual([30, 45, 60, 300, 600, 900]);
    expect(comPadrao.find((o) => o.isDefault)?.label).toBe('45 s');
  });

  it('WEB-574-24 convidado: atalhos acima de 5 min aparecem desabilitados', () => {
    const demo = manualShortcuts(300, true);
    expect(demo.filter((o) => o.allowed).map((o) => o.seconds)).toEqual([30, 60, 300]);
    expect(demo.filter((o) => !o.allowed).map((o) => o.seconds)).toEqual([600, 900]);
  });

  it('WEB-574-25 sem seletor deslizante na tela inicial; o atalho vale só para aquela rega', () => {
    const card = src('features/irrigation/components/ValveControlCard.tsx');
    expect(card).not.toContain('ManualDurationPicker');
    expect(card).toContain('data-testid="valve-shortcuts"');
    expect(card).toContain('if (wasInactiveRef.current && !selectorInactive) setSelectedSeconds(defaultSeconds);');
    expect(card).toContain('mudar em Configurações');
    // o ajuste fino continua em Configurações
    expect(src('features/station-settings/components/OperationalSettingsCard.tsx')).toContain('<ManualDurationPicker');
  });
});
