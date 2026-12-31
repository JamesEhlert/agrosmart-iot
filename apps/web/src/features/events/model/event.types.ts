/**
 * =====================================================================================
 * ARQUIVO: src/features/events/model/event.types.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-03T00:55:00-03:00
 * VERSÃO: v5.25.0
 * PROPÓSITO: Modelo e tradutores semânticos para a linha do tempo de auditoria
 *            (`devices/{deviceId}/history`).
 * CHANGELOG:
 * - v5.85.0: (WEB-WATER-01) `water` = litros estimados da rega (bloco `water` da AckToFirestore 5.36.0+)
 *            e `waterAvoided` = água que a agenda pulada não usou (`extra.water_avoided_l`, agendador
 *            5.33.0+). Campos opcionais: registros antigos continuam iguais.
 * - v5.62.0: (WEB-51) motivo `station_unstable` (modo seguro por reinícios em série) traduzido
 *            e tratado como alerta.
 * - v5.51.0 (2026-12-01 UTC): `stationTzOffset` = fuso da estação NO MOMENTO do evento
 *            (`station_tz_offset`, Scheduler_Logic v5.29.0+) e `eventTimezone()`: cada
 *            evento é mostrado no fuso em que aconteceu; sem o campo, usa o fuso atual.
 * - v5.36.0 (2026-11-24 UTC): guarda `status` e `event_code` do histórico; comando de
 *            convidado aparece como "Demonstração (convidado)" (WEB-01); novo motivo
 *            `no_ack_timeout` (comando sem confirmação, Scheduler_Logic v5.27.0).
 * - v5.26.0 (Fase 3C item 9, 2026-11-23 UTC):
 *            1. Origem `unregistered` (ACK sem registro no servidor) vira alerta de
 *               seguranca, com origem e resultado traduzidos;
 *            2. Novos motivos do firmware 5.25.x e da Lambda Ack traduzidos;
 *            3. `translateOtaStatus` traduz o status do ciclo OTA (ex.: verifying).
 * - v5.25.0: [Auditoria 03]
 *            1. `ota_rebooting` traduzido como "Binário Gravado (Aguardando Self-Test)"
 *               em vez de anunciar sucesso final antes do reboot;
 *            2. Preserva `timestamp: null` quando ausente sem fabricar `new Date()`;
 *            3. `translateEventReason` informa "Motivo não informado" quando vazio.
 * =====================================================================================
 */

import { parseFirestoreDate } from '../../devices/model/device.schema';
import { parseWaterAvoided, parseWaterUsage, type WaterAvoidedCode, type WaterUsage } from '../../water/model/water';

export type EventFilterKey = 'all' | 'schedule' | 'command' | 'alerts';

export interface ActivityLogModel {
  id: string;
  timestamp: Date | null;
  updatedAt?: Date | null;
  deviceEventAt?: Date | null;
  /** v5.51.0: fuso (horas) da estação no momento do evento; null em registros antigos/manuais. */
  stationTzOffset?: number | null;
  terminalEventId?: string | null;
  scheduleLabel?: string | null;
  type: string;
  source: string;
  message: string;
  result: string | null;
  reason: string | null;
  commandId: string | null;
  details: Record<string, unknown> | null;
  isFromSchedule: boolean;
  isManualCommand: boolean;
  isSecurityOrAlert: boolean;
  /** v5.26.0 (Fase 3C item 9): ACK de comando que o servidor nunca registrou. */
  isUnregistered?: boolean;
  /** v5.36.0: status bruto do histórico (ex.: `unconfirmed`) e código do evento. */
  status?: string | null;
  eventCode?: string | null;
  /** v5.85.0 (WEB-WATER-01): litros estimados da rega; null quando o registro não tem o bloco. */
  water?: WaterUsage | null;
  /** v5.85.0 (WEB-WATER-01): água que a agenda pulada deixou de usar (chuva, solo úmido). */
  waterAvoided?: { liters: number; code: WaterAvoidedCode } | null;
}

export function parseScheduleLabel(value: unknown): string | null {
  return typeof value === 'string' ? value.trim() || null : null;
}

export function parseDeviceEventDate(value: unknown): Date | null {
  // Epoch em segundos informado pelo controlador. Zero indica relógio indisponível.
  const seconds = typeof value === 'number' ? value : NaN;
  if (!Number.isFinite(seconds) || seconds < 1577836800 || seconds > 253402300799) return null;
  const date = new Date(seconds * 1000);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** v5.51.0: fuso gravado no evento (inteiro de −12 a +14) ou null. */
export function parseStationTzOffset(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value >= -12 && value <= 14 ? value : null;
}

/**
 * v5.51.0: fuso em que o evento deve ser mostrado. Usa o fuso gravado no momento do
 * evento; sem ele (registros antigos, comandos manuais), usa o fuso atual da estação.
 * `differsFromCurrent` avisa a tela para mostrar o fuso ao lado do horário.
 */
export function eventTimezone(
  log: Pick<ActivityLogModel, 'stationTzOffset'>,
  currentOffset: number,
): { offset: number; recorded: boolean; differsFromCurrent: boolean } {
  const recorded = typeof log.stationTzOffset === 'number';
  const offset = recorded ? (log.stationTzOffset as number) : currentOffset;
  return { offset, recorded, differsFromCurrent: recorded && offset !== currentOffset };
}

const ALERT_REASONS = new Set([
  'rain_interlock',
  'power_loss_reset',
  'failsafe_no_deadline',
  'failsafe',
  'ota_rollback',
  'ota_hash_mismatch',
  'ota_valve_busy',
  'ota_power_loss',
  'command_expired',
  'rate_limited',
  'invalid_calibration',
  // v5.26.0 (Fase 3C item 9): protecoes fisicas e de seguranca do firmware 5.25.x
  'power_unstable',
  'power_loss_rollback',
  'failsafe_guard_timer',
  'valve_task_stall',
  'valve_guard_pending',
  'unregistered_command',
  'ota_selftest_timeout',
  'ota_signature_invalid',
  'ota_signature_missing',
  // v5.62.0 (WEB-51): modo seguro por reinícios anormais em série (firmware 5.29.1+)
  'station_unstable',
  // v5.91.0 (WEB-PWR-TXT-01): sem tomada (firmware 5.36.0+)
  'mains_power_lost',
  'power_lost',
  'ota_on_battery',
]);

/**
 * Desserializa um documento de `devices/{deviceId}/history/{logId}` em `ActivityLogModel`.
 */
export function parseActivityLogFromFirestore(
  data: Record<string, unknown> | undefined,
  docId: string,
): ActivityLogModel {
  const raw = data ?? {};
  const type = typeof raw.type === 'string' ? raw.type : 'info';
  const source = typeof raw.source === 'string' ? raw.source : 'system';
  const message = typeof raw.message === 'string' ? raw.message : 'Sem detalhes';
  const result = typeof raw.result === 'string' ? raw.result : null;
  const reason = typeof raw.reason === 'string' ? raw.reason : null;
  const commandId = typeof raw.command_id === 'string' ? raw.command_id : null;
  const details =
    typeof raw.details === 'object' && raw.details !== null
      ? (raw.details as Record<string, unknown>)
      : null;

  const isFromSchedule =
    source === 'schedule' ||
    (typeof raw.schedule_id === 'string' && Boolean(raw.schedule_id.trim())) ||
    ((source === 'command' || source === 'manual') &&
      Boolean(commandId && commandId.startsWith('sched-')));

  const isManualCommand =
    (source === 'command' || source === 'manual') && !isFromSchedule;

  const reasonLower = (reason ?? '').toLowerCase();
  // v5.26.0 (Fase 3C item 9): ACK de comando que o servidor nunca registrou
  // (AckToFirestore v5.30.0 grava source="unregistered" e details.unregistered=true).
  const isUnregistered =
    source === 'unregistered' ||
    details?.unregistered === true ||
    reasonLower === 'unregistered_command';
  const isSecurityOrAlert =
    isUnregistered ||
    type === 'security_alert' ||
    type === 'error' ||
    type === 'skipped' ||
    source === 'weather_ai' ||
    result === 'failed' ||
    ALERT_REASONS.has(reasonLower);

  return {
    id: docId,
    timestamp: parseFirestoreDate(raw.timestamp),
    updatedAt: parseFirestoreDate(raw.updated_at),
    deviceEventAt: parseDeviceEventDate(raw.device_ts ?? details?.device_ts),
    stationTzOffset: parseStationTzOffset(raw.station_tz_offset),
    terminalEventId: typeof raw.terminal_event_id === 'string'
      ? raw.terminal_event_id
      : typeof details?.event_id === 'string' ? details.event_id : null,
    type,
    source,
    message,
    result,
    reason,
    commandId,
    details,
    scheduleLabel: isFromSchedule ? parseScheduleLabel(raw.schedule_label) : null,
    isFromSchedule,
    isManualCommand,
    isSecurityOrAlert,
    isUnregistered,
    status: typeof raw.status === 'string' ? raw.status : null,
    eventCode: typeof raw.event_code === 'string' ? raw.event_code : null,
    water: parseWaterUsage(raw.water),
    waterAvoided: parseWaterAvoided(raw.extra),
  };
}

/**
 * Formata durações em segundos ("por 120 s") em minutos legíveis ("por 2 min").
 */
export function formatLogMessageDuration(message: string): string {
  return message.replace(/por (\d+)\s*s/g, (_match, secStr) => {
    const secs = parseInt(String(secStr), 10);
    if (Number.isNaN(secs)) return _match;
    const mins = Math.floor(secs / 60);
    const rem = secs % 60;
    if (mins === 0) return `por ${secs} s`;
    if (rem === 0) return `por ${mins} min`;
    return `por ${mins} min e ${rem} s`;
  });
}

/** v5.91.0 (WEB-PWR-TXT-01): motivos de energia do firmware 5.36.0+. */
const POWER_REASON_TEXT = {
  mains_power_lost: 'Estação sem tomada: na bateria a válvula não abre',
  power_lost: 'Faltou a tomada durante a rega: a válvula foi fechada',
  ota_on_battery: 'Atualização recusada: estação na bateria, com carga baixa para gravar com segurança',
} as const;

/**
 * v5.91.0 (WEB-PWR-TXT-01): mensagem do evento como a tela mostra. O servidor escreve o motivo que não
 * conhece como código ("Comando interrompido (mains_power_lost)"); aqui os de energia viram texto. Quando
 * a função de confirmações passar a traduzi-los, isto deixa de achar o código e não muda nada.
 */
export function formatLogMessage(message: string): string {
  return formatLogMessageDuration(message).replace(
    /\((mains_power_lost|power_lost|ota_on_battery)\)/g,
    (_match, code: keyof typeof POWER_REASON_TEXT) => `(${POWER_REASON_TEXT[code].charAt(0).toLowerCase()}${POWER_REASON_TEXT[code].slice(1)})`,
  );
}

/**
 * Traduz a origem técnica (`source`) do evento para português claro.
 */
export function translateEventSource(log: ActivityLogModel): string {
  if (log.isUnregistered || log.source === 'unregistered') {
    return 'Não registrado no servidor (possível injeção)';
  }
  if (log.type === 'ota_verification') return 'Self-Test de Boot (OTA)';
  if (log.isManualCommand && isOtaEvent(log)) return 'Atualização de Firmware (OTA)';
  // v5.36.0 (WEB-01): o servidor carimba `demo-` no command_id dos convidados.
  if (log.commandId && log.commandId.startsWith('demo-')) return 'Demonstração (convidado)';
  if (log.isManualCommand) return 'Acionamento Manual (App / Web)';
  // v5.41.0: botões físicos (AckToFirestore v5.33.0 grava source="local_button").
  if (log.source === 'local_button' || log.type === 'local_action') return 'Botão físico da estação';
  if (log.isFromSchedule) return 'Automação por Agendamento';

  switch (log.source) {
    case 'weather_ai':
      return 'Inteligência Climática (Chuva / Open-Meteo)';
    case 'system':
      return 'Sistema de Segurança Embarcado';
    default:
      return log.source.toUpperCase();
  }
}

/** AGRO_E1: motivos de recusa por proteção (anti-rajada, pausa do relé, confirmações). */
export const PROTECTIVE_EVENT_REASONS: ReadonlySet<string> = new Set([
  'rate_limited',
  'valve_cooldown',
  'device_rate_limited',
  'ack_outbox_busy',
  'valve_guard_pending',
  'mains_power_lost',  // v5.91.0: LIGAR recusado sem tomada
  'ota_on_battery',  // v5.91.0: OTA recusado na bateria
]);

/** AGRO_E1: evento de atualização de firmware (OTA), para não aparecer como "manual". */
export function isOtaEvent(log: ActivityLogModel): boolean {
  const r = (log.reason ?? '').toLowerCase();
  const action = typeof log.details?.action === 'string' ? log.details.action.toLowerCase() : '';
  return r.startsWith('ota_') || log.type.toLowerCase().startsWith('ota') || action === 'ota';
}

/**
 * Traduz o resultado técnico (`result` / `type` / `reason`) para português claro.
 */
export function translateEventResult(log: ActivityLogModel): string {
  const r = (log.reason ?? '').toLowerCase();
  if (log.isUnregistered || log.source === 'unregistered') {
    return log.result === 'failed'
      ? 'Alerta de Segurança: comando sem registro (falhou na estação)'
      : 'Alerta de Segurança: executado pela estação sem registro no servidor';
  }
  if (r === 'rain_interlock') return 'Proteção Ativada (Chuva no Local)';
  if (r === 'power_loss_reset' || r === 'ota_power_loss') {
    return 'Recuperação de Queda de Energia (Crash Recovery)';
  }
  if (r === 'power_lost') return 'Rega interrompida: faltou a tomada';
  if (r === 'ota_rollback') return 'Revertido Automaticamente (Auto-Rollback)';
  if (r === 'ota_updated') {
    return 'Firmware Atualizado e Validado no Boot';
  }
  if (r === 'ota_rebooting') {
    return 'Binário Gravado (Reiniciando para Self-Test)';
  }
  if (r === 'config_updated') return 'Calibração Confirmada pelo ESP32';
  // AGRO_E1: recusa de proteção não é falha da estação.
  if (PROTECTIVE_EVENT_REASONS.has(r)) return 'Recusado pela proteção da estação';
  if (log.result === 'failed' || log.type === 'error') {
    return 'Interrompido / Falha na Execução';
  }
  if (log.result === 'success') return 'Concluído com Sucesso';
  if (log.type === 'skipped') return 'Pulado Automaticamente (Prevenção)';
  return 'Informação Registrada';
}

/** v5.42.0: código desconhecido → texto legível ("valve_busy_x" → "Valve busy x"), nunca vazio. */
export function humanizeReasonCode(code: string): string {
  const clean = code.replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').trim();
  if (!clean) return 'Motivo específico não informado';
  return clean.charAt(0).toUpperCase() + clean.slice(1);
}

/**
 * Traduz os códigos de motivo (`reason`) gerados pelo Firmware ESP32 e pelas Lambdas AWS.
 */
export function translateEventReason(reason?: string | null): string {
  if (!reason || !reason.trim()) return 'Motivo específico não informado';
  switch (reason.trim().toLowerCase()) {
    case 'duration_elapsed':
      return 'Tempo programado concluído com precisão';
    case 'timeout':
      return 'Tempo limite atingido (Timeout)';
    case 'manual_stop':
    case 'manual_off':
      return 'Desligado manualmente pelo operador';
    case 'already_off':
      return 'A válvula já se encontrava fechada';
    case 'valve_not_on':
      return 'Falha física ao acionar a válvula solenoide';
    case 'rain_interlock':
      return 'Interlock na borda: sensor físico detectou chuva';
    case 'power_loss_reset':
      return 'Crash Recovery: queda de energia durante a rega';
    // v5.91.0 (WEB-PWR-TXT-01): firmware 5.36.0+
    case 'mains_power_lost':
      return POWER_REASON_TEXT.mains_power_lost;
    case 'power_lost':
      return POWER_REASON_TEXT.power_lost;
    case 'ota_on_battery':
      return POWER_REASON_TEXT.ota_on_battery;
    case 'duplicate_ignored':
      return 'Idempotência: comando repetido ignorado com segurança';
    case 'command_expired':
      return 'Proteção TTL: comando descartado pois expirou na rede';
    case 'rate_limited':
      return 'Anti-rajada da estação: muitos LIGAR seguidos (até 6, depois 1 a cada 30 s)';
    case 'device_rate_limited':
      return 'Anti-rajada do servidor: muitos LIGAR seguidos (até 6, depois 1 a cada 30 s)';
    case 'valve_cooldown':
      return 'Pausa de proteção do relé: menos de 2 s desde o último desligamento';
    case 'ack_outbox_busy':
      return 'Estação ainda enviando confirmações anteriores (memória de ACK ocupada)';
    case 'ack_storage_unavailable':
      return 'Memória de confirmações indisponível: LIGAR bloqueado por segurança';
    case 'config_updated':
      return 'Parâmetros de calibração e intervalo aplicados na estação';
    case 'invalid_calibration':
      return 'Calibração recusada: margem entre seco e molhado menor que 100';
    case 'payload_too_large':
      return 'Proteção de memória: pacote JSON excedeu o limite do buffer';
    case 'failsafe_no_deadline':
    case 'failsafe':
      return 'Desligamento de emergência (Failsafe de Hardware)';
    case 'ota_updated':
      return 'OTA concluído: nova partição validada no Self-Test pós-boot';
    case 'ota_rebooting':
      return 'OTA: binário gravado, fila drenada e SHA-256 conferido (reiniciando)';
    case 'ota_same_version':
      return 'OTA ignorado: a estação já estava com esta versão instalada';
    case 'ota_valve_busy':
      return 'Safety Interlock: OTA recusado pois a válvula estava aberta';
    case 'ota_low_heap':
      return 'OTA recusado: memória RAM livre insuficiente no momento';
    case 'ota_hash_mismatch':
      return 'Segurança OTA: assinatura SHA-256 inválida (arquivo descartado)';
    case 'ota_http_failed':
      return 'Falha de rede durante download HTTPS do Amazon S3 (após 3 tentativas)';
    case 'ota_flash_error':
      return 'Falha de escrita na partição OTA da memória Flash';
    case 'ota_power_loss':
      return 'Queda de energia durante download OTA (partição original mantida intacta)';
    case 'ota_rollback':
      return 'Bootloader reverteu para a partição anterior (Auto-Rollback)';
    case 'ota_signature_invalid':
      return 'Firmware recusado: assinatura digital inválida';
    case 'ota_signature_missing':
      return 'Firmware recusado: release sem assinatura digital';
    case 'ota_downgrade_blocked':
      return 'Atualização recusada: versão mais antiga bloqueada (anti-downgrade)';
    // v5.61.0: pedido OTA que a estação não recebeu ou não respondeu (Scheduler_Logic v5.30.0)
    case 'ota_not_delivered':
      return 'Atualização não entregue: a estação não recebeu o pedido (estava reiniciando ou sem conexão). Nada foi gravado.';
    case 'ota_no_ack_timeout':
      return 'Atualização sem resposta da estação dentro do prazo (a versão anterior continua instalada)';
    case 'ota_station_offline':
      return 'Atualização recusada: a estação estava offline';
    case 'ota_station_starting':
      return 'Atualização recusada: a estação tinha acabado de ligar ou reconectar';
    case 'ota_version_blocked':
      return 'Versão bloqueada na estação após falha anterior';
    case 'ota_selftest_timeout':
      return 'Nova versão não conectou à AWS no prazo; estação voltou à versão anterior';
    case 'ota_current_version_unknown':
      return 'Versão atual da estação desconhecida; atualização não iniciada';
    // v5.26.0 (Fase 3C item 9): motivos do firmware 5.25.x e da Lambda Ack
    case 'ota_observing':
      return 'Observando a nova versão: 90 s contínuos conectada à AWS (prazo de 10 min)';
    case 'power_unstable':
      return 'Bloqueado por energia instável (quedas repetidas); válvula mantida fechada';
    // v5.62.0 (WEB-51): firmware 5.29.1+
    case 'station_unstable':
    case 'crash_loop_safe_mode':
      return 'Bloqueado: estação em modo seguro após reinícios anormais em série (até 30 min); válvula mantida fechada';
    case 'power_loss_rollback':
      return 'Queda de energia: a válvula voltou ao estado seguro (fechada)';
    case 'failsafe_guard_timer':
      return 'Guarda independente fechou a válvula (prazo máximo excedido)';
    case 'valve_task_stall':
      return 'Guarda independente fechou a válvula (controle da válvula travado)';
    case 'valve_guard_pending':
      return 'Recusado: proteção da válvula ainda em andamento';
    case 'unregistered_command':
      return 'Comando sem registro no servidor (possível injeção ou teste)';
    case 'cancelled_by_off':
    case 'superseded_by_off':
      return 'Encerrado por um comando de desligar (OFF)';
    // v5.81.1 (fw 5.33.0, FW-OFF-STALE-01): OFF atrasado recusado para não fechar uma rega mais nova
    case 'stale_off_newer_irrigation':
      return 'Desligar atrasado ignorado: já havia uma irrigação mais nova em andamento';
    case 'valve_already_open':
      return 'A válvula já se encontrava aberta';
    case 'no_ack_timeout':
      return 'A estação não confirmou o comando a tempo (provável queda de energia ou de internet)';
    // v5.42.0: display e botões físicos (firmware 5.27.0)
    case 'display_on':
      return 'Tela da estação acesa pelo botão físico';
    case 'display_off':
      return 'Tela da estação apagada pelo botão físico';
    case 'display_updated':
      return 'Ajuste do display aplicado e gravado na estação';
    case 'buttons_updated':
      return 'Duração do botão de irrigação gravada na estação';
    case 'local_config_updated':
      return 'Ajustes do display e do botão aplicados na estação';
    case 'local_button_stop':
      return 'Desligado no botão físico da estação';
    case 'button_stuck':
      return 'Botão travado (apertado por mais de 10 s): válvula fechada por segurança';
    case 'raining_before_activation':
    case 'raining_now':
      return 'Chuva detectada no local: irrigação não iniciada';
    case 'valve_busy':
      return 'Válvula ocupada por outra operação';
    case 'valve_failed_to_start':
      return 'A válvula não conseguiu iniciar';
    case 'ota_busy':
    case 'ota_in_progress':
      return 'Atualização de firmware em andamento: ação bloqueada';
    case 'brownout_safe_mode':
      return 'Modo seguro por quedas de energia: irrigação bloqueada';
    case 'durable_reservation_failed':
      return 'Memória de confirmações cheia: ação bloqueada por segurança';
    case 'nvs_write_error':
    case 'failed_to_persist_config':
      return 'A estação não conseguiu gravar o ajuste na memória';
    case 'invalid_display_mode':
    case 'display_minutes_out_of_range':
    case 'display_minutes_required':
    case 'display_minutes_only_with_on':
    case 'display_minutes_without_mode':
    case 'btn_irrig_min_invalid':
    case 'btn_irrig_min_out_of_range':
    case 'invalid_config':
      return 'Ajuste recusado pela estação: valor fora da faixa permitida';
    case 'empty_local_config':
      return 'Ajuste vazio: nada a aplicar';
    default:
      return humanizeReasonCode(reason.trim());
  }
}

/**
 * v5.26.0 (Fase 3C item 9): traduz o status do ciclo OTA (`ota_status.status`) para o
 * painel, em vez de exibir o código técnico em maiúsculas.
 */
export function translateOtaStatus(status?: string | null): string {
  const s = (status ?? '').trim().toLowerCase();
  switch (s) {
    case 'pending':
    case 'received':
      return 'Solicitado';
    case 'started':
      return 'Baixando e validando';
    case 'rebooting':
      return 'Reiniciando';
    case 'done':
      return 'Gravado';
    case 'verifying':
      return 'Verificando';
    case 'verified_online':
      return 'Verificado';
    case 'rolled_back':
      return 'Revertido';
    case 'failed':
    case 'error':
      return 'Falhou';
    case 'publish_failed':
      return 'Falha ao publicar';
    case 'idle':
      return 'Parada'; // v5.79.0: antes aparecia "IDLE"
    default:
      return s ? s.toUpperCase() : '—';
  }
}
