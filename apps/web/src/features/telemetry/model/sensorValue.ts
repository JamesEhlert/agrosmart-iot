/**
 * ARQUIVO: src/features/telemetry/model/sensorValue.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.87.0 (WEB-NULL-ZERO-01, auditoria do front de 21/12/2026)
 * PROPÓSITO: Um lugar só para escrever o valor de um sensor na tela e no CSV.
 *
 * Regra: valor ausente (`null`) nunca vira número. Na tela aparece "Sem leitura" (ou um traço nas
 * listas compactas); no CSV a célula fica vazia. Antes da 5.87.0 o campo ausente virava 0 e a tela
 * mostrava "0 %" como se a estação tivesse medido zero.
 */

/** Texto dos cards e das tabelas quando o sensor não mandou valor (substitui o antigo "ERRO I2C"). */
export const NO_READING = 'Sem leitura';
/** Versão curta, para listas compactas no celular. */
export const NO_READING_SHORT = '—';

export function hasReading(value: number | null | undefined): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

/** Ex.: `formatReading(26.44, 1, '°C')` = "26.4°C"; `formatReading(null, 1, '°C')` = "Sem leitura". */
export function formatReading(
  value: number | null | undefined,
  digits: number,
  unit = '',
  missing: string = NO_READING,
): string {
  return hasReading(value) ? `${value.toFixed(digits)}${unit}` : missing;
}

/** Número para o CSV: vazio quando não há leitura (nunca "0"). */
export function readingForCsv(value: number | null | undefined, digits: number): string {
  return hasReading(value) ? value.toFixed(digits) : '';
}
