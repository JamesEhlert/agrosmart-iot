#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/reboot_guard.h
 * REVISÃO: 2026-12-07 UTC (v5.29.0)
 * PROPÓSITO: Regra pura (sem hardware) do limite de reinícios controlados: no máximo N em
 *            24 h. O histórico guarda os horários (epoch) dos últimos N, o mais novo no fim;
 *            0 = vazio. Horário no futuro (relógio voltou) conta como recente: na dúvida,
 *            não reinicia (a regra antiga de 6 h sem internet continua valendo).
 * ===================================================================================
 */
#include <stdint.h>

namespace rbguard {

static constexpr uint32_t WINDOW_S = 86400UL;

inline uint32_t countRecent(const uint32_t* hist, uint32_t n, uint32_t nowEpoch) {
  uint32_t c = 0;
  for (uint32_t i = 0; i < n; i++) {
    uint32_t e = hist[i];
    if (e == 0) continue;
    if (e > nowEpoch || nowEpoch - e < WINDOW_S) c++;
  }
  return c;
}

inline bool allow(const uint32_t* hist, uint32_t n, uint32_t nowEpoch, uint32_t maxPerWindow) {
  return countRecent(hist, n, nowEpoch) < maxPerWindow;
}

inline void push(uint32_t* hist, uint32_t n, uint32_t nowEpoch) {
  if (n == 0) return;
  for (uint32_t i = 0; i + 1 < n; i++) hist[i] = hist[i + 1];
  hist[n - 1] = nowEpoch;
}

// v5.33.2 (FW-RBWHY-01): o motivo gravado (rb_why) só vale para o boot SEGUINTE ao registro.
// Ao gravar o motivo, a placa guarda também o contador de boots persistido naquele momento
// (`rb_why_boot`); o boot seguinte tem contador = esse + 1. Sem a marca (gravado por firmware
// < 5.33.2) ou com outro número, o motivo é antigo: não vai para a telemetria (sys.rb_why).
inline bool whyBelongsToThisBoot(bool hasMark, uint32_t markBootCount, uint32_t currentBootCount) {
  return hasMark && currentBootCount != 0 && markBootCount + 1u == currentBootCount;
}

}  // namespace rbguard
