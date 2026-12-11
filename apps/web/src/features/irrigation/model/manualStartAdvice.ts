/**
 * =====================================================================================
 * ARQUIVO: src/features/irrigation/model/manualStartAdvice.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.70.0 (WEB-VALVE-01)
 * PROPÓSITO: Regra pura (sem React) que decide se o botão "Iniciar irrigação" deve perguntar
 *            antes de regar à mão.
 *
 *   A agenda automática é pulada pela nuvem quando chove ou quando o solo já está na meta
 *   ("Ignorado: Solo já húmido em 86% (Meta: 52%)"). O comando manual é a decisão da pessoa
 *   e continua permitido; o site só confirma nos mesmos dois casos, para ninguém encharcar
 *   a planta por engano. Pedido do titular em 11/12/2026.
 *
 *   É só interface. Quem autoriza o comando continua sendo o servidor (SendCommand), e a
 *   estação continua fechando a válvula sozinha na chuva. Parar a irrigação nunca pergunta.
 *
 *   Sem leitura confiável (sensor em falha ou pacote antigo) não há pergunta sobre o solo:
 *   o site não afirma o que não sabe.
 * =====================================================================================
 */
import { isReadingFresh } from '../../telemetry/model/soilReading';

export type ManualStartReason = 'wet_soil' | 'rain';

export interface ManualStartContext {
  /** Umidade do solo do último pacote, em % (null sem pacote). */
  soilMoisture: number | null;
  /** A estação marcou falha no sensor de solo. */
  soilFault: boolean;
  /** O sensor de chuva da estação está detectando chuva. */
  rainDetected: boolean;
  /** Horário do último pacote (ms desde 1970); null sem pacote. */
  readingMs: number | null;
  /** Agora (ms desde 1970). */
  nowMs: number;
  /** Intervalo de coleta da estação em ms; null usa 30 s. */
  intervalMs: number | null;
  /** Meta de umidade configurada (0 a 100). */
  targetMoisture: number;
}

export interface ManualStartAdvice {
  reasons: ManualStartReason[];
  title: string;
  message: string;
  confirmLabel: string;
  cancelLabel: string;
  /** Valores arredondados que aparecem no texto (null quando o motivo não é o solo). */
  soilPct: number | null;
  targetPct: number | null;
}

/**
 * Devolve o texto da confirmação, ou null quando a rega manual deve começar sem pergunta.
 * A comparação com a meta é a mesma da agenda (`umidade >= meta`).
 */
export function manualStartAdvice(ctx: ManualStartContext): ManualStartAdvice | null {
  if (ctx.readingMs === null) return null;
  if (!isReadingFresh(ctx.readingMs, ctx.nowMs, ctx.intervalMs ?? 30_000)) return null;

  const soilKnown =
    !ctx.soilFault &&
    ctx.soilMoisture !== null &&
    Number.isFinite(ctx.soilMoisture) &&
    Number.isFinite(ctx.targetMoisture);
  const wetSoil = soilKnown && (ctx.soilMoisture as number) >= ctx.targetMoisture;
  const rain = ctx.rainDetected === true;
  if (!wetSoil && !rain) return null;

  const soilPct = wetSoil ? Math.round(ctx.soilMoisture as number) : null;
  const targetPct = wetSoil ? Math.round(ctx.targetMoisture) : null;
  const soilText = `o solo já está em ${soilPct}% (meta ${targetPct}%)`;

  const reasons: ManualStartReason[] = [];
  if (wetSoil) reasons.push('wet_soil');
  if (rain) reasons.push('rain');

  let title: string;
  let message: string;
  if (wetSoil && rain) {
    title = 'Está chovendo e o solo já está úmido';
    message = `A estação está detectando chuva e ${soilText}. Uma agenda automática seria pulada agora. Quer regar mesmo assim?`;
  } else if (rain) {
    title = 'Está chovendo na estação';
    message =
      'A estação está detectando chuva. Uma agenda automática seria pulada agora, e a válvula pode fechar sozinha durante a rega. Quer regar mesmo assim?';
  } else {
    title = 'O solo já está úmido';
    message = `Pela última leitura, ${soilText}. Uma agenda automática seria pulada agora. Quer regar mesmo assim?`;
  }

  return {
    reasons,
    title,
    message,
    confirmLabel: 'Regar mesmo assim',
    cancelLabel: 'Não regar',
    soilPct,
    targetPct,
  };
}
