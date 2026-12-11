/**
 * =====================================================================================
 * ARQUIVO: src/features/station-settings/components/LocalControlsCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-08T00:00:00Z (UTC)
 * VERSÃO: v5.65.0 (texto da proteção do botão do display, firmware 5.30.4)
 * VERSÃO ANTERIOR: v5.41.0
 * PROPÓSITO: "Display e botões da estação" (firmware 5.27.0 + SendCommand v5.38.0):
 *            liga/apaga a tela agora, define o padrão (sempre ligada ou acende pelo botão)
 *            e a duração da irrigação pelo botão físico. Cada ajuste é um `action: "config"`
 *            com número único e só é anunciado depois do ACK da estação. O estado mostrado
 *            vem da última telemetria (`sys.disp*`, `sys.btn_*`). Convidado: só leitura.
 * =====================================================================================
 */

import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Hand,
  Loader2,
  Monitor,
  MonitorOff,
  Power,
} from 'lucide-react';
import { DeviceModel } from '../../devices/model/device.types';
import {
  DisplayModeCommand,
  generateClientCommandId,
  sendLocalControlsConfigCommand,
  waitForCommandAck,
} from '../../irrigation/api/commandApi';
import { useLatestTelemetry } from '../../telemetry/hooks/useLatestTelemetry';
import { describeDisplayState, isDisplayEffectivelyOn, readingAgeS } from '../../telemetry/model/localControls';
import { InfoTip } from '../../../shared/ui/InfoTip';
import { userFacingError } from '../../../shared/lib/userFacingError';

interface LocalControlsCardProps {
  device: DeviceModel;
  disabled?: boolean;
}

type ActionKey = 'on' | 'off' | 'default_on' | 'default_off';

/** v5.72.0: o site acende a tela pelo mesmo tempo do toque no botão físico (`DISPLAY_TAP_ON_MS`, 5 min). */
export const DISPLAY_ON_MINUTES = 5;

interface Feedback {
  type: 'success' | 'warning' | 'error';
  message: string;
}

/** Primeira versão do firmware com display e botões controláveis. */
export const LOCAL_CONTROLS_MIN_FW = '5.27.0';

/**
 * v5.79.0 (UX-23): `fw` é igual ou mais nova que `min`? Compara número a número ("5.32.2" ≥ "5.27.0").
 * Versão vazia ou estranha conta como "não": o card mostra a mensagem de atualizar.
 */
export function isFirmwareAtLeast(fw: string | null | undefined, min: string): boolean {
  const parse = (v: string) => v.trim().replace(/^v/i, '').split('.').map((x) => Number.parseInt(x, 10));
  if (!fw) return false;
  const a = parse(fw);
  const b = parse(min);
  if (a.some((n) => !Number.isFinite(n))) return false;
  for (let i = 0; i < Math.max(a.length, b.length); i += 1) {
    const x = a[i] ?? 0;
    const y = b[i] ?? 0;
    if (x !== y) return x > y;
  }
  return true;
}

/** Mensagem amigável para recusas da estação ou do servidor. */
export function friendlyLocalConfigError(reasonOrError: string | null | undefined): string {
  const r = (reasonOrError ?? '').toLowerCase();
  if (r.includes('nvs')) return 'a estação não conseguiu gravar o ajuste na memória. Tente de novo.';
  if (r.includes('out_of_range') || r.includes('invalid')) return 'valor fora da faixa aceita pela estação.';
  if (r.includes('ota')) return 'a estação está atualizando o firmware. Tente depois.';
  return reasonOrError ? `motivo: ${reasonOrError}` : 'sem detalhe.';
}


export function LocalControlsCard({ device, disabled = false }: LocalControlsCardProps) {
  const queryClient = useQueryClient();
  const { data: telemetry, isLoading } = useLatestTelemetry(device.id);
  const lc = telemetry?.localControls ?? null;

  const [busy, setBusy] = useState<ActionKey | null>(null);
  const [feedback, setFeedback] = useState<Feedback | null>(null);

  const genRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const refreshTimerRef = useRef<number | null>(null);

  // Troca de estação: cancela o que estiver pendente e limpa a tela.
  useEffect(() => {
    genRef.current += 1;
    abortRef.current?.abort();
    setBusy(null);
    setFeedback(null);
    return () => {
      abortRef.current?.abort();
      if (refreshTimerRef.current !== null) window.clearTimeout(refreshTimerRef.current);
    };
  }, [device.id]);


  const supported = lc !== null;
  const fwLabel = telemetry?.fw ? `v${telemetry.fw}` : 'versão desconhecida';
  const blocked = disabled || !device.isOnline || !supported || busy !== null;
  // v5.72.0: o botão único alterna conforme o estado; prazo vencido conta como apagada.
  const ageS = readingAgeS(telemetry?.timestamp);
  const displayText = lc ? describeDisplayState(lc, ageS) : '';
  const screenOn = !!lc && isDisplayEffectivelyOn(lc, ageS);
  const defaultOn = !!lc && lc.displayDefaultOn;

  const send = async (
    key: ActionKey,
    params: { displayMode?: DisplayModeCommand; displayMinutes?: number },
    successText: string,
  ) => {
    if (blocked) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const myGen = ++genRef.current;
    const deviceId = device.id;
    const cmdId = generateClientCommandId('cfg');
    setBusy(key);
    setFeedback(null);
    try {
      const res = await sendLocalControlsConfigCommand({ deviceId, commandId: cmdId, signal: controller.signal, ...params });
      if (myGen !== genRef.current) return;
      const ack = await waitForCommandAck({
        deviceId,
        commandId: res.commandId,
        targetStatuses: ['done', 'failed', 'error', 'publish_failed'],
        expectedAction: 'config',
        timeoutMs: 15_000,
        signal: controller.signal,
      });
      if (myGen !== genRef.current) return;
      if (ack.status === 'done' && ack.result !== 'failed') {
        setFeedback({ type: 'success', message: `${successText} A estação confirmou.` });
        // A estação envia uma leitura logo após o ajuste: atualiza o estado mostrado.
        if (refreshTimerRef.current !== null) window.clearTimeout(refreshTimerRef.current);
        refreshTimerRef.current = window.setTimeout(() => {
          void queryClient.invalidateQueries({ queryKey: ['telemetry', 'latest'] });
        }, 1500);
      } else {
        setFeedback({ type: 'error', message: `A estação recusou o ajuste: ${friendlyLocalConfigError(ack.error || ack.reason)}` });
      }
    } catch (err: unknown) {
      if ((err as Error)?.name === 'AbortError' || myGen !== genRef.current) return;
      const msg = (err as Error)?.message || ''; // só para reconhecer o TIMEOUT_ACK (não vai para a tela)
      if (msg === 'TIMEOUT_ACK') {
        setFeedback({
          type: 'warning',
          message: 'Pedido enviado, mas a estação não confirmou em 15 s. Veja o resultado em Logs & Auditoria.',
        });
      } else {
        setFeedback({ type: 'error', message: userFacingError(err, 'Não foi possível enviar o ajuste.') });
      }
    } finally {
      if (myGen === genRef.current) setBusy(null);
    }
  };

  const spin = (key: ActionKey) => (busy === key ? <Loader2 className="w-4 h-4 animate-spin" /> : null);

  const quickBtn =
    'inline-flex items-center justify-center gap-2 px-2 sm:px-4 py-2.5 rounded-xl border text-xs font-extrabold whitespace-nowrap transition disabled:opacity-50 disabled:cursor-not-allowed';

  return (
    <div className="bg-surface rounded-2xl border border-line p-6 shadow-sm" data-testid="local-controls-card">
      <div className="flex items-center gap-3 border-b border-line pb-4 mb-5">
        <div className="p-2.5 rounded-xl bg-info-tint text-info">
          <Monitor className="w-5 h-5" />
        </div>
        <div className="min-w-0">
          <h2 className="text-base font-extrabold text-ink flex items-center gap-1.5">
            Display e botões da estação
            <InfoTip k="botaoFisico" />
          </h2>
          <p className="text-xs text-ink-muted">
            Ligue ou apague a tela da placa. Cada ajuste vale depois que a estação confirma.
          </p>
        </div>
      </div>

      {!supported && !isLoading && (
        <div className="mb-5 p-3.5 rounded-xl border border-info-soft bg-info-tint/60 text-xs text-info-strong font-semibold flex items-start gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          {/* v5.79.0 (UX-23): firmware novo sem o estado da tela no último pacote = só esperar */}
          {isFirmwareAtLeast(telemetry?.fw, LOCAL_CONTROLS_MIN_FW) ? (
            <span data-testid="local-controls-waiting">
              A estação ainda não informou o estado da tela. Ele chega no próximo envio de leituras.
            </span>
          ) : (
            <span data-testid="local-controls-needs-update">
              Disponível a partir do firmware {LOCAL_CONTROLS_MIN_FW}. A estação está com {fwLabel}: atualize na aba
              “Firmware”.
            </span>
          )}
        </div>
      )}

      {lc && lc.btnFault > 0 && (
        <div role="alert" className="mb-5 p-3.5 rounded-xl border border-amber-200 bg-amber-50 text-xs text-warning font-semibold flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>
            {lc.btnFault & 2 ? 'Botão de irrigação travado' : 'Botão do display travado'}
            {lc.btnFault === 3 ? ' e botão do display travado' : ''}: a estação está ignorando o botão até ele ser solto. Verifique
            umidade ou fio em curto na caixa. <InfoTip k="botaoTravado" align="left" />
          </span>
        </div>
      )}

      {/* v5.72.0 (UX-02): um botão só, que alterna conforme o estado da tela (como o botão da válvula),
          com o mesmo tempo do toque no botão físico; o padrão virou uma chave liga/desliga. */}
      <div className="grid gap-5 lg:grid-cols-2">
        <section className="space-y-3" aria-labelledby="lc-now">
          <div className="flex items-center justify-between gap-2">
            <h3 id="lc-now" className="text-xs font-extrabold uppercase tracking-wide text-ink-muted flex items-center gap-1">
              Tela agora <InfoTip k="displayEstacao" align="left" />
            </h3>
            {lc && (
              <span
                data-testid="display-state"
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-extrabold ${
                  screenOn ? 'bg-emerald-100 text-brand-strong' : 'bg-slate-200 text-ink-soft'
                }`}
              >
                {screenOn ? <Monitor className="w-3.5 h-3.5" /> : <MonitorOff className="w-3.5 h-3.5" />}
                {displayText}
              </span>
            )}
          </div>
          <button
            type="button"
            data-testid="display-toggle"
            disabled={blocked}
            aria-pressed={screenOn}
            onClick={() =>
              screenOn
                ? send('off', { displayMode: 'off' }, 'Tela apagada.')
                : send('on', { displayMode: 'on', displayMinutes: DISPLAY_ON_MINUTES }, `Tela acesa por ${DISPLAY_ON_MINUTES} min.`)
            }
            className={`${quickBtn} w-full ${
              screenOn
                ? 'border-[#CFD8DC] bg-subtle text-ink-soft hover:bg-sunken'
                : 'border-brand bg-brand-tint text-brand-strong hover:bg-brand-soft'
            }`}
          >
            {spin(screenOn ? 'off' : 'on') ?? (screenOn ? <MonitorOff className="w-4 h-4" /> : <Power className="w-4 h-4" />)}
            {screenOn ? 'Apagar a tela' : `Acender por ${DISPLAY_ON_MINUTES} min`}
          </button>
        </section>

        <section className="space-y-3" aria-labelledby="lc-default">
          <h3 id="lc-default" className="text-xs font-extrabold uppercase tracking-wide text-ink-muted">
            Padrão da tela
          </h3>
          <button
            type="button"
            role="switch"
            data-testid="display-default-switch"
            aria-checked={defaultOn}
            aria-labelledby="lc-default-label"
            disabled={blocked}
            onClick={() =>
              defaultOn
                ? send('default_off', { displayMode: 'default_off' }, 'Padrão: tela apagada (acende pelo botão).')
                : send('default_on', { displayMode: 'default_on' }, 'Padrão: tela sempre ligada.')
            }
            className="w-full flex items-center justify-between gap-3 p-3 rounded-xl border border-line bg-sunken/60 text-left transition hover:border-[#90A4AE] disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <span className="min-w-0">
              <span id="lc-default-label" className="block text-xs font-extrabold text-ink">
                Manter a tela sempre ligada
              </span>
              <span className="block text-xs text-ink-muted mt-0.5 leading-snug">
                {defaultOn ? 'Bom na bancada.' : `Desligado: a tela acende ${DISPLAY_ON_MINUTES} min ao tocar no botão. Ideal no campo.`}
              </span>
            </span>
            {spin(defaultOn ? 'default_off' : 'default_on') ?? (
              <span
                aria-hidden="true"
                className={`relative inline-flex h-6 w-11 shrink-0 rounded-full transition-colors ${defaultOn ? 'bg-brand' : 'bg-[#B0BEC5]'}`}
              >
                <span
                  className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${
                    defaultOn ? 'translate-x-[22px]' : 'translate-x-0.5'
                  }`}
                />
              </span>
            )}
          </button>
        </section>
      </div>

      {/* Botão de irrigação */}
      <section className="mt-5 pt-5 border-t border-line grid gap-4 lg:grid-cols-2" aria-labelledby="lc-btn">
        {/* v5.73.0 (UX-06): o tempo do botão da caixa é o "Tempo padrão da rega manual" de Configurações */}
        <div className="space-y-2" data-testid="btn-irrig-readonly">
          <h3 id="lc-btn" className="text-xs font-extrabold uppercase tracking-wide text-ink-muted">
            Botão de irrigação
          </h3>
          <p className="text-sm font-bold text-ink">
            {lc?.btnIrrigMin ? `Segurar 1 s rega por ${lc.btnIrrigMin} min` : 'Segurar 1 s liga a rega'}
          </p>
          <p className="text-xs text-ink-muted leading-relaxed">
            O tempo é o mesmo do botão de rega do site: mude em “Tempo padrão da rega manual”, nos parâmetros de
            irrigação acima. Valem as mesmas proteções do site: tempo máximo, chuva, anti-rajada e modo seguro.
          </p>
        </div>

        <div className="rounded-xl bg-subtle border border-line p-3.5">
          <p className="flex items-center gap-1.5 text-xs font-extrabold text-ink">
            <Hand className="w-4 h-4 text-brand" /> Como usar os botões da caixa
          </p>
          <ul className="mt-2 space-y-1.5 text-xs text-ink-soft leading-relaxed">
            <li>
              <strong>Display:</strong> um toque acende por {DISPLAY_ON_MINUTES} min; outro toque apaga. A tela troca no máximo a cada
              0,4 s; mais de 10 trocas em 1 minuto pausam o botão por 30 s (a tela fica como está).
            </li>
            <li>
              <strong>Irrigação:</strong> segure 1 segundo para ligar; um toque desliga.
            </li>
            <li className="flex items-center gap-1">
              Cada aperto aparece em Logs &amp; Auditoria, na categoria “Botões da estação” (no display, um registro por
              rajada de apertos, com quantos foram). <InfoTip k="eventoLocal" align="right" />
            </li>
          </ul>
        </div>
      </section>

      {feedback && (
        <div
          role="status"
          aria-live="polite"
          className={`mt-5 p-3.5 rounded-xl border flex items-center gap-2.5 text-xs font-semibold ${
            feedback.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-brand'
              : feedback.type === 'warning'
                ? 'bg-amber-50 border-amber-200 text-warning'
                : 'bg-red-50 border-red-200 text-danger'
          }`}
        >
          {feedback.type === 'success' ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <AlertCircle className="w-4 h-4 shrink-0" />}
          <span>{feedback.message}</span>
        </div>
      )}

      {!device.isOnline && supported && (
        <p className="mt-4 text-xs font-semibold text-warning">Estação offline: os ajustes ficam disponíveis quando ela voltar.</p>
      )}
      {disabled && (
        <p className="mt-4 text-xs font-semibold text-ink-muted">Modo demonstração: só o titular altera o display e os botões.</p>
      )}
    </div>
  );
}
