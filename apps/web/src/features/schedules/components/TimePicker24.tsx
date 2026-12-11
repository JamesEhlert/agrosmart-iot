/**
 * =====================================================================================
 * ARQUIVO: src/features/schedules/components/TimePicker24.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-11T07:50:00Z (UTC)
 * VERSÃO: v5.77.0
 * PROPÓSITO: (UX-17) Seletor de horário da agenda no lugar do campo de horário nativo do navegador
 *            (colunas antigas, ruins no mouse e no dedo). Hora e minuto grandes, botões
 *            de + e − (1 h e 5 min) com alvo de toque de 44 px, digitação direta, setas do
 *            teclado (↑/↓; PageUp/PageDown = 1 h ou 15 min) e atalhos de horários comuns.
 *            Sempre 24 h ("HH:MM"), o mesmo valor validado pelo schema e pelas regras.
 * =====================================================================================
 */

import { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronUp } from 'lucide-react';
import { cleanDigits, joinTime, parseField, splitTime, stepTime, TIME_SHORTCUTS } from '../model/timePicker';

interface TimePicker24Props {
  id: string;
  value: string;
  onChange: (next: string) => void;
  disabled?: boolean;
}

const pad = (n: number) => String(n).padStart(2, '0');

export function TimePicker24({ id, value, onChange, disabled = false }: TimePicker24Props) {
  const { h, m } = splitTime(value);
  const [draft, setDraft] = useState<{ h: string; m: string }>({ h: pad(h), m: pad(m) });
  const minuteRef = useRef<HTMLInputElement>(null);

  // valor de fora (atalho, edição de outra agenda) atualiza o que aparece nos campos
  useEffect(() => {
    setDraft({ h: pad(h), m: pad(m) });
  }, [h, m]);

  const commit = (field: 'h' | 'm') => {
    const n = parseField(draft[field], field);
    if (n === null) {
      setDraft({ h: pad(h), m: pad(m) });
      return;
    }
    const next = field === 'h' ? joinTime(n, m) : joinTime(h, n);
    setDraft({ h: next.slice(0, 2), m: next.slice(3) });
    if (next !== value) onChange(next);
  };

  const step = (field: 'h' | 'm', dir: 1 | -1, times = 1) => {
    let next = value;
    for (let i = 0; i < times; i += 1) next = stepTime(next, field, dir);
    onChange(next);
  };

  const onKeyDown = (field: 'h' | 'm') => (e: React.KeyboardEvent<HTMLInputElement>) => {
    const big = field === 'h' ? 1 : 3; // PageUp/PageDown: 1 h ou 15 min
    if (e.key === 'ArrowUp') { e.preventDefault(); step(field, 1); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); step(field, -1); }
    else if (e.key === 'PageUp') { e.preventDefault(); step(field, 1, big); }
    else if (e.key === 'PageDown') { e.preventDefault(); step(field, -1, big); }
    else if (e.key === 'Enter') { e.preventDefault(); commit(field); }
  };

  const fieldUi = (field: 'h' | 'm') => {
    const label = field === 'h' ? 'Hora' : 'Minutos';
    const stepText = field === 'h' ? '1 hora' : '5 minutos';
    const n = field === 'h' ? h : m;
    const invalid = draft[field] !== '' && parseField(draft[field], field) === null;
    return (
      <div className="flex flex-col items-center gap-1">
        <button
          type="button"
          tabIndex={-1}
          disabled={disabled}
          aria-label={`Mais ${stepText}`}
          onClick={() => step(field, 1)}
          className="w-14 h-11 inline-flex items-center justify-center rounded-xl bg-surface border border-line text-ink hover:bg-brand-soft/40 hover:text-brand-strong active:scale-95 transition disabled:opacity-40"
        >
          <ChevronUp className="w-5 h-5" aria-hidden="true" />
        </button>
        <input
          id={field === 'h' ? id : undefined}
          ref={field === 'm' ? minuteRef : undefined}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          role="spinbutton"
          aria-label={label}
          aria-valuemin={0}
          aria-valuemax={field === 'h' ? 23 : 59}
          aria-valuenow={n}
          aria-valuetext={`${label}: ${pad(n)}`}
          aria-invalid={invalid || undefined}
          title={invalid ? (field === 'h' ? 'Hora de 00 a 23' : 'Minutos de 00 a 59') : undefined}
          data-testid={`time-${field}`}
          disabled={disabled}
          value={draft[field]}
          maxLength={2}
          onFocus={(e) => e.currentTarget.select()}
          onChange={(e) => {
            const digits = cleanDigits(e.target.value);
            setDraft((d) => ({ ...d, [field]: digits }));
            // duas casas na hora: vai sozinho para os minutos
            if (field === 'h' && digits.length === 2 && parseField(digits, 'h') !== null) {
              onChange(joinTime(Number(digits), m));
              minuteRef.current?.focus();
            }
          }}
          onBlur={() => commit(field)}
          onKeyDown={onKeyDown(field)}
          className={`w-16 h-14 text-center rounded-xl border ${invalid ? 'border-danger' : 'border-line'} bg-surface text-3xl font-extrabold tabular-nums text-brand-strong focus:outline-none focus:border-brand focus:ring-2 focus:ring-brand/30 disabled:opacity-50`}
        />
        <button
          type="button"
          tabIndex={-1}
          disabled={disabled}
          aria-label={`Menos ${stepText}`}
          onClick={() => step(field, -1)}
          className="w-14 h-11 inline-flex items-center justify-center rounded-xl bg-surface border border-line text-ink hover:bg-brand-soft/40 hover:text-brand-strong active:scale-95 transition disabled:opacity-40"
        >
          <ChevronDown className="w-5 h-5" aria-hidden="true" />
        </button>
      </div>
    );
  };

  return (
    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-center gap-3 sm:gap-6" data-testid="time-picker">
      <div className="flex items-center justify-center gap-2" role="group" aria-label="Horário da rega (24 h)">
        {fieldUi('h')}
        <span className="text-3xl font-extrabold text-ink-muted pb-0.5" aria-hidden="true">:</span>
        {fieldUi('m')}
      </div>
      <div className="grid grid-cols-6 sm:grid-cols-3 gap-1.5 sm:w-60" role="group" aria-label="Horários comuns">
        {TIME_SHORTCUTS.map((t) => (
          <button
            key={t}
            type="button"
            disabled={disabled}
            aria-pressed={value === t}
            onClick={() => onChange(t)}
            className={`px-0 sm:px-2 py-1.5 min-h-[36px] sm:min-h-[40px] rounded-lg text-xs font-bold tabular-nums border transition ${
              value === t ? 'bg-brand text-white border-brand' : 'bg-surface border-line text-ink-muted hover:text-ink'
            }`}
          >
            {t}
          </button>
        ))}
      </div>
    </div>
  );
}
