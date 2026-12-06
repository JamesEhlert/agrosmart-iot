/**
 * Testes da 5.53.0: experiência do convidado (faixa com o tempo do passe + tour de 3 passos)
 * e faixas do topo num bloco só.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  ENDING_SOON_SEC,
  GUEST_TOUR_STEPS,
  TOUR_LIMITS,
  describeGuestSession,
  formatLocalClock,
  formatRemaining,
  guestSessionText,
  tourSeenMark,
} from '../features/guest/model/guestSession';
import { DEMO_MAX_MANUAL_MINUTES } from '../features/irrigation/hooks/useValveControl';
import { DEMO_MAX_SCHEDULE_DURATION_MIN, DEMO_MAX_SCHEDULES_PER_SESSION } from '../features/schedules/model/schedule.types';
import { assessStationNow } from '../features/monitor/model/stationNow';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\{\/\*[\s\S]*?\*\/\}/g, '').replace(/^\s*\/\/.*$/gm, '');
// 2026-12-01 15:00:00Z
const AGORA = Date.UTC(2026, 11, 1, 15, 0, 0);
const seg = (s: number) => Math.floor(AGORA / 1000) + s;

describe('WEB-553 tempo do passe do convidado', () => {
  it('WEB-553-01 tempo restante arredondado para baixo (nunca promete mais tempo)', () => {
    expect(formatRemaining(59)).toBe('menos de 1 min');
    expect(formatRemaining(60)).toBe('1 min');
    expect(formatRemaining(119)).toBe('1 min');
    expect(formatRemaining(3600)).toBe('1 h');
    expect(formatRemaining(3600 + 12 * 60 + 59)).toBe('1 h 12 min');
    expect(formatRemaining(Number.NaN)).toBe('menos de 1 min');
  });

  it('WEB-553-02 horário de término no relógio de quem usa (o recrutador pode estar em outro fuso)', () => {
    expect(formatLocalClock(AGORA, 'America/Sao_Paulo')).toBe('12:00');
    expect(formatLocalClock(AGORA, 'Europe/Lisbon')).toBe('15:00');
  });

  it('WEB-553-03 níveis: ok, termina em breve (≤ 10 min), expirado e sem validade', () => {
    const tz = 'America/Sao_Paulo';
    expect(describeGuestSession(seg(72 * 60), AGORA, tz)).toEqual({ level: 'ok', endsAt: '13:12', remaining: '1 h 12 min' });
    expect(describeGuestSession(seg(ENDING_SOON_SEC), AGORA, tz)).toMatchObject({ level: 'ending', remaining: '10 min' });
    expect(describeGuestSession(seg(ENDING_SOON_SEC + 60), AGORA, tz).level).toBe('ok');
    expect(describeGuestSession(seg(0), AGORA, tz)).toMatchObject({ level: 'expired', remaining: null });
    expect(describeGuestSession(null, AGORA)).toEqual({ level: 'unknown', endsAt: null, remaining: null });
    expect(describeGuestSession(0, AGORA).level).toBe('unknown');
  });

  it('WEB-553-04 textos da faixa', () => {
    expect(guestSessionText({ level: 'ok', endsAt: '13:12', remaining: '1 h 12 min' })).toBe('Acesso de convidado até 13:12 · tempo restante: 1 h 12 min');
    expect(guestSessionText({ level: 'ending', endsAt: '12:08', remaining: '8 min' })).toBe('Seu acesso de convidado termina em 8 min (às 12:08).');
    expect(guestSessionText({ level: 'expired', endsAt: '12:00', remaining: null })).toContain('terminou');
    expect(guestSessionText({ level: 'unknown', endsAt: null, remaining: null })).toBe('Acesso de convidado (temporário).');
  });
});

describe('WEB-553 tour do convidado', () => {
  it('WEB-553-05 três passos, cada um levando à tela de que fala', () => {
    expect(GUEST_TOUR_STEPS.map((s) => [s.id, s.route])).toEqual([['real', '/monitor'], ['irrigar', '/schedules'], ['auditoria', '/logs']]);
    for (const s of GUEST_TOUR_STEPS) {
      expect(s.paragraphs.length).toBeGreaterThan(0);
      expect(s.routeLabel).toMatch(/^Abrir /);
    }
  });

  it('WEB-553-06 os limites citados no tour são os mesmos das telas', () => {
    expect(TOUR_LIMITS.manualMinutes).toBe(DEMO_MAX_MANUAL_MINUTES);
    expect(TOUR_LIMITS.schedulesPerSession).toBe(DEMO_MAX_SCHEDULES_PER_SESSION);
    expect(TOUR_LIMITS.scheduleMinutes).toBe(DEMO_MAX_SCHEDULE_DURATION_MIN);
    const texto = GUEST_TOUR_STEPS.flatMap((s) => s.paragraphs).join(' ');
    expect(texto).toContain(`até ${DEMO_MAX_MANUAL_MINUTES} min de cada vez`);
    expect(texto).toContain(`até ${DEMO_MAX_SCHEDULES_PER_SESSION} rotinas nesta sessão`);
  });

  it('WEB-553-07 o tour não expõe limites internos nem identificadores', () => {
    const texto = GUEST_TOUR_STEPS.flatMap((s) => [s.title, ...s.paragraphs]).join(' ');
    expect(texto).not.toMatch(/cooldown|DEMO_|segundos por sessão|ESP32-AgroSmart|@|arn:|https?:\/\//i);
  });

  it('WEB-553-08 o tour aparece uma vez por passe (passe novo = tour de novo)', () => {
    expect(tourSeenMark('sess-abcdefghijklmnop')).toBe('v1:sess-abcdefg');
    expect(tourSeenMark('sess-abcdefghijklmnop')).not.toBe(tourSeenMark('sess-zzzzzzzzzzzz'));
    expect(tourSeenMark(null)).toBeNull();
    expect(tourSeenMark('   ')).toBeNull();
  });

  it('WEB-553-09 o tour só existe para o convidado e abre pelo botão da faixa', () => {
    const tour = semComentarios(src('features/guest/components/GuestTour.tsx'));
    expect(tour).toContain('if (!isDemoUser) return null;');
    expect(tour).toContain("sessionStorage.getItem(SEEN_KEY)");
    const bar = semComentarios(src('features/guest/components/GuestSessionBar.tsx'));
    expect(bar).toContain('if (!isDemoUser || !selectedDevice) return null;');
    expect(bar).toContain('onClick={openGuestTour}');
    expect(bar).toContain('selectedDevice.settings.demoExpiresEpoch');
  });
});

describe('WEB-553 faixas do topo e porcentagem', () => {
  it('WEB-553-10 as faixas ficam num bloco fixo só (sem sobreposição)', () => {
    const shell = semComentarios(src('app/layouts/AppShell.tsx'));
    const bloco = shell.slice(shell.indexOf('data-testid="top-banners"'), shell.indexOf('<GuestTour />'));
    expect(bloco.indexOf('<OfflineBanner />')).toBeGreaterThan(0);
    expect(bloco.indexOf('<UpdateBanner />')).toBeGreaterThan(bloco.indexOf('<OfflineBanner />'));
    expect(bloco.indexOf('<GuestSessionBar />')).toBeGreaterThan(bloco.indexOf('<UpdateBanner />'));
    expect(src('shared/ui/OfflineBanner.tsx')).not.toContain('sticky');
    expect(src('shared/ui/UpdateBanner.tsx')).not.toContain('sticky');
  });

  it('WEB-553-11 o cartão "Agora" escreve a porcentagem como o resto do Monitor (73%)', () => {
    const v = assessStationNow({
      isOnline: true, freshness: 'fresh', hasTelemetry: true, soilMoisture: 0, soilFault: false, rainDetected: false,
      targetMoisture: 73, valveOpen: false, valvePending: false, valveEndsAt: null, otaInProgress: false,
      enableWeatherControl: false, nextRun: null, nowMs: AGORA, tzOffset: -3,
    });
    expect(v.soil.title).toBe('0%');
    expect(v.soil.detail).toBe('abaixo da meta de 73%; nenhuma rotina ativa para irrigar');
  });

  it('WEB-553-12 versão 5.53.0 ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(5[3-9]|[6-9]\d)\.\d+$/);
  });
});
