/**
 * Testes da 5.73.0 (UX-06): duração da rega manual em SEGUNDOS e um tempo padrão só para o
 * botão do site e o botão da caixa (pedido do titular em 11/12/2026).
 * - Escala 10–60 s de 1 em 1, depois de 30 em 30 s até 900 s; convidado até 300 s.
 * - Campo novo `settings.manual_valve_duration_s` (com o antigo em minutos gravado junto).
 * - O card de Configurações grava o padrão e leva os minutos inteiros para `btn_irrig_min`.
 * - A regra do Firestore aceita o campo novo só como inteiro 10..900.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import {
  DEFAULT_MANUAL_SECONDS,
  MANUAL_DURATION_STEPS,
  allowedSteps,
  formatManualDuration,
  resolveDefaultManualSeconds,
  resolveManualValveSeconds,
  snapManualSeconds,
  stepBy,
  wholeMinutesFor,
} from '../features/irrigation/model/manualDuration';
import { ManualDurationPicker } from '../features/irrigation/components/ManualDurationPicker';
import { deviceSettingsFormSchema, parseDeviceFromFirestore } from '../features/devices/model/device.schema';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');

describe('WEB-573: duração manual em segundos (UX-06)', () => {
  it('WEB-573-01: escala 10..60 de 1 em 1 e 90..900 de 30 em 30', () => {
    expect(MANUAL_DURATION_STEPS[0]).toBe(10);
    expect(MANUAL_DURATION_STEPS.slice(0, 3)).toEqual([10, 11, 12]);
    expect(MANUAL_DURATION_STEPS).toContain(60);
    expect(MANUAL_DURATION_STEPS).not.toContain(61);
    expect(MANUAL_DURATION_STEPS).not.toContain(75);
    expect(MANUAL_DURATION_STEPS).toContain(90);
    expect(MANUAL_DURATION_STEPS[MANUAL_DURATION_STEPS.length - 1]).toBe(900);
    expect(MANUAL_DURATION_STEPS.length).toBe(51 + 28);
  });

  it('WEB-573-02: convidado para em 300 s; titular em 900 s', () => {
    expect(Math.max(...allowedSteps(true))).toBe(300);
    expect(Math.max(...allowedSteps(false))).toBe(900);
    expect(snapManualSeconds(900, true)).toBe(300);
    expect(resolveManualValveSeconds(undefined, 900, true)).toBe(300);
    expect(resolveManualValveSeconds(600, 300, false)).toBe(600);
  });

  it('WEB-573-03: valores fora da escala vão para o passo mais próximo, nunca abaixo de 10 s', () => {
    expect(snapManualSeconds(1, false)).toBe(10);
    expect(snapManualSeconds(0, false)).toBe(10);
    expect(snapManualSeconds(-5, false)).toBe(10);
    expect(snapManualSeconds(74, false)).toBe(60);
    expect(snapManualSeconds(80, false)).toBe(90);
    expect(snapManualSeconds(5000, false)).toBe(900);
    expect(snapManualSeconds(Number.NaN, false)).toBe(DEFAULT_MANUAL_SECONDS);
  });

  it('WEB-573-04: − e + andam um passo e param nas pontas', () => {
    expect(stepBy(10, -1, false)).toBe(10);
    expect(stepBy(10, 1, false)).toBe(11);
    expect(stepBy(60, 1, false)).toBe(90);
    expect(stepBy(90, -1, false)).toBe(60);
    expect(stepBy(900, 1, false)).toBe(900);
    expect(stepBy(300, 1, true)).toBe(300);
  });

  it('WEB-573-05: texto da duração', () => {
    expect(formatManualDuration(45)).toBe('45 s');
    expect(formatManualDuration(60)).toBe('1 min');
    expect(formatManualDuration(90)).toBe('1 min 30 s');
    expect(formatManualDuration(900)).toBe('15 min');
  });

  it('WEB-573-06: minutos inteiros para a caixa e o campo antigo (1..15)', () => {
    expect(wholeMinutesFor(10)).toBe(1);
    expect(wholeMinutesFor(89)).toBe(1);
    expect(wholeMinutesFor(90)).toBe(2);
    expect(wholeMinutesFor(300)).toBe(5);
    expect(wholeMinutesFor(900)).toBe(15);
  });

  it('WEB-573-07: padrão guardado: segundos > minutos antigos > 5 min', () => {
    expect(resolveDefaultManualSeconds(45, 5)).toBe(45);
    expect(resolveDefaultManualSeconds(null, 7)).toBe(420);
    expect(resolveDefaultManualSeconds(undefined, 30)).toBe(900);
    expect(resolveDefaultManualSeconds(5, 2)).toBe(120);
    expect(resolveDefaultManualSeconds(12.5, null)).toBe(DEFAULT_MANUAL_SECONDS);
    expect(resolveDefaultManualSeconds(null, null)).toBe(DEFAULT_MANUAL_SECONDS);
  });

  it('WEB-573-08: leitura do Firestore usa o campo novo e cai no antigo', () => {
    const novo = parseDeviceFromFirestore({ settings: { manual_valve_duration: 1, manual_valve_duration_s: 45 } }, 'est-1');
    expect(novo.settings.manualDurationS).toBe(45);
    const antigo = parseDeviceFromFirestore({ settings: { manual_valve_duration: 3 } }, 'est-1');
    expect(antigo.settings.manualDurationS).toBe(180);
  });

  it('WEB-573-09: formulário aceita 10..900 inteiros e recusa o resto', () => {
    const campo = deviceSettingsFormSchema.shape.manualDurationS;
    expect(campo.safeParse(45).success).toBe(true);
    expect(campo.safeParse(undefined).success).toBe(true);
    expect(campo.safeParse(9).success).toBe(false);
    expect(campo.safeParse(901).success).toBe(false);
    expect(campo.safeParse(12.5).success).toBe(false);
  });

  it('WEB-573-10: seletor acessível (rótulo, valor falado, − e +)', () => {
    const html = renderToStaticMarkup(
      createElement(ManualDurationPicker, {
        id: 'dur-teste', label: 'Tempo desta rega', valueSeconds: 45, onChange: () => undefined, isDemoUser: false,
      }),
    );
    expect(html).toContain('for="dur-teste"');
    expect(html).toContain('aria-valuetext="45 s"');
    expect(html).toContain('aria-label="Menos tempo"');
    expect(html).toContain('aria-label="Mais tempo"');
    expect(html).toContain('>15 min<');
    const demo = renderToStaticMarkup(
      createElement(ManualDurationPicker, {
        id: 'dur-demo', label: 'Tempo', valueSeconds: 900, onChange: () => undefined, isDemoUser: true,
      }),
    );
    expect(demo).toContain('aria-valuetext="5 min"');
    expect(demo).not.toContain('>15 min<');
  });

  it('WEB-573-11: válvula manda a escolha da vez em segundos, sem gravar o padrão', () => {
    const card = src('features/irrigation/components/ValveControlCard.tsx');
    expect(card).toContain('manualShortcuts('); // v5.74.0: atalhos no lugar do seletor deslizante
    expect(card).toContain('triggerValveToggle(selectedSeconds)');
    expect(card).not.toContain('quickOptions');
    const hook = src('features/irrigation/hooks/useValveControl.ts');
    expect(hook).toContain('resolveManualValveSeconds(');
    expect(hook).toContain('requested_duration_s: durationSeconds');
  });

  it('WEB-573-12: Configurações grava segundos + minutos e leva o tempo ao botão da caixa', () => {
    const op = src('features/station-settings/components/OperationalSettingsCard.tsx');
    expect(op).toContain('manualDurationS: manualSeconds');
    expect(op).toContain('manualDuration: wholeMinutesFor(manualSeconds)');
    expect(op).toContain('btnIrrigMin: btnMin');
    expect(op).toContain("expectedAction: 'config'");
    const repo = src('features/devices/api/deviceRepository.ts');
    expect(repo).toContain("'settings.manual_valve_duration_s'");
    const local = src('features/station-settings/components/LocalControlsCard.tsx');
    expect(local).toContain('btn-irrig-readonly');
    expect(local).not.toContain('btnIrrigMin:');
  });

  it('WEB-573-13: regra do Firestore aceita manual_valve_duration_s só como inteiro 10..900', () => {
    const rules = readFileSync(resolve(__dirname, '..', '..', 'firestore.rules'), 'utf8');
    expect(rules).toMatch(/manual_valve_duration_s is int/);
    expect(rules).toMatch(/manual_valve_duration_s >= 10/);
    expect(rules).toMatch(/manual_valve_duration_s <= 900/);
    const cfg = JSON.parse(readFileSync(resolve(__dirname, '..', '..', 'firebase.json'), 'utf8'));
    expect(cfg.firestore?.rules).toBe('firestore.rules');
  });
});

