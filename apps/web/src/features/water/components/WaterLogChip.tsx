/**
 * ARQUIVO: src/features/water/components/WaterLogChip.tsx — v5.85.0 (WEB-WATER-01)
 * Litros de uma rega ("≈ 6,0 L em 1 min") ou a água que a agenda pulada não usou ("≈ 3,0 L não
 * usados · solo já úmido") numa linha do histórico. Nada aparece em registros sem os campos.
 */
import { Droplets } from 'lucide-react';
import type { ActivityLogModel } from '../../events/model/event.types';
import { AVOIDED_LABEL, describeUsage, formatLiters } from '../model/water';

export function waterLogText(log: Pick<ActivityLogModel, 'water' | 'waterAvoided'>): { text: string; tone: 'used' | 'saved' | 'muted' } | null {
  if (log.waterAvoided) {
    return { text: `${formatLiters(log.waterAvoided.liters)} economizados · ${AVOIDED_LABEL[log.waterAvoided.code]}`, tone: 'saved' };
  }
  if (log.water) {
    const d = describeUsage(log.water);
    return { text: d.text, tone: d.hasLiters ? 'used' : 'muted' };
  }
  return null;
}

export function WaterLogChip({ log }: { log: Pick<ActivityLogModel, 'water' | 'waterAvoided'> }) {
  const w = waterLogText(log);
  if (!w) return null;
  const cls =
    w.tone === 'saved'
      ? 'bg-brand-tint text-brand-strong'
      : w.tone === 'used'
        ? 'bg-blue-50 text-info'
        : 'bg-sunken text-ink-muted';
  return (
    <span className={`mt-1 inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold ${cls}`} data-testid="water-log-chip">
      <Droplets className="w-3 h-3" aria-hidden="true" />
      {w.text}
    </span>
  );
}
