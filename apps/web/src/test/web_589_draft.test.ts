/**
 * web 5.89.0 (WEB-DRAFT-01): alteração não salva em Configurações. Exercita as funções de verdade.
 */
import { describe, expect, it } from 'vitest';
import {
  createUnsavedRegistry,
  isCalibrationDraftDirty,
  isLocationDraftDirty,
  isOperationalDraftDirty,
} from '../features/station-settings/model/unsavedChanges';

describe('WEB-589-40 registro de formulários com alteração não salva', () => {
  it('WEB-589-40a marca, desmarca e lista; desmarcar o que não existe não quebra', () => {
    const r = createUnsavedRegistry();
    expect(r.hasUnsaved()).toBe(false);
    r.report('rega', true);
    r.report('local', true);
    r.report('rega', true); // repetido não duplica
    expect(r.list()).toEqual(['local', 'rega']);
    r.report('rega', false);
    r.report('nunca-marcado', false);
    expect(r.list()).toEqual(['local']);
    r.report('local', false);
    expect(r.hasUnsaved()).toBe(false);
  });
});

describe('WEB-589-41 rascunho diferente do salvo', () => {
  const savedOp = { deviceName: 'Estação Exemplo', targetMoisture: 60, manualDurationS: 300 };
  it('WEB-589-41a Rega: igual ao salvo não é alteração, nem espaço nas pontas do nome', () => {
    expect(isOperationalDraftDirty({ deviceName: 'Estação Exemplo', targetMoisture: 60, manualSeconds: 300 }, savedOp)).toBe(false);
    expect(isOperationalDraftDirty({ deviceName: '  Estação Exemplo ', targetMoisture: 60, manualSeconds: 300 }, savedOp)).toBe(false);
  });
  it('WEB-589-41b Rega: qualquer um dos três campos diferente é alteração', () => {
    expect(isOperationalDraftDirty({ deviceName: 'Outro nome', targetMoisture: 60, manualSeconds: 300 }, savedOp)).toBe(true);
    expect(isOperationalDraftDirty({ deviceName: 'Estação Exemplo', targetMoisture: 55, manualSeconds: 300 }, savedOp)).toBe(true);
    expect(isOperationalDraftDirty({ deviceName: 'Estação Exemplo', targetMoisture: 60, manualSeconds: 30 }, savedOp)).toBe(true);
    expect(isOperationalDraftDirty({ deviceName: '', targetMoisture: 60, manualSeconds: 300 }, savedOp)).toBe(true);
  });

  it('WEB-589-41c Calibração: compara os três números com o que a estação informa', () => {
    const base = { intervalMs: 900_000, dry: 2800, wet: 1200 };
    expect(isCalibrationDraftDirty({ ...base }, base)).toBe(false);
    expect(isCalibrationDraftDirty({ ...base, intervalMs: 60_000 }, base)).toBe(true);
    expect(isCalibrationDraftDirty({ ...base, dry: 2801 }, base)).toBe(true);
    expect(isCalibrationDraftDirty({ ...base, wet: 1199 }, base)).toBe(true);
  });

  const savedLoc = { enableWeatherControl: true, latitude: -23.5, longitude: -46.6, timezoneOffset: -3, locationLabel: 'Sítio Exemplo' };
  const draftLoc = { enableWeather: true, latStr: '-23.5', lonStr: '-46.6', timezoneOffset: -3, locationLabel: 'Sítio Exemplo' };
  it('WEB-589-41d Local: o mesmo número escrito de outro jeito não é alteração', () => {
    expect(isLocationDraftDirty(draftLoc, savedLoc)).toBe(false);
    expect(isLocationDraftDirty({ ...draftLoc, latStr: '-23.50', lonStr: ' -46,6 ' }, savedLoc)).toBe(false);
  });
  it('WEB-589-41e Local: campo diferente, vazio ou que não é número conta como alteração', () => {
    expect(isLocationDraftDirty({ ...draftLoc, enableWeather: false }, savedLoc)).toBe(true);
    expect(isLocationDraftDirty({ ...draftLoc, latStr: '-23.51' }, savedLoc)).toBe(true);
    expect(isLocationDraftDirty({ ...draftLoc, lonStr: '' }, savedLoc)).toBe(true);
    expect(isLocationDraftDirty({ ...draftLoc, lonStr: 'abc' }, savedLoc)).toBe(true);
    expect(isLocationDraftDirty({ ...draftLoc, timezoneOffset: -4 }, savedLoc)).toBe(true);
    expect(isLocationDraftDirty({ ...draftLoc, locationLabel: 'Outro lugar' }, savedLoc)).toBe(true);
  });
});
