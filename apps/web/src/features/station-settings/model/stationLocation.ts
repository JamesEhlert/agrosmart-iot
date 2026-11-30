/**
 * =====================================================================================
 * ARQUIVO: src/features/station-settings/model/stationLocation.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.50.0
 * PROPÓSITO: Regras puras do cartão "Localização da estação": sugestão de fuso a partir
 *            do fuso IANA (cidade ou aparelho), validação do rascunho (coordenadas, fuso
 *            e previsão de chuva) e o aviso de mudança de horário das agendas.
 *            Contrato do servidor (regras v5.32.0 e agendador v5.28.0): deslocamento fixo
 *            em horas inteiras de −12 a +14, sem horário de verão.
 * =====================================================================================
 */
import { formatOffset, offsetHoursForTimeZone } from '../api/geocoding';

export const MIN_TZ_OFFSET = -12;
export const MAX_TZ_OFFSET = 14;

export type OffsetSuggestion =
  | { kind: 'ok'; offset: number }
  | { kind: 'fraction'; offset: number }
  | { kind: 'out_of_range'; offset: number }
  | { kind: 'unknown' };

/** Converte o fuso IANA (ex.: America/Campo_Grande) no deslocamento aceito pela estação. */
export function suggestOffsetFromTimeZone(timeZone?: string | null, at: Date = new Date()): OffsetSuggestion {
  if (!timeZone) return { kind: 'unknown' };
  const h = offsetHoursForTimeZone(timeZone, at);
  if (h === null || !Number.isFinite(h)) return { kind: 'unknown' };
  if (!Number.isInteger(h)) return { kind: 'fraction', offset: h };
  if (h < MIN_TZ_OFFSET || h > MAX_TZ_OFFSET) return { kind: 'out_of_range', offset: h };
  return { kind: 'ok', offset: h };
}

/** Deslocamento com minutos, ex.: 5.5 → "UTC+5:30" e −9.5 → "UTC−9:30". */
export function formatOffsetHm(h: number): string {
  const sign = h < 0 ? '−' : '+';
  const total = Math.round(Math.abs(h) * 60);
  const mm = total % 60;
  return `UTC${sign}${Math.floor(total / 60)}${mm ? `:${String(mm).padStart(2, '0')}` : ''}`;
}

/** Fuso IANA do próprio aparelho (usado quando o GPS do navegador é a origem da posição). */
export function browserTimeZone(): string | null {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || null;
  } catch {
    return null;
  }
}

/** Frase curta para o usuário, conforme a origem (cidade escolhida ou este aparelho). */
export function describeSuggestion(s: OffsetSuggestion, origem: 'cidade' | 'aparelho'): { tone: 'success' | 'warning'; text: string } {
  const de = origem === 'cidade' ? 'conforme a cidade' : 'conforme o fuso deste aparelho';
  switch (s.kind) {
    case 'ok':
      return { tone: 'success', text: `Fuso ajustado para ${formatOffset(s.offset)} ${de}. Confira antes de salvar.` };
    case 'fraction':
      return {
        tone: 'warning',
        text: `O fuso ${de} é ${formatOffsetHm(s.offset)}, mas a estação aceita só horas inteiras. Escolha o mais próximo.`,
      };
    case 'out_of_range':
      return { tone: 'warning', text: `O fuso ${de} (${formatOffset(s.offset)}) está fora do que a estação aceita. Escolha manualmente.` };
    default:
      return { tone: 'warning', text: 'Não consegui descobrir o fuso automaticamente. Confira o fuso abaixo.' };
  }
}

export interface LocationDraft {
  latStr: string;
  lonStr: string;
  enableWeather: boolean;
  timezoneOffset: number;
}

export interface LocationValue {
  latitude: number;
  longitude: number;
  enableWeatherControl: boolean;
  timezoneOffset: number;
}

/** Valida o rascunho inteiro; nada é gravado se qualquer parte estiver inválida. */
export function validateLocationDraft(d: LocationDraft): { ok: true; value: LocationValue } | { ok: false; message: string } {
  const lat = d.latStr.trim();
  const lon = d.lonStr.trim();
  if (!lat || !lon) {
    return { ok: false, message: 'Preencha latitude e longitude (ou escolha uma cidade) antes de salvar.' };
  }
  const latitude = Number(lat.replace(',', '.'));
  const longitude = Number(lon.replace(',', '.'));
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude) || latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180) {
    return { ok: false, message: 'Coordenadas inválidas: latitude de −90 a 90 e longitude de −180 a 180.' };
  }
  if (d.enableWeather && latitude === 0 && longitude === 0) {
    return { ok: false, message: 'Para ativar a previsão de chuva, informe a localização real da estação (diferente de 0, 0).' };
  }
  if (!Number.isInteger(d.timezoneOffset) || d.timezoneOffset < MIN_TZ_OFFSET || d.timezoneOffset > MAX_TZ_OFFSET) {
    return { ok: false, message: 'Escolha um fuso válido (horas inteiras de UTC−12 a UTC+14).' };
  }
  return { ok: true, value: { latitude, longitude, enableWeatherControl: d.enableWeather, timezoneOffset: d.timezoneOffset } };
}

/** Aviso exibido quando o fuso do rascunho difere do salvo (as agendas mudam de horário). */
export function timezoneChangeNotice(savedOffset: number, draftOffset: number): string | null {
  if (savedOffset === draftOffset) return null;
  return `Ao salvar, os agendamentos desta estação passam a seguir o horário local ${formatOffset(draftOffset)} (hoje: ${formatOffset(savedOffset)}). Uma rotina das 06:00 dispara às 06:00 de ${formatOffset(draftOffset)}.`;
}
