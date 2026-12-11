/**
 * =====================================================================================
 * ARQUIVO: src/shared/lib/userFacingError.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.75.0 (SEC-UI-02)
 * PROPÓSITO: Texto de erro que pode ir para a tela. Antes, ~20 telas mostravam `err.message`
 *            cru: erros do Firestore em inglês ("Missing or insufficient permissions"), do
 *            navegador ("Failed to fetch") ou com detalhes internos, também para o convidado.
 *
 *   Regras:
 *   - Erro da nossa API (`ApiException`): a mensagem já é escrita para a pessoa pelo servidor.
 *   - Erro do Firebase (tem `code`): frase em português por código; nunca a mensagem original.
 *   - Falha de rede do navegador: frase de "sem conexão".
 *   - Erro nosso em português (validação do próprio site): passa, se não parecer técnico.
 *   - Qualquer outra coisa: o texto padrão da tela (`fallback`).
 *   O detalhe técnico continua no registro de diagnóstico (quem chama já registra).
 * =====================================================================================
 */
import { ApiException } from '../api/httpClient';

const FIREBASE_MESSAGES: Record<string, string> = {
  'permission-denied': 'Você não tem permissão para fazer isso.',
  unauthenticated: 'Sua sessão expirou. Entre de novo.',
  unavailable: 'Sem conexão com o banco de dados agora. Confira a internet e tente de novo.',
  'deadline-exceeded': 'O banco de dados demorou para responder. Tente de novo.',
  'resource-exhausted': 'Muitas operações seguidas. Aguarde um pouco e tente de novo.',
  'not-found': 'Esse item não existe mais. Atualize a página.',
  'already-exists': 'Esse item já existe.',
  'failed-precondition': 'Os dados mudaram enquanto você editava. Atualize a página e tente de novo.',
  aborted: 'A operação foi interrompida. Tente de novo.',
  'invalid-argument': 'Algum valor não foi aceito. Confira os campos e tente de novo.',
  cancelled: 'A operação foi cancelada.',
};

export const NETWORK_ERROR_MESSAGE = 'Sem conexão com a internet agora. Confira a rede e tente de novo.';

/** Sinais de mensagem técnica (inglês de biblioteca, nomes internos, pilha, endereços). */
const TECHNICAL_HINTS =
  /firebase|firestore|dynamo|lambda|\bhttps?:|status code|\b[A-Z][a-zA-Z]*Error\b|exception|undefined|null\b|stack|\bat\s+\S+\s*\(|missing or insufficient|failed to fetch|networkerror|load failed|permission|token|json|unexpected/i;

function firebaseCode(err: unknown): string | null {
  const code = (err as { code?: unknown } | null)?.code;
  if (typeof code !== 'string') return null;
  // "permission-denied" ou "firestore/permission-denied"
  const last = code.split('/').pop() ?? '';
  return /^[a-z-]+$/.test(last) ? last : null;
}

export function userFacingError(err: unknown, fallback: string): string {
  if (err instanceof ApiException) {
    if (err.statusCode === 401) return 'Sua sessão expirou. Entre de novo.';
    const m = (err.message || '').trim();
    return m && !TECHNICAL_HINTS.test(m) ? m : fallback;
  }
  if (err instanceof DOMException && err.name === 'AbortError') return 'A operação foi cancelada.';
  const code = firebaseCode(err);
  if (code && FIREBASE_MESSAGES[code]) return FIREBASE_MESSAGES[code];
  if (err instanceof TypeError) return NETWORK_ERROR_MESSAGE;
  if (err instanceof Error) {
    const m = (err.message || '').trim();
    if (/failed to fetch|networkerror|load failed|network request failed/i.test(m)) return NETWORK_ERROR_MESSAGE;
    if (m && m.length <= 220 && !TECHNICAL_HINTS.test(m)) return m;
  }
  return fallback;
}
