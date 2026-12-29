/**
 * ARQUIVO: src/shared/lib/sdkLogCapture.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.89.0 (separado de `realtimeProbe.ts`, WEB-PERF-03); regra de v5.56.1
 * PROPÓSITO: Avisos e erros do próprio SDK do Firebase (ex.: "Could not reach Cloud Firestore
 *            backend") vão para o registro de diagnóstico. Usa só `firebase/app`, por isso pode
 *            ligar na abertura da página sem trazer a biblioteca do Firestore.
 */
import { onLog } from 'firebase/app';
import { logWebDiagnostic } from './diagnostics';

export const SDK_LOG_DEDUPE_MS = 30_000;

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
