/**
 * ARQUIVO: src/shared/lib/lazyModule.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.89.0 (WEB-PERF-03)
 * PROPÓSITO: Carregar um pedaço do site só quando ele é preciso, uma vez só, e saber o que fazer
 *            quando o arquivo não vem. O site é publicado em arquivos com o nome trocado a cada
 *            versão; uma aba aberta antes da publicação pede um arquivo que já não existe. Nesse
 *            caso a página se recarrega UMA vez (no máximo uma a cada 60 s) para pegar a versão nova.
 *            Veio de `app/router/lazyPages.ts` (v5.43.0) para servir também ao Firestore sob demanda.
 */
const CHUNK_ERROR = /dynamically imported module|Importing a module script failed|error loading dynamically|Failed to fetch/i;
const RELOAD_KEY = 'agrosmart.chunkReloadAt';

export function shouldReloadForChunkError(err: unknown, now: number, lastReloadAt: number | null): boolean {
  const msg = err instanceof Error ? `${err.name} ${err.message}` : String(err);
  return CHUNK_ERROR.test(msg) && (lastReloadAt === null || now - lastReloadAt > 60_000);
}

export function reloadOnceIfStale(err: unknown): void {
  try {
    const last = Number(sessionStorage.getItem(RELOAD_KEY)) || null;
    if (shouldReloadForChunkError(err, Date.now(), last)) {
      sessionStorage.setItem(RELOAD_KEY, String(Date.now()));
      window.location.reload();
    }
  } catch { /* sessionStorage indisponível: a tela de erro aparece normalmente */ }
}

/**
 * Devolve uma função que carrega o módulo uma vez e reaproveita a mesma promessa. Se o
 * carregamento falhar, a próxima chamada tenta de novo (a falha não fica guardada).
 */
export function lazyModule<T>(load: () => Promise<T>): () => Promise<T> {
  let pending: Promise<T> | null = null;
  return () => {
    if (!pending) {
      pending = load().catch((err) => {
        pending = null;
        throw err;
      });
    }
    return pending;
  };
}
