/**
 * ARQUIVO: src/features/firmware-update/model/otaLiveness.ts — v5.61.0 (2026-12-07 UTC)
 * v5.61.0: prontidão da estação para OTA (`otaStationReadiness`) e trava de envio.
 * OTA "em andamento" COM PRAZO. Antes, `ota_status.in_progress` sem resposta da estação deixava
 * o painel girando para sempre na etapa 1 e travava a válvula na tela (caso real de 06/12: o
 * pedido foi enviado enquanto a estação reiniciava; a mensagem MQTT se perdeu e nunca chegou o
 * `received`). O servidor já soltava a trava em 5 min (`expires_epoch` da SendCommand); o site
 * não olhava esse prazo.
 *
 * Prazos (conservadores, acima do pior caso do firmware):
 *  - pedido (pending/received): `expires_epoch` da SendCommand (5 min) ou 5 min do último sinal;
 *  - download (started): 15 min do último sinal (3 tentativas x 3 min + esperas);
 *  - reinício/verificação: 15 min do último sinal (o self-test da placa tem prazo de 10 min).
 * Passado o prazo, o OTA é tratado como "sem resposta": o painel mostra erro e libera o botão,
 * e a válvula volta a ser controlável. Nada é gravado no Firestore pelo site.
 */
import type { DeviceOtaStatus } from '../../devices/model/device.types';

export const OTA_REQUEST_FALLBACK_MS = 5 * 60_000;
export const OTA_PHASE_TIMEOUT_MS = 15 * 60_000;

export type OtaPhase = 'request' | 'download' | 'reboot' | 'none';

type OtaLike = Pick<
  DeviceOtaStatus,
  'inProgress' | 'awaitingReboot' | 'status' | 'reason' | 'updatedAt'
> & { startedEpoch?: number | null; expiresEpoch?: number | null };

export function otaPhase(o: OtaLike | null | undefined): OtaPhase {
  if (!o) return 'none';
  const st = (o.status ?? '').trim().toLowerCase();
  const reason = (o.reason ?? '').trim().toLowerCase();
  if (st === 'verifying' || st === 'rebooting' || o.awaitingReboot) return 'reboot';
  if (st === 'done' && reason === 'ota_rebooting') return 'reboot';
  if (st === 'started') return 'download';
  if (st === 'pending' || st === 'received') return 'request';
  if (o.inProgress && !st) return 'request';
  return 'none';
}

function lastSignalMs(o: OtaLike): number | null {
  const upd = o.updatedAt instanceof Date ? o.updatedAt.getTime() : NaN;
  if (Number.isFinite(upd)) return upd;
  const started = typeof o.startedEpoch === 'number' && o.startedEpoch > 0 ? o.startedEpoch * 1000 : NaN;
  return Number.isFinite(started) ? started : null;
}

/** Momento (ms) em que a etapa atual expira; null se não há etapa ativa ou não dá para saber. */
export function otaDeadlineMs(o: OtaLike | null | undefined): number | null {
  if (!o) return null;
  const phase = otaPhase(o);
  if (phase === 'none') return null;
  if (phase === 'request' && typeof o.expiresEpoch === 'number' && o.expiresEpoch > 0) {
    return o.expiresEpoch * 1000;
  }
  const base = lastSignalMs(o);
  if (base === null) return null;
  return base + (phase === 'request' ? OTA_REQUEST_FALLBACK_MS : OTA_PHASE_TIMEOUT_MS);
}

/** true quando há uma etapa "em andamento" cujo prazo já passou (estação sem resposta). */
export function isOtaStale(o: OtaLike | null | undefined, nowMs: number): boolean {
  const deadline = otaDeadlineMs(o);
  return deadline !== null && nowMs > deadline;
}

/** OTA realmente em andamento: há etapa ativa e ela ainda está dentro do prazo. */
export function isOtaEffectivelyActive(o: OtaLike | null | undefined, nowMs: number): boolean {
  if (!o) return false;
  if (otaPhase(o) === 'none') return false;
  return !isOtaStale(o, nowMs);
}

/** Passo do stepper (1..4) correspondente à etapa. */
export function otaPhaseStep(phase: OtaPhase): number {
  return phase === 'request' ? 1 : phase === 'download' ? 2 : phase === 'reboot' ? 3 : 0;
}

// =====================================================================================
// v5.61.0 (WEB-49): prontidão da estação para receber um OTA. Mesma regra da SendCommand
// v5.39.0 (que recusa com 409 `ota_station_offline`/`ota_station_starting`): o site só
// habilita o botão quando o servidor também aceitaria. Caso real de 06/12: o pedido saiu
// 26 s depois de a estação voltar de um reinício e se perdeu no reinício seguinte.
// =====================================================================================
export const OTA_READY_BIRTH_GRACE_MS = 30_000;
export const OTA_READY_MIN_UPTIME_MS = 30_000;

export interface OtaReadiness {
  ready: boolean;
  reason: 'offline' | 'starting' | null;
  /** Quando (ms) a estação deve ficar pronta, se o motivo é "acabou de ligar". */
  readyAtMs: number | null;
}

interface ReadinessInput {
  isOnline: boolean;
  connectionKind?: string | null;
  connectionUpdatedAt?: Date | null;
  uptimeMs?: number | null;
}

export function otaStationReadiness(d: ReadinessInput, nowMs: number): OtaReadiness {
  if (!d.isOnline) return { ready: false, reason: 'offline', readyAtMs: null };
  const upd = d.connectionUpdatedAt instanceof Date ? d.connectionUpdatedAt.getTime() : NaN;
  if (!Number.isFinite(upd)) return { ready: true, reason: null, readyAtMs: null };
  const age = Math.max(0, nowMs - upd);
  let readyAt = 0;
  if ((d.connectionKind ?? '').toLowerCase() === 'birth' && age < OTA_READY_BIRTH_GRACE_MS) {
    readyAt = Math.max(readyAt, upd + OTA_READY_BIRTH_GRACE_MS);
  }
  if (typeof d.uptimeMs === 'number' && d.uptimeMs >= 0 && d.uptimeMs + age < OTA_READY_MIN_UPTIME_MS) {
    readyAt = Math.max(readyAt, upd + (OTA_READY_MIN_UPTIME_MS - d.uptimeMs));
  }
  return readyAt > nowMs
    ? { ready: false, reason: 'starting', readyAtMs: readyAt }
    : { ready: true, reason: null, readyAtMs: null };
}

/** v5.61.0 (WEB-48): depois de um envio aceito, o botão fica travado por este tempo mesmo que o
 *  Firestore ainda não tenha mostrado o pedido (evita o 2º clique "porque nada mudou"). */
export const OTA_SEND_LOCK_MS = 20_000;
