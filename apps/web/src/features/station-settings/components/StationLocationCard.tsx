/**
 * =====================================================================================
 * ARQUIVO: src/features/station-settings/components/StationLocationCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * VERSÃO: v5.50.0
 * PROPÓSITO: Cartão único "Localização da estação": busca de cidade, GPS do aparelho,
 *            latitude/longitude, FUSO e previsão de chuva (Open-Meteo, 3 h), com UM botão
 *            de salvar que grava tudo junto (`latitude`, `longitude`, `timezone_offset` e
 *            `enable_weather_control`).
 * POR QUE: com dois cartões e dois botões, a cidade (UTC−4) era salva e o fuso ficava em
 *          UTC−3. O agendador v5.28.0 usa esse fuso para disparar as rotinas no horário
 *          local, então cidade e fuso precisam ser salvos juntos.
 * REGRAS: ao escolher a cidade (ou usar o GPS), o fuso é preenchido automaticamente e
 *         destacado, mas continua editável (padrão Android: automático com correção
 *         manual). Fuso fracionário (ex.: Índia +5:30) não é preenchido. Demo: só leitura.
 * Substitui `WeatherGpsCard.tsx` (5.25.0–5.49.0), preservando as proteções GPS-1/GPS-2.
 * =====================================================================================
 */

import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  MapPin,
  Navigation,
  Save,
  Loader2,
  CheckCircle2,
  AlertCircle,
  Globe,
  Info,
} from 'lucide-react';
import { DeviceModel } from '../../devices/model/device.types';
import { updateDeviceOperationalSettings } from '../../devices/api/deviceRepository';
import { CitySearch } from './CitySearch';
import { ALL_TIMEZONE_OPTIONS, Place, formatOffset, formatPlace } from '../api/geocoding';
import {
  browserTimeZone,
  describeSuggestion,
  suggestOffsetFromTimeZone,
  timezoneChangeNotice,
  validateLocationDraft,
} from '../model/stationLocation';
import { userFacingError } from '../../../shared/lib/userFacingError';

import { isLocationDraftDirty, useReportUnsaved } from '../model/unsavedChanges';
interface StationLocationCardProps {
  device: DeviceModel;
  disabled?: boolean;
}

type Hint = { tone: 'success' | 'warning'; text: string } | null;

export function StationLocationCard({ device, disabled = false }: StationLocationCardProps) {
  const saved = device.settings;
  const [enableWeather, setEnableWeather] = useState(saved.enableWeatherControl);
  const [latStr, setLatStr] = useState(String(saved.latitude));
  const [lonStr, setLonStr] = useState(String(saved.longitude));
  const [timezoneOffset, setTimezoneOffset] = useState(saved.timezoneOffset);
  const [pickedLabel, setPickedLabel] = useState<string | null>(null);
  // v5.73.0 (UX-10): nome do local mostrado na previsão do tempo (só o titular vê)
  const [locationLabel, setLocationLabel] = useState(saved.locationLabel);
  const [tzHint, setTzHint] = useState<Hint>(null);
  const [isLocating, setIsLocating] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  // GPS-2: geração da operação de GPS; respostas antigas (outra estação/edição) são descartadas
  const gpsRequestGenRef = useRef<number>(0);

  // Troca de estação: zera mensagens e cancela GPS pendente
  useEffect(() => {
    gpsRequestGenRef.current += 1;
    setIsLocating(false);
    setPickedLabel(null);
    setTzHint(null);
    setFeedback(null);
  }, [device.id]);

  // Valores salvos mudaram (inclusive pela confirmação do próprio salvar): sincroniza o
  // rascunho sem apagar a mensagem de sucesso
  useEffect(() => {
    setEnableWeather(saved.enableWeatherControl);
    setLatStr(String(saved.latitude));
    setLonStr(String(saved.longitude));
    setTimezoneOffset(saved.timezoneOffset);
    setLocationLabel(saved.locationLabel);
  }, [device.id, saved.enableWeatherControl, saved.latitude, saved.longitude, saved.timezoneOffset, saved.locationLabel]);

  // v5.89.0 (WEB-DRAFT-01): avisa a página quando há alteração não salva nesta aba
  useReportUnsaved('local', !disabled && isLocationDraftDirty({ enableWeather, latStr, lonStr, timezoneOffset, locationLabel }, saved));

  const timezoneOptions = useMemo(() => {
    if (ALL_TIMEZONE_OPTIONS.some((tz) => tz.offset === timezoneOffset)) return ALL_TIMEZONE_OPTIONS;
    return [...ALL_TIMEZONE_OPTIONS, { offset: timezoneOffset, label: `${formatOffset(timezoneOffset)} (fuso personalizado)` }];
  }, [timezoneOffset]);

  const applySuggestion = (timeZone: string | null | undefined, origem: 'cidade' | 'aparelho') => {
    const s = suggestOffsetFromTimeZone(timeZone);
    if (s.kind === 'ok') setTimezoneOffset(s.offset);
    setTzHint(describeSuggestion(s, origem));
  };

  const handleBrowserGps = () => {
    if (disabled) return;
    setFeedback(null);
    if (!('geolocation' in navigator)) {
      setFeedback({ type: 'error', message: 'Este navegador não informa a posição. Busque a cidade ou digite as coordenadas.' });
      return;
    }
    const currentGen = ++gpsRequestGenRef.current;
    setIsLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        if (currentGen !== gpsRequestGenRef.current) return;
        setLatStr(pos.coords.latitude.toFixed(5));
        setLonStr(pos.coords.longitude.toFixed(5));
        setPickedLabel('Posição deste aparelho');
        applySuggestion(browserTimeZone(), 'aparelho');
        setIsLocating(false);
      },
      (err) => {
        if (currentGen !== gpsRequestGenRef.current) return;
        setIsLocating(false);
        // v5.75.0 (SEC-UI-02): motivo em português (a mensagem do navegador vem em inglês)
        const motivo = err.code === 1 ? 'permissão negada' : err.code === 3 ? 'demorou demais' : 'posição indisponível';
        setFeedback({ type: 'error', message: `Não foi possível obter a posição (${motivo}). Busque a cidade ou digite as coordenadas.` });
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (disabled) return;
    setFeedback(null);
    const result = validateLocationDraft({ latStr, lonStr, enableWeather, timezoneOffset });
    if (!result.ok) {
      setFeedback({ type: 'error', message: result.message });
      return;
    }
    const originDeviceId = device.id;
    setIsSaving(true);
    try {
      // Um único update: localização, fuso e previsão de chuva entram juntos
      await updateDeviceOperationalSettings(originDeviceId, {
        ...result.value,
        locationLabel: locationLabel.trim().slice(0, 60),
      });
      setTzHint(null);
      setFeedback({
        type: 'success',
        message: `Localização salva. Agendamentos no horário local ${formatOffset(result.value.timezoneOffset)}.`,
      });
    } catch (err: unknown) {
      setFeedback({ type: 'error', message: userFacingError(err, 'Não foi possível salvar a localização.') });
    } finally {
      setIsSaving(false);
    }
  };

  const isDirtyToggle = enableWeather !== saved.enableWeatherControl;
  const changeNotice = timezoneChangeNotice(saved.timezoneOffset, timezoneOffset);

  return (
    <div className="bg-surface rounded-2xl border border-line p-6 shadow-sm" data-testid="station-location-card">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-b border-line pb-4 mb-5">
        <div className="flex items-center gap-3 min-w-0">
          <div className="p-2.5 rounded-xl bg-blue-100 text-info">
            <MapPin className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base font-extrabold text-ink">Localização da estação</h2>
            <p className="text-xs text-ink-muted">
              Cidade, coordenadas e fuso usados pela previsão de chuva e pelos agendamentos
            </p>
          </div>
        </div>

        <label className="inline-flex items-center gap-2 cursor-pointer shrink-0">
          <span className="text-xs font-bold text-ink">
            {enableWeather ? 'Previsão de chuva ativa' : 'Previsão de chuva desativada'}
            {isDirtyToggle ? ' (não salvo)' : ''}
          </span>
          <input
            type="checkbox"
            aria-label="Usar a previsão de chuva (Open-Meteo, próximas 3 h)"
            disabled={disabled || isSaving}
            checked={enableWeather}
            onChange={(e) => setEnableWeather(e.target.checked)}
            className="sr-only peer"
          />
          <div className="w-11 h-6 bg-slate-300 rounded-full peer peer-checked:bg-[#2E7D32] relative after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:after:translate-x-5" />
        </label>
      </div>

      <form onSubmit={handleSave} className="space-y-5">
        {/* 1. Busca de cidade (caminho principal) */}
        <div data-testid="city-search">
          <CitySearch
            disabled={disabled || isSaving}
            onSelect={(place: Place) => {
              gpsRequestGenRef.current += 1;
              setIsLocating(false);
              setLatStr(place.latitude.toFixed(4));
              setLonStr(place.longitude.toFixed(4));
              setEnableWeather(true);
              setPickedLabel(formatPlace(place));
              setLocationLabel(formatPlace(place).slice(0, 60));
              applySuggestion(place.timeZone, 'cidade');
            }}
          />
          {pickedLabel && (
            <p className="mt-2 text-xs text-ink-muted" data-testid="city-picked">
              <span className="font-bold text-ink">{pickedLabel}</span> selecionada. Confira o fuso e clique em salvar.
            </p>
          )}
        </div>

        {/* v5.73.0 (UX-10): nome do local, que aparece na previsão do tempo */}
        <div>
          <label htmlFor="loc-label-input" className="block text-xs font-bold text-ink mb-1.5">
            Nome do local da estação
          </label>
          <input
            id="loc-label-input"
            type="text"
            maxLength={60}
            disabled={disabled || isSaving}
            value={locationLabel}
            onChange={(e) => setLocationLabel(e.target.value)}
            placeholder="Ex.: Jardim de casa"
            className="w-full px-4 py-2.5 rounded-xl border border-line text-sm font-bold focus:outline-none focus:border-brand disabled:bg-slate-100"
            data-testid="location-label-input"
          />
          <p className="mt-1 text-xs text-ink-muted">
            Aparece na previsão do tempo da tela inicial. Só você vê: o Usuário Teste vê apenas "Local da estação".
          </p>
        </div>

        {/* 2. Coordenadas e GPS */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="loc-lat-input" className="block text-xs font-bold text-ink mb-1.5">
              Latitude (decimal)
            </label>
            <div className="relative">
              <MapPin className="w-4 h-4 text-ink-muted absolute left-3.5 top-3" />
              <input
                id="loc-lat-input"
                type="number"
                step="any"
                disabled={disabled || isSaving}
                value={latStr}
                onChange={(e) => {
                  gpsRequestGenRef.current += 1;
                  setIsLocating(false);
                  setLatStr(e.target.value);
                }}
                placeholder="-27.5954"
                className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-line text-sm font-mono font-bold focus:outline-none focus:border-brand disabled:bg-slate-100"
              />
            </div>
          </div>
          <div>
            <label htmlFor="loc-lon-input" className="block text-xs font-bold text-ink mb-1.5">
              Longitude (decimal)
            </label>
            <div className="relative">
              <MapPin className="w-4 h-4 text-ink-muted absolute left-3.5 top-3" />
              <input
                id="loc-lon-input"
                type="number"
                step="any"
                disabled={disabled || isSaving}
                value={lonStr}
                onChange={(e) => {
                  gpsRequestGenRef.current += 1;
                  setIsLocating(false);
                  setLonStr(e.target.value);
                }}
                placeholder="-48.5480"
                className="w-full pl-10 pr-4 py-2.5 rounded-xl border border-line text-sm font-mono font-bold focus:outline-none focus:border-brand disabled:bg-slate-100"
              />
            </div>
          </div>
        </div>

        <div>
          <button
            type="button"
            disabled={disabled || isLocating || isSaving}
            onClick={handleBrowserGps}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border border-info text-info hover:bg-blue-50 text-xs font-bold transition disabled:opacity-50"
          >
            {isLocating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Navigation className="w-4 h-4" />}
            <span>Usar a posição deste aparelho (GPS)</span>
          </button>
        </div>

        {/* 3. Fuso da estação (preenchido pela cidade ou GPS, sempre editável) */}
        <div>
          <label htmlFor="loc-timezone-select" className="block text-xs font-bold text-ink mb-1.5">
            Fuso horário da estação (agendamentos e horários exibidos)
          </label>
          <div className="relative">
            <Globe className="w-4 h-4 text-ink-muted absolute left-3.5 top-3" />
            <select
              id="loc-timezone-select"
              disabled={disabled || isSaving}
              value={timezoneOffset}
              onChange={(e) => {
                setTimezoneOffset(Number(e.target.value));
                setTzHint(null);
              }}
              aria-describedby="loc-timezone-help"
              className={`w-full pl-10 pr-4 py-2.5 rounded-xl border text-sm font-semibold bg-surface focus:outline-none focus:border-brand disabled:bg-slate-100 ${
                tzHint?.tone === 'success' ? 'border-brand' : 'border-line'
              }`}
            >
              {timezoneOptions.map((tz) => (
                <option key={tz.offset} value={tz.offset}>
                  {tz.label}
                </option>
              ))}
            </select>
          </div>
          {tzHint && (
            <p
              role="status"
              data-testid="tz-hint"
              className={`mt-2 text-xs font-semibold ${tzHint.tone === 'success' ? 'text-brand' : 'text-warning'}`}
            >
              {tzHint.text}
            </p>
          )}
          <p id="loc-timezone-help" className="mt-2 text-xs text-ink-muted flex items-start gap-1.5">
            <Info className="w-3.5 h-3.5 mt-0.5 shrink-0" />
            <span>
              O ajuste é fixo, em horas inteiras, e não acompanha horário de verão automaticamente.
              {enableWeather ? ' Com a previsão ativa, agendamentos são suspensos se houver ≥ 70% de chance de chuva nas próximas 3 h.' : ''}
            </span>
          </p>
        </div>

        {changeNotice && (
          <div
            role="alert"
            data-testid="tz-change-notice"
            className="p-3.5 rounded-xl border bg-amber-50 border-amber-300 text-warning flex items-start gap-2.5 text-xs font-semibold"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{changeNotice}</span>
          </div>
        )}

        {feedback && (
          <div
            role="status"
            aria-live="polite"
            className={`p-3.5 rounded-xl border flex items-center gap-2.5 text-xs font-semibold ${
              feedback.type === 'success' ? 'bg-emerald-50 border-emerald-200 text-brand' : 'bg-red-50 border-red-200 text-danger'
            }`}
          >
            {feedback.type === 'success' ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <AlertCircle className="w-4 h-4 shrink-0" />}
            <span>{feedback.message}</span>
          </div>
        )}

        <div className="flex justify-end pt-1">
          <button
            type="submit"
            disabled={disabled || isSaving}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-brand hover:bg-brand-strong text-white text-xs font-extrabold shadow-sm transition disabled:opacity-50"
          >
            {isSaving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
            <span>Salvar localização</span>
          </button>
        </div>
      </form>
    </div>
  );
}
