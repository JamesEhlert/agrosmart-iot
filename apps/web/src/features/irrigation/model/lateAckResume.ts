/**
 * ARQUIVO: src/features/irrigation/model/lateAckResume.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.87.0 (WEB-NAV-ACK-01, auditoria do front de 21/12: a escuta também é guardada quando a
 *         pessoa sai da tela DURANTE a espera); v5.82.0 (WEB-LATE-ACK-02, auditoria externa de 12/12, achado F02)
 * PROPÓSITO: Retomar a escuta tardia da confirmação depois de recarregar a aba.
 *
 * Desde a 5.81.2 (WEB-LATE-ACK-01), quando a estação não responde em 20 s e o servidor aceitou o
 * comando, a tela continua escutando o MESMO `command_id` por até 65 min. Só a marca "sem
 * confirmação" ficava na `sessionStorage`: recarregar a aba (ou voltar de outra tela) mantinha o
 * aviso, mas a escuta se perdia, e a confirmação real que chegasse depois nunca limpava o aviso.
 *
 * Aqui fica guardado o comando que está sendo escutado, ligado a:
 * - estação (`deviceId`), ação e validade da escuta (`untilMs`);
 * - dono da sessão: UID + sessão de convidado (`demo_sid`). Todos os convidados usam a mesma conta
 *   Demo, então só o UID não separa um convidado do seguinte.
 *
 * Regras: retomar só ESCUTA (nunca reenvia o pedido); registro de outro dono, de outra estação,
 * vencido ou malformado é apagado ao ser lido. Fica na `sessionStorage` (some ao fechar a aba).
 */
import { VALVE_LATE_ACK_PREFIX } from '../../../shared/lib/sessionScopedStorage';
import type { ValveCommandAction } from './valveCommandStatus';

export interface PendingLateAck {
  v: 1;
  deviceId: string;
  commandId: string;
  action: ValveCommandAction;
  owner: string;
  untilMs: number;
  /**
   * web 5.87.0 (WEB-NAV-ACK-01): a espera foi interrompida porque a pessoa saiu da tela (ou trocou de
   * estação), não porque a estação demorou. `sentAtMs` = quando o pedido saiu. Campos opcionais: um
   * registro antigo (sem eles) continua valendo.
   */
  leftScreen?: boolean;
  sentAtMs?: number;
}

const storageKey = (deviceId: string) => `${VALVE_LATE_ACK_PREFIX}${deviceId}`;

/** Dono da escuta: o mesmo navegador pode trocar de conta ou de passe de convidado. */
export function lateAckOwner(uid: string | null | undefined, demoSessionId: string | null | undefined): string | null {
  const u = (uid ?? '').trim();
  if (!u) return null;
  return `${u}|${(demoSessionId ?? '').trim()}`;
}

function storage(): Storage | null {
  try {
    return globalThis.sessionStorage ?? null;
  } catch {
    return null;
  }
}

export function savePendingLateAck(p: PendingLateAck): void {
  try {
    storage()?.setItem(storageKey(p.deviceId), JSON.stringify(p));
  } catch {
    /* Sem armazenamento: a escuta vale só enquanto a tela estiver aberta (comportamento da 5.81.2). */
  }
}

export function clearPendingLateAck(deviceId: string): void {
  try {
    storage()?.removeItem(storageKey(deviceId));
  } catch {
    /* nada a limpar */
  }
}

function isValid(x: unknown): x is PendingLateAck {
  if (!x || typeof x !== 'object') return false;
  const o = x as Record<string, unknown>;
  return (
    o.v === 1 &&
    typeof o.deviceId === 'string' &&
    o.deviceId.length > 0 &&
    typeof o.commandId === 'string' &&
    o.commandId.length > 0 &&
    o.commandId.length <= 128 &&
    (o.action === 'on' || o.action === 'off') &&
    typeof o.owner === 'string' &&
    o.owner.length > 0 &&
    typeof o.untilMs === 'number' &&
    Number.isFinite(o.untilMs) &&
    (o.leftScreen === undefined || typeof o.leftScreen === 'boolean') &&
    (o.sentAtMs === undefined || (typeof o.sentAtMs === 'number' && Number.isFinite(o.sentAtMs)))
  );
}

/**
 * Lê a escuta guardada para esta estação e este dono. Qualquer coisa que não sirva (outro dono,
 * outra estação, vencida, malformada) é apagada e devolve `null`.
 */
export function loadPendingLateAck(
  deviceId: string,
  owner: string | null,
  nowMs: number = Date.now(),
): PendingLateAck | null {
  const st = storage();
  // Sem dono ainda (login carregando): não decide nada e não apaga.
  if (!st || !deviceId || !owner) return null;
  let raw: string | null = null;
  try {
    raw = st.getItem(storageKey(deviceId));
  } catch {
    return null;
  }
  if (!raw) return null;
  let parsed: unknown = null;
  try {
    parsed = JSON.parse(raw);
  } catch {
    parsed = null;
  }
  if (!isValid(parsed) || parsed.deviceId !== deviceId || parsed.owner !== owner || parsed.untilMs <= nowMs) {
    clearPendingLateAck(deviceId);
    return null;
  }
  return parsed;
}
