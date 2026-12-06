/**
 * Testes da 5.52.0: frase do solo coerente com "nenhuma rotina ativa" (cartão "Agora na
 * estação") e aviso "Nova versão disponível" (/version.json).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { assessStationNow, type StationNowInput } from '../features/monitor/model/stationNow';
import {
  CHECK_INTERVAL_MS,
  FIRST_CHECK_DELAY_MS,
  MIN_GAP_MS,
  VERSION_FILE,
  fetchRemoteBuild,
  isDifferentBuild,
  parseRemoteBuild,
  shouldCheck,
} from '../shared/lib/appUpdate';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');

const base: StationNowInput = {
  isOnline: true,
  freshness: 'fresh',
  hasTelemetry: true,
  soilMoisture: 0,
  soilFault: false,
  rainDetected: false,
  targetMoisture: 73,
  valveOpen: false,
  valvePending: false,
  valveEndsAt: null,
  otaInProgress: false,
  enableWeatherControl: true,
  nextRun: null,
  nowMs: Date.UTC(2026, 11, 1, 4, 20, 0),
  tzOffset: -3,
};
const LOCAL = { version: '5.52.0', buildUtc: '2026-12-01T05:00:00.000Z' };

describe('WEB-552 cartão "Agora na estação": solo sem rotina ativa', () => {
  it('WEB-552-01 abaixo da meta e sem rotina: não promete rega (caso do print de 01/12)', () => {
    const v = assessStationNow(base);
    expect(v.soil).toMatchObject({ title: '0%', belowTarget: true });
    expect(v.soil.detail).toBe('abaixo da meta de 73%; nenhuma rotina ativa para irrigar');
    expect(v.soil.detail).not.toContain('próxima rega');
    expect(v.next).toEqual({ title: 'Nenhuma', detail: 'nenhuma rotina ativa' });
  });

  it('WEB-552-02 na meta e sem rotina: só informa a meta', () => {
    expect(assessStationNow({ ...base, soilMoisture: 80 }).soil.detail).toBe('na meta de 73%');
  });

  it('WEB-552-03 com rotina ativa as frases continuam as da 5.51.0', () => {
    const nextRun = { whenText: 'hoje 06:00', relText: 'em 2 h', label: null };
    expect(assessStationNow({ ...base, nextRun }).soil.detail).toBe('abaixo da meta de 73%: a próxima rega irriga');
    expect(assessStationNow({ ...base, nextRun, soilMoisture: 73 }).soil.detail).toBe('na meta de 73%: a próxima rega é pulada');
    expect(assessStationNow({ ...base, nextRun }).next.detail).toContain('pode ser cancelada por chuva prevista');
  });
});

describe('WEB-552 aviso "Nova versão disponível"', () => {
  it('WEB-552-04 aceita só { version x.y.z, build_utc }', () => {
    expect(parseRemoteBuild({ version: '5.52.0', build_utc: '2026-12-01T05:00:00.000Z' })).toEqual({ version: '5.52.0', build_utc: '2026-12-01T05:00:00.000Z' });
    expect(parseRemoteBuild({ version: 'v5.52.0', build_utc: '2026-12-01T05:00:00.000Z' })).toBeNull();
    expect(parseRemoteBuild({ version: '5.52.0' })).toBeNull();
    expect(parseRemoteBuild('<!doctype html>')).toBeNull();
    expect(parseRemoteBuild(null)).toBeNull();
  });

  it('WEB-552-05 avisa quando a versão OU o build mudou; nunca em desenvolvimento', () => {
    expect(isDifferentBuild(LOCAL, { version: '5.52.0', build_utc: LOCAL.buildUtc })).toBe(false);
    expect(isDifferentBuild(LOCAL, { version: '5.53.0', build_utc: '2026-12-02T00:00:00.000Z' })).toBe(true);
    expect(isDifferentBuild(LOCAL, { version: '5.52.0', build_utc: '2026-12-01T06:00:00.000Z' })).toBe(true);
    expect(isDifferentBuild(LOCAL, null)).toBe(false);
    expect(isDifferentBuild({ version: '0.0.0-dev', buildUtc: 'dev' }, { version: '5.52.0', build_utc: 'x'.repeat(20) })).toBe(false);
  });

  it('WEB-552-06 no máximo uma verificação por minuto (a primeira é forçada)', () => {
    expect(shouldCheck(1_000_000, null)).toBe(true);
    expect(shouldCheck(1_000_000, 1_000_000 - MIN_GAP_MS + 1)).toBe(false);
    expect(shouldCheck(1_000_000, 1_000_000 - MIN_GAP_MS)).toBe(true);
    expect(shouldCheck(1_000_000, 999_999, true)).toBe(true);
    expect(CHECK_INTERVAL_MS).toBe(15 * 60_000);
    expect(FIRST_CHECK_DELAY_MS).toBe(10_000);
  });

  it('WEB-552-07 lê /version.json sem cache e sem credenciais; falhas viram "sem novidade"', async () => {
    const chamadas: Array<{ url: string; init?: RequestInit }> = [];
    const ok = async (url: string, init?: RequestInit) => {
      chamadas.push({ url, init });
      return { ok: true, json: async () => ({ version: '5.53.0', build_utc: '2026-12-02T00:00:00.000Z' }) };
    };
    expect(await fetchRemoteBuild(ok, 123)).toEqual({ version: '5.53.0', build_utc: '2026-12-02T00:00:00.000Z' });
    expect(chamadas[0].url).toBe(`${VERSION_FILE}?t=123`);
    expect(chamadas[0].init).toMatchObject({ cache: 'no-store', credentials: 'omit' });

    const html = async () => ({ ok: true, json: async () => { throw new SyntaxError('Unexpected token <'); } });
    const erro404 = async () => ({ ok: false, json: async () => ({}) });
    const semRede = async () => { throw new TypeError('Failed to fetch'); };
    expect(await fetchRemoteBuild(html)).toBeNull();
    expect(await fetchRemoteBuild(erro404)).toBeNull();
    expect(await fetchRemoteBuild(semRede)).toBeNull();
  });

  it('WEB-552-08 a faixa fica logo abaixo da de "Sem internet" e nunca recarrega sozinha', () => {
    const shell = semComentarios(src('app/layouts/AppShell.tsx'));
    expect(shell).toContain("import { UpdateBanner } from '../../shared/ui/UpdateBanner';");
    expect(shell.indexOf('<UpdateBanner />')).toBeGreaterThan(shell.indexOf('<OfflineBanner />'));
    const banner = semComentarios(src('shared/ui/UpdateBanner.tsx'));
    expect(banner.match(/window\.location\.reload\(\)/g)?.length).toBe(1);
    expect(banner).toContain('onClick={() => window.location.reload()}');
    expect(banner).toContain("'app.update_available'");
  });

  it('WEB-552-09 o build grava version.json com o MESMO instante injetado no bundle', () => {
    const cfg = semComentarios(readFileSync(resolve(__dirname, '../../vite.config.ts'), 'utf8'));
    expect(cfg).toContain("fileName: 'version.json'");
    expect(cfg).toContain('build_utc: buildUtc');
    expect(cfg).toContain('__APP_BUILD_UTC__: JSON.stringify(buildUtc)');
    expect(cfg).toContain('plugins: [react(), versionFile()]');
  });

  it('WEB-552-10 versão 5.52.0 ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(5[2-9]|[6-9]\d)\.\d+$/);
  });
});
