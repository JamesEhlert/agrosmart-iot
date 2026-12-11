/**
 * Testes da 5.78.0 (11/12/2026), pedido do titular:
 * - SCH-DUR-S-01: duração da agenda na escala da rega manual (10–60 s de 1 em 1, depois de 30 em
 *   30 s até 15 min; convidado até 5 min), gravando `duration_s` + `duration_minutes` arredondado
 *   para cima (agendador antigo nunca rega menos); agendas antigas só em minutos continuam valendo.
 * - UX-18: relógio analógico do horário no estilo do Android (24 h, anel de dentro 00 e 13–23).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import {
  hourFromPolar,
  hourPosition,
  INNER_RING,
  minuteFromAngle,
  minutePosition,
  OUTER_RING,
  polarFromOffset,
  toPercent,
  wrapStep,
} from '../features/schedules/model/clockDial';
import { ClockTimePicker } from '../features/schedules/components/ClockTimePicker';
import {
  parseScheduleFromFirestore,
  toFirestoreSchedulePayload,
  validateScheduleInputDuration,
  validateScheduleSecondsForCaller,
} from '../features/schedules/model/schedule.schema';
import { scheduleDurationSeconds, secondsToScheduleMinutes, type ScheduleModel } from '../features/schedules/model/schedule.types';
import { findConflicts, formatWateringTotal, minutesPerWeekday, secondsPerWeekday } from '../features/schedules/model/scheduleInsights';
import { allowedSteps } from '../features/irrigation/model/manualDuration';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');
const s = (id: string, time: string, days: number[], seconds: number, isEnabled = true): ScheduleModel => ({
  id, label: id, time, days, durationMinutes: secondsToScheduleMinutes(seconds), durationSeconds: seconds, isEnabled,
});

describe('SCH-DUR-S-01 duração da agenda em segundos', () => {
  it('WEB-578-01 payload: duration_s + duration_minutes arredondado para cima', () => {
    const base = { label: 'Rega', time: '06:00', days: [3, 1], isEnabled: true };
    expect(toFirestoreSchedulePayload({ ...base, durationSeconds: 30 })).toMatchObject({ duration_s: 30, duration_minutes: 1 });
    expect(toFirestoreSchedulePayload({ ...base, durationSeconds: 90 })).toMatchObject({ duration_s: 90, duration_minutes: 2 });
    expect(toFirestoreSchedulePayload({ ...base, durationSeconds: 900 })).toMatchObject({ duration_s: 900, duration_minutes: 15 });
    // chamada antiga, só minutos: sem duration_s (5 chaves de sempre)
    expect(Object.keys(toFirestoreSchedulePayload({ ...base, durationMinutes: 7 })).sort()).toEqual(['days', 'duration_minutes', 'enabled', 'label', 'time']);
    for (const bad of [9, 901, 12.5]) expect(() => toFirestoreSchedulePayload({ ...base, durationSeconds: bad })).toThrow();
    expect(() => toFirestoreSchedulePayload({ ...base })).toThrow();
  });

  it('WEB-578-02 limites por perfil: titular 10..900 s; convidado até 300 s (5 agendas de 5 min continua)', () => {
    expect(validateScheduleSecondsForCaller(10, false)).toBe(10);
    expect(validateScheduleSecondsForCaller(900, false)).toBe(900);
    expect(validateScheduleSecondsForCaller(300, true)).toBe(300);
    expect(() => validateScheduleSecondsForCaller(330, true)).toThrow(/5 minutos/);
    expect(() => validateScheduleSecondsForCaller(9, false)).toThrow(/10 segundos/);
    expect(() => validateScheduleSecondsForCaller(901, false)).toThrow(/15 minutos/);
    expect(() => validateScheduleSecondsForCaller(45.5, false)).toThrow();
    expect(() => validateScheduleInputDuration({ durationMinutes: 6 }, true)).toThrow(/5 minutos/);
    expect(() => validateScheduleInputDuration({ durationSeconds: 45 }, true)).not.toThrow();
  });

  it('WEB-578-03 leitura: prefere duration_s; agenda antiga vira minutos * 60; lixo cai nos minutos', () => {
    expect(parseScheduleFromFirestore({ duration_s: 45, duration_minutes: 1 }, 'a').durationSeconds).toBe(45);
    expect(parseScheduleFromFirestore({ duration_minutes: 7 }, 'b').durationSeconds).toBe(420);
    expect(parseScheduleFromFirestore({ duration_s: '45', duration_minutes: 2 }, 'c').durationSeconds).toBe(120);
    expect(parseScheduleFromFirestore({ duration_s: 5000, duration_minutes: 3 }, 'd').durationSeconds).toBe(180);
    expect(scheduleDurationSeconds({ durationMinutes: 4 })).toBe(240);
  });

  it('WEB-578-04 a escala do formulário é a mesma da rega manual (10–60 de 1 em 1, depois de 30 em 30)', () => {
    const owner = allowedSteps(false);
    expect(owner.slice(0, 3)).toEqual([10, 11, 12]);
    expect(owner).toContain(60);
    expect(owner).toContain(90);
    expect(owner).not.toContain(75);
    expect(owner[owner.length - 1]).toBe(900);
    expect(allowedSteps(true)[allowedSteps(true).length - 1]).toBe(300);
    // toda agenda antiga em minutos inteiros (1..15) cabe exatamente na escala
    for (let m = 1; m <= 15; m += 1) expect(owner).toContain(m * 60);
    const modal = src('features/schedules/components/ScheduleFormModal.tsx');
    expect(modal).toContain('<ManualDurationPicker');
    expect(modal).toContain('durationSeconds: validatedDuration');
    expect(modal).toContain('validateScheduleSecondsForCaller(durationSeconds, isDemoUser)');
    expect(modal).not.toContain('max={maxDurationMinutes}');
  });

  it('WEB-578-05 conflitos e totais em segundos: 30 s às 06:00 não encosta em 06:01', () => {
    expect(findConflicts([s('a', '06:00', [1], 30), s('b', '06:01', [1], 30)]).size).toBe(0);
    expect(findConflicts([s('a', '06:00', [1], 90), s('b', '06:01', [1], 30)]).has('b')).toBe(true);
    expect(secondsPerWeekday([s('a', '06:00', [1, 2], 45), s('b', '18:00', [1], 90)])).toEqual([135, 45, 0, 0, 0, 0, 0]);
    expect(minutesPerWeekday([s('a', '06:00', [1], 30)])[0]).toBe(0.5);
    expect(formatWateringTotal(45)).toBe('45 s');
    expect(formatWateringTotal(150)).toBe('2 min 30 s');
    expect(formatWateringTotal(3900)).toBe('1 h 05 min');
    const list = src('features/schedules/components/ScheduleList.tsx');
    expect(list).toContain('formatWateringTotal(scheduleDurationSeconds(sched))');
    expect(list).not.toMatch(/durationMinutes\} min/);
  });

  it('WEB-578-06 edição só em minutos apaga o duration_s velho (senão a regra recusa o par)', () => {
    const repo = src('features/schedules/api/scheduleRepository.ts');
    expect(repo).toContain('duration_s: deleteField()');
    expect(repo.match(/validateScheduleInputDuration\(input, isDemo\)/g)?.length).toBe(2);
  });
});

describe('UX-18 relógio analógico (24 h, estilo Android)', () => {
  it('WEB-578-07 toque: anel de fora 12, 1…11; anel de dentro 00, 13…23', () => {
    expect(hourFromPolar(0, OUTER_RING)).toBe(12);
    expect(hourFromPolar(0, INNER_RING)).toBe(0);
    expect(hourFromPolar(90, OUTER_RING)).toBe(3);
    expect(hourFromPolar(90, INNER_RING)).toBe(15);
    expect(hourFromPolar(330, OUTER_RING)).toBe(11);
    expect(hourFromPolar(330, 0.3)).toBe(23);
    expect(hourFromPolar(359, 0.95)).toBe(12);
    expect(hourFromPolar(196, OUTER_RING)).toBe(7);
  });

  it('WEB-578-08 minutos de 1 em 1 no arraste; posição volta ao mesmo valor', () => {
    expect(minuteFromAngle(0)).toBe(0);
    expect(minuteFromAngle(6)).toBe(1);
    expect(minuteFromAngle(180)).toBe(30);
    expect(minuteFromAngle(357)).toBe(0);
    for (let h = 0; h < 24; h += 1) {
      const p = hourPosition(h);
      expect(hourFromPolar(p.angle, p.ring)).toBe(h);
    }
    for (let m = 0; m < 60; m += 1) expect(minuteFromAngle(minutePosition(m).angle)).toBe(m);
  });

  it('WEB-578-09 geometria do ponto: topo = 0°, direita = 90°, embaixo = 180°; distância relativa', () => {
    expect(polarFromOffset(0, -100, 100)).toEqual({ angle: 0, ratio: 1 });
    expect(polarFromOffset(50, 0, 100).angle).toBe(90);
    expect(polarFromOffset(0, 50, 100)).toEqual({ angle: 180, ratio: 0.5 });
    expect(polarFromOffset(-10, 0, 100).angle).toBe(270);
    const top = toPercent(0, OUTER_RING);
    expect(top.left).toBeCloseTo(50);
    expect(top.top).toBeCloseTo(10);
    expect(wrapStep(23, 1, 'hour')).toBe(0);
    expect(wrapStep(0, -1, 'hour')).toBe(23);
    expect(wrapStep(58, 5, 'minute')).toBe(3);
  });

  it('WEB-578-10 tela: HH e MM digitáveis, mostrador com papel de slider e 24 rótulos de hora', () => {
    const html = renderToStaticMarkup(createElement(ClockTimePicker, { id: 'schedule-time-input', value: '18:05', onChange: () => undefined }));
    expect(html).toContain('role="slider"');
    expect(html).toContain('data-mode="hour"');
    expect(html).toContain('aria-valuenow="18"');
    expect(html).toContain('data-testid="time-dial-knob"');
    expect(html).toContain('id="schedule-time-input"');
    expect(html.match(/role="spinbutton"/g)?.length).toBe(2);
    for (const n of ['>12<', '>00<', '>13<', '>23<', '>11<']) expect(html).toContain(n);
    expect(html).toContain('touch-none');
    const c = src('features/schedules/components/ClockTimePicker.tsx');
    for (const k of ['onPointerDown', 'setPointerCapture', "setMode('minute')", 'onKeyDown={onDialKey}', "'PageUp'"]) expect(c).toContain(k);
  });
});
