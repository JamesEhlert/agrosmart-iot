/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/hooks/usePressureTrend.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-08T22:00:00Z (UTC)
 * VERSÃO: v5.67.0
 * PROPÓSITO: (SENS-01) Tendência da pressão em 3 h com custo baixo: UMA consulta pequena ao
 *            GET /telemetry (20 min de leituras de ~3 h atrás, ~40 itens) a cada 10 min, só
 *            quando a estação manda pressão. O Monitor e o sininho usam a mesma chave de cache,
 *            então a consulta não se repete. A leitura de "agora" vem do cache que já existe.
 * =====================================================================================
 */

import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { fetchTelemetryHistory } from '../api/telemetryApi';
import type { TelemetryModel } from '../model/telemetry.types';
import {
  classifyPressureTrend,
  computePressureDelta3h,
  PressureTrend,
  trendWindow,
} from '../model/pressureTrend';

export const PRESSURE_TREND_REFRESH_MS = 10 * 60 * 1000;
/** Itens pedidos: cobre 20 min a cada 30 s com folga (a AWS limita em 3.000 por janela). */
export const PRESSURE_TREND_LIMIT = 60;

export function pressureTrendQueryKey(deviceId: string | null) {
  return ['telemetry', 'pressure-3h-ago', deviceId] as const;
}

export function usePressureTrend(
  deviceId: string | null,
  telemetry: TelemetryModel | null | undefined,
): PressureTrend {
  const hasPressure = telemetry?.pressureHpa !== null && telemetry?.pressureHpa !== undefined;
  const { data: past } = useQuery({
    queryKey: pressureTrendQueryKey(deviceId),
    queryFn: async ({ signal }) => {
      if (!deviceId) return [];
      const { startMs, endMs } = trendWindow(Date.now());
      const res = await fetchTelemetryHistory({
        deviceId,
        limit: PRESSURE_TREND_LIMIT,
        startDate: new Date(startMs),
        endDate: new Date(endMs),
        signal,
      });
      return res.items;
    },
    enabled: Boolean(deviceId) && hasPressure,
    staleTime: PRESSURE_TREND_REFRESH_MS - 60 * 1000,
    refetchInterval: PRESSURE_TREND_REFRESH_MS,
    retry: 1,
  });

  return useMemo(
    () => classifyPressureTrend(computePressureDelta3h(telemetry ?? null, past ?? [], Date.now())),
    [telemetry, past],
  );
}
