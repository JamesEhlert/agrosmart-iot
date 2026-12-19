#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/health_rules.h
 * REVISÃO: 2026-12-08 UTC (v5.31.0: sensorwatch por canal / SENS-02; v5.30.0: FW-07; v5.29.1: demais regras)
 * PROPÓSITO: Regras puras (sem hardware, testadas no PC) do supervisor de saúde:
 *   - i2chealth : quando recuperar o barramento I2C (FW-02);
 *   - crashloop : série de reinícios anormais -> modo seguro (FW-04);
 *   - heapwatch : quando registrar um novo mínimo histórico de RAM (FW-MEM-3);
 *   - aht       : conversão dos 6 bytes do AHT10/AHT20 (mesma fórmula da Adafruit 2.0.5);
 *   - sensorwatch: sensor de ar "congelado" (FW-07).
 * ===================================================================================
 */
#include <stdint.h>

namespace i2chealth {

// Uma "sondagem" pergunta a cada aparelho que respondeu no boot (OLED 0x3C, RTC 0x68,
// AHT 0x38) se ele ainda está no barramento. Falha = NENHUM deles respondeu.
struct State {
  uint16_t consecFails = 0;       // sondagens seguidas com falha
  uint32_t firstFailMs = 0;       // instante da 1ª falha da série atual
  uint32_t lastRecoveryMs = 0;    // instante da última recuperação
  uint16_t failedRecoveries = 0;  // recuperações seguidas que não resolveram
};

// Espera entre recuperações que não resolveram: minGap, 2x, 4x... até maxGap.
inline uint32_t backoffMs(uint16_t failedRecoveries, uint32_t minGapMs, uint32_t maxGapMs) {
  uint32_t gap = minGapMs;
  for (uint16_t i = 1; i < failedRecoveries && gap < maxGapMs; i++) {
    gap = (gap > maxGapMs / 2U) ? maxGapMs : gap * 2U;
  }
  return gap > maxGapMs ? maxGapMs : gap;
}

// Registra o resultado de uma sondagem. Devolve true se é hora de recuperar o barramento:
// `failsToRecover` falhas seguidas OU falhando há `stuckMs`, respeitando a espera entre
// recuperações (evita martelar um barramento que precisa de intervenção física).
inline bool onProbe(State& s, bool ok, uint32_t nowMs, uint16_t failsToRecover,
                    uint32_t stuckMs, uint32_t minGapMs, uint32_t maxGapMs) {
  if (ok) {
    s.consecFails = 0;
    s.firstFailMs = 0;
    s.failedRecoveries = 0;
    return false;
  }
  if (s.consecFails == 0) s.firstFailMs = nowMs;
  if (s.consecFails < 0xFFFFU) s.consecFails++;
  bool due = (s.consecFails >= failsToRecover) ||
             (static_cast<uint32_t>(nowMs - s.firstFailMs) >= stuckMs);
  if (!due) return false;
  if (s.lastRecoveryMs != 0 &&
      static_cast<uint32_t>(nowMs - s.lastRecoveryMs) < backoffMs(s.failedRecoveries, minGapMs, maxGapMs)) {
    return false;
  }
  return true;
}

inline void onRecovery(State& s, uint32_t nowMs, bool busOkAfter) {
  s.lastRecoveryMs = (nowMs == 0) ? 1U : nowMs;
  if (busOkAfter) {
    s.consecFails = 0;
    s.firstFailMs = 0;
    s.failedRecoveries = 0;
  } else if (s.failedRecoveries < 0xFFFFU) {
    s.failedRecoveries++;
  }
}

}  // namespace i2chealth

namespace crashloop {

// Reinício anormal = travamento (panic) ou cão de guarda (watchdog). Queda de energia
// (brownout) tem a sua própria série (modo seguro de energia, v5.25.0). Reinício pedido pelo
// próprio firmware (OTA, reinício controlado) e ligar na tomada não contam.
inline uint8_t nextStreak(uint8_t streak, bool abnormalReset) {
  if (!abnormalReset) return streak;  // só o tempo estável (CRASH_STREAK_CLEAR_MS) zera a série
  return streak < 255U ? static_cast<uint8_t>(streak + 1U) : streak;
}

inline bool safeModeOn(uint8_t streak, uint8_t threshold) {
  return threshold > 0 && streak >= threshold;
}

}  // namespace crashloop

namespace heapwatch {

// Registrar só quando o mínimo cair pelo menos `stepBytes` abaixo do último registrado
// (o 1º valor do boot sempre é registrado). Evita uma linha de log por byte.
inline bool shouldLogNewMin(uint32_t lastLogged, uint32_t curMin, uint32_t stepBytes) {
  if (lastLogged == 0) return true;
  return curMin + stepBytes <= lastLogged;
}

}  // namespace heapwatch

namespace aht {

static constexpr uint8_t STATUS_BUSY = 0x80;
static constexpr uint8_t STATUS_CALIBRATED = 0x08;

// Mesma conversão de Adafruit_AHTX0::getEvent (2.0.5): 20 bits de umidade e 20 de temperatura.
inline void convert(const uint8_t d[6], float& tempC, float& humPct) {
  uint32_t h = d[1];
  h <<= 8;
  h |= d[2];
  h <<= 4;
  h |= static_cast<uint32_t>(d[3] >> 4);
  humPct = (static_cast<float>(h) * 100) / 0x100000;
  uint32_t t = d[3] & 0x0FU;
  t <<= 8;
  t |= d[4];
  t <<= 8;
  t |= d[5];
  tempC = (static_cast<float>(t) * 200 / 0x100000) - 50;
}

}  // namespace aht

namespace sensorwatch {

// FW-07: temperatura E umidade idênticas (já arredondadas a 2 casas) por `holdMs` seguidos =
// sensor provavelmente travado. Umidade 100% sozinha NÃO conta (condensação, decisão do titular).
// Leitura que falhou (já contada em aht_err) não mexe no estado.
struct State {
  float t = 0.0f, h = 0.0f;
  uint32_t sinceMs = 0;
  bool have = false;
  bool frozen = false;
};

inline bool update(State& s, bool readOk, float t, float h, uint32_t nowMs, uint32_t holdMs) {
  if (!readOk) return s.frozen;
  if (!s.have || t != s.t || h != s.h) {
    s.t = t; s.h = h; s.sinceMs = nowMs; s.have = true; s.frozen = false;
    return false;
  }
  if (static_cast<uint32_t>(nowMs - s.sinceMs) >= holdMs) s.frozen = true;
  return s.frozen;
}

// v5.31.0 (SENS-02): falha POR CANAL. O FW-07 acima só pega temperatura E umidade paradas.
// O defeito real de 12/2026 foi só a UMIDADE travada (perto de 100%) com a temperatura variando.
//  - humFrozen: umidade idêntica (2 casas) por `holdMs` enquanto a temperatura variou pelo menos
//    `minTempSpan` °C no mesmo período. Umidade >= `satHum` (condensação/neblina, decisão do
//    titular) exige `satHoldMs` (bem mais longo) para não acusar noite de neblina.
//  - drift: |temperatura do AHT20 - temperatura do BMP280| > `maxDiff` por `holdMs` seguidos
//    (os dois estão na mesma plaquinha; diferença grande e longa = um dos dois com defeito).
struct HumState {
  float h = 0.0f, tMin = 0.0f, tMax = 0.0f;
  uint32_t sinceMs = 0;
  bool have = false;
  bool frozen = false;
};

inline bool updateHum(HumState& s, bool readOk, float t, float h, uint32_t nowMs, uint32_t holdMs,
                      uint32_t satHoldMs, float satHum, float minTempSpan) {
  if (!readOk) return s.frozen;
  if (!s.have || h != s.h) {
    s.h = h; s.tMin = t; s.tMax = t; s.sinceMs = nowMs; s.have = true; s.frozen = false;
    return false;
  }
  if (t < s.tMin) s.tMin = t;
  if (t > s.tMax) s.tMax = t;
  uint32_t need = (h >= satHum) ? satHoldMs : holdMs;
  if (static_cast<uint32_t>(nowMs - s.sinceMs) >= need && (s.tMax - s.tMin) >= minTempSpan) s.frozen = true;
  return s.frozen;
}

struct DriftState {
  uint32_t sinceMs = 0;
  bool over = false;
  bool drift = false;
};

inline bool updateDrift(DriftState& s, bool bothOk, float tA, float tB, uint32_t nowMs, uint32_t holdMs, float maxDiff) {
  if (!bothOk) return s.drift;
  float d = tA - tB;
  if (d < 0.0f) d = -d;
  if (d <= maxDiff) {
    s.over = false; s.drift = false;
    return false;
  }
  if (!s.over) { s.over = true; s.sinceMs = nowMs; }
  if (static_cast<uint32_t>(nowMs - s.sinceMs) >= holdMs) s.drift = true;
  return s.drift;
}

}  // namespace sensorwatch
