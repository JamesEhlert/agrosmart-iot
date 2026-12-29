// ACK web correction v1: correlated server result; unknown outcome is preserved.
/**
 * =====================================================================================
 * ARQUIVO: src/features/irrigation/hooks/useValveControl.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca (Fase 1B — Recusas 400/403/429 e Teto Demo)
 * DATA DE ATUALIZAÇÃO: 2026-11-23T21:00:00Z (UTC)
 * VERSÃO: v5.87.0 (sair da tela durante a espera guarda a escuta do comando: WEB-NAV-ACK-01); v5.82.0 (a escuta tardia sobrevive ao recarregar: WEB-LATE-ACK-02); v5.81.3 (o estado do comando vale para a tela inteira: WEB-NOW-UNCERT-01); v5.81.2 (confirmação atrasada depois do prazo: WEB-LATE-ACK-01); v5.56.2 (confirmação também pela leitura da estação na API da AWS); v5.33.0 (Fase 4.0-B — botão guiado pelo ACK)
 * PROPÓSITO: Hook que gerencia o acionamento/parada da válvula, o cronômetro regressivo
 *            de 1 segundo e grava as transições de fase em UTC (diagnostics.ts).
 * CHANGELOG:
 * - v5.33.0 (Fase 4.0-B):
 *   * Pausa apos confirmacao: 3 s ("estabilizando") -> 1 s (anti duplo clique e
 *     protecao do rele/solenoide). Timeout de ACK nao impoe mais pausa (a parada fica
 *     sempre disponivel). 429 do servidor continua respeitando o retryAfter.
 *   * Estado confirmado pelo ACK vale na tela ate o Firestore refletir (no maximo 10 s),
 *     evitando o botao "voltar" para PARAR depois de um desligamento confirmado.
 *   * Expoe o tempo de espera (busyElapsedSec), o prazo (ACK_TIMEOUT_MS) e o comando
 *     ativo; registra cada fase (ui.valve.phase) e a reconciliacao com o Firestore
 *     (ui.valve.state_reconciled, com o atraso medido).
 * - v5.30.0:
 *   * Trata HTTP 400, 403 e 429 de `sendValveCommand` como recusas definitivas
 *     (preservando `uncertaintyBeforeRequest`), reservando `markUncertain(true)` apenas
 *     para timeout (408 / TIMEOUT_ACK), erro de rede, 5xx ou falha após aceite HTTP.
 *   * Inicia cooldown visual com `retryAfterSec` em HTTP 429 (`TooManyRequestsException`)
 *     e destaca claramente o encerramento de cota quando `reason === "demo_quota_exhausted"`.
 *   * Limita duração manual da sessão Demo a `DEMO_MAX_MANUAL_MINUTES = 5` (OFF livre).
 * =====================================================================================
 */

import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ApiException,
  ConflictException,
  ForbiddenException,
  TooManyRequestsException,
} from '../../../shared/api/httpClient';
import { logWebDiagnostic } from '../../../shared/lib/diagnostics';
import { formatClockWithDeviceTimezone } from '../../../shared/lib/formatters';
import { fetchLatestValveReading } from '../../telemetry/api/telemetryApi';
import { useAuth } from '../../auth/hooks/useAuth';
import { DeviceModel } from '../../devices/model/device.types';
import {
  generateClientCommandId,
  LATE_ACK_SERVER_CHECK_MS,
  LATE_ACK_WATCH_MS,
  sendValveCommand,
  waitForCommandAck,
} from '../api/commandApi';
import type { CommandAckEvent } from '../model/command.types';
import type { LastConfirmation } from '../components/valveControlView';
import {
  isProtectiveRejection,
  isUnknownCommandOutcome,
  parseAckRetryAfterSec,
  translateValveRejectionReason,
} from '../model/command.types';
import { formatManualDuration, resolveManualValveSeconds } from '../model/manualDuration';
import { readUncertainty, setValveCommandBusy, storeUncertainty } from '../model/valveCommandStatus';
import { clearPendingLateAck, lateAckOwner, loadPendingLateAck, savePendingLateAck } from '../model/lateAckResume';

export type ValvePhase = 'idle' | 'sending_http' | 'waiting_ack';

export const DEMO_MAX_MANUAL_MINUTES = 5;
export const OWNER_MAX_MANUAL_MINUTES = 15;
/** Prazo maximo para a estacao confirmar (ACK) um comando. */
export const ACK_TIMEOUT_MS = 20_000;
/** Pausa curta apos um resultado confirmado: evita duplo clique e protege rele/solenoide. */
export const POST_CONFIRM_GUARD_SECONDS = 1;
/** Por quanto tempo o resultado do ACK prevalece na tela enquanto o Firestore nao reflete. */
export const ACK_STATE_OVERRIDE_MS = 10_000;
// web 5.81.1: TELEMETRY_OVERRIDE_MS (5 min) removido. A parada confirmada pela leitura da
// estação segura a tela só por ACK_STATE_OVERRIDE_MS; o ON segue até o fim do ciclo (lado seguro).
/** v5.56.2: aviso honesto quando o tempo real do navegador não entregou a confirmação. */
export const SLOW_REALTIME_NOTE = 'As atualizações em tempo real do seu navegador estão lentas ou bloqueadas; algumas telas podem demorar a atualizar.';

export interface AckStateOverride {
  open: boolean;
  untilMs: number;
  setAtMs: number;
  endsAtMs: number | null;
  commandId: string;
}

/**
 * Estado da valvula exibido: o resultado confirmado pelo ACK prevalece enquanto o
 * Firestore ainda nao refletiu (ate `untilMs`); depois, vale o Firestore.
 */
export function resolveEffectiveValveOpen(
  deviceValveOpen: boolean,
  override: AckStateOverride | null,
  nowMs: number,
): { open: boolean; overrideActive: boolean } {
  const overrideActive = Boolean(override && nowMs < override.untilMs && override.open !== deviceValveOpen);
  return { open: overrideActive && override ? override.open : deviceValveOpen, overrideActive };
}

/** O aviso "estado nao confirmado" so aparece com o botao livre (nunca durante a espera do ACK). */
export function shouldShowUnconfirmedBanner(confirmationUncertain: boolean, phase: ValvePhase): boolean {
  return confirmationUncertain && phase === 'idle';
}

export interface LateAckOutcome {
  /** A confirmação real chegou e encerra a dúvida (some o aviso "Estado não confirmado"). */
  clearUncertain: boolean;
  feedback: { type: 'success' | 'warning'; message: string };
}

/** web 5.87.0 (WEB-NAV-ACK-01): de onde veio a escuta que está sendo resolvida. */
export interface LateAckContext {
  /** A espera foi interrompida por sair da tela (não por estouro do prazo). */
  leftScreen?: boolean;
  /** Quando o pedido saiu do navegador. */
  sentAtMs?: number;
}

/** Folga sobre os 20 s para o relógio do servidor e o deste aparelho não baterem ao segundo. */
const ON_TIME_SLACK_MS = 5_000;

function defaultLateTime(ms: number): string {
  return formatClockWithDeviceTimezone(ms);
}

/**
 * web 5.81.2 (WEB-LATE-ACK-01): o que a tela faz quando a confirmação REAL da estação chega
 * depois do prazo de 20 s (o comando ficou guardado na AWS e foi entregue quando a estação
 * reconectou). Só limpa a dúvida com o resultado certo da estação; resultado incompleto ou
 * desconhecido mantém o aviso e a parada de segurança (lição de 12/12: na dúvida, não confirmado).
 */
export function resolveLateAck(
  ack: CommandAckEvent,
  action: 'on' | 'off',
  nowMs: number = Date.now(),
  fmt: (ms: number) => string = defaultLateTime,
  ctx: LateAckContext = {},
): LateAckOutcome {
  const atMs = ack.updatedAt instanceof Date && !Number.isNaN(ack.updatedAt.getTime()) ? ack.updatedAt.getTime() : nowMs;
  // web 5.87.0 (WEB-NAV-ACK-01): a estação respondeu no prazo; quem não estava na tela era a pessoa.
  // Aí não houve "conexão que voltou": a frase diz o que aconteceu e o início da rega é um sucesso.
  const answeredOnTime =
    ctx.leftScreen === true &&
    typeof ctx.sentAtMs === 'number' &&
    atMs - ctx.sentAtMs <= ACK_TIMEOUT_MS + ON_TIME_SLACK_MS;
  const quando = answeredOnTime
    ? `às ${fmt(atMs)}, enquanto você estava em outra tela`
    : `às ${fmt(atMs)}, depois que a conexão voltou`;
  const unknown = isUnknownCommandOutcome(ack);
  if (action === 'on' && answeredOnTime && ack.status === 'started' && !unknown) {
    return {
      clearUncertain: true,
      feedback: { type: 'success', message: `Irrigação iniciada. A estação confirmou a válvula aberta ${quando}.` },
    };
  }
  if (action === 'off') {
    if (ack.status === 'done' && ack.result === 'success' && ack.action === 'off' && !unknown) {
      return {
        clearUncertain: true,
        feedback: {
          type: 'success',
          message: ack.reason === 'already_off'
            ? `A estação confirmou ${quando}: a válvula já estava desligada.`
            : `Parada confirmada pela estação ${quando}.`,
        },
      };
    }
    return {
      clearUncertain: false,
      feedback: {
        type: 'warning',
        message: unknown
          ? translateValveRejectionReason(ack.reason)
          : `A estação respondeu ${quando}, mas sem confirmar o desligamento (${ack.reason || ack.error || 'resultado incompleto'}). Envie a parada novamente.`,
      },
    };
  }
  if (ack.status === 'started' && !unknown) {
    return {
      clearUncertain: true,
      feedback: { type: 'warning', message: `Atenção: a estação recebeu o pedido de irrigar só ${quando} e ligou a válvula.` },
    };
  }
  if ((ack.status === 'failed' || ack.status === 'error' || ack.status === 'publish_failed') && !unknown) {
    return {
      clearUncertain: true,
      feedback: { type: 'warning', message: `A estação respondeu ${quando}: ${translateValveRejectionReason(ack.reason || ack.error)}` },
    };
  }
  if (ack.status === 'done' && ack.result === 'success' && !unknown) {
    return {
      clearUncertain: true,
      feedback: { type: 'warning', message: `A estação registrou ${quando} o encerramento deste comando.` },
    };
  }
  return {
    clearUncertain: false,
    feedback: { type: 'warning', message: 'A estação devolveu um resultado incompleto para este comando. Por segurança, envie uma parada antes de um novo início.' },
  };
}

export interface ValveCommandErrorOutcome {
  shouldMarkUncertain: boolean;
  feedback: {
    type: 'warning' | 'error';
    message: string;
  };
  cooldownSec?: number;
}

/**
 * Resolve a duração efetiva (em minutos) para acionamento manual `on`,
 * aplicando o teto de 5 min para Usuário Teste e 15 min para o titular.
 */
export function resolveManualValveMinutes(
  overrideMinutes: number | undefined,
  deviceDefaultMinutes: number,
  isDemoUser: boolean,
): number {
  const maxAllowed = isDemoUser ? DEMO_MAX_MANUAL_MINUTES : OWNER_MAX_MANUAL_MINUTES;
  const candidate = overrideMinutes ?? deviceDefaultMinutes;
  const safeCandidate = Number.isFinite(candidate) ? Math.trunc(candidate) : 1;
  return Math.max(1, Math.min(maxAllowed, safeCandidate));
}

/**
 * AGRO_E1: mensagem do HTTP 429. Usa a frase do servidor quando ela vier em português;
 * o 429 do próprio API Gateway ("Too Many Requests") e o 429 sem motivo viram frase clara.
 */
export function resolveTooManyRequestsMessage(
  reason: string | undefined,
  serverMessage: string | undefined,
  retryAfterSec: number,
): string {
  const msg = (serverMessage ?? '').trim();
  const sec = Math.max(1, Math.trunc(retryAfterSec));
  if (msg && !/too many requests|rate exceeded|limit exceeded/i.test(msg)) return msg;
  if (reason === 'demo_cooldown') return `Modo Usuário Teste: aguarde ${sec} s antes de iniciar outra irrigação.`;
  if (reason === 'device_rate_limited') return translateValveRejectionReason('device_rate_limited', sec);
  return `Muitos pedidos em pouco tempo. Aguarde ${sec} s e tente de novo.`;
}

/**
 * Classifica exceções do fluxo de válvula diferenciando recusas HTTP definitivas
 * (400, 403, 409 e 429 antes do aceite) de incerteza física (timeout, rede, 5xx
 * ou falha após o backend aceitar o comando).
 */
/**
 * web 5.88.0 (WEB-HTTP-LOST-01): o pedido pode ter chegado ao servidor sem a resposta voltar?
 * Sim para tempo esgotado (408 do nosso cliente), erro do servidor (5xx) e falha de rede (erro que
 * não é resposta HTTP). Não para recusas definitivas (400, 401, 403, 409, 429): aí o servidor
 * respondeu que NÃO aceitou.
 */
export function isRequestWithoutAnswer(err: unknown): boolean {
  if ((err as Error)?.name === 'AbortError') return false;
  if (err instanceof ApiException) return err.statusCode === 408 || err.statusCode >= 500;
  return true;
}

/** v5.36.0 (WEB-08/10): nível do registro de diagnóstico conforme a classificação. */
export function valveExceptionLogLevel(outcome: ValveCommandErrorOutcome): 'WARN' | 'ERROR' {
  return outcome.feedback.type === 'error' ? 'ERROR' : 'WARN';
}

/** Quem ou o quê fez o servidor recusar o comando com 409. */
export type CommandConflictKind = 'schedule' | 'manual' | 'busy' | 'ota' | 'command_id' | 'other';

/**
 * web 5.90.0 (WEB-CMD-MSG-01): motivo do 409 do comando. Decide pelo `reason`, o código estável
 * que a SendCommand 5.49.0 passou a mandar. A leitura do TEXTO fica só como plano B: para a função
 * mais antiga, que não manda o código na recusa por estação ocupada, e para um código que este
 * site ainda não conhece. O plano B existe por segurança física: é ele que mantém o atalho
 * "Enviar parada de segurança" quando o servidor guarda uma rega manual. Código conhecido sempre
 * vence o texto.
 */
export function classifyCommandConflict(reason: string | undefined, message: string | undefined): CommandConflictKind {
  switch ((reason ?? '').trim()) {
    case 'valve_busy_schedule':
      return 'schedule';
    case 'valve_busy_manual':
      return 'manual';
    case 'valve_busy':
      return 'busy';
    case 'ota_in_progress':
    case 'ota_valve_busy':
      return 'ota';
    case 'command_id_conflict':
    case 'command_id_params_conflict':
      return 'command_id';
    default:
      break;
  }
  const text = message ?? '';
  if (/irrigação ou reserva \(schedule\)/i.test(text)) return 'schedule';
  if (/irrigação ou reserva \(manual\)/i.test(text)) return 'manual';
  return 'other';
}

/** Frase de cada recusa: diz o que ocupa a estação e o que a pessoa pode fazer. */
export const COMMAND_CONFLICT_MESSAGES: Record<CommandConflictKind, string> = {
  schedule: 'Uma irrigação agendada reservou a estação. O pedido manual foi recusado.',
  manual:
    'O servidor ainda registra uma irrigação manual nesta estação. Use "Enviar parada de segurança" antes de iniciar outra.',
  busy: 'A estação está ocupada com outra irrigação. O pedido foi recusado; espere ela terminar e tente de novo.',
  ota: 'A estação está atualizando o firmware. O pedido foi recusado; tente de novo quando a atualização terminar.',
  command_id:
    'O servidor já tinha recebido um pedido com esta mesma identificação e recusou o repetido. Nada novo foi enviado à estação; confira o estado atual e tente de novo.',
  other: 'A estação recusou este pedido por conflito de estado. Confira o estado atual e tente novamente.',
};

export function classifyValveCommandError(
  err: unknown,
  uncertaintyBeforeRequest: boolean,
  httpAccepted: boolean,
): ValveCommandErrorOutcome {
  if (!httpAccepted) {
    if (err instanceof ConflictException) {
      const kind = classifyCommandConflict(err.reason, err.message);
      return {
        // web 5.81.1 (WEB-ACK-FALSO-03): o servidor ainda guarda uma rega MANUAL (em 12/12 a tela
        // achava a válvula fechada e só oferecia "Irrigar"). Vira "Enviar parada de segurança".
        shouldMarkUncertain: uncertaintyBeforeRequest || kind === 'manual',
        feedback: { type: 'warning', message: COMMAND_CONFLICT_MESSAGES[kind] },
        cooldownSec: POST_CONFIRM_GUARD_SECONDS,
      };
    }

    if (
      err instanceof TooManyRequestsException ||
      (err instanceof ApiException && err.statusCode === 429)
    ) {
      const retryAfterSec =
        err instanceof TooManyRequestsException ? err.retryAfterSec : 60;
      return {
        shouldMarkUncertain: uncertaintyBeforeRequest,
        feedback: {
          type: 'warning',
          message: resolveTooManyRequestsMessage(err.reason, err.message, retryAfterSec),
        },
        cooldownSec: Math.max(1, Math.trunc(retryAfterSec)),
      };
    }

    if (
      err instanceof ForbiddenException ||
      (err instanceof ApiException && err.statusCode === 403)
    ) {
      const isQuotaExhausted = err.reason === 'demo_quota_exhausted';
      const serverMsg = err.message?.trim() || '';
      const message = isQuotaExhausted
        ? /cota/i.test(serverMsg)
          ? serverMsg
          : 'Modo Usuário Teste: a cota máxima de irrigação desta sessão foi atingida. Encerre ou renove o acesso para continuar.'
        : serverMsg || 'Ação não permitida para a conta atual.';
      return {
        shouldMarkUncertain: uncertaintyBeforeRequest,
        feedback: {
          type: 'warning',
          message,
        },
      };
    }

    if (err instanceof ApiException && err.statusCode === 400) {
      return {
        shouldMarkUncertain: uncertaintyBeforeRequest,
        feedback: {
          type: 'warning',
          message: err.message || 'Parâmetros do comando recusados pelo servidor.',
        },
      };
    }
  }

  const msg = (err as Error)?.message || '';
  if (msg === 'TIMEOUT_ACK') {
    return {
      shouldMarkUncertain: true,
      feedback: {
        type: 'warning',
        message: `A estação não confirmou em ${ACK_TIMEOUT_MS / 1000} s. O comando pode ter sido executado ou não (queda de energia ou de internet na bancada). Por segurança, novos inícios ficam bloqueados até uma parada confirmada.`,
      },
    };
  }

  return {
    shouldMarkUncertain: true,
    feedback: {
      type: 'error',
      message: `Não foi possível confirmar o comando (${msg || 'falha de conexão'}). Ele pode ter sido executado. Por segurança, envie uma parada para sincronizar o estado.`,
    },
  };
}

// A marca "sem confirmação" (memória + sessionStorage) mora em `valveCommandStatus.ts` desde a
// 5.81.3, para o topo do Monitor ler o mesmo estado (WEB-NOW-UNCERT-01).
const deviceOperationTokens = new Map<string, symbol>();

export function useValveControl(
  device: DeviceModel,
  onTelemetryRefreshRequested: () => void,
) {
  const { isDemoUser, user, demoSessionId } = useAuth();
  // web 5.82.0 (WEB-LATE-ACK-02): dono da escuta guardada (conta + sessão de convidado).
  const lateOwner = lateAckOwner(user?.uid, demoSessionId);
  const lateOwnerRef = useRef<string | null>(lateOwner);
  lateOwnerRef.current = lateOwner;
  const [phase, setPhase] = useState<ValvePhase>('idle');
  const [cooldownSec, setCooldownSec] = useState<number>(0);
  // web 5.88.0 (WEB-TZ-MIX-01): fuso da estação para os horários das frases de confirmação
  const tzOffsetRef = useRef(device.settings.timezoneOffset);
  tzOffsetRef.current = device.settings.timezoneOffset;
  const [feedback, setFeedback] = useState<{
    type: 'success' | 'warning' | 'error';
    message: string;
  } | null>(null);
  const [remainingText, setRemainingText] = useState<string>('--:--');
  const [busySinceMs, setBusySinceMs] = useState<number | null>(null);
  const [busyElapsedSec, setBusyElapsedSec] = useState<number>(0);
  const [activeCommandId, setActiveCommandId] = useState<string | null>(null);
  const [ackOverride, setAckOverride] = useState<AckStateOverride | null>(null);
  // web 5.81.2: parada confirmada depois do prazo (a linha de status mostra o horário).
  const [lateConfirmation, setLateConfirmation] = useState<LastConfirmation | null>(null);

  const [confirmationUncertain, setConfirmationUncertain] = useState(() => readUncertainty(device.id));
  const markUncertain = (value: boolean) => {
    storeUncertainty(device.id, value);
    setConfirmationUncertain(value);
  };

  const isBusyRef = useRef<boolean>(false);
  // web 5.81.3 (WEB-NOW-UNCERT-01): ação do comando em curso, publicada para a tela inteira.
  const busyActionRef = useRef<'on' | 'off' | null>(null);
  const opGenerationRef = useRef<number>(0);
  const abortControllerRef = useRef<AbortController | null>(null);
  // web 5.81.2 (WEB-LATE-ACK-01): escuta do comando depois do prazo (cancelada por novo clique,
  // troca de estação ou saída da tela).
  const lateAbortRef = useRef<AbortController | null>(null);
  const refreshRef = useRef(onTelemetryRefreshRequested);
  refreshRef.current = onTelemetryRefreshRequested;

  const startLateAckWatch = (
    targetDeviceId: string,
    commandId: string,
    action: 'on' | 'off',
    resumeUntilMs?: number,
    ctx: LateAckContext = {},
  ) => {
    lateAbortRef.current?.abort();
    const ctrl = new AbortController();
    lateAbortRef.current = ctrl;
    // web 5.82.0 (WEB-LATE-ACK-02): a escuta fica guardada na sessão; recarregar a aba retoma a
    // ESCUTA do mesmo command_id (nunca reenvia o pedido) até o mesmo prazo de 65 min.
    const untilMs = resumeUntilMs ?? Date.now() + LATE_ACK_WATCH_MS;
    const owner = lateOwnerRef.current;
    if (owner && resumeUntilMs === undefined) {
      savePendingLateAck({ v: 1, deviceId: targetDeviceId, commandId, action, owner, untilMs });
    }
    waitForCommandAck({
      deviceId: targetDeviceId,
      commandId,
      expectedAction: action,
      targetStatuses: action === 'off' ? ['done', 'failed', 'error', 'publish_failed'] : ['started', 'done', 'failed', 'error', 'publish_failed'],
      timeoutMs: Math.max(1_000, untilMs - Date.now()),
      serverCheckFirstMs: resumeUntilMs === undefined ? LATE_ACK_SERVER_CHECK_MS : 1_000,
      serverCheckEveryMs: LATE_ACK_SERVER_CHECK_MS,
      logScope: 'ack.late',
      signal: ctrl.signal,
    })
      .then((ack) => {
        if (ctrl.signal.aborted || lateAbortRef.current !== ctrl || isBusyRef.current) return;
        lateAbortRef.current = null;
        clearPendingLateAck(targetDeviceId);
        // web 5.88.0 (WEB-TZ-MIX-01): horário no fuso da estação, como o resto da tela
        const out = resolveLateAck(ack, action, Date.now(), (ms) => formatClockWithDeviceTimezone(ms, tzOffsetRef.current), ctx);
        logWebDiagnostic('INFO', 'ui.valve.late_ack_applied', {
          device_id: targetDeviceId,
          command_id: commandId,
          intended_action: action,
          ack_status: ack.status,
          ack_result: ack.result,
          ack_reason: ack.reason,
          ack_evidence: ack.evidence ?? null,
          terminal_event_id: ack.terminalEventId ?? null,
          clears_uncertainty: out.clearUncertain,
          resumed_after_reload: resumeUntilMs !== undefined,
          left_screen: ctx.leftScreen === true,
        });
        if (out.clearUncertain) {
          storeUncertainty(targetDeviceId, false);
          setConfirmationUncertain(false);
        }
        setFeedback(out.feedback);
        if (action === 'off' && out.clearUncertain && out.feedback.type === 'success') {
          const atMs = ack.updatedAt instanceof Date && !Number.isNaN(ack.updatedAt.getTime()) ? ack.updatedAt.getTime() : Date.now();
          setLateConfirmation({ action: 'parar', atMs, late: true });
        }
        refreshRef.current();
      })
      .catch(() => {
        // Prazo de 65 min ou escuta cancelada: a tela continua em "Estado não confirmado".
        // Cancelada por sair da tela ou recarregar: a escuta guardada fica para a retomada.
        if (!ctrl.signal.aborted || Date.now() >= untilMs) clearPendingLateAck(targetDeviceId);
        if (lateAbortRef.current === ctrl) lateAbortRef.current = null;
      });
  };

  const deviceValveOpen = device.state.valveOpen;
  const { open: isValveOpen, overrideActive } = resolveEffectiveValveOpen(deviceValveOpen, ackOverride, Date.now());
  const isValvePending =
    !(overrideActive && ackOverride && !ackOverride.open) &&
    Boolean(
      device.state.valvePending &&
        (!device.state.reservationExpiresEpoch ||
          Math.floor(Date.now() / 1000) <= device.state.reservationExpiresEpoch),
    );
  // v5.89.0 (CI-04): o mesmo instante vira o mesmo objeto entre desenhos (antes, um `Date` novo a
  // cada desenho reiniciava o relógio da contagem). O valor mostrado não muda.
  const valveEndsAtMs =
    device.state.valveEndsAt?.getTime() ??
    (overrideActive && ackOverride?.open && ackOverride.endsAtMs ? ackOverride.endsAtMs : null);
  const valveEndsAt = useMemo(() => (valveEndsAtMs === null ? null : new Date(valveEndsAtMs)), [valveEndsAtMs]);

  // O Firestore alcancou o resultado do ACK: registra o atraso e encerra a sobreposicao.
  useEffect(() => {
    if (!ackOverride) return;
    if (deviceValveOpen === ackOverride.open) {
      logWebDiagnostic('DEBUG', 'ui.valve.state_reconciled', {
        device_id: device.id,
        command_id: ackOverride.commandId,
        valve_open: deviceValveOpen,
        firestore_lag_ms: Date.now() - ackOverride.setAtMs,
      });
      setAckOverride(null);
      return;
    }
    const wait = ackOverride.untilMs - Date.now();
    if (wait <= 0) {
      logWebDiagnostic('WARN', 'ui.valve.state_reconcile_timeout', {
        device_id: device.id,
        command_id: ackOverride.commandId,
        ack_valve_open: ackOverride.open,
        firestore_valve_open: deviceValveOpen,
      });
      setAckOverride(null);
      return;
    }
    const t = globalThis.setTimeout(() => setAckOverride((cur) => (cur ? { ...cur } : cur)), wait + 50);
    return () => globalThis.clearTimeout(t);
  }, [ackOverride, deviceValveOpen, device.id]);

  // Cronometro da espera (mostrado no botao enquanto aguarda a estacao).
  useEffect(() => {
    if (busySinceMs === null) {
      setBusyElapsedSec(0);
      return;
    }
    const tick = () => setBusyElapsedSec(Math.floor((Date.now() - busySinceMs) / 1000));
    tick();
    const id = globalThis.setInterval(tick, 250);
    return () => globalThis.clearInterval(id);
  }, [busySinceMs]);

  useEffect(() => {
    opGenerationRef.current += 1;
    abortControllerRef.current?.abort();
    lateAbortRef.current?.abort();
    lateAbortRef.current = null;
    isBusyRef.current = false;
    setPhase('idle');
    setBusySinceMs(null);
    setActiveCommandId(null);
    setAckOverride(null);
    setCooldownSec(0);
    setFeedback(null);
    setLateConfirmation(null);
    setConfirmationUncertain(readUncertainty(device.id));

    return () => {
      opGenerationRef.current += 1;
      abortControllerRef.current?.abort();
      lateAbortRef.current?.abort();
      lateAbortRef.current = null;
      isBusyRef.current = false;
    };
  }, [device.id]);

  // web 5.82.0 (WEB-LATE-ACK-02): ao abrir a tela (ou recarregar a aba) com um comando ainda sem
  // confirmação, retoma a escuta guardada. Só escuta; o pedido nunca é reenviado.
  useEffect(() => {
    if (lateAbortRef.current || isBusyRef.current) return;
    if (!readUncertainty(device.id)) {
      clearPendingLateAck(device.id);
      return;
    }
    const pending = loadPendingLateAck(device.id, lateOwner);
    if (!pending) return;
    logWebDiagnostic('INFO', 'ui.valve.late_ack_resumed', {
      device_id: device.id,
      command_id: pending.commandId,
      intended_action: pending.action,
      left_screen: pending.leftScreen === true,
      remaining_s: Math.round((pending.untilMs - Date.now()) / 1000),
    });
    startLateAckWatch(device.id, pending.commandId, pending.action, pending.untilMs, {
      leftScreen: pending.leftScreen,
      sentAtMs: pending.sentAtMs,
    });
    // startLateAckWatch lê só refs e setters estáveis (fora das dependências de propósito).
  }, [device.id, lateOwner]);

  // web 5.81.3 (WEB-NOW-UNCERT-01): o topo do Monitor sabe que há um comando a caminho.
  useEffect(() => {
    setValveCommandBusy(device.id, phase !== 'idle' ? busyActionRef.current ?? 'on' : null);
  }, [phase, device.id]);
  useEffect(() => {
    const id = device.id;
    return () => setValveCommandBusy(id, null);
  }, [device.id]);

  useEffect(() => {
    if (cooldownSec <= 0) return;
    const timer = globalThis.setInterval(() => {
      setCooldownSec((prev) => (prev > 1 ? prev - 1 : 0));
    }, 1000);
    return () => globalThis.clearInterval(timer);
  }, [cooldownSec]);

  useEffect(() => {
    if (!isValveOpen || !valveEndsAt) {
      setRemainingText(isValvePending ? 'Reserva pendente...' : '--:--');
      return;
    }

    const updateTimer = () => {
      const diffSec = Math.floor((valveEndsAt.getTime() - Date.now()) / 1000);
      if (diffSec <= 0) {
        setRemainingText('Aguardando fechamento...');
        return;
      }
      const mins = Math.floor(diffSec / 60);
      const secs = diffSec % 60;
      setRemainingText(`${mins}m ${String(secs).padStart(2, '0')}s`);
    };

    updateTimer();
    const intervalId = globalThis.setInterval(updateTimer, 1000);
    return () => globalThis.clearInterval(intervalId);
  }, [isValveOpen, isValvePending, valveEndsAt]);

  // v5.73.0 (UX-06): a duração vem em SEGUNDOS (10..900; convidado até 300)
  const triggerValveToggle = async (overrideSeconds?: number, forceAction?: 'off') => {
    if (isBusyRef.current || phase !== 'idle' || (cooldownSec > 0 && forceAction !== 'off')) {
      logWebDiagnostic('WARN', 'ui.valve.click_ignored_busy_or_cooldown', {
        device_id: device.id,
        phase,
        cooldown_sec: cooldownSec,
        is_busy: isBusyRef.current,
      });
      return;
    }
    const shouldStop = forceAction === 'off' || isValveOpen || isValvePending;
    if (!shouldStop && confirmationUncertain) {
      setFeedback({ type: 'warning', message: 'Há um comando sem confirmação. Envie uma parada antes de tentar iniciar outra irrigação.' });
      return;
    }
    isBusyRef.current = true;
    setFeedback(null);
    // web 5.81.2: um comando novo encerra a escuta do comando anterior.
    lateAbortRef.current?.abort();
    lateAbortRef.current = null;
    clearPendingLateAck(device.id);
    setLateConfirmation(null);

    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;

    const currentGen = ++opGenerationRef.current;
    const targetDeviceId = device.id;
    const stableCmdId = generateClientCommandId('app');
    const operationToken = Symbol(stableCmdId);
    deviceOperationTokens.set(targetDeviceId, operationToken);
    const intendedAction = shouldStop ? 'off' : 'on';
    busyActionRef.current = intendedAction;
    const t0Total = performance.now();

    logWebDiagnostic('INFO', 'ui.valve.toggle_click', {
      device_id: targetDeviceId,
      command_id: stableCmdId,
      intended_action: intendedAction,
      observed_valve_open_before: isValveOpen,
      observed_valve_pending_before: isValvePending,
      override_seconds: overrideSeconds ?? null,
    });

    const uncertaintyBeforeRequest = readUncertainty(targetDeviceId);
    let httpAccepted = false;
    let serverCommandId: string | null = null;
    // web 5.87.0 (WEB-NAV-ACK-01): o pedido pode ter saído do navegador (e quando).
    let sendStartedAtMs: number | null = null;
    // Registro antecipado (write-ahead): se a aba fechar no meio, o estado fica "sem
    // confirmacao". A tela so mostra o aviso quando a espera termina sem ACK.
    markUncertain(true);
    setBusySinceMs(Date.now());
    setActiveCommandId(stableCmdId);
    const logPhase = (ph: ValvePhase, extra: Record<string, unknown> = {}) =>
      logWebDiagnostic('DEBUG', 'ui.valve.phase', {
        device_id: targetDeviceId,
        command_id: stableCmdId,
        phase: ph,
        intended_action: intendedAction,
        elapsed_ms: Math.round(performance.now() - t0Total),
        ...extra,
      });
    try {
      setPhase('sending_http');
      logPhase('sending_http');

      if (shouldStop) {
        sendStartedAtMs = Date.now();
        const res = await sendValveCommand({
          deviceId: targetDeviceId,
          action: 'off',
          durationSeconds: 0,
          commandId: stableCmdId,
          signal: controller.signal,
        });
        httpAccepted = true;
        serverCommandId = res.commandId;

        if (currentGen !== opGenerationRef.current) return;

        setPhase('waiting_ack');
        setActiveCommandId(res.commandId);
        logPhase('waiting_ack', { server_command_id: res.commandId });
        const ack = await waitForCommandAck({
          deviceId: targetDeviceId,
          commandId: res.commandId,
          expectedAction: 'off',
          targetStatuses: ['done', 'failed', 'error', 'publish_failed'],
          timeoutMs: ACK_TIMEOUT_MS,
          signal: controller.signal,
          // v5.56.2: reserva pela leitura da estação na API da AWS
          readValve: () => fetchLatestValveReading(targetDeviceId, controller.signal),
        });

        if (currentGen !== opGenerationRef.current) return;

        const isSuccess = ack.status === 'done' && ack.result === 'success' && ack.action === 'off' && !isUnknownCommandOutcome(ack);
        logWebDiagnostic(isSuccess ? 'INFO' : 'ERROR', 'ui.valve.off_completed', {
          device_id: targetDeviceId,
          command_id: res.commandId,
          ack_status: ack.status,
          ack_result: ack.result,
          ack_reason: ack.reason,
          interrupted_cmd_id: ack.interruptedCommandId ?? null,
          ack_evidence: ack.evidence ?? null,
          terminal_event_id: ack.terminalEventId ?? null,
          confirmed_by_server: ack.confirmedByServer ?? false,
          total_e2e_ms: Math.round(performance.now() - t0Total),
        });

        if (isSuccess) {
          markUncertain(false);
          const nowMs = Date.now();
          const byTelemetry = ack.resolvedBy === 'telemetry';
          // web 5.81.1 (WEB-ACK-FALSO-02): "fechada" nunca esconde por muito tempo um Firestore que
          // diz "aberta" (em 12/12 a tela escondeu a válvula aberta e o botão Parar por 5 min).
          // Mostrar "aberta" a mais é o lado seguro: o botão de parada continua à mão.
          setAckOverride({ open: false, untilMs: nowMs + ACK_STATE_OVERRIDE_MS, setAtMs: nowMs, endsAtMs: null, commandId: res.commandId });
          setFeedback({
            type: 'success',
            message: byTelemetry
              ? `Irrigação encerrada. A estação ESP32 confirmou pela leitura da válvula. ${SLOW_REALTIME_NOTE}`
              : ack.reason === 'already_off' && ack.interruptedCommandId
                ? 'Reserva cancelada. A estação confirmou a válvula desligada.'
                : ack.reason === 'already_off'
                  ? 'A estação confirmou: a válvula já estava desligada.'
                  : 'Irrigação encerrada. A estação ESP32 confirmou o desligamento da válvula.',
          });
          setCooldownSec(POST_CONFIRM_GUARD_SECONDS);
          onTelemetryRefreshRequested();
        } else {
          markUncertain(true);
          setFeedback({
            type: 'warning',
            message: isUnknownCommandOutcome(ack)
              ? translateValveRejectionReason(ack.reason)
              : `A estação não confirmou o desligamento (${ack.reason || ack.error || 'resultado incompleto'}). Envie a parada novamente antes de um novo início.`,
          });
        }
      } else {
        const durationSeconds = resolveManualValveSeconds(
          overrideSeconds,
          device.settings.manualDurationS,
          isDemoUser,
        );
        const durationText = formatManualDuration(durationSeconds);

        sendStartedAtMs = Date.now();
        const res = await sendValveCommand({
          deviceId: targetDeviceId,
          action: 'on',
          durationSeconds,
          commandId: stableCmdId,
          signal: controller.signal,
        });
        httpAccepted = true;
        serverCommandId = res.commandId;

        if (currentGen !== opGenerationRef.current) return;

        setPhase('waiting_ack');
        setActiveCommandId(res.commandId);
        logPhase('waiting_ack', { server_command_id: res.commandId });
        const ack = await waitForCommandAck({
          deviceId: targetDeviceId,
          commandId: res.commandId,
          expectedAction: 'on',
          targetStatuses: ['started', 'done', 'failed', 'error', 'publish_failed'],
          timeoutMs: ACK_TIMEOUT_MS,
          signal: controller.signal,
          // v5.56.2: reserva pela leitura da estação na API da AWS
          readValve: () => fetchLatestValveReading(targetDeviceId, controller.signal),
        });

        if (currentGen !== opGenerationRef.current) return;

        const isFailed =
          ack.result === 'failed' ||
          ack.status === 'failed' ||
          ack.status === 'error' ||
          ack.status === 'publish_failed';

        logWebDiagnostic(isFailed ? 'WARN' : 'INFO', 'ui.valve.on_completed', {
          device_id: targetDeviceId,
          command_id: res.commandId,
          requested_duration_s: durationSeconds,
          ack_status: ack.status,
          ack_result: ack.result,
          ack_reason: ack.reason,
          ack_evidence: ack.evidence ?? null,
          terminal_event_id: ack.terminalEventId ?? null,
          confirmed_by_server: ack.confirmedByServer ?? false,
          total_e2e_ms: Math.round(performance.now() - t0Total),
        });

        if (ack.status === 'done' && (ack.result !== 'success' || isUnknownCommandOutcome(ack))) {
          markUncertain(true);
          setFeedback({ type: 'warning', message: 'A estação devolveu um resultado incompleto para este comando. Por segurança, envie uma parada antes de um novo início.' });
        } else if (isFailed) {
          markUncertain(isUnknownCommandOutcome(ack));
          // AGRO_E1: recusa de proteção mostra o tempo de espera e bloqueia o botão até lá.
          const protective = isProtectiveRejection(ack.reason);
          const retryAfterSec = protective ? parseAckRetryAfterSec(ack.error) : null;
          setFeedback({
            type: protective || ack.reason === 'rain_interlock' || isUnknownCommandOutcome(ack) ? 'warning' : 'error',
            message: translateValveRejectionReason(ack.reason || ack.error, retryAfterSec),
          });
          setCooldownSec(retryAfterSec ?? POST_CONFIRM_GUARD_SECONDS);
        } else if (ack.status === 'started') {
          markUncertain(false);
          const nowMs = Date.now();
          const byTelemetry = ack.resolvedBy === 'telemetry';
          setAckOverride({
            open: true,
            // v5.56.2: com confirmação pela leitura da estação, segura o estado até o fim do ciclo
            untilMs: nowMs + (byTelemetry ? Math.max(ACK_STATE_OVERRIDE_MS, durationSeconds * 1000) : ACK_STATE_OVERRIDE_MS),
            setAtMs: nowMs,
            endsAtMs: nowMs + durationSeconds * 1000,
            commandId: res.commandId,
          });
          setFeedback({
            type: 'success',
            message: byTelemetry
              ? `Irrigação iniciada. A estação ESP32 confirmou pela leitura da válvula (${durationText}). ${SLOW_REALTIME_NOTE}`
              : `Irrigação iniciada. A estação ESP32 confirmou a válvula aberta por ${durationText}.`,
          });
          setCooldownSec(POST_CONFIRM_GUARD_SECONDS);
          onTelemetryRefreshRequested();
        } else if (ack.status === 'done') {
          markUncertain(false);
          const doneMsg =
            ack.reason === 'manual_off' || ack.reason === 'manual_stop'
              ? 'Este ciclo foi interrompido manualmente na estação.'
              : ack.reason === 'rain_interlock'
                ? 'A estação interrompeu este ciclo porque detectou chuva.'
                : 'A estação registrou o encerramento deste comando.';
          setFeedback({
            type: 'warning',
            message: doneMsg,
          });
          setCooldownSec(POST_CONFIRM_GUARD_SECONDS);
          onTelemetryRefreshRequested();
        }
      }
    } catch (err: unknown) {
      if ((err as Error)?.name === 'AbortError') {
        // Store using captured device identity; never set state on an unmounted/changed device.
        if (deviceOperationTokens.get(targetDeviceId) === operationToken) {
          storeUncertainty(targetDeviceId, true);
          if (currentGen === opGenerationRef.current) setConfirmationUncertain(true);
        }
        return;
      }
      if (currentGen !== opGenerationRef.current) return;

      const outcome = classifyValveCommandError(
        err,
        uncertaintyBeforeRequest,
        httpAccepted,
      );

      // v5.36.0 (WEB-08/10): recusa de proteção (429/403) e falta de confirmação no prazo
      // são situações previstas e explicadas na tela -> AVISO, não ERRO.
      logWebDiagnostic(valveExceptionLogLevel(outcome), 'ui.valve.exception', {
        device_id: targetDeviceId,
        command_id: stableCmdId,
        intended_action: intendedAction,
        error_name: (err as Error)?.name || 'Error',
        error_message: (err as Error)?.message || String(err),
        feedback_type: outcome.feedback.type,
        total_e2e_ms: Math.round(performance.now() - t0Total),
      });
      markUncertain(outcome.shouldMarkUncertain);
      setFeedback(outcome.feedback);
      if (outcome.cooldownSec !== undefined) {
        setCooldownSec(outcome.cooldownSec);
      }
      // web 5.81.2 (WEB-LATE-ACK-01): sem resposta em 20 s, mas o servidor aceitou o comando:
      // continua escutando; a confirmação real pode chegar quando a estação reconectar.
      if ((err as Error)?.message === 'TIMEOUT_ACK' && httpAccepted && serverCommandId && outcome.shouldMarkUncertain) {
        startLateAckWatch(targetDeviceId, serverCommandId, intendedAction);
      }
      // web 5.88.0 (WEB-HTTP-LOST-01): o pedido saiu e ficou SEM RESPOSTA (tempo esgotado, rede ou
      // erro do servidor). Se ele chegou, a estação executa e a tela ficava em dúvida para sempre.
      // O `command_id` nasce no navegador, então dá para escutar o mesmo comando (nunca reenvia).
      // Convidado fica de fora: o servidor troca o id dele por um `demo-…` que a tela não conhece.
      if (
        !httpAccepted &&
        sendStartedAtMs !== null &&
        outcome.shouldMarkUncertain &&
        !isDemoUser &&
        isRequestWithoutAnswer(err)
      ) {
        logWebDiagnostic('INFO', 'ui.valve.lost_request_watch_started', {
          device_id: targetDeviceId,
          command_id: stableCmdId,
          intended_action: intendedAction,
        });
        startLateAckWatch(targetDeviceId, stableCmdId, intendedAction, undefined, { sentAtMs: sendStartedAtMs });
      }
    } finally {
      const ownsDevice = deviceOperationTokens.get(targetDeviceId) === operationToken;
      if (ownsDevice) deviceOperationTokens.delete(targetDeviceId);
      // web 5.87.0 (WEB-NAV-ACK-01): a espera foi abandonada (a pessoa saiu do Monitor ou trocou de
      // estação) com o pedido já a caminho e a marca "sem confirmação" gravada. Antes a marca ficava
      // sem ninguém escutando: ao voltar, a tela ficava presa em "Estado não confirmado" mesmo com a
      // estação tendo confirmado. Agora a escuta do MESMO command_id fica guardada (nunca reenvia) e a
      // retomada confere o servidor em 1 s. Só vale se nenhum comando mais novo assumiu esta estação.
      const abandoned = currentGen !== opGenerationRef.current;
      const owner = lateOwnerRef.current;
      if (abandoned && ownsDevice && sendStartedAtMs !== null && owner && readUncertainty(targetDeviceId)) {
        const watchedId = serverCommandId ?? stableCmdId;
        savePendingLateAck({
          v: 1,
          deviceId: targetDeviceId,
          commandId: watchedId,
          action: intendedAction,
          owner,
          untilMs: sendStartedAtMs + LATE_ACK_WATCH_MS,
          leftScreen: true,
          sentAtMs: sendStartedAtMs,
        });
        logWebDiagnostic('INFO', 'ui.valve.wait_abandoned_watch_saved', {
          device_id: targetDeviceId,
          command_id: watchedId,
          intended_action: intendedAction,
          http_accepted: httpAccepted,
        });
      }
      if (currentGen === opGenerationRef.current) {
        isBusyRef.current = false;
        setPhase('idle');
        setBusySinceMs(null);
        setActiveCommandId(null);
        logWebDiagnostic('DEBUG', 'ui.valve.phase', {
          device_id: targetDeviceId,
          command_id: stableCmdId,
          phase: 'idle',
          intended_action: intendedAction,
          elapsed_ms: Math.round(performance.now() - t0Total),
        });
      }
    }
  };

  return {
    phase,
    busyElapsedSec,
    activeCommandId,
    isValveOpen,
    cooldownSec,
    confirmationUncertain,
    isValvePending,
    lateConfirmation,
    requestValveStop: () => triggerValveToggle(undefined, 'off'),
    feedback,
    clearFeedback: () => setFeedback(null),
    remainingText,
    triggerValveToggle,
  };
}
