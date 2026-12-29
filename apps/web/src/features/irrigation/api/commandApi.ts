// ACK web correction v1: correlated server result; unknown outcome is preserved.
/**
 * =====================================================================================
 * ARQUIVO: src/features/irrigation/api/commandApi.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca (Fase 1 — F1.4)
 * DATA DE ATUALIZAÇÃO: 2026-11-21T02:30:00Z (UTC)
 * VERSÃO: v5.81.2 (escuta o comando depois do prazo: WEB-LATE-ACK-01); v5.56.2 (ACK também pela leitura da estação na API da AWS); v5.55.0 (ACK: consulta
 *         direta ao servidor se o tempo real congelar); v5.29.0 (ACK Web v1
 *         + Geracao/Revogacao de Passe Demo via Backend AWS)
 * PROPÓSITO: Serviço unificado de envio de comandos (`POST /command`), administração
 *            Zero-Trust de passes Demo (exclusivo do titular) e escuta reativa do ACK
 *            no Firestore com rastreamento detalhado em UTC (diagnostics.ts).
 * =====================================================================================
 */

import { doc, getDocFromServer, onSnapshot } from 'firebase/firestore';
import { awsAuthenticatedFetch } from '../../../shared/api/httpClient';
import { EnvConfig } from '../../../shared/config/env';
import { firestoreDb } from '../../../shared/config/firestore';
import { logWebDiagnostic } from '../../../shared/lib/diagnostics';
import { parseFirestoreDate } from '../../devices/model/device.schema';
import {
  AckLifecycleStatus,
  CommandAckEvent,
  SendCommandResponse,
} from '../model/command.types';

export interface GenerateDemoPassResponse {
  ok: true;
  deviceId: string;
  plainCode: string;
  tokenHint: string;
  tokenHashPrefix: string;
  expiresEpoch: number;
  oldDemoSchedulesPaused: number;
  message: string;
}

export interface RevokeDemoPassResponse {
  ok: true;
  deviceId: string;
  oldDemoSchedulesPaused: number;
  message: string;
}

export function generateClientCommandId(prefix: 'app' | 'cfg' | 'ota' = 'app'): string {
  const ms = Date.now();
  let randNum = Math.floor(Math.random() * 1_000_000);
  if (typeof globalThis !== 'undefined' && globalThis.crypto?.getRandomValues) {
    const buf = new Uint32Array(1);
    globalThis.crypto.getRandomValues(buf);
    randNum = buf[0] % 1_000_000;
  }
  const rand = randNum.toString().padStart(6, '0');
  return `${prefix}-${ms}-${rand}`;
}

function parseCommandErrorField(rawError: unknown): string | null {
  if (typeof rawError === 'string' && rawError.trim()) {
    return rawError.trim();
  }
  if (typeof rawError === 'object' && rawError !== null) {
    const errObj = rawError as Record<string, unknown>;
    if (typeof errObj.message === 'string' && errObj.message.trim()) {
      return errObj.message.trim();
    }
    if (typeof errObj.type === 'string' && errObj.type.trim()) {
      return errObj.type.trim();
    }
  }
  return null;
}

/**
 * Solicita ao backend AWS (`SendCommand`) a geração criptográfica de um novo passe de
 * uso único (`AGRO-XXXX-XXXX`), gravado exclusivamente em `private/demo_auth` (F1.4).
 */
export async function generateDemoPassOnServer(params: {
  deviceId: string;
  durationMinutes: number;
  signal?: AbortSignal;
}): Promise<GenerateDemoPassResponse> {
  logWebDiagnostic('INFO', 'demo_pass.generate.intent', {
    device_id: params.deviceId,
    duration_minutes: Math.trunc(params.durationMinutes),
  });

  const raw = await awsAuthenticatedFetch<Record<string, unknown>>(
    EnvConfig.aws.commandEndpoint,
    {
      method: 'POST',
      signal: params.signal,
      body: {
        device_id: params.deviceId,
        action: 'generate_demo_pass',
        duration_minutes: Math.trunc(params.durationMinutes),
      },
    },
  );

  const plainCode = typeof raw.plain_code === 'string' ? raw.plain_code.trim() : '';
  const expiresEpoch = typeof raw.expires_epoch === 'number' ? raw.expires_epoch : 0;
  if (!plainCode || expiresEpoch <= 0) {
    throw new Error('Resposta incompleta do servidor ao gerar passe temporário.');
  }

  logWebDiagnostic('INFO', 'demo_pass.generate.success', {
    device_id: params.deviceId,
    token_hint: raw.token_hint ?? null,
    expires_epoch: expiresEpoch,
    old_demo_schedules_paused: raw.old_demo_schedules_paused ?? 0,
  });

  return {
    ok: true,
    deviceId: typeof raw.device_id === 'string' ? raw.device_id : params.deviceId,
    plainCode,
    tokenHint: typeof raw.token_hint === 'string' ? raw.token_hint : 'AGRO-****-****',
    tokenHashPrefix: typeof raw.token_hash_prefix === 'string' ? raw.token_hash_prefix : '',
    expiresEpoch,
    oldDemoSchedulesPaused:
      typeof raw.old_demo_schedules_paused === 'number' ? raw.old_demo_schedules_paused : 0,
    message:
      typeof raw.message === 'string'
        ? raw.message
        : 'Passe temporário gerado com sucesso no servidor.',
  };
}

/**
 * Solicita ao backend AWS (`SendCommand`) a revogação imediata do passe e sessão Demo
 * ativa em `private/demo_auth`, derrubando clientes conectados em tempo real (F1.4).
 */
export async function revokeDemoPassOnServer(params: {
  deviceId: string;
  signal?: AbortSignal;
}): Promise<RevokeDemoPassResponse> {
  logWebDiagnostic('INFO', 'demo_pass.revoke.intent', {
    device_id: params.deviceId,
  });

  const raw = await awsAuthenticatedFetch<Record<string, unknown>>(
    EnvConfig.aws.commandEndpoint,
    {
      method: 'POST',
      signal: params.signal,
      body: {
        device_id: params.deviceId,
        action: 'revoke_demo_pass',
      },
    },
  );

  logWebDiagnostic('INFO', 'demo_pass.revoke.success', {
    device_id: params.deviceId,
    old_demo_schedules_paused: raw.old_demo_schedules_paused ?? 0,
  });

  return {
    ok: true,
    deviceId: typeof raw.device_id === 'string' ? raw.device_id : params.deviceId,
    oldDemoSchedulesPaused:
      typeof raw.old_demo_schedules_paused === 'number' ? raw.old_demo_schedules_paused : 0,
    message:
      typeof raw.message === 'string'
        ? raw.message
        : 'Acesso de Usuário Teste revogado imediatamente no servidor.',
  };
}

export async function sendValveCommand(params: {
  deviceId: string;
  action: 'on' | 'off';
  durationSeconds: number;
  commandId?: string;
  signal?: AbortSignal;
}): Promise<SendCommandResponse> {
  const cmdId = params.commandId || generateClientCommandId('app');
  const effectiveDuration = params.action === 'on' ? params.durationSeconds : 0;

  logWebDiagnostic('INFO', 'command.send.valve_intent', {
    device_id: params.deviceId,
    command_id: cmdId,
    action: params.action,
    duration_s: effectiveDuration,
  });

  const raw = await awsAuthenticatedFetch<Record<string, unknown>>(
    EnvConfig.aws.commandEndpoint,
    {
      method: 'POST',
      signal: params.signal,
      body: {
        device_id: params.deviceId,
        action: params.action,
        duration: effectiveDuration,
        command_id: cmdId,
      },
    },
  );

  const resolvedCmdId =
    typeof raw.command_id === 'string' && raw.command_id ? raw.command_id : cmdId;

  logWebDiagnostic('INFO', 'command.send.valve_accepted_http', {
    device_id: params.deviceId,
    command_id: resolvedCmdId,
    action: params.action,
    duration_s: effectiveDuration,
    cancel_command_id: raw.cancel_command_id ?? null,
    expires_at: raw.expires_at,
  });

  return {
    ok: true,
    commandId: resolvedCmdId,
    message:
      typeof raw.message === 'string' ? raw.message : 'Comando enviado com sucesso.',
    expiresAt: typeof raw.expires_at === 'number' ? raw.expires_at : undefined,
  };
}

export async function sendHardwareConfigCommand(params: {
  deviceId: string;
  telemetryIntervalMs: number;
  soilRawDry: number;
  soilRawWet: number;
  commandId?: string;
  signal?: AbortSignal;
}): Promise<SendCommandResponse> {
  const cmdId = params.commandId || generateClientCommandId('cfg');

  logWebDiagnostic('INFO', 'command.send.config_intent', {
    device_id: params.deviceId,
    command_id: cmdId,
    telemetry_interval_ms: Math.trunc(params.telemetryIntervalMs),
    soil_raw_dry: Math.trunc(params.soilRawDry),
    soil_raw_wet: Math.trunc(params.soilRawWet),
  });

  const raw = await awsAuthenticatedFetch<Record<string, unknown>>(
    EnvConfig.aws.commandEndpoint,
    {
      method: 'POST',
      signal: params.signal,
      body: {
        device_id: params.deviceId,
        action: 'config',
        duration: 0,
        command_id: cmdId,
        telemetry_interval_ms: Math.trunc(params.telemetryIntervalMs),
        soil_raw_dry: Math.trunc(params.soilRawDry),
        soil_raw_wet: Math.trunc(params.soilRawWet),
      },
    },
  );

  return {
    ok: true,
    commandId: typeof raw.command_id === 'string' && raw.command_id ? raw.command_id : cmdId,
    message:
      typeof raw.message === 'string'
        ? raw.message
        : 'Calibração NVS enviada para a estação.',
  };
}

/** v5.41.0: modos do display aceitos pela SendCommand v5.38.0 / firmware 5.27.0. */
export type DisplayModeCommand = 'on' | 'off' | 'default_on' | 'default_off';

/** v5.41.0: corpo do pedido (puro, testável). `display_minutes` só vai com `on`. */
export function buildLocalControlsConfigBody(params: {
  deviceId: string;
  commandId: string;
  displayMode?: DisplayModeCommand;
  displayMinutes?: number;
  btnIrrigMin?: number;
}): Record<string, unknown> {
  const body: Record<string, unknown> = {
    device_id: params.deviceId,
    action: 'config',
    duration: 0,
    command_id: params.commandId,
  };
  if (params.displayMode) {
    body.display_mode = params.displayMode;
    if (params.displayMode === 'on') body.display_minutes = Math.trunc(params.displayMinutes ?? 5);
  }
  if (typeof params.btnIrrigMin === 'number') body.btn_irrig_min = Math.trunc(params.btnIrrigMin);
  return body;
}

/**
 * v5.41.0: display e botão de irrigação da estação (`action: "config"`, só o titular).
 * Display e botão podem ir juntos; nunca junto com intervalo/calibração (o servidor recusa).
 */
export async function sendLocalControlsConfigCommand(params: {
  deviceId: string;
  displayMode?: DisplayModeCommand;
  displayMinutes?: number;
  btnIrrigMin?: number;
  commandId?: string;
  signal?: AbortSignal;
}): Promise<SendCommandResponse> {
  const cmdId = params.commandId || generateClientCommandId('cfg');
  const body = buildLocalControlsConfigBody({ ...params, commandId: cmdId });

  logWebDiagnostic('INFO', 'command.send.local_config_intent', {
    device_id: params.deviceId,
    command_id: cmdId,
    display_mode: params.displayMode ?? null,
    display_minutes: body.display_minutes ?? null,
    btn_irrig_min: body.btn_irrig_min ?? null,
  });

  const raw = await awsAuthenticatedFetch<Record<string, unknown>>(EnvConfig.aws.commandEndpoint, {
    method: 'POST',
    signal: params.signal,
    body,
  });

  return {
    ok: true,
    commandId: typeof raw.command_id === 'string' && raw.command_id ? raw.command_id : cmdId,
    message: typeof raw.message === 'string' ? raw.message : 'Ajuste enviado para a estação.',
  };
}

export async function sendOtaUpdateCommand(params: {
  deviceId: string;
  targetVersion: string;
  sha256?: string | null;
  commandId?: string;
  signal?: AbortSignal;
}): Promise<SendCommandResponse> {
  const cmdId = params.commandId || generateClientCommandId('ota');
  const cleanVer = params.targetVersion.trim().replace(/^[vV]/, '');

  logWebDiagnostic('INFO', 'command.send.ota_intent', {
    device_id: params.deviceId,
    command_id: cmdId,
    target_version: cleanVer,
    sha256: params.sha256 ?? null,
  });

  const payload: Record<string, unknown> = {
    device_id: params.deviceId,
    action: 'ota',
    version: cleanVer,
    duration: 0,
    command_id: cmdId,
  };

  if (params.sha256 && params.sha256.trim()) {
    payload.sha256 = params.sha256.trim();
  }

  const raw = await awsAuthenticatedFetch<Record<string, unknown>>(
    EnvConfig.aws.commandEndpoint,
    {
      method: 'POST',
      signal: params.signal,
      body: payload,
    },
  );

  return {
    ok: true,
    commandId: typeof raw.command_id === 'string' && raw.command_id ? raw.command_id : cmdId,
    message:
      typeof raw.message === 'string'
        ? raw.message
        : 'Solicitação de atualização OTA enviada.',
    version: typeof raw.version === 'string' ? raw.version : cleanVer,
    sha256: typeof raw.sha256 === 'string' ? raw.sha256 : undefined,
    fileSize: typeof raw.file_size === 'number' ? raw.file_size : undefined,
  };
}

/**
 * v5.55.0: consulta direta ao servidor enquanto espera o ACK. Se a conexão em tempo real do
 * Firestore "congelar" (comum no celular depois de a tela apagar ou de trocar de rede), só
 * chegam fotos do CACHE, que nunca valem como confirmação; o site esperava 20 s e mostrava
 * "não confirmado" mesmo com o ACK já gravado no servidor (01/12, 06:19–06:25Z). Agora, a
 * partir de 5 s, o site também lê o documento DIRETO DO SERVIDOR a cada 4 s até o prazo.
 * A leitura do servidor passa pelas MESMAS regras do ouvinte (nada de cache).
 */
export const ACK_SERVER_CHECK_FIRST_MS = 5_000;
export const ACK_SERVER_CHECK_EVERY_MS = 4_000;
/** v5.56.2: confirmação pela leitura da estação na API da AWS (independe do Firestore). */
export const ACK_TELEMETRY_FIRST_MS = 3_000;
export const ACK_TELEMETRY_EVERY_MS = 2_500;
/**
 * web 5.81.2 (WEB-LATE-ACK-01): depois do prazo de 20 s sem resposta, o site continua escutando
 * o MESMO comando por até 65 min. Desde a fw 5.33.0 (CMD-OFF-LOST-01, sessão MQTT persistente) a
 * AWS guarda por até 1 h o comando que chegou com a estação fora e entrega quando ela volta; a
 * confirmação real chega atrasada (TB-38 de 12/12: 61 s depois do clique) e a tela ficava em
 * "Estado não confirmado" até o titular clicar de novo. Só o documento do comando confirmado
 * pelo servidor resolve (nada de cache nem de leitura da AWS); consulta direta a cada 30 s.
 */
export const LATE_ACK_WATCH_MS = 65 * 60_000;
export const LATE_ACK_SERVER_CHECK_MS = 30_000;

export interface ValveReadingLike {
  valveState: number | null;
  seq: number | null;
  deviceTs: number | null;
}

/**
 * web 5.81.1 (WEB-ACK-FALSO-01): folga para a diferença entre o relógio do navegador e o da
 * estação (NTP). Leitura com horário da placa anterior a (início da espera − folga) é velha.
 */
export const ACK_TELEMETRY_CLOCK_SKEW_S = 5;

/**
 * A leitura da estação confirma o comando? Regras (web 5.81.1, WEB-ACK-FALSO-01):
 * - só ON/OFF; a válvula lida precisa ser a esperada (on=1, off=0);
 * - a leitura precisa ser NOVA: `seq` MAIOR que o da linha de base (não basta ser diferente);
 * - e precisa ter sido TIRADA DEPOIS do comando: horário da placa >= `notBeforeEpochS`.
 *
 * Incidente de 12/12/2026 02:57Z: com a fila do cartão sendo enviada, a leitura "mais nova" da
 * AWS era de 9 h antes (seq 256841, válvula 0). A regra antiga ("já estava no estado pedido no
 * início") confirmou a PARADA com essa leitura velha, com a estação sem internet e a válvula
 * ABERTA. "Já estava desligada" agora só vale pelo ACK real da estação (`already_off`).
 */
export function telemetryConfirms(
  expectedAction: AckWaitParams['expectedAction'],
  baseline: ValveReadingLike | null,
  current: ValveReadingLike | null,
  notBeforeEpochS: number | null = null,
): boolean {
  if (expectedAction !== 'on' && expectedAction !== 'off') return false;
  if (!current || current.valveState === null) return false;
  const want = expectedAction === 'on' ? 1 : 0;
  if (current.valveState !== want) return false;
  if (notBeforeEpochS === null || current.deviceTs === null || current.deviceTs < notBeforeEpochS) return false;
  if (current.seq === null) return false;
  if (baseline && baseline.seq !== null && current.seq <= baseline.seq) return false;
  return true;
}

/** Evento de confirmação montado a partir da leitura da estação. */
export function telemetryAckEvent(commandId: string, expectedAction: 'on' | 'off'): CommandAckEvent {
  return {
    commandId,
    status: expectedAction === 'on' ? 'started' : 'done',
    result: 'success',
    action: expectedAction,
    duration: null,
    reason: 'telemetry_confirmed',
    error: null,
    updatedAt: new Date(),
    evidence: 'station_telemetry',
    terminalEventId: null,
    ackProtocol: null,
    interruptedCommandId: null,
    resolvedBy: 'telemetry',
    confirmedByServer: true,
  };
}

export interface AckWaitParams {
  deviceId: string;
  commandId: string;
  targetStatuses: AckLifecycleStatus[];
  expectedAction?: 'on' | 'off' | 'config' | 'ota';
}

export type AckEvaluation =
  | { kind: 'ack'; event: CommandAckEvent }
  | { kind: 'wait' }
  | { kind: 'mismatch'; what: 'identity' | 'requested_action' };

/**
 * Regras de confirmação do documento do comando (puras; usadas pelo ouvinte e pela leitura
 * direta do servidor). Nunca recebe dado de cache: quem chama garante isso.
 */
export function evaluateCommandAck(
  data: Record<string, unknown>,
  params: AckWaitParams,
  resolvedBy: 'command_doc' | 'server_read' = 'command_doc',
): AckEvaluation {
  const rawStatus = String(data.last_status ?? data.status ?? 'unknown').trim().toLowerCase() as AckLifecycleStatus;
  if ((data.command_id != null && data.command_id !== params.commandId) ||
      (data.device_id != null && data.device_id !== params.deviceId)) {
    return { kind: 'mismatch', what: 'identity' };
  }
  if (params.expectedAction && data.requested_action != null && data.requested_action !== params.expectedAction) {
    return { kind: 'mismatch', what: 'requested_action' };
  }
  if (!params.targetStatuses.includes(rawStatus)) return { kind: 'wait' };
  if (params.expectedAction === 'off' && rawStatus === 'done' && data.action !== 'off') return { kind: 'wait' };
  if (params.expectedAction === 'on' && rawStatus === 'started' && data.action !== 'on') return { kind: 'wait' };
  const resolvedInterruptedId =
    typeof data.interrupted_cmd_id === 'string' && data.interrupted_cmd_id
      ? data.interrupted_cmd_id
      : typeof data.released_pending_command_id === 'string' && data.released_pending_command_id
        ? data.released_pending_command_id
        : null;
  return {
    kind: 'ack',
    event: {
      commandId: params.commandId, status: rawStatus,
      result: typeof data.result === 'string' ? data.result : null,
      action: typeof data.action === 'string' ? data.action : null,
      duration: typeof data.duration === 'number' && Number.isFinite(data.duration) ? data.duration : null,
      reason: typeof data.reason === 'string' ? data.reason : null,
      error: parseCommandErrorField(data.error),
      updatedAt: parseFirestoreDate(data.last_status_at ?? data.updated_at),
      evidence: typeof data.evidence === 'string' ? data.evidence : null,
      terminalEventId: typeof data.terminal_event_id === 'string' ? data.terminal_event_id : null,
      ackProtocol: typeof data.ack_protocol === 'number' ? data.ack_protocol : null,
      interruptedCommandId: resolvedInterruptedId,
      resolvedBy, confirmedByServer: true,
    },
  };
}

/** Wait only for the correlated command document confirmed by the Firestore server. */
export function waitForCommandAck(params: AckWaitParams & {
  timeoutMs?: number;
  signal?: AbortSignal;
  /** web 5.81.2: intervalo da consulta direta ao servidor (padrão 5 s e depois 4 s). */
  serverCheckFirstMs?: number;
  serverCheckEveryMs?: number;
  /** web 5.81.2: prefixo dos eventos do registro ('ack.late' na escuta depois do prazo). */
  logScope?: 'ack.wait' | 'ack.late';
  /** v5.56.2: lê a válvula pela API da AWS (reserva independente do Firestore). */
  readValve?: () => Promise<ValveReadingLike | null>;
}): Promise<CommandAckEvent> {
  const timeoutMs = params.timeoutMs ?? 20_000;
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) return Promise.reject(new Error('INVALID_ACK_TIMEOUT'));
  const waitStartPerf = performance.now();
  const scope = params.logScope ?? 'ack.wait';
  const serverFirstMs = params.serverCheckFirstMs ?? ACK_SERVER_CHECK_FIRST_MS;
  const serverEveryMs = params.serverCheckEveryMs ?? ACK_SERVER_CHECK_EVERY_MS;
  // web 5.81.1: a leitura da AWS só vale se a placa a tirou depois deste ponto (menos a folga do relógio).
  const telemetryNotBeforeS = Math.floor(Date.now() / 1000) - ACK_TELEMETRY_CLOCK_SKEW_S;
  const cmdRef = doc(firestoreDb, 'devices', params.deviceId, 'commands', params.commandId);

  logWebDiagnostic('DEBUG', `${scope}.start`, {
    device_id: params.deviceId, command_id: params.commandId,
    expected_action: params.expectedAction, target_statuses: params.targetStatuses,
    timeout_ms: timeoutMs, confirmation_policy: 'server_command_document',
    server_check_first_ms: serverFirstMs,
  });

  return new Promise<CommandAckEvent>((resolve, reject) => {
    let settled = false;
    let unsubscribeCmd: (() => void) | null = null;
    let timerId: ReturnType<typeof globalThis.setTimeout> | null = null;
    let serverTimerId: ReturnType<typeof globalThis.setTimeout> | null = null;
    let telemetryTimerId: ReturnType<typeof globalThis.setTimeout> | null = null;
    let telemetryReads = 0;
    let baseline: ValveReadingLike | null = null;
    let serverSnapshots = 0;
    let cacheSnapshots = 0;
    let serverReads = 0;
    let stallLogged = false;
    const elapsed = () => Math.round(performance.now() - waitStartPerf);
    const cleanup = () => {
      if (timerId !== null) { globalThis.clearTimeout(timerId); timerId = null; }
      if (serverTimerId !== null) { globalThis.clearTimeout(serverTimerId); serverTimerId = null; }
      if (telemetryTimerId !== null) { globalThis.clearTimeout(telemetryTimerId); telemetryTimerId = null; }
      params.signal?.removeEventListener('abort', onAbort);
      if (unsubscribeCmd) { const unsubscribe = unsubscribeCmd; unsubscribeCmd = null; unsubscribe(); }
    };
    const fail = (error: unknown) => {
      if (settled) return;
      settled = true; cleanup(); reject(error);
    };
    const succeed = (ackEvent: CommandAckEvent) => {
      if (settled) return;
      settled = true; cleanup();
      logWebDiagnostic('INFO', `${scope}.resolved`, {
        device_id: params.deviceId, command_id: params.commandId, resolved_by: ackEvent.resolvedBy,
        status: ackEvent.status, result: ackEvent.result, reason: ackEvent.reason,
        interrupted_cmd_id: ackEvent.interruptedCommandId,
        evidence: ackEvent.evidence, terminal_event_id: ackEvent.terminalEventId,
        confirmed_by_server: true, elapsed_ms: elapsed(),
        listener_server_snapshots: serverSnapshots, listener_cache_snapshots: cacheSnapshots, server_reads: serverReads,
        telemetry_reads: telemetryReads,
      });
      resolve(ackEvent);
    };
    const handle = (data: Record<string, unknown>, by: 'command_doc' | 'server_read') => {
      const ev = evaluateCommandAck(data, params, by);
      if (ev.kind === 'mismatch') {
        logWebDiagnostic('ERROR', ev.what === 'identity' ? 'ack.snapshot.identity_mismatch' : 'ack.snapshot.requested_action_mismatch', {
          device_id: params.deviceId, command_id: params.commandId, source: by,
        });
        return;
      }
      if (ev.kind === 'ack') succeed(ev.event);
    };
    const onAbort = () => {
      logWebDiagnostic(scope === 'ack.late' ? 'DEBUG' : 'WARN', `${scope}.aborted`, {
        device_id: params.deviceId, command_id: params.commandId, elapsed_ms: elapsed(),
      });
      fail(new DOMException('Espera de ACK cancelada; isso não cancela um comando já enviado.', 'AbortError'));
    };
    if (params.signal?.aborted) { onAbort(); return; }
    params.signal?.addEventListener('abort', onAbort, { once: true });
    if (params.signal?.aborted) { onAbort(); return; }
    timerId = globalThis.setTimeout(() => {
      logWebDiagnostic('WARN', `${scope}.timeout`, {
        device_id: params.deviceId, command_id: params.commandId,
        expected_action: params.expectedAction, outcome: 'unconfirmed', elapsed_ms: elapsed(),
        listener_server_snapshots: serverSnapshots, listener_cache_snapshots: cacheSnapshots, server_reads: serverReads,
        telemetry_reads: telemetryReads,
      });
      fail(new Error('TIMEOUT_ACK'));
    }, timeoutMs);

    const checkServer = () => {
      serverTimerId = null;
      if (settled) return;
      if (!stallLogged && serverSnapshots === 0) {
        stallLogged = true;
        logWebDiagnostic('WARN', 'ack.listen.no_server_snapshot', {
          device_id: params.deviceId, command_id: params.commandId,
          cache_snapshots: cacheSnapshots, elapsed_ms: elapsed(),
          note: 'conexão em tempo real sem dados do servidor; consultando o servidor diretamente',
        });
      }
      serverReads += 1;
      getDocFromServer(cmdRef)
        .then((snap) => {
          if (settled) return;
          logWebDiagnostic('DEBUG', 'ack.server_read', {
            device_id: params.deviceId, command_id: params.commandId, exists: snap.exists(),
            status: snap.exists() ? String(snap.data()?.last_status ?? snap.data()?.status ?? 'unknown') : null,
            read_no: serverReads, elapsed_ms: elapsed(),
          });
          if (snap.exists()) handle(snap.data() ?? {}, 'server_read');
        })
        .catch((error: unknown) => {
          logWebDiagnostic('WARN', 'ack.server_read.error', {
            device_id: params.deviceId, command_id: params.commandId, read_no: serverReads,
            error_message: String((error as Error)?.message || error).slice(0, 120),
          });
        })
        .finally(() => {
          if (!settled) serverTimerId = globalThis.setTimeout(checkServer, serverEveryMs);
        });
    };
    serverTimerId = globalThis.setTimeout(checkServer, Math.min(serverFirstMs, timeoutMs));

    // v5.56.2: reserva pela leitura da estação na API da AWS (outra porta, outro servidor).
    const readValve = params.readValve;
    const action = params.expectedAction;
    if (readValve && (action === 'on' || action === 'off')) {
      // A linha de base precisa terminar ANTES de qualquer comparação (rede lenta não pode
      // transformar "base ainda desconhecida" em confirmação). Se falhar, a primeira leitura
      // boa vira a base (e não confirma sozinha: precisa de uma leitura seguinte, nova e pós-comando).
      let baselineFailed = false;
      const baselineDone = readValve()
        .then((r) => { baseline = r; })
        .catch(() => { baselineFailed = true; });
      const checkTelemetry = () => {
        telemetryTimerId = null;
        if (settled) return;
        telemetryReads += 1;
        baselineDone
          .then(() => readValve())
          .then((r) => {
            if (baselineFailed && r) { baseline = r; baselineFailed = false; }
            if (settled) return;
            logWebDiagnostic('DEBUG', 'ack.telemetry_read', {
              device_id: params.deviceId, command_id: params.commandId, read_no: telemetryReads,
              valve_state: r?.valveState ?? null, telemetry_seq: r?.seq ?? null, device_ts: r?.deviceTs ?? null,
              not_before_s: telemetryNotBeforeS,
              baseline_valve_state: baseline?.valveState ?? null, baseline_seq: baseline?.seq ?? null, elapsed_ms: elapsed(),
            });
            if (telemetryConfirms(action, baseline, r, telemetryNotBeforeS)) {
              logWebDiagnostic('WARN', 'ack.confirmed_by_telemetry', {
                device_id: params.deviceId, command_id: params.commandId, expected_action: action,
                listener_server_snapshots: serverSnapshots, listener_cache_snapshots: cacheSnapshots, elapsed_ms: elapsed(),
                note: 'confirmado pela leitura da estação (API da AWS); o tempo real do Firestore não entregou a tempo',
              });
              succeed(telemetryAckEvent(params.commandId, action));
            }
          })
          .catch((error: unknown) => {
            logWebDiagnostic('DEBUG', 'ack.telemetry_read.error', {
              device_id: params.deviceId, command_id: params.commandId, read_no: telemetryReads,
              error_message: String((error as Error)?.message || error).slice(0, 120),
            });
          })
          .finally(() => {
            if (!settled) telemetryTimerId = globalThis.setTimeout(checkTelemetry, ACK_TELEMETRY_EVERY_MS);
          });
      };
      telemetryTimerId = globalThis.setTimeout(checkTelemetry, Math.min(ACK_TELEMETRY_FIRST_MS, timeoutMs));
    }

    try {
      unsubscribeCmd = onSnapshot(
        cmdRef,
        { includeMetadataChanges: true },
        (snap) => {
          if (settled || !snap.exists()) return;
          const data = snap.data() ?? {};
          logWebDiagnostic('DEBUG', 'ack.snapshot.command_doc', {
            device_id: params.deviceId, command_id: params.commandId,
            status: String(data.last_status ?? data.status ?? 'unknown'), result: data.result ?? null, reason: data.reason ?? null,
            terminal_event_id: data.terminal_event_id ?? null, evidence: data.evidence ?? null,
            from_cache: snap.metadata.fromCache, has_pending_writes: snap.metadata.hasPendingWrites,
            elapsed_ms: elapsed(),
          });
          if (snap.metadata.fromCache || snap.metadata.hasPendingWrites) { cacheSnapshots += 1; return; }
          serverSnapshots += 1;
          handle(data, 'command_doc');
        },
        (error) => {
          if (settled) return;
          logWebDiagnostic('ERROR', 'ack.snapshot.error', {
            device_id: params.deviceId, command_id: params.commandId, outcome: 'unconfirmed',
            error_message: error?.message || String(error),
          });
          // Sem permissão: falha na hora (passe revogado, sessão encerrada).
          const code = String((error as { code?: string })?.code ?? '');
          if (code === 'permission-denied' || code === 'unauthenticated') { fail(error); return; }
          // v5.55.0: outros erros do ouvinte (rede): a consulta direta ao servidor continua até o prazo
          if (unsubscribeCmd) { const u = unsubscribeCmd; unsubscribeCmd = null; u(); }
        },
      );
      if (settled && unsubscribeCmd) { unsubscribeCmd(); unsubscribeCmd = null; }
    } catch (error) { fail(error); }
  });
}