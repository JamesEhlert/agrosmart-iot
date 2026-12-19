/**
 * =====================================================================================
 * ARQUIVO: src/features/water/components/WaterUsageCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * DATA DE ATUALIZAÇÃO: 2026-12-17T23:40:00Z (UTC)
 * VERSÃO: v5.85.0 (WEB-WATER-01 card "Água" + WEB-WATER-03 "de onde vem esse número")
 * PROPÓSITO: Consumo de água estimado no Monitor: hoje, 7 dias (barras), água que as regras não
 *            usaram (chuva, solo úmido), última rega e a explicação da vazão. Só leitura. Titular e
 *            convidado veem os mesmos totais; o convidado nunca vê as notas da calibração (nem lê o
 *            documento), e nenhum dos dois vê custo (fica para o WATER-COST-01).
 *            Sem gráfico pesado: barras em CSS (nada entra no pacote inicial além deste arquivo).
 * =====================================================================================
 */

import { useId, useState } from 'react';
import { ChevronDown, Droplets, RefreshCw } from 'lucide-react';
import { Card, CardHeader, Skeleton } from '../../../shared/ui';
import { formatAge } from '../../../shared/lib/relativeTime';
import type { DeviceModel } from '../../devices/model/device.types';
import { useWaterSummary } from '../hooks/useWaterSummary';
import {
  describeUsage,
  explainFlow,
  formatLiters,
  ORIGIN_LABEL,
  WATER_VALVE_INSTALLED,
  type WaterPeriod,
  type WaterSummary,
} from '../model/water';

const WEEKDAY = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];

/** "seg 14" a partir de "AAAA-MM-DD" (o dia já está no fuso da estação). */
export function barLabel(day: string): string {
  const d = new Date(`${day}T12:00:00Z`);
  return `${WEEKDAY[d.getUTCDay()]} ${String(d.getUTCDate())}`;
}

function regas(n: number): string {
  return n === 1 ? '1 rega' : `${n} regas`;
}

function Stat({ label, value, hint, tone = 'water' }: { label: string; value: string; hint: string; tone?: 'water' | 'saved' }) {
  return (
    <div className={`min-w-0 rounded-xl border px-2.5 py-2 sm:px-3 sm:py-2.5 ${tone === 'saved' ? 'border-brand-soft bg-brand-tint/40' : 'border-info-soft bg-info-tint/40'}`}>
      <p className="text-[11px] font-bold uppercase tracking-wide text-ink-muted truncate">{label}</p>
      <p className={`mt-0.5 text-base sm:text-lg font-extrabold tabular-nums whitespace-nowrap ${tone === 'saved' ? 'text-brand-strong' : 'text-info-strong'}`}>{value}</p>
      <p className="text-[11px] text-ink-muted leading-snug">{hint}</p>
    </div>
  );
}

function periodHint(p: WaterPeriod): string {
  if (p.irrigations === 0) return 'nenhuma rega';
  return p.withoutLiters > 0 ? `${regas(p.irrigations)} · ${p.withoutLiters} sem litros` : regas(p.irrigations);
}

function WeekBars({ summary }: { summary: WaterSummary }) {
  const max = Math.max(1, ...summary.bars.map((b) => b.liters + b.avoided));
  const aria = summary.bars
    .map((b) => `${barLabel(b.day)}: ${formatLiters(b.liters)}${b.avoided > 0 ? `, ${formatLiters(b.avoided)} economizados` : ''}`)
    .join('; ');
  return (
    <figure className="mt-4" aria-label={`Água por dia, últimos 7 dias. ${aria}`} role="img">
      <div className="flex items-end gap-1.5 h-24" aria-hidden="true">
        {summary.bars.map((b) => {
          const usedPct = (b.liters / max) * 100;
          const avoidedPct = (b.avoided / max) * 100;
          return (
            <div
              key={b.day}
              className="flex-1 h-full flex flex-col justify-end"
              title={`${barLabel(b.day)}: ${formatLiters(b.liters)}${b.avoided > 0 ? ` · ${formatLiters(b.avoided)} economizados` : ''}`}
            >
              {avoidedPct > 0 && (
                <div className="w-full rounded-t-md border border-dashed border-brand bg-brand-tint" style={{ height: `${avoidedPct}%` }} />
              )}
              <div
                className={`w-full bg-info ${avoidedPct > 0 ? '' : 'rounded-t-md'} ${b.isToday ? '' : 'opacity-70'}`}
                style={{ height: `${Math.max(usedPct, b.liters > 0 ? 3 : 0)}%` }}
              />
              {b.liters === 0 && b.avoided === 0 && <div className="w-full h-0.5 rounded bg-sunken" />}
            </div>
          );
        })}
      </div>
      <div className="mt-1 flex gap-1.5 text-[11px] font-semibold text-ink-muted" aria-hidden="true">
        {summary.bars.map((b) => (
          <span key={b.day} className={`flex-1 text-center ${b.isToday ? 'text-ink font-extrabold' : ''}`}>
            {b.isToday ? 'hoje' : barLabel(b.day)}
          </span>
        ))}
      </div>
      <figcaption className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-ink-muted">
        <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm bg-info" aria-hidden="true" />usada</span>
        <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-sm border border-dashed border-brand bg-brand-tint" aria-hidden="true" />economizada (chuva ou solo úmido: rega pulada)</span>
      </figcaption>
    </figure>
  );
}

export function WaterUsageCard({ device, isGuest }: { device: DeviceModel; isGuest: boolean }) {
  const tz = device.settings.timezoneOffset;
  const { summary, last, isLoading, isError, isFetching, refetch } = useWaterSummary(device.id, tz);
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const config = isGuest ? null : device.waterConfig ?? null;
  const explanation = explainFlow({ config, lastUsage: last?.usage ?? null }, tz);
  const ownerWithoutCalibration = !isGuest && !config;

  return (
    <Card data-testid="water-card">
      <CardHeader
        icon={<Droplets className="w-5 h-5" />}
        title="Água"
        subtitle={`Estimativa · ${explanation.headline}`}
        actions={
          <button
            type="button"
            onClick={() => refetch()}
            disabled={isFetching}
            aria-label="Atualizar o consumo de água"
            className="p-2 rounded-lg border border-line bg-surface text-ink hover:bg-sunken disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 text-brand ${isFetching ? 'animate-spin' : ''}`} aria-hidden="true" />
          </button>
        }
      />

      {!WATER_VALVE_INSTALLED && (
        <p className="mt-3 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-amber-50 border border-amber-200 text-[11px] font-bold text-warning" data-testid="water-bench-note">
          Simulação: a válvula ainda é um LED. Os litros mostram quanto a rega gastaria.
        </p>
      )}

      {ownerWithoutCalibration && (
        <p className="mt-3 text-xs text-ink-muted leading-relaxed" data-testid="water-no-calibration">
          A vazão ainda não foi calibrada: as regas ficam sem litros. Calibre pelo script
          <code className="mx-1 px-1 rounded bg-sunken text-[11px]">calibracao_vazao.py</code>
          (roteiro no repositório).
        </p>
      )}

      {isLoading ? (
        <div className="mt-4 grid grid-cols-3 gap-2" aria-busy="true">
          <Skeleton className="h-16" />
          <Skeleton className="h-16" />
          <Skeleton className="h-16" />
        </div>
      ) : isError || !summary ? (
        <p className="mt-4 text-xs text-danger font-semibold" role="alert">
          Não foi possível buscar o consumo de água agora. Toque em atualizar para tentar de novo.
        </p>
      ) : (
        <>
          <div className="mt-4 grid grid-cols-3 gap-2">
            <Stat label="Hoje" value={formatLiters(summary.today.liters)} hint={periodHint(summary.today)} />
            <Stat label="7 dias" value={formatLiters(summary.week.liters)} hint={periodHint(summary.week)} />
            <Stat
              tone="saved"
              label="Economia"
              value={formatLiters(summary.month.avoidedLiters)}
              hint={
                summary.month.avoidedCount > 0
                  ? `30 dias · ${regas(summary.month.avoidedCount)} pulada${summary.month.avoidedCount === 1 ? '' : 's'}${summary.savedShare !== null ? ` · ${Math.round(summary.savedShare * 100)} % do previsto` : ''}`
                  : '30 dias · nenhuma rega pulada'
              }
            />
          </div>

          {summary.hasAnyData ? (
            <WeekBars summary={summary} />
          ) : (
            <p className="mt-4 text-xs text-ink-muted">Nenhuma rega com litros nos últimos 30 dias.</p>
          )}

          {last && (
            <p className="mt-3 text-xs text-ink" data-testid="water-last">
              <span className="text-ink-muted">Última rega: </span>
              <span className="font-bold">{describeUsage(last.usage).text}</span>
              {last.at && <span className="text-ink-muted"> · {formatAge(last.at)}</span>}
            </p>
          )}
        </>
      )}

      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className="mt-4 w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl bg-sunken/60 hover:bg-sunken text-xs font-bold text-ink"
      >
        De onde vem esse número?
        <ChevronDown className={`w-4 h-4 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </button>
      {open && (
        <div id={panelId} className="mt-2 px-1 space-y-1.5 text-xs text-ink leading-relaxed" data-testid="water-explanation">
          {explanation.lines.map((l) => (
            <p key={l}>{l}</p>
          ))}
          {summary && summary.byOrigin.length > 0 && (
            <div className="pt-2">
              <p className="text-[11px] font-bold uppercase tracking-wide text-ink-muted">Quem pediu a água (30 dias)</p>
              <ul className="mt-1 space-y-0.5">
                {summary.byOrigin.map((o) => (
                  <li key={o.origin} className="flex justify-between gap-3">
                    <span>{ORIGIN_LABEL[o.origin]}</span>
                    <span className="font-bold tabular-nums">{formatLiters(o.liters)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
