/**
 * =====================================================================================
 * ARQUIVO: src/features/irrigation/components/ManualDurationPicker.tsx
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.73.0 (UX-06)
 * PROPÓSITO: Escolha da duração da rega manual em segundos: controle deslizante sobre a escala
 *            (10–60 s de 1 em 1, depois de 30 em 30 s) com botões − e + para o ajuste fino no
 *            celular. Usado no card da válvula ("desta vez") e em Configurações (tempo padrão).
 * =====================================================================================
 */
import { Minus, Plus } from 'lucide-react';
import {
  allowedSteps,
  formatManualDuration,
  snapManualSeconds,
  stepBy,
  stepIndexOf,
} from '../model/manualDuration';

interface ManualDurationPickerProps {
  id: string;
  label: string;
  valueSeconds: number;
  onChange: (seconds: number) => void;
  isDemoUser: boolean;
  disabled?: boolean;
}

export function ManualDurationPicker({ id, label, valueSeconds, onChange, isDemoUser, disabled = false }: ManualDurationPickerProps) {
  const steps = allowedSteps(isDemoUser);
  const value = snapManualSeconds(valueSeconds, isDemoUser);
  const index = stepIndexOf(value, isDemoUser);
  const atMin = index <= 0;
  const atMax = index >= steps.length - 1;
  const stepBtn =
    'w-9 h-9 shrink-0 inline-flex items-center justify-center rounded-lg border border-line bg-surface text-ink-soft enabled:hover:bg-sunken transition disabled:opacity-40 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-brand';

  return (
    <div className="space-y-1.5" data-testid="manual-duration-picker">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={id} className="text-xs font-semibold text-ink">
          {label}
        </label>
        <output htmlFor={id} className="text-sm font-extrabold text-ink tabular-nums" aria-live="polite">
          {formatManualDuration(value)}
        </output>
      </div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          className={stepBtn}
          disabled={disabled || atMin}
          onClick={() => onChange(stepBy(value, -1, isDemoUser))}
          aria-label="Menos tempo"
        >
          <Minus className="w-4 h-4" aria-hidden="true" />
        </button>
        <input
          id={id}
          type="range"
          min={0}
          max={steps.length - 1}
          step={1}
          value={index}
          disabled={disabled}
          aria-valuetext={formatManualDuration(value)}
          onChange={(e) => onChange(steps[Number(e.target.value)] ?? value)}
          className="w-full accent-[#1976D2] cursor-pointer disabled:cursor-not-allowed"
        />
        <button
          type="button"
          className={stepBtn}
          disabled={disabled || atMax}
          onClick={() => onChange(stepBy(value, 1, isDemoUser))}
          aria-label="Mais tempo"
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>
      <div className="flex justify-between text-[11px] text-ink-muted px-11" aria-hidden="true">
        <span>{formatManualDuration(steps[0])}</span>
        <span>{formatManualDuration(steps[steps.length - 1])}</span>
      </div>
    </div>
  );
}
