/**
 * =====================================================================================
 * ARQUIVO: src/features/schedules/components/ClockTimePicker.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-11T08:40:00Z (UTC)
 * VERSÃO: v5.78.0 (UX-18)
 * PROPÓSITO: Horário da agenda num relógio analógico no estilo do seletor do Android (pedido
 *            do titular em 11/12/2026, no lugar do seletor de +/− da 5.77.0):
 *            - em cima, HH e MM grandes: tocar escolhe o que o relógio mostra; também dá para
 *              digitar (alternativa acessível), com ↑/↓ e PageUp/PageDown;
 *            - o mostrador: tocar ou arrastar escolhe a hora (anel de fora 12, 1…11; anel de
 *              dentro 00, 13…23) e depois, sozinho, passa para os minutos (rótulos de 5 em 5,
 *              arraste de 1 em 1);
 *            - teclado no mostrador: setas ±1, PageUp/PageDown ±5 min ou ±1 h, Enter passa
 *              para os minutos.
 *            Sempre 24 h ("HH:MM"), o mesmo valor validado pelo schema e pelas regras.
 *            Cores pelos tokens do tema (claro e escuro).
 * =====================================================================================
 */

import { useEffect, useRef, useState } from 'react';
import { cleanDigits, joinTime, parseField, splitTime } from '../model/timePicker';
import {
  hourFromPolar,
  hourPosition,
  INNER_HOURS,
  INNER_RING,
  MINUTE_LABELS,
  minuteFromAngle,
  minutePosition,
  OUTER_HOURS,
  OUTER_RING,
  polarFromOffset,
  toPercent,
  wrapStep,
} from '../model/clockDial';

interface ClockTimePickerProps {
  id: string;
  value: string;
  onChange: (next: string) => void;
  disabled?: boolean;
}

type Mode = 'hour' | 'minute';

const pad = (n: number) => String(n).padStart(2, '0');

export function ClockTimePicker({ id, value, onChange, disabled = false }: ClockTimePickerProps) {
  const { h, m } = splitTime(value);
  const [mode, setMode] = useState<Mode>('hour');
  const [draft, setDraft] = useState<{ h: string; m: string }>({ h: pad(h), m: pad(m) });
  const dialRef = useRef<HTMLDivElement>(null);
  const minuteRef = useRef<HTMLInputElement>(null);
  const dragging = useRef(false);

  // valor de fora (abrir outra agenda) atualiza o que aparece nos campos
  useEffect(() => {
    setDraft({ h: pad(h), m: pad(m) });
  }, [h, m]);

  const set = (nh: number, nm: number) => {
    const next = joinTime(nh, nm);
    if (next !== value) onChange(next);
  };

  // ---------- campos HH e MM (tocar escolhe o modo; digitar também vale) ----------
  const commit = (field: 'h' | 'm') => {
    const n = parseField(draft[field], field);
    if (n === null) {
      setDraft({ h: pad(h), m: pad(m) });
      return;
    }
    if (field === 'h') set(n, m);
    else set(h, n);
  };

  const onFieldKey = (field: 'h' | 'm') => (e: React.KeyboardEvent<HTMLInputElement>) => {
    const mode: Mode = field === 'h' ? 'hour' : 'minute';
    const big = field === 'h' ? 1 : 5;
    const cur = field === 'h' ? h : m;
    let delta = 0;
    if (e.key === 'ArrowUp') delta = 1;
    else if (e.key === 'ArrowDown') delta = -1;
    else if (e.key === 'PageUp') delta = big;
    else if (e.key === 'PageDown') delta = -big;
    else if (e.key === 'Enter') { e.preventDefault(); commit(field); return; }
    if (!delta) return;
    e.preventDefault();
    const n = wrapStep(cur, delta, mode);
    if (field === 'h') set(n, m);
    else set(h, n);
  };

  const field = (f: 'h' | 'm') => {
    const fieldMode: Mode = f === 'h' ? 'hour' : 'minute';
    const active = mode === fieldMode;
    const label = f === 'h' ? 'Hora' : 'Minutos';
    const invalid = draft[f] !== '' && parseField(draft[f], f) === null;
    return (
      <input
        id={f === 'h' ? id : undefined}
        ref={f === 'm' ? minuteRef : undefined}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        role="spinbutton"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={f === 'h' ? 23 : 59}
        aria-valuenow={f === 'h' ? h : m}
        aria-valuetext={`${label}: ${pad(f === 'h' ? h : m)}`}
        aria-invalid={invalid || undefined}
        title={invalid ? (f === 'h' ? 'Hora de 00 a 23' : 'Minutos de 00 a 59') : `Tocar para escolher ${f === 'h' ? 'a hora' : 'os minutos'} no relógio, ou digitar`}
        data-testid={`time-${f}`}
        data-active={active ? 'true' : 'false'}
        disabled={disabled}
        value={draft[f]}
        maxLength={2}
        onFocus={(e) => {
          setMode(fieldMode);
          e.currentTarget.select();
        }}
        onClick={() => setMode(fieldMode)}
        onChange={(e) => {
          const digits = cleanDigits(e.target.value);
          setDraft((d) => ({ ...d, [f]: digits }));
          // duas casas na hora: vai sozinho para os minutos
          if (f === 'h' && digits.length === 2 && parseField(digits, 'h') !== null) {
            set(Number(digits), m);
            minuteRef.current?.focus();
          }
        }}
        onBlur={() => commit(f)}
        onKeyDown={onFieldKey(f)}
        className={`w-[5.5rem] h-[4.5rem] sm:w-24 sm:h-20 text-center rounded-2xl border-2 text-5xl font-semibold tabular-nums transition cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-50 ${
          invalid
            ? 'border-danger bg-sunken text-ink'
            : active
              ? 'border-brand bg-brand-soft text-brand-strong'
              : 'border-transparent bg-sunken text-ink hover:bg-subtle'
        }`}
      />
    );
  };

  // ---------- mostrador (tocar, arrastar, teclado) ----------
  const pickFromPointer = (clientX: number, clientY: number) => {
    const el = dialRef.current;
    if (!el) return;
    const box = el.getBoundingClientRect();
    const radius = box.width / 2;
    const { angle, ratio } = polarFromOffset(clientX - (box.left + radius), clientY - (box.top + box.height / 2), radius);
    if (mode === 'hour') set(hourFromPolar(angle, ratio), m);
    else set(h, minuteFromAngle(angle));
  };

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (disabled) return;
    e.preventDefault();
    dragging.current = true;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    e.currentTarget.focus({ preventScroll: true });
    pickFromPointer(e.clientX, e.clientY);
  };
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (dragging.current) pickFromPointer(e.clientX, e.clientY);
  };
  const onPointerUp = () => {
    if (!dragging.current) return;
    dragging.current = false;
    // como no Android: escolhida a hora, o relógio passa para os minutos
    if (mode === 'hour') setMode('minute');
  };

  const onDialKey = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const isHour = mode === 'hour';
    let delta = 0;
    if (e.key === 'ArrowUp' || e.key === 'ArrowRight') delta = 1;
    else if (e.key === 'ArrowDown' || e.key === 'ArrowLeft') delta = -1;
    else if (e.key === 'PageUp') delta = isHour ? 1 : 5;
    else if (e.key === 'PageDown') delta = isHour ? -1 : -5;
    else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      setMode(isHour ? 'minute' : 'hour');
      return;
    }
    if (!delta) return;
    e.preventDefault();
    if (isHour) set(wrapStep(h, delta, 'hour'), m);
    else set(h, wrapStep(m, delta, 'minute'));
  };

  const sel = mode === 'hour' ? hourPosition(h) : minutePosition(m);
  const knob = toPercent(sel.angle, sel.ring);
  const onLabel = mode === 'minute' && m % 5 !== 0 ? null : mode === 'hour' ? h : m;

  const label = (n: number, ring: number, index: number, small: boolean) => {
    const pos = toPercent(index * 30, ring);
    const selected = onLabel === n;
    return (
      <span
        key={`${ring}-${n}`}
        aria-hidden="true"
        className={`absolute -translate-x-1/2 -translate-y-1/2 w-9 h-9 sm:w-10 sm:h-10 flex items-center justify-center rounded-full tabular-nums pointer-events-none ${
          small ? 'text-xs sm:text-[13px] font-medium' : 'text-sm sm:text-base font-semibold'
        } ${selected ? 'text-white' : small ? 'text-ink-muted' : 'text-ink'}`}
        style={{ left: `${pos.left}%`, top: `${pos.top}%` }}
      >
        {mode === 'minute' || n === 0 ? pad(n) : n}
      </span>
    );
  };

  const valueText =
    mode === 'hour' ? `Hora ${pad(h)}. Setas mudam 1 hora; Enter passa para os minutos.` : `Minutos ${pad(m)}. Setas mudam 1 minuto; PageUp e PageDown, 5.`;

  return (
    <div className="flex flex-col items-center gap-4" data-testid="time-picker">
      <div className="flex items-center justify-center gap-2" role="group" aria-label="Horário da rega (24 h)">
        {field('h')}
        <span className="text-5xl font-semibold text-ink-muted pb-1" aria-hidden="true">:</span>
        {field('m')}
      </div>

      <div
        ref={dialRef}
        role="slider"
        tabIndex={disabled ? -1 : 0}
        aria-label={mode === 'hour' ? 'Relógio: escolher a hora' : 'Relógio: escolher os minutos'}
        aria-valuemin={0}
        aria-valuemax={mode === 'hour' ? 23 : 59}
        aria-valuenow={mode === 'hour' ? h : m}
        aria-valuetext={valueText}
        aria-disabled={disabled || undefined}
        data-testid="time-dial"
        data-mode={mode}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onKeyDown={onDialKey}
        className={`relative w-60 h-60 sm:w-64 sm:h-64 rounded-full bg-sunken border border-line select-none touch-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus ${
          disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'
        }`}
      >
        {/* ponteiro: do centro até a bolinha */}
        <span
          aria-hidden="true"
          className="absolute left-1/2 bottom-1/2 w-0.5 bg-brand origin-bottom pointer-events-none"
          style={{ height: `${sel.ring * 50}%`, transform: `translateX(-50%) rotate(${sel.angle}deg)` }}
        />
        <span aria-hidden="true" className="absolute left-1/2 top-1/2 w-2 h-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-brand pointer-events-none" />
        <span
          aria-hidden="true"
          data-testid="time-dial-knob"
          className="absolute -translate-x-1/2 -translate-y-1/2 w-9 h-9 sm:w-10 sm:h-10 rounded-full bg-brand flex items-center justify-center pointer-events-none"
          style={{ left: `${knob.left}%`, top: `${knob.top}%` }}
        >
          {onLabel === null && <span className="w-1.5 h-1.5 rounded-full bg-surface" />}
        </span>

        {mode === 'hour'
          ? [
              ...OUTER_HOURS.map((n, i) => label(n, OUTER_RING, i, false)),
              ...INNER_HOURS.map((n, i) => label(n, INNER_RING, i, true)),
            ]
          : MINUTE_LABELS.map((n, i) => label(n, OUTER_RING, i, false))}
      </div>

      <p className="text-[11px] text-ink-muted text-center" aria-hidden="true">
        {mode === 'hour'
          ? 'Toque ou arraste para a hora (anel de dentro: 00 e 13 a 23).'
          : 'Agora os minutos. Toque em HH para voltar à hora.'}
      </p>
    </div>
  );
}
