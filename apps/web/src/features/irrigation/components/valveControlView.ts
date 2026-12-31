/**
 * =====================================================================================
 * ARQUIVO: src/features/irrigation/components/valveControlView.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * DATA: 2026-11-23 (UTC) — Fase 4.0-C (botão minimalista)
 * PROPÓSITO: Regras PURAS de apresentação do controle da válvula (sem React), para que
 *            o visual seja previsível e testável:
 *   - O BOTÃO é o indicador de estado: azul (iniciar), vermelho (parar), grafite
 *     (aguardando confirmação), âmbar (estado não confirmado), cinza (indisponível).
 *   - Um único texto durante toda a espera ("Aguardando confirmação"), sem trocar de
 *     mensagem a cada fração de segundo.
 *   - A pausa curta de segurança após o ACK (1 s) é silenciosa: o botão já mostra a
 *     próxima ação e só ignora cliques. Pausas longas (ex.: limite de uso, 60 s) mostram
 *     a contagem, porque aí dá tempo de ler.
 *   - Uma única linha de status, de altura fixa, com prioridade definida.
 *   - web 5.87.0 (WEB-TOGGLE-FLIP-01): quando "Parar" vira "Iniciar" sem clique (a rega acabou
 *     sozinha), o botão ignora toques por 2 s: o toque dado para PARAR não inicia outra rega.
 * =====================================================================================
 */
import { formatManualDuration } from '../model/manualDuration';
import { formatClockWithDeviceTimezone } from '../../../shared/lib/formatters';

export type ValveButtonTone = 'start' | 'stop' | 'busy' | 'warning' | 'locked' | 'cooldown';
export type ValveButtonIcon = 'droplets' | 'stop' | 'spinner' | 'alert' | 'lock' | 'timer';

export interface ValveButtonView {
  tone: ValveButtonTone;
  icon: ValveButtonIcon;
  label: string;
  /** Complemento à direita (ex.: tempo restante). Opcional. */
  detail: string | null;
  disabled: boolean;
  /** Indisponível de verdade (desbotado). A pausa curta de 1 s NÃO desbota o botão. */
  dimmed: boolean;
  /** Ação que o clique executa quando o botão está livre. */
  action: 'start' | 'stop' | 'none';
}

export interface ValveButtonInput {
  isBusy: boolean;
  isOnline: boolean;
  otaActive: boolean;
  confirmationUncertain: boolean;
  isValveOpen: boolean;
  isValvePending: boolean;
  isLockedBySchedule: boolean;
  cooldownSec: number;
  /** Valor inicial da pausa atual (para distinguir a pausa curta da longa). */
  cooldownStartSec: number;
  /** v5.73.0 (UX-06): duração escolhida, em segundos. */
  selectedSeconds: number;
  remainingText: string;
}

/**
 * web 5.87.0 (WEB-TOGGLE-FLIP-01, auditoria do front de 21/12): o mesmo botão é "Parar" e "Iniciar".
 * Quando a rega termina sozinha (fim do tempo, agenda, botão da caixa), a ação troca sem aviso: um
 * toque dado para parar nesse instante iniciava outra rega. Por este tempo depois da troca o botão
 * "Iniciar" não aceita toque. Desde a web 5.88.0 vale também depois da parada pedida na tela (ver
 * `nextValveButtonMemory`): a pausa de 1 s pós-confirmação não protegia de toques em sequência.
 */
export const STOP_TO_START_GUARD_MS = 2_000;

/** O toque em "Iniciar" deve ser ignorado agora? "Parar" nunca é travado por esta regra. */
export function isStartGuardedAfterStop(action: ValveButtonView['action'], nowMs: number, untilMs: number): boolean {
  return action === 'start' && nowMs < untilMs;
}

/**
 * web 5.88.0 (WEB-TAP-BURST-01, teste TB-63 de 24/12): memória do botão entre uma renderização e a
 * outra. No registro do teste, toques em sequência rápida entraram 0,17 s e 0,05 s depois de o botão
 * destravar, já com a ação trocada (LIGAR, DESLIGAR, LIGAR de novo com a duração padrão). A pausa de
 * 1 s depois da confirmação não basta para quem continua tocando, e a trava de 2 s acima só via a
 * troca direta "Parar" -> "Iniciar": a parada manual passa por "Aguardando confirmação" (ação
 * 'none') e escapava. Aqui a última ação REAL do botão fica guardada através do 'none'.
 */
export interface ValveButtonMemory {
  action: ValveButtonView['action'];
  /** Última ação que o botão ofereceu de verdade ('none' não apaga). */
  lastRealAction: 'start' | 'stop' | null;
  /** Desde quando o botão oferece a ação atual (ms). */
  actionSinceMs: number;
  /** Até quando o "Iniciar" fica travado (ms). */
  startGuardUntilMs: number;
}

export function initialValveButtonMemory(action: ValveButtonView['action'], nowMs: number): ValveButtonMemory {
  return { action, lastRealAction: action === 'none' ? null : action, actionSinceMs: nowMs, startGuardUntilMs: 0 };
}

export function nextValveButtonMemory(
  prev: ValveButtonMemory,
  action: ValveButtonView['action'],
  nowMs: number,
): ValveButtonMemory {
  if (action === prev.action) return prev;
  return {
    action,
    lastRealAction: action === 'none' ? prev.lastRealAction : action,
    actionSinceMs: nowMs,
    startGuardUntilMs:
      action === 'start' && prev.lastRealAction === 'stop' ? nowMs + STOP_TO_START_GUARD_MS : prev.startGuardUntilMs,
  };
}

/** Um toque até este tempo depois de um toque ignorado continua a mesma sequência rápida. */
export const TAP_BURST_QUIET_MS = 700;
/**
 * Segurança física: a sequência rápida nunca segura o "Parar" por mais que isto, contado de quando
 * o botão passou a oferecer a parada. Quem bate no botão para fechar a água é atendido.
 */
export const STOP_BURST_MAX_MS = 2_000;

/**
 * O toque faz parte de uma sequência rápida e deve ser ignorado? Vale quando o toque anterior foi
 * ignorado (botão inativo) há menos de TAP_BURST_QUIET_MS: a pessoa precisa parar de tocar por um
 * instante para o próximo toque valer. "Iniciar" não tem teto (abrir a válvula é o lado perigoso);
 * "Parar" tem o teto de STOP_BURST_MAX_MS.
 */
export function isTapPartOfBurst(
  action: 'start' | 'stop',
  nowMs: number,
  lastIgnoredTapMs: number | null,
  actionSinceMs: number,
): boolean {
  if (lastIgnoredTapMs === null || nowMs - lastIgnoredTapMs >= TAP_BURST_QUIET_MS) return false;
  if (action === 'stop') return nowMs - actionSinceMs < STOP_BURST_MAX_MS;
  return true;
}

/** Pausas até este valor são silenciosas (não mostram contagem no botão). */
export const SILENT_COOLDOWN_MAX_SEC = 3;

export function resolveValveButtonView(i: ValveButtonInput): ValveButtonView {
  if (i.isBusy) {
    return { tone: 'busy', icon: 'spinner', label: 'Aguardando confirmação', detail: null, disabled: true, dimmed: false, action: 'none' };
  }
  const wantsStop = i.confirmationUncertain || i.isValveOpen || i.isValvePending;

  if (!i.isOnline && !wantsStop) {
    return { tone: 'locked', icon: 'lock', label: 'Estação offline', detail: null, disabled: true, dimmed: true, action: 'none' };
  }
  if (i.otaActive) {
    return { tone: 'locked', icon: 'lock', label: 'Atualização em andamento', detail: null, disabled: true, dimmed: true, action: 'none' };
  }

  const cooling = i.cooldownSec > 0;
  const longCooldown = cooling && i.cooldownStartSec > SILENT_COOLDOWN_MAX_SEC;
  // A parada nunca fica presa atrás de uma pausa longa (segurança física).
  const disabledByCooldown = cooling && !(wantsStop && longCooldown);
  const disabled = disabledByCooldown || !i.isOnline;
  const dimmed = !i.isOnline;

  if (i.confirmationUncertain) {
    return { tone: 'warning', icon: 'alert', label: 'Enviar parada de segurança', detail: null, disabled, dimmed, action: 'stop' };
  }
  if (i.isValveOpen) {
    const detail = i.remainingText && i.remainingText !== '--:--' ? i.remainingText : null;
    return {
      tone: 'stop',
      icon: 'stop',
      label: i.isLockedBySchedule ? 'Parar irrigação agendada' : 'Parar irrigação',
      detail,
      disabled,
      dimmed,
      action: 'stop',
    };
  }
  if (i.isValvePending) {
    return { tone: 'stop', icon: 'stop', label: 'Cancelar reserva', detail: null, disabled, dimmed, action: 'stop' };
  }
  if (longCooldown) {
    return { tone: 'cooldown', icon: 'timer', label: 'Disponível em', detail: `${i.cooldownSec} s`, disabled: true, dimmed: false, action: 'none' };
  }
  return {
    tone: 'start',
    icon: 'droplets',
    label: 'Iniciar irrigação',
    detail: formatManualDuration(i.selectedSeconds),
    disabled,
    dimmed,
    action: 'start',
  };
}

export type ValveStatusTone = 'neutral' | 'success' | 'warning' | 'error';

export interface ValveStatusLine {
  tone: ValveStatusTone;
  text: string;
}

export interface LastConfirmation {
  action: 'ligar' | 'parar';
  atMs: number;
  /** web 5.81.2 (WEB-LATE-ACK-01): a confirmação chegou depois do prazo, quando a estação reconectou. */
  late?: boolean;
}

export interface ValveStatusInput {
  isBusy: boolean;
  isOnline: boolean;
  otaActive: boolean;
  confirmationUncertain: boolean;
  feedback: { type: 'success' | 'warning' | 'error'; message: string } | null;
  lastConfirmation: LastConfirmation | null;
  /** v5.72.0: válvula aberta e hora prevista para fechar (`state.valve_ends_at`), se conhecida. */
  isValveOpen?: boolean;
  valveEndsAtMs?: number | null;
  isLockedBySchedule?: boolean;
  /**
   * v5.91.0 (WEB-BAT-01): a última leitura diz que a estação recusa LIGAR por energia. Só avisa: o
   * botão continua livre, porque a leitura pode ser velha e quem recusa é a estação.
   */
  powerBlock?: 'battery' | 'sensor' | null;
  /** Formata o horário local (injetável para teste). */
  formatTime?: (ms: number) => string;
}

// web 5.88.0 (WEB-TZ-MIX-01): sem `formatTime`, vale o fuso padrão das estações (UTC-3), não o do navegador.
function defaultFormatTime(ms: number): string {
  return formatClockWithDeviceTimezone(ms);
}

export function resolveValveStatusLine(i: ValveStatusInput): ValveStatusLine {
  const fmt = i.formatTime ?? defaultFormatTime;
  if (!i.isOnline) {
    // web 5.81.3 (WEB-STOP-OFFLINE-01, auditoria externa F04): com rega aberta ou em dúvida, dizer o
    // que fazer. A parada remota offline só será liberada depois do TB-38 parte 2 (sessão persistente).
    if (i.isValveOpen || i.confirmationUncertain) {
      return {
        tone: 'error',
        text: 'Sem conexão com a estação: a parada não pode ser enviada nem confirmada agora. Se a água estiver correndo, feche o registro no local.',
      };
    }
    return { tone: 'error', text: 'Estação offline. O acionamento remoto fica bloqueado por segurança.' };
  }
  if (i.otaActive) {
    return { tone: 'warning', text: 'Atualização de firmware em andamento. A válvula fica bloqueada até o fim.' };
  }
  if (i.confirmationUncertain && !i.isBusy) {
    return {
      tone: 'warning',
      text: 'A estação não confirmou o último comando. Envie uma parada; se não houver resposta, verifique energia e internet no local.',
    };
  }
  if (i.feedback && i.feedback.type !== 'success' && !i.isBusy) {
    return { tone: i.feedback.type, text: i.feedback.message };
  }
  // v5.72.0 (UX-01): sem latência na tela (dado de teste; continua no registro de diagnóstico).
  // Com a válvula aberta, o que importa é até quando ela rega.
  if (i.isValveOpen && !i.isBusy && i.valveEndsAtMs) {
    return {
      tone: 'success',
      text: `Regando até ${fmt(i.valveEndsAtMs)}${i.isLockedBySchedule ? ' (agenda)' : ''}.`,
    };
  }
  if (i.powerBlock && !i.isValveOpen && !i.isBusy) {
    return {
      tone: 'warning',
      text:
        i.powerBlock === 'battery'
          ? 'Estação na bateria: sem tomada, ela recusa ligar a válvula. As regas voltam quando a energia voltar.'
          : 'Sensor da tomada com defeito: por segurança, a estação recusa ligar a válvula.',
    };
  }
  if (i.lastConfirmation) {
    const c = i.lastConfirmation;
    return {
      tone: 'success',
      text:
        c.action === 'ligar'
          ? `Rega confirmada pela estação às ${fmt(c.atMs)}.`
          : c.late
            ? `Válvula fechada, confirmado pela estação às ${fmt(c.atMs)}, depois que a conexão voltou.`
            : `Válvula fechada, confirmado pela estação às ${fmt(c.atMs)}.`,
    };
  }
  return { tone: 'neutral', text: 'Cada comando é confirmado pela própria estação.' };
}
