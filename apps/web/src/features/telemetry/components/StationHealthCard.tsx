/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/components/StationHealthCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-07T21:30:00Z (UTC)
 * VERSÃO: v5.91.0 (WEB-BAT-01, WEB-WDX-01)
 * PROPÓSITO: Card "Saúde da Estação (Diagnóstico)" com Banner de Integridade de Hardware,
 *            métricas do bloco `sys` e abertura do Modal de Inspeção FreeRTOS.
 * CHANGELOG:
 * - v5.91.0: (WEB-BAT-01) quadro "Energia" (tomada, bateria de reserva) com o firmware 5.36.0+ já
 *            vigiando a tomada, e bloco com os detalhes; (WEB-WDX-01) bloco "Supervisor externo"
 *            (ESP32-C3, firmware 5.35.0+). Firmware que não manda os campos: card igual ao de antes.
 * - v5.72.0 (UX-03): card compacto. Fechado mostra só "está tudo bem?" e três sinais (Wi-Fi,
 *            cartão e fila); um clique abre o resto (firmware, tempo ativo, reinícios, proteções,
 *            cartão, autodiagnóstico, display) e a inspeção técnica. Alerta nunca fica escondido:
 *            o que não está verde aparece também com o card fechado.
 * - v5.64.0: vagas de confirmação pelo `ack_outbox_free` (firmware 5.30.3+); antes mostrava
 *            "0 de 8 vagas livres" com as entregues contadas como ocupadas.
 * - v5.62.0: (SD-3a) bloco "Cartão de memória" (uso, histórico, fila, gravações
 *            corrigidas) e (WEB-51) linha "Autodiagnóstico" (I²C, reinícios em série, campos
 *            omitidos). Só leitura da telemetria; aparece quando o firmware envia os campos.
 * - v5.73.0: (UX-09) um card só (pedido do titular): resumo maior com 4 sinais (Wi-Fi, cartão,
 *            fila de envio e firmware) e "Ver todos os detalhes" abre tudo, inclusive os detalhes
 *            técnicos que antes ficavam numa janela à parte (`StationTechDetails`).
 * - v5.25.0: [Auditoria 02]
 *            1. Corrigida cor da fila SD (WAL) e do RSSI quando os campos são `null`
 *               (exibe tom neutro em vez de verde "Sincronizado" ou vermelho de erro);
 *            2. Exibe partição como "partição n/d" quando ausente, sem presumir `app0`.
 * =====================================================================================
 */

import { useId, useRef, useState } from 'react';
import { HideFooter } from '../../../shared/ui/HideFooter';
import {
  Cpu,
  Wifi,
  HardDrive,
  ShieldCheck,
  AlertTriangle,
  Monitor,
  Activity,
  ChevronDown,
  UploadCloud,
  PlugZap,
  BatteryMedium,
  Eye,
} from 'lucide-react';
import { StationProtections, TelemetryModel } from '../model/telemetry.types';
import { describeLocalControlsSummary, readingAgeS } from '../model/localControls';
import { describeRecovery, describeStorage, HealthTone } from '../model/stationStorage';
import { describePower, describeSupervisor, PowerTone } from '../model/stationPower';
import { classifyRssiQuality, formatPendingBytes } from '../../../shared/lib/formatters';
import { StationTechDetails } from './StationTechDetails';
import { InfoTip } from '../../../shared/ui/InfoTip';
import { formatAge } from '../../../shared/lib/relativeTime';

interface StationHealthCardProps {
  telemetry: TelemetryModel | null;
  timezoneOffset: number;
  /** web 5.82.0 (WEB-FW-SRC-01): versão que a estação informou na conexão (a que o OTA usa). */
  connectionFw?: string | null;
}

/**
 * web 5.82.0 (WEB-FW-SRC-01): a saúde mostrava a versão da última leitura e a aba Firmware a da
 * conexão; com dado incompleto uma dizia "v5.32.2" e a outra "ainda não informada", sem dizer de
 * onde vinha cada uma. Agora o card diz a fonte e, se as duas divergirem, mostra as duas.
 */
export function firmwareTileText(
  telemetryFw: string | null | undefined,
  connectionFw: string | null | undefined,
  partition: string | null | undefined,
): { v: string; sub: string } {
  const tel = (telemetryFw ?? '').trim().replace(/^[vV]/, '');
  const con = (connectionFw ?? '').trim().replace(/^[vV]/, '');
  const part = (partition ?? '').trim();
  if (tel && con && tel !== con) return { v: `v${tel}`, sub: `última leitura; a conexão informou v${con}` };
  if (tel) return { v: `v${tel}`, sub: part ? `partição ${part} (última leitura)` : 'informada na última leitura' };
  if (con) return { v: `v${con}`, sub: 'informada na conexão' };
  return { v: '--', sub: 'aguardando a estação informar' };
}

/** AGRO_E1: capacidade da caixa de confirmações (ACK) do firmware 5.26.0. */
const ACK_OUTBOX_CAPACITY = 8;

/** AGRO_E1: linha "Proteções da estação" (só aparece com firmware 5.26.0+). */
export function describeProtections(p: StationProtections): { tone: 'ok' | 'warn' | 'alert'; items: string[] } {
  const items: string[] = [];
  // v5.64.0 (FW-ACK-7): o firmware 5.30.3+ envia as vagas realmente livres. `ack_outbox_used`
  // conta como ocupadas as confirmações já entregues (reaproveitáveis) e mostrava "0 de 8".
  if (p.ackOutboxFree !== null) {
    const free = Math.min(ACK_OUTBOX_CAPACITY, Math.max(0, p.ackOutboxFree));
    items.push(`Confirmações: ${free} de ${ACK_OUTBOX_CAPACITY} vagas livres`);
  } else if (p.ackOutboxUsed !== null) {
    // Firmware até 5.30.2: só há o total guardado (as já entregues entram na conta e são reaproveitadas).
    const used = Math.min(ACK_OUTBOX_CAPACITY, Math.max(0, p.ackOutboxUsed));
    items.push(`Confirmações: ${used} de ${ACK_OUTBOX_CAPACITY} registros guardados (os já entregues são reaproveitados)`);
  }
  items.push(p.floodRejects > 0 ? `Anti-rajada: ${p.floodRejects} LIGAR recusado(s) desde o boot` : 'Anti-rajada: nenhuma recusa desde o boot');
  if (p.ackWriteFail > 0 || p.ackAbandoned > 0) {
    items.push(`Memória de ACK: ${p.ackWriteFail} falha(s) de gravação, ${p.ackAbandoned} abandonada(s)`);
  }
  if (p.nvsFree !== null) items.push(`NVS: ${p.nvsFree} entradas livres`);
  // v5.64.0: sem nenhuma vaga reaproveitável o próximo LIGAR pode ser recusado -> atenção.
  const outboxFull = p.ackOutboxFree === 0;
  if (outboxFull) items.push('Sem vaga livre para confirmação: o próximo LIGAR pode ser recusado até a nuvem receber as pendentes');
  const tone = p.ackOutboxFault ? 'alert' : p.ackWriteFail > 0 || p.ackAbandoned > 0 || outboxFull ? 'warn' : 'ok';
  if (p.ackOutboxFault) items.unshift('Memória de confirmações em falha: LIGAR bloqueado por segurança');
  return { tone, items };
}

/** v5.62.0: classes por tom (verde / âmbar / vermelho), iguais às das proteções. */
function toneClass(tone: HealthTone | PowerTone): string {
  if (tone === 'neutral') return 'bg-subtle border-line text-ink-soft';
  return tone === 'alert'
    ? 'bg-red-50 border-red-200 text-danger'
    : tone === 'warn'
      ? 'bg-amber-50 border-amber-200 text-warning'
      : 'bg-emerald-50 border-emerald-200 text-brand';
}

/** v5.91.0: selo do ícone no quadro "Energia". */
const TILE_TONE_CLASS: Record<PowerTone, string> = {
  ok: 'bg-emerald-100 text-brand',
  warn: 'bg-amber-100 text-warning',
  alert: 'bg-red-100 text-danger',
  neutral: 'bg-slate-200 text-ink-muted',
};

export function StationHealthCard({
  telemetry,
  timezoneOffset,
  connectionFw = null,
}: StationHealthCardProps) {
  const [expanded, setExpanded] = useState(false);
  const detailsId = useId();
  const toggleRef = useRef<HTMLButtonElement>(null);

  if (!telemetry) return null;

  const rssiInfo = classifyRssiQuality(telemetry.rssi);
  const isHealthy = !telemetry.hasHardwareFault && telemetry.hardwareAlerts.length === 0;

  const rssiBadgeClass =
    rssiInfo.tone === 'success'
      ? 'bg-emerald-100 text-brand'
      : rssiInfo.tone === 'warning'
        ? 'bg-amber-100 text-warning'
        : rssiInfo.tone === 'error'
          ? 'bg-red-100 text-danger'
          : 'bg-slate-200 text-ink-muted';

  const sdPaused = !telemetry.sdOk && telemetry.sdPausedBySafeMode === true;
  const walBadgeClass = sdPaused
    ? 'bg-amber-100 text-warning'
    : !telemetry.sdOk
    ? 'bg-red-100 text-danger'
    : telemetry.pendingBytes === null
      ? 'bg-slate-200 text-ink-muted'
      : telemetry.pendingBytes === 0
        ? 'bg-emerald-100 text-brand'
        : 'bg-amber-100 text-warning';

  const protectionInfo = telemetry.protections ? describeProtections(telemetry.protections) : null;
  const protectionClass =
    protectionInfo?.tone === 'alert'
      ? 'bg-red-50 border-red-200 text-danger'
      : protectionInfo?.tone === 'warn'
        ? 'bg-amber-50 border-amber-200 text-warning'
        : 'bg-emerald-50 border-emerald-200 text-brand';

  // v5.72.0 (UX-03): o que precisa de atenção aparece com o card fechado também
  const storageInfo = telemetry.storage ? describeStorage(telemetry.storage, telemetry.sdOk) : null;
  const recoveryInfo = describeRecovery(telemetry.recovery);
  const attention: string[] = [];
  if (!isHealthy) attention.push(...(telemetry.hardwareAlerts.length ? telemetry.hardwareAlerts : ['Alerta de hardware na estação']));
  if (!telemetry.sdOk) {
    if (isHealthy) attention.push('Erro no cartão de memória');
  }
  else if (storageInfo && storageInfo.tone !== 'ok') attention.push(storageInfo.headline);
  if (protectionInfo && protectionInfo.tone !== 'ok') attention.push(protectionInfo.items[0]);
  if (recoveryInfo && recoveryInfo.tone !== 'ok') attention.push(recoveryInfo.items[0]);
  // v5.91.0: o defeito do sensor da tomada já está em `hardwareAlerts`
  const powerInfo = describePower(telemetry.power);
  const supervisorInfo = describeSupervisor(telemetry.supervisor);
  if (powerInfo?.alert && !telemetry.power?.senseFault) attention.push(powerInfo.alert);
  if (supervisorInfo?.alert) attention.push(supervisorInfo.alert);
  if (rssiInfo.tone === 'error') attention.push(`Wi-Fi ${rssiInfo.label.toLowerCase()}`);
  const allGood = attention.length === 0;
  const queueText = sdPaused
    ? 'pausada'
    : !telemetry.sdOk
    ? 'erro'
    : telemetry.pendingBytes === null
      ? '--'
      : telemetry.pendingBytes === 0
        ? 'em dia'
        : formatPendingBytes(telemetry.pendingBytes);
  const sdText = sdPaused
    ? 'pausado'
    : !telemetry.sdOk
    ? 'erro'
    : storageInfo?.usedPct != null
      ? `${storageInfo.usedPct}% usado`
      : 'OK';

  return (
    <div>
      <div className="flex items-center justify-between mb-3 px-1">
        <div>
          <h2 className="text-sm font-bold uppercase tracking-wider text-ink-muted">Saúde da estação</h2>
          <p className="text-xs text-ink-muted">
            Última leitura: <strong className="text-ink">{formatAge(telemetry.timestamp)}</strong> <InfoTip k="ultimaLeitura" align="left" />
          </p>
        </div>
      </div>

      <div className="bg-surface rounded-2xl border border-line shadow-sm" data-testid="health-card">
        {/* v5.73.0 (UX-09): resumo maior, sempre visível; "Ver todos os detalhes" abre o resto */}
        <div className="p-4 space-y-3" data-testid="health-summary">
          <div className="flex items-center justify-between gap-3">
            <span className={`inline-flex items-center gap-2 text-sm font-extrabold ${allGood ? 'text-brand' : 'text-warning'}`}>
              {allGood ? <ShieldCheck className="w-4 h-4 shrink-0" /> : <AlertTriangle className="w-4 h-4 shrink-0" />}
              {allGood ? 'Tudo certo' : `Atenção: ${attention.length} ${attention.length === 1 ? 'ponto' : 'pontos'}`}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2" data-testid="health-tiles">
            {[
              { icon: <Wifi className="w-4 h-4" />, k: 'Wi-Fi', v: rssiInfo.label, sub: telemetry.rssi !== null ? `${telemetry.rssi} dBm` : 'sem sinal', cls: rssiBadgeClass, tip: 'rssi' as const },
              { icon: <HardDrive className="w-4 h-4" />, k: 'Cartão', v: sdText, sub: telemetry.sdOk ? 'gravando leituras' : sdPaused ? 'modo seguro: direto para a nuvem' : 'sem gravação local', cls: walBadgeClass, tip: 'cartaoMemoria' as const },
              { icon: <UploadCloud className="w-4 h-4" />, k: 'Fila de envio', v: queueText, sub: sdPaused ? 'volta quando o modo seguro acabar' : 'à espera da nuvem', cls: walBadgeClass, tip: 'wal' as const },
              { icon: <Cpu className="w-4 h-4" />, k: 'Firmware', ...firmwareTileText(telemetry.fw, connectionFw, telemetry.part), cls: 'bg-brand/10 text-brand', tip: 'firmware' as const },
              // v5.91.0 (WEB-BAT-01): só depois que a estação passa a vigiar a tomada
              ...(powerInfo && telemetry.power?.armed
                ? [{
                    icon: telemetry.power.source === 'battery' ? <BatteryMedium className="w-4 h-4" /> : <PlugZap className="w-4 h-4" />,
                    k: 'Energia', v: powerInfo.title, sub: powerInfo.detail,
                    cls: TILE_TONE_CLASS[powerInfo.tone], tip: 'energia' as const, wide: true,
                  }]
                : []),
            ].map((t) => (
              <div key={t.k} className={`p-2.5 rounded-xl bg-sunken/60 border border-line flex items-center gap-2.5 min-w-0 ${'wide' in t && t.wide ? 'col-span-2' : ''}`}>
                <div className={`p-1.5 rounded-lg shrink-0 ${t.cls}`} aria-hidden="true">{t.icon}</div>
                <div className="min-w-0">
                  <span className="text-[11px] font-medium text-ink-muted flex items-center gap-1">
                    {t.k} <InfoTip k={t.tip} align="left" />
                  </span>
                  <span className="text-sm font-bold text-ink block truncate">{t.v}</span>
                  <span className="text-[11px] text-ink-muted block line-clamp-2">{t.sub}</span>
                </div>
              </div>
            ))}
          </div>

          {!allGood && !expanded && (
            <ul data-testid="health-attention" className="space-y-0.5 text-xs text-warning font-semibold">
              {attention.map((a, idx) => (
                <li key={idx}>• {a}</li>
              ))}
            </ul>
          )}

          <button
            ref={toggleRef}
            type="button"
            data-testid="health-toggle"
            aria-expanded={expanded}
            aria-controls={detailsId}
            onClick={() => setExpanded((v) => !v)}
            className="w-full inline-flex items-center justify-center gap-1 rounded-xl border border-line px-3 py-2 text-xs font-bold text-ink-soft hover:bg-sunken transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand"
          >
            {expanded ? 'Ocultar detalhes' : 'Ver todos os detalhes'}
            <ChevronDown className={`w-4 h-4 transition-transform ${expanded ? 'rotate-180' : ''}`} aria-hidden="true" />
          </button>
        </div>

        <div id={detailsId} hidden={!expanded} className="px-5 pb-5">
        {/* Banner de Integridade Física dos Periféricos */}
        {isHealthy ? (
          <div className="mb-3 px-3.5 py-2.5 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center gap-2.5 text-xs font-semibold text-brand">
            <ShieldCheck className="w-4 h-4 shrink-0" />
            <span>Cartão, relógio e sensores respondendo</span>
          </div>
        ) : (
          <div className="mb-3 p-3.5 rounded-xl bg-red-50 border border-red-200 text-xs text-danger space-y-1.5">
            <div className="flex items-center gap-2 font-bold">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>Alerta de hardware na estação</span>
            </div>
            <ul className="list-disc list-inside space-y-0.5 text-ink">
              {telemetry.hardwareAlerts.map((alert, idx) => (
                <li key={idx}>{alert}</li>
              ))}
            </ul>
          </div>
        )}

        {/* AGRO_E1: Proteções da estação (firmware 5.26.0+) */}
        {protectionInfo && (
          <div className={`mt-3 p-3 rounded-xl border text-xs ${protectionClass}`}>
            <div className="flex items-center gap-2 font-bold mb-1">
              <ShieldCheck className="w-4 h-4 shrink-0" />
              <span>Proteções da estação</span>
              <InfoTip k="protecoes" align="left" />
            </div>
            <ul className="space-y-0.5 text-ink">
              {protectionInfo.items.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>
        )}

        {/* v5.62.0 (SD-3a): cartão de memória (firmware 5.30.0+) */}
        {storageInfo && (() => {
          const st = storageInfo;
          const barColor = st.tone === 'alert' ? 'bg-danger' : st.tone === 'warn' ? 'bg-amber-500' : 'bg-brand';
          return (
            <div data-testid="health-storage" className={`mt-3 p-3 rounded-xl border text-xs ${toneClass(st.tone)}`}>
              <div className="flex items-center gap-2 font-bold mb-1">
                <HardDrive className="w-4 h-4 shrink-0" />
                <span>{st.headline}</span>
                <InfoTip k="cartaoMemoria" align="left" />
              </div>
              {st.usedPct !== null && (
                <div
                  className="h-1.5 rounded-full bg-white/70 border border-line overflow-hidden mb-1.5"
                  role="progressbar"
                  aria-label="Uso do cartão de memória"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={st.usedPct}
                >
                  <div className={`h-full ${barColor}`} style={{ width: `${Math.max(2, st.usedPct)}%` }} />
                </div>
              )}
              <ul className="space-y-0.5 text-ink">
                {st.items.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          );
        })()}

        {/* v5.91.0: energia (firmware 5.36.0+) e supervisor externo (firmware 5.35.0+) */}
        {[
          powerInfo && { id: 'health-power', name: 'Energia', tip: 'energia' as const, icon: <PlugZap className="w-4 h-4 shrink-0" />, info: powerInfo },
          supervisorInfo && { id: 'health-supervisor', name: 'Supervisor externo', tip: 'supervisor' as const, icon: <Eye className="w-4 h-4 shrink-0" />, info: supervisorInfo },
        ].map((b) => b && (
          <div key={b.id} data-testid={b.id} data-tone={b.info.tone} className={`mt-3 p-3 rounded-xl border text-xs ${toneClass(b.info.tone)}`}>
            <div className="flex items-center gap-2 font-bold mb-1">
              {b.icon}
              <span>{b.name}: {b.info.title.toLowerCase()}</span>
              <InfoTip k={b.tip} align="left" />
            </div>
            <ul className="space-y-0.5 text-ink">
              {b.info.items.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        ))}

        {/* v5.62.0 (WEB-51): autodiagnóstico (firmware 5.29.1+), só quando há o que contar */}
        {(() => {
          const rec = recoveryInfo;
          if (!rec) return null;
          return (
            <div data-testid="health-recovery" className={`mt-3 p-3 rounded-xl border text-xs ${toneClass(rec.tone)}`}>
              <div className="flex items-center gap-2 font-bold mb-1">
                <Activity className="w-4 h-4 shrink-0" />
                <span>Autodiagnóstico</span>
                <InfoTip k="autodiagnostico" align="left" />
              </div>
              <ul className="space-y-0.5 text-ink">
                {rec.items.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          );
        })()}

        {telemetry.localControls && (() => {
          const lcInfo = describeLocalControlsSummary(telemetry.localControls, readingAgeS(telemetry.timestamp));
          return (
            <div
              data-testid="health-local-controls"
              className={`mt-3 p-3 rounded-xl border text-xs flex items-start gap-2 ${
                lcInfo.tone === 'warn' ? 'bg-amber-50 border-amber-200 text-warning' : 'bg-subtle border-line text-ink-soft'
              }`}
            >
              <Monitor className="w-4 h-4 shrink-0 mt-0.5" />
              <span className="font-semibold">{lcInfo.text}</span>
              <InfoTip k="displayEstacao" align="right" className="ml-auto" />
            </div>
          );
        })()}

        <StationTechDetails telemetry={telemetry} timezoneOffset={timezoneOffset} />
        {/* v5.80.1 (UX-30): os detalhes são longos; fechar também pelo fim */}
        {expanded && <HideFooter onHide={() => setExpanded(false)} returnTo={toggleRef} testId="health-hide" />}
        </div>
      </div>
    </div>
  );
}