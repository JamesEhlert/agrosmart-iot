// ACK web correction v1: correlated server result; unknown outcome is preserved.
/**
 * =====================================================================================
 * ARQUIVO: src/features/irrigation/components/ValveControlCard.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca / UX
 * DATA DE ATUALIZAÇÃO: 2026-12-11T03:10:00Z (UTC)
 * VERSÃO: v5.91.0 (WEB-BAT-01 — a linha de status avisa quando a estação está na bateria); v5.87.0 (WEB-TOGGLE-FLIP-01 — "Parar" que vira "Iniciar" não aceita toque por 2 s); v5.70.0 (WEB-VALVE-01 — confirmação ao regar com solo úmido ou chuva)
 * PROPÓSITO: Card de controle manual e parada da válvula solenoide.
 * CHANGELOG:
 * - v5.73.0 (UX-06): duração em SEGUNDOS com o seletor da escala (10–60 s de 1 em 1, depois de 30
 *   em 30 s); vale só para esta rega. O tempo padrão (site e botão da caixa) fica em Configurações.
 * - v5.70.0 (WEB-VALVE-01): antes de INICIAR a rega manual com o solo na meta ou acima, ou
 *   com chuva detectada, o site pergunta "Regar mesmo assim?" (mesma janela do "Sair", foco
 *   em não regar). Não bloqueia: é a decisão da pessoa. PARAR nunca pergunta. Regra em
 *   model/manualStartAdvice.ts; a escolha vai para o registro de diagnóstico.
 * - v5.34.0 (Fase 4.0-C):
 *   * O BOTÃO passa a ser o indicador de estado (azul iniciar, vermelho parar, grafite
 *     aguardando confirmação, âmbar não confirmado, cinza indisponível), com altura fixa.
 *   * Um único texto durante toda a espera do ACK (sem cronômetro, barra nem ID na tela;
 *     esses dados continuam no registro de diagnóstico).
 *   * Pausa de 1 s após o ACK silenciosa (sem "Pronto em 1s").
 *   * O card não muda de tamanho: seletor de tempo sempre visível (desabilitado durante a
 *     rega) e uma única linha de status de altura fixa no lugar das caixas coloridas.
 *   * Linha de status mostra o último comando confirmado, com horário e latência do ACK.
 *   * Regras visuais isoladas em valveControlView.ts (testes WEB-4C-*).
 * - v5.33.0 (Fase 4.0-B): botão guiado pelo ACK.
 * - v5.30.0: teto de 5 min por acionamento na sessão Demo; parada sempre disponível.
 * =====================================================================================
 */

import { useState, useEffect, useRef } from 'react';
import {
  CheckCircle2,
  Droplets,
  Info,
  Loader2,
  Lock,
  Square,
  Timer,
  TriangleAlert,
} from 'lucide-react';
import { useAuth } from '../../auth/hooks/useAuth';
import { DeviceModel } from '../../devices/model/device.types';
import { useValveControl } from '../hooks/useValveControl';
import { Link } from 'react-router-dom';
import {
  MANUAL_DEFAULT_ANCHOR_ID,
  MANUAL_DEFAULT_INPUT_ID,
  formatManualDuration,
  manualShortcuts,
  maxManualSeconds,
  resolveManualValveSeconds,
} from '../model/manualDuration';
import { revealAnchor } from '../../../shared/lib/revealAnchor';
import { settingsHref } from '../../station-settings/model/settingsTabs';
import {
  LastConfirmation,
  ValveButtonIcon,
  ValveButtonTone,
  ValveStatusTone,
  ValveButtonMemory,
  resolveValveButtonView,
  initialValveButtonMemory,
  nextValveButtonMemory,
  isStartGuardedAfterStop,
  isTapPartOfBurst,
  resolveValveStatusLine,
} from './valveControlView';
import { InfoTip } from '../../../shared/ui/InfoTip';
import { useConfirm } from '../../../shared/ui/Feedback.providers';
import { logWebDiagnostic } from '../../../shared/lib/diagnostics';
import { formatClockWithDeviceTimezone } from '../../../shared/lib/formatters';
import { isOtaEffectivelyActive } from '../../firmware-update/model/otaLiveness';
import type { TelemetryModel } from '../../telemetry/model/telemetry.types';
import { valvePowerBlock } from '../../telemetry/model/stationPower';
import { manualStartAdvice } from '../model/manualStartAdvice';

interface ValveControlCardProps {
  device: DeviceModel;
  onTelemetryRefreshRequested: () => void;
  /** v5.70.0 (WEB-VALVE-01): último pacote da estação, para avisar antes de regar com solo úmido ou chuva. */
  telemetry?: TelemetryModel | null;
}

const BUTTON_TONE_CLASS: Record<ValveButtonTone, string> = {
  start: 'bg-info enabled:hover:bg-info-strong',
  stop: 'bg-danger enabled:hover:bg-danger-strong',
  busy: 'bg-[#455A64] cursor-progress',
  warning: 'bg-[#EF6C00] enabled:hover:bg-[#E65100]',
  locked: 'bg-[#90A4AE]',
  cooldown: 'bg-[#78909C]',
};

const STATUS_TONE_CLASS: Record<ValveStatusTone, string> = {
  neutral: 'text-ink-muted',
  success: 'text-brand',
  warning: 'text-warning',
  error: 'text-danger',
};

function ButtonIcon({ icon }: { icon: ValveButtonIcon }) {
  const cls = 'w-5 h-5 shrink-0';
  switch (icon) {
    case 'droplets':
      return <Droplets className={cls} aria-hidden />;
    case 'stop':
      return <Square className={`${cls} fill-current`} aria-hidden />;
    case 'spinner':
      return <Loader2 className={`${cls} animate-spin`} aria-hidden />;
    case 'alert':
      return <TriangleAlert className={cls} aria-hidden />;
    case 'lock':
      return <Lock className={cls} aria-hidden />;
    case 'timer':
      return <Timer className={cls} aria-hidden />;
  }
}

function StatusIcon({ tone }: { tone: ValveStatusTone }) {
  const cls = 'w-3.5 h-3.5 shrink-0 mt-[3px]';
  if (tone === 'success') return <CheckCircle2 className={cls} aria-hidden />;
  if (tone === 'neutral') return <Info className={cls} aria-hidden />;
  return <TriangleAlert className={cls} aria-hidden />;
}

export function ValveControlCard({
  device,
  onTelemetryRefreshRequested,
  telemetry = null,
}: ValveControlCardProps) {
  const { isDemoUser } = useAuth();
  const confirm = useConfirm();
  const {
    phase,
    isValveOpen,
    cooldownSec,
    confirmationUncertain,
    isValvePending,
    lateConfirmation,
    feedback,
    remainingText,
    triggerValveToggle,
    requestValveStop,
  } = useValveControl(device, onTelemetryRefreshRequested);

  // v5.73.0 (UX-06): escolha desta rega, em segundos; começa no tempo padrão de Configurações
  const [selectedSeconds, setSelectedSeconds] = useState<number>(() =>
    resolveManualValveSeconds(undefined, device.settings.manualDurationS, isDemoUser),
  );
  const [lastConfirmation, setLastConfirmation] = useState<LastConfirmation | null>(null);
  const clickRef = useRef<{ action: LastConfirmation['action'] } | null>(null);
  const cooldownStartRef = useRef<number>(0);
  // v5.70.0: enquanto a pergunta "Regar mesmo assim?" está aberta, outro clique não abre uma segunda
  const askingRef = useRef(false);
  // web 5.88.0 (WEB-TAP-BURST-01): quando foi o último toque que o botão ignorou (inativo ou em sequência)
  const lastIgnoredTapMsRef = useRef<number | null>(null);

  const defaultSeconds = resolveManualValveSeconds(undefined, device.settings.manualDurationS, isDemoUser);
  useEffect(() => {
    setSelectedSeconds(resolveManualValveSeconds(undefined, device.settings.manualDurationS, isDemoUser));
  }, [device.id, device.settings.manualDurationS, isDemoUser]);

  useEffect(() => {
    setLastConfirmation(null);
    clickRef.current = null;
  }, [device.id]);

  // web 5.81.2 (WEB-LATE-ACK-01): a parada confirmada depois do prazo aparece na linha de status.
  useEffect(() => {
    if (lateConfirmation) setLastConfirmation(lateConfirmation);
  }, [lateConfirmation]);

  // Guarda o valor inicial de cada pausa (1 s = silenciosa; 60 s = mostra contagem).
  if (cooldownSec <= 0) cooldownStartRef.current = 0;
  else if (cooldownSec > cooldownStartRef.current) cooldownStartRef.current = cooldownSec;

  const isBusy = phase !== 'idle';

  // Ao terminar a espera com ACK de sucesso, registra o horário (v5.72.0: sem latência na tela).
  useEffect(() => {
    if (phase !== 'idle' || !clickRef.current || !feedback) return;
    const click = clickRef.current;
    clickRef.current = null;
    if (feedback.type === 'success') {
      setLastConfirmation({ action: click.action, atMs: Date.now() });
    }
  }, [phase, feedback]);


  // v5.60.0: OTA sem resposta além do prazo não trava mais a válvula na tela
  const otaActive = isOtaEffectivelyActive(device.otaStatus, Date.now());
  const isLockedBySchedule = isValveOpen && device.state.valveOrigin === 'schedule';
  const selectorInactive = isValveOpen || isValvePending;
  // v5.74.0 (UX-11): o atalho vale só para aquela rega; quando a válvula volta a fechar, volta o padrão
  const wasInactiveRef = useRef(selectorInactive);
  useEffect(() => {
    if (wasInactiveRef.current && !selectorInactive) setSelectedSeconds(defaultSeconds);
    wasInactiveRef.current = selectorInactive;
  }, [selectorInactive, defaultSeconds]);

  const baseView = resolveValveButtonView({
    isBusy,
    isOnline: device.isOnline,
    otaActive,
    confirmationUncertain,
    isValveOpen,
    isValvePending,
    isLockedBySchedule,
    cooldownSec,
    cooldownStartSec: cooldownStartRef.current,
    selectedSeconds,
    remainingText,
  });

  // web 5.87.0 (WEB-TOGGLE-FLIP-01): "Parar" virou "Iniciar" sem clique (a rega acabou sozinha): por
  // 2 s o botão não aceita toque, para o toque de PARAR não iniciar outra rega. Calculado na própria
  // renderização (a troca e a trava nascem juntas, sem um quadro de intervalo); trocar de estação
  // zera a memória. web 5.88.0 (WEB-TAP-BURST-01): a memória atravessa a espera do nosso próprio
  // comando, então o "Iniciar" depois de uma parada pedida na tela também espera os 2 s.
  const flipNowMs = Date.now();
  const buttonMemoryRef = useRef<{ deviceId: string; memory: ValveButtonMemory }>({
    deviceId: device.id,
    memory: initialValveButtonMemory(baseView.action, flipNowMs),
  });
  const [, bumpFlipGuard] = useState(0);
  if (buttonMemoryRef.current.deviceId !== device.id) {
    buttonMemoryRef.current = { deviceId: device.id, memory: initialValveButtonMemory(baseView.action, flipNowMs) };
    lastIgnoredTapMsRef.current = null;
  } else {
    buttonMemoryRef.current.memory = nextValveButtonMemory(buttonMemoryRef.current.memory, baseView.action, flipNowMs);
  }
  const flipGuardUntilMs = buttonMemoryRef.current.memory.startGuardUntilMs;
  const startGuarded = isStartGuardedAfterStop(baseView.action, flipNowMs, flipGuardUntilMs);
  useEffect(() => {
    if (!startGuarded) return;
    const t = globalThis.setTimeout(() => bumpFlipGuard((n) => n + 1), Math.max(50, flipGuardUntilMs - Date.now() + 30));
    return () => globalThis.clearTimeout(t);
  }, [startGuarded, flipGuardUntilMs]);
  const view = startGuarded ? { ...baseView, disabled: true } : baseView;

  const status = resolveValveStatusLine({
    isBusy,
    isOnline: device.isOnline,
    otaActive,
    confirmationUncertain,
    feedback,
    lastConfirmation,
    isValveOpen,
    valveEndsAtMs: device.state.valveEndsAt ? device.state.valveEndsAt.getTime() : null,
    isLockedBySchedule,
    powerBlock: valvePowerBlock(telemetry?.power),
    // web 5.88.0 (WEB-TZ-MIX-01): horário no fuso da estação, como o resto da tela
    formatTime: (ms) => formatClockWithDeviceTimezone(ms, device.settings.timezoneOffset),
  });

  // O estado mais recente do botão, para conferir de novo depois que a pessoa responde à pergunta
  // (uma agenda pode ter aberto a válvula enquanto a janela estava na tela).
  const viewRef = useRef(view);
  viewRef.current = view;
  const deviceIdRef = useRef(device.id);
  deviceIdRef.current = device.id;

  // Toque que não valeu: fica anotado (para a regra da sequência rápida) e vai para o registro de
  // diagnóstico, que antes não via os toques dados com o botão inativo.
  const noteIgnoredTap = (reason: 'disabled' | 'burst' | 'key_repeat') => {
    lastIgnoredTapMsRef.current = Date.now();
    logWebDiagnostic('INFO', 'ui.valve.tap_ignored', {
      device_id: device.id,
      reason,
      button_action: view.action,
      button_tone: view.tone,
    });
  };

  const handleMainClick = async () => {
    if (view.disabled || view.action === 'none' || askingRef.current) return;
    if (isTapPartOfBurst(view.action, Date.now(), lastIgnoredTapMsRef.current, buttonMemoryRef.current.memory.actionSinceMs)) {
      noteIgnoredTap('burst');
      return;
    }
    // PARAR nunca pergunta: fechar a válvula é sempre imediato.
    if (view.action === 'stop') {
      clickRef.current = { action: 'parar' };
      requestValveStop();
      return;
    }

    // v5.70.0 (WEB-VALVE-01): solo na meta ou acima, ou chuva detectada -> confirmar antes de regar
    const advice = manualStartAdvice({
      soilMoisture: telemetry ? telemetry.soilMoisture : null,
      soilFault: telemetry ? telemetry.soilFault : false,
      rainDetected: telemetry ? telemetry.rainDetected : false,
      readingMs: telemetry ? telemetry.timestamp.getTime() : null,
      nowMs: Date.now(),
      intervalMs: telemetry?.teleIntMs ?? device.settings.telemetryIntervalMs ?? null,
      targetMoisture: device.settings.targetMoisture,
    });
    if (advice) {
      const askedDeviceId = device.id;
      askingRef.current = true;
      let ok = false;
      try {
        ok = await confirm({
          title: advice.title,
          message: advice.message,
          confirmLabel: advice.confirmLabel,
          cancelLabel: advice.cancelLabel,
          tone: 'primary',
        });
      } finally {
        askingRef.current = false;
      }
      const stillStartable =
        deviceIdRef.current === askedDeviceId &&
        !viewRef.current.disabled &&
        viewRef.current.action === 'start';
      logWebDiagnostic('INFO', 'ui.valve.start_advice', {
        device_id: askedDeviceId,
        reasons: advice.reasons.join('+'),
        soil_moisture_pct: advice.soilPct,
        target_moisture_pct: advice.targetPct,
        decision: !ok ? 'cancelled' : stillStartable ? 'confirmed' : 'confirmed_but_state_changed',
      });
      if (!ok || !stillStartable) return;
    }

    clickRef.current = { action: 'ligar' };
    triggerValveToggle(selectedSeconds);
  };


  // Durante a espera o registro antecipado já marca 'incerto': a etiqueta só reflete isso
  // depois que a espera termina (senão piscaria "Estado não confirmado" a cada clique).
  const pill = confirmationUncertain && !isBusy
    ? { text: 'Estado não confirmado', cls: 'bg-amber-50 text-warning', dot: 'bg-[#EF6C00]' }
    : isValveOpen
      ? { text: isLockedBySchedule ? 'Irrigando (agenda)' : 'Irrigando', cls: 'bg-blue-50 text-info', dot: 'bg-info animate-pulse' }
      : isValvePending
        ? { text: 'Reserva pendente', cls: 'bg-sunken text-ink-muted', dot: 'bg-[#90A4AE]' }
        : { text: 'Válvula desligada', cls: 'bg-sunken text-ink-muted', dot: 'bg-[#90A4AE]' };

  return (
    <div>
      <div className="flex items-center justify-between gap-2 mb-3 px-1">
        <h2 className="text-sm font-bold uppercase tracking-wider text-ink-muted inline-flex items-center gap-1.5 min-w-0">
          <span className="sm:hidden">Irrigação</span><span className="hidden sm:inline">Controle de irrigação</span> <InfoTip k="ack" align="left" />
        </h2>
        {/* v5.80.0 (UX-26): selo numa linha só, também no celular */}
        <span className={`shrink-0 whitespace-nowrap inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-0.5 rounded-full ${pill.cls}`} data-testid="valve-pill">
          <span className={`w-1.5 h-1.5 rounded-full ${pill.dot}`} aria-hidden />
          {pill.text}
        </span>
      </div>

      <div className="bg-surface rounded-2xl border border-line p-5 shadow-sm space-y-3">
        {/* v5.74.0 (UX-11): atalhos pequenos só para esta rega; o ajuste fino fica em Configurações */}
        <div
          className={`transition-opacity duration-300 ${selectorInactive ? 'opacity-50' : ''}`}
          data-testid="valve-shortcuts"
        >
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Tempo desta rega">
            {manualShortcuts(defaultSeconds, isDemoUser).map((o) => {
              const active = selectedSeconds === o.seconds;
              return (
                <button
                  key={o.seconds}
                  type="button"
                  disabled={!o.allowed || isBusy || selectorInactive || cooldownSec > 0}
                  aria-pressed={active}
                  title={o.allowed ? (o.isDefault ? 'Tempo padrão (Configurações)' : 'Só para esta rega') : 'Acima do limite do Usuário Teste'}
                  onClick={() => setSelectedSeconds(o.seconds)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold tabular-nums transition disabled:cursor-not-allowed disabled:opacity-40 ${
                    active
                      ? 'bg-[#1976D2] text-white shadow-sm'
                      : 'bg-surface text-ink-muted border border-line enabled:hover:text-ink'
                  }`}
                >
                  {o.label}
                </button>
              );
            })}
          </div>
          <p className="mt-1.5 px-0.5 text-xs text-ink-muted">
            Padrão: <strong className="text-ink">{formatManualDuration(defaultSeconds)}</strong>
            {isDemoUser ? (
              <> · limite do Usuário Teste: {formatManualDuration(maxManualSeconds(true))} por rega</>
            ) : (
              <>
                {' · '}
                {/* v5.74.1 (UX-12): leva direto ao card do tempo padrão, destaca e foca o controle */}
                <Link
                  to={settingsHref('rega')}
                  onClick={() => {
                    void revealAnchor([MANUAL_DEFAULT_ANCHOR_ID]).then((found) => {
                      if (found) document.getElementById(MANUAL_DEFAULT_INPUT_ID)?.focus({ preventScroll: true });
                    });
                  }}
                  className="font-bold text-brand hover:text-brand-strong"
                  data-testid="valve-default-link"
                >
                  mudar em Configurações
                </Link>
              </>
            )}
          </p>
        </div>
        {/* Botão principal: a cor e o rótulo SÃO o estado. Altura fixa. */}
        <div className="relative">
        <button
          type="button"
          disabled={view.disabled}
          aria-busy={view.tone === 'busy'}
          onClick={handleMainClick}
          onKeyDown={(e) => {
            // Enter segurado repete o clique: um comando de válvula nunca nasce de tecla presa.
            if (e.repeat && e.key === 'Enter') {
              e.preventDefault();
              noteIgnoredTap('key_repeat');
            }
          }}
          className={`w-full h-14 px-5 rounded-xl text-[15px] font-semibold text-white shadow-sm flex items-center justify-center gap-2.5 transition-colors duration-300 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-[#1976D2] ${
            BUTTON_TONE_CLASS[view.tone]
          } ${view.dimmed ? 'opacity-60' : ''}`}
        >
          <ButtonIcon icon={view.icon} />
          <span>{view.label}</span>
          {view.detail && (
            <>
              <span className="opacity-60" aria-hidden>·</span>
              <span className="tabular-nums">{view.detail}</span>
            </>
          )}
        </button>
        {/* web 5.88.0 (WEB-TAP-BURST-01): botão inativo não avisa do toque; esta camada avisa. */}
        {view.disabled && (
          <span
            aria-hidden
            data-testid="valve-tap-catcher"
            className="absolute inset-0 rounded-xl cursor-not-allowed"
            onPointerDown={() => noteIgnoredTap('disabled')}
          />
        )}
        </div>

        {/* Linha única de status: altura fixa, sem caixas coloridas que aparecem e somem. */}
        <p
          role="status"
          aria-live="polite"
          className={`min-h-[2.5rem] flex items-start gap-1.5 px-1 text-xs leading-5 font-medium ${STATUS_TONE_CLASS[status.tone]}`}
        >
          <StatusIcon tone={status.tone} />
          <span>{status.text}</span>
        </p>

      </div>
    </div>
  );
}
