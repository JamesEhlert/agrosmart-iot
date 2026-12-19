/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/components/SensorQuickChartDialog.tsx
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.73.0 (UX-08)
 * PROPÓSITO: Gráfico rápido de UM sensor nas últimas 24 h, aberto pelo clique no card da tela
 *            inicial (pedido do titular, 11/12/2026). Sem escolha de período: quem quiser outro
 *            intervalo vai para a página de gráficos pelo link do rodapé.
 *            Carregado sob demanda (React.lazy): o ECharts só baixa quando alguém abre.
 * =====================================================================================
 */

import { useEffect, useMemo, useRef } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { GridComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import type { EChartsOption } from 'echarts';
import { BarChart3, RefreshCw } from 'lucide-react';
import { Dialog } from '../../../shared/ui';
import { useTheme } from '../../../shared/theme/ThemeProvider';
import { formatWithDeviceTimezone } from '../../../shared/lib/formatters';
import { fetchTelemetryHistory } from '../api/telemetryApi';
import type { TelemetryModel } from '../model/telemetry.types';
import { buildTimeSeriesData, formatAxisTime, gapThresholdMs } from '../model/chartTime';
import {
  QUICK_CHART_POINTS,
  QUICK_CHART_SERVER_LIMIT,
  QUICK_CHART_STALE_MS,
  formatQuickValue,
  quickChartQueryKey,
  quickChartStats,
  quickChartWindow,
} from '../model/quickChart';
import { aggRange, timezoneMinutes } from '../model/chartAgg';
import { CHART_PALETTE, SENSOR_SERIES } from './TelemetryChartCard';

echarts.use([LineChart, TooltipComponent, GridComponent, CanvasRenderer]);

export interface SensorQuickChartDialogProps {
  deviceId: string;
  seriesKey: string;
  timezoneOffset: number;
  onClose: () => void;
}

export default function SensorQuickChartDialog({ deviceId, seriesKey, timezoneOffset, onClose }: SensorQuickChartDialogProps) {
  const conf = SENSOR_SERIES.find((s) => s.key === seriesKey) ?? null;
  const { resolved } = useTheme();
  const pal = CHART_PALETTE[resolved];
  const chartRef = useRef<HTMLDivElement | null>(null);

  // Uma consulta por estação serve a todos os sensores (a chave não leva a série).
  const { data, isLoading, isError, refetch, isFetching } = useQuery({
    queryKey: quickChartQueryKey(deviceId),
    queryFn: async ({ signal }) => {
      const { start, end } = quickChartWindow(Date.now());
      const res = await fetchTelemetryHistory({
        deviceId,
        startDate: start,
        endDate: end,
        limit: QUICK_CHART_SERVER_LIMIT,
        downsample: QUICK_CHART_POINTS,
        // v5.86.0 (DATA-01): 24 h pelos resumos de 15 min (2 itens no banco em vez de ~2.900 leituras)
        agg: true,
        tzMinutes: timezoneMinutes(timezoneOffset),
        signal,
      });
      return [...res.items].sort((a, b) => a.timestamp.getTime() - b.timestamp.getTime());
    },
    staleTime: QUICK_CHART_STALE_MS,
    retry: 1,
  });

  const items: TelemetryModel[] = useMemo(() => data ?? [], [data]);
  const stats = useMemo(
    () => (conf ? quickChartStats(items, conf.isValidSample, conf.getter, (i) => aggRange(i, conf.key)) : null),
    [items, conf],
  );

  useEffect(() => {
    const el = chartRef.current;
    if (!el || !conf || items.length === 0) return;
    const instance = echarts.init(el, undefined, { renderer: 'canvas' });
    const ts = items.map((i) => i.timestamp.getTime());
    const threshold = gapThresholdMs(ts);
    const spanMs = ts.length > 1 ? ts[ts.length - 1] - ts[0] : 0;
    const unit = conf.unit;
    const option: EChartsOption = {
      animationDuration: 350,
      grid: { left: 8, right: 12, top: 12, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis',
        backgroundColor: pal.tooltipBg,
        borderWidth: 0,
        textStyle: { color: '#FFFFFF', fontSize: 12 },
        // Texto montado só com números e constantes do código (sem HTML de fora).
        formatter: (raw: unknown) => {
          const p = (Array.isArray(raw) ? raw[0] : raw) as { value: [number, number | null] } | undefined;
          if (!p) return '';
          const head = formatWithDeviceTimezone(new Date(p.value[0]), timezoneOffset, true);
          return `${head}<br/><b>${formatQuickValue(p.value[1], unit)}</b>`;
        },
      },
      xAxis: {
        type: 'time',
        axisLabel: { color: pal.muted, fontSize: 11, hideOverlap: true, formatter: (v: number) => formatAxisTime(v, timezoneOffset, spanMs) },
        axisLine: { lineStyle: { color: pal.axis } },
      },
      yAxis: {
        type: 'value',
        scale: true,
        splitLine: { lineStyle: { color: pal.grid, type: 'dashed' } },
        axisLabel: { color: pal.muted, fontSize: 11 },
      },
      series: [
        {
          type: 'line',
          smooth: 0.25,
          showSymbol: false,
          connectNulls: false,
          lineStyle: { width: 2.5, color: conf.color },
          itemStyle: { color: conf.color },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: `${conf.color}40` },
              { offset: 1, color: `${conf.color}05` },
            ]),
          },
          data: buildTimeSeriesData(
            items,
            (i) => i.timestamp.getTime(),
            (i) => (conf.isValidSample(i) ? Number(conf.getter(i).toFixed(2)) : null),
            threshold,
          ),
        },
      ],
    };
    instance.setOption(option, true);
    const ro = new ResizeObserver(() => instance.resize());
    ro.observe(el);
    return () => {
      ro.disconnect();
      instance.dispose();
    };
  }, [items, conf, pal, timezoneOffset]);

  const title = conf ? conf.label : 'Sensor';
  const hasData = stats !== null && stats.count > 0;

  return (
    <Dialog
      open
      onClose={onClose}
      size="lg"
      eyebrow="Últimas 24 horas"
      title={title}
      footer={
        <Link
          to={`/charts?serie=${encodeURIComponent(seriesKey)}`}
          onClick={onClose}
          className="inline-flex items-center gap-1.5 text-xs font-bold text-brand hover:text-brand-strong transition"
          data-testid="quick-chart-more"
        >
          <BarChart3 className="w-4 h-4" aria-hidden="true" />
          Ver outros períodos nos gráficos analíticos
        </Link>
      }
    >
      <div data-testid="quick-chart">
        {hasData && conf && (
          <dl className="grid grid-cols-3 gap-2 mb-3 text-center">
            {[
              { k: 'Mínima', v: stats.min },
              { k: 'Média', v: stats.avg },
              { k: 'Máxima', v: stats.max },
            ].map((s) => (
              <div key={s.k} className="rounded-xl bg-sunken/60 border border-line px-2 py-2">
                <dt className="text-[11px] font-semibold text-ink-muted">{s.k}</dt>
                <dd className="text-sm font-extrabold text-ink tabular-nums">{formatQuickValue(s.v, conf.unit)}</dd>
              </div>
            ))}
          </dl>
        )}

        {isLoading && <div className="h-56 rounded-xl bg-sunken/60 animate-pulse" aria-label="Carregando o gráfico" />}

        {isError && !data && (
          <div className="h-56 rounded-xl border border-line flex flex-col items-center justify-center gap-2 text-xs text-ink-muted">
            <span>Não foi possível buscar as leituras agora.</span>
            <button
              type="button"
              onClick={() => refetch()}
              disabled={isFetching}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-line hover:bg-sunken font-bold text-ink disabled:opacity-50"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" /> Tentar de novo
            </button>
          </div>
        )}

        {!isLoading && data && !hasData && (
          <div className="h-56 rounded-xl border border-line flex items-center justify-center text-xs text-ink-muted">
            Sem leituras válidas deste sensor nas últimas 24 h.
          </div>
        )}

        {hasData && <div ref={chartRef} className="h-56 sm:h-64 w-full" role="img" aria-label={`Gráfico de ${title} nas últimas 24 horas`} />}
      </div>
    </Dialog>
  );
}
