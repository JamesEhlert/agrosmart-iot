/**
 * =====================================================================================
 * ARQUIVO: src/features/station-settings/components/NvsCalibrationCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-03T01:05:00-03:00
 * VERSÃO: v5.25.0
 * PROPÓSITO: Card de Calibração Remota de Hardware (`action: "config"` via MQTT AWS IoT)
 *            que grava na memória Flash NVS do ESP32 o intervalo de coleta (30s na
 *            bancada ou 10m/30m no campo) e os limites ADC 12-bit do sensor de solo.
 * CHANGELOG:
 * - v5.71.0: [WEB-CAL-02] O formulário parte do que a PLACA informa no último pacote (intervalo,
 *            seco e molhado; `resolveCalibrationBaseline`), não mais do `settings` do Firestore,
 *            que nada atualizava depois do ACK: em 11/12/2026 a placa usava 1487/1167 e a tela
 *            mostrava 3000/1200, e gravar só o intervalo mandaria 3000/1200 de volta. Os campos só
 *            são reescritos quando o que a placa informa MUDA (não apagam o que a pessoa digita).
 *            Depois do ACK o site guarda os valores confirmados no Firestore (melhor esforço) e
 *            busca o pacote novo; o aviso de diferença compara os campos com a placa.
 * - v5.69.0: [WEB-CAL-01] Calibração assistida: mostra a leitura bruta do último pacote e a
 *            calibração que a placa informa (`sys.soil_dry/soil_wet`), com botões "Usar leitura
 *            atual" em cada campo. A validação passou para `soilReading.ts` (mesmas regras).
 * - v5.25.0: [Auditorias 04 e 05 - NVS-1]
 *            1. Verifica `ack.status === 'done' && ack.result !== 'failed'` e motivo
 *               antes de anunciar sucesso;
 *            2. Cancela espera de ACK e limpa mensagens ao trocar de estação (`device.id`);
 *            3. Suporte a `disabled` nativo para `isDemoUser` e preservação de intervalo
 *               personalizado fora dos 4 presets.
 * =====================================================================================
 */

import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Sliders,
  Cpu,
  Send,
  Loader2,
  CheckCircle2,
  AlertCircle,
} from 'lucide-react';
import { DeviceModel } from '../../devices/model/device.types';
import {
  generateClientCommandId,
  sendHardwareConfigCommand,
  waitForCommandAck,
} from '../../irrigation/api/commandApi';
import { useConfirm } from '../../../shared/ui/Feedback.providers';
import { useLatestTelemetry } from '../../telemetry/hooks/useLatestTelemetry';
import { updateDeviceOperationalSettings } from '../../devices/api/deviceRepository';
import {
  calibrationError,
  compareCalibration,
  resolveCalibrationBaseline,
  isRawUsableForCalibration,
  isReadingFresh,
  isSoilNearMax,
  SOIL_RAW_MAX_VALID,
} from '../../telemetry/model/soilReading';
import { userFacingError } from '../../../shared/lib/userFacingError';

import { isCalibrationDraftDirty, useReportUnsaved } from '../model/unsavedChanges';
interface NvsCalibrationCardProps {
  device: DeviceModel;
  disabled?: boolean;
}

const INTERVAL_PRESETS = [
  { ms: 30000, label: '30 s (bancada)' },
  { ms: 60000, label: '1 min (teste)' },
  { ms: 600000, label: '10 min (campo, padrão)' },
  { ms: 1800000, label: '30 min (campo, economia)' },
] as const;

export function NvsCalibrationCard({
  device,
  disabled = false,
}: NvsCalibrationCardProps) {
  const confirm = useConfirm();
  // v5.69.0 (WEB-CAL-01): leitura bruta e calibração que a PLACA informa no último pacote
  const { data: liveTelemetry, refetch: refetchLive } = useLatestTelemetry(device.id);
  // v5.71.0 (WEB-CAL-02): o formulário parte do que está gravado na placa; o Firestore é só reserva
  const baseline = resolveCalibrationBaseline({
    boardDry: liveTelemetry?.soilDry ?? null,
    boardWet: liveTelemetry?.soilWet ?? null,
    boardIntervalMs: liveTelemetry?.teleIntMs ?? null,
    savedDry: device.settings.soilRawDry,
    savedWet: device.settings.soilRawWet,
    savedIntervalMs: device.settings.telemetryIntervalMs,
  });
  const baselineKey = `${device.id}|${baseline.intervalMs}|${baseline.dry}|${baseline.wet}`;
  const appliedBaselineRef = useRef<string>(baselineKey);
  const refetchTimerRef = useRef<number | null>(null);

  const [intervalMs, setIntervalMs] = useState<number>(baseline.intervalMs);
  const [soilDry, setSoilDry] = useState<number>(baseline.dry);
  const [soilWet, setSoilWet] = useState<number>(baseline.wet);

  const [phase, setPhase] = useState<'idle' | 'sending' | 'waiting_ack'>('idle');
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'warning' | 'error';
    message: string;
  } | null>(null);

  const opGenRef = useRef<number>(0);
  const abortControllerRef = useRef<AbortController | null>(null);

  // Reinicializa valores e cancela espera pendente ao trocar de estação
  useEffect(() => {
    opGenRef.current += 1;
    abortControllerRef.current?.abort();
    setPhase('idle');
    setFeedback(null);

    return () => {
      abortControllerRef.current?.abort();
      if (refetchTimerRef.current !== null) window.clearTimeout(refetchTimerRef.current);
      refetchTimerRef.current = null;
    };
  }, [device.id]);

  // v5.71.0: em repouso, acompanha a placa. Só reescreve os campos quando o que ela informa MUDA
  // (outra estação, calibração confirmada, primeiro pacote): um pacote novo com os mesmos valores
  // não apaga o que a pessoa está digitando.
  useEffect(() => {
    if (phase !== 'idle' || appliedBaselineRef.current === baselineKey) return;
    appliedBaselineRef.current = baselineKey;
    setIntervalMs(baseline.intervalMs);
    setSoilDry(baseline.dry);
    setSoilWet(baseline.wet);
  }, [phase, baselineKey, baseline.intervalMs, baseline.dry, baseline.wet]);

  // v5.89.0 (WEB-DRAFT-01): avisa a página quando há alteração não enviada (em repouso; durante o
  // envio o próprio card já mostra o andamento)
  useReportUnsaved('calibracao', phase === 'idle' && isCalibrationDraftDirty({ intervalMs, dry: soilDry, wet: soilWet }, baseline));

  const intervalOptions = useMemo(() => {
    if (INTERVAL_PRESETS.some((p) => p.ms === intervalMs)) {
      return [...INTERVAL_PRESETS];
    }
    return [
      ...INTERVAL_PRESETS,
      {
        ms: intervalMs,
        label: `Personalizado (${Math.round(intervalMs / 1000)}s)`,
      },
    ];
  }, [intervalMs]);

  const liveRaw = liveTelemetry?.soilRaw ?? null;
  const liveFault = liveTelemetry?.soilFault ?? false;
  const liveFresh = liveTelemetry
    ? isReadingFresh(
        liveTelemetry.timestamp.getTime(),
        Date.now(),
        liveTelemetry.teleIntMs ?? device.settings.telemetryIntervalMs ?? 30000,
      )
    : false;
  const canUseLiveRaw = liveFresh && isRawUsableForCalibration(liveRaw, liveFault);
  // v5.71.0: compara os CAMPOS com a placa (antes: o Firestore, que nunca acompanhava a placa)
  const boardCal = compareCalibration(
    soilDry,
    soilWet,
    liveTelemetry?.soilDry ?? null,
    liveTelemetry?.soilWet ?? null,
  );
  const liveTime = liveTelemetry
    ? liveTelemetry.timestamp.toLocaleTimeString('pt-BR', { hour12: false })
    : null;

  const handleSendNvsConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (disabled || phase !== 'idle') return;
    setFeedback(null);

    const calError = calibrationError(soilDry, soilWet);
    if (calError) {
      setFeedback({ type: 'error', message: calError });
      return;
    }

    // v5.46.0: gravar na memória da placa muda como a umidade do solo é calculada — perguntar antes
    const ok = await confirm({
      title: 'Gravar a calibração na estação?',
      message: `Intervalo ${Math.round(intervalMs / 1000)} s · solo seco ${soilDry} · solo molhado ${soilWet}. A placa passa a usar esses valores imediatamente e os guarda mesmo após reiniciar.`,
      confirmLabel: 'Gravar na estação',
      tone: 'primary',
    });
    if (!ok) return;
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;

    const currentGen = ++opGenRef.current;
    const targetDeviceId = device.id;
    const stableCmdId = generateClientCommandId('cfg');

    try {
      setPhase('sending');
      const res = await sendHardwareConfigCommand({
        deviceId: targetDeviceId,
        telemetryIntervalMs: intervalMs,
        soilRawDry: soilDry,
        soilRawWet: soilWet,
        commandId: stableCmdId,
        signal: controller.signal,
      });

      if (currentGen !== opGenRef.current) return;

      setPhase('waiting_ack');
      const ack = await waitForCommandAck({
        deviceId: targetDeviceId,
        commandId: res.commandId,
        targetStatuses: ['done', 'failed', 'error', 'publish_failed'],
        timeoutMs: 15_000,
        signal: controller.signal,
      });

      if (currentGen !== opGenRef.current) return;

      const isAccepted =
        ack.status === 'done' &&
        ack.result !== 'failed' &&
        ack.reason !== 'invalid_calibration';

      if (isAccepted) {
        // v5.71.0 (WEB-CAL-02): guarda o confirmado no Firestore (convidado e Agendador leem de lá
        // quando a placa não informa). Melhor esforço: a placa já está certa mesmo se falhar.
        updateDeviceOperationalSettings(targetDeviceId, {
          telemetryIntervalMs: intervalMs,
          soilRawDry: soilDry,
          soilRawWet: soilWet,
        }).catch(() => undefined);
        // A estação mede e envia um pacote logo depois de gravar; buscar esse pacote atualiza
        // "Calibração em uso na placa" sem esperar a próxima consulta periódica.
        if (refetchTimerRef.current !== null) window.clearTimeout(refetchTimerRef.current);
        refetchTimerRef.current = window.setTimeout(() => {
          refetchTimerRef.current = null;
          void refetchLive();
        }, 2500);
        setFeedback({
          type: 'success',
          message: `ACK recebido (${res.commandId}): a estação ESP32 confirmou a aplicação dos parâmetros (${Math.round(
            intervalMs / 1000,
          )}s | Seco ${soilDry} | Molhado ${soilWet}).`,
        });
      } else {
        setFeedback({
          type: 'error',
          message: `A estação recusou ou reportou falha na calibração (${
            ack.reason || ack.error || 'erro'
          }).`,
        });
      }
    } catch (err: unknown) {
      if ((err as Error)?.name === 'AbortError') return;
      if (currentGen !== opGenRef.current) return;

      const msg = (err as Error)?.message || ''; // só para reconhecer o TIMEOUT_ACK (não vai para a tela)
      if (msg === 'TIMEOUT_ACK') {
        setFeedback({
          type: 'warning',
          message: 'Pedido enviado, mas a estação não confirmou em 15 s. Veja o resultado em Logs & Auditoria.',
        });
      } else {
        setFeedback({
          type: 'error',
          message: userFacingError(err, 'Não foi possível enviar a calibração para a estação.'),
        });
      }
    } finally {
      if (currentGen === opGenRef.current) {
        setPhase('idle');
      }
    }
  };

  const isBusy = phase !== 'idle';

  return (
    <div className="bg-surface rounded-2xl border border-line p-6 shadow-sm">
      <div className="flex items-center gap-3 border-b border-line pb-4 mb-5">
        <div className="p-2.5 rounded-xl bg-amber-100 text-warning">
          <Sliders className="w-5 h-5" />
        </div>
        <div>
          <h2 className="text-base font-extrabold text-ink">
            Sensor de solo e envio de leituras
          </h2>
          <p className="text-xs text-ink-muted">
            Os ajustes vão para a estação e ficam gravados nela. A estação confirma e já manda uma leitura nova.
          </p>
        </div>
      </div>

      <form onSubmit={handleSendNvsConfig} className="space-y-4">
        {/* Intervalo de Coleta */}
        <div>
          <span className="block text-xs font-bold text-ink mb-2">
            De quanto em quanto tempo a estação envia leituras
          </span>
          {/* v5.80.0 (UX-29): 2×2 no celular */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-2" data-testid="nvs-intervals">
            {intervalOptions.map((preset) => {
              const active = intervalMs === preset.ms;
              return (
                <button
                  key={preset.ms}
                  type="button"
                  disabled={disabled || isBusy}
                  aria-pressed={active}
                  onClick={() => setIntervalMs(preset.ms)}
                  className={`p-3 rounded-xl border text-left transition disabled:opacity-50 ${
                    active
                      ? 'bg-brand-soft/45 border-brand text-brand-strong font-extrabold'
                      : 'bg-sunken/60 border-line text-ink-muted hover:text-ink font-semibold'
                  }`}
                >
                  <span className="text-xs block">{preset.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* v5.69.0 (WEB-CAL-01): o que a placa está lendo e usando agora */}
        <div
          data-testid="soil-live-reading"
          className="p-4 rounded-xl bg-sunken/60 border border-line text-xs text-ink-muted space-y-1.5"
        >
          <p className="font-bold text-ink">Leitura da estação agora</p>
          {liveTelemetry ? (
            <>
              <p>
                Leitura bruta do sensor de solo:{' '}
                <strong className="font-mono text-ink">{liveRaw ?? 'sem leitura'}</strong>
                {liveTime ? ` (pacote das ${liveTime})` : ''}
                {liveFault ? ' — fora da faixa, não serve para calibrar' : ''}
                {!liveFault && !liveFresh ? ' — leitura antiga, aguarde um pacote novo' : ''}
              </p>
              <p>
                Calibração em uso na placa:{' '}
                {boardCal.boardDry !== null && boardCal.boardWet !== null ? (
                  <strong className="font-mono text-ink">
                    seco {boardCal.boardDry} · molhado {boardCal.boardWet}
                  </strong>
                ) : (
                  'não informada por esta versão do firmware'
                )}
                {boardCal.differs ? ' — os campos abaixo estão diferentes; só valem depois de gravar na estação' : ''}
              </p>
              {isSoilNearMax(liveRaw, liveFault) && (
                <p className="text-warning font-semibold">
                  A leitura está perto do teto ({SOIL_RAW_MAX_VALID}). Com mais calor ou solo mais seco ela
                  pode virar falha.
                </p>
              )}
            </>
          ) : (
            <p>Sem pacote de telemetria ainda.</p>
          )}
          <p>
            Como calibrar: com o sensor no solo seco, toque em “Usar leitura atual” no campo Seco. Com o
            solo encharcado (ou o sensor num copo d’água até a linha), toque em “Usar leitura atual” no
            campo Molhado. Depois grave na estação.
          </p>
        </div>

        {/* Limites ADC 12-bit do Sensor Capacitivo de Solo */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
          <div className="p-4 rounded-xl bg-sunken/60 border border-line">
            <label
              htmlFor="nvs-soil-dry"
              className="block text-xs font-bold text-ink mb-1"
            >
              Leitura com o solo seco (100 a 4080)
            </label>
            <input
              id="nvs-soil-dry"
              type="number"
              disabled={disabled || isBusy}
              min={100}
              max={4080}
              value={soilDry}
              onChange={(e) => setSoilDry(Number(e.target.value))}
              className="w-full px-3.5 py-2 rounded-lg border border-line bg-surface text-sm font-mono font-bold text-ink disabled:bg-slate-100"
            />
            <span className="text-xs text-ink-muted mt-1 block">
              Padrão de fábrica: 3000 (0% de umidade)
            </span>
            <button
              type="button"
              disabled={disabled || isBusy || !canUseLiveRaw}
              onClick={() => liveRaw !== null && setSoilDry(liveRaw)}
              className="mt-2 px-3 py-1.5 rounded-lg border border-line bg-surface text-xs font-bold text-ink hover:bg-sunken transition disabled:opacity-50"
            >
              Usar leitura atual{canUseLiveRaw ? ` (${liveRaw})` : ''} como seco
            </button>
          </div>

          <div className="p-4 rounded-xl bg-sunken/60 border border-line">
            <label
              htmlFor="nvs-soil-wet"
              className="block text-xs font-bold text-ink mb-1"
            >
              Leitura com o solo encharcado (100 a 4080)
            </label>
            <input
              id="nvs-soil-wet"
              type="number"
              disabled={disabled || isBusy}
              min={100}
              max={4080}
              value={soilWet}
              onChange={(e) => setSoilWet(Number(e.target.value))}
              className="w-full px-3.5 py-2 rounded-lg border border-line bg-surface text-sm font-mono font-bold text-ink disabled:bg-slate-100"
            />
            <span className="text-xs text-ink-muted mt-1 block">
              Padrão de fábrica: 1200 (100% de umidade)
            </span>
            <button
              type="button"
              disabled={disabled || isBusy || !canUseLiveRaw}
              onClick={() => liveRaw !== null && setSoilWet(liveRaw)}
              className="mt-2 px-3 py-1.5 rounded-lg border border-line bg-surface text-xs font-bold text-ink hover:bg-sunken transition disabled:opacity-50"
            >
              Usar leitura atual{canUseLiveRaw ? ` (${liveRaw})` : ''} como molhado
            </button>
          </div>
        </div>

        {feedback && (
          <div
            role="status"
            aria-live="polite"
            className={`p-3.5 rounded-xl border flex items-center gap-2.5 text-xs font-semibold ${
              feedback.type === 'success'
                ? 'bg-emerald-50 border-emerald-200 text-brand'
                : feedback.type === 'warning'
                  ? 'bg-amber-50 border-amber-200 text-warning'
                  : 'bg-red-50 border-red-200 text-danger'
            }`}
          >
            {feedback.type === 'success' ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 shrink-0" />
            )}
            <span>{feedback.message}</span>
          </div>
        )}

        {/* web 5.82.0 (WEB-CAL-03): empilha em tela estreita (a 320 px passava 39 px da tela) */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pt-2">
          <span className="text-xs font-medium text-ink-muted flex items-center gap-1.5 min-w-0">
            <Cpu className="w-3.5 h-3.5 text-brand" />
            Diferença entre seco e encharcado: <strong>{soilDry - soilWet}</strong> (mínimo 100)
          </span>

          <button
            type="submit"
            disabled={disabled || isBusy || !device.isOnline}
            className="inline-flex w-full sm:w-auto justify-center items-center gap-2 px-5 py-2.5 rounded-xl bg-amber-700 hover:bg-amber-800 text-white text-xs font-extrabold shadow-sm transition disabled:opacity-50"
          >
            {isBusy ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Send className="w-4 h-4" />
            )}
            <span>
              {phase === 'sending'
                ? 'Enviando para a nuvem…'
                : phase === 'waiting_ack'
                  ? 'Aguardando confirmação da estação…'
                  : 'Gravar calibração na estação'}
            </span>
          </button>
        </div>
      </form>
    </div>
  );
}