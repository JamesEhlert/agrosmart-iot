/**
 * =====================================================================================
 * ARQUIVO: src/features/notifications/model/notifications.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-25T06:30:00Z (UTC)
 * VERSÃO: v5.91.0 (bateria, supervisor e rega sem tomada: WEB-BAT-01, WEB-WDX-01, WEB-PWR-TXT-01); v5.83.0 (dispensar e limpar avisos, grupos novas/lidas); v5.67.0 (chuva provável: pressão da estação x previsão); v5.57.0 (âncoras); v5.42.0
 * PROPÓSITO: Central de notificações (regras puras, testáveis). Junta o que o site JÁ lê,
 *            sem consulta nova cara: estado da estação (presença), última leitura (sensores,
 *            cartão SD, botão travado, memória de confirmações), firmware disponível,
 *            agendas (sobrepostas, repetidas, sem dias), previsão de chuva e o histórico
 *            das últimas 24 h (regas puladas, falhas, sem confirmação, alertas de segurança).
 *            "Lida" e "dispensada" ficam neste navegador (localStorage), nada é gravado no servidor:
 *            o registro oficial continua sendo a tela de Logs, que o sino não apaga.
 * =====================================================================================
 */

import type { DeviceModel } from '../../devices/model/device.types';
import type { TelemetryModel } from '../../telemetry/model/telemetry.types';
import { type ScheduleModel, scheduleDurationSeconds } from '../../schedules/model/schedule.types';
import type { WeatherForecastData } from '../../weather/model/weather.types';
import { formatLogMessage, type ActivityLogModel } from '../../events/model/event.types';
import { findConflicts } from '../../schedules/model/scheduleInsights';
import { isFailedLog, isSecurityLog, isSkippedWateringLog, isUnconfirmedLog } from '../../events/model/logFilters';
import { isOtaEffectivelyActive, isOtaStale } from '../../firmware-update/model/otaLiveness';
import { isOtaSupersededByInstalledFw } from '../../devices/model/device.schema';
import { describePower, describeSupervisor, offlinePowerHint } from '../../telemetry/model/stationPower';
import { assessRainRisk, formatPressureDelta } from '../../telemetry/model/pressureTrend';
import { settingsHref } from '../../station-settings/model/settingsTabs';

export type NotificationSeverity = 'critical' | 'warning' | 'info' | 'success';

export interface AppNotification {
  id: string;
  severity: NotificationSeverity;
  /** 'state' = situação atual (some quando resolve); 'event' = algo que aconteceu. */
  kind: 'state' | 'event';
  title: string;
  body: string;
  at: Date | null;
  /** v5.57.0: `anchors` = ids dos cartões a destacar, em ordem (o primeiro que existir). */
  link?: { to: string; label: string; anchors?: string[] };
}

export interface NotificationInput {
  device: DeviceModel | null;
  telemetry: TelemetryModel | null | undefined;
  schedules: ScheduleModel[] | null;
  recentLogs: ActivityLogModel[] | null;
  forecast: WeatherForecastData | null | undefined;
  isDemo: boolean;
  nowMs?: number;
  /** v5.67.0 (FEAT-05): variação da pressão em 3 h (hPa); null/ausente sem barômetro ou sem 3 h de dados. */
  pressureDeltaHpa?: number | null;
}

const DAY_MS = 24 * 3600 * 1000;
const SEVERITY_ORDER: Record<NotificationSeverity, number> = { critical: 0, warning: 1, info: 2, success: 3 };
/** Previsão que vira aviso: chance de chuva ≥ 70% ou ≥ 5 mm no dia. */
export const RAIN_PROB_THRESHOLD = 70;
export const RAIN_MM_THRESHOLD = 5;
const MAX_EVENTS = 15;

/** Identificador curto e estável para um texto (para não repetir avisos iguais). */
export function shortHash(text: string): string {
  let h = 2166136261;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36);
}

function stateNotifications(input: NotificationInput): AppNotification[] {
  const out: AppNotification[] = [];
  const { device, telemetry, schedules, forecast, isDemo } = input;
  if (!device) return out;
  const nowMs = input.nowMs ?? Date.now();  // v5.60.0: prazo do OTA

  const powerHint = offlinePowerHint(telemetry);
  if (!device.isOnline) {
    out.push({
      id: 'state:offline',
      severity: 'critical',
      kind: 'state',
      title: 'Estação offline',
      body:
        'A estação parou de dar sinal de vida. Comandos e agendas esperam até ela voltar; a válvula fecha sozinha no prazo.' +
        (powerHint ? ` ${powerHint}` : ''),
      at: null,
      link: { to: '/monitor', label: 'Ver monitor', anchors: ['agora-na-estacao'] },
    });
  }

  if (telemetry) {
    for (const alert of telemetry.hardwareAlerts ?? []) {
      out.push({
        id: `state:hw:${shortHash(alert)}`,
        severity: 'warning',
        kind: 'state',
        title: 'Atenção no hardware da estação',
        body: alert,
        at: telemetry.timestamp ?? null,
        link: { to: '/monitor', label: 'Ver saúde da estação', anchors: ['saude-estacao'] },
      });
    }
    // v5.91.0 (WEB-BAT-01): o defeito do sensor da tomada já saiu como aviso de hardware. O id não leva
    // a tensão, para o aviso dispensado não voltar a cada leitura; passar a "fraca" avisa de novo.
    const power = describePower(telemetry.power);
    if (device.isOnline && power?.alert && !telemetry.power?.senseFault) {
      const onBattery = telemetry.power?.source === 'battery';
      out.push({
        id: `state:pwr:${onBattery ? 'battery' : 'reserve'}:${telemetry.power?.batteryLow ? 'low' : 'ok'}`,
        severity: 'warning',
        kind: 'state',
        title: onBattery ? 'Estação na bateria' : 'Bateria de reserva pede atenção',
        body: power.alert,
        at: telemetry.timestamp ?? null,
        link: { to: '/monitor', label: 'Ver saúde da estação', anchors: ['saude-estacao'] },
      });
    }
    const supervisor = describeSupervisor(telemetry.supervisor);
    if (supervisor?.alert) {
      out.push({
        id: `state:wdx:${telemetry.supervisor?.state}:${telemetry.supervisor?.resets}`,
        severity: 'warning',
        kind: 'state',
        title: 'Supervisor externo',
        body: supervisor.alert,
        at: telemetry.timestamp ?? null,
        link: { to: '/monitor', label: 'Ver saúde da estação', anchors: ['saude-estacao'] },
      });
    }
    const fault = telemetry.localControls?.btnFault ?? 0;
    if (fault > 0) {
      const which = fault === 3 ? 'Os dois botões' : fault & 2 ? 'O botão de irrigação' : 'O botão do display';
      out.push({
        id: `state:btn:${fault}`,
        severity: 'warning',
        kind: 'state',
        title: 'Botão da estação travado',
        body: `${which} está apertado há mais de 10 s e foi ignorado. Verifique umidade ou fio em curto na caixa.`,
        at: telemetry.timestamp ?? null,
        link: { to: settingsHref('estacao'), label: 'Ver display e botões', anchors: ['display-botoes'] },
      });
    }
    if (telemetry.protections?.ackOutboxFault) {
      out.push({
        id: 'state:ackfault',
        severity: 'warning',
        kind: 'state',
        title: 'Memória de confirmações com falha',
        body: 'A estação não consegue guardar confirmações; por segurança ela recusa ligar a válvula até normalizar.',
        at: telemetry.timestamp ?? null,
        link: { to: '/monitor', label: 'Ver saúde da estação', anchors: ['saude-estacao'] },
      });
    }
  }

  if (!isDemo && device.hasUpdateAvailable && device.availableOta?.version) {
    out.push({
      id: `state:ota:${device.availableOta.version}`,
      severity: 'info',
      kind: 'state',
      title: `Nova versão do firmware: v${device.availableOta.version}`,
      body: `A estação está com v${device.currentFw ?? '?'}. A atualização é assinada e volta sozinha se algo der errado.`,
      at: null,
      link: { to: settingsHref('firmware'), label: 'Atualizar firmware', anchors: ['firmware'] },
    });
  }
  // v5.60.0: "em andamento" só dentro do prazo; vencido vira aviso de "sem resposta"
  // v5.61.0 (WEB-50): pedido antigo, mas a versão alvo já está instalada (ex.: cabo USB) -> sem aviso
  const otaSuperseded =
    !!device.otaStatus && isOtaSupersededByInstalledFw(device.otaStatus, device.currentFw, nowMs);
  if (device.otaStatus && !otaSuperseded && isOtaStale(device.otaStatus, nowMs)) {
    out.push({
      id: `state:otastale:${device.otaStatus.lastCommandId ?? device.otaStatus.targetVersion ?? ''}`,
      severity: 'warning',
      kind: 'state',
      title: 'Atualização de firmware sem resposta',
      body: 'A estação não respondeu ao pedido a tempo e ele expirou. Confira se ela está online e tente de novo.',
      at: null,
      link: { to: settingsHref('firmware'), label: 'Ver atualização', anchors: ['firmware'] },
    });
  } else if (device.otaStatus && isOtaEffectivelyActive(device.otaStatus, nowMs)) {
    out.push({
      id: `state:otaprog:${device.otaStatus.targetVersion ?? ''}`,
      severity: 'info',
      kind: 'state',
      title: 'Atualização de firmware em andamento',
      body: 'Não desligue a estação até a confirmação da nova versão.',
      at: null,
      link: { to: settingsHref('firmware'), label: 'Acompanhar', anchors: ['firmware'] },
    });
  }

  if (schedules && schedules.length > 0) {
    const active = schedules.filter((s) => s.isEnabled);
    const conflicts = findConflicts(active);
    if (conflicts.size > 0) {
      const names = active.filter((s) => conflicts.has(s.id)).map((s) => s.label || s.time).slice(0, 3);
      out.push({
        id: `state:conflict:${shortHash([...conflicts.keys()].sort().join(','))}`,
        severity: 'warning',
        kind: 'state',
        title: 'Agendas sobrepostas',
        body: `${names.join(', ')}${conflicts.size > 3 ? ' e outras' : ''} se sobrepõem em algum dia. Ajuste os horários para não disputarem a válvula.`,
        at: null,
        link: { to: '/schedules', label: 'Revisar agendas', anchors: [...active.filter((x) => conflicts.has(x.id)).map((x) => `agenda-${x.id}`).slice(0, 1), 'lista-agendas'] },
      });
    }
    const seen = new Map<string, string>();
    for (const s of active) {
      const key = `${s.time}|${[...s.days].sort().join(',')}|${scheduleDurationSeconds(s)}`;
      if (seen.has(key)) {
        out.push({
          id: `state:dup:${shortHash(key)}`,
          severity: 'info',
          kind: 'state',
          title: 'Agenda repetida',
          body: `"${s.label || s.time}" é igual a "${seen.get(key)}" (mesmo horário, dias e duração). Uma delas é desnecessária.`,
          at: null,
          link: { to: '/schedules', label: 'Revisar agendas', anchors: [`agenda-${s.id}`, 'lista-agendas'] },
        });
      } else {
        seen.set(key, s.label || s.time);
      }
    }
    for (const s of active) {
      if (!s.days || s.days.length === 0) {
        out.push({
          id: `state:nodays:${s.id}`,
          severity: 'info',
          kind: 'state',
          title: 'Agenda sem dias marcados',
          body: `"${s.label || s.time}" está ativa mas não tem nenhum dia da semana: nunca vai rodar.`,
          at: null,
          link: { to: '/schedules', label: 'Revisar agendas', anchors: [`agenda-${s.id}`, 'lista-agendas'] },
        });
      }
    }
  }

  if (forecast?.daily?.length) {
    const days = forecast.daily.slice(0, 2);
    days.forEach((d, i) => {
      if (d.rainProbabilityMax >= RAIN_PROB_THRESHOLD || d.precipitationSumMm >= RAIN_MM_THRESHOLD) {
        const when = i === 0 ? 'hoje' : 'amanhã';
        const ai = device.settings.enableWeatherControl;
        out.push({
          id: `state:rain:${d.dateStr}`,
          severity: 'info',
          kind: 'state',
          title: `Chuva prevista ${when} (${Math.round(d.rainProbabilityMax)}%, ${d.precipitationSumMm.toFixed(1)} mm)`,
          body: ai
            ? 'A previsão de chuva está ligada: regas agendadas podem ser puladas para economizar água.'
            : 'A previsão de chuva está desligada: considere pausar as agendas ou ligá-la em Configurações.',
          at: null,
          link: { to: ai ? '/schedules' : settingsHref('local'), label: ai ? 'Ver agendas' : 'Abrir configurações', anchors: [ai ? 'lista-agendas' : 'localizacao'] },
        });
      }
    });
  }
  // v5.67.0 (FEAT-05): queda da pressão medida NA estação cruzada com a previsão das próximas 6 h.
  const risk = assessRainRisk({
    deltaHpa: input.pressureDeltaHpa ?? null,
    next6hProbPct: forecast?.next6h?.maxProbPct ?? null,
  });
  if (risk.level !== 'none') {
    const fall = formatPressureDelta(risk.deltaHpa);
    const ai = device.settings.enableWeatherControl;
    const link = { to: '/monitor', label: 'Ver pressão e previsão', anchors: ['sensores-agora', 'agora-na-estacao'] };
    if (risk.level === 'high') {
      out.push({
        id: 'state:prain:high',
        severity: 'warning',
        kind: 'state',
        title: 'Chuva provável nas próximas horas',
        body:
          `A pressão do ar na estação caiu (${fall}) e a previsão dá ${risk.next6hProbPct}% de chance de chuva nas próximas 6 h. ` +
          (ai
            ? 'A previsão de chuva está ligada: regas agendadas podem ser puladas.'
            : 'Considere adiar a próxima rega.'),
        at: null,
        link,
      });
    } else {
      out.push({
        id: 'state:prain:watch',
        severity: 'info',
        kind: 'state',
        title: 'Pressão do ar caindo rápido',
        body:
          `Caiu ${fall.replace(/^[−+±]/, '')} na estação. ` +
          (risk.next6hProbPct !== null
            ? `A previsão ainda dá só ${risk.next6hProbPct}% de chuva nas próximas 6 h, mas quedas assim costumam anteceder mudança de tempo.`
            : 'Sem previsão do tempo para comparar (cadastre a localização da estação), mas quedas assim costumam anteceder mudança de tempo.'),
        at: null,
        link,
      });
    }
  }
  return out;
}

function eventNotifications(logs: ActivityLogModel[], nowMs: number): AppNotification[] {
  const out: AppNotification[] = [];
  for (const log of logs) {
    const ts = log.timestamp?.getTime();
    if (typeof ts !== 'number' || nowMs - ts > DAY_MS) continue;
    const base = { kind: 'event' as const, at: log.timestamp, body: formatLogMessage(log.message), link: { to: '/logs', label: 'Ver nos logs', anchors: [`evento-${log.id}`, 'registro-eventos'] } };
    if (isSecurityLog(log)) {
      out.push({ ...base, id: `log:${log.id}`, severity: 'critical', title: 'Alerta de segurança' });
    } else if ((log.reason ?? '').toLowerCase() === 'button_stuck') {
      out.push({ ...base, id: `log:${log.id}`, severity: 'warning', title: 'Botão da estação travado' });
    } else if (['mains_power_lost', 'power_lost'].includes((log.reason ?? '').toLowerCase())) {
      // v5.91.0 (WEB-PWR-TXT-01): a rega não aconteceu, ou parou no meio, por falta de tomada
      const stopped = (log.reason ?? '').toLowerCase() === 'power_lost';
      out.push({ ...base, id: `log:${log.id}`, severity: 'warning', title: stopped ? 'Rega interrompida: faltou a tomada' : 'Rega recusada: estação sem tomada' });
    } else if (isFailedLog(log)) {
      out.push({ ...base, id: `log:${log.id}`, severity: 'warning', title: 'Falha na estação' });
    } else if (isUnconfirmedLog(log)) {
      out.push({ ...base, id: `log:${log.id}`, severity: 'warning', title: 'Comando sem confirmação' });
    } else if (isSkippedWateringLog(log)) {
      out.push({ ...base, id: `log:${log.id}`, severity: 'info', title: 'Rega pulada' });
    } else if ((log.reason ?? '').toLowerCase() === 'ota_updated' || log.type === 'ota_verification') {
      out.push({ ...base, id: `log:${log.id}`, severity: 'success', title: 'Firmware atualizado' });
    }
    if (out.length >= MAX_EVENTS) break;
  }
  return out;
}

export function buildNotifications(input: NotificationInput): AppNotification[] {
  const nowMs = input.nowMs ?? Date.now();
  const state = stateNotifications(input).sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]);
  const events = eventNotifications(input.recentLogs ?? [], nowMs).sort(
    (a, b) => (b.at?.getTime() ?? 0) - (a.at?.getTime() ?? 0),
  );
  return [...state, ...events];
}

// ---------- "lida" e "dispensada" (por navegador e por estação) ----------
export interface ReadState {
  ids: string[];
  /**
   * v5.83.0 (UX-32): avisos que a pessoa tirou do painel (X ou "Limpar tudo"). Opcional para
   * continuar lendo o que a 5.82 gravou (`{ ids }`). Fica só neste navegador, como o "lida".
   */
  dismissed?: string[];
}

export const READ_CAP = 300;

export function storageKey(deviceId: string): string {
  return `agrosmart.notif.read.${deviceId}`;
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((x: unknown): x is string => typeof x === 'string').slice(-READ_CAP) : [];
}

export function loadReadState(deviceId: string, storage: Pick<Storage, 'getItem'> | null): ReadState {
  try {
    const raw = storage?.getItem(storageKey(deviceId));
    const parsed = raw ? JSON.parse(raw) : null;
    const dismissed = stringList(parsed?.dismissed);
    return dismissed.length ? { ids: stringList(parsed?.ids), dismissed } : { ids: stringList(parsed?.ids) };
  } catch {
    return { ids: [] };
  }
}

export function saveReadState(deviceId: string, state: ReadState, storage: Pick<Storage, 'setItem'> | null): void {
  try {
    const dismissed = (state.dismissed ?? []).slice(-READ_CAP);
    storage?.setItem(
      storageKey(deviceId),
      JSON.stringify(dismissed.length ? { ids: state.ids.slice(-READ_CAP), dismissed } : { ids: state.ids.slice(-READ_CAP) }),
    );
  } catch {
    /* sem armazenamento: vale só nesta aba */
  }
}

/**
 * Mantém só as marcas de "lida" e "dispensada" que ainda existem: quando um problema some e
 * volta depois (ex.: estação offline de novo), ele aparece outra vez, como não lido.
 */
export function pruneRead(state: ReadState, current: AppNotification[]): ReadState {
  const live = new Set(current.map((n) => n.id));
  const ids = state.ids.filter((id) => live.has(id));
  const dismissed = (state.dismissed ?? []).filter((id) => live.has(id));
  return dismissed.length ? { ids, dismissed } : { ids };
}

export function unreadCount(list: AppNotification[], state: ReadState): number {
  const read = new Set(state.ids);
  const gone = new Set(state.dismissed ?? []);
  return list.filter((n) => !read.has(n.id) && !gone.has(n.id) && n.severity !== 'success').length;
}

/** Quantas marcas existem ao todo (para saber se a limpeza mudou alguma coisa). */
export function readStateSize(state: ReadState): number {
  return state.ids.length + (state.dismissed?.length ?? 0);
}

export interface NotificationGroups {
  /** Ainda não vistas: aparecem primeiro, com destaque. */
  fresh: AppNotification[];
  /** Já vistas (clicadas ou "Marcar todas como lidas"). */
  seen: AppNotification[];
  /** Tiradas do painel; voltam com "Mostrar dispensados" ou se o problema acontecer de novo. */
  dismissed: AppNotification[];
}

/**
 * v5.83.0 (UX-32): divide a lista em novas, lidas e dispensadas, mantendo a ordem de
 * `buildNotifications` (situação atual por gravidade, depois os eventos do mais novo ao mais antigo).
 */
export function groupNotifications(list: AppNotification[], state: ReadState): NotificationGroups {
  const read = new Set(state.ids);
  const gone = new Set(state.dismissed ?? []);
  const out: NotificationGroups = { fresh: [], seen: [], dismissed: [] };
  for (const n of list) {
    if (gone.has(n.id)) out.dismissed.push(n);
    else if (read.has(n.id)) out.seen.push(n);
    else out.fresh.push(n);
  }
  return out;
}

/** Dispensar também marca como lido (não volta a contar no sino se for restaurado). */
export function dismissIds(state: ReadState, ids: string[]): ReadState {
  return {
    ids: [...new Set([...state.ids, ...ids])],
    dismissed: [...new Set([...(state.dismissed ?? []), ...ids])],
  };
}

export function restoreIds(state: ReadState, ids: string[]): ReadState {
  const back = new Set(ids);
  const dismissed = (state.dismissed ?? []).filter((id) => !back.has(id));
  return dismissed.length ? { ids: state.ids, dismissed } : { ids: state.ids };
}
