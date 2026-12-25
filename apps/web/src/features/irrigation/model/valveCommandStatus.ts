/**
 * ARQUIVO: src/features/irrigation/model/valveCommandStatus.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.81.3 (WEB-NOW-UNCERT-01, auditoria externa de 12/12, achado F01)
 * PROPÓSITO: Um estado do comando da válvula por estação, para TODA a tela.
 *
 * O card da irrigação (`useValveControl`) é o único que envia comandos e decide se há dúvida.
 * Antes, só ele sabia disso: o topo do Monitor ("Agora na estação") lia só o Firestore e podia
 * dizer "Tudo certo / Fechada" enquanto o card dizia "Estado não confirmado". Aqui o card publica
 * o que sabe (enviando/aguardando, sem confirmação) e qualquer parte da tela lê, sem chamar o hook
 * de comando uma segunda vez (o que duplicaria ouvintes e poderia duplicar envios).
 *
 * A marca "sem confirmação" continua na `sessionStorage` (chave de sempre), então sobrevive à
 * troca de tela e ao recarregar a aba: o topo já nasce em dúvida, antes mesmo do card montar.
 */
import { useSyncExternalStore } from 'react';
import { VALVE_LATE_ACK_PREFIX, VALVE_UNCONFIRMED_PREFIX, purgeSessionKeys } from '../../../shared/lib/sessionScopedStorage';

export type ValveCommandAction = 'on' | 'off';

export interface ValveCommandStatus {
  /** Comando a caminho ou aguardando a estação (ainda dentro do prazo de 20 s). */
  busyAction: ValveCommandAction | null;
  /** A estação não confirmou o último comando: o estado real da válvula é desconhecido. */
  uncertain: boolean;
}

const storageKey = (deviceId: string) => `${VALVE_UNCONFIRMED_PREFIX}${deviceId}`;

const uncertainDevices = new Set<string>();
const busyByDevice = new Map<string, ValveCommandAction>();
const listeners = new Set<() => void>();
const snapshots = new Map<string, ValveCommandStatus>();
const IDLE: ValveCommandStatus = Object.freeze({ busyAction: null, uncertain: false }) as ValveCommandStatus;

function notify(): void {
  for (const l of [...listeners]) l();
}

/** Lê a marca "sem confirmação" (memória ou aba recarregada). */
export function readUncertainty(deviceId: string): boolean {
  try {
    return uncertainDevices.has(deviceId) || globalThis.sessionStorage?.getItem(storageKey(deviceId)) === '1';
  } catch {
    return uncertainDevices.has(deviceId);
  }
}

/** Grava a marca "sem confirmação" e avisa a tela inteira. */
export function storeUncertainty(deviceId: string, value: boolean): void {
  if (value) uncertainDevices.add(deviceId);
  else uncertainDevices.delete(deviceId);
  try {
    if (value) globalThis.sessionStorage?.setItem(storageKey(deviceId), '1');
    else globalThis.sessionStorage?.removeItem(storageKey(deviceId));
  } catch {
    /* Armazenamento indisponível: fica o estado conservador em memória. */
  }
  notify();
}

/** O card da irrigação avisa que um comando está a caminho (ou que a espera acabou: `null`). */
export function setValveCommandBusy(deviceId: string, action: ValveCommandAction | null): void {
  const before = busyByDevice.get(deviceId) ?? null;
  if (before === action) return;
  if (action) busyByDevice.set(deviceId, action);
  else busyByDevice.delete(deviceId);
  notify();
}

/** Foto estável (mesmo objeto enquanto nada muda), como o `useSyncExternalStore` exige. */
export function getValveCommandStatus(deviceId: string | null | undefined): ValveCommandStatus {
  if (!deviceId) return IDLE;
  const busyAction = busyByDevice.get(deviceId) ?? null;
  const uncertain = readUncertainty(deviceId);
  const prev = snapshots.get(deviceId);
  if (prev && prev.busyAction === busyAction && prev.uncertain === uncertain) return prev;
  const next: ValveCommandStatus = { busyAction, uncertain };
  snapshots.set(deviceId, next);
  return next;
}

export function subscribeValveCommandStatus(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Estado do comando da estação para qualquer parte da tela (só leitura). */
export function useValveCommandStatus(deviceId: string | null | undefined): ValveCommandStatus {
  return useSyncExternalStore(
    subscribeValveCommandStatus,
    () => getValveCommandStatus(deviceId),
    () => IDLE,
  );
}

/**
 * web 5.88.0 (WEB-SESSION-CLEAN-01): outra conta entrou na aba. As marcas "sem confirmação" e os
 * comandos em andamento da conta anterior saem da memória e da `sessionStorage`.
 */
export function forgetValveCommandStatusOfPreviousOwner(): void {
  uncertainDevices.clear();
  busyByDevice.clear();
  snapshots.clear();
  purgeSessionKeys([VALVE_UNCONFIRMED_PREFIX, VALVE_LATE_ACK_PREFIX]);
  notify();
}

/** Só para testes: volta ao estado inicial (memória; a sessionStorage fica com o teste). */
export function resetValveCommandStatusForTests(): void {
  uncertainDevices.clear();
  busyByDevice.clear();
  snapshots.clear();
  notify();
}
