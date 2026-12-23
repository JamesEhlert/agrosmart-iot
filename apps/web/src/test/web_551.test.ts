/**
 * Testes da 5.51.0: cartão "Agora na estação" (Monitor) e eventos no fuso em que
 * aconteceram (`station_tz_offset`, Scheduler_Logic v5.29.0+).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { assessStationNow, formatTz, stationHHMM, type StationNowInput } from '../features/monitor/model/stationNow';
import { eventTimezone, parseActivityLogFromFirestore, parseStationTzOffset } from '../features/events/model/event.types';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
// 2026-12-01 02:00Z = 23:00 de 30/11 em UTC−3
const AGORA = Date.UTC(2026, 11, 1, 2, 0, 0);

const base: StationNowInput = {
  isOnline: true,
  freshness: 'fresh',
  hasTelemetry: true,
  soilMoisture: 40,
  soilFault: false,
  rainDetected: false,
  targetMoisture: 60,
  valveOpen: false,
  valvePending: false,
  valveEndsAt: null,
  otaInProgress: false,
  enableWeatherControl: false,
  nextRun: { whenText: 'amanhã 06:00', relText: 'em 7 h', label: 'Rega manhã' },
  nowMs: AGORA,
  tzOffset: -3,
};

describe('WEB-551 Agora na estação', () => {
  it('WEB-551-01 tudo certo: frase, relógio da estação e resumos', () => {
    const v = assessStationNow(base);
    expect(v.level).toBe('ok');
    expect(v.headline).toBe('Tudo certo');
    expect(v.clock).toEqual({ time: '23:00', tz: 'UTC−3' });
    expect(v.valve.title).toBe('Fechada');
    expect(v.soil).toMatchObject({ title: '40%', belowTarget: true });
    expect(v.soil.detail).toContain('a próxima rega irriga');
    expect(v.next).toEqual({ title: 'amanhã 06:00', detail: 'em 7 h · Rega manhã' });
  });

  it('WEB-551-02 o problema mais grave vence (offline > leitura antiga > OTA > sensores)', () => {
    expect(assessStationNow({ ...base, isOnline: false, soilFault: true }).headline).toBe('Estação offline');
    expect(assessStationNow({ ...base, freshness: 'stale' }).level).toBe('problem');
    expect(assessStationNow({ ...base, otaInProgress: true, rainDetected: true }).headline).toBe('Atualização em andamento');
    expect(assessStationNow({ ...base, soilFault: true, rainDetected: true }).headline).toBe('Sensor de solo com falha');
    expect(assessStationNow({ ...base, rainDetected: true }).headline).toBe('Chuva detectada');
    expect(assessStationNow({ ...base, freshness: 'delayed' }).level).toBe('attention');
    expect(assessStationNow({ ...base, hasTelemetry: false, soilMoisture: null }).headline).toBe('Leitura atrasada');
  });

  it('WEB-551-03 frases seguem o agendador: solo na meta pula a rega; previsão pode cancelar', () => {
    const v = assessStationNow({ ...base, soilMoisture: 75, enableWeatherControl: true });
    expect(v.soil).toMatchObject({ title: '75%', belowTarget: false });
    expect(v.soil.detail).toContain('a próxima rega é pulada');
    expect(v.next.detail).toContain('pode ser cancelada por chuva prevista');
    expect(assessStationNow({ ...base, soilFault: true }).soil.title).toBe('Falha no sensor');
    expect(assessStationNow({ ...base, nextRun: null }).next).toEqual({ title: 'Nenhuma', detail: 'nenhuma rotina ativa' });
  });

  it('WEB-551-04 rega em andamento mostra o fim no horário da estação (inclusive em outro fuso)', () => {
    const fim = new Date(Date.UTC(2026, 11, 1, 2, 4, 30));
    const v = assessStationNow({ ...base, valveOpen: true, valveEndsAt: fim, tzOffset: -4 });
    expect(v.headline).toBe('Regando agora');
    expect(v.valve).toEqual({ title: 'Regando', detail: 'termina às 22:04' });
    expect(v.clock).toEqual({ time: '22:00', tz: 'UTC−4' });
    expect(assessStationNow({ ...base, valvePending: true }).valve.title).toBe('Iniciando');
    expect(formatTz(5)).toBe('UTC+5');
    expect(stationHHMM(AGORA, 9)).toBe('11:00');
  });

  it('WEB-551-05 o Monitor mostra o cartão logo após o cabeçalho, com o frescor real', () => {
    const page = src('pages/MonitorPage.tsx');
    // web 5.82.1 (WEB-STALE-FOCUS-01): o frescor vem medido até a última conferência, e o topo sabe
    // quando o site não conseguiu conferir. web 5.87.0: também o motivo da falha e o relógio adiantado.
    expect(page).toMatch(
      /<StationNowCard\s+device=\{selectedDevice\}\s+telemetry=\{telemetry \?\? null\}\s+freshness=\{freshness\.status\}\s+telemetryCheckFailed=\{telemetryCheckFailed\}\s+telemetryError=\{fetchErrorView\}\s+clockAhead=\{Boolean\(freshness\.clockAhead\)\}\s*\/>/,
    );
    expect(page.indexOf('<StationNowCard')).toBeLessThan(page.indexOf('<WeatherSummaryBanner'));
    const card = src('features/monitor/components/StationNowCard.tsx');
    expect(card).toContain('subscribeToDeviceSchedules(');
    expect(card).toContain('return () => unsubscribe();');
    expect(card).toContain('window.clearInterval(timer)');
    expect(card).toContain('aria-labelledby="station-now-title"');
  });
});

describe('WEB-551 eventos no fuso em que aconteceram', () => {
  it('WEB-551-06 lê station_tz_offset só quando é inteiro válido', () => {
    expect(parseStationTzOffset(-5)).toBe(-5);
    for (const v of [undefined, null, '-5', 3.5, 15, -13, true]) expect(parseStationTzOffset(v)).toBeNull();
    const log = parseActivityLogFromFirestore({ type: 'command_execution', station_tz_offset: -5 }, 'cmd-x');
    expect(log.stationTzOffset).toBe(-5);
    expect(parseActivityLogFromFirestore({ type: 'command_execution' }, 'cmd-y').stationTzOffset).toBeNull();
  });

  it('WEB-551-07 usa o fuso gravado e avisa quando difere do atual; sem ele, usa o atual', () => {
    expect(eventTimezone({ stationTzOffset: -5 }, -3)).toEqual({ offset: -5, recorded: true, differsFromCurrent: true });
    expect(eventTimezone({ stationTzOffset: -3 }, -3)).toEqual({ offset: -3, recorded: true, differsFromCurrent: false });
    expect(eventTimezone({ stationTzOffset: null }, -3)).toEqual({ offset: -3, recorded: false, differsFromCurrent: false });
  });

  it('WEB-551-08 lista e janela de auditoria usam o fuso do evento', () => {
    const tl = src('features/events/components/EventsTimeline.tsx');
    // v5.77.0 (UX-15): a linha mostra a hora no fuso do evento; a data completa fica no title
    expect(tl).toContain('const tzInfo = eventTimezone(log, tzOffset);');
    expect(tl).toContain('stationTimeLabel(when, tzInfo.offset)');
    expect(tl).toContain('formatWithDeviceTimezone(when, tzInfo.offset)');
    expect(tl).toContain('fuso na época');
    expect(tl).toContain('timezoneOffset={selectedLog ? eventTimezone(selectedLog, tzOffset).offset : tzOffset}');
  });

  it('WEB-551-09 versão 5.51.0 ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(5[1-9]|[6-9]\d)\.\d+$/);
  });
});
