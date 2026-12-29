/**
 * ARQUIVO: src/features/auth/model/authContext.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.90.0 (FE-REF-01, WEB-ARCH-01)
 * PROPÓSITO: O contexto de sessão (quem entrou, papel, convidado). Ficava em
 *            `app/providers/AppProviders.tsx`, e por isso o `useAuth` (camada `features/`) importava
 *            da camada `app/`, que fica ACIMA dela. Aqui o contrato mora na própria feature; o
 *            `AppProviders` só o preenche. Nenhum valor ou comportamento mudou.
 */
import { createContext } from 'react';
import type { User } from 'firebase/auth';

export type UserRole = 'admin' | 'customer' | 'recruiter';

export interface AuthContextValue {
  user: User | null;
  isAuthLoading: boolean;
  userRole: UserRole;
  isDemoUser: boolean;
  demoSessionId: string | null;
}

export const AuthContext = createContext<AuthContextValue>({
  user: null,
  isAuthLoading: true,
  userRole: 'customer',
  isDemoUser: false,
  demoSessionId: null,
});
