/**
 * web 5.88.0 (WEB-SESSION-CLEAN-01, auditoria do front de 21/12): o que a aba guarda de uma conta
 * não passa para a conta seguinte.
 *
 * Antes, depois de "Encerrar sessão", a `sessionStorage` da aba continuava com o registro de
 * diagnóstico, a marca "sem confirmação" da válvula (`agro:valve-unconfirmed:…`) e a escuta
 * guardada (`agro:valve-late-ack:…`): o convidado que entrava na mesma aba via o "Estado não
 * confirmado" do titular.
 *
 * Duas regras:
 *  1. Ao sair pelo botão, apagam-se o registro de diagnóstico e as escutas guardadas.
 *  2. Ao entrar, a aba compara quem entrou com quem estava antes (`adoptSessionOwner`). Se mudou,
 *     apaga também as marcas da válvula. A mesma conta que volta mantém a marca: ela é uma
 *     cautela de segurança (bloqueia novos inícios até uma parada confirmada).
 *
 * O dono fica guardado como uma impressão digital curta (não dá para voltar dela ao UID).
 */

/** Chaves que pertencem à conta que estava na aba. */
export const VALVE_UNCONFIRMED_PREFIX = 'agro:valve-unconfirmed:';
export const VALVE_LATE_ACK_PREFIX = 'agro:valve-late-ack:';
const OWNER_KEY = 'agro:session-owner';

function sessionStore(): Storage | null {
  try {
    return globalThis.sessionStorage ?? null;
  } catch {
    return null;
  }
}

/** Apaga da aba todas as chaves que começam com um dos prefixos. Devolve quantas apagou. */
export function purgeSessionKeys(prefixes: readonly string[], storage: Storage | null = sessionStore()): number {
  if (!storage) return 0;
  try {
    const doomed: string[] = [];
    for (let i = 0; i < storage.length; i += 1) {
      const key = storage.key(i);
      if (key && prefixes.some((p) => key.startsWith(p))) doomed.push(key);
    }
    for (const key of doomed) storage.removeItem(key);
    return doomed.length;
  } catch {
    return 0;
  }
}

/** Impressão digital curta de quem está na aba (FNV-1a de 32 bits; não é segredo nem identificador). */
export function ownerFingerprint(uid: string, demoSessionId: string | null | undefined): string {
  const text = `${uid.trim()}|${(demoSessionId ?? '').trim()}`;
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(16).padStart(8, '0');
}

export type SessionOwnerChange = 'first' | 'same' | 'changed';

/**
 * Registra quem entrou na aba e diz se é outra conta. Não apaga nada: quem chama decide (o
 * provedor de sessão limpa as marcas da válvula e o diagnóstico quando vem 'changed').
 */
export function adoptSessionOwner(
  uid: string,
  demoSessionId: string | null | undefined,
  storage: Storage | null = sessionStore(),
): SessionOwnerChange {
  const next = ownerFingerprint(uid, demoSessionId);
  if (!storage) return 'first';
  try {
    const previous = storage.getItem(OWNER_KEY);
    if (previous === next) return 'same';
    storage.setItem(OWNER_KEY, next);
    return previous ? 'changed' : 'first';
  } catch {
    return 'first';
  }
}
