/**
 * "Tela honesta" (site 5.87.0): a tela nunca inventa um número, uma causa ou uma certeza que não tem.
 * Testes de comportamento (chamam as funções; nenhum lê código-fonte como texto), nascidos da auditoria
 * do front de 21/12/2026 (TA-59):
 *
 *  - WEB-NULL-ZERO-01  sensor que não mandou valor fica "Sem leitura", nunca 0 (mutação C);
 *  - WEB-NOW-SENSOR-01 o resumo "Agora na estação" não diz "Tudo certo" com sensor sem leitura;
 *  - WEB-TS-FUTURE-01  leitura com horário no futuro não é "Recente";
 *  - WEB-ERR-STATUS-01 erro ao buscar leituras diz a causa (sessão, permissão, limite, nuvem);
 *  - WEB-TOGGLE-FLIP-01 "Parar" que vira "Iniciar" sozinho não aceita o toque atrasado;
 *  - WEB-NAV-ACK-01    frase da confirmação que chegou enquanto a pessoa estava em outra tela.
 */
import { describe, expect, it } from 'vitest';
import {
  STOP_TO_START_GUARD_MS,
  isStartGuardedAfterStop,
  initialValveButtonMemory,
  nextValveButtonMemory,
} from '../features/irrigation/components/valveControlView';
import { resolveLateAck } from '../features/irrigation/hooks/useValveControl';
import type { CommandAckEvent } from '../features/irrigation/model/command.types';
import { assessStationNow, type StationNowInput } from '../features/monitor/model/stationNow';
import { buildTelemetryCsv, CSV_HEADER } from '../features/telemetry/model/readingsQuery';
import { NO_READING, formatReading, hasReading, readingForCsv } from '../features/telemetry/model/sensorValue';
import { parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import { describeTelemetryFetchError } from '../features/telemetry/model/telemetryFetchError';
import { TELEMETRY_FUTURE_TOLERANCE_MS, classifyTelemetryFreshness } from '../shared/lib/formatters';

const AGORA = Date.UTC(2026, 11, 21, 12, 0, 0);

/** Leitura completa e saudável, no formato que a API entrega. */
function leitura(sensors: Record<string, unknown> = {}, sys: Record<string, unknown> = {}) {
  return {
    timestamp: Math.floor(AGORA / 1000),
    sensors: {
      air_temp: 24.5,
      air_humidity: 61,
      soil_moisture: 42,
      soil_raw: 2100,
      rain_raw: 4000,
      uv_index: 3.2,
      light_level: 55,
      ...sensors,
    },
    sys: { fw: '5.35.1', aht_ok: true, sd_ok: true, rtc_ok: true, ...sys },
  };
}

/** A mesma leitura sem alguns campos de sensor. */
function leituraSem(campos: string[], sys: Record<string, unknown> = {}) {
  const item = leitura({}, sys);
  const sensors = item.sensors as Record<string, unknown>;
  for (const campo of campos) delete sensors[campo];
  return item;
}

describe('WEB-NULL-ZERO-01 valor ausente nunca vira zero', () => {
  it('WEB-587-10 leitura completa mantém todos os valores', () => {
    const t = parseTelemetryItem(leitura());
    expect(t.airTemp).toBe(24.5);
    expect(t.airHumidity).toBe(61);
    expect(t.soilMoisture).toBe(42);
    expect(t.uvIndex).toBe(3.2);
    expect(t.lightLevel).toBe(55);
    expect(t.rainRaw).toBe(4000);
    expect(t.rainPct).toBe(3);
    expect(t.soilOutOfRange).toBe(false);
    expect(t.hasHardwareFault).toBe(false);
  });

  it('WEB-587-11 sem a umidade do solo: fica null (antes virava 0 %, "abaixo da meta")', () => {
    const t = parseTelemetryItem(leituraSem(['soil_moisture']));
    expect(t.soilMoisture).toBeNull();
    expect(t.soilFault).toBe(false);
  });

  it('WEB-587-12 valor nulo ou texto que não é número também é "sem leitura"', () => {
    expect(parseTelemetryItem(leitura({ soil_moisture: null })).soilMoisture).toBeNull();
    expect(parseTelemetryItem(leitura({ soil_moisture: 'abc' })).soilMoisture).toBeNull();
    expect(parseTelemetryItem(leitura({ air_temp: null })).airTemp).toBeNull();
    expect(parseTelemetryItem(leitura({ air_humidity: '' })).airHumidity).toBeNull();
  });

  it('WEB-587-13 sem temperatura, umidade do ar, UV e luz: todos null', () => {
    const t = parseTelemetryItem(leituraSem(['air_temp', 'air_humidity', 'uv_index', 'light_level']));
    expect(t.airTemp).toBeNull();
    expect(t.airHumidity).toBeNull();
    expect(t.uvIndex).toBeNull();
    expect(t.lightLevel).toBeNull();
  });

  it('WEB-587-14 zero de verdade continua zero (0 % de solo, 0 °C, UV 0)', () => {
    const t = parseTelemetryItem(leitura({ soil_moisture: 0, air_temp: 0, uv_index: 0, light_level: 0, air_humidity: 0 }));
    expect(t.soilMoisture).toBe(0);
    expect(t.airTemp).toBe(0);
    expect(t.uvIndex).toBe(0);
    expect(t.lightLevel).toBe(0);
    expect(t.airHumidity).toBe(0);
    expect(t.soilOutOfRange).toBe(false);
  });

  it('WEB-587-15 solo fora de 0 a 100 % é leitura impossível: sem valor, com aviso, sem culpar a agenda', () => {
    for (const impossivel of [150, -5, 100.5]) {
      const t = parseTelemetryItem(leitura({ soil_moisture: impossivel }));
      expect(t.soilMoisture).toBeNull();
      expect(t.soilOutOfRange).toBe(true);
      expect(t.soilFault).toBe(false); // "regas agendadas são puladas" só quando a ESTAÇÃO informa a falha
      expect(t.hasHardwareFault).toBe(true);
      expect(t.hardwareAlerts.join(' ')).toContain('valor impossível');
    }
    expect(parseTelemetryItem(leitura({ soil_moisture: 100 })).soilMoisture).toBe(100);
  });

  it('WEB-587-16 sem nenhum campo de chuva não há leitura de chuva (antes: "0 %, sem chuva")', () => {
    const t = parseTelemetryItem(leituraSem(['rain_raw']));
    expect(t.rainRaw).toBeNull();
    expect(t.rainPct).toBeNull();
    expect(t.rainDetected).toBe(false);
  });

  it('WEB-587-17 chuva informada continua valendo (bruto, percentual e o aviso da estação)', () => {
    expect(parseTelemetryItem(leitura({ rain_raw: 1500 })).rainPct).toBe(100);
    expect(parseTelemetryItem(leitura({ rain_raw: 1500 })).rainDetected).toBe(true);
    const soPct = parseTelemetryItem({ ...leituraSem(['rain_raw']), sensors: { ...leituraSem(['rain_raw']).sensors, rain_pct: 80 } });
    expect(soPct.rainPct).toBe(80);
    expect(soPct.rainDetected).toBe(true);
    expect(parseTelemetryItem(leitura({ rain_raw: 4000, rain_detected: true })).rainDetected).toBe(true);
  });

  it('WEB-587-18 sobra de arredondamento é limitada à faixa; valor impossível fica sem leitura (web 5.90.0)', () => {
    expect(parseTelemetryItem(leitura({ air_humidity: 140 })).airHumidity).toBe(100);
    // web 5.90.0 (WEB-SENSOR-RANGE-01): a folga é de arredondamento; além dela o número é lixo, não medida
    expect(parseTelemetryItem(leitura({ light_level: -0.4 })).lightLevel).toBe(0);
    expect(parseTelemetryItem(leitura({ light_level: 100.6 })).lightLevel).toBe(100);
    expect(parseTelemetryItem(leitura({ uv_index: -0.3 })).uvIndex).toBe(0);
    expect(parseTelemetryItem(leitura({ uv_index: 12.5 })).uvIndex).toBe(12.5);
    expect(parseTelemetryItem(leitura({ light_level: -3 })).lightLevel).toBeNull();
    expect(parseTelemetryItem(leitura({ uv_index: -1 })).uvIndex).toBeNull();
  });

  it('WEB-587-19 textos e CSV: "Sem leitura" na tela, célula vazia no arquivo', () => {
    expect(hasReading(0)).toBe(true);
    expect(hasReading(null)).toBe(false);
    expect(hasReading(undefined)).toBe(false);
    expect(hasReading(Number.NaN)).toBe(false);
    expect(formatReading(26.44, 1, '°C')).toBe('26.4°C');
    expect(formatReading(0, 0, '%')).toBe('0%');
    expect(formatReading(null, 1, '°C')).toBe(NO_READING);
    expect(formatReading(undefined, 0, '%', '—')).toBe('—');
    expect(readingForCsv(0, 0)).toBe('0');
    expect(readingForCsv(null, 2)).toBe('');
  });

  it('WEB-587-20 CSV de uma leitura sem sensores não traz nenhum "0" inventado', () => {
    const vazia = parseTelemetryItem(
      leituraSem(['air_temp', 'air_humidity', 'soil_moisture', 'uv_index', 'light_level', 'rain_raw']),
    );
    const cheia = parseTelemetryItem(leitura({ soil_moisture: 0 }));
    const linhas = buildTelemetryCsv([vazia, cheia], -3).replace(/^\uFEFF/, '').trim().split('\r\n');
    const col = (nome: RegExp) => CSV_HEADER.findIndex((h) => nome.test(h));
    const celulasVazia = linhas[1].split(',');
    const celulasCheia = linhas[2].split(',');
    for (const nome of [/^Temp_Ar/, /^Umid_Ar/, /^Umid_Solo/, /lumin/i, /uv/i, /^Chuva_Pct$/]) {
      const i = col(nome);
      expect(i, `coluna ${nome} existe no cabeçalho`).toBeGreaterThanOrEqual(0);
      expect(celulasVazia[i], `coluna ${nome} vazia`).toBe('');
    }
    expect(celulasCheia[col(/^Umid_Solo/)]).toBe('0'); // zero real continua no arquivo
  });
});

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

describe('WEB-NOW-SENSOR-01 "Agora na estação" não diz "Tudo certo" com sensor sem leitura', () => {
  it('WEB-587-21 solo sem leitura: atenção, com a frase do sensor de solo', () => {
    const v = assessStationNow({ ...base, soilMoisture: null, soilMissing: true });
    expect(v.level).toBe('attention');
    expect(v.headline).toBe('Solo sem leitura');
    expect(v.soil.title).toBe('Sem leitura');
    expect(v.soil.belowTarget).toBeNull();
  });

  it('WEB-587-22 estação sem sensor de solo (soilMissing desligado) não ganha alerta falso', () => {
    const v = assessStationNow({ ...base, soilMoisture: null, soilMissing: false });
    expect(v.headline).toBe('Tudo certo');
    expect(v.soil.title).toBe('Sem leitura');
  });

  it('WEB-587-23 falha informada pela estação vence o "sem leitura"', () => {
    const v = assessStationNow({ ...base, soilMoisture: null, soilFault: true, soilMissing: true });
    expect(v.soil.title).toBe('Falha no sensor');
    expect(v.headline).not.toBe('Solo sem leitura');
    expect(v.level).not.toBe('ok');
  });

  it('WEB-587-24 sensor do ar sem leitura: atenção, deixando claro que as regas não dependem dele', () => {
    const v = assessStationNow({ ...base, airSensorFault: true });
    expect(v.level).toBe('attention');
    expect(v.headline).toBe('Sensor do ar sem leitura');
    expect(v.detail).toContain('As regas não dependem dele');
  });

  it('WEB-587-25 problema mais grave vence o aviso de sensor (offline, leitura antiga)', () => {
    expect(assessStationNow({ ...base, isOnline: false, airSensorFault: true, soilMissing: true }).headline).toBe('Estação offline');
    expect(assessStationNow({ ...base, freshness: 'stale', airSensorFault: true }).headline).toBe('Sem leituras recentes');
  });
});

describe('WEB-TS-FUTURE-01 leitura com horário no futuro', () => {
  const INTERVALO = 30_000;

  it('WEB-587-26 dez minutos à frente: não é "Recente"; a tela avisa do relógio', () => {
    const f = classifyTelemetryFreshness(new Date(AGORA + 10 * 60_000), INTERVALO, AGORA);
    expect(f.status).toBe('unknown');
    expect(f.clockAhead).toBe(true);
    expect(f.ageSeconds).toBeNull();
    expect(f.badgeText).toBe('Relógio da estação adiantado');
  });

  it('WEB-587-27 diferença pequena de relógio (até a tolerância) continua normal', () => {
    const dentro = classifyTelemetryFreshness(new Date(AGORA + TELEMETRY_FUTURE_TOLERANCE_MS), INTERVALO, AGORA);
    expect(dentro.status).toBe('fresh');
    expect(dentro.clockAhead).toBeUndefined();
    const fora = classifyTelemetryFreshness(new Date(AGORA + TELEMETRY_FUTURE_TOLERANCE_MS + 1), INTERVALO, AGORA);
    expect(fora.clockAhead).toBe(true);
    expect(classifyTelemetryFreshness(new Date(AGORA - 5_000), INTERVALO, AGORA).status).toBe('fresh');
  });

  it('WEB-587-28 o resumo vira atenção e não promete "Tudo certo"', () => {
    const v = assessStationNow({ ...base, freshness: 'unknown', clockAhead: true });
    expect(v.level).toBe('attention');
    expect(v.headline).toBe('Relógio da estação adiantado');
  });
});

describe('WEB-ERR-STATUS-01 erro ao buscar as leituras diz a causa', () => {
  const erro = (statusCode: number, extra: Record<string, unknown> = {}) => ({ statusCode, message: 'x', ...extra });

  it('WEB-587-29 401 = sessão vencida, com botão de entrar de novo', () => {
    const v = describeTelemetryFetchError(erro(401));
    expect(v).toMatchObject({ kind: 'session', headline: 'Sessão vencida', action: 'relogin', actionLabel: 'Entrar de novo' });
    expect(v.detail).toContain('não é um problema da estação');
  });

  it('WEB-587-30 403 = sem permissão; 429 = limite, com o tempo de espera; 500 = nuvem fora', () => {
    expect(describeTelemetryFetchError(erro(403))).toMatchObject({ kind: 'forbidden', action: 'retry' });
    const limite = describeTelemetryFetchError(erro(429, { retryAfterSec: 42 }));
    expect(limite.kind).toBe('rate_limit');
    expect(limite.banner).toContain('42 s');
    expect(describeTelemetryFetchError(erro(429)).banner).toContain('em instantes');
    expect(describeTelemetryFetchError(erro(500)).kind).toBe('server');
    expect(describeTelemetryFetchError(erro(503)).kind).toBe('server');
  });

  it('WEB-587-31 sem código (rede), 408 e valores estranhos caem na frase de internet', () => {
    for (const e of [new Error('Failed to fetch'), erro(408), null, undefined, 'texto', { statusCode: 'abc' }]) {
      expect(describeTelemetryFetchError(e)).toMatchObject({ kind: 'network', action: 'retry' });
    }
  });

  it('WEB-587-32 nenhuma frase mostra detalhe interno do erro (mensagem crua, endereço, código)', () => {
    const cru = { statusCode: 500, message: 'Traceback em https://interno.exemplo/prod/telemetry token=abc' };
    const texto = JSON.stringify(describeTelemetryFetchError(cru));
    expect(texto).not.toMatch(/Traceback|https?:|token|interno/);
  });

  it('WEB-587-33 na primeira carga com 401 o topo não culpa a estação ("Leitura atrasada")', () => {
    const view = describeTelemetryFetchError(erro(401));
    const v = assessStationNow({ ...base, hasTelemetry: false, soilMoisture: null, freshness: 'unknown', telemetryError: view });
    expect(v.level).toBe('attention');
    expect(v.headline).toBe('Sessão vencida');
  });

  it('WEB-587-34 com leitura boa na tela, uma falha passageira não troca o resumo', () => {
    const view = describeTelemetryFetchError(erro(500));
    const v = assessStationNow({ ...base, telemetryError: view, telemetryCheckFailed: false });
    expect(v.headline).toBe('Tudo certo');
    const persistente = assessStationNow({ ...base, telemetryError: view, telemetryCheckFailed: true });
    expect(persistente.headline).toBe('Nuvem indisponível agora');
  });

  it('WEB-587-35 comando sem confirmação continua vencendo o erro de leitura', () => {
    const view = describeTelemetryFetchError(erro(401));
    const v = assessStationNow({ ...base, telemetryError: view, telemetryCheckFailed: true, command: { busyAction: null, uncertain: true } });
    expect(v.headline).toBe('Estado da válvula não confirmado');
  });
});

describe('WEB-TOGGLE-FLIP-01 "Parar" que vira "Iniciar" sozinho', () => {
  const memoria = (acoes: Array<'start' | 'stop' | 'none'>, passoMs = 1_000) => {
    let m = initialValveButtonMemory(acoes[0], 0);
    acoes.slice(1).forEach((acao, i) => {
      m = nextValveButtonMemory(m, acao, (i + 1) * passoMs);
    });
    return m;
  };

  it('WEB-587-36 a troca de Parar para Iniciar arma a trava; outras trocas não', () => {
    expect(memoria(['stop', 'start']).startGuardUntilMs).toBe(1_000 + STOP_TO_START_GUARD_MS);
    expect(memoria(['start', 'stop']).startGuardUntilMs).toBe(0);
    expect(memoria(['start', 'start']).startGuardUntilMs).toBe(0);
    // comando que falhou: Iniciar -> espera -> Iniciar não trava nada
    expect(memoria(['start', 'none', 'start']).startGuardUntilMs).toBe(0);
  });

  it('WEB-587-37 durante a trava o toque em Iniciar é ignorado; Parar nunca é travado', () => {
    const ate = memoria(['stop', 'start']).startGuardUntilMs;
    expect(isStartGuardedAfterStop('start', 1_001, ate)).toBe(true);
    expect(isStartGuardedAfterStop('start', ate - 1, ate)).toBe(true);
    expect(isStartGuardedAfterStop('start', ate, ate)).toBe(false);
    expect(isStartGuardedAfterStop('stop', 1_001, ate)).toBe(false);
  });
});

describe('WEB-NAV-ACK-01 frase da confirmação que chegou com a pessoa em outra tela', () => {
  const ENVIO = AGORA;
  const fmt = () => '09:00:03';
  const ack = (over: Partial<CommandAckEvent>): CommandAckEvent => ({
    commandId: 'cmd-1',
    status: 'started',
    result: null,
    action: 'on',
    duration: 60,
    reason: null,
    error: null,
    updatedAt: new Date(ENVIO + 3_000),
    ...over,
  });

  it('WEB-587-38 estação respondeu no prazo: início é sucesso e a frase não fala em "conexão voltou"', () => {
    const r = resolveLateAck(ack({}), 'on', ENVIO + 60_000, fmt, { leftScreen: true, sentAtMs: ENVIO });
    expect(r.clearUncertain).toBe(true);
    expect(r.feedback.type).toBe('success');
    expect(r.feedback.message).toContain('enquanto você estava em outra tela');
    expect(r.feedback.message).not.toContain('conexão voltou');
  });

  it('WEB-587-39 resposta muito depois do envio continua sendo aviso de atraso, mesmo tendo saído da tela', () => {
    const tarde = ack({ updatedAt: new Date(ENVIO + 10 * 60_000) });
    const r = resolveLateAck(tarde, 'on', ENVIO + 11 * 60_000, fmt, { leftScreen: true, sentAtMs: ENVIO });
    expect(r.clearUncertain).toBe(true);
    expect(r.feedback.type).toBe('warning');
    expect(r.feedback.message).toContain('depois que a conexão voltou');
  });

  it('WEB-587-40 sem ter saído da tela, nada muda na frase antiga', () => {
    const r = resolveLateAck(ack({}), 'on', ENVIO + 60_000, fmt);
    expect(r.feedback.type).toBe('warning');
    expect(r.feedback.message).toContain('depois que a conexão voltou');
  });

  it('WEB-587-41 parada só é confirmada por resposta de PARAR, com ou sem troca de tela (mutação F)', () => {
    const ctx = { leftScreen: true, sentAtMs: ENVIO };
    const errada = resolveLateAck(ack({ status: 'done', result: 'success', action: 'on' }), 'off', ENVIO + 60_000, fmt, ctx);
    expect(errada.clearUncertain).toBe(false);
    expect(errada.feedback.type).toBe('warning');
    const certa = resolveLateAck(ack({ status: 'done', result: 'success', action: 'off' }), 'off', ENVIO + 60_000, fmt, ctx);
    expect(certa.clearUncertain).toBe(true);
    expect(certa.feedback.type).toBe('success');
    expect(certa.feedback.message).toContain('enquanto você estava em outra tela');
  });

  it('WEB-587-42 resultado desconhecido depois de queda de energia nunca vira sucesso', () => {
    const r = resolveLateAck(ack({ reason: 'power_loss_reset' }), 'on', ENVIO + 60_000, fmt, { leftScreen: true, sentAtMs: ENVIO });
    expect(r.feedback.type).toBe('warning');
    expect(r.clearUncertain).toBe(false);
  });
});
