/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/components/SensorSummaryGrid.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-08T22:00:00Z (UTC)
 * VERSÃO: v5.87.0 (WEB-NULL-ZERO-01: sensor sem valor mostra "Sem leitura", nunca 0); v5.67.0
 * PROPÓSITO: Grid responsivo dos 6 sensores ambientais e de solo (paridade visual e
 *            semântica com `sensor_cards.dart` do aplicativo Flutter).
 * CHANGELOG:
 * - v5.73.0: (UX-08) de volta a 2 linhas de 3 no computador (pedido do titular). Com `onOpenChart`,
 *            o clique abre o gráfico rápido das últimas 24 h na própria tela (sem trocar de página).
 * - v5.67.0: (SENS-01) com barômetro (BMP280, firmware 5.31.0+) o card de PRESSÃO DO AR,
 *            com a tendência de 3 h, ocupa o lugar da luminosidade. A luminosidade continua
 *            nos gráficos, no histórico e no CSV. Sem barômetro, nada muda.
 * =====================================================================================
 */

import React from 'react';
import { Link } from 'react-router-dom';
import {
  Thermometer,
  Droplets,
  Sprout,
  Sun,
  Sparkles,
  CloudRain,
  Cloud,
  AlertTriangle,
  Gauge,
} from 'lucide-react';
import { TelemetryModel } from '../model/telemetry.types';
import { SensorCapability } from '../../devices/model/device.types';
import { AgroColors } from '../../../shared/theme/agroColors';
import { describePressureTrend, PressureTrend } from '../model/pressureTrend';
import { describeSoilFault, soilFaultKind } from '../model/soilReading';
import { NO_READING, formatReading, hasReading } from '../model/sensorValue';

/** v5.67.0: faixa da barra de pressão (estação perto do nível do mar). */
const PRESSURE_BAR_MIN_HPA = 960;
const PRESSURE_BAR_MAX_HPA = 1060;

/** v5.67.0: a estação tem barômetro se mandou pressão ou se o BMP280 falhou nesta sessão. */
export function stationHasBarometer(t: TelemetryModel | null | undefined): boolean {
  if (!t) return false;
  return (t.pressureHpa !== null && t.pressureHpa !== undefined) || (t.bmpErrors ?? 0) > 0;
}

interface SensorSummaryGridProps {
  telemetry: TelemetryModel | null;
  isLoading: boolean;
  capabilities: SensorCapability[];
  targetSoilMoisture: number;
  /** v5.67.0: tendência de 3 h da pressão (ausente = "em cálculo"). */
  pressureTrend?: PressureTrend;
  /** v5.73.0 (UX-08): abre o gráfico rápido de 24 h da série (sem isso, o card leva à página de gráficos). */
  onOpenChart?: (chartKey: string) => void;
}

interface SensorCardItemProps {
  icon: React.ReactNode;
  label: string;
  value: string;
  subLabel?: string;
  accentColor: string;
  progressPct: number | null;
  isError?: boolean;
  /** v5.67.0: explicação ao passar o mouse. */
  hint?: string;
  testId?: string;
  /** v5.72.0 (UX-05): série do gráfico que o clique abre (`/charts?serie=`). */
  chartKey?: string;
  onOpenChart?: (chartKey: string) => void;
}

function SensorCardItem({
  icon,
  label,
  value,
  subLabel,
  accentColor,
  progressPct,
  isError = false,
  hint,
  testId,
  chartKey,
  onOpenChart,
}: SensorCardItemProps) {
  const clampedPct =
    progressPct !== null ? Math.max(0, Math.min(100, progressPct)) : null;
  const cardClass = `text-left w-full bg-white rounded-2xl border p-3 shadow-sm transition hover:shadow-md hover:border-[#90A4AE] focus:outline-none focus-visible:ring-2 focus-visible:ring-brand flex flex-col justify-between min-w-0 ${
    isError ? 'border-red-300 bg-red-50/20' : 'border-line'
  }`;
  const title = hint ? `${hint} · Toque para ver as últimas 24 h` : 'Toque para ver as últimas 24 h';
  const body = (
    <>
      <div className="flex items-start justify-between gap-2 sm:gap-3">
        <div className="min-w-0">
          <span className="text-xs font-bold text-ink-muted block truncate">
            {label}
          </span>
          <span
            className={`text-lg sm:text-xl font-extrabold mt-0.5 block tabular-nums whitespace-nowrap ${
              isError ? 'text-danger' : 'text-ink'
            }`}
          >
            {value}
          </span>
        </div>
        <div
          className="p-2 rounded-xl shrink-0"
          style={{
            backgroundColor: `${accentColor}1F`,
            color: accentColor,
          }}
        >
          {icon}
        </div>
      </div>

      <div className="mt-2.5">
        {clampedPct !== null ? (
          <div className="w-full h-1.5 rounded-full bg-sunken overflow-hidden">
            <div
              className="h-full rounded-full transition-all duration-500"
              style={{
                width: `${clampedPct}%`,
                backgroundColor: accentColor,
              }}
            />
          </div>
        ) : (
          <div className="h-1.5 rounded-full bg-red-100" />
        )}

        {subLabel && (
          // v5.80.0 (UX-26): até 2 linhas no celular, sem "…" no meio da frase
          <p className="text-xs font-medium text-ink-muted mt-1.5 line-clamp-2" data-testid="sensor-sublabel">
            {subLabel}
          </p>
        )}
      </div>
    </>
  );

  // v5.73.0 (UX-08): gráfico rápido na própria tela; sem o callback, continua levando à página de gráficos.
  if (onOpenChart && chartKey) {
    return (
      <button
        type="button"
        onClick={() => onOpenChart(chartKey)}
        title={title}
        data-testid={testId}
        className={cardClass}
      >
        {body}
        {/* v5.89.0 (WEB-A11Y-03): o nome do card é o texto que se vê (nome, valor e frase de apoio); só a
            ação entra escondida. Antes o `aria-label` trocava o texto e o comando de voz não achava o card. */}
        <span className="sr-only">. Ver as últimas 24 horas</span>
      </button>
    );
  }
  return (
    <Link
      to={chartKey ? `/charts?serie=${chartKey}` : '/charts'}
      title={hint ? `${hint} · Toque para ver o gráfico` : 'Toque para ver o gráfico'}
      data-testid={testId}
      className={cardClass}
    >
      {body}
      <span className="sr-only">. Ver gráfico</span>
    </Link>
  );
}

export function SensorSummaryGrid({
  telemetry,
  isLoading,
  capabilities,
  targetSoilMoisture,
  pressureTrend,
  onOpenChart,
}: SensorSummaryGridProps) {
  if (isLoading && !telemetry) {
    return (
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
        {Array.from({ length: 6 }).map((_, idx) => (
          <div
            key={idx}
            className="bg-surface rounded-2xl border border-line p-4 h-32 animate-pulse flex flex-col justify-between"
          >
            <div className="flex justify-between">
              <div className="space-y-2">
                <div className="w-20 h-3 bg-slate-200 rounded" />
                <div className="w-16 h-6 bg-slate-200 rounded" />
              </div>
              <div className="w-11 h-11 rounded-2xl bg-slate-200" />
            </div>
            <div className="w-full h-2 bg-slate-200 rounded-full" />
          </div>
        ))}
      </div>
    );
  }

  if (!telemetry) return null;

  const cards: SensorCardItemProps[] = [];

  // web 5.87.0 (WEB-NULL-ZERO-01 + WEB-NOW-SENSOR-01): sensor sem valor mostra "Sem leitura" (antes "0 %"
  // quando o campo faltava e "ERRO I2C" quando o sensor falhava). O motivo fica na linha de baixo.
  const MISSING_FIELD = 'A leitura veio sem este valor';

  if (capabilities.includes('air')) {
    const tempOk = telemetry.ahtOk && hasReading(telemetry.airTemp);
    cards.push({
      icon: <Thermometer className="w-5 h-5" />,
      label: 'Temp. do Ar',
      chartKey: 'temp',
      value: tempOk ? formatReading(telemetry.airTemp, 1, '°C') : NO_READING,
      subLabel: tempOk
        ? 'Sensor AHT20'
        : telemetry.ahtOk
          ? MISSING_FIELD
          : 'O sensor do ar não respondeu',
      accentColor: tempOk ? AgroColors.sensorTemp : AgroColors.error,
      progressPct: tempOk && telemetry.airTemp !== null ? (telemetry.airTemp / 50) * 100 : null,
      isError: !tempOk,
    });

    const humOk = telemetry.ahtOk && hasReading(telemetry.airHumidity);
    cards.push({
      icon: <Droplets className="w-5 h-5" />,
      label: 'Umid. do Ar',
      chartKey: 'air_hum',
      value: humOk ? formatReading(telemetry.airHumidity, 0, '%') : NO_READING,
      subLabel: humOk
        ? 'Umidade do ar'
        : telemetry.ahtOk
          ? MISSING_FIELD
          : 'Confira a ligação do sensor do ar',
      accentColor: humOk ? AgroColors.sensorHumidity : AgroColors.error,
      progressPct: humOk ? telemetry.airHumidity : null,
      isError: !humOk,
    });
  }

  if (capabilities.includes('soil')) {
    const soilPct = telemetry.soilMoisture;
    const soilMissing = !telemetry.soilFault && !hasReading(soilPct);
    const belowTarget = soilPct !== null && soilPct < targetSoilMoisture;
    // v5.69.0 (WEB-SOIL-01): leitura alta = "fora do solo"; leitura baixa = "sem sinal"; com a leitura bruta.
    const soilKind = soilFaultKind(telemetry);
    const soilText = soilKind ? describeSoilFault(soilKind, telemetry.soilRaw) : null;
    cards.push({
      icon: telemetry.soilFault ? (
        <AlertTriangle className="w-5 h-5" />
      ) : (
        <Sprout className="w-5 h-5" />
      ),
      label: telemetry.soilFault ? 'Falha no Solo' : 'Umid. do Solo',
      chartKey: 'soil',
      value: soilText ? soilText.value : formatReading(soilPct, 0, '%'),
      subLabel: soilText
        ? soilText.subLabel
        : soilMissing
          ? telemetry.soilOutOfRange
            ? 'O sensor mandou um valor impossível'
            : MISSING_FIELD
          : `${belowTarget ? 'Abaixo da' : 'Na'} meta de ${targetSoilMoisture.toFixed(0)}%`,
      accentColor: telemetry.soilFault || soilMissing ? AgroColors.error : AgroColors.sensorSoil,
      progressPct: telemetry.soilFault || soilMissing ? null : soilPct,
      isError: telemetry.soilFault || soilMissing,
    });
  }

  if (capabilities.includes('air') && stationHasBarometer(telemetry)) {
    const p = telemetry.pressureHpa ?? null;
    const falling = pressureTrend?.kind === 'falling' || pressureTrend?.kind === 'falling_fast';
    cards.push({
      icon: <Gauge className="w-5 h-5" />,
      label: 'Pressão do Ar',
      chartKey: 'pressure',
      value: p !== null ? `${p.toFixed(0)} hPa` : NO_READING,
      subLabel:
        p !== null
          ? describePressureTrend(pressureTrend ?? { kind: 'unknown', deltaHpa: null, label: '' })
          : 'Barômetro BMP280 sem leitura agora',
      accentColor: p === null ? AgroColors.error : falling ? AgroColors.info : AgroColors.sensorPressure,
      progressPct:
        p !== null
          ? ((p - PRESSURE_BAR_MIN_HPA) / (PRESSURE_BAR_MAX_HPA - PRESSURE_BAR_MIN_HPA)) * 100
          : null,
      isError: p === null,
      hint:
        'Pressão medida na própria estação (BMP280), sem correção para o nível do mar. ' +
        'O que importa é a tendência em 3 h: queda firme costuma anteceder chuva.',
      testId: 'sensor-card-pressure',
    });
  } else if (capabilities.includes('light')) {
    cards.push({
      icon: <Sun className="w-5 h-5" />,
      label: 'Luminosidade',
      chartKey: 'light',
      value: formatReading(telemetry.lightLevel, 0, '%'),
      subLabel: hasReading(telemetry.lightLevel) ? 'Incidência solar (LDR GPIO 33)' : MISSING_FIELD,
      accentColor: '#D97706',
      progressPct: telemetry.lightLevel,
      isError: !hasReading(telemetry.lightLevel),
    });
  }

  if (capabilities.includes('uv')) {
    cards.push({
      icon: <Sparkles className="w-5 h-5" />,
      label: 'Índice UV',
      chartKey: 'uv',
      value: formatReading(telemetry.uvIndex, 1),
      subLabel:
        telemetry.uvIndex === null
          ? MISSING_FIELD
          : telemetry.uvIndex >= 8
            ? 'Radiação muito alta'
            : telemetry.uvIndex >= 3
              ? 'Radiação moderada'
              : 'Radiação baixa',
      accentColor: AgroColors.sensorUv,
      progressPct: telemetry.uvIndex === null ? null : (telemetry.uvIndex / 11) * 100,
      isError: telemetry.uvIndex === null,
    });
  }

  if (capabilities.includes('rain')) {
    cards.push({
      icon: telemetry.rainDetected ? (
        <CloudRain className="w-5 h-5" />
      ) : (
        <Cloud className="w-5 h-5" />
      ),
      label: telemetry.rainDetected ? 'Chovendo agora' : 'Chuva',
      chartKey: 'rain',
      value: formatReading(telemetry.rainPct, 0, '%'),
      subLabel: telemetry.rainDetected
        ? 'A estação segura a rega enquanto chove'
        : telemetry.rainPct === null
          ? MISSING_FIELD
          : 'Sem chuva', // v5.79.0 (UX-22): sem o valor bruto do sensor (ADC) na tela inicial
      accentColor: telemetry.rainDetected ? AgroColors.info : AgroColors.sensorRain,
      progressPct: telemetry.rainPct,
      isError: !telemetry.rainDetected && telemetry.rainPct === null,
    });
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-3 px-1">
        <h2 className="text-sm font-bold uppercase tracking-wider text-ink-muted">
          <span className="sm:hidden">Sensores agora</span>
          <span className="hidden sm:inline">Sensores agora</span>
        </h2>
        <span className="text-xs font-semibold text-brand">
          {cards.length}<span className="hidden sm:inline"> sensores monitorados</span><span className="sm:hidden"> sensores</span>
        </span>
      </div>
      {/* v5.73.0 (UX-08): 2 linhas de 3 no computador (6 numa linha ficou espalhado na tela larga) */}
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 sm:gap-3" data-testid="sensor-grid">
        {cards.map((card, index) => (
          <SensorCardItem key={index} {...card} onOpenChart={onOpenChart} />
        ))}
      </div>
    </div>
  );
}