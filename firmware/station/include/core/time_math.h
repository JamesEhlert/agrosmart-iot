#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/time_math.h
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-12 UTC (v5.33.0 FW-WRAP-01: elapsedAtLeast para intervalos "desde X")
 * REVISÃO ANTERIOR: 2026-12-08 UTC (v5.30.5: backoffOnFailQuiet)
 * REVISÃO ANTERIOR: 2026-11-14 UTC
 * PROPÓSITO: Funções puras de tempo (comparação anti-rollover de millis(), validação
 *            de epoch Unix, teto de segurança da válvula e Backoff com Jitter).
 * ===================================================================================
 */
#include <stdint.h>
#include "config/app_config.h"
#include "config/system_types.h"

/**
 * Comparação temporal imune ao estouro de 32 bits do `millis()` (a cada ~49,7 dias).
 */
inline bool timeReached(uint32_t now, uint32_t deadline) {
  return static_cast<int32_t>(now - deadline) >= 0;
}

/**
 * v5.33.0 (FW-WRAP-01): "já se passaram `periodMs` desde `sinceMs`?" com subtração SEM sinal.
 * Use no lugar de `timeReached(now, since + period)` quando `since` pode ficar parado por muito tempo
 * (ex.: "última vez que o cartão foi remontado"). Com sinal, uma referência com mais de 24,8 dias
 * parecia estar no futuro e o intervalo só "vencia" depois de mais 24,8 dias. Sem sinal a resposta é
 * certa para qualquer idade até 49,7 dias; depois disso, no pior caso, atrasa um período.
 * `timeReached` continua certo para prazos curtos e sempre renovados (válvula, OTA, backoff).
 */
inline bool elapsedAtLeast(uint32_t nowMs, uint32_t sinceMs, uint32_t periodMs) {
  return static_cast<uint32_t>(nowMs - sinceMs) >= periodMs;
}

/**
 * v5.33.0 (FW-WRAP-01): prazo agendado (`deadline = agora + período`) que pode ficar sem ser renovado
 * por semanas (ex.: limpeza do cartão enquanto o cartão está fora). Vence quando chega OU quando está
 * mais à frente do que qualquer agendamento legítimo (`maxAheadMs`), o que só acontece com um prazo
 * velho que "deu a volta". Com `timeReached` puro, um prazo vencido há mais de 24,8 dias parecia futuro.
 */
inline bool deadlineDue(uint32_t nowMs, uint32_t deadlineMs, uint32_t maxAheadMs) {
  return timeReached(nowMs, deadlineMs) || static_cast<uint32_t>(deadlineMs - nowMs) > maxAheadMs;
}

/**
 * Verifica se um timestamp Unix está na janela de sanidade [2020-01-01 .. 2038-01-01).
 */
inline bool isValidEpoch(uint32_t ts) {
  return (ts >= EPOCH_2020_01_01 && ts < EPOCH_MAX_SANE);
}

/**
 * Limita a duração de abertura da válvula ao teto físico de segurança (MAX_VALVE_DURATION_S = 900s).
 */
inline uint32_t clampValveDurationS(int32_t requestedS) {
  if (requestedS <= 0) return 0;
  if (static_cast<uint32_t>(requestedS) > MAX_VALVE_DURATION_S) return MAX_VALVE_DURATION_S;
  return static_cast<uint32_t>(requestedS);
}

uint32_t jitter(uint32_t baseMs);
uint32_t backoffDelay(uint32_t baseMs, uint32_t maxMs, uint32_t attempt);
bool backoffCanTry(const BackoffState& b);
void backoffOnFail(BackoffState& b, uint32_t baseMs, uint32_t maxMs);
uint32_t backoffOnFailQuiet(BackoffState& b, uint32_t baseMs, uint32_t maxMs);  // v5.30.5: sem log; devolve a espera
void backoffReset(BackoffState& b);