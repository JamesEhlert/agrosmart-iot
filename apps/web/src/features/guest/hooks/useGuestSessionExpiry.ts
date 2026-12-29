/**
 * ARQUIVO: src/features/guest/hooks/useGuestSessionExpiry.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.90.0 (FE-REF-01)
 * PROPÓSITO: Guarda local do passe do convidado: a cada 5 s confere se o prazo passou ou se a
 *            sessão deixou de valer e, nesse caso, deixa o aviso da despedida e encerra a sessão.
 *            Saiu do `AppProviders` (que tinha 4 responsabilidades) sem mudar o comportamento.
 *            É conveniência da tela; a proteção de verdade está nas regras do Firestore e na API.
 */
import { useEffect } from 'react';
import {
  GUEST_EXPIRED_NOTICE,
  GUEST_REPLACED_NOTICE,
  GUEST_SESSION_CHECK_MS,
  guestSessionVerdict,
  leaveGuestSessionNotice,
} from '../model/guestFarewell';

export interface GuestSessionExpiryInput {
  /** Há um convidado com a estação já carregada (sem isso não há o que conferir). */
  active: boolean;
  demoExpiresEpoch: number | null;
  demoPassClaimed: boolean;
  hasSessionClaim: boolean;
  /** Encerra a sessão (no site: `firebaseAuth.signOut()`). */
  onSessionEnded: () => void;
}

export function useGuestSessionExpiry({
  active,
  demoExpiresEpoch,
  demoPassClaimed,
  hasSessionClaim,
  onSessionEnded,
}: GuestSessionExpiryInput): void {
  useEffect(() => {
    if (!active) return;
    const check = () => {
      const verdict = guestSessionVerdict({
        nowSec: Math.floor(Date.now() / 1000),
        demoExpiresEpoch,
        demoPassClaimed,
        hasSessionClaim,
      });
      if (verdict === 'ok') return;
      leaveGuestSessionNotice(verdict === 'expired' ? GUEST_EXPIRED_NOTICE : GUEST_REPLACED_NOTICE);
      onSessionEnded();
    };
    check();
    const timer = window.setInterval(check, GUEST_SESSION_CHECK_MS);
    return () => window.clearInterval(timer);
  }, [active, demoExpiresEpoch, demoPassClaimed, hasSessionClaim, onSessionEnded]);
}
