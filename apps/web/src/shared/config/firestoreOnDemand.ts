/**
 * ARQUIVO: src/shared/config/firestoreOnDemand.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.89.0 (WEB-PERF-03)
 * PROPÓSITO: Porta única para o Firestore em código que roda ANTES do login (sessão e entrada).
 *            Este arquivo não importa `firebase/firestore`; ele só sabe buscá-lo quando preciso.
 *
 * Quando o download começa:
 *  - navegador que já teve sessão: na abertura da página, junto com a restauração do login
 *    (nada fica mais lento para quem volta);
 *  - tela de login: 2,5 s depois, com o navegador ocioso, para o clique em "entrar" não esperar;
 *  - página Sobre pública: nunca.
 */
import { lazyModule } from '../lib/lazyModule';

export const loadFirestore = lazyModule(() => import('./firestoreKit'));

/** Marca neste navegador que já houve sessão. Guarda só "1": nenhum dado de quem entrou. */
export const HAD_SESSION_KEY = 'agro:had-session';

function localStore(): Storage | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

export function rememberHadSession(storage: Storage | null = localStore()): void {
  try {
    storage?.setItem(HAD_SESSION_KEY, '1');
  } catch { /* sem armazenamento: só perde o adiantamento */ }
}

export function forgetHadSession(storage: Storage | null = localStore()): void {
  try {
    storage?.removeItem(HAD_SESSION_KEY);
  } catch { /* idem */ }
}

export function hadSession(storage: Storage | null = localStore()): boolean {
  try {
    return storage?.getItem(HAD_SESSION_KEY) === '1';
  } catch {
    return false;
  }
}

/** Começa a baixar sem esperar o resultado; falha aqui é silenciosa (quem precisar tenta de novo). */
export function warmUpFirestore(load: () => Promise<unknown> = loadFirestore): void {
  load().catch(() => undefined);
}

/** Na abertura da página: adianta o download só para o navegador que já teve sessão. */
export function warmUpFirestoreIfReturning(
  storage: Storage | null = localStore(),
  load: () => Promise<unknown> = loadFirestore,
): boolean {
  if (!hadSession(storage)) return false;
  warmUpFirestore(load);
  return true;
}

/** Espera, na tela de login, antes de adiantar o download (a primeira pintura vem antes). */
export const LOGIN_WARM_UP_DELAY_MS = 2500;

/**
 * Na tela de login: adianta o download depois do atraso E com o navegador ocioso, para não disputar
 * rede nem processador com a primeira pintura. Devolve como cancelar (quem sai da tela antes).
 */
export function warmUpFirestoreWhenIdle(
  load: () => Promise<unknown> = loadFirestore,
  delayMs = LOGIN_WARM_UP_DELAY_MS,
): () => void {
  const w = globalThis as typeof globalThis & {
    requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
    cancelIdleCallback?: (id: number) => void;
  };
  let idleId: number | null = null;
  const timer = globalThis.setTimeout(() => {
    if (typeof w.requestIdleCallback === 'function') {
      idleId = w.requestIdleCallback(() => warmUpFirestore(load), { timeout: 4000 });
    } else {
      warmUpFirestore(load);
    }
  }, delayMs);
  return () => {
    globalThis.clearTimeout(timer);
    if (idleId !== null) w.cancelIdleCallback?.(idleId);
  };
}
