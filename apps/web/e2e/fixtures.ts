/**
 * TA-06 (web 5.81.0): dados de exemplo da estação para o teste de ponta a ponta.
 * Nada real: estação, local, coordenadas e e-mail são fictícios (PRIV-FIX-01).
 * Solo fixo em 40 % (abaixo da meta de 55 %), para a rega manual não pedir confirmação.
 */
export const DEVICE = 'estacao-exemplo-01';
export const FAKE_API = 'http://api.e2e.invalid';

type Data = Record<string, unknown>;
const ts = (d: Date) => ({ __ts: d.toISOString() });

export function buildStore(now = Date.now()): Record<string, Data> {
  const ago = (min: number) => new Date(now - min * 60_000);
  const s: Record<string, Data> = {};
  s['users/titular-exemplo'] = { role: 'customer', my_devices: [DEVICE], name: 'Titular Exemplo' };
  const device: Data = {
    settings: {
      device_name: 'Estação Exemplo', target_soil_moisture: 55, manual_valve_duration: 5, manual_valve_duration_s: 300,
      timezone_offset: -3, enable_weather_control: false, latitude: -12.3456, longitude: -45.6789,
      location_label: 'Sítio Exemplo', capabilities: ['air', 'soil', 'light', 'rain', 'uv'],
      soil_raw_dry: 2600, soil_raw_wet: 1350, telemetry_interval_ms: 30_000,
    },
    state: { valve_open: false, last_command: 'OFF', updated_at: ts(ago(40)) },
    connection: { online: true, updated_at: ts(ago(1)) },
    online: true,
    ota_status: { status: 'idle', fw: '5.32.2' },
  };
  s[`devices/${DEVICE}`] = device;
  const guestSettings = { ...(device.settings as Data) };
  delete guestSettings.location_label;
  // Passe do convidado resgatado e válido por 1 h (sem isso o site encerra a sessão do convidado).
  s[`devices/${DEVICE}/demo_view/current`] = {
    ...device,
    settings: {
      ...guestSettings, latitude: -12.3, longitude: -45.7,
      demo_pass_claimed: true, demo_expires_epoch: Math.floor(now / 1000) + 3600,
    },
  };
  s[`devices/${DEVICE}/schedules/a1`] = { label: 'Rega da manhã', time: '06:30', days: [1, 2, 3, 4, 5, 6, 7], duration_minutes: 10, enabled: true };
  s[`devices/${DEVICE}/history/h1`] = {
    timestamp: ts(ago(35)), station_tz_offset: -3, type: 'info', source: 'command',
    message: 'Rega manual de 60 s concluída', result: 'success', command_id: 'cmd-exemplo-1',
  };
  return s;
}

/**
 * Leituras da estação (GET /telemetry) com a válvula no estado pedido.
 * web 5.82.1 (WEB-STALE-FOCUS-01): `nowS` opcional = "agora" da estação (o teste que adianta o
 * relógio do navegador também adianta o da estação de mentira).
 */
export function telemetry(url: string, valveOpen: boolean, seq: number, nowS?: number) {
  const u = new URL(url);
  const end = Number(u.searchParams.get('end_time')) || nowS || Math.floor(Date.now() / 1000);
  const start = Number(u.searchParams.get('start_time')) || end - 86_400;
  const n = Math.min(Number(u.searchParams.get('limit') || 50), 100);
  const step = Math.max(60, Math.floor((end - start) / n));
  const data = [];
  for (let t = end, i = 0; t > start && data.length < n; t -= step, i++) {
    data.push({
      device_id: DEVICE, timestamp: t, telemetry_seq: seq - i,
      sensors: {
        air_temp: 24.5, air_humidity: 60, soil_moisture: 40, soil_raw: 2100, uv_index: 3, light_level: 50,
        rain_raw: 4095, rain_detected: false, pressure_hpa: 1013.2,
      },
      sys: { fw: '5.32.2', rssi: -58, sd_ok: true, rtc_ok: true, aht_ok: true, health: 'ok', uptime_s: 86_000, heap: 120_000, pending_bytes: 0, tele_int_ms: 30_000, soil_dry: 2600, soil_wet: 1350,
        valve_state: i === 0 && valveOpen ? 1 : 0, disp: 0, disp_def: 0, disp_left_s: 0, btn_min: 5 },
    });
  }
  return { data, count: data.length, raw_scanned_count: data.length, downsampled: false };
}
