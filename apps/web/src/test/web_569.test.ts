/**
 * Testes da 5.69.0 (WEB-SOIL-01, WEB-CAL-01): falha do sensor de solo com tipo e leitura bruta,
 * e calibração assistida. Cenário real de 10/12/2026 (18:59–19:04Z): raw 4095 com o sensor no ar
 * (o card dizia "CABO/ADC"); 1303–2911 na mão, sem falha.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { SensorSummaryGrid } from '../features/telemetry/components/SensorSummaryGrid';
import {
  calibrationError,
  compareCalibration,
  describeSoilFault,
  isRawUsableForCalibration,
  isReadingFresh,
  isSoilNearMax,
  parseSoilFaultKind,
  soilFaultKind,
  SOIL_CALIB_MIN_DELTA,
  SOIL_RAW_MAX_VALID,
  SOIL_RAW_MIN_VALID,
  SOIL_RAW_NEAR_MAX,
} from '../features/telemetry/model/soilReading';
import {
  describeStorage,
  formatAgo,
  SD_ERROR_RECOVERED_AFTER_S,
  writeErrorsRecovered,
} from '../features/telemetry/model/stationStorage';
import { parseStationStorage, parseTelemetryItem } from '../features/telemetry/model/telemetry.schema';
import type { StationStorage } from '../features/telemetry/model/telemetry.types';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

/** Pacote mínimo como a GetTelemetry devolve. */
function pacote(sensors: Record<string, unknown>, sys: Record<string, unknown> = {}) {
  return {
    device_id: 'ESP32-AgroSmart-Station-V5',
    timestamp: 1796929187,
    telemetry_seq: 253992,
    sensors: { air_temp: 30.84, air_humidity: 42.85, light_level: 100, rain_raw: 4095, uv_index: 0, ...sensors },
    sys: { fw: '5.32.0', sd_ok: true, rtc_ok: true, aht_ok: true, health: 'ok', ...sys },
  };
}

describe('WEB-569 falha do sensor de solo com tipo e leitura', () => {
  it('WEB-569-01 limites iguais aos do firmware e da SendCommand', () => {
    expect([SOIL_RAW_MIN_VALID, SOIL_RAW_MAX_VALID, SOIL_CALIB_MIN_DELTA]).toEqual([100, 4080, 100]);
    expect(SOIL_RAW_NEAR_MAX).toBeLessThan(SOIL_RAW_MAX_VALID);
  });

  it('WEB-569-02 sem falha não há tipo', () => {
    expect(soilFaultKind({ soilFault: false, soilRaw: 4095 })).toBeNull();
    expect(soilFaultKind({ soilFault: false, soilRaw: 2314, soilFaultKind: 'high' })).toBeNull();
  });

  it('WEB-569-03 firmware antigo (sem soil_fault_kind): o tipo vem da leitura bruta', () => {
    expect(soilFaultKind({ soilFault: true, soilRaw: 4095 })).toBe('high');
    expect(soilFaultKind({ soilFault: true, soilRaw: 4081 })).toBe('high');
    expect(soilFaultKind({ soilFault: true, soilRaw: 0 })).toBe('low');
    expect(soilFaultKind({ soilFault: true, soilRaw: 99 })).toBe('low');
    expect(soilFaultKind({ soilFault: true, soilRaw: null })).toBe('unknown');
    expect(soilFaultKind({ soilFault: true, soilRaw: 2000 })).toBe('unknown');
  });

  it('WEB-569-04 firmware novo: vale o tipo que a estação informa; lixo é ignorado', () => {
    expect(soilFaultKind({ soilFault: true, soilRaw: 4095, soilFaultKind: 'low' })).toBe('low');
    expect(soilFaultKind({ soilFault: true, soilRaw: 0, soilFaultKind: ' HIGH ' })).toBe('high');
    expect(soilFaultKind({ soilFault: true, soilRaw: 4095, soilFaultKind: '<b>x</b>' })).toBe('high');
    expect(parseSoilFaultKind(1)).toBeNull();
    expect(parseSoilFaultKind('medium')).toBeNull();
  });

  it('WEB-569-05 textos: alta = fora do solo, baixa = sem sinal, com a leitura', () => {
    const alta = describeSoilFault('high', 4095);
    expect(alta.value).toBe('FORA DO SOLO');
    expect(alta.subLabel).toContain('4095');
    expect(alta.subLabel).toContain('4080');
    const baixa = describeSoilFault('low', 0);
    expect(baixa.value).toBe('SEM SINAL');
    expect(baixa.subLabel).toContain('cabo solto');
    expect(baixa.alert).toContain('As agendas ficam suspensas');
    const desconhecida = describeSoilFault('unknown', null);
    expect(desconhecida.value).toBe('CABO/ADC');
    expect(describeSoilFault('high', null).subLabel).toContain('Sem leitura');
  });

  it('WEB-569-06 pacote real de 10/12 18:59:48Z vira alerta de "leitura alta", não de cabo', () => {
    const t = parseTelemetryItem(pacote({ soil_moisture: 0, soil_raw: 4095, soil_fault: true }, { soil_fault: true, health: 'alert' }));
    expect(t.soilFault).toBe(true);
    expect(t.soilFaultKind).toBeNull();
    expect(soilFaultKind(t)).toBe('high');
    expect(t.hardwareAlerts.some((a) => a.includes('leitura alta demais') && a.includes('4095'))).toBe(true);
    expect(t.hardwareAlerts.some((a) => a.includes('leitura elétrica inválida'))).toBe(false);
  });

  it('WEB-569-07 pacote do firmware novo: tipo, tensão e session_seq chegam ao modelo', () => {
    const t = parseTelemetryItem(
      pacote(
        { soil_moisture: 0, soil_raw: 0, soil_fault: true, soil_fault_kind: 'low', soil_mv: 142 },
        { soil_fault: true, session_seq: 3, soil_dry: 2700, soil_wet: 1100 },
      ),
    );
    expect(t.soilFaultKind).toBe('low');
    expect(t.soilMv).toBe(142);
    expect(t.sessionSeq).toBe(3);
    expect(t.hardwareAlerts.some((a) => a.includes('sem sinal'))).toBe(true);
  });

  it('WEB-569-08 leitura boa (na mão, 19:01:13Z) não gera alerta de solo', () => {
    const t = parseTelemetryItem(pacote({ soil_moisture: 94, soil_raw: 1303, soil_fault: false }, { soil_fault: false }));
    expect(t.soilFault).toBe(false);
    expect(t.soilMoisture).toBe(94);
    expect(t.hardwareAlerts.filter((a) => a.toLowerCase().includes('solo'))).toEqual([]);
  });

  it('WEB-569-09 card do Monitor usa o tipo e a leitura (sem o texto fixo antigo)', () => {
    const grid = src('features/telemetry/components/SensorSummaryGrid.tsx');
    expect(grid).toContain('soilFaultKind(telemetry)');
    expect(grid).toContain('describeSoilFault(soilKind, telemetry.soilRaw)');
    expect(grid).not.toContain("'Leitura ADC fora da faixa (100..4080)'");
  });

  it('WEB-569-09b card renderizado: "FORA DO SOLO" com 4095, "SEM SINAL" com 0 e porcentagem quando está bom', () => {
    const render = (sensors: Record<string, unknown>, sys: Record<string, unknown>) =>
      renderToStaticMarkup(
        createElement(MemoryRouter, null, createElement(SensorSummaryGrid, {
          telemetry: parseTelemetryItem(pacote(sensors, sys)),
          isLoading: false,
          capabilities: ['soil'],
          targetSoilMoisture: 60,
        })),
      );
    const alta = render({ soil_moisture: 0, soil_raw: 4095, soil_fault: true }, { soil_fault: true });
    expect(alta).toContain('FORA DO SOLO');
    expect(alta).toContain('Leitura 4095 acima de 4080');
    expect(alta).not.toContain('CABO/ADC');
    const baixa = render({ soil_moisture: 0, soil_raw: 0, soil_fault: true, soil_fault_kind: 'low' }, { soil_fault: true });
    expect(baixa).toContain('SEM SINAL');
    expect(baixa).toContain('Leitura 0 abaixo de 100');
    const boa = render({ soil_moisture: 94, soil_raw: 1303, soil_fault: false }, { soil_fault: false });
    expect(boa).toContain('94%');
    expect(boa).not.toContain('Falha no Solo');
  });

  it('WEB-569-10 exportação de diagnóstico leva session_seq, tipo, tensão e calibração da placa', () => {
    const api = src('features/telemetry/api/telemetryApi.ts');
    for (const campo of ['session_seq:', 'soil_fault_kind:', 'soil_mv:', 'soil_dry:', 'soil_wet:']) {
      expect(api, campo).toContain(campo);
    }
  });
});

describe('WEB-569 calibração assistida', () => {
  it('WEB-569-11 só leitura boa e dentro da faixa serve de ponto de calibração', () => {
    expect(isRawUsableForCalibration(2314, false)).toBe(true);
    expect(isRawUsableForCalibration(100, false)).toBe(true);
    expect(isRawUsableForCalibration(4080, false)).toBe(true);
    expect(isRawUsableForCalibration(4095, false)).toBe(false);
    expect(isRawUsableForCalibration(99, false)).toBe(false);
    expect(isRawUsableForCalibration(2314, true)).toBe(false);
    expect(isRawUsableForCalibration(null, false)).toBe(false);
    expect(isRawUsableForCalibration(Number.NaN, false)).toBe(false);
  });

  it('WEB-569-12 aviso de "perto do teto" a partir de 3900, nunca em falha', () => {
    expect(isSoilNearMax(3899, false)).toBe(false);
    expect(isSoilNearMax(3900, false)).toBe(true);
    expect(isSoilNearMax(4080, false)).toBe(true);
    expect(isSoilNearMax(4095, true)).toBe(false);
    expect(isSoilNearMax(null, false)).toBe(false);
  });

  it('WEB-569-13 leitura recente: até 3 intervalos, mínimo de 2 minutos', () => {
    const agora = 1_800_000_000_000;
    expect(isReadingFresh(agora - 119_000, agora, 30_000)).toBe(true);
    expect(isReadingFresh(agora - 121_000, agora, 30_000)).toBe(false);
    expect(isReadingFresh(agora - 29 * 60_000, agora, 600_000)).toBe(true);
    expect(isReadingFresh(agora - 31 * 60_000, agora, 600_000)).toBe(false);
    expect(isReadingFresh(agora + 5_000, agora, 30_000)).toBe(true);
    expect(isReadingFresh(0, agora, 30_000)).toBe(false);
    expect(isReadingFresh(agora - 10_000, agora, Number.NaN)).toBe(true);
  });

  it('WEB-569-14 calibração da placa x a que o site guarda', () => {
    expect(compareCalibration(3000, 1200, 3000, 1200).differs).toBe(false);
    expect(compareCalibration(3000, 1200, 2700, 1100).differs).toBe(true);
    expect(compareCalibration(3000, 1200, null, null).differs).toBe(false);
    expect(compareCalibration(3000, 1200, 3000, null).differs).toBe(false);
  });

  it('WEB-569-15 validação igual à do servidor e do firmware', () => {
    expect(calibrationError(3000, 1200)).toBeNull();
    expect(calibrationError(4080, 100)).toBeNull();
    expect(calibrationError(1300, 1200)).toBeNull();
    expect(calibrationError(1299, 1200)).toContain('Margem insuficiente');
    expect(calibrationError(1200, 3000)).toContain('Margem insuficiente');
    expect(calibrationError(4081, 1200)).toContain('faixa física');
    expect(calibrationError(3000, 99)).toContain('faixa física');
    expect(calibrationError(Number.NaN, 1200)).toContain('faixa física');
  });

  it('WEB-569-16 card: mostra a leitura da placa, usa a validação única e continua pedindo confirmação', () => {
    const card = src('features/station-settings/components/NvsCalibrationCard.tsx');
    expect(card).toContain('data-testid="soil-live-reading"');
    expect(card).toContain('useLatestTelemetry(device.id)');
    expect(card).toContain('calibrationError(soilDry, soilWet)');
    expect((card.match(/Usar leitura atual/g) ?? []).length).toBeGreaterThanOrEqual(2);
    expect((card.match(/disabled=\{disabled \|\| isBusy \|\| !canUseLiveRaw\}/g) ?? []).length).toBe(2);
    expect((card.match(/await confirm\(\{/g) ?? []).length).toBe(1);
    // os botões só preenchem o formulário: nada é enviado sem o "Gravar" + confirmação
    expect(card).not.toMatch(/Usar leitura atual[\s\S]{0,200}sendHardwareConfigCommand/);
  });

  it('WEB-569-17 versão 5.69.0 ou mais nova', () => {
    const [maj, min] = String(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).split('.').map(Number);
    expect(maj > 5 || (maj === 5 && min >= 69)).toBe(true);
  });
});

// WEB-SD-01: erro de gravação antigo com o cartão funcionando não é mais aviso (firmware 5.32.2+).

describe('WEB-569 cartão de memória que recuperou sozinho', () => {
  const base: StationStorage = {
    freeMb: 229, usedPct: 3, histDays: 10, histDeleted: 0, pendingBytes: 0, unconfirmedLines: 0,
    verifyFails: 0, repairs: 0, lost: 0, writeErrors: 0, queueFull: 0,
  };

  it('WEB-569-18 erro com mais de 1 h e cartão ok: verde, "recuperou sozinho" e quando foi', () => {
    const st = describeStorage({ ...base, writeErrors: 1, writeErrorAgoS: SD_ERROR_RECOVERED_AFTER_S }, true);
    expect(st.tone).toBe('ok');
    expect(st.headline).toBe('Cartão de memória OK (recuperou sozinho)');
    expect(st.items).toContain('1 erro de gravação desde o boot; o último há 1 h');
  });

  it('WEB-569-19 erro com menos de 1 h continua aviso, com o tempo', () => {
    const st = describeStorage({ ...base, writeErrors: 2, writeErrorAgoS: SD_ERROR_RECOVERED_AFTER_S - 1 }, true);
    expect(st.tone).toBe('warn');
    expect(st.headline).toBe('Cartão de memória com erros de gravação');
    expect(st.items).toContain('2 erros de gravação desde o boot; o último há 59 min');
  });

  it('WEB-569-20 firmware antigo (sem sd_err_ago) fica como antes', () => {
    const st = describeStorage({ ...base, writeErrors: 1 }, true);
    expect(st.tone).toBe('warn');
    expect(st.items).toContain('1 erro de gravação desde o boot');
    expect(writeErrorsRecovered({ ...base, writeErrors: 1, writeErrorAgoS: null }, true)).toBe(false);
  });

  it('WEB-569-21 cartão indisponível, perda, fila cheia ou quase cheio continuam mandando', () => {
    const velho = { ...base, writeErrors: 1, writeErrorAgoS: 86400 };
    expect(describeStorage(velho, false).tone).toBe('alert');
    expect(describeStorage(velho, false).headline).toBe('Cartão de memória indisponível');
    expect(describeStorage({ ...velho, lost: 1 }, true).tone).toBe('alert');
    expect(describeStorage({ ...velho, queueFull: 1 }, true).headline).toBe('Fila do cartão cheia');
    expect(describeStorage({ ...velho, usedPct: 85 }, true).tone).toBe('warn');
    // sem erro nenhum: título normal, sem "recuperou"
    expect(describeStorage(base, true).headline).toBe('Cartão de memória OK');
  });

  it('WEB-569-22 leitura do campo: só entra quando a estação manda; negativo ou lixo é ignorado', () => {
    const sys = { sd_used_pct: 3, sd_free_mb: 229, hist_days: 10, sd_err: 1 };
    expect(parseStationStorage(sys)).not.toHaveProperty('writeErrorAgoS');
    expect(parseStationStorage({ ...sys, sd_err_ago: 5400 })!.writeErrorAgoS).toBe(5400);
    expect(parseStationStorage({ ...sys, sd_err_ago: -1 })).not.toHaveProperty('writeErrorAgoS');
    expect(parseStationStorage({ ...sys, sd_err_ago: 'abc' })).not.toHaveProperty('writeErrorAgoS');
  });

  it('WEB-569-23 texto do tempo', () => {
    expect(formatAgo(0)).toBe('há 0 s');
    expect(formatAgo(59)).toBe('há 59 s');
    expect(formatAgo(60)).toBe('há 1 min');
    expect(formatAgo(3600)).toBe('há 1 h');
    expect(formatAgo(3 * 3600 + 5 * 60)).toBe('há 3 h 5 min');
    expect(formatAgo(86400)).toBe('há 1 d');
    expect(formatAgo(2 * 86400 + 4 * 3600 + 59)).toBe('há 2 d 4 h');
    expect(formatAgo(-5)).toBe('há 0 s');
  });
});
