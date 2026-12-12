#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/wake_gate.h
 * REVISÃO: 2026-12-08 UTC (v5.30.6, FW-TEL-2)
 * PROPÓSITO: Regra pura (sem Arduino, testada no PC) para agrupar as coletas imediatas
 *            pedidas por mudanças de configuração (display, botões, intervalo).
 *
 *   O que se viu em 08/12 02:30:50–02:32:14Z: 14 trocas do display pelo site = 14 coletas
 *   imediatas (seq 246297–246310) em ~90 s; a janela de 16 envios sem confirmação lotou e o
 *   envio parou 15 s ("16 marcas aguardando confirmação"). Nada se perdeu, mas cada coleta vira
 *   um item no DynamoDB.
 *
 *   wakegate::decide — no máximo 1 coleta por configuração a cada `gapMs`: a 1ª mudança coleta na
 *   hora; uma mudança dentro do intervalo marca UMA coleta adiada para (última + gapMs), que passa a
 *   contar como a "última". Se já houver qualquer coleta adiada marcada (a desta regra ou a de 2 s
 *   depois da válvula), ela já vai mostrar o estado novo e nada é marcado. O ACK do comando
 *   continua saindo na hora.
 *
 *   Tempos em ms de uptime (estouro do millis tratado por subtração). 0 = "sem coleta adiada".
 * ===================================================================================
 */
#include <stdint.h>

namespace wakegate {

struct State {
  bool hasLast = false;
  uint32_t lastMs = 0;  // última coleta pedida por configuração (imediata ou adiada; pode estar no futuro)
};

struct Decision {
  bool immediate = false;     // pedir coleta agora
  uint32_t deferAtMs = 0;     // != 0: marcar coleta adiada para este instante
};

// `pendingDeferAtMs` = coleta adiada já marcada e ainda não feita (0 = nenhuma).
inline Decision decide(State& s, uint32_t nowMs, uint32_t gapMs, uint32_t pendingDeferAtMs) {
  Decision d;
  if (pendingDeferAtMs != 0) return d;  // a coleta já marcada acontece depois desta mudança
  // v5.33.0 (FW-WRAP-01): `lastMs` legítimo fica no máximo `gapMs` no futuro; mais que isso é uma
  // referência velha (> 24,8 dias) que "deu a volta" e conta como intervalo vencido.
  const bool stale = static_cast<uint32_t>(s.lastMs - nowMs) > gapMs &&
                     static_cast<int32_t>(nowMs - s.lastMs) < 0;
  if (!s.hasLast || stale || static_cast<int32_t>(nowMs - s.lastMs) >= static_cast<int32_t>(gapMs)) {
    s.hasLast = true;
    s.lastMs = nowMs;
    d.immediate = true;
    return d;
  }
  uint32_t target = s.lastMs + gapMs;
  if (target == 0) target = 1;  // 0 é reservado para "nenhuma"
  s.lastMs = target;
  d.deferAtMs = target;
  return d;
}

}  // namespace wakegate
