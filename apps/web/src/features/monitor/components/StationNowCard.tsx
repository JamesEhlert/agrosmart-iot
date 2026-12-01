/**
 * =====================================================================================
 * ARQUIVO: src/features/monitor/components/StationNowCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * VERSÃO: v5.51.0
 * PROPÓSITO: Cartão "Agora na estação" no topo do Monitor: responde "está tudo bem?"
 *            em uma linha (ok / atenção / problema) e resume válvula, solo, próxima rega
 *            e o horário da estação (com o fuso). Regras em `../model/stationNow.ts`.
 *            Lê as agendas em tempo real (mesma assinatura da tela de Agenda) e atualiza
 *            o relógio a cada 30 s. Funciona igual para titular e convidado (só leitura).
 * =====================================================================================
 */
import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, CalendarClock, CheckCircle2, Clock, Droplets, Sprout, XCircle } from 'lucide-react';
import type { DeviceModel } from '../../devices/model/device.types';
import type { TelemetryModel } from '../../telemetry/model/telemetry.types';
import type { ScheduleModel } from '../../schedules/model/schedule.types';
import { subscribeToDeviceSchedules } from '../../schedules/api/scheduleRepository';
import { formatNextRunDay, formatRelative, nextRunOf } from '../../schedules/model/scheduleInsights';
import type { TelemetryFreshnessInfo } from '../../../shared/lib/formatters';
import { assessStationNow, NowLevel } from '../model/stationNow';

interface StationNowCardProps {
  device: DeviceModel;
  telemetry: TelemetryModel | null;
  freshness: TelemetryFreshnessInfo['status'];
}

const LEVEL_STYLE: Record<NowLevel, { box: string; text: string; icon: JSX.Element; label: string }> = {
  ok: {
    box: 'bg-emerald-50 border-emerald-200',
    text: 'text-brand',
    icon: <CheckCircle2 className="w-6 h-6" aria-hidden="true" />,
    label: 'Tudo certo',
  },
  attention: {
    box: 'bg-amber-50 border-amber-300',
    text: 'text-warning',
    icon: <AlertTriangle className="w-6 h-6" aria-hidden="true" />,
    label: 'Atenção',
  },
  problem: {
    box: 'bg-red-50 border-red-200',
    text: 'text-danger',
    icon: <XCircle className="w-6 h-6" aria-hidden="true" />,
    label: 'Problema',
  },
};

export function StationNowCard({ device, telemetry, freshness }: StationNowCardProps) {
  const [schedules, setSchedules] = useState<ScheduleModel[] | null>(null);
  const [schedulesError, setSchedulesError] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    setSchedules(null);
    setSchedulesError(false);
    const unsubscribe = subscribeToDeviceSchedules(
      device.id,
      (list) => {
        setSchedules(list);
        setSchedulesError(false);
      },
      () => setSchedulesError(true),
    );
    return () => unsubscribe();
  }, [device.id]);

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const tz = device.settings.timezoneOffset;

  const nextRun = useMemo(() => {
    if (!schedules) return null;
    let best: { run: NonNullable<ReturnType<typeof nextRunOf>>; label: string } | null = null;
    for (const s of schedules) {
      const run = nextRunOf(s, nowMs, tz);
      if (run && (!best || run.inMinutes < best.run.inMinutes)) best = { run, label: s.label };
    }
    return best
      ? { whenText: formatNextRunDay(best.run, nowMs, tz), relText: formatRelative(best.run.inMinutes), label: best.label || null }
      : null;
  }, [schedules, nowMs, tz]);

  const view = assessStationNow({
    isOnline: device.isOnline,
    freshness,
    hasTelemetry: Boolean(telemetry),
    soilMoisture: telemetry ? telemetry.soilMoisture : null,
    soilFault: Boolean(telemetry?.soilFault),
    rainDetected: Boolean(telemetry?.rainDetected),
    targetMoisture: device.settings.targetMoisture,
    valveOpen: device.state.valveOpen,
    valvePending: Boolean(device.state.valvePending),
    valveEndsAt: device.state.valveEndsAt,
    otaInProgress: Boolean(device.otaStatus?.inProgress),
    enableWeatherControl: device.settings.enableWeatherControl,
    nextRun,
    nowMs,
    tzOffset: tz,
  });

  const style = LEVEL_STYLE[view.level];
  const nextTile = schedulesError
    ? { title: 'Indisponível', detail: 'não foi possível ler as rotinas' }
    : schedules === null
      ? { title: '…', detail: 'carregando as rotinas' }
      : view.next;

  const tiles = [
    { key: 'valve', icon: <Droplets className="w-4 h-4" aria-hidden="true" />, label: 'Válvula', ...view.valve },
    { key: 'soil', icon: <Sprout className="w-4 h-4" aria-hidden="true" />, label: 'Umidade do solo', ...view.soil },
    { key: 'next', icon: <CalendarClock className="w-4 h-4" aria-hidden="true" />, label: 'Próxima rega', ...nextTile },
    {
      key: 'clock',
      icon: <Clock className="w-4 h-4" aria-hidden="true" />,
      label: 'Horário da estação',
      title: view.clock.time,
      detail: `${view.clock.tz} · agendas seguem este horário`,
    },
  ];

  return (
    <section aria-labelledby="station-now-title" data-testid="station-now-card" className={`rounded-2xl border p-5 shadow-sm ${style.box}`}>
      <div className="flex items-start gap-3">
        <div className={`shrink-0 mt-0.5 ${style.text}`}>{style.icon}</div>
        <div className="min-w-0">
          <p className={`text-[11px] font-extrabold uppercase tracking-wide ${style.text}`}>
            Agora na estação · {style.label}
          </p>
          <h2 id="station-now-title" className="text-lg font-extrabold text-ink leading-tight">
            {view.headline}
          </h2>
          <p className="text-sm text-ink-muted mt-0.5">{view.detail}</p>
        </div>
      </div>

      <dl className="mt-4 grid grid-cols-2 lg:grid-cols-4 gap-3">
        {tiles.map((t) => (
          <div key={t.key} className="bg-surface rounded-xl border border-line p-3 min-w-0">
            <dt className="flex items-center gap-1.5 text-xs font-bold text-ink-muted">
              {t.icon}
              {t.label}
            </dt>
            <dd className="mt-1">
              <span className="block text-base font-extrabold text-ink truncate">{t.title}</span>
              <span className="block text-xs text-ink-muted leading-snug">{t.detail}</span>
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
