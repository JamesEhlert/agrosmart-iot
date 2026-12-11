/**
 * =====================================================================================
 * ARQUIVO: src/features/weather/model/stationPlace.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.73.0 (UX-10)
 * PROPÓSITO: Como chamar o lugar da previsão do tempo. A previsão é do local onde a ESTAÇÃO está
 *            instalada (as coordenadas salvas em Configurações), não de onde a pessoa está.
 *
 *   Privacidade: o nome do local (`settings.location_label`) só existe no documento do titular.
 *   O convidado lê a projeção `demo_view` (coordenadas arredondadas, ~11 km, e sem nome), então
 *   vê só "Local da estação (região aproximada)". Nenhum nome real fica no código.
 * =====================================================================================
 */

export const STATION_PLACE_FALLBACK = 'Local da estação';
export const STATION_PLACE_GUEST = 'Local da estação (região aproximada)';

export function stationPlaceLabel(locationLabel: string | null | undefined, isDemoUser: boolean): string {
  if (isDemoUser) return STATION_PLACE_GUEST;
  const label = (locationLabel ?? '').trim();
  return label ? label.slice(0, 60) : STATION_PLACE_FALLBACK;
}
