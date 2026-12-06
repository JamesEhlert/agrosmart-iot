/**
 * Testes da 5.49.0: busca de cidades do mundo (Open-Meteo Geocoding) e todos os fusos.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  ALL_TIMEZONE_OPTIONS,
  buildGeocodingUrl,
  formatOffset,
  formatPlace,
  offsetHoursForTimeZone,
  parseGeocoding,
} from '../features/station-settings/api/geocoding';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');

describe('WEB-549 cidades do mundo e fusos', () => {
  it('WEB-549-01 URL da busca codifica o texto e limita o tamanho', () => {
    const u = buildGeocodingUrl('  São José & Co ');
    expect(u).toContain('https://geocoding-api.open-meteo.com/v1/search?name=S%C3%A3o%20Jos%C3%A9%20%26%20Co');
    expect(u).toContain('language=pt');
    expect(decodeURIComponent(buildGeocodingUrl('x'.repeat(200)).split('name=')[1].split('&')[0]).length).toBe(80);
  });
  it('WEB-549-02 resposta válida vira lugares; inválida vira lista vazia', () => {
    const places = parseGeocoding({
      results: [{ id: 1, name: 'Itajaí', latitude: -26.9, longitude: -48.66, country: 'Brasil', admin1: 'Santa Catarina', timezone: 'America/Sao_Paulo' }],
    });
    expect(places).toHaveLength(1);
    expect(formatPlace(places[0])).toBe('Itajaí, Santa Catarina, Brasil');
    expect(parseGeocoding({ results: [{ id: 'x' }] })).toEqual([]);
    expect(parseGeocoding({})).toEqual([]);
    expect(parseGeocoding(null)).toEqual([]);
  });
  it('WEB-549-03 fuso da cidade calculado pelo navegador (os 4 do Brasil e meia hora)', () => {
    const d = new Date('2026-07-01T12:00:00Z');
    expect(offsetHoursForTimeZone('America/Sao_Paulo', d)).toBe(-3);
    expect(offsetHoursForTimeZone('America/Manaus', d)).toBe(-4);
    expect(offsetHoursForTimeZone('America/Rio_Branco', d)).toBe(-5);
    expect(offsetHoursForTimeZone('America/Noronha', d)).toBe(-2);
    expect(offsetHoursForTimeZone('Asia/Kolkata', d)).toBe(5.5);
    expect(offsetHoursForTimeZone('UTC', d)).toBe(0);
    expect(offsetHoursForTimeZone('Fuso/Inexistente', d)).toBeNull();
  });
  it('WEB-549-04 todos os 27 fusos aceitos pela estação, com os 4 do Brasil', () => {
    expect(ALL_TIMEZONE_OPTIONS.map((t) => t.offset)).toEqual(Array.from({ length: 27 }, (_, i) => i - 12));
    const br = ALL_TIMEZONE_OPTIONS.filter((t) => t.label.includes('Brasil')).map((t) => t.offset);
    expect(br.sort()).toEqual([-2, -3, -4, -5].sort());
    expect(formatOffset(-3)).toBe('UTC−3');
    expect(formatOffset(0)).toBe('UTC+0');
  });
  it('WEB-549-05 tela usa a busca; atalhos fixos e lista curta de fusos saíram', () => {
    // v5.50.0: busca e fusos ficam juntos no cartão "Localização da estação"
    const card = src('features/station-settings/components/StationLocationCard.tsx');
    expect(card).toContain('<CitySearch');
    expect(card).not.toContain('CITY_PRESETS');
    expect(card).toContain('ALL_TIMEZONE_OPTIONS');
  });
  it('WEB-549-06 CSP libera só o endereço de busca de cidades a mais', () => {
    const fb = readFileSync(resolve(__dirname, '../../firebase.json'), 'utf8');
    expect(fb).toContain('https://geocoding-api.open-meteo.com');
  });
  it('WEB-549-07 versão 5.49.x ou posterior', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(49|[5-9]\d)\.\d+$/);
  });
});
