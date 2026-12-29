/**
 * =====================================================================================
 * ARQUIVO: src/features/station-settings/api/geocoding.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.49.0
 * PROPÓSITO: Busca de cidades do mundo (Open-Meteo Geocoding: gratuito, sem chave) e
 *            utilitários de fuso horário. Só lê dados públicos; nada do usuário é enviado
 *            além do texto digitado na busca.
 * =====================================================================================
 */
// web 5.89.0 (WEB-PERF-02): `zod/mini`, a variante funcional do Zod 4. Valida igual e pesa ≈ 1/4 na primeira tela.
import * as z from 'zod/mini';

export const GEOCODING_URL = 'https://geocoding-api.open-meteo.com/v1/search';

const ResultSchema = z.object({
  id: z.number(),
  name: z.string(),
  latitude: z.number().check(z.gte(-90), z.lte(90)),
  longitude: z.number().check(z.gte(-180), z.lte(180)),
  country: z.optional(z.string()),
  country_code: z.optional(z.string()),
  admin1: z.optional(z.string()),
  timezone: z.optional(z.string()),
});
const ResponseSchema = z.object({ results: z.optional(z.array(ResultSchema)) });

export interface Place {
  id: number;
  name: string;
  region?: string;
  country?: string;
  countryCode?: string;
  latitude: number;
  longitude: number;
  timeZone?: string;
}

/** Texto curto para a lista: "Itajaí, Santa Catarina, Brasil". */
export function formatPlace(p: Place): string {
  return [p.name, p.region, p.country].filter((x, i, a) => x && a.indexOf(x) === i).join(', ');
}

/** Monta o endereço da busca (exportado para teste). */
export function buildGeocodingUrl(query: string, count = 8): string {
  const q = encodeURIComponent(query.trim().slice(0, 80));
  return `${GEOCODING_URL}?name=${q}&count=${count}&language=pt&format=json`;
}

/** Converte a resposta da API em lugares válidos (descarta itens fora do formato). */
export function parseGeocoding(json: unknown): Place[] {
  const parsed = ResponseSchema.safeParse(json);
  if (!parsed.success || !parsed.data.results) return [];
  return parsed.data.results.map((r) => ({
    id: r.id,
    name: r.name,
    region: r.admin1,
    country: r.country,
    countryCode: r.country_code,
    latitude: r.latitude,
    longitude: r.longitude,
    timeZone: r.timezone,
  }));
}

export async function searchPlaces(query: string, signal?: AbortSignal): Promise<Place[]> {
  if (query.trim().length < 2) return [];
  const res = await fetch(buildGeocodingUrl(query), { signal });
  if (!res.ok) throw new Error(`geocoding_http_${res.status}`);
  return parseGeocoding(await res.json());
}

/**
 * Deslocamento atual (em horas, com horário de verão quando houver) de um fuso IANA,
 * ex.: 'America/Sao_Paulo' → -3; 'Asia/Kolkata' → 5.5. null se o navegador não souber.
 */
export function offsetHoursForTimeZone(timeZone: string, at: Date = new Date()): number | null {
  try {
    const part = new Intl.DateTimeFormat('en-US', { timeZone, timeZoneName: 'shortOffset' })
      .formatToParts(at)
      .find((p) => p.type === 'timeZoneName')?.value;
    if (!part) return null;
    if (part === 'GMT' || part === 'UTC') return 0;
    const m = /^(?:GMT|UTC)([+-])(\d{1,2})(?::(\d{2}))?$/.exec(part);
    if (!m) return null;
    const h = Number(m[2]) + (m[3] ? Number(m[3]) / 60 : 0);
    return m[1] === '-' ? -h : h;
  } catch {
    return null;
  }
}

/** Fusos aceitos pela estação: horas inteiras de UTC-12 a UTC+14 (contrato atual do servidor). */
export const TIMEZONE_EXAMPLES: Record<number, string> = {
  [-12]: 'Ilha Baker',
  [-11]: 'Samoa Americana',
  [-10]: 'Havaí',
  [-9]: 'Alasca',
  [-8]: 'Los Angeles, Vancouver',
  [-7]: 'Denver, Phoenix',
  [-6]: 'Cidade do México, Chicago',
  [-5]: 'Brasil: Acre · Bogotá, Lima, Nova York',
  [-4]: 'Brasil: Amazonas, MT, MS, RO, RR · Santiago, Caracas',
  [-3]: 'Brasil: Brasília (maioria dos estados) · Buenos Aires, Montevidéu',
  [-2]: 'Brasil: Fernando de Noronha · Geórgia do Sul',
  [-1]: 'Açores, Cabo Verde',
  0: 'Lisboa, Londres, Acra (UTC)',
  1: 'Madri, Paris, Berlim, Lagos',
  2: 'Cairo, Joanesburgo, Atenas',
  3: 'Moscou, Istambul, Nairóbi',
  4: 'Dubai, Baku',
  5: 'Karachi, Tashkent',
  6: 'Daca, Almaty',
  7: 'Bangkok, Jacarta',
  8: 'Pequim, Singapura, Perth',
  9: 'Tóquio, Seul',
  10: 'Sydney, Brisbane',
  11: 'Nova Caledônia, Ilhas Salomão',
  12: 'Auckland, Fiji',
  13: 'Tonga, Samoa',
  14: 'Kiritimati',
};

export function formatOffset(h: number): string {
  return h === 0 ? 'UTC+0' : `UTC${h > 0 ? '+' : '−'}${Math.abs(h)}`;
}

export const ALL_TIMEZONE_OPTIONS = Array.from({ length: 27 }, (_, i) => i - 12).map((offset) => ({
  offset,
  label: `${formatOffset(offset)} — ${TIMEZONE_EXAMPLES[offset]}`,
}));
