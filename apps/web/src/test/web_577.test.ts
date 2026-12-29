/**
 * Testes da 5.77.0: Gráficos, Logs e Agendas mais simples (UX-14..17), aprovados pelo titular
 * em 11/12/2026 a partir dos prints, e o seletor de horário novo da agenda.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { chipAccessibleName, chipTextColor, coverageSentence, SENSOR_SERIES } from '../features/telemetry/components/TelemetryChartCard';
import { isAlertLog, matchesCategory, PRIMARY_LOG_CATEGORIES, stationDayLabel, stationTimeLabel } from '../features/events/model/logFilters';
import type { ActivityLogModel } from '../features/events/model/event.types';
import { joinTime, parseField, splitTime, stepTime } from '../features/schedules/model/timePicker';
// v5.78.0: o seletor TimePicker24 deu lugar ao relógio analógico (ClockTimePicker, testes em web_578)
import { ClockTimePicker } from '../features/schedules/components/ClockTimePicker';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\{\/\*[\s\S]*?\*\/\}/g, '').replace(/^\s*\/\/.*$/gm, '');

const log = (o: Partial<ActivityLogModel>): ActivityLogModel => ({
  id: 'x', timestamp: new Date('2026-12-11T10:00:00Z'), type: 'info', source: 'command', message: 'm', result: 'success',
  reason: null, commandId: null, details: null, isFromSchedule: false, isManualCommand: true, isSecurityOrAlert: false, ...o,
});

describe('UX-14 Gráficos', () => {
  it('WEB-577-01 chip aceso legível: escolhe o texto (branco ou escuro) de maior contraste com a cor do sensor', () => {
    for (const c of ['#FB8C00', '#C0A000', '#1E88E5']) expect(chipTextColor(c)).toBe('#0D1218');
    for (const c of ['#6D4C41', '#8E24AA', '#D81B60']) expect(chipTextColor(c)).toBe('#FFFFFF');
    expect(chipTextColor('inválida')).toBe('#FFFFFF');
  });

  it('WEB-577-02 nomes curtos únicos em todos os sensores; nome completo continua no aria-label', () => {
    const shorts = SENSOR_SERIES.map((s) => s.short);
    expect(shorts).toEqual(['Solo', 'Umidade do ar', 'Temperatura', 'Pressão', 'Luz', 'Chuva', 'UV']);
    expect(new Set(shorts).size).toBe(shorts.length);
    // v5.90.0 (WEB-TEST-01): em vez de ler o código-fonte, confere o resultado para cada sensor: o nome
    // lido pelo leitor de tela traz o nome completo E o texto visível do chip (WCAG 2.5.3)
    for (const s of SENSOR_SERIES) {
      const fullName = `${s.label}${s.unit ? ` (${s.unit})` : ''}`;
      const name = chipAccessibleName(s.short, fullName);
      expect(name, s.key).toContain(fullName);
      expect(name.toLowerCase(), s.key).toContain(s.short.toLowerCase());
    }
  });

  it('WEB-577-03 frase da cobertura sem jargão (LTTB, DynamoDB, "amostradas")', () => {
    const full = coverageSentence({ rawScannedCount: 800, partialWindow: false, downsampled: true }, 200);
    expect(full).toBe('Mostrando 200 pontos que resumem 800 leituras deste período.');
    expect(coverageSentence({ rawScannedCount: 50, partialWindow: false, downsampled: false }, 50)).toBe('Mostrando todas as 50 leituras deste período.');
    expect(coverageSentence({ rawScannedCount: 3000, partialWindow: true, downsampled: true }, 180)).toContain('Escolha um período menor');
    const telas = semComentarios(src('features/telemetry/components/TelemetryChartCard.tsx')) + semComentarios(src('pages/ChartsPage.tsx'));
    expect(telas).not.toMatch(/LTTB|DynamoDB|AWS Lambda|amostradas/);
  });

  it('WEB-577-04 ordem da tela: sensores → gráfico → resumo → cobertura (gráfico sobe no celular)', () => {
    const c = src('features/telemetry/components/TelemetryChartCard.tsx');
    const chips = c.indexOf('aria-label="Sensores no gráfico (legenda)"');
    const chart = c.indexOf('ref={chartContainerRef}');
    const stats = c.indexOf('data-testid="chart-stats"');
    const cov = c.indexOf('data-testid="chart-coverage"');
    expect(chips).toBeGreaterThan(0);
    expect(chips < chart && chart < stats && stats < cov).toBe(true);
    for (const k of ["{ k: 'Última'", "{ k: 'Mínima'", "{ k: 'Média'", "{ k: 'Máxima'"]) expect(c).toContain(k);
  });
});

describe('UX-15 Logs', () => {
  it('WEB-577-05 5 filtros principais na ordem combinada; "Alertas" pega falha, sem confirmação e segurança', () => {
    expect(PRIMARY_LOG_CATEGORIES).toEqual(['all', 'irrigation', 'schedule', 'alerts', 'ota_config']);
    expect(isAlertLog(log({ result: 'failed', type: 'error' }))).toBe(true);
    expect(isAlertLog(log({ status: 'unconfirmed' }))).toBe(matchesCategory(log({ status: 'unconfirmed' }), 'unconfirmed'));
    expect(isAlertLog(log({}))).toBe(false);
    expect(matchesCategory(log({ type: 'error' }), 'alerts')).toBe(true);
  });

  it('WEB-577-06 grupos por dia no fuso da estação (Hoje, Ontem, dia da semana) e hora na linha', () => {
    const now = Date.parse('2026-12-11T12:00:00Z'); // 09:00 em UTC−3
    expect(stationDayLabel(new Date('2026-12-11T05:00:00Z'), -3, now)).toBe('Hoje');
    expect(stationDayLabel(new Date('2026-12-11T02:00:00Z'), -3, now)).toBe('Ontem'); // 23:00 de 10/12 na estação
    expect(stationDayLabel(new Date('2026-12-09T15:00:00Z'), -3, now)).toBe('qua., 09/12/2026');
    expect(stationDayLabel(null, -3, now)).toBe('Sem data');
    expect(stationTimeLabel(new Date('2026-12-11T06:43:32Z'), -3)).toBe('03:43:32');
  });

  it('WEB-577-07 nº da operação fora da linha (fica no detalhe) e caixinhas só no modo "Selecionar"', () => {
    const tl = src('features/events/components/EventsTimeline.tsx');
    expect(tl).not.toContain('Operação {log.commandId}');
    expect(tl).not.toContain("'Registro no servidor · '");
    expect(tl).toContain('{canManage && selectMode && (');
    expect(tl).toContain('data-testid="log-select-mode"');
    expect(tl).toContain('data-testid="log-more-filters"');
    expect(src('features/events/components/EventAuditModal.tsx')).toContain('log.commandId');
    expect(semComentarios(src('pages/LogsPage.tsx'))).not.toMatch(/ACK/);
  });
});

describe('UX-16 Agendas', () => {
  it('WEB-577-08 sem "IA climática" em nenhuma tela ou aviso (é a previsão de chuva, não IA)', () => {
    for (const f of ['features/schedules/components/ScheduleList.tsx', 'features/notifications/model/notifications.ts', 'shared/glossary.ts', 'pages/LoginPage.tsx']) {
      expect(semComentarios(src(f)), f).not.toMatch(/IA clim/i);
    }
  });

  it('WEB-577-09 "Ativas" e "Limite" num quadro só, com o limite do convidado separado', () => {
    const s = src('features/schedules/components/ScheduleList.tsx');
    expect(s).toContain('data-testid="schedules-count-tile"');
    expect(s).toContain('`Limite: ${ownerCount} de ${OWNER_MAX_SCHEDULES}`');
    expect(s).toContain('`Suas vagas: ${demoSessionScheduleCount} de ${DEMO_MAX_SCHEDULES_PER_SESSION}`');
    expect(s).toContain('grid grid-cols-2 lg:grid-cols-3 gap-3');
  });
});

describe('UX-17 seletor de horário', () => {
  it('WEB-577-10 passos: hora de 1 em 1 com volta; minuto de 5 em 5 encaixando no múltiplo', () => {
    expect(stepTime('23:10', 'h', 1)).toBe('00:10');
    expect(stepTime('00:10', 'h', -1)).toBe('23:10');
    expect(stepTime('07:26', 'm', 1)).toBe('07:30');
    expect(stepTime('07:26', 'm', -1)).toBe('07:25');
    expect(stepTime('07:25', 'm', -1)).toBe('07:20');
    expect(stepTime('07:55', 'm', 1)).toBe('07:00');
    expect(stepTime('07:00', 'm', -1)).toBe('07:55');
  });

  it('WEB-577-11 digitação: só 00–23 e 00–59; vazio ou fora volta ao anterior (null); sempre 24 h', () => {
    expect(parseField('7', 'h')).toBe(7);
    expect(parseField('23', 'h')).toBe(23);
    expect(parseField('24', 'h')).toBeNull();
    expect(parseField('60', 'm')).toBeNull();
    expect(parseField('', 'm')).toBeNull();
    expect(parseField('a5', 'm')).toBe(5);
    expect(joinTime(7, 5)).toBe('07:05');
    expect(splitTime('lixo')).toEqual({ h: 8, m: 0 });
  });

  it('WEB-577-12 acessível: campos spinbutton com valor e rótulo ligado ao campo da hora (agora no relógio 5.78.0)', () => {
    const html = renderToStaticMarkup(createElement(ClockTimePicker, { id: 'schedule-time-input', value: '06:30', onChange: () => undefined }));
    expect(html).toContain('role="spinbutton"');
    expect(html).toContain('aria-valuenow="6"');
    expect(html).toContain('aria-valuenow="30"');
    expect(html).toContain('id="schedule-time-input"');
    expect(html).toMatch(/inputmode="numeric"/i);
    const modal = src('features/schedules/components/ScheduleFormModal.tsx');
    expect(modal).not.toContain('type="time"');
    expect(modal).toContain('<ClockTimePicker id="schedule-time-input"');
    expect(modal).toContain('htmlFor="schedule-time-input"');
  });
});
