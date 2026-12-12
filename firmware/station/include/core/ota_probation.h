#pragma once
// =====================================================================================
// v5.33.0 (FW-OTA-PROB-01): período de experiência depois de um OTA aprovado.
// A versão nova é aprovada com 90 s de MQTT. Durante as 24 h seguintes ela ainda está "em
// experiência": se a placa reiniciar por travamento (pânico ou watchdog) OTA_PROBATION_CRASH_LIMIT
// vezes, volta sozinha para a outra partição (a versão anterior, que já tinha sido aprovada) e
// a versão nova vai para a lista de bloqueio. Queda de energia, brownout e reinícios pedidos pelo
// próprio firmware (rede, memória, OTA) NÃO contam: não são defeito da versão.
// Regras puras, sem Arduino, testadas no PC (test_host/campo_host_test.cpp).
// =====================================================================================
#include <stdint.h>

namespace otaprob {

// Motivo do último reinício, do jeito que o firmware vê (esp_reset_reason resumido).
enum ResetKind : uint8_t { ResetNormal = 0, ResetCrash = 1, ResetPower = 2 };

struct State {
  bool active = false;     // existe um período de experiência para ESTA versão
  uint8_t crashes = 0;     // travamentos contados desde a aprovação
};

enum Action : uint8_t { None = 0, Count = 1, Rollback = 2 };

// Chamado uma vez no boot. `sameVersion` = a versão gravada na aprovação é a que está rodando
// (se não for, o período não vale mais: outra versão foi instalada).
inline Action onBoot(State& s, bool sameVersion, ResetKind kind, uint8_t crashLimit) {
  if (!s.active) return None;
  if (!sameVersion) { s.active = false; s.crashes = 0; return None; }
  if (kind != ResetCrash) return None;
  if (s.crashes < 255) s.crashes++;
  return (s.crashes >= crashLimit) ? Rollback : Count;
}

// O período acaba quando a hora real passou de `approvedEpoch + periodS` ou, sem hora válida
// (approvedEpoch == 0 ou relógio sem hora), quando a placa ficou `periodS` seguidos ligada.
inline bool finished(uint32_t approvedEpoch, uint32_t nowEpoch, bool nowEpochValid,
                     uint64_t uptimeMs, uint32_t periodS) {
  if (approvedEpoch != 0 && nowEpochValid && nowEpoch >= approvedEpoch &&
      (nowEpoch - approvedEpoch) >= periodS) {
    return true;
  }
  return uptimeMs >= static_cast<uint64_t>(periodS) * 1000ULL;
}

// A partição de volta só serve se tiver uma imagem válida e de OUTRA versão.
inline bool canRollbackTo(bool otherHasValidApp, bool otherMarkedBad, const char* otherVersion,
                          const char* runningVersion) {
  if (!otherHasValidApp || otherMarkedBad || !otherVersion || !runningVersion) return false;
  if (otherVersion[0] == '\0') return false;
  for (const char *a = otherVersion, *b = runningVersion;; ++a, ++b) {
    if (*a != *b) return true;
    if (*a == '\0') return false;  // iguais
  }
}

}  // namespace otaprob
