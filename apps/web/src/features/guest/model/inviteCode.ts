/**
 * =====================================================================================
 * ARQUIVO: src/features/guest/model/inviteCode.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.54.0
 * PROPÓSITO: Campo do código do passe mais amigável (só UX; quem valida é o servidor):
 *            - aceita minúsculas, espaços e sem hífen ("agro abcd 2345" -> "AGRO-ABCD-2345");
 *            - acha o código dentro de uma mensagem colada ("Seu passe: AGRO-ABCD-2345");
 *            - aceita digitar só os 8 caracteres finais (o "AGRO-" entra sozinho);
 *            - avisa quando há caractere que o código nunca usa (0, 1, I, O).
 *            O alfabeto é o mesmo do servidor (`DEMO_CODE_ALPHABET`) e do `authService`.
 * =====================================================================================
 */

/** Mesmo formato exigido por `claimDemoPassAndLogin` (authService) e pelo servidor. */
export const INVITE_CODE_REGEX = /^AGRO-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}$/;
const VALID = '[2-9A-HJ-NP-Z]';
const IN_MESSAGE = new RegExp(`AGRO[\\s-]*(${VALID}{4})[\\s-]*(${VALID}{4})(?![A-Z0-9])`, 'g');

/** Formata o que a pessoa digitou ou colou. Nunca passa de 14 caracteres. */
export function formatInviteCode(raw: string): string {
  const upper = (raw ?? '').toUpperCase();
  // 1) mensagem colada com o código completo dentro (fica com o ÚLTIMO código encontrado)
  const found = [...upper.matchAll(IN_MESSAGE)];
  if (found.length) {
    const m = found[found.length - 1];
    return `AGRO-${m[1]}-${m[2]}`;
  }
  // 2) digitação: só letras e números, sem acento
  const chars = upper.normalize('NFD').replace(/[^A-Z0-9]/g, '');
  if (!chars) return '';
  let body: string;
  if (chars.startsWith('AGRO')) body = chars.slice(4);
  else if ('AGRO'.startsWith(chars)) return chars; // ainda digitando o prefixo
  else body = chars; // digitou só a parte final
  body = body.slice(0, 8);
  if (!body) return 'AGRO';
  return body.length <= 4 ? `AGRO-${body}` : `AGRO-${body.slice(0, 4)}-${body.slice(4)}`;
}

export type InviteCodeState = 'empty' | 'partial' | 'invalid' | 'complete';

export interface InviteCodeStatus {
  state: InviteCodeState;
  /** Quantos caracteres faltam na parte final (0 a 8). */
  missing: number;
}

export function inviteCodeStatus(code: string): InviteCodeStatus {
  const c = (code ?? '').trim();
  if (!c) return { state: 'empty', missing: 8 };
  if (INVITE_CODE_REGEX.test(c)) return { state: 'complete', missing: 0 };
  const body = c.replace(/^AGRO-?/, '').replace(/-/g, '');
  if (/[01IO]/.test(body)) return { state: 'invalid', missing: Math.max(0, 8 - body.length) };
  return { state: 'partial', missing: Math.max(0, 8 - body.length) };
}

/** Texto de ajuda abaixo do campo. */
export function inviteCodeHint(s: InviteCodeStatus): string {
  switch (s.state) {
    case 'complete':
      return 'Formato correto. É só entrar.';
    case 'invalid':
      return 'O código nunca usa 0, 1, I nem O. Confira no convite.';
    case 'partial':
      return s.missing === 1 ? 'Falta 1 caractere.' : `Faltam ${s.missing} caracteres.`;
    default:
      return 'Formato AGRO-XXXX-XXXX. Pode colar a mensagem inteira do convite.';
  }
}
