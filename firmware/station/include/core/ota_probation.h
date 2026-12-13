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

// v5.33.2 (FW-OTA-PROB-LOG-01): a versão da outra partição NÃO vem do `esp_app_desc_t.version`
// (o Arduino grava ali o texto do ESP-IDF, "esp-idf: v4.4.7 ..."; achado no TB-32 de 12/12). Ela é
// guardada na NVS (`ota_prev_ver`) quando um OTA termina: é a versão que estava rodando.
// `looksLikeVersion` aceita só X.Y.Z com dígitos (1 a 3 por parte).
inline bool looksLikeVersion(const char* v) {
  if (!v) return false;
  int parts = 0, digits = 0;
  for (const char* c = v;; ++c) {
    if (*c >= '0' && *c <= '9') {
      if (++digits > 3) return false;
    } else if (*c == '.' || *c == '\0') {
      if (digits == 0) return false;
      ++parts;
      digits = 0;
      if (*c == '\0') break;
      if (parts >= 3) return false;
    } else {
      return false;
    }
  }
  return parts == 3;
}

enum RollbackCheck : uint8_t {
  RbOk = 0,              // pode voltar: versão anterior conhecida e diferente
  RbOkUnknownVersion = 1,// pode voltar: imagem válida, versão anterior desconhecida (OTA feito por firmware < 5.33.2 ou USB)
  RbNoValidApp = 2,      // a outra partição não tem imagem válida
  RbMarkedBad = 3,       // a outra partição está marcada como ruim
  RbSameVersion = 4,     // a versão anterior é a mesma que está rodando (não adianta voltar)
};

// Decide a volta com a versão guardada na NVS. Sem versão conhecida, mantém o comportamento da
// 5.33.0 (volta se a imagem for válida): a 1ª atualização para a 5.33.2 é feita pela 5.33.0, que
// não grava `ota_prev_ver`, e a rede de segurança dessa atualização não pode sumir.
inline RollbackCheck rollbackCheck(bool otherHasValidApp, bool otherMarkedBad, const char* prevVersion,
                                   const char* runningVersion) {
  if (!otherHasValidApp) return RbNoValidApp;
  if (otherMarkedBad) return RbMarkedBad;
  if (!looksLikeVersion(prevVersion)) return RbOkUnknownVersion;
  if (runningVersion && canRollbackTo(true, false, prevVersion, runningVersion)) return RbOk;
  return runningVersion ? RbSameVersion : RbOkUnknownVersion;
}

inline bool rollbackAllowed(RollbackCheck c) { return c == RbOk || c == RbOkUnknownVersion; }

}  // namespace otaprob
