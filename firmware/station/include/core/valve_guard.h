#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/valve_guard.h
 * REVISÃO: 2026-12-17 UTC (v5.35.1: FW-VALVE-GUARD-PURE-01, FW-VALVE-PINCHK-01)
 * PROPÓSITO: Decisão PURA (sem hardware, testada no PC) da guarda independente da válvula,
 *   que roda a cada 500 ms no esp_timer, fora das 5 tarefas:
 *   - válvula ABERTA no estado: fecha se o prazo (+ tolerância) venceu, se o prazo está
 *     absurdamente longe (variável corrompida) ou se a tarefa da válvula parou de bater;
 *   - válvula FECHADA no estado, mas o PINO lido de volta está no nível ABERTO por N voltas
 *     seguidas: reafirma o nível fechado (FW-VALVE-PINCHK-01). Cobre o caso em que o estado
 *     em RAM e o pino divergem (variável corrompida, escrita que não chegou ao pino).
 *   A guarda só FECHA; nenhuma saída desta função abre a válvula.
 * ===================================================================================
 */
#include <stdint.h>

namespace valveguard {

enum Action : uint8_t {
  None = 0,
  TripDeadline = 1,  // = VALVE_GUARD_TRIP_DEADLINE
  TripStall = 2,     // = VALVE_GUARD_TRIP_STALL
  FixPin = 3,        // estado fechado e pino aberto: só reescreve o pino (não mexe em comando nem em ACK)
};

struct Input {
  bool     stateOpen = false;      // estado em RAM (g_valveState)
  uint32_t offAtMs = 0;            // prazo do comando (g_valveOffTimeMs)
  uint32_t capMs = 0;              // teto contínuo (g_valveGuardCapDeadlineMs); 0 = sem teto publicado
  uint32_t heartbeatMs = 0;        // última batida da tarefa da válvula
  uint32_t nowMs = 0;
  bool     pinCheckEnabled = false;  // a leitura de volta do pino passou no autoteste do boot
  bool     pinReadsOpen = false;     // nível lido no pino = nível de ABERTA
};

struct Limits {
  uint32_t graceMs = 0;        // tolerância além do prazo
  uint32_t staleMs = 0;        // tarefa da válvula sem bater por mais que isto = travada
  uint32_t maxAheadMs = 0;     // prazo mais longe que isto no futuro = variável corrompida
  uint8_t  pinTicks = 2;       // voltas seguidas de divergência antes de reescrever o pino
};

struct PinWatch {
  uint8_t mismatchTicks = 0;
};

// Prazo vencido (com a conta que aguenta a volta do millis) OU longe demais no futuro.
inline bool deadlineBad(uint32_t nowMs, uint32_t deadlineMs, uint32_t graceMs, uint32_t maxAheadMs) {
  const uint32_t limit = deadlineMs + graceMs;
  if (static_cast<int32_t>(nowMs - limit) >= 0) return true;
  return static_cast<uint32_t>(limit - nowMs) > maxAheadMs + graceMs;
}

inline Action decide(const Input& in, PinWatch& watch, const Limits& lim) {
  if (in.stateOpen) {
    watch.mismatchTicks = 0;
    if (in.offAtMs == 0) return TripDeadline;
    if (deadlineBad(in.nowMs, in.offAtMs, lim.graceMs, lim.maxAheadMs)) return TripDeadline;
    if (in.capMs != 0 && deadlineBad(in.nowMs, in.capMs, lim.graceMs, lim.maxAheadMs)) return TripDeadline;
    if (static_cast<uint32_t>(in.nowMs - in.heartbeatMs) > lim.staleMs) return TripStall;
    return None;
  }
  if (!in.pinCheckEnabled || !in.pinReadsOpen) {
    watch.mismatchTicks = 0;
    return None;
  }
  if (watch.mismatchTicks < 255U) watch.mismatchTicks++;
  if (watch.mismatchTicks < lim.pinTicks) return None;
  watch.mismatchTicks = 0;
  return FixPin;
}

}  // namespace valveguard
