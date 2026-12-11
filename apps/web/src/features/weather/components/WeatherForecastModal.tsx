/**
 * =====================================================================================
 * ARQUIVO: src/features/weather/components/WeatherForecastModal.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-02T05:15:00-03:00
 * VERSÃO: v5.24.3
 * PROPÓSITO: Modal de Previsão Meteorológica de 7 Dias (paridade com `weather_screen.dart`).
 * CHANGELOG:
 * - v5.73.0: (UX-10) diz de onde é a previsão (local da estação; o convidado vê só a região
 *            aproximada), barra da faixa de temperatura da semana e barra da chance de chuva;
 *            nota da rega automática em linguagem simples e só com a pausa por chuva ligada.
 * =====================================================================================
 */

import { Dialog } from '../../../shared/ui';
import {
  Sun,
  Cloud,
  CloudFog,
  CloudDrizzle,
  CloudRain,
  CloudLightning,
  Droplets,
  MapPin,
} from 'lucide-react';
import {
  getWmoWeatherInfo,
  WeatherForecastData,
  WmoWeatherInfo,
} from '../model/weather.types';

interface WeatherForecastModalProps {
  isOpen: boolean;
  forecast: WeatherForecastData | null;
  /** v5.73.0 (UX-10): nome do local da estação (o convidado recebe só "região aproximada"). */
  placeLabel: string;
  enableWeatherControl: boolean;
  onClose: () => void;
}

export function renderWmoIcon(kind: WmoWeatherInfo['kind'], className = 'w-6 h-6') {
  switch (kind) {
    case 'sun':
      return <Sun className={`${className} text-amber-400`} />;
    case 'fog':
      return <CloudFog className={`${className} text-slate-400`} />;
    case 'drizzle':
      return <CloudDrizzle className={`${className} text-sky-400`} />;
    case 'rain':
    case 'heavy_rain':
      return <CloudRain className={`${className} text-blue-500`} />;
    case 'storm':
      return <CloudLightning className={`${className} text-amber-500`} />;
    default:
      return <Cloud className={`${className} text-slate-400`} />;
  }
}

function formatDayLabel(dateIso: string, index: number): string {
  if (index === 0) return 'Hoje';
  const [yyyy, mm, dd] = dateIso.split('-').map(Number);
  const dt = new Date(yyyy, (mm || 1) - 1, dd || 1);
  const weekday = dt.toLocaleDateString('pt-BR', { weekday: 'long' });
  const cap = weekday.charAt(0).toUpperCase() + weekday.slice(1);
  return `${cap}, ${String(dd).padStart(2, '0')}/${String(mm).padStart(2, '0')}`;
}

export function WeatherForecastModal({
  isOpen,
  forecast,
  placeLabel,
  enableWeatherControl,
  onClose,
}: WeatherForecastModalProps) {
  if (!isOpen || !forecast) return null;

  // Faixa da semana: posiciona a barra de mínima-máxima de cada dia na mesma escala
  const weekMin = Math.min(...forecast.daily.map((d) => d.minTemp));
  const weekMax = Math.max(...forecast.daily.map((d) => d.maxTemp));
  const span = Math.max(1, weekMax - weekMin);

  return (
    // v5.45.0: janela padrão do design system
    <Dialog
      open
      onClose={onClose}
      title="Previsão do tempo · 7 dias"
      description={
        <span className="inline-flex items-center gap-1" data-testid="forecast-place">
          <MapPin className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
          {placeLabel}
        </span>
      }
    >
      <div>
        <p className="text-xs text-ink-muted mb-3">
          É a previsão do lugar onde a estação e os sensores estão instalados, não de onde você está agora. Dados da Open-Meteo.
        </p>
        <ul className="space-y-2">
          {forecast.daily.map((day, idx) => {
            const info = getWmoWeatherInfo(day.weatherCode);
            const highRainRisk = day.rainProbabilityMax >= 70;
            const left = ((day.minTemp - weekMin) / span) * 100;
            const width = Math.max(6, ((day.maxTemp - day.minTemp) / span) * 100);
            return (
              <li
                key={day.dateStr}
                className={`p-3 rounded-xl border flex items-center gap-3 ${
                  idx === 0 ? 'bg-brand/5 border-brand/30' : 'bg-sunken/60 border-line'
                }`}
              >
                <div className="p-2 rounded-xl bg-surface border border-line shrink-0">
                  {renderWmoIcon(info.kind, 'w-6 h-6')}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="text-sm font-bold text-ink truncate">{formatDayLabel(day.dateStr, idx)}</p>
                    <p className="text-sm font-extrabold text-ink tabular-nums shrink-0">
                      {day.maxTemp}° <span className="text-ink-muted font-normal">/ {day.minTemp}°</span>
                    </p>
                  </div>
                  <p className="text-xs text-ink-muted truncate">
                    {info.label}
                    {day.precipitationSumMm > 0 ? ` • ${day.precipitationSumMm.toFixed(1)} mm` : ''}
                  </p>
                  <div className="mt-1.5 grid grid-cols-[1fr_auto] items-center gap-3">
                    <div className="relative h-1.5 rounded-full bg-line/60" aria-hidden="true">
                      <div
                        className="absolute h-1.5 rounded-full bg-gradient-to-r from-sky-400 to-amber-400"
                        style={{ left: `${left}%`, width: `${Math.min(100 - left, width)}%` }}
                      />
                    </div>
                    <span
                      className={`inline-flex items-center gap-1 text-[11px] font-bold px-1.5 py-0.5 rounded-full ${
                        highRainRisk ? 'bg-blue-100 text-info' : 'text-ink-muted'
                      }`}
                      title="Chance de chuva no dia"
                    >
                      <Droplets className="w-3 h-3" aria-hidden="true" />
                      {day.rainProbabilityMax}%
                    </span>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>

        {enableWeatherControl && (
          <p className="text-xs text-ink-muted mt-4 text-center">
            Rega automática: se a chance de chuva nas próximas 3 horas for de 70% ou mais, a rega agendada é cancelada.
          </p>
        )}
      </div>
    </Dialog>
  );
}
