/**
 * Testes da 5.80.0: login sem jargão (UX-25), textos que cabem no celular (UX-26), cabeçalho
 * de página enxuto no celular (UX-27), filtros das Agendas em 2 linhas com menu "⋯" (UX-28) e
 * abas de Configurações sem aba escondida (UX-29). Pedido do titular, 11/12/2026.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { formatPressureCompact } from '../features/telemetry/components/TelemetryReadingsTable';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');
const semComentarios = (s: string) => s.replace(/\{\/\*[\s\S]*?\*\/\}/g, '').replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');

describe('WEB-580 UX-25: login', () => {
  const login = semComentarios(src('pages/LoginPage.tsx'));

  it('WEB-580-01 sem jargão nos títulos e textos de abertura', () => {
    for (const j of ['Multi-Cloud', 'Edge Computing', 'Serverless Data Plane', 'Transações ACID', 'Zero-Trust', 'Autenticação federada', 'OAuth 2.0', 'Multi-Tenant', 'Novo Cliente', 'Acessar Painel de Controle']) {
      expect(login, j).not.toContain(j);
    }
    expect(login).toContain('Irrigação automática, controlada de qualquer lugar.');
  });

  it('WEB-580-02 termos técnicos continuam, pequenos, embaixo de cada quadro', () => {
    for (const t of ['ESP32 · FreeRTOS', 'AWS IoT Core (mTLS)', 'JWT RS256', 'Open-Meteo']) expect(login).toContain(t);
  });

  it('WEB-580-03 2 abas (Titular | Convidado); cadastro simulado num link com volta', () => {
    expect(login).toContain('grid grid-cols-2 rounded-xl bg-sunken p-1 mb-6 gap-1');
    expect(login).toContain('Titular');
    expect(login).toContain('data-testid="login-signup-sim"');
    expect(login).toContain('data-testid="login-back"');
    expect(login).toContain('Simulação: nada é gravado');
    expect(login).toContain('data-testid="login-mobile-intro"');
  });
});

describe('WEB-580 UX-26/27: celular', () => {
  it('WEB-580-04 textos dos cards de sensor em até 2 linhas, mais curtos', () => {
    const grid = src('features/telemetry/components/SensorSummaryGrid.tsx');
    expect(grid).toContain('mt-1.5 line-clamp-2" data-testid="sensor-sublabel"');
    expect(grid).toContain("`${belowTarget ? 'Abaixo da' : 'Na'} meta de ${targetSoilMoisture.toFixed(0)}%`");
    expect(grid).not.toContain('Umidade relativa ambiente');
  });

  it('WEB-580-05 pressão sem casa decimal na lista do celular', () => {
    expect(formatPressureCompact(1015.3)).toBe('1015 hPa');
    expect(formatPressureCompact(1015.6)).toBe('1016 hPa');
    expect(formatPressureCompact(null)).toBe('—');
    expect(formatPressureCompact(Number.NaN)).toBe('—');
  });

  it('WEB-580-06 selo da válvula numa linha; saúde com 2 linhas no subtítulo', () => {
    expect(src('features/irrigation/components/ValveControlCard.tsx')).toContain('shrink-0 whitespace-nowrap inline-flex');
    expect(src('features/telemetry/components/StationHealthCard.tsx')).toContain('block line-clamp-2">{t.sub}');
  });

  it('WEB-580-07 cabeçalho: descrição só a partir de 640 px; a estação fica', () => {
    const h = src('shared/ui/PageHeader.tsx');
    expect(h).toContain('className="hidden sm:inline" data-testid="page-header-description"');
    expect(h).toContain('Estação <strong');
  });
});

describe('WEB-580 UX-28/29: Agendas e Configurações', () => {
  it('WEB-580-08 Agendas: filtros numa caixa só, ações em lote no menu "⋯" (só titular)', () => {
    const s = src('features/schedules/components/ScheduleList.tsx');
    expect(s).toContain('data-testid="schedules-filters"');
    expect(s).toContain("{!isDemoUser && (activeCount > 0 || pausedCount > 0) && (");
    expect(s).toContain('aria-haspopup="menu"');
    expect(s).toContain('role="menuitem"');
    expect(s).toContain("if (e.key === 'Escape') { setOpen(false); btnRef.current?.focus(); }");
    expect(s).toContain('{activeCount} de {schedules.length}');
  });

  it('WEB-580-09 Configurações: abas quebram linha; intervalos 2×2', () => {
    expect(src('pages/SettingsPage.tsx')).toContain('className="flex flex-wrap gap-1 p-1 rounded-xl bg-sunken max-w-full"');
    expect(src('pages/SettingsPage.tsx')).not.toContain('bg-sunken overflow-x-auto max-w-full');
    expect(src('features/station-settings/components/NvsCalibrationCard.tsx')).toContain('grid grid-cols-2 lg:grid-cols-4 gap-2" data-testid="nvs-intervals"');
  });
});
