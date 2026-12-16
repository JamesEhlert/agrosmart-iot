/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/hooks/useLatestTelemetry.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-02T05:15:00-03:00
 * VERSÃO: v5.82.1 (WEB-STALE-FOCUS-01: confere a leitura na hora ao voltar para a aba); v5.24.3
 * PROPÓSITO: Hook TanStack Query para buscar e atualizar automaticamente a telemetria
 *            mais recente da estação ativa a cada 30 segundos, com proteção contra
 *            condições de corrida na troca de estação (`AbortSignal`).
 * =====================================================================================
 */

import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../../auth/hooks/useAuth';
import { fetchLatestTelemetry } from '../api/telemetryApi';
import { LATEST_TELEMETRY_POLL_MS } from '../model/telemetryEvidence';

const DEFAULT_POLLING_INTERVAL_MS = LATEST_TELEMETRY_POLL_MS;

/**
 * v5.42.0: `pollMs` opcional. Vários componentes compartilham o mesmo cache; a consulta
 * repete no MENOR intervalo entre os que estão na tela (ex.: Monitor 30 s; só o sino, 5 min).
 */
export function useLatestTelemetry(deviceId: string | null, options?: { pollMs?: number }) {
  const { user } = useAuth();

  return useQuery({
    queryKey: ['telemetry', 'latest', user?.uid ?? 'anon', deviceId ?? 'none'],
    queryFn: ({ signal }) => {
      if (!deviceId) return Promise.resolve(null);
      return fetchLatestTelemetry(deviceId, signal);
    },
    enabled: Boolean(user && deviceId),
    refetchInterval: options?.pollMs ?? DEFAULT_POLLING_INTERVAL_MS,
    staleTime: 15_000,
    // web 5.82.1 (WEB-STALE-FOCUS-01): com a aba em segundo plano a rodada de 30 s para
    // (`refetchIntervalInBackground` = false, e o navegador congela os temporizadores). Ao voltar, a
    // próxima rodada só vinha até 30 s depois; agora a leitura é conferida na hora (se tiver mais de
    // 15 s). O padrão do site continua `false` (AppProviders): só esta consulta, que é barata e é a
    // base do "Agora na estação", volta a conferir no foco.
    refetchOnWindowFocus: true,
  });
}