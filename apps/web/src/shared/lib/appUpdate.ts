/**
 * =====================================================================================
 * ARQUIVO: src/shared/lib/appUpdate.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.52.0
 * PROPÓSITO: Descobrir se há uma publicação nova do site enquanto a aba está aberta.
 *            O build grava `/version.json` ({ version, build_utc }); a aba compara com a
 *            própria versão (injetada no bundle) e, se mudou, mostra o aviso "Atualizar".
 *            Motivo (01/12): uma aba aberta antes do deploy da 5.51.0 continuou horas na
 *            5.50.0 sem o usuário saber.
 * REGRAS:
 * - Nunca recarrega sozinho: quem decide é a pessoa (pode estar no meio de um formulário).
 * - Lê só um arquivo público e estático do próprio site (mesma origem, sem credenciais).
 * - Resposta inválida, HTML (rota desconhecida) ou falha de rede = "sem novidade".
 * =====================================================================================
 */
// web 5.89.0 (WEB-PERF-02): `zod/mini`, a variante funcional do Zod 4. Valida igual e pesa ≈ 1/4 na primeira tela.
import * as z from 'zod/mini';

export const VERSION_FILE = '/version.json';
/** Verificação periódica com a aba visível. */
export const CHECK_INTERVAL_MS = 15 * 60_000;
/** Intervalo mínimo entre duas verificações (voltar à aba várias vezes não gera rajada). */
export const MIN_GAP_MS = 60_000;
/** Primeira verificação depois de abrir (a página pode ter vindo do cache do navegador). */
export const FIRST_CHECK_DELAY_MS = 10_000;
const FETCH_TIMEOUT_MS = 8_000;

const RemoteBuildSchema = z.object({
  version: z.string().check(z.regex(/^\d{1,3}\.\d{1,3}\.\d{1,3}$/)),
  build_utc: z.string().check(z.minLength(10), z.maxLength(40)),
});
export type RemoteBuild = z.infer<typeof RemoteBuildSchema>;

export interface LocalBuild {
  version: string;
  buildUtc: string;
}

export function parseRemoteBuild(raw: unknown): RemoteBuild | null {
  const r = RemoteBuildSchema.safeParse(raw);
  return r.success ? r.data : null;
}

/** true = o servidor tem outra publicação (versão OU build diferente). Em desenvolvimento, nunca. */
export function isDifferentBuild(local: LocalBuild, remote: RemoteBuild | null): boolean {
  if (!remote || local.buildUtc === 'dev' || !local.buildUtc) return false;
  return remote.version !== local.version || remote.build_utc !== local.buildUtc;
}

/** Pode verificar agora? `force` ignora o intervalo mínimo (ex.: primeira verificação). */
export function shouldCheck(now: number, lastCheckAt: number | null, force = false): boolean {
  return force || lastCheckAt === null || now - lastCheckAt >= MIN_GAP_MS;
}

type FetchLike = (input: string, init?: RequestInit) => Promise<Pick<Response, 'ok' | 'json'>>;

/** Lê `/version.json` sem cache. Qualquer falha devolve null (nunca lança). */
export async function fetchRemoteBuild(fetchImpl: FetchLike = fetch, now: number = Date.now()): Promise<RemoteBuild | null> {
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), FETCH_TIMEOUT_MS) : null;
  try {
    const res = await fetchImpl(`${VERSION_FILE}?t=${now}`, {
      cache: 'no-store',
      credentials: 'omit',
      signal: ctrl?.signal,
    });
    if (!res.ok) return null;
    return parseRemoteBuild(await res.json());
  } catch {
    return null;
  } finally {
    if (timer) clearTimeout(timer);
  }
}
