#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/restart_intent.h
 * REVISÃO: 2026-12-14 UTC (v5.34.0, FW-LOG-RBINTENT-01)
 * PROPÓSITO: "Intenção de reinício" (regra pura, testada no PC).
 *
 *   Problema (13/12, TB-42): depois do reinício limpo do OTA, o boot disse só `sw_reset` e mostrou
 *   o motivo velho `net_offline_6h` (de outro dia). 7 pontos do código chamavam ESP.restart() e só
 *   2 gravavam o motivo. No jardim, sem o monitor serial, a regra de 6 h, o reinício limpo do OTA,
 *   a volta automática e a guarda de memória ficavam todos iguais.
 *
 *   Agora todo reinício por software passa por restartWithIntent(why), que grava NA MEMÓRIA RTC
 *   (sobrevive ao reinício, não à falta de energia) o motivo, o uptime, a hora UTC, o boot_id que
 *   está saindo e o contador de boots, com número mágico + CRC. O boot seguinte lê, apaga e
 *   explica: "reset=sw_reset intencao=ota_clean_boot (boot anterior 19191D, durou 29h11m)".
 * ===================================================================================
 */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "core/crc32_small.h"

namespace rbintent {

static constexpr uint32_t MAGIC = 0x31494252U;  // "RBI1"

struct Intent {
  uint32_t magic;
  uint32_t uptimeS;    // quanto o boot que saiu durou
  uint32_t epoch;      // hora UTC do pedido (0 = sem hora válida)
  uint32_t bootCount;  // contador de boots do boot que saiu
  char why[32];
  char bootId[17];
  uint8_t pad[3];
  uint32_t crc;
};

inline uint32_t bodyCrc(const Intent& in) { return crcsmall::crc32(&in, offsetof(Intent, crc)); }

inline void make(Intent& in, const char* why, uint32_t uptimeS, uint32_t epoch, uint32_t bootCount,
                 const char* bootId) {
  memset(&in, 0, sizeof(in));
  in.magic = MAGIC;
  in.uptimeS = uptimeS;
  in.epoch = epoch;
  in.bootCount = bootCount;
  snprintf(in.why, sizeof(in.why), "%s", (why && why[0]) ? why : "sem_motivo");
  snprintf(in.bootId, sizeof(in.bootId), "%s", bootId ? bootId : "");
  in.crc = bodyCrc(in);
}

inline bool valid(const Intent& in) {
  if (in.magic != MAGIC || in.crc != bodyCrc(in)) return false;
  return memchr(in.why, 0, sizeof(in.why)) != nullptr && memchr(in.bootId, 0, sizeof(in.bootId)) != nullptr;
}

inline void clear(Intent& in) {
  memset(&in, 0, sizeof(in));
}

enum Kind : uint8_t {
  Intended = 0,        // reinício pedido pelo nosso código e reset por software: o motivo vale
  IntendedButCrashed,  // pediu, mas travou antes (pânico/watchdog no meio do dreno)
  UnknownSoftware,     // reset por software sem registro (biblioteca/núcleo)
  Crash,               // pânico ou watchdog sem pedido = travamento
  Power,               // energia ligada ou botão EN (no ESP32 clássico o EN dá POWERON_RESET; a RTC não vale)
  Brownout,            // queda de tensão
  External,            // botão EN / reset externo
  Other,
};

inline bool isCrashReason(const char* r) {
  return r && (strcmp(r, "panic") == 0 || strcmp(r, "task_wdt") == 0 || strcmp(r, "int_wdt") == 0 ||
               strcmp(r, "other_wdt") == 0);
}

// resetReason = nome de resetReasonName() ("sw_reset", "panic", "poweron"...).
inline Kind classify(const char* resetReason, bool intentValid) {
  if (!resetReason) resetReason = "unknown";
  if (strcmp(resetReason, "poweron") == 0) return Power;
  if (strcmp(resetReason, "brownout") == 0) return Brownout;
  if (strcmp(resetReason, "ext_reset") == 0) return External;
  if (strcmp(resetReason, "sw_reset") == 0) return intentValid ? Intended : UnknownSoftware;
  if (isCrashReason(resetReason)) return intentValid ? IntendedButCrashed : Crash;
  return Other;
}

// Texto do campo "intencao=" da linha do boot.
inline size_t describe(char* out, size_t sz, const char* resetReason, const Intent* in) {
  const bool ok = in && valid(*in);
  int n = 0;
  switch (classify(resetReason, ok)) {
    case Intended:           n = snprintf(out, sz, "%s", in->why); break;
    case IntendedButCrashed: n = snprintf(out, sz, "%s (mas travou antes: %s)", in->why, resetReason); break;
    case UnknownSoftware:    n = snprintf(out, sz, "desconhecida (sw_reset sem registro)"); break;
    case Crash:              n = snprintf(out, sz, "nenhuma (travamento)"); break;
    case Power:              n = snprintf(out, sz, "nenhuma (energia ligada ou botao EN)"); break;  // v5.34.1 (FW-LOG-ENRESET-01)
    case Brownout:           n = snprintf(out, sz, "nenhuma (queda de tensao)"); break;
    case External:           n = snprintf(out, sz, "nenhuma (reset externo/botao EN)"); break;
    default:                 n = snprintf(out, sz, "nenhuma"); break;
  }
  return n < 0 ? 0 : (static_cast<size_t>(n) < sz ? static_cast<size_t>(n) : sz - 1);
}

// O motivo pode ir para sys.rb_why do boot seguinte? Só se foi mesmo um reinício pedido e o
// boot anterior é o imediatamente anterior (contador + 1).
inline bool feedsRbWhy(const char* resetReason, const Intent& in, uint32_t currentBootCount) {
  return valid(in) && classify(resetReason, true) == Intended && currentBootCount != 0 &&
         in.bootCount + 1U == currentBootCount;
}

}  // namespace rbintent
