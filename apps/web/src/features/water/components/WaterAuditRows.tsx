/**
 * ARQUIVO: src/features/water/components/WaterAuditRows.tsx — v5.85.0 (WEB-WATER-01/03)
 * Bloco "Água" na janela "Auditoria da operação": litros estimados, tempo aberto e de onde veio esse
 * tempo, vazão usada (com a margem e se é provisória). Agenda pulada: a água que ela não usou.
 */
import { Droplets } from 'lucide-react';
import type { ActivityLogModel } from '../../events/model/event.types';
import {
  AVOIDED_LABEL,
  DURATION_SOURCE_LABEL,
  formatFlow,
  formatLiters,
  formatOpenTime,
  WATER_VALVE_INSTALLED,
} from '../model/water';

export function WaterAuditRows({ log }: { log: Pick<ActivityLogModel, 'water' | 'waterAvoided'> }) {
  const w = log.water;
  const a = log.waterAvoided;
  if (!w && !a) return null;
  return (
    <div className="mb-4 p-3.5 rounded-xl border border-info-soft bg-info-tint/30 text-xs space-y-1.5" data-testid="water-audit">
      <p className="flex items-center gap-1.5 font-extrabold text-ink">
        <Droplets className="w-4 h-4 text-info" aria-hidden="true" /> Água (estimativa)
      </p>
      {a && (
        <p>
          Esta agenda não regou ({AVOIDED_LABEL[a.code]}): ficaram <strong>{formatLiters(a.liters)}</strong> sem usar.
        </p>
      )}
      {w && (
        <>
          <p>
            <span className="text-ink-muted">Litros: </span>
            <strong>{w.durationSource === 'not_opened' ? '0 L (a válvula não abriu)' : w.litersEst !== null ? formatLiters(w.litersEst) : 'sem estimativa'}</strong>
          </p>
          <p>
            <span className="text-ink-muted">Válvula aberta: </span>
            <strong>{formatOpenTime(w.valveOpenS)}</strong>
            <span className="text-ink-muted"> ({DURATION_SOURCE_LABEL[w.durationSource]})</span>
          </p>
          <p>
            <span className="text-ink-muted">Vazão usada: </span>
            <strong>
              {w.flowLpm !== null
                ? `${formatFlow(w.flowLpm)}${w.provisional ? ', provisória' : ''}${w.uncertaintyPct !== null ? `, ±${w.uncertaintyPct} %` : ''}`
                : 'nenhuma calibração na época'}
            </strong>
          </p>
        </>
      )}
      <p className="text-ink-muted">
        Litros = vazão × tempo aberto. Sem sensor de vazão, é uma estimativa
        {WATER_VALVE_INSTALLED ? '.' : '; a válvula ainda é um LED, então é quanto a rega gastaria.'}
      </p>
    </div>
  );
}
