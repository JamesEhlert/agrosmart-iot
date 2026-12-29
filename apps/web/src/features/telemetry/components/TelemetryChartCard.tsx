/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/components/TelemetryChartCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-03T00:45:00-03:00
 * VERSÃO: v5.87.0 (WEB-NULL-ZERO-01: ponto sem valor fica fora da linha, nunca em 0); v5.86.0 (DATA-01: pontos resumidos pelo servidor, períodos de 30 dias e 1 ano);
 *         v5.77.0 (gráfico logo abaixo dos sensores; chip escolhido aceso; nomes curtos; resumo em quadrinhos; sem jargão);
 *         v5.67.1 (rótulos do eixo da pressão sem repetição); v5.67.0 (pressão do ar com eixo próprio); v5.58.0 (eixo de tempo real com lacunas; legenda nos chips; celular); v5.40.1
 * PROPÓSITO: Gráfico analítico multi-série renderizado em HTML5 Canvas via Apache ECharts.
 * CHANGELOG:
 * - v5.86.0: (DATA-01) o gráfico pede pontos RESUMIDOS (`agg=auto`, GetTelemetry 5.31.0+): cada ponto é a
 *            média de um intervalo (15 min em 24 h, 1 h em 7 dias, 1 dia em 1 ano), lida dos resumos de
 *            15 min em vez de milhares de leituras de 30 s. Períodos novos: 30 dias e 1 ano (antes, 7 dias
 *            já vinha cortado). O resumo (mín/média/máx) e a dica do ponto usam a mínima e a máxima reais
 *            do intervalo. Com uma Lambda antiga o gráfico continua como era (o parâmetro é ignorado).
 * - v5.67.0: (SENS-01) série "Pressão do Ar" (hPa). Só aparece quando o período tem pressão
 *            (firmware 5.31.0+ com BMP280). Junto de outras séries usa o eixo da DIREITA,
 *            com escala própria: ~1010 hPa no mesmo eixo de 0-100% achataria tudo.
 * - v5.40.1: período inicial 6 h (antes 24 h).
 * - v5.25.0: [Auditorias 02 e 05]
 *            1. Corrigido desvio de 3h no filtro Calendário (`datetime-local`) usando
 *               conversores no fuso horário da estação;
 *            2. Validação explícita do intervalo customizado (sem fallback silencioso);
 *            3. Limpeza imediata de `chartItems` e `coverageMeta` ao trocar de estação,
 *               vinculando a exportação PNG à identidade `loadedDeviceId`;
 *            4. Exclusão de leituras com falha elétrica (`soilFault` / `!ahtOk`) das
 *               curvas e estatísticas, identificando que Mín/Méd/Máx são da amostra.
 * =====================================================================================
 */

import { useEffect, useMemo, useRef, useState } from 'react';
// v5.36.0 (WEB-05): ECharts modular — só linha, tooltip, legenda, grade e zoom (pacote ~3x menor).
import { useTheme } from '../../../shared/theme/ThemeProvider';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
// v5.58.0: sem LegendComponent — os chips dos sensores acima do gráfico já são a legenda (MOB-07).
import { DataZoomComponent, GridComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import type { EChartsOption, SeriesOption } from 'echarts';

echarts.use([LineChart, TooltipComponent, GridComponent, DataZoomComponent, CanvasRenderer]);
import {
  Calendar,
  RefreshCw,
  Info,
  AlertTriangle,
  Check,
  Download,
  SlidersHorizontal,
} from 'lucide-react';
import { DeviceModel, SensorCapability } from '../../devices/model/device.types';
import { fetchTelemetryHistory } from '../api/telemetryApi';
import { TelemetryHistoryResponse, TelemetryModel } from '../model/telemetry.types';
import { AgroColors } from '../../../shared/theme/agroColors';
import {
  formatWithDeviceTimezone,
  parseDateTimeLocalInputValue,
  toDateTimeLocalInputValue,
} from '../../../shared/lib/formatters';
import {
  buildTimeSeriesData,
  findGaps,
  formatAxisTime,
  formatGapDuration,
  formatSpanMoment,
  gapThresholdMs,
} from '../model/chartTime';
import { formatQuickValue } from '../model/quickChart';
import {
  CHART_AGG_POINTS,
  CHART_PRESETS,
  MAX_CHART_WINDOW_DAYS,
  aggRange,
  bucketLabel,
  exceedsMaxWindow,
  presetWindowMs,
  seriesStats,
  timezoneMinutes,
  type ChartPresetKey,
} from '../model/chartAgg';
import { userFacingError } from '../../../shared/lib/userFacingError';

interface TelemetryChartCardProps {
  device: DeviceModel;
  /** v5.72.0 (UX-05): série que abre marcada (vinda do clique num card de sensor, `?serie=`). */
  initialSeries?: string | null;
}

type PresetRangeKey = ChartPresetKey;

export interface SensorSeriesConfig {
  key: string;
  capability: SensorCapability;
  label: string;
  /** v5.77.0 (UX-14): nome curto do chip (o nome completo fica no title e no aria-label). */
  short: string;
  unit: string;
  color: string;
  defaultActive: boolean;
  isValidSample: (t: TelemetryModel) => boolean;
  getter: (t: TelemetryModel) => number;
  /** v5.67.0: só mostra o chip se o período carregado tiver ao menos uma leitura válida. */
  onlyWithData?: boolean;
  /** v5.67.0: escala própria (eixo da direita quando há outras séries). */
  ownAxis?: boolean;
}

/**
 * v5.44.0: cores das 6 séries com matizes bem separados (nenhum par parecido):
 * solo marrom, ar azul, temperatura laranja, luz dourado, chuva verde-azulado, UV roxo.
 */
export const CHART_SERIES_COLORS = {
  soil: AgroColors.sensorSoil,
  humidity: AgroColors.sensorHumidity,
  temp: AgroColors.sensorTemp,
  light: '#C0A000',
  rain: '#00897B',
  uv: AgroColors.sensorUv,
  pressure: AgroColors.sensorPressure,
} as const;

/**
 * v5.67.1: rótulo do eixo da pressão. Arredondar para inteiro repetia o número em passos de
 * 0,5 hPa ("1012, 1012, 1011, 1011"); agora mostra a casa decimal só quando existe.
 */
export function formatPressureAxis(v: number): string {
  if (!Number.isFinite(v)) return '';
  const r = Math.round(v * 10) / 10;
  return Number.isInteger(r) ? String(r) : r.toFixed(1);
}

/**
 * v5.89.0 (WEB-A11Y-03): o nome lido pelo leitor de tela (e usado no comando de voz) precisa conter
 * o texto que se vê no chip. "Solo" já está em "Umidade do solo (%)"; "Luz" não está em
 * "Luminosidade (%)", então vira "Luz: Luminosidade (%)".
 */
export function chipAccessibleName(short: string, fullName: string): string {
  return fullName.toLowerCase().includes(short.trim().toLowerCase()) ? fullName : `${short.trim()}: ${fullName}`;
}

/**
 * v5.77.0 (UX-14): cor do texto sobre o chip aceso (fundo na cor do sensor). Cores claras
 * (laranja, dourado) pedem texto escuro; as demais, branco. Luminância relativa da WCAG.
 */
export function chipTextColor(hex: string): string {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return '#FFFFFF';
  const n = parseInt(m[1], 16);
  const lin = (c: number) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  const L = 0.2126 * lin((n >> 16) & 255) + 0.7152 * lin((n >> 8) & 255) + 0.0722 * lin(n & 255);
  // contraste com branco = 1.05 / (L + 0.05); com quase-preto (#0D1218, L≈0.006) = (L + 0.05) / 0.056
  return 1.05 / (L + 0.05) >= (L + 0.05) / 0.056 ? '#FFFFFF' : '#0D1218';
}

/**
 * v5.77.0 (UX-14): frase da cobertura sem jargão (antes: "LTTB", "DynamoDB", "amostradas").
 * v5.86.0 (DATA-01): com pontos resumidos pelo servidor diz o tamanho do intervalo de cada ponto.
 */
export function coverageSentence(
  meta: { rawScannedCount: number; partialWindow: boolean; downsampled: boolean; bucketS?: number },
  points: number,
): string {
  const lidas = meta.rawScannedCount.toLocaleString('pt-BR');
  if (meta.partialWindow) {
    return `Período grande: o gráfico mostra só as ${lidas} leituras mais recentes. Escolha um período menor para ver tudo.`;
  }
  if (meta.downsampled && meta.bucketS && meta.bucketS > 0) {
    return `Mostrando ${points.toLocaleString('pt-BR')} pontos, cada um com a média de ${bucketLabel(meta.bucketS)}, que resumem ${lidas} leituras deste período.`;
  }
  return meta.downsampled
    ? `Mostrando ${points.toLocaleString('pt-BR')} pontos que resumem ${lidas} leituras deste período.`
    : `Mostrando todas as ${points.toLocaleString('pt-BR')} leituras deste período.`;
}

// web 5.87.0 (WEB-NULL-ZERO-01): leitura sem o campo (`null`) não é amostra válida: o gráfico deixa um
// buraco em vez de desenhar um ponto em 0. O `?? 0` do `getter` só satisfaz o tipo; nunca é desenhado.
export const SENSOR_SERIES: SensorSeriesConfig[] = [
  {
    key: 'soil',
    short: 'Solo',
    capability: 'soil',
    label: 'Umidade do Solo',
    unit: '%',
    color: AgroColors.sensorSoil,
    defaultActive: true,
    isValidSample: (t) => !t.soilFault && t.soilMoisture !== null,
    getter: (t) => t.soilMoisture ?? 0,
  },
  {
    key: 'air_hum',
    short: 'Umidade do ar',
    capability: 'air',
    label: 'Umidade do Ar',
    unit: '%',
    color: AgroColors.sensorHumidity,
    defaultActive: false,
    isValidSample: (t) => t.ahtOk && t.airHumidity !== null,
    getter: (t) => t.airHumidity ?? 0,
  },
  {
    key: 'temp',
    short: 'Temperatura',
    capability: 'air',
    label: 'Temperatura do Ar',
    unit: '°C',
    color: AgroColors.sensorTemp,
    defaultActive: false,
    isValidSample: (t) => t.ahtOk && t.airTemp !== null,
    getter: (t) => t.airTemp ?? 0,
  },
  {
    key: 'pressure',
    short: 'Pressão',
    capability: 'air',
    label: 'Pressão do Ar',
    unit: 'hPa',
    color: CHART_SERIES_COLORS.pressure,
    defaultActive: false,
    isValidSample: (t) => t.pressureHpa !== null && t.pressureHpa !== undefined,
    getter: (t) => t.pressureHpa ?? 0,
    onlyWithData: true,
    ownAxis: true,
  },
  {
    key: 'light',
    short: 'Luz',
    capability: 'light',
    label: 'Luminosidade',
    unit: '%',
    // v5.44.0: dourado (antes laranja, quase igual à temperatura)
    color: CHART_SERIES_COLORS.light,
    defaultActive: false,
    isValidSample: (t) => t.lightLevel !== null,
    getter: (t) => t.lightLevel ?? 0,
  },
  {
    key: 'rain',
    short: 'Chuva',
    capability: 'rain',
    label: 'Sensor de Chuva',
    unit: '%',
    // v5.44.0: verde-azulado (antes azul, quase igual à umidade do ar)
    color: CHART_SERIES_COLORS.rain,
    defaultActive: false,
    isValidSample: (t) => t.rainPct !== null,
    getter: (t) => t.rainPct ?? 0,
  },
  {
    key: 'uv',
    short: 'UV',
    capability: 'uv',
    label: 'Índice UV',
    unit: '',
    color: AgroColors.sensorUv,
    defaultActive: false,
    isValidSample: (t) => t.uvIndex !== null,
    getter: (t) => t.uvIndex ?? 0,
  },
];

const SERVER_RANGE_LIMIT = 3000;

/** v5.42.0: cores de eixo, grade, texto e fundo por tema (as cores das séries não mudam). */
export const CHART_PALETTE = {
  light: { bg: '#FFFFFF', text: '#1C252C', muted: '#606F7B', axis: '#CBD5E1', grid: '#EEF2F5', border: '#E0E6ED', tooltipBg: 'rgba(28, 37, 44, 0.95)' },
  dark: { bg: '#161D25', text: '#E6EDF3', muted: '#9AA7B2', axis: '#334150', grid: '#222C37', border: '#2A3643', tooltipBg: 'rgba(13, 18, 24, 0.96)' },
} as const;

export function TelemetryChartCard({ device, initialSeries = null }: TelemetryChartCardProps) {
  const tzOffset = device.settings.timezoneOffset;

  // v5.40.1: abre em 6 h (≈ 720 leituras) em vez de 24 h (≈ 2.900): tela mais rápida e menos leitura no banco.
  const [preset, setPreset] = useState<PresetRangeKey>('6h');
  const [customStartLocal, setCustomStartLocal] = useState<string>(() =>
    toDateTimeLocalInputValue(new Date(Date.now() - 24 * 3600 * 1000), tzOffset),
  );
  const [customEndLocal, setCustomEndLocal] = useState<string>(() =>
    toDateTimeLocalInputValue(new Date(), tzOffset),
  );

  const [activeKeys, setActiveKeys] = useState<string[]>(() =>
    initialSeries && SENSOR_SERIES.some((c) => c.key === initialSeries) ? [initialSeries] : ['soil'],
  );
  const [autoScaleY, setAutoScaleY] = useState<boolean>(true);
  const [chartItems, setChartItems] = useState<TelemetryModel[]>([]);
  const availableSeries = useMemo(
    () =>
      SENSOR_SERIES.filter(
        (s) =>
          device.settings.capabilities.includes(s.capability) &&
          (!s.onlyWithData || chartItems.some((item) => s.isValidSample(item))),
      ),
    [device.settings.capabilities, chartItems],
  );
  const [loadedDeviceId, setLoadedDeviceId] = useState<string | null>(null);
  const [coverageMeta, setCoverageMeta] = useState<{
    rawScannedCount: number;
    downsampled: boolean;
    partialWindow: boolean;
    coveredStartTs: number | null;
    coveredEndTs: number | null;
    /** v5.86.0 (DATA-01): tamanho do intervalo de cada ponto (0 = leituras sem agrupar ou Lambda antiga). */
    bucketS: number;
  } | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const chartContainerRef = useRef<HTMLDivElement | null>(null);
  const chartInstanceRef = useRef<echarts.EChartsType | null>(null);
  const reqGenerationRef = useRef<number>(0);
  const abortControllerRef = useRef<AbortController | null>(null);

  const resolveWindowDates = (
    targetPreset: PresetRangeKey,
  ): { start: Date; end: Date } | { validationError: string } => {
    const now = new Date();
    // v5.86.0 (DATA-01): os períodos fixos vêm de uma lista só (chartAgg.ts), agora com 30 dias e 1 ano.
    const presetMs = presetWindowMs(targetPreset);
    if (presetMs !== null) {
      return { start: new Date(now.getTime() - presetMs), end: now };
    }
    if (targetPreset === 'custom') {
      const parsedStart = parseDateTimeLocalInputValue(customStartLocal, tzOffset);
      const parsedEnd = parseDateTimeLocalInputValue(customEndLocal, tzOffset);
      if (!parsedStart || !parsedEnd) {
        return {
          validationError:
            'Preencha as datas de início e fim completas no calendário.',
        };
      }
      const clampedEnd = parsedEnd > now ? now : parsedEnd;
      if (parsedStart >= clampedEnd) {
        return {
          validationError:
            'Período inválido: o horário inicial deve ser anterior ao horário final (no fuso da estação).',
        };
      }
      if (exceedsMaxWindow(parsedStart, clampedEnd)) {
        return {
          validationError: `Período grande demais: escolha até ${MAX_CHART_WINDOW_DAYS} dias.`,
        };
      }
      return { start: parsedStart, end: clampedEnd };
    }
    return { start: new Date(now.getTime() - 24 * 3600 * 1000), end: now };
  };

  const loadChartWindow = async (overridePreset?: PresetRangeKey) => {
    const activePreset = overridePreset ?? preset;
    const windowResult = resolveWindowDates(activePreset);

    if ('validationError' in windowResult) {
      setErrorMsg(windowResult.validationError);
      return;
    }

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    const currentGen = ++reqGenerationRef.current;
    const targetDeviceId = device.id;

    // Limpa resultados caso a estação tenha mudado para nunca misturar A e B
    if (loadedDeviceId !== targetDeviceId) {
      setChartItems([]);
      setCoverageMeta(null);
      setLoadedDeviceId(null);
    }

    setIsLoading(true);
    setErrorMsg(null);

    try {
      const res: TelemetryHistoryResponse = await fetchTelemetryHistory({
        deviceId: targetDeviceId,
        startDate: windowResult.start,
        endDate: windowResult.end,
        limit: SERVER_RANGE_LIMIT,
        // v5.86.0 (DATA-01): pontos resumidos pelo servidor (média, mín e máx por intervalo).
        downsample: CHART_AGG_POINTS,
        agg: true,
        tzMinutes: timezoneMinutes(tzOffset),
        signal: controller.signal,
      });

      if (currentGen !== reqGenerationRef.current) {
        return;
      }

      const chronological = [...res.items].sort(
        (a, b) => a.timestamp.getTime() - b.timestamp.getTime(),
      );

      setChartItems(chronological);
      setLoadedDeviceId(targetDeviceId);
      setCoverageMeta({
        rawScannedCount: res.rawScannedCount,
        downsampled: res.downsampled,
        partialWindow: res.partialWindow,
        coveredStartTs: res.coveredStartTs,
        coveredEndTs: res.coveredEndTs,
        bucketS: res.agg?.bucketS ?? 0,
      });
    } catch (err: unknown) {
      if ((err as Error)?.name === 'AbortError') return;
      if (currentGen !== reqGenerationRef.current) return;
      setErrorMsg(userFacingError(err, 'Falha ao consultar dados para o gráfico.'));
      setChartItems([]);
      setCoverageMeta(null);
    } finally {
      if (currentGen === reqGenerationRef.current) {
        setIsLoading(false);
      }
    }
  };

  // Recarrega ao trocar de estação e limpa estado anterior imediatamente
  useEffect(() => {
    setChartItems([]);
    setCoverageMeta(null);
    setLoadedDeviceId(null);
    setCustomStartLocal(
      toDateTimeLocalInputValue(new Date(Date.now() - 24 * 3600 * 1000), tzOffset),
    );
    setCustomEndLocal(toDateTimeLocalInputValue(new Date(), tzOffset));
    loadChartWindow(preset);

    return () => {
      abortControllerRef.current?.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [device.id]);

  // v5.42.0: cores do gráfico seguem o tema (claro/escuro).
  const { resolved: themeResolved } = useTheme();
  const pal = CHART_PALETTE[themeResolved];

  // Inicializa o ECharts com ResizeObserver
  useEffect(() => {
    const el = chartContainerRef.current;
    if (!el) return;

    const instance = echarts.init(el, undefined, {
      renderer: 'canvas',
    });
    chartInstanceRef.current = instance;

    const resizeObserver = new ResizeObserver(() => {
      instance.resize();
    });
    resizeObserver.observe(el);

    return () => {
      resizeObserver.disconnect();
      instance.dispose();
      chartInstanceRef.current = null;
    };
  }, []);

  const isDataForCurrentDevice = loadedDeviceId === device.id;

  // v5.58.0 (WEB-27): eixo de tempo real — limiar de lacuna e lacunas da amostra exibida.
  const timeInfo = useMemo(() => {
    const ts = chartItems.map((i) => i.timestamp.getTime()).filter((t) => Number.isFinite(t));
    const threshold = gapThresholdMs(ts);
    const gaps = findGaps(ts, threshold);
    const spanMs = ts.length > 1 ? ts[ts.length - 1] - ts[0] : 0;
    const longest = gaps.reduce((m, g) => Math.max(m, g.endMs - g.startMs), 0);
    return { threshold, gaps, spanMs, longest };
  }, [chartItems]);

  // Atualiza as curvas no Canvas sempre que os dados, sensores ou escala mudam
  useEffect(() => {
    const instance = chartInstanceRef.current;
    if (!instance) return;

    if (!isDataForCurrentDevice || chartItems.length === 0 || activeKeys.length === 0) {
      instance.clear();
      return;
    }

    const activeConfigs = availableSeries.filter((s) => activeKeys.includes(s.key));
    // v5.67.0: pressão no eixo da direita quando divide o gráfico com outras séries.
    const useRightAxis = activeConfigs.some((c) => c.ownAxis) && activeConfigs.some((c) => !c.ownAxis);
    const onlyOwnAxis = activeConfigs.every((c) => c.ownAxis);
    const leftScale = autoScaleY || onlyOwnAxis;

    const seriesList: SeriesOption[] = activeConfigs.map((conf) => ({
      name: `${conf.label}${conf.unit ? ` (${conf.unit})` : ''}`,
      type: 'line' as const,
      yAxisIndex: useRightAxis && conf.ownAxis ? 1 : 0,
      smooth: 0.25,
      connectNulls: false,
      showSymbol: chartItems.length <= 45,
      symbolSize: 6,
      sampling: 'lttb' as const,
      lineStyle: {
        width: 3,
        color: conf.color,
      },
      itemStyle: {
        color: conf.color,
      },
      areaStyle:
        activeConfigs.length <= 2
          ? {
              color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                { offset: 0, color: `${conf.color}40` },
                { offset: 1, color: `${conf.color}05` },
              ]),
            }
          : undefined,
      // v5.58.0 (WEB-27): [instante, valor]; lacuna vira ponto nulo (a linha se interrompe)
      data: buildTimeSeriesData(
        chartItems,
        (item) => item.timestamp.getTime(),
        (item) => (conf.isValidSample(item) ? Number(conf.getter(item).toFixed(2)) : null),
        timeInfo.threshold,
      ),
    }));
    const spanMs = timeInfo.spanMs;
    // v5.86.0 (DATA-01): ponto resumido -> a dica mostra de quanto tempo é a média e a mínima/máxima reais.
    const itemByTs = new Map(chartItems.map((item) => [item.timestamp.getTime(), item] as const));
    const bucketText = coverageMeta && coverageMeta.bucketS > 0 ? bucketLabel(coverageMeta.bucketS) : '';

    const option: EChartsOption = {
      animationDuration: 450,
      tooltip: {
        trigger: 'axis',
        backgroundColor: pal.tooltipBg,
        borderColor: '#2E7D32',
        borderWidth: 1,
        padding: [10, 14],
        textStyle: {
          color: '#FFFFFF',
          fontSize: 12,
        },
        // v5.58.0: horário no fuso da estação (o eixo de tempo usaria o fuso do navegador).
        // Nomes das séries são constantes do código e os valores são números (sem HTML externo).
        formatter: (raw: unknown) => {
          const params = (Array.isArray(raw) ? raw : [raw]) as Array<{ value: [number, number | null]; marker: string; seriesName: string; seriesIndex: number }>;
          const first = params[0];
          if (!first) return '';
          const point = itemByTs.get(first.value[0]);
          const isAggPoint = Boolean(point?.agg) && bucketText !== '';
          const dayPoint = isAggPoint && (coverageMeta?.bucketS ?? 0) >= 86_400;
          const when = dayPoint
            ? formatSpanMoment(first.value[0], tzOffset, Number.POSITIVE_INFINITY)
            : formatWithDeviceTimezone(new Date(first.value[0]), tzOffset, true);
          const head = `${when}${isAggPoint ? ` · média de ${bucketText}` : ''}`;
          const lines = params
            .filter((p) => p.value[1] !== null && p.value[1] !== undefined)
            .map((p) => {
              const conf = activeConfigs[p.seriesIndex];
              const range = point && conf ? aggRange(point, conf.key) : null;
              const extremes =
                range && range.min !== null && range.max !== null && range.min !== range.max
                  ? ` <span style="opacity:0.75">(mín ${Number(range.min.toFixed(2))} · máx ${Number(range.max.toFixed(2))})</span>`
                  : '';
              return `${p.marker}${p.seriesName}: <b>${p.value[1]}</b>${extremes}`;
            });
          return `${head}<br/>${lines.length ? lines.join('<br/>') : 'Sem leituras neste intervalo'}`;
        },
      },
      grid: {
        left: '2%',
        right: '3%',
        top: 16,
        bottom: 72,
        containLabel: true,
      },
      xAxis: {
        type: 'time' as const,
        axisLabel: {
          color: pal.muted,
          fontSize: 11,
          hideOverlap: true,
          formatter: (val: number) => formatAxisTime(val, tzOffset, spanMs),
        },
        axisLine: {
          lineStyle: { color: pal.axis },
        },
      },
      yAxis: [
        {
          type: 'value' as const,
          scale: leftScale,
          min: leftScale ? undefined : 0,
          splitLine: {
            lineStyle: { color: pal.grid, type: 'dashed' as const },
          },
          axisLabel: {
            color: pal.muted,
            fontSize: 11,
            fontWeight: 'bold' as const,
          },
        },
        {
          type: 'value' as const,
          scale: true,
          show: useRightAxis,
          position: 'right' as const,
          splitLine: { show: false },
          axisLabel: {
            color: CHART_SERIES_COLORS.pressure,
            fontSize: 11,
            fontWeight: 'bold' as const,
            formatter: formatPressureAxis,
          },
        },
      ],
      dataZoom: [
        {
          type: 'inside' as const,
          start: 0,
          end: 100,
        },
        {
          type: 'slider' as const,
          start: 0,
          end: 100,
          height: 24,
          bottom: 12,
          borderColor: pal.border,
          textStyle: { color: pal.muted },
          labelFormatter: (val: number) => formatSpanMoment(val, tzOffset, spanMs),
          fillerColor: 'rgba(46, 125, 50, 0.15)',
          handleStyle: {
            color: '#2E7D32',
          },
        },
      ],
      series: seriesList,
    };

    instance.setOption(option, true);
    window.requestAnimationFrame(() => {
      instance.resize();
    });
  }, [chartItems, activeKeys, autoScaleY, tzOffset, availableSeries, isDataForCurrentDevice, pal, timeInfo, coverageMeta]);

  const summaryStats = useMemo(() => {
    if (!isDataForCurrentDevice || chartItems.length === 0) return [];
    return availableSeries
      .filter((s) => activeKeys.includes(s.key))
      // v5.86.0 (DATA-01): em pontos resumidos, mínima e máxima reais do intervalo e média ponderada.
      .map((conf) => ({ ...conf, ...seriesStats(chartItems, conf.isValidSample, conf.getter, conf.key) }));
  }, [chartItems, activeKeys, availableSeries, isDataForCurrentDevice]);

  const toggleSensorKey = (key: string) => {
    setActiveKeys((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };

  const handleExportPng = () => {
    const instance = chartInstanceRef.current;
    if (!instance || !isDataForCurrentDevice) return;
    const dataUrl = instance.getDataURL({
      type: 'png',
      pixelRatio: 2,
      backgroundColor: pal.bg,
    });
    const link = document.createElement('a');
    link.href = dataUrl;
    link.download = `agrosmart-telemetria-${loadedDeviceId}-${preset}.png`;
    link.click();
  };

  const showCanvas =
    isDataForCurrentDevice &&
    chartItems.length > 0 &&
    activeKeys.length > 0 &&
    !errorMsg;

  return (
    <div className="bg-surface rounded-2xl border border-line p-4 sm:p-5 shadow-sm space-y-4">
      {/* 1. Barra de Períodos, Escala e Exportação */}
      <div className="flex flex-wrap items-center justify-between gap-2 sm:gap-3 border-b border-line pb-3 sm:pb-4">
        {/* v5.75.0 (WEB-58): no celular quebra a linha em vez de rolar escondido (os botões pareciam cortados) */}
        <div className="flex flex-wrap items-center gap-2 max-w-full">
          {CHART_PRESETS.map((btn) => {
            const isSelected = preset === btn.key;
            return (
              <button
                key={btn.key}
                type="button"
                aria-pressed={isSelected}
                onClick={() => {
                  setPreset(btn.key);
                  if (btn.key !== 'custom') {
                    loadChartWindow(btn.key);
                  }
                }}
                className={`shrink-0 px-3 sm:px-3.5 py-2 rounded-xl text-xs font-bold transition flex items-center gap-1.5 ${
                  isSelected
                    ? 'bg-brand text-white shadow-sm'
                    : 'bg-sunken text-ink-muted hover:text-ink'
                }`}
              >
                {btn.key === 'custom' && <Calendar className="w-3.5 h-3.5" />}
                {/* v5.58.0: rótulo curto no celular (os 4 períodos cabem numa linha) */}
                <span className="sm:hidden">{btn.short}</span>
                <span className="hidden sm:inline">{btn.label}</span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setAutoScaleY((prev) => !prev)}
            title="Alternar entre foco nos picos (Escala Dinâmica) ou escala a partir do zero"
            className="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-2 rounded-xl border border-line hover:bg-sunken text-xs font-bold text-ink transition"
          >
            <SlidersHorizontal className="w-3.5 h-3.5 text-brand" aria-hidden="true" />
            {/* v5.77.0 (UX-14): só o ícone no celular, para o gráfico subir na tela */}
            <span className="sr-only sm:not-sr-only">{autoScaleY ? 'Escala Y: Dinâmica' : 'Escala Y: Base Zero'}</span>
          </button>

          {showCanvas && (
            <button
              type="button"
              onClick={handleExportPng}
              title="Baixar o gráfico como imagem (PNG)"
              className="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-2 rounded-xl border border-line hover:bg-sunken text-xs font-bold text-ink transition"
            >
              <Download className="w-3.5 h-3.5 text-brand" aria-hidden="true" />
              <span className="sr-only sm:not-sr-only">Baixar PNG</span>
            </button>
          )}

          <button
            type="button"
            disabled={isLoading}
            onClick={() => loadChartWindow()}
            title="Atualizar o gráfico"
            className="inline-flex items-center gap-1.5 px-2.5 sm:px-3.5 py-2 rounded-xl bg-sunken hover:bg-brand-soft/50 text-xs font-bold text-brand transition disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span className="sr-only sm:not-sr-only">Atualizar</span>
          </button>
        </div>
      </div>

      {preset === 'custom' && (
        <div className="p-3.5 rounded-xl bg-sunken/70 border border-line flex flex-wrap items-end gap-3">
          <div>
            <label
              htmlFor="chart-custom-start"
              className="block text-xs font-bold text-ink-muted mb-1"
            >
              Início (Fuso UTC{tzOffset >= 0 ? `+${tzOffset}` : tzOffset})
            </label>
            <input
              id="chart-custom-start"
              type="datetime-local"
              value={customStartLocal}
              onChange={(e) => setCustomStartLocal(e.target.value)}
              className="px-3 py-1.5 rounded-lg border border-line bg-surface text-xs font-semibold text-ink"
            />
          </div>
          <div>
            <label
              htmlFor="chart-custom-end"
              className="block text-xs font-bold text-ink-muted mb-1"
            >
              Fim (Fuso UTC{tzOffset >= 0 ? `+${tzOffset}` : tzOffset})
            </label>
            <input
              id="chart-custom-end"
              type="datetime-local"
              value={customEndLocal}
              onChange={(e) => setCustomEndLocal(e.target.value)}
              className="px-3 py-1.5 rounded-lg border border-line bg-surface text-xs font-semibold text-ink"
            />
          </div>
          <button
            type="button"
            onClick={() => loadChartWindow('custom')}
            className="px-4 py-1.5 rounded-lg bg-brand hover:bg-brand-strong text-white text-xs font-bold transition"
          >
            Aplicar Filtro
          </button>
        </div>
      )}

      {/* 2. Sensores (os chips são a legenda). v5.77.0 (UX-14): nome curto, chip escolhido "aceso" na cor do sensor */}
      <div className="flex flex-wrap items-center gap-1.5 sm:gap-2" role="group" aria-label="Sensores no gráfico (legenda)">
        {availableSeries.map((sensor) => {
          const isActive = activeKeys.includes(sensor.key);
          const fullName = `${sensor.label}${sensor.unit ? ` (${sensor.unit})` : ''}`;
          return (
            <button
              key={sensor.key}
              type="button"
              aria-pressed={isActive}
              aria-label={chipAccessibleName(sensor.short, fullName)}
              title={fullName}
              data-testid={`series-chip-${sensor.key}`}
              onClick={() => toggleSensorKey(sensor.key)}
              style={
                isActive
                  ? { backgroundColor: sensor.color, borderColor: sensor.color, color: chipTextColor(sensor.color) }
                  : { borderColor: pal.border, color: pal.text }
              }
              className="whitespace-nowrap px-3 py-1.5 rounded-full border text-xs font-bold transition inline-flex items-center gap-1.5 hover:brightness-110"
            >
              {isActive ? (
                <Check className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: sensor.color }} aria-hidden="true" />
              )}
              <span>{sensor.short}</span>
            </button>
          );
        })}
      </div>

      {/* 3. Gráfico logo abaixo dos sensores (v5.77.0: no celular aparece sem rolar). Container sempre montado para o ECharts */}
      <div className="relative h-[300px] sm:h-[420px] w-full rounded-xl border border-[#EEF2F5] bg-subtle p-2">
        <div
          ref={chartContainerRef}
          className={`w-full h-full transition-opacity duration-300 ${
            showCanvas ? 'opacity-100' : 'opacity-0 pointer-events-none'
          }`}
        />

        {isLoading && (
          <div className="absolute inset-0 z-10 bg-white/85 backdrop-blur-sm flex flex-col items-center justify-center gap-2.5 rounded-xl">
            <div className="w-8 h-8 border-4 border-brand border-t-transparent rounded-full animate-spin" />
            <span className="text-xs font-bold text-brand">
              Carregando leituras…
            </span>
          </div>
        )}

        {!isLoading && errorMsg && (
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center p-4">
            <p className="text-sm font-bold text-danger">{errorMsg}</p>
            <button
              type="button"
              onClick={() => loadChartWindow()}
              className="mt-3 px-4 py-2 rounded-xl bg-brand text-white text-xs font-bold"
            >
              Tentar Novamente
            </button>
          </div>
        )}

        {!isLoading && !errorMsg && chartItems.length === 0 && (
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center p-4 text-ink-muted">
            <p className="text-sm font-bold text-ink">
              Sem leituras registradas neste período
            </p>
            <p className="text-xs mt-1">
              Selecione outro intervalo de tempo acima ou aguarde novas coletas da estação.
            </p>
          </div>
        )}

        {!isLoading && !errorMsg && chartItems.length > 0 && activeKeys.length === 0 && (
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center p-4 text-ink-muted">
            <p className="text-sm font-bold text-ink">
              Selecione ao menos um sensor acima para desenhar a curva
            </p>
          </div>
        )}
      </div>

      {/* 4. Resumo do período (v5.77.0, UX-14: mesmos quadrinhos da janela rápida de 24 h) */}
      {summaryStats.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="chart-stats">
          {summaryStats.map((st) => (
            <div key={st.key} className="rounded-xl border border-line bg-subtle p-3">
              <p className="flex items-center gap-1.5 text-xs font-extrabold text-ink mb-2">
                <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: st.color }} aria-hidden="true" />
                {st.label}
                {st.validCount === 0 && <span className="text-danger font-bold">· sem leitura válida</span>}
              </p>
              <dl className="grid grid-cols-4 gap-1.5 text-center">
                {[
                  { k: 'Última', v: st.last },
                  { k: 'Mínima', v: st.min },
                  { k: 'Média', v: st.avg },
                  { k: 'Máxima', v: st.max },
                ].map((cell) => (
                  <div key={cell.k} className="rounded-lg bg-sunken/60 border border-line px-1 py-1.5">
                    <dt className="text-[11px] font-semibold text-ink-muted">{cell.k}</dt>
                    <dd className="text-sm font-extrabold text-ink tabular-nums">{formatQuickValue(cell.v, st.unit)}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </div>
      )}

      {/* 5. De onde vêm os pontos (frase simples; aviso só quando o período foi cortado) */}
      {isDataForCurrentDevice && coverageMeta && chartItems.length > 0 && (
        <div
          data-testid="chart-coverage"
          className={`text-xs flex flex-wrap items-center gap-x-3 gap-y-1 ${
            coverageMeta.partialWindow ? 'p-3 rounded-xl border bg-amber-50 border-amber-200 text-warning' : 'text-ink-muted'
          }`}
        >
          <span className="flex items-center gap-1.5 font-semibold">
            {coverageMeta.partialWindow ? (
              <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
            ) : (
              <Info className="w-3.5 h-3.5 text-brand shrink-0" aria-hidden="true" />
            )}
            {coverageSentence(coverageMeta, chartItems.length)}
          </span>
          {timeInfo.gaps.length > 0 && (
            <span className="font-semibold" data-testid="chart-gaps">
              {timeInfo.gaps.length === 1
                ? `1 intervalo sem leituras (${formatGapDuration(timeInfo.longest)})`
                : `${timeInfo.gaps.length} intervalos sem leituras (o maior: ${formatGapDuration(timeInfo.longest)})`}
              : a linha fica interrompida.
            </span>
          )}

          {coverageMeta.coveredStartTs && coverageMeta.coveredEndTs && (
            <span className="font-semibold">
              De{' '}
              {formatSpanMoment(
                coverageMeta.coveredStartTs * 1000,
                tzOffset,
                (coverageMeta.coveredEndTs - coverageMeta.coveredStartTs) * 1000,
              )}{' '}
              até{' '}
              {formatSpanMoment(
                coverageMeta.coveredEndTs * 1000,
                tzOffset,
                (coverageMeta.coveredEndTs - coverageMeta.coveredStartTs) * 1000,
              )}
            </span>
          )}
        </div>
      )}
    </div>
  );
}