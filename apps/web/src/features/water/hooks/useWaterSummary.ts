/**
 * =====================================================================================
 * ARQUIVO: src/features/water/hooks/useWaterSummary.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * DATA DE ATUALIZAÇÃO: 2026-12-17T23:40:00Z (UTC)
 * VERSÃO: v5.85.0 (WEB-WATER-01)
 * PROPÓSITO: Consumo de água do card "Água" com custo baixo: os 30 dias de `water_daily` e a última
 *            rega do histórico, relidos a cada 5 min enquanto o Monitor está aberto (≈ 55 leituras do
 *            Firestore por rodada, dentro do nível gratuito). Chave por estação: trocar de estação
 *            nunca mostra o número da outra.
 * =====================================================================================
 */

import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../../auth/hooks/useAuth';
import { fetchLastWaterUsage, fetchWaterDays } from '../api/waterRepository';
import { lastDayKeys, summarizeWater, WATER_DAYS_WINDOW } from '../model/water';

export const WATER_REFRESH_MS = 5 * 60 * 1000;

export function waterQueryKey(uid: string | null, deviceId: string | null, tz: number) {
  return ['water', 'summary', uid ?? 'anon', deviceId ?? 'none', tz] as const;
}

export function useWaterSummary(deviceId: string | null, tzOffsetHours: number) {
  const { user } = useAuth();
  const q = useQuery({
    queryKey: waterQueryKey(user?.uid ?? null, deviceId, tzOffsetHours),
    queryFn: async () => {
      if (!deviceId) return null;
      const keys = lastDayKeys(Date.now(), tzOffsetHours, WATER_DAYS_WINDOW);
      // O histórico é extra: se falhar, o card mostra os totais mesmo assim
      const [days, last] = await Promise.all([
        fetchWaterDays(deviceId, keys[0], keys[keys.length - 1]),
        fetchLastWaterUsage(deviceId).catch(() => null),
      ]);
      return { days, last, fetchedAt: Date.now() };
    },
    enabled: Boolean(user && deviceId),
    staleTime: WATER_REFRESH_MS - 30_000,
    refetchInterval: WATER_REFRESH_MS,
    retry: 1,
  });

  const summary = useMemo(
    () => (q.data ? summarizeWater(q.data.days, q.data.fetchedAt, tzOffsetHours) : null),
    [q.data, tzOffsetHours],
  );

  return {
    summary,
    last: q.data?.last ?? null,
    isLoading: q.isLoading,
    isError: q.isError,
    isFetching: q.isFetching,
    refetch: q.refetch,
  };
}
