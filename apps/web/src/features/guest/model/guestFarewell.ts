/**
 * =====================================================================================
 * ARQUIVO: src/features/guest/model/guestFarewell.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.54.0
 * PROPÓSITO: Tela de despedida do convidado no login. Quando a sessão acaba, o site grava
 *            um aviso em `sessionStorage` (`agrosmart_v5_demo_expired_notice`): pelo tempo
 *            esgotado, por um passe novo, por revogação (AppProviders) ou porque a própria
 *            pessoa saiu (AppShell). Antes o login mostrava esse aviso como ERRO vermelho;
 *            agora vira um "obrigado" com os próximos passos (conhecer o projeto, contato).
 *            O motivo é deduzido do texto.
 * v5.90.0 (FE-REF-01): os textos gravados, a regra "o passe ainda vale?" e a gravação do aviso
 *            saíram do `AppProviders` e moram aqui, como funções puras com teste de comportamento
 *            (antes um teste lia o código-fonte do `AppProviders` para travar os textos).
 * =====================================================================================
 */

export const FAREWELL_NOTICE_KEY = 'agrosmart_v5_demo_expired_notice';
/** Gravado pelo AppShell quando o convidado encerra a sessão por conta própria. */
export const GUEST_LEFT_NOTICE = 'Você encerrou a sessão de convidado.';

/** Gravados quando o site encerra a sessão do convidado (o texto escolhe a despedida no login). */
export const GUEST_EXPIRED_NOTICE = 'O tempo do seu acesso de Usuário Teste expirou.';
export const GUEST_REPLACED_NOTICE =
  'Sua sessão de Usuário Teste foi encerrada ou substituída por um novo código gerado pelo administrador.';
export const GUEST_REVOKED_NOTICE = 'Sua sessão de Usuário Teste expirou ou foi encerrada pelo administrador.';

const GUEST_SESSION_ID_KEY = 'agrosmart_v5_demo_session_id';
const GUEST_DEVICE_ID_KEY = 'agrosmart_v5_demo_device_id';

/** De quanto em quanto tempo a tela confere se o passe ainda vale. */
export const GUEST_SESSION_CHECK_MS = 5000;

export type GuestSessionVerdict = 'ok' | 'expired' | 'invalid';

/**
 * O passe do convidado ainda vale? É conveniência da tela (sair na hora, com a despedida certa):
 * quem de fato barra o acesso são as regras do Firestore e a API. Prazo ausente ou ilegível conta
 * como vencido (falha para o lado seguro). `invalid` = passe não resgatado ou sessão sem a marca.
 */
export function guestSessionVerdict(input: {
  nowSec: number;
  demoExpiresEpoch: number | null | undefined;
  demoPassClaimed: boolean;
  hasSessionClaim: boolean;
}): GuestSessionVerdict {
  const epoch = input.demoExpiresEpoch;
  const expiresAt = typeof epoch === 'number' && Number.isFinite(epoch) ? epoch : 0;
  if (!expiresAt || input.nowSec >= expiresAt) return 'expired';
  if (!input.demoPassClaimed || !input.hasSessionClaim) return 'invalid';
  return 'ok';
}

/**
 * Limpa da aba os identificadores da sessão de convidado e deixa o aviso para o login. NÃO
 * sobrescreve um aviso já gravado (ex.: a pessoa acabou de sair por conta própria). Nunca lança.
 */
export function leaveGuestSessionNotice(
  notice: string,
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> | null = safeSessionStorage(),
): void {
  try {
    if (!storage) return;
    storage.removeItem(GUEST_SESSION_ID_KEY);
    storage.removeItem(GUEST_DEVICE_ID_KEY);
    if (!storage.getItem(FAREWELL_NOTICE_KEY)) storage.setItem(FAREWELL_NOTICE_KEY, notice);
  } catch {
    // sem sessionStorage: o login abre sem a despedida
  }
}

function safeSessionStorage(): Storage | null {
  try {
    return typeof window !== 'undefined' ? window.sessionStorage : null;
  } catch {
    return null;
  }
}

export type FarewellReason = 'expired' | 'replaced' | 'ended' | 'left';

export function classifyFarewell(notice: string): FarewellReason {
  const t = (notice ?? '').trim().toLowerCase();
  if (t === GUEST_LEFT_NOTICE.toLowerCase()) return 'left';
  if (t.includes('substituída')) return 'replaced';
  if (t.includes('tempo') && t.includes('expirou')) return 'expired';
  return 'ended';
}

export interface FarewellCopy {
  title: string;
  text: string;
}

export function farewellCopy(reason: FarewellReason): FarewellCopy {
  switch (reason) {
    case 'expired':
      return {
        title: 'Seu passe de convidado terminou',
        text: 'Obrigado por testar o AgroSmart! O tempo do acesso chegou ao fim e a sessão foi encerrada com segurança.',
      };
    case 'replaced':
      return {
        title: 'Esta sessão foi substituída',
        text: 'O titular gerou um passe novo e o anterior deixou de valer. Se você recebeu um código novo, é só entrar com ele.',
      };
    case 'left':
      return {
        title: 'Você saiu da sessão de convidado',
        text: 'Obrigado por testar o AgroSmart! Se o passe ainda estiver valendo, dá para entrar de novo com o mesmo código.',
      };
    default:
      return {
        title: 'Sessão de convidado encerrada',
        text: 'O acesso expirou ou foi encerrado pelo titular. Obrigado por testar o AgroSmart!',
      };
  }
}
