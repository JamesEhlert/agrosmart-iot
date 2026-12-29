/**
 * ARQUIVO: src/shared/config/loginDefaults.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.89.0 (WEB-LOGIN-GUEST-01)
 * PROPÓSITO: Em qual aba a tela de login abre. Desde a 5.89.0 abre em "Convidado" (decisão do
 *            titular em 25/12/2026, pelos prints de antes e depois): quem chega pelo portfólio é
 *            visitante, e o titular é uma pessoa só.
 *
 * Para voltar ao de antes (abrir em "Titular", com a aba dele à esquerda) basta trocar
 * `DEFAULT_LOGIN_TAB` para 'operator': nenhuma outra linha muda. Só muda a aba que vem aberta e a
 * ordem das duas abas; nenhuma permissão, comando ou dado depende desta escolha.
 */
export type LoginTab = 'operator' | 'demo_token';

export const DEFAULT_LOGIN_TAB: LoginTab = 'demo_token';

// Quem entrou por último neste navegador. Guarda só a palavra `operator`, nunca quem é a pessoa.
export const LAST_LOGIN_KIND_KEY = 'agro:last-login-kind';

function safeLocalStorage(): Storage | null {
  try {
    return typeof window !== 'undefined' ? window.localStorage : null;
  } catch {
    return null;
  }
}

/** O titular entrou com sucesso neste navegador: da próxima vez o login já abre na aba dele. */
export function rememberOperatorLogin(storage: Pick<Storage, 'setItem'> | null = safeLocalStorage()): void {
  try {
    storage?.setItem(LAST_LOGIN_KIND_KEY, 'operator');
  } catch {
    // sem armazenamento: o login abre na aba padrão
  }
}

/**
 * Aba em que o login abre. Link de convite (`?device=`) sempre abre em "Convidado"; o navegador em
 * que o titular já entrou abre em "Titular"; os demais abrem na aba padrão. Nunca lança.
 */
export function initialLoginTab(
  hasInviteParam: boolean,
  storage: Pick<Storage, 'getItem'> | null = safeLocalStorage(),
  fallback: LoginTab = DEFAULT_LOGIN_TAB,
): LoginTab {
  if (hasInviteParam) return 'demo_token';
  try {
    return storage?.getItem(LAST_LOGIN_KIND_KEY) === 'operator' ? 'operator' : fallback;
  } catch {
    return fallback;
  }
}

/** Ordem das abas: a aba padrão vem primeiro (à esquerda). */
export function loginTabOrder(fallback: LoginTab = DEFAULT_LOGIN_TAB): LoginTab[] {
  return fallback === 'demo_token' ? ['demo_token', 'operator'] : ['operator', 'demo_token'];
}
