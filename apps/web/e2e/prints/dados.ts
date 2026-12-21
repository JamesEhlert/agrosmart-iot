/**
 * DOC-PRINTS-01 (repo 1.16.x): dados de exemplo para os prints gerados por código.
 *
 * Tudo é FICTÍCIO (PRIV-FIX-01): estação, local, coordenadas, nome e e-mail são de exemplo e nunca
 * vêm da produção. O relógio é fixo (`AGORA`) para o mesmo código gerar sempre os mesmos prints.
 * Usado só por `e2e/prints/telas.prints.ts`; o teste de ponta a ponta (TA-06) continua com o
 * `e2e/fixtures.ts`, que é mais enxuto de propósito.
 */
import { DEVICE, buildStore } from '../fixtures';

type Data = Record<string, unknown>;

/** "Agora" dos prints: 15/12/2026 10:30 no horário da estação (UTC-3). */
export const AGORA = Date.parse('2026-12-15T13:30:00.000Z');
const OFFSET_H = -3;

const ts = (ms: number) => ({ __ts: new Date(ms).toISOString() });
const min = (m: number) => AGORA - m * 60_000;
/** Dia AAAA-MM-DD no fuso da estação, como a AckToFirestore grava o `water_daily`. */
const dayKey = (daysAgo: number) => new Date(AGORA - daysAgo * 86_400_000 + OFFSET_H * 3_600_000).toISOString().slice(0, 10);
const epochS = (ms: number) => Math.floor(ms / 1000);

const WATER_CFG = { flow_lpm: 6, calibration_id: 'cal-exemplo-01', uncertainty_pct: 25, provisional: true, method: 'provisorio' };

function water(seconds: number, origin: string) {
  return {
    schema: 1, valve_open_s: seconds, duration_source: 'station_clock', origin_class: origin, flow_lpm: 6,
    calibration_id: 'cal-exemplo-01', liters_est: Math.round((seconds / 60) * 6 * 10) / 10, uncertainty_pct: 25,
    calibration_provisional: true, liters_measured: null,
  };
}

export function buildPrintStore(): Record<string, Data> {
  const s = buildStore(AGORA);
  const devPath = `devices/${DEVICE}`;
  const dev = s[devPath] as Data;
  const settings = { ...(dev.settings as Data), manual_valve_duration: 1, manual_valve_duration_s: 60 };
  s[devPath] = {
    ...dev,
    settings,
    state: { valve_open: false, last_command: 'OFF', updated_at: ts(min(38)) },
    connection: { online: true, updated_at: ts(min(1)), fw: '5.35.1', part: 'app0' },
    ota_status: { status: 'idle', fw: '5.35.1' },
    available_ota: {
      version: '5.35.1', sig_alg: 'ecdsa-p256-sha256', signed: true, file_size: 1_215_000,
      release_notes: 'Correções de robustez (exemplo).', released_at: ts(min(60 * 52)),
    },
    water_config: WATER_CFG,
  };
  const demo = s[`${devPath}/demo_view/current`] as Data;
  s[`${devPath}/demo_view/current`] = {
    ...demo,
    connection: { online: true, updated_at: ts(min(1)), fw: '5.35.1', part: 'app0' },
    state: { valve_open: false, last_command: 'OFF', updated_at: ts(min(38)) },
    ota_status: { status: 'idle', fw: '5.35.1' },
    water_config: WATER_CFG,
  };

  // Agendas: manhã e fim de tarde nos dias úteis, uma de fim de semana pausada.
  delete s[`${devPath}/schedules/a1`];
  s[`${devPath}/schedules/a1`] = { label: 'Rega da manhã', time: '06:30', days: [1, 2, 3, 4, 5, 6, 7], duration_minutes: 2, duration_s: 120, enabled: true };
  s[`${devPath}/schedules/a2`] = { label: 'Fim de tarde', time: '18:15', days: [2, 4, 6], duration_minutes: 1, duration_s: 60, enabled: true };
  s[`${devPath}/schedules/a3`] = { label: 'Canteiro novo', time: '07:10', days: [1, 7], duration_minutes: 5, duration_s: 300, enabled: false };

  // Histórico (Logs): rega manual, agendada, pulada por solo úmido, botão da caixa, ajuste, OTA.
  delete s[`${devPath}/history/h1`];
  const hist = (id: string, mAgo: number, d: Data) => {
    s[`${devPath}/history/${id}`] = { timestamp: ts(min(mAgo)), station_tz_offset: OFFSET_H, ...d };
  };
  hist('h01', 38, {
    type: 'info', source: 'command', status: 'done', result: 'success', reason: 'duration_elapsed',
    message: 'Rega manual de 60 s concluída', command_id: 'app-exemplo-0001', water: water(60, 'manual'),
    device_event_at: epochS(min(38)),
  });
  hist('h02', 240, {
    type: 'info', source: 'schedule', status: 'done', result: 'success', reason: 'duration_elapsed', schedule_id: 'a1',
    schedule_label: 'Rega da manhã', message: 'Agenda "Rega da manhã" concluída (2 min)', command_id: 'sched-exemplo-0002',
    water: water(120, 'schedule'),
  });
  hist('h03', 60 * 24 + 240, {
    type: 'skipped', source: 'schedule', result: 'skipped', reason: 'wet_soil', schedule_id: 'a1',
    schedule_label: 'Rega da manhã', message: 'Agenda pulada: solo já úmido (62 % ≥ meta de 55 %)',
    command_id: 'sched-exemplo-0003',
  });
  hist('h04', 60 * 26, {
    type: 'local_action', source: 'local_button', result: 'success', reason: 'local_button_stop',
    message: 'Rega parada pelo botão da caixa', command_id: 'btn-exemplo-0004', water: water(45, 'local'),
  });
  hist('h05', 60 * 30, {
    type: 'info', source: 'command', result: 'success', reason: 'config_updated',
    message: 'Configuração da estação atualizada (intervalo de leituras: 30 s)', command_id: 'cfg-exemplo-0005',
  });
  hist('h06', 60 * 50, {
    type: 'ota_verification', source: 'system', result: 'success', reason: 'verified_online',
    message: 'Atualização para o firmware 5.35.1 confirmada (assinatura válida)', command_id: 'ota-exemplo-0006',
  });
  hist('h07', 60 * 52, {
    type: 'skipped', source: 'weather_ai', result: 'skipped', reason: 'rain_interlock',
    message: 'Rega bloqueada: chuva detectada pelo sensor', command_id: 'sched-exemplo-0007', schedule_id: 'a2',
    schedule_label: 'Fim de tarde',
  });

  // Documento do comando da rega manual (para a linha do tempo da auditoria).
  s[`${devPath}/commands/app-exemplo-0001`] = {
    command_id: 'app-exemplo-0001', device_id: DEVICE, requested_action: 'on', action: 'on', status: 'done',
    last_status: 'done', result: 'success', duration: 60, ack_protocol: 2,
    created_at: ts(min(39)), started_at: ts(min(38.9)), finished_at: ts(min(37.9)), last_status_at: ts(min(37.9)),
  };

  // Água: hoje e os últimos dias (o card mostra hoje e 7 dias).
  s[`${devPath}/water_daily/${dayKey(0)}`] = { schema: 1, irrigations: 2, open_seconds: 180, liters_est_total: 18, by_origin: { manual: 6, schedule: 12 } };
  s[`${devPath}/water_daily/${dayKey(1)}`] = {
    schema: 1, irrigations: 1, open_seconds: 45, liters_est_total: 4.5, by_origin: { local: 4.5 },
    avoided_l: { soil_wet: 12 }, avoided_count: 1,
  };
  s[`${devPath}/water_daily/${dayKey(2)}`] = {
    schema: 1, irrigations: 2, open_seconds: 210, liters_est_total: 21, by_origin: { schedule: 21 },
    avoided_l: { rain: 9 }, avoided_count: 1,
  };
  s[`${devPath}/water_daily/${dayKey(4)}`] = { schema: 1, irrigations: 2, open_seconds: 240, liters_est_total: 24, by_origin: { schedule: 24 } };
  return s;
}

/** Curva do dia (0 de madrugada, 1 às 14 h no horário da estação). */
function daylight(tS: number) {
  const hour = (((tS / 3600 + OFFSET_H) % 24) + 24) % 24;
  return Math.max(0, Math.sin(((hour - 6) / 12) * Math.PI));
}
const wave = (tS: number, periodH: number) => Math.sin((tS / 3600 / periodH) * 2 * Math.PI);

/**
 * GET /telemetry com leituras que variam ao longo do dia (temperatura, umidade, luz, UV) e um
 * solo que sobe a cada rega e seca devagar. Determinístico: só depende do horário de cada ponto.
 */
export function printTelemetry(url: string, nowS: number) {
  const u = new URL(url);
  const end = Math.min(Number(u.searchParams.get('end_time')) || nowS, nowS);
  const start = Number(u.searchParams.get('start_time')) || end - 86_400;
  const n = Math.min(Number(u.searchParams.get('limit') || 50), 100);
  const step = Math.max(60, Math.floor((end - start) / n));
  const data = [];
  for (let t = end, i = 0; t > start && data.length < n; t -= step, i++) {
    const sun = daylight(t);
    // Solo: sobe às 6h30 (rega) e seca ao longo do dia; leve variação lenta.
    const hour = (((t / 3600 + OFFSET_H) % 24) + 24) % 24;
    const sinceRegaH = (hour - 6.5 + 24) % 24;
    const soil = Math.round((58 - sinceRegaH * 0.9 + wave(t, 37) * 2) * 10) / 10;
    data.push({
      device_id: DEVICE, timestamp: t, telemetry_seq: 52_000 - i,
      sensors: {
        air_temp: Math.round((19.5 + sun * 9.5 + wave(t, 5) * 0.4) * 10) / 10,
        air_humidity: Math.round(82 - sun * 34 + wave(t, 7) * 2),
        soil_moisture: Math.max(30, soil),
        soil_raw: Math.round(2600 - (Math.max(30, soil) / 100) * 1250),
        uv_index: Math.round(sun * 9 * 10) / 10,
        light_level: Math.round(sun * 92 + 3),
        rain_raw: 4095, rain_detected: false,
        pressure_hpa: Math.round((1013 + wave(t, 26) * 2.5) * 10) / 10,
      },
      sys: {
        fw: '5.35.1', rssi: -61 + Math.round(wave(t, 3) * 3), sd_ok: true, rtc_ok: true, aht_ok: true, health: 'ok',
        uptime_s: 3 * 86_400 + (t - (nowS - 3 * 86_400)), heap: 118_000, pending_bytes: 0, tele_int_ms: 30_000,
        soil_dry: 2600, soil_wet: 1350, valve_state: 0, disp: 0, disp_def: 0, disp_left_s: 0, btn_min: 1,
      },
    });
  }
  return { data, count: data.length, raw_scanned_count: data.length, downsampled: false };
}

/** Previsão do tempo de exemplo (formato da Open-Meteo), sem sair da máquina. */
export function printForecast() {
  const days = Array.from({ length: 7 }, (_, i) => dayKey(-i));
  return {
    current: { temperature_2m: 26.4, weather_code: 2 },
    daily: {
      time: days,
      weather_code: [2, 3, 61, 80, 1, 0, 2],
      temperature_2m_max: [29, 27, 23, 24, 28, 30, 29],
      temperature_2m_min: [18, 18, 17, 16, 17, 19, 19],
      precipitation_sum: [0, 0.4, 8.2, 4.1, 0, 0, 0.2],
      precipitation_probability_max: [10, 35, 85, 70, 15, 5, 20],
    },
    hourly: {
      precipitation_probability: [5, 5, 10, 10, 15, 20],
      precipitation: [0, 0, 0, 0, 0.1, 0.2],
    },
  };
}
