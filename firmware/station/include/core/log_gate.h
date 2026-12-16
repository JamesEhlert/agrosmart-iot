#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/log_gate.h
 * REVISÃO: 2026-12-16 UTC (v5.34.1, FW-LOG-FLUSH-01: flushEndIsInfo)
 * REVISÃO ANTERIOR: 2026-12-08 UTC (v5.30.5, FW-LOG-3)
 * PROPÓSITO: Regras puras (sem Arduino, testadas no PC) para o log de quedas longas de rede.
 *
 *   O que se viu em 08/12 01:09–01:22Z (roteador desligado ~12 min, 5.30.4): 24 linhas
 *   "[NET] Reiniciando rádio Wi-Fi STA", 24 "[BACKOFF] próxima tentativa" e 24 "[NET][SUPERVISOR]
 *   Sem sessão MQTT há Ns" — a maior parte dos 106 WRN da bancada, sem informação nova.
 *
 *   loggate::Gate — os N primeiros eventos de uma queda são logados um a um (o início é o que
 *   mais ajuda a diagnosticar); depois, no máximo 1 linha-resumo a cada `everyMs`, dizendo
 *   quantos eventos ficaram sem linha. A ação (reiniciar o rádio, tentar de novo) continua
 *   acontecendo igual: só o log é resumido. `reset()` devolve o total da queda (para a linha de
 *   "Wi-Fi conectado ... após N reinícios").
 *
 *   loggate::supervisorEveryMs — aviso "sem MQTT" a cada 30 s nos 2 primeiros minutos da queda
 *   e depois a cada 5 min.
 *
 *   Tempos em ms de uptime (uint32 com estouro do millis tratado por subtração).
 * ===================================================================================
 */
#include <stdint.h>

namespace loggate {

struct Gate {
  uint32_t total = 0;       // eventos desde o último reset (a queda inteira)
  uint32_t suppressed = 0;  // eventos sem linha desde a última linha
  uint32_t lastLogMs = 0;
};

// Registra um evento. Devolve true se este evento deve gerar linha de log; nesse caso
// `omittedOut` = quantos eventos anteriores ficaram sem linha (0 na fase "um a um").
inline bool hit(Gate& g, uint32_t nowMs, uint32_t burst, uint32_t everyMs, uint32_t& omittedOut) {
  omittedOut = 0;
  g.total++;
  if (g.total <= burst) {
    g.lastLogMs = nowMs;
    return true;
  }
  if (static_cast<uint32_t>(nowMs - g.lastLogMs) >= everyMs) {
    omittedOut = g.suppressed;
    g.suppressed = 0;
    g.lastLogMs = nowMs;
    return true;
  }
  g.suppressed++;
  return false;
}

// Fim da queda: devolve o total de eventos e zera.
inline uint32_t reset(Gate& g) {
  uint32_t n = g.total;
  g.total = 0;
  g.suppressed = 0;
  g.lastLogMs = 0;
  return n;
}

inline uint32_t supervisorEveryMs(uint32_t offlineMs, uint32_t fastEveryMs, uint32_t fastWindowMs,
                                  uint32_t slowEveryMs) {
  return offlineMs < fastWindowMs ? fastEveryMs : slowEveryMs;
}

// v5.34.1 (FW-LOG-FLUSH-01): a linha "[SD][FLUSH] fim" só vai em INF quando conta algo: falha de
// envio, erro de leitura do cartão ou fila ainda com bytes a enviar (atraso drenando depois de uma
// queda). A rodada normal (1 leitura enviada, fila zerada) e a vazia vão em DBG. No TB-45 de 16/12
// essa linha era 429 das ~500 linhas de 1 h parada (uma a cada 15 s, mesmo com sent=0).
inline bool flushEndIsInfo(uint32_t failures, bool readError, uint32_t pendingBytes) {
  return failures > 0 || readError || pendingBytes > 0;
}

}  // namespace loggate
