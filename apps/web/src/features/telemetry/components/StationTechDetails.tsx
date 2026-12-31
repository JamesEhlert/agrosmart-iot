/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/components/StationTechDetails.tsx
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.91.0 (WEB-BAT-01: tensões da tomada e da bateria); v5.87.0 (WEB-NULL-ZERO-01: chuva sem leitura mostra "--"); v5.73.0 (UX-09)
 * PROPÓSITO: Detalhes técnicos da estação DENTRO do card "Saúde da estação" (antes era a janela
 *            "Inspeção de telemetria e FreeRTOS", aberta por um segundo clique). Pedido do titular
 *            (11/12/2026): um card só; expandir já mostra tudo.
 *            Mesmos dados da janela antiga, em lista compacta. As tensões da tomada e da
 *            bateria aparecem com o firmware 5.36.0+ (antes ficavam fora da tela), inclusive antes de
 *            a estação armar: servem para comparar com o multímetro na montagem.
 * =====================================================================================
 */

import { CheckCircle2, AlertOctagon } from 'lucide-react';
import type { TelemetryModel } from '../model/telemetry.types';
import { formatVolts } from '../model/stationPower';
import {
  classifyRssiQuality,
  formatFreeHeap,
  formatPendingBytes,
  formatResetReason,
  formatUptime,
  formatWithDeviceTimezone,
} from '../../../shared/lib/formatters';

interface StationTechDetailsProps {
  telemetry: TelemetryModel;
  timezoneOffset: number;
}

export function StationTechDetails({ telemetry, timezoneOffset }: StationTechDetailsProps) {
  const rssiInfo = classifyRssiQuality(telemetry.rssi);
  const heapTone =
    telemetry.freeHeap === null ? 'text-ink-muted' : telemetry.freeHeap >= 55000 ? 'text-brand' : 'text-warning';
  const walTone =
    telemetry.pendingBytes === null ? 'text-ink-muted' : telemetry.pendingBytes === 0 ? 'text-brand' : 'text-warning';

  const groups: Array<{ title: string; rows: Array<{ k: string; v: string; tone?: string }> }> = [
    {
      title: 'Placa e memória',
      rows: [
        { k: 'Firmware (partição)', v: `${telemetry.fw ? `v${telemetry.fw}` : '--'} (${telemetry.part ?? 'partição não informada'})` },
        { k: 'Memória RAM livre', v: formatFreeHeap(telemetry.freeHeap), tone: heapTone },
        { k: 'Tempo ativo', v: formatUptime(telemetry.uptimeSeconds) },
        { k: 'Reinícios / último motivo', v: `#${telemetry.bootCount ?? '--'} (${formatResetReason(telemetry.resetReason)})` },
      ],
    },
    {
      title: 'Conexão',
      rows: [
        { k: 'Sinal do Wi-Fi', v: telemetry.rssi !== null ? `${telemetry.rssi} dBm (${rssiInfo.label})` : 'Não informado' },
        {
          k: 'Quedas de Wi-Fi / reconexões',
          v: `${telemetry.wifiDisconnects !== null ? `${telemetry.wifiDisconnects} Wi-Fi` : 'n/d'} • ${
            telemetry.mqttReconnects !== null ? `${telemetry.mqttReconnects} nuvem` : 'n/d'
          }`,
        },
        { k: 'Regas barradas por chuva na placa', v: `${telemetry.rainInterlocks}` },
      ],
    },
    {
      title: 'Cartão de memória e leituras brutas',
      rows: [
        { k: 'Fila de envio (cartão)', v: formatPendingBytes(telemetry.pendingBytes), tone: walTone },
        { k: 'Erros do cartão / linhas isoladas', v: `${telemetry.sdErrors} • ${telemetry.corruptLines}` },
        { k: 'Leitura bruta (solo / chuva)', v: `${telemetry.soilRaw ?? '--'} / ${telemetry.rainRaw ?? '--'} (${telemetry.rainPct ?? '--'}%)` },
        ...(telemetry.teleIntMs !== null
          ? [{
              k: 'Gravado na placa',
              v: `a cada ${Math.round(telemetry.teleIntMs / 1000)} s • seco ${telemetry.soilDry ?? '--'} • molhado ${telemetry.soilWet ?? '--'}`,
            }]
          : []),
      ],
    },
    ...(telemetry.power
      ? [{
          title: 'Energia',
          rows: [
            { k: 'Tensão da tomada (fonte da estação)', v: formatVolts(telemetry.power.mainsV) ?? '--' },
            { k: 'Tensão da bateria de reserva', v: formatVolts(telemetry.power.batteryV) ?? 'sem leitura' },
            { k: 'Vigia da tomada', v: telemetry.power.armed ? 'ativo' : 'ainda não ativado' },
          ],
        }]
      : []),
  ];

  const buses = [
    { label: 'Cartão SD', ok: telemetry.sdOk, paused: !telemetry.sdOk && telemetry.sdPausedBySafeMode === true },
    { label: 'Relógio', ok: telemetry.rtcOk },
    { label: 'Sensor do ar', ok: telemetry.ahtOk },
    { label: 'Sensor do solo', ok: !telemetry.soilFault },
  ];

  return (
    <section data-testid="health-tech" aria-label="Detalhes técnicos" className="mt-4 pt-4 border-t border-line">
      <div className="flex flex-wrap items-baseline justify-between gap-2 mb-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-ink-muted">Detalhes técnicos</h3>
        <span className="text-[11px] text-ink-muted">
          Leitura de {formatWithDeviceTimezone(telemetry.timestamp, timezoneOffset)}
        </span>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 mb-3">
        {buses.map((bus) => (
          <div
            key={bus.label}
            className={`px-2 py-1.5 rounded-lg border text-[11px] font-bold flex items-center gap-1.5 ${
              bus.ok ? 'bg-emerald-50 border-emerald-200 text-brand' : 'paused' in bus && bus.paused ? 'bg-amber-50 border-amber-200 text-warning' : 'bg-red-50 border-red-200 text-danger'
            }`}
          >
            {bus.ok ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" /> : <AlertOctagon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />}
            <span className="truncate">{bus.label}{bus.ok ? '' : 'paused' in bus && bus.paused ? ': pausado' : ': falha'}</span>
          </div>
        ))}
      </div>

      <div className="space-y-3">
        {groups.map((g) => (
          <div key={g.title}>
            <h4 className="text-[11px] font-semibold text-ink-muted mb-1">{g.title}</h4>
            <dl className="rounded-xl bg-sunken/60 border border-line divide-y divide-line text-xs">
              {g.rows.map((r) => (
                <div key={r.k} className="flex items-center justify-between gap-3 px-3 py-1.5">
                  <dt className="text-ink-muted">{r.k}</dt>
                  <dd className={`font-bold text-right ${r.tone ?? 'text-ink'}`}>{r.v}</dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
      </div>
    </section>
  );
}
