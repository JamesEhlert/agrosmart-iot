/**
 * Web v5.90.0 — WEB-CRASH-SLOW-01: travamentos repetidos da estação (`sys.crash_slow`, firmware 5.35.2+).
 *
 * O firmware soma 1 a cada reinício anormal e tira 1 a cada 12 h sem travar; a partir do nível 5
 * (teto 8) manda `health: "alert"`. Antes o site mostrava só "alerta geral no autodiagnóstico".
 * Aqui a telemetria é lida e o card de saúde é montado de verdade.
 */
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import {
  CRASH_SLOW_ALERT_LEVEL,
  CRASH_SLOW_MAX_LEVEL,
  describeCrashSlow,
  describeRecovery,
} from '../features/telemetry/model/stationStorage';
import { StationHealthCard } from '../features/telemetry/components/StationHealthCard';

const SENSORS = {
  air_temp: '24.10', air_humidity: '61.00', soil_moisture: 48, soil_raw: 2100, soil_fault: false,
  rain_raw: 4095, rain_pct: 0, rain_detected: false, pressure_hpa: '1012.4',
};

function sys(extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    fw: '5.35.3', part: 'app0', schema: 3, health: 'ok', uptime_s: 5400, heap: 61000, rssi: -62,
    boot_id: 'AAAAAAAAAAAAAAAA', boot_count: 12, session_seq: 1, reset_reason: 'task_wdt', ts_source: 'ntp',
    sd_ok: true, rtc_ok: true, aht_ok: true, soil_fault: false, sd_free_mb: 229, sd_used_pct: 3, hist_days: 30,
    ...extra,
  };
}

function item(extra: Record<string, unknown> = {}) {
  return parseTelemetryItem({
    device_id: 'ESP32-Exemplo', timestamp: 1798000000, telemetry_seq: 10, sensors: SENSORS, sys: sys(extra),
  });
}

const GENERIC = 'A estação reportou estado de alerta geral no autodiagnóstico embarcado.';

describe('WEB-CRASH-SLOW-01: travamentos repetidos', () => {
  it('os números são os do firmware (alerta em 5, teto em 8)', () => {
    expect(CRASH_SLOW_ALERT_LEVEL).toBe(5);
    expect(CRASH_SLOW_MAX_LEVEL).toBe(8);
  });

  it('campo ausente (firmware antigo ou nível 0) vale 0 e não cria alerta nem linha no card', () => {
    const t = item();
    expect(t.recovery.crashSlow).toBe(0);
    expect(t.hardwareAlerts).toEqual([]);
    expect(describeRecovery(t.recovery)).toBeNull();
  });

  it('nível 5 com health=alert: o alerta diz o que houve e o que fazer, no lugar do texto genérico', () => {
    const t = item({ health: 'alert', crash_slow: 5 });
    expect(t.hasHardwareFault).toBe(true);
    expect(t.hardwareAlerts).toEqual([describeCrashSlow(5)]);
    expect(t.hardwareAlerts).not.toContain(GENERIC);
    expect(t.hardwareAlerts[0]).toContain('nível 5 de 8');
    expect(t.hardwareAlerts[0]).toContain('continua regando');
    expect(t.hardwareAlerts[0]).toContain('fonte de energia');
  });

  it('abaixo do nível de alerta não há alerta; o card de saúde mostra o nível como histórico, sem tom de aviso', () => {
    const t = item({ crash_slow: 3 });
    expect(t.hardwareAlerts).toEqual([]);
    const r = describeRecovery(t.recovery);
    expect(r?.tone).toBe('ok');
    expect(r?.items).toEqual(['Travamentos recentes: nível 3 de 8 (alerta a partir de 5; cai 1 a cada 12 h sem travar)']);
  });

  it('em alerta o card de saúde muda o tom e diz que o nível cai com o tempo', () => {
    const r = describeRecovery(item({ health: 'alert', crash_slow: 6 }).recovery);
    expect(r?.tone).toBe('warn');
    expect(r?.items[0]).toBe('Travamentos repetidos: nível 6 de 8 (em alerta; cai 1 a cada 12 h sem travar)');
  });

  it('valor acima do teto é mostrado como o teto; lixo e negativo valem 0', () => {
    expect(item({ health: 'alert', crash_slow: 200 }).hardwareAlerts[0]).toContain('nível 8 de 8');
    expect(describeCrashSlow(7.9)).toContain('nível 7 de 8');
    expect(item({ crash_slow: 'abc' }).recovery.crashSlow).toBe(0);
    expect(item({ crash_slow: -4 }).recovery.crashSlow).toBe(0);
    expect(item({ crash_slow: null }).recovery.crashSlow).toBe(0);
  });

  it('health=alert sem crash_slow e sem outra causa conhecida continua com o texto genérico', () => {
    expect(item({ health: 'alert' }).hardwareAlerts).toEqual([GENERIC]);
  });

  it('o alerta de travamentos convive com outro defeito (os dois aparecem)', () => {
    const t = item({ health: 'alert', crash_slow: 5, aht_ok: false });
    expect(t.hardwareAlerts).toHaveLength(2);
    expect(t.hardwareAlerts).toContain(describeCrashSlow(5));
  });

  it('o card de saúde montado mostra o alerta e a linha do autodiagnóstico', () => {
    const html = renderToStaticMarkup(
      createElement(StationHealthCard, { telemetry: item({ health: 'alert', crash_slow: 5 }), timezoneOffset: -3 }),
    );
    expect(html).toContain('travamento várias vezes');
    expect(html).toContain('data-testid="health-recovery"');
    expect(html).toContain('Travamentos repetidos: nível 5 de 8');
  });
});
