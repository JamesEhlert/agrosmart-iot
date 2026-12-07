/**
 * =====================================================================================
 * ARQUIVO: src/features/firmware-update/model/otaDiagnostics.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-07T22:30:00Z (UTC)
 * VERSÃO: v5.63.0 (WEB-52)
 * PROPÓSITO: Decide quando o andamento do OTA entra no log de diagnóstico exportável.
 *            Em 07/12 o log registrou os dois pedidos de OTA, mas nada do que aconteceu
 *            depois (falha por prazo, retomada, versão nova). O documento da estação muda
 *            a cada presença; aqui só contam os campos do OTA e a versão instalada, então
 *            cada mudança real gera UMA linha e o resto não polui o log.
 * =====================================================================================
 */

import type { DeviceModel } from '../../devices/model/device.types';

export type OtaDiagLevel = 'INFO' | 'WARN';

export interface OtaDiagEvent {
  level: OtaDiagLevel;
  eventName: 'ota.status.snapshot' | 'ota.status.changed';
  fields: Record<string, unknown>;
}

const FAIL_RE = /(fail|error|rollback|rolled_back|timeout|not_delivered|aborted|rejected)/i;

function isoOrNull(d: Date | null | undefined): string | null {
  return d instanceof Date && !Number.isNaN(d.getTime()) ? d.toISOString() : null;
}

/** Campos do OTA que importam (a ordem define a chave de comparação). */
export function otaDiagnosticFields(d: DeviceModel): Record<string, unknown> {
  const o = d.otaStatus;
  return {
    device_id: d.id,
    ota_status: o.status,
    in_progress: o.inProgress,
    awaiting_reboot: o.awaitingReboot,
    target_version: o.targetVersion,
    previous_version: o.previousVersion,
    verified_fw: o.verifiedFw,
    reason: o.reason,
    error: o.error,
    command_id: o.lastCommandId,
    current_fw: d.currentFw,
    current_partition: d.currentPartition,
    ota_updated_at: isoOrNull(o.updatedAt),
  };
}

function levelOf(fields: Record<string, unknown>): OtaDiagLevel {
  const txt = [fields.ota_status, fields.reason, fields.error].filter((v) => typeof v === 'string').join(' ');
  return FAIL_RE.test(txt) ? 'WARN' : 'INFO';
}

/**
 * Acompanha um aparelho: a 1ª leitura vira `ota.status.snapshot`; depois, só mudanças nos
 * campos do OTA ou na versão instalada viram `ota.status.changed` (com os campos anteriores
 * que mudaram em `changed`). Trocar de aparelho recomeça do snapshot.
 */
export function createOtaDiagnosticsTracker() {
  let lastDevice: string | null = null;
  let last: Record<string, unknown> | null = null;
  let lastKey = '';
  return {
    observe(d: DeviceModel | null): OtaDiagEvent | null {
      if (!d) return null;
      const fields = otaDiagnosticFields(d);
      const key = JSON.stringify(fields);
      if (d.id !== lastDevice || last === null) {
        lastDevice = d.id;
        last = fields;
        lastKey = key;
        return { level: levelOf(fields), eventName: 'ota.status.snapshot', fields };
      }
      if (key === lastKey) return null;
      const changed = Object.keys(fields).filter((k) => fields[k] !== last![k]);
      const prev = last;
      last = fields;
      lastKey = key;
      const before: Record<string, unknown> = {};
      for (const k of changed) before[k] = prev[k];
      return { level: levelOf(fields), eventName: 'ota.status.changed', fields: { ...fields, changed, before } };
    },
  };
}
