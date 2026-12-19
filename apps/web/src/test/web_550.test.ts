/**
 * Testes da 5.50.0: cartão único "Localização da estação" (cidade + GPS + coordenadas +
 * fuso + previsão de chuva com UM salvar) e agendas no horário local da estação.
 */
import { readFileSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  describeSuggestion,
  formatOffsetHm,
  suggestOffsetFromTimeZone,
  timezoneChangeNotice,
  validateLocationDraft,
} from '../features/station-settings/model/stationLocation';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
const JULHO = new Date('2026-07-01T12:00:00Z');

describe('WEB-550 localização da estação e fuso', () => {
  it('WEB-550-01 fuso sugerido pela cidade: os 4 do Brasil, meia hora e desconhecido', () => {
    expect(suggestOffsetFromTimeZone('America/Sao_Paulo', JULHO)).toEqual({ kind: 'ok', offset: -3 });
    expect(suggestOffsetFromTimeZone('America/Campo_Grande', JULHO)).toEqual({ kind: 'ok', offset: -4 });
    expect(suggestOffsetFromTimeZone('America/Rio_Branco', JULHO)).toEqual({ kind: 'ok', offset: -5 });
    expect(suggestOffsetFromTimeZone('America/Noronha', JULHO)).toEqual({ kind: 'ok', offset: -2 });
    expect(suggestOffsetFromTimeZone('Asia/Kolkata', JULHO)).toEqual({ kind: 'fraction', offset: 5.5 });
    expect(suggestOffsetFromTimeZone('Fuso/Inexistente', JULHO)).toEqual({ kind: 'unknown' });
    expect(suggestOffsetFromTimeZone(undefined, JULHO)).toEqual({ kind: 'unknown' });
  });

  it('WEB-550-02 mensagens: preenchido e destacado; meia hora não é preenchida', () => {
    expect(describeSuggestion({ kind: 'ok', offset: -4 }, 'cidade')).toEqual({
      tone: 'success',
      text: 'Fuso ajustado para UTC−4 conforme a cidade. Confira antes de salvar.',
    });
    const meia = describeSuggestion({ kind: 'fraction', offset: 5.5 }, 'cidade');
    expect(meia.tone).toBe('warning');
    expect(meia.text).toContain('UTC+5:30');
    expect(meia.text).toContain('só horas inteiras');
    expect(describeSuggestion({ kind: 'unknown' }, 'aparelho').tone).toBe('warning');
    expect(formatOffsetHm(-9.5)).toBe('UTC−9:30');
    expect(formatOffsetHm(5.75)).toBe('UTC+5:45');
  });

  it('WEB-550-03 validação do rascunho inteiro antes do único salvar', () => {
    const base = { latStr: '-20.47', lonStr: '-54.62', enableWeather: true, timezoneOffset: -4 };
    expect(validateLocationDraft(base)).toEqual({
      ok: true,
      value: { latitude: -20.47, longitude: -54.62, enableWeatherControl: true, timezoneOffset: -4 },
    });
    expect(validateLocationDraft({ ...base, latStr: ' ' }).ok).toBe(false); // GPS-1: vazio não vira 0
    expect(validateLocationDraft({ ...base, latStr: '91' }).ok).toBe(false);
    expect(validateLocationDraft({ ...base, lonStr: 'abc' }).ok).toBe(false);
    expect(validateLocationDraft({ ...base, latStr: '0', lonStr: '0' }).ok).toBe(false); // previsão exige posição real
    expect(validateLocationDraft({ ...base, latStr: '0', lonStr: '0', enableWeather: false }).ok).toBe(true);
    expect(validateLocationDraft({ ...base, timezoneOffset: 5.5 }).ok).toBe(false);
    expect(validateLocationDraft({ ...base, timezoneOffset: 15 }).ok).toBe(false);
  });

  it('WEB-550-04 aviso quando o fuso muda (agendas passam a seguir o novo horário)', () => {
    expect(timezoneChangeNotice(-3, -3)).toBeNull();
    const aviso = timezoneChangeNotice(-3, -4) ?? '';
    expect(aviso).toContain('horário local UTC−4');
    expect(aviso).toContain('hoje: UTC−3');
  });

  it('WEB-550-05 um só cartão grava localização, fuso e previsão juntos; Demo só leitura', () => {
    const card = src('features/station-settings/components/StationLocationCard.tsx');
    expect(card).toMatch(/updateDeviceOperationalSettings\(originDeviceId, \{\s*\.\.\.result\.value,/); // v5.73.0: + nome do local
    expect(card).toContain('Localização da estação');
    expect(card).toContain('Salvar localização');
    expect(card).toContain('não acompanha horário de verão');
    expect(card).toContain('applySuggestion(place.timeZone');
    expect(card).toContain('applySuggestion(browserTimeZone()');
    expect((card.match(/disabled=\{disabled/g) ?? []).length).toBeGreaterThanOrEqual(6);
    expect(existsSync(resolve(__dirname, '../features/station-settings/components/WeatherGpsCard.tsx'))).toBe(false);
    const page = src('pages/SettingsPage.tsx');
    // v5.79.0 (UX-24): o convidado nem recebe o cartão (vê GuestSettingsSummary antes das abas)
    expect(page).toContain('<StationLocationCard device={selectedDevice} />');
    expect(page.indexOf('<GuestSettingsSummary')).toBeLessThan(page.indexOf('<StationLocationCard'));
    expect(page).not.toContain('WeatherGpsCard');
  });

  it('WEB-550-06 parâmetros operacionais não gravam mais o fuso (sem sobrescrever o novo)', () => {
    // só o código conta (o histórico no cabeçalho cita o campo antigo)
    const op = src('features/station-settings/components/OperationalSettingsCard.tsx').replace(/\/\*[\s\S]*?\*\//g, '');
    expect(op).not.toContain('timezoneOffset');
    expect(op).not.toContain('op-timezone-select');
  });

  it('WEB-550-07 formulário de agenda mostra o fuso da estação (não mais "Brasília" fixo)', () => {
    const modal = src('features/schedules/components/ScheduleFormModal.tsx');
    expect(modal).not.toContain('horário de Brasília (UTC-3)');
    expect(modal).toContain('horário local da estação ({formatOffset(timezoneOffset)})');
    expect(src('features/schedules/components/ScheduleList.tsx')).toContain('timezoneOffset={tz}');
  });

  it('WEB-550-08 toda formatação de horário recebe o fuso da estação', () => {
    const files = [
      'features/telemetry/model/readingsQuery.ts',
      'features/telemetry/components/TelemetryChartCard.tsx',
      'features/telemetry/components/TelemetryReadingsTable.tsx',
      'features/telemetry/components/StationTechDetails.tsx',
      'features/events/components/OperationTimeline.tsx',
      'features/events/components/EventAuditModal.tsx',
      'features/events/components/EventsTimeline.tsx',
      'pages/MonitorPage.tsx',
    ];
    // conta os argumentos de cada chamada respeitando parênteses aninhados
    // web 5.86.0: três chamadas do gráfico passaram para `formatSpanMoment` (mesmo fuso, com o ano em
    // períodos de meses); as duas funções contam, e nas duas o fuso é o 2º argumento.
    const argCounts = (code: string, key: string): number[] => {
      const out: number[] = [];
      for (let i = code.indexOf(key); i >= 0; i = code.indexOf(key, i + 1)) {
        let depth = 1;
        let commas = 0;
        for (let j = i + key.length; j < code.length && depth > 0; j++) {
          const ch = code[j];
          if (ch === '(' || ch === '[' || ch === '{') depth++;
          else if (ch === ')' || ch === ']' || ch === '}') depth--;
          else if (ch === ',' && depth === 1) commas++;
        }
        out.push(commas + 1);
      }
      return out;
    };
    let total = 0;
    for (const f of files) {
      for (const n of [...argCounts(src(f), 'formatWithDeviceTimezone('), ...argCounts(src(f), 'formatSpanMoment(')]) {
        total++;
        expect(n, f).toBeGreaterThanOrEqual(2);
      }
    }
    expect(total).toBeGreaterThanOrEqual(10);
  });

  it('WEB-550-09 versão 5.50.x ou posterior', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.[5-9]\d\.\d+$/);
  });
});
