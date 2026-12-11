/**
 * Testes da 5.71.0 (WEB-CAL-02): o formulário de calibração parte do que a PLACA informa.
 * Cenário real de 11/12/2026 03:05:12Z (cmd cfg-1796958311473-189789): a estação gravou e conferiu
 * seco 1487 / molhado 1167 na NVS e manteve depois do reboot, mas o card voltou a mostrar 3000/1200
 * (lia só `settings.soil_raw_*` do Firestore, que nada atualizava). Gravar só o intervalo mandaria
 * 3000/1200 de volta para a placa.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  compareCalibration,
  resolveCalibrationBaseline,
  SOIL_RAW_DRY_FACTORY,
  SOIL_RAW_WET_FACTORY,
  type CalibrationBaselineInput,
} from '../features/telemetry/model/soilReading';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

/** Placa com a calibração de 11/12; Firestore ainda com os padrões de fábrica. */
function input(over: Partial<CalibrationBaselineInput> = {}): CalibrationBaselineInput {
  return {
    boardDry: 1487,
    boardWet: 1167,
    boardIntervalMs: 30_000,
    savedDry: 3000,
    savedWet: 1200,
    savedIntervalMs: 30_000,
    ...over,
  };
}

describe('WEB-CAL-02 — de onde o formulário de calibração tira os valores', () => {
  it('WEB-571-01 caso real: a placa diz 1487/1167 e o Firestore 3000/1200 → o formulário mostra 1487/1167', () => {
    expect(resolveCalibrationBaseline(input())).toEqual({ dry: 1487, wet: 1167, intervalMs: 30_000, source: 'board' });
  });

  it('WEB-571-02 intervalo também vem da placa (no jardim, 10 min não pode virar 30 s ao regravar)', () => {
    const b = resolveCalibrationBaseline(input({ boardIntervalMs: 600_000, savedIntervalMs: 30_000 }));
    expect(b.intervalMs).toBe(600_000);
  });

  it('WEB-571-03 firmware sem os campos (ou sem pacote): usa o que o site guardou', () => {
    const b = resolveCalibrationBaseline(
      input({ boardDry: null, boardWet: null, boardIntervalMs: null, savedDry: 2400, savedWet: 1300, savedIntervalMs: 600_000 }),
    );
    expect(b).toEqual({ dry: 2400, wet: 1300, intervalMs: 600_000, source: 'site' });
  });

  it('WEB-571-04 par da placa incompleto ou inválido não é misturado com o do Firestore', () => {
    expect(resolveCalibrationBaseline(input({ boardWet: null })).source).toBe('site');
    // margem < 100 (regra do firmware e da SendCommand) → não serve
    expect(resolveCalibrationBaseline(input({ boardDry: 1250, boardWet: 1200 })).source).toBe('site');
    expect(resolveCalibrationBaseline(input({ boardDry: 4095 })).source).toBe('site');
  });

  it('WEB-571-05 nada válido em lugar nenhum → padrão de fábrica e 30 s', () => {
    const b = resolveCalibrationBaseline({
      boardDry: null,
      boardWet: null,
      boardIntervalMs: 5,
      savedDry: 0,
      savedWet: undefined,
      savedIntervalMs: null,
    });
    expect(b).toEqual({ dry: SOIL_RAW_DRY_FACTORY, wet: SOIL_RAW_WET_FACTORY, intervalMs: 30_000, source: 'factory' });
  });

  it('WEB-571-06 intervalo fora da faixa 10 s..1 h na placa cai para o guardado', () => {
    expect(resolveCalibrationBaseline(input({ boardIntervalMs: 9_999, savedIntervalMs: 60_000 })).intervalMs).toBe(60_000);
    expect(resolveCalibrationBaseline(input({ boardIntervalMs: 3_600_001, savedIntervalMs: 60_000 })).intervalMs).toBe(60_000);
  });

  it('WEB-571-07 aviso de diferença compara os CAMPOS com a placa', () => {
    expect(compareCalibration(1487, 1167, 1487, 1167).differs).toBe(false);
    expect(compareCalibration(2300, 1167, 1487, 1167).differs).toBe(true);
  });

  it('WEB-571-08 card: sem leitura direta do Firestore, só reescreve quando a placa muda, guarda após o ACK', () => {
    const card = src('features/station-settings/components/NvsCalibrationCard.tsx');
    expect(card).toContain('resolveCalibrationBaseline({');
    expect(card).not.toMatch(/useState<number>\(device\.settings\.soilRaw/);
    expect(card).not.toMatch(/device\.settings\.soilRawDry \|\| 3000/);
    expect(card).toContain('appliedBaselineRef.current === baselineKey');
    expect(card).not.toContain('grave de novo para alinhar');
    // o Firestore só é escrito dentro do ramo de sucesso do ACK
    expect(card).toMatch(/if \(isAccepted\) \{[\s\S]{0,400}updateDeviceOperationalSettings\(targetDeviceId/);
    expect((card.match(/updateDeviceOperationalSettings\(/g) ?? []).length).toBe(1);
    const repo = src('features/devices/api/deviceRepository.ts');
    expect(repo).toContain("updatePayload['settings.soil_raw_dry'] = newSettings.soilRawDry;");
    expect(repo).toContain("updatePayload['settings.soil_raw_wet'] = newSettings.soilRawWet;");
    expect(repo).toContain("updatePayload['settings.telemetry_interval_ms'] = newSettings.telemetryIntervalMs;");
  });
});
