/**
 * =====================================================================================
 * ARQUIVO: src/pages/MonitorPage.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-01T04:30:00Z (UTC)
 * VERSÃO: v5.87.0 (erro das leituras com a causa: WEB-ERR-STATUS-01; relógio adiantado: WEB-TS-FUTURE-01); v5.67.0 (card de pressão com tendência de 3 h; âncora #sensores-agora); v5.56.0 (cabeçalho compacto no celular); v5.54.0 (âncora #controle-irrigacao); v5.51.0
 * PROPÓSITO: Página Principal ("Monitor") integrando Clima Open-Meteo, 6 Sensores AWS
 *            DynamoDB, Controle de Irrigação com ACK e Saúde da Estação (FreeRTOS).
 * CHANGELOG:
 * - v5.87.0: (WEB-ERR-STATUS-01, auditoria do front de 21/12) a faixa de erro das leituras diz a causa
 *            (sessão vencida, sem permissão, limite de consultas, nuvem fora, internet) e, na sessão
 *            vencida, o botão leva a entrar de novo. (WEB-TS-FUTURE-01) leitura com horário à frente do
 *            relógio deste aparelho não aparece mais como "Recente".
 * - v5.85.0: (WEB-WATER-01) card "Água" (consumo estimado, 7 dias, água não usada e a explicação da
 *            vazão) abaixo do controle da válvula. Só leitura do `water_daily` e do histórico.
 * - v5.82.1: (WEB-STALE-FOCUS-01) a idade da leitura é medida até onde há prova (última resposta da
 *            API + uma rodada): voltar para a aba depois de minutos não mostra mais "Sem leituras
 *            recentes" com a estação no ar; a leitura é conferida na hora ao voltar.
 * - v5.73.0: (UX-08) o clique num card de sensor abre o gráfico rápido das últimas 24 h
 *            (janela carregada sob demanda: o ECharts só baixa quando alguém abre).
 * - v5.72.0: (UX-07) cabeçalho sem jargão ("Online"); tela sem dados e erro da API sem nomes
 *            internos (tabela da AWS) nem a mensagem bruta do erro (SEC-UI-01, visível ao convidado).
 * - v5.51.0: cartão "Agora na estação" no topo (está tudo bem? + válvula, solo, próxima
 *            rega e horário da estação com o fuso).
 * - v5.25.0: [Auditorias 02 e 05 - UI-03]
 *            1. Adicionado Badge de Frescor da Telemetria (`classifyTelemetryFreshness`)
 *               que avalia a idade real do pacote em relação ao `telemetryIntervalMs`
 *               da estação (30s na bancada ou 10/30 min em campo);
 *            2. Limpeza segura do timer de pós-irrigação ao desmontar a tela.
 * =====================================================================================
 */

import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import {
  CloudOff,
  LayoutDashboard,
  RefreshCw,
  Clock,
  AlertCircle,
  Radio,
} from 'lucide-react';
import { useSelectedDevice } from '../features/devices/hooks/useSelectedDevice';
import { useLatestTelemetry } from '../features/telemetry/hooks/useLatestTelemetry';
import { SensorSummaryGrid } from '../features/telemetry/components/SensorSummaryGrid';
import { usePressureTrend } from '../features/telemetry/hooks/usePressureTrend';
import { StationHealthCard } from '../features/telemetry/components/StationHealthCard';
import { WeatherSummaryBanner } from '../features/weather/components/WeatherSummaryBanner';
import { ValveControlCard } from '../features/irrigation/components/ValveControlCard';
import { StationNowCard } from '../features/monitor/components/StationNowCard';
import { WaterUsageCard } from '../features/water/components/WaterUsageCard';
import { useAuth } from '../features/auth/hooks/useAuth';
import {
  classifyTelemetryFreshness,
  formatWithDeviceTimezone,
} from '../shared/lib/formatters';
import { Button, PageHeader } from '../shared/ui';
import {
  isTelemetryCheckOverdue,
  LATEST_TELEMETRY_POLL_MS,
  telemetryEvidenceNowMs,
} from '../features/telemetry/model/telemetryEvidence';
import { describeTelemetryFetchError } from '../features/telemetry/model/telemetryFetchError';
import { logoutUser } from '../features/auth/api/authService';

// v5.73.0 (UX-08): fora do pacote inicial (traz o ECharts).
const SensorQuickChartDialog = lazy(() => import('../features/telemetry/components/SensorQuickChartDialog'));

/** v5.42.0 (WEB-23): espera após LIGAR/DESLIGAR antes de buscar a leitura nova (estação mede em +2 s). */
export const TELEMETRY_REFRESH_AFTER_VALVE_MS = 3500;

export function MonitorPage() {
  const { selectedDevice } = useSelectedDevice();
  const { isDemoUser } = useAuth();
  const {
    data: telemetry,
    isLoading,
    isFetching,
    isError,
    error: telemetryFetchError,
    refetch,
    dataUpdatedAt,
  } = useLatestTelemetry(selectedDevice?.id ?? null);
  // v5.67.0 (SENS-01): mesma chave de cache do sininho (uma consulta serve aos dois).
  const pressureTrend = usePressureTrend(selectedDevice?.id ?? null, telemetry);

  const refreshTimerRef = useRef<number | null>(null);
  const [quickChartKey, setQuickChartKey] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      // v5.73.0: trocar de estação fecha o gráfico rápido (nunca mostra a série de outra estação)
      setQuickChartKey(null);
      if (refreshTimerRef.current !== null) {
        window.clearTimeout(refreshTimerRef.current);
      }
    };
  }, [selectedDevice?.id]);

  if (!selectedDevice) return null;

  const tzOffset = selectedDevice.settings.timezoneOffset;
  const effectiveIntervalMs =
    telemetry?.teleIntMs ?? selectedDevice.settings.telemetryIntervalMs ?? 30000;
  // web 5.82.1 (WEB-STALE-FOCUS-01): a idade só cresce enquanto o site continua perguntando. Com a
  // aba em segundo plano a consulta para; ao voltar, a tela mostra o último estado conferido até a
  // conferência nova chegar (antes media a cópia parada com o relógio de agora: vermelho falso).
  const nowMs = Date.now();
  const freshness = classifyTelemetryFreshness(
    telemetry?.timestamp,
    effectiveIntervalMs,
    telemetryEvidenceNowMs(nowMs, dataUpdatedAt, LATEST_TELEMETRY_POLL_MS),
  );
  const telemetryCheckFailed = isError && isTelemetryCheckOverdue(nowMs, dataUpdatedAt, LATEST_TELEMETRY_POLL_MS);
  // web 5.87.0 (WEB-ERR-STATUS-01): cada falha com a sua frase (sessão, permissão, limite, nuvem, rede).
  const fetchErrorView = isError ? describeTelemetryFetchError(telemetryFetchError) : null;

  const freshnessBadgeClass =
    freshness.status === 'fresh'
      ? 'bg-emerald-100 text-brand-strong border-emerald-200'
      : freshness.status === 'delayed' || freshness.clockAhead
        ? 'bg-amber-100 text-warning border-amber-200'
        : 'bg-red-100 text-danger border-red-200';

  return (
    <div className="space-y-6">
      {/* 1. v5.46.0: cabeçalho padrão — presença, idade da coleta e atualizar */}
      <PageHeader
        icon={<LayoutDashboard className="w-5 h-5" />}
        title="Monitoramento"
        description={
          selectedDevice.isOnline ? (
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-brand motion-safe:animate-pulse" aria-hidden="true" />
              {/* v5.72.0: só "Online" em todas as telas (o detalhe técnico está na página Sobre) */}
              <span>Online</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-danger">
              <CloudOff className="w-4 h-4" aria-hidden="true" />
              Offline · mostrando a última leitura salva
            </span>
          )
        }
        actions={
          <>
            {telemetry && (
              <>
                <span className="hidden sm:inline-flex items-center gap-1.5 h-10 px-3 rounded-xl bg-surface border border-line text-xs font-bold text-ink">
                  <Clock className="w-3.5 h-3.5 text-brand" aria-hidden="true" />
                  Coleta {formatWithDeviceTimezone(telemetry.timestamp, tzOffset)}
                </span>
                <span data-testid="telemetry-freshness-badge" className={`inline-flex items-center h-10 px-3 rounded-xl border text-xs font-extrabold ${freshnessBadgeClass}`}>
                  {freshness.badgeText}
                </span>
              </>
            )}
            <Button
              variant="secondary"
              disabled={isFetching}
              onClick={() => refetch()}
              aria-label="Atualizar as leituras"
              icon={<RefreshCw className={`w-4 h-4 text-brand ${isFetching ? 'animate-spin' : ''}`} aria-hidden="true" />}
            >
              <span className="hidden sm:inline">Atualizar</span>
            </Button>
          </>
        }
      />

      {/* v5.51.0: resumo "está tudo bem?" antes dos detalhes */}
      {/* v5.57.0: âncora dos links do sininho (estação offline) */}
      <div id="agora-na-estacao" className="scroll-mt-40">
        <StationNowCard
          device={selectedDevice}
          telemetry={telemetry ?? null}
          freshness={freshness.status}
          telemetryCheckFailed={telemetryCheckFailed}
          telemetryError={fetchErrorView}
          clockAhead={Boolean(freshness.clockAhead)}
        />
      </div>

      {/* Aviso explícito caso a API AWS retorne erro */}
      {fetchErrorView && (
        <div
          role="alert"
          data-testid="telemetry-fetch-error"
          data-kind={fetchErrorView.kind}
          className="bg-red-50 border border-red-200 rounded-2xl p-4 flex items-center justify-between gap-4 text-xs text-danger"
        >
          <div className="flex items-center gap-2.5 font-semibold">
            <AlertCircle className="w-5 h-5 shrink-0" />
            <span>{fetchErrorView.banner}</span>
          </div>
          <button
            type="button"
            onClick={() => {
              // Sessão vencida: sair leva à tela de entrada; os outros casos só tentam de novo.
              if (fetchErrorView.action === 'relogin') void logoutUser().catch(() => undefined);
              else void refetch();
            }}
            className="px-3 py-1.5 rounded-xl bg-surface border border-red-200 font-bold text-danger hover:bg-red-100 transition shrink-0"
          >
            {fetchErrorView.actionLabel}
          </button>
        </div>
      )}

      {/* 2. Banner de Resumo Meteorológico Hiperlocal (Open-Meteo + Modal 7 Dias) */}
      <WeatherSummaryBanner device={selectedDevice} />

      {/* 3. Grid dos 6 Sensores Ambientais e de Solo (ou Card de Estação Sem Leituras) */}
      {!isLoading && !telemetry && !isError ? (
        <div className="bg-surface rounded-2xl border border-line p-8 text-center shadow-sm">
          <Radio className="w-10 h-10 text-ink-muted mx-auto mb-3" />
          <h3 className="text-base font-bold text-ink">
            Ainda não há leituras desta estação
          </h3>
          <p className="text-xs text-ink-muted mt-1 max-w-md mx-auto">
            Assim que ela enviar a primeira leitura, os sensores aparecem aqui. Toque em Atualizar em alguns segundos.
          </p>
        </div>
      ) : (
        <div id="sensores-agora" className="scroll-mt-40">
          <SensorSummaryGrid
            telemetry={telemetry ?? null}
            isLoading={isLoading}
            capabilities={selectedDevice.settings.capabilities}
            targetSoilMoisture={selectedDevice.settings.targetMoisture}
            pressureTrend={pressureTrend}
            onOpenChart={setQuickChartKey}
          />
        </div>
      )}
      {quickChartKey && (
        <Suspense fallback={null}>
          <SensorQuickChartDialog
            deviceId={selectedDevice.id}
            seriesKey={quickChartKey}
            timezoneOffset={tzOffset}
            onClose={() => setQuickChartKey(null)}
          />
        </Suspense>
      )}

      {/* 4. Seção Inferior em Duas Colunas no Desktop: Controle de Válvula + Saúde FreeRTOS */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* v5.54.0: âncora do atalho "Ir para o controle da válvula" (tour do convidado) */}
        <div className="lg:col-span-5 space-y-6">
        <div id="controle-irrigacao" className="scroll-mt-40">
          <ValveControlCard
            device={selectedDevice}
            telemetry={telemetry ?? null}
            onTelemetryRefreshRequested={() => {
              if (refreshTimerRef.current !== null) {
                window.clearTimeout(refreshTimerRef.current);
              }
              // v5.42.0 (WEB-23): a estação mede 2 s depois da válvula; buscar antes traria a leitura antiga.
              refreshTimerRef.current = window.setTimeout(() => {
                refetch();
              }, TELEMETRY_REFRESH_AFTER_VALVE_MS);
            }}
          />
        </div>
        {/* v5.85.0 (WEB-WATER-01): consumo de água estimado; âncora dos links futuros */}
        <div id="agua" className="scroll-mt-40">
          <WaterUsageCard key={selectedDevice.id} device={selectedDevice} isGuest={isDemoUser} />
        </div>
        </div>

        {/* v5.57.0: âncora dos links do sininho (saúde da estação) */}
        <div id="saude-estacao" className="lg:col-span-7 scroll-mt-40">
          <StationHealthCard
            telemetry={telemetry ?? null}
            timezoneOffset={tzOffset}
            connectionFw={selectedDevice.currentFw}
          />
        </div>
      </div>
    </div>
  );
}