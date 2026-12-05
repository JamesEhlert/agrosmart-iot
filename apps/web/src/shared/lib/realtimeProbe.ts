/**
 * =====================================================================================
 * ARQUIVO: src/shared/lib/realtimeProbe.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.56.1
 * PROPÓSITO: Instrumentação para o caso de 03/12/2026: o convidado (outro navegador e
 *            outra rede) enviava comandos pela API da AWS normalmente, mas a tela dele não
 *            recebia NENHUMA atualização em tempo real do Firestore. Sem registro do
 *            navegador dele, não dá para provar a causa. Aqui ficam dois sensores baratos
 *            (nenhuma leitura extra no banco):
 *  1. Avisos e erros do próprio SDK do Firebase (ex.: "Could not reach Cloud Firestore
 *     backend", transporte do canal Listen com erro) vão para o registro de diagnóstico.
 *  2. Sondagem de sincronia: `onSnapshotsInSync` dispara quando os ouvintes recebem dados
 *     do servidor. Registra o primeiro instante, a cadência e um AVISO se ficar 20 s sem
 *     nenhuma sincronia depois do login (canal em tempo real mudo).
 * =====================================================================================
 */
import { onLog } from 'firebase/app';
import { onSnapshotsInSync, type Firestore } from 'firebase/firestore';
import { logWebDiagnostic } from './diagnostics';

export const SDK_LOG_DEDUPE_MS = 30_000;
export const SYNC_SILENCE_WARN_MS = 20_000;
export const SYNC_LOG_EVERY_MS = 60_000;

/** Formato do aviso entregue pelo `onLog` do Firebase (tipo não exportado pelo pacote). */
export interface SdkLogEntry {
  level: string;
  message: string;
  type: string;
  args?: unknown[];
}

/** Chave de deduplicação: o mesmo aviso do SDK repetido em rajada vira 1 registro + contagem. */
export function sdkLogKey(p: Pick<SdkLogEntry, 'type' | 'message'>): string {
  return `${p.type}|${String(p.message).replace(/\d+/g, '#').slice(0, 120)}`;
}

let sdkCaptureStarted = false;
export function startFirebaseSdkLogCapture(now: () => number = Date.now): void {
  if (sdkCaptureStarted) return;
  sdkCaptureStarted = true;
  const seen = new Map<string, { at: number; suppressed: number }>();
  try {
    onLog((p: SdkLogEntry) => {
      const key = sdkLogKey(p);
      const t = now();
      const prev = seen.get(key);
      if (prev && t - prev.at < SDK_LOG_DEDUPE_MS) {
        prev.suppressed += 1;
        return;
      }
      seen.set(key, { at: t, suppressed: 0 });
      logWebDiagnostic(p.level === 'error' ? 'ERROR' : 'WARN', 'firebase.sdk_log', {
        sdk: p.type,
        sdk_level: p.level,
        message: String(p.message).slice(0, 240),
        suppressed_since_last: prev?.suppressed ?? 0,
      });
    }, { level: 'warn' });
  } catch {
    // sem captura: segue normalmente
  }
}

let probeStop: (() => void) | null = null;
/** Liga a sondagem (uma vez por sessão autenticada). Devolve a função que desliga. */
export function startRealtimeProbe(db: Firestore, now: () => number = Date.now): () => void {
  if (probeStop) return probeStop;
  const startedAt = now();
  let firstSyncAt: number | null = null;
  let syncs = 0;
  let lastLoggedAt = 0;
  let lastSyncAt: number | null = null;
  let unsub: () => void = () => undefined;
  try {
    unsub = onSnapshotsInSync(db, () => {
      const t = now();
      syncs += 1;
      lastSyncAt = t;
      if (firstSyncAt === null) {
        firstSyncAt = t;
        logWebDiagnostic('INFO', 'firestore.sync.first', { elapsed_ms: t - startedAt });
        lastLoggedAt = t;
        return;
      }
      if (t - lastLoggedAt >= SYNC_LOG_EVERY_MS) {
        logWebDiagnostic('DEBUG', 'firestore.sync.alive', { syncs, since_start_s: Math.round((t - startedAt) / 1000) });
        lastLoggedAt = t;
      }
    });
  } catch {
    // ignore
  }
  const timer = globalThis.setTimeout(() => {
    if (firstSyncAt === null) {
      logWebDiagnostic('WARN', 'firestore.sync.silent', {
        elapsed_ms: now() - startedAt,
        note: 'nenhuma sincronia em tempo real com o servidor desde o login (canal possivelmente bloqueado)',
      });
    }
  }, SYNC_SILENCE_WARN_MS);
  const onVisible = () => {
    if (typeof document !== 'undefined' && document.visibilityState === 'visible') {
      logWebDiagnostic('DEBUG', 'firestore.sync.on_resume', {
        syncs,
        last_sync_age_s: lastSyncAt === null ? null : Math.round((now() - lastSyncAt) / 1000),
      });
    }
  };
  if (typeof document !== 'undefined') document.addEventListener('visibilitychange', onVisible);
  probeStop = () => {
    globalThis.clearTimeout(timer);
    unsub();
    if (typeof document !== 'undefined') document.removeEventListener('visibilitychange', onVisible);
    probeStop = null;
  };
  return probeStop;
}
