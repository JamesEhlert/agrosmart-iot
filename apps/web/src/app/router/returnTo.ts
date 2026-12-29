/**
 * web 5.88.0 (WEB-DEEPLINK-01, auditoria do front de 21/12): link direto para uma página interna.
 *
 * Antes, quem abria `/charts` (ou qualquer página interna) sem sessão caía no login e, depois de
 * entrar, ia sempre para o Monitor: o destino se perdia. Agora o destino fica guardado na aba e a
 * pessoa volta a ele depois do login.
 *
 * Segurança (redirecionamento aberto): só é aceito um CAMINHO INTERNO da lista abaixo. Nada de
 * endereço completo, `//outro-site`, barra invertida ou caminho desconhecido. O valor guardado é
 * conferido de novo na hora de usar e vale por pouco tempo.
 */

/** Páginas internas que aceitam link direto (o Monitor é o destino padrão; a Sobre tem versão pública). */
export const RETURNABLE_PATHS: readonly string[] = ['/charts', '/readings', '/schedules', '/logs', '/settings', '/about', '/design'];
export const RETURN_TO_KEY = 'agro:return-to';
export const RETURN_TO_TTL_MS = 15 * 60_000;
const MAX_LENGTH = 200;

/** Devolve o destino limpo (caminho + consulta + âncora) ou `null` se não for um caminho interno aceito. */
export function sanitizeReturnTo(raw: unknown): string | null {
  if (typeof raw !== 'string' || raw.length === 0 || raw.length > MAX_LENGTH) return null;
  if (!raw.startsWith('/') || raw.startsWith('//') || raw.includes('\\')) return null;
  // Sem caracteres de controle nem espaços: um destino de verdade não tem nenhum dos dois.
  // eslint-disable-next-line no-control-regex -- barrar caracteres de controle é exatamente o objetivo
  if (/[\u0000-\u0020\u007f]/.test(raw)) return null;
  const pathname = raw.split(/[?#]/, 1)[0];
  return RETURNABLE_PATHS.includes(pathname) ? raw : null;
}

function store(): Storage | null {
  try {
    return globalThis.sessionStorage ?? null;
  } catch {
    return null;
  }
}

/** Guarda o destino pedido sem sessão. Destino recusado não guarda nada (e apaga o anterior). */
export function rememberReturnTo(raw: string, nowMs: number = Date.now(), storage: Storage | null = store()): boolean {
  const clean = sanitizeReturnTo(raw);
  try {
    if (!clean) {
      storage?.removeItem(RETURN_TO_KEY);
      return false;
    }
    storage?.setItem(RETURN_TO_KEY, JSON.stringify({ to: clean, at: nowMs }));
    return Boolean(storage);
  } catch {
    return false;
  }
}

/** Lê o destino guardado sem apagar (a tela apaga depois de navegar). */
export function peekReturnTo(nowMs: number = Date.now(), storage: Storage | null = store()): string | null {
  try {
    const raw = storage?.getItem(RETURN_TO_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { to?: unknown; at?: unknown };
    if (typeof parsed.at !== 'number' || nowMs - parsed.at > RETURN_TO_TTL_MS || nowMs < parsed.at - 60_000) return null;
    return sanitizeReturnTo(parsed.to);
  } catch {
    return null;
  }
}

export function clearReturnTo(storage: Storage | null = store()): void {
  try {
    storage?.removeItem(RETURN_TO_KEY);
  } catch {
    /* armazenamento indisponível: nada a apagar */
  }
}
