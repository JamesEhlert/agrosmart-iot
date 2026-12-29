/**
 * =====================================================================================
 * ARQUIVO: src/features/water/api/waterRepository.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * DATA DE ATUALIZAÇÃO: 2026-12-17T23:40:00Z (UTC)
 * VERSÃO: v5.85.0 (WEB-WATER-01)
 * PROPÓSITO: Leitura do total diário de água (`devices/{id}/water_daily/{AAAA-MM-DD}`), gravado só
 *            pela nuvem (AckToFirestore 5.36.0+ e agendador 5.33.0+). Uma consulta por intervalo de
 *            dias pelo ID do documento: no máximo 30 leituras, sem índice novo. Regras v5.37.0:
 *            titular e convidado com sessão ativa leem; ninguém grava pelo site.
 * =====================================================================================
 */

import { collection, documentId, getDocs, limit, query, where } from 'firebase/firestore';
import { firestoreDb } from '../../../shared/config/firestore';
import { fetchActivityLogsPage } from '../../events/api/eventRepository';
import { parseWaterDay, WATER_DAYS_WINDOW, type WaterDay, type WaterUsage } from '../model/water';

export async function fetchWaterDays(deviceId: string, fromDay: string, toDay: string): Promise<WaterDay[]> {
  const snap = await getDocs(
    query(
      collection(firestoreDb, 'devices', deviceId, 'water_daily'),
      where(documentId(), '>=', fromDay),
      where(documentId(), '<=', toDay),
      limit(WATER_DAYS_WINDOW + 1),
    ),
  );
  const out: WaterDay[] = [];
  for (const d of snap.docs) {
    const day = parseWaterDay(d.id, d.data());
    if (day) out.push(day);
  }
  return out;
}

/** Quantos registros recentes do histórico olhar para achar a última rega com litros. */
export const WATER_RECENT_LOGS = 25;

/**
 * Última rega com o bloco `water` entre os registros mais recentes do histórico (a mesma consulta da
 * tela de histórico, 25 leituras). Serve ao "Última rega" do card e, para o convidado (que não lê o
 * documento da estação), à explicação da vazão.
 */
export async function fetchLastWaterUsage(
  deviceId: string,
): Promise<{ usage: WaterUsage; at: Date | null } | null> {
  const page = await fetchActivityLogsPage({ deviceId, pageSize: WATER_RECENT_LOGS });
  for (const log of page.logs) {
    if (log.water && log.water.durationSource !== 'not_opened') {
      return { usage: log.water, at: log.deviceEventAt ?? log.timestamp };
    }
  }
  return null;
}
