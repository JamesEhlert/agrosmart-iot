/**
 * web 5.82.1 — WEB-STALE-FOCUS-01 (achado do titular, 16/12/2026).
 *
 * Voltar para o site depois de usar outra aba ou outro aplicativo mostrava, por alguns segundos, o
 * topo "Agora na estação" em vermelho ("Sem leituras recentes" / "Amostra antiga") com a estação
 * no ar. Causa: com a aba em segundo plano a consulta de 30 s para, e a tela media a idade da cópia
 * parada com o relógio de agora. Correção: a idade só cresce enquanto o site continua perguntando
 * (`telemetryEvidence.ts`) e a leitura é conferida na hora ao voltar (`refetchOnWindowFocus`).
 * Ponta a ponta: `e2e/demo-convidado.e2e.ts` (WEB-STALE-FOCUS-01, 2 testes × computador e celular).
 */
import { readdirSync, readFileSync } from 'node:fs';
import { resolve, sep } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  isTelemetryCheckOverdue,
  LATEST_TELEMETRY_POLL_MS,
  TELEMETRY_CHECK_GRACE_MS,
  telemetryEvidenceNowMs,
} from '../features/telemetry/model/telemetryEvidence';
import { classifyTelemetryFreshness } from '../shared/lib/formatters';
import { assessStationNow, type StationNowInput } from '../features/monitor/model/stationNow';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
const NOW = Date.UTC(2026, 11, 16, 9, 0, 0);
const MIN = 60_000;

describe('web 5.82.1 — idade da leitura só até onde há prova (WEB-STALE-FOCUS-01)', () => {
  it('WEB-5821-01 consulta em dia: usa o relógio de agora (queda real continua aparecendo)', () => {
    expect(telemetryEvidenceNowMs(NOW, NOW - 10_000)).toBe(NOW);
    expect(telemetryEvidenceNowMs(NOW, NOW - LATEST_TELEMETRY_POLL_MS - TELEMETRY_CHECK_GRACE_MS)).toBe(NOW);
    expect(isTelemetryCheckOverdue(NOW, NOW - 10_000)).toBe(false);
  });

  it('WEB-5821-02 aba parada 10 min: a idade para na última conferência + 1 rodada', () => {
    const checkedAt = NOW - 10 * MIN;
    expect(isTelemetryCheckOverdue(NOW, checkedAt)).toBe(true);
    expect(telemetryEvidenceNowMs(NOW, checkedAt)).toBe(checkedAt + LATEST_TELEMETRY_POLL_MS + TELEMETRY_CHECK_GRACE_MS);
  });

  it('WEB-5821-03 o caso do titular: leitura recente quando conferida continua "fresh" ao voltar', () => {
    const intervalMs = 30_000;
    const checkedAt = NOW - 10 * MIN;
    const reading = new Date(checkedAt - 20_000); // a estação tinha mandado 20 s antes da conferência
    // Antes (relógio de agora): "Amostra antiga (há 10m)".
    expect(classifyTelemetryFreshness(reading, intervalMs, NOW).status).toBe('stale');
    // Agora: o último estado conferido.
    expect(classifyTelemetryFreshness(reading, intervalMs, telemetryEvidenceNowMs(NOW, checkedAt)).status).toBe('fresh');
  });

  it('WEB-5821-04 campo (15 min): mesma regra, nunca alarme por a aba ter dormido', () => {
    const intervalMs = 15 * MIN;
    const checkedAt = NOW - 2 * 60 * MIN;
    const reading = new Date(checkedAt - 9 * MIN);
    expect(classifyTelemetryFreshness(reading, intervalMs, NOW).status).toBe('stale');
    expect(classifyTelemetryFreshness(reading, intervalMs, telemetryEvidenceNowMs(NOW, checkedAt)).status).toBe('fresh');
  });

  it('WEB-5821-05 estação parada de verdade: cada resposta renova a prova e o alerta aparece', () => {
    const reading = new Date(NOW - 10 * MIN); // a mesma leitura velha voltando a cada consulta
    const checkedAt = NOW - 2_000; // resposta de 2 s atrás
    expect(classifyTelemetryFreshness(reading, 30_000, telemetryEvidenceNowMs(NOW, checkedAt)).status).toBe('stale');
  });

  it('WEB-5821-06 sem resposta ainda, valores inválidos e relógio: nunca no futuro', () => {
    expect(telemetryEvidenceNowMs(NOW, 0)).toBe(NOW);
    expect(telemetryEvidenceNowMs(NOW, undefined)).toBe(NOW);
    expect(telemetryEvidenceNowMs(NOW, Number.NaN)).toBe(NOW);
    expect(isTelemetryCheckOverdue(NOW, 0)).toBe(false);
    expect(telemetryEvidenceNowMs(NOW, NOW + 60_000)).toBe(NOW); // relógio do aparelho voltou
    expect(telemetryEvidenceNowMs(NOW, NOW - 10 * MIN, Number.NaN)).toBe(NOW - 10 * MIN + LATEST_TELEMETRY_POLL_MS + TELEMETRY_CHECK_GRACE_MS);
    expect(telemetryEvidenceNowMs(NOW, NOW - 10 * MIN, 5 * MIN)).toBe(NOW - 5 * MIN + TELEMETRY_CHECK_GRACE_MS);
  });
});

const base: StationNowInput = {
  isOnline: true, freshness: 'fresh', hasTelemetry: true, soilMoisture: 40, soilFault: false,
  rainDetected: false, targetMoisture: 55, valveOpen: false, valvePending: false, valveEndsAt: null,
  otaInProgress: false, enableWeatherControl: false, nextRun: null, nowMs: NOW, tzOffset: -3,
};

describe('web 5.82.1 — topo quando o SITE não consegue conferir', () => {
  it('WEB-5821-07 consulta falhando: "Não deu para conferir", nunca culpa a estação', () => {
    const v = assessStationNow({ ...base, freshness: 'stale', telemetryCheckFailed: true });
    expect(v.level).toBe('attention');
    expect(v.headline).toBe('Não deu para conferir as leituras');
    expect(v.detail).toContain('internet deste aparelho');
    expect(v.headline).not.toMatch(/Sem leituras recentes|Tudo certo/);
  });

  it('WEB-5821-08 sem o campo ou com false: como antes', () => {
    expect(assessStationNow({ ...base }).headline).toBe('Tudo certo');
    expect(assessStationNow({ ...base, freshness: 'stale', telemetryCheckFailed: false }).headline).toBe('Sem leituras recentes');
  });

  it('WEB-5821-09 offline e válvula em dúvida continuam vencendo', () => {
    expect(assessStationNow({ ...base, isOnline: false, telemetryCheckFailed: true }).headline).toBe('Estação offline');
    expect(
      assessStationNow({ ...base, telemetryCheckFailed: true, command: { busyAction: null, uncertain: true } }).headline,
    ).toBe('Estado da válvula não confirmado');
  });
});

describe('web 5.82.1 — guardas no código', () => {
  it('WEB-5821-10 a leitura mais recente é conferida ao voltar para a aba', () => {
    const hook = src('features/telemetry/hooks/useLatestTelemetry.ts');
    expect(hook).toMatch(/refetchOnWindowFocus:\s*true/);
    expect(hook).toContain('LATEST_TELEMETRY_POLL_MS');
  });

  it('WEB-5821-11 o Monitor mede a idade com a prova, não com o relógio solto', () => {
    const page = src('pages/MonitorPage.tsx');
    const call = page.slice(page.indexOf('classifyTelemetryFreshness('), page.indexOf('classifyTelemetryFreshness(') + 260);
    expect(call).toContain('telemetryEvidenceNowMs(nowMs, dataUpdatedAt');
    expect(page).toContain('telemetryCheckFailed={telemetryCheckFailed}');
    expect(page).toContain('data-testid="telemetry-freshness-badge"');
  });

  it('WEB-5821-12 nenhuma outra tela classifica a idade da leitura sem a prova', () => {
    const root = resolve(__dirname, '..');
    const files = (readdirSync(root, { recursive: true }) as string[])
      .map((f) => String(f).split(sep).join('/'))
      .filter((f) => /\.(ts|tsx)$/.test(f) && !f.startsWith('test/') && f !== 'shared/lib/formatters.ts');
    let checked = 0;
    for (const f of files) {
      const s = src(f);
      const calls = s.split('classifyTelemetryFreshness(').length - 1;
      if (calls === 0) continue;
      checked += 1;
      const withEvidence = s.split('telemetryEvidenceNowMs(').length - 1;
      expect(calls <= withEvidence, `${f}: classifyTelemetryFreshness sem telemetryEvidenceNowMs`).toBe(true);
    }
    expect(checked).toBeGreaterThan(0);
  });
});
