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
 *            O motivo é deduzido do texto (o teste WEB-554 trava os textos de AppProviders).
 * =====================================================================================
 */

export const FAREWELL_NOTICE_KEY = 'agrosmart_v5_demo_expired_notice';
/** Gravado pelo AppShell quando o convidado encerra a sessão por conta própria. */
export const GUEST_LEFT_NOTICE = 'Você encerrou a sessão de convidado.';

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
