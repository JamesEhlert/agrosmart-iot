/**
 * =====================================================================================
 * ARQUIVO: src/features/monitor/components/StationNowCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * VERSÃO: v5.87.0 (recebe a causa do erro das leituras e o relógio adiantado; avisa sensor de solo ou do ar
 *         sem leitura, respeitando os sensores que a estação tem: WEB-NOW-SENSOR-01); v5.82.1 (WEB-STALE-FOCUS-01: recebe `telemetryCheckFailed`); v5.81.3 (WEB-NOW-UNCERT-01: lê o estado do comando do card da irrigação; na dúvida
 *          mostra "não confirmado" e o atalho para a parada); v5.56.0 (compacto: no celular, título + uma linha de chips com "Detalhes" para abrir
 *          os quadros; no computador, os 4 quadros numa linha mais baixa); v5.51.0
 * PROPÓSITO: Cartão "Agora na estação" no topo do Monitor: responde "está tudo bem?"
 *            em uma linha (ok / atenção / problema) e resume válvula, solo, próxima rega
 *            e o horário da estação (com o fuso). Regras em `../model/stationNow.ts`.
 *            Lê as agendas em tempo real (mesma assinatura da tela de Agenda) e atualiza
 *            o relógio a cada 30 s. Funciona igual para titular e convidado (só leitura).
 * =====================================================================================
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { HideFooter } from '../../../shared/ui/HideFooter';
import { AlertTriangle, CalendarClock, CheckCircle2, ChevronDown, Clock, Droplets, Sprout, XCircle } from 'lucide-react';
import type { DeviceModel } from '../../devices/model/device.types';
import type { TelemetryModel } from '../../telemetry/model/telemetry.types';
import type { ScheduleModel } from '../../schedules/model/schedule.types';
import { subscribeToDeviceSchedules } from '../../schedules/api/scheduleRepository';
import { formatNextRunDay, formatRelative, nextRunOf } from '../../schedules/model/scheduleInsights';
import type { TelemetryFreshnessInfo } from '../../../shared/lib/formatters';
import { assessStationNow, NowLevel } from '../model/stationNow';
import { offlinePowerHint, valvePowerBlock } from '../../telemetry/model/stationPower';
import { isOtaEffectivelyActive } from '../../firmware-update/model/otaLiveness';
import { useValveCommandStatus } from '../../irrigation/model/valveCommandStatus';

interface StationNowCardProps {
  device: DeviceModel;
  telemetry: TelemetryModel | null;
  freshness: TelemetryFreshnessInfo['status'];
  /** web 5.82.1 (WEB-STALE-FOCUS-01): o site não conseguiu conferir as leituras na nuvem. */
  telemetryCheckFailed?: boolean;
  /** web 5.87.0 (WEB-ERR-STATUS-01): motivo da falha ao buscar as leituras, já em texto. */
  telemetryError?: { headline: string; detail: string } | null;
  /** web 5.87.0 (WEB-TS-FUTURE-01): leitura com horário à frente do relógio deste aparelho. */
  clockAhead?: boolean;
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

export function StationNowCard({
  device,
  telemetry,
  freshness,
  telemetryCheckFailed = false,
  telemetryError = null,
  clockAhead = false,
}: StationNowCardProps) {
  const [schedules, setSchedules] = useState<ScheduleModel[] | null>(null);
  const [schedulesError, setSchedulesError] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  // web 5.81.3 (WEB-NOW-UNCERT-01): o mesmo estado do comando que o card da irrigação mostra.
  const command = useValveCommandStatus(device.id);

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
  // v5.56.0: no celular os quadros ficam recolhidos até tocar em "Detalhes"
  const [expanded, setExpanded] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);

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

  const caps = device.settings.capabilities;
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
    otaInProgress: isOtaEffectivelyActive(device.otaStatus, nowMs),  // v5.60.0: com prazo
    enableWeatherControl: device.settings.enableWeatherControl,
    nextRun,
    nowMs,
    tzOffset: tz,
    command,
    telemetryCheckFailed,
    telemetryError,
    clockAhead,
    powerBlock: valvePowerBlock(telemetry?.power),
    offlineHint: offlinePowerHint(telemetry),
    // web 5.87.0: só cobra o sensor que a estação tem (`settings.capabilities`).
    soilMissing: Boolean(
      telemetry && caps.includes('soil') && !telemetry.soilFault && telemetry.soilMoisture === null,
    ),
    airSensorFault: Boolean(
      telemetry &&
        caps.includes('air') &&
        (!telemetry.ahtOk || telemetry.airTemp === null || telemetry.airHumidity === null),
    ),
  });
  const commandInDoubt = command.uncertain && !command.busyAction;

  const style = LEVEL_STYLE[view.level];
  const nextTile = schedulesError
    ? { title: 'Indisponível', detail: 'não foi possível ler as rotinas' }
    : schedules === null
      ? { title: '…', detail: 'carregando as rotinas' }
      : view.next;

  const tiles = [
    { key: 'valve', short: 'Válvula', icon: <Droplets className="w-4 h-4" aria-hidden="true" />, label: 'Válvula', ...view.valve },
    { key: 'soil', short: 'Solo', icon: <Sprout className="w-4 h-4" aria-hidden="true" />, label: 'Umidade do solo', ...view.soil,
      chip: telemetry?.soilFault ? 'Falha' : undefined },
    { key: 'next', short: 'Rega', icon: <CalendarClock className="w-4 h-4" aria-hidden="true" />, label: 'Próxima rega', ...nextTile,
      // chip do celular: só o horário ("06:00") ou "—" quando não há rotina ativa
      chip: nextTile.title === 'Nenhuma' ? '—' : (nextTile.title.match(/\d{1,2}:\d{2}/)?.[0] ?? undefined) },
    {
      key: 'clock',
      short: 'Hora',
      icon: <Clock className="w-4 h-4" aria-hidden="true" />,
      label: 'Horário da estação',
      title: view.clock.time,
      detail: `${view.clock.tz} · agendas seguem este horário`,
    },
  ];

  return (
    <section aria-labelledby="station-now-title" data-testid="station-now-card" className={`rounded-2xl border p-3.5 shadow-sm ${style.box}`}>
      {/* v5.72.0 (UX-04): no computador também é uma faixa fina — título à esquerda, 4 valores à direita */}
      <div className="flex flex-col lg:flex-row lg:items-center gap-2.5 lg:gap-4">
        <div className="flex items-start gap-2.5 min-w-0 lg:flex-1">
          <div className={`shrink-0 ${style.text}`}>{style.icon}</div>
          <div className="min-w-0 flex-1">
            <p className={`text-[11px] font-extrabold uppercase tracking-wide ${style.text}`}>
              Agora na estação
            </p>
            <h2 id="station-now-title" className="text-base font-extrabold text-ink leading-tight">
              {view.headline}
            </h2>
            {/* v5.72.0: a frase de apoio só aparece quando há algo a explicar (no "tudo certo" repetia o título) */}
            {view.level !== 'ok' && <p className="text-sm text-ink-muted mt-0.5" data-testid="station-now-detail">{view.detail}</p>}
            {commandInDoubt && (
              <a
                href="#controle-irrigacao"
                data-testid="station-now-stop-link"
                className="mt-1 inline-flex items-center gap-1 text-sm font-extrabold text-warning underline underline-offset-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand rounded"
              >
                Ir para a parada de segurança
              </a>
            )}
          </div>
        </div>

        {/* Os 4 valores numa linha só (rótulo pequeno + valor); "Detalhes" abre os quadros */}
        <ul className="grid grid-cols-4 gap-1.5 lg:w-[30rem] lg:shrink-0" aria-label="Resumo da estação" data-testid="station-now-chips">
          {tiles.map((t) => (
            <li key={t.key} className="min-w-0 rounded-lg bg-surface border border-line px-1.5 py-1 text-center">
              <span className="flex items-center justify-center gap-1 text-[11px] font-bold uppercase tracking-wide text-ink-muted truncate">
                {t.short}
              </span>
              <span className="block text-xs font-extrabold text-ink truncate" title={t.title}>{'chip' in t && t.chip ? t.chip : t.title}</span>
            </li>
          ))}
        </ul>
      </div>
      <button ref={toggleRef} type="button" onClick={() => setExpanded((v) => !v)} aria-expanded={expanded} aria-controls="station-now-details"
        data-testid="station-now-toggle"
        className="mt-1 -mb-0.5 inline-flex min-h-6 items-center gap-0.5 rounded-lg px-1 py-0.5 text-xs font-bold text-ink-soft hover:text-ink underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-brand">
        {expanded ? 'Ocultar detalhes' : 'Ver detalhes'}
        <ChevronDown className={`w-4 h-4 transition-transform ${expanded ? 'rotate-180' : ''}`} aria-hidden="true" />
      </button>

      <dl id="station-now-details" className={`mt-2 grid-cols-2 lg:grid-cols-4 gap-2 lg:gap-3 ${expanded ? 'grid' : 'hidden'}`}>
        {tiles.map((t) => (
          <div key={t.key} className="bg-surface rounded-xl border border-line px-3 py-2 min-w-0">
            <dt className="flex items-center gap-1.5 text-xs font-bold text-ink-muted">
              {t.icon}
              {t.label}
            </dt>
            <dd className="mt-0.5">
              <span className="block text-base font-extrabold text-ink truncate">{t.title}</span>
              <span className="block text-xs text-ink-muted leading-snug">{t.detail}</span>
            </dd>
          </div>
        ))}
      </dl>
      {/* v5.80.1 (UX-30): fechar também pelo fim (no celular o botão de cima sai da tela) */}
      {expanded && <HideFooter onHide={() => setExpanded(false)} returnTo={toggleRef} className="mt-2 bg-surface/60" testId="station-now-hide" />}
    </section>
  );
}
