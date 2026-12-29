#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/health_rules.h
 * REVISÃO: 2026-12-19 UTC (v5.35.2: crashslow / FW-CRASH-SLOW-01; v5.31.0: sensorwatch por canal / SENS-02;
 *          v5.30.0: FW-07; v5.29.1: demais regras)
 * PROPÓSITO: Regras puras (sem hardware, testadas no PC) do supervisor de saúde:
 *   - i2chealth : quando recuperar o barramento I2C (FW-02);
 *   - crashloop : série de reinícios anormais -> modo seguro (FW-04);
 *   - crashslow : travamento "lento" (um por hora, por exemplo) -> alerta de saúde (FW-CRASH-SLOW-01);
 *   - sdremount : gravação teimosa antes de remontar o cartão e remontagem que fragmentou a RAM
 *                 (FW-SD-REMOUNT-FRAG-01);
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

// v5.35.2 (FW-CRASH-SLOW-01): travamento "lento". A série do crashloop zera com 10 min de uso; um
// firmware que trava a cada 20 min, ou toda vez que uma rega termina, nunca era visto como defeito
// depois das 24 h de experiência do OTA. Aqui a conta é de longo prazo, como um balde furado:
//   - cada reinício anormal (panic/watchdog) soma 1 ao nível, guardado na NVS;
//   - cada `leakMs` de uso SEGUIDO sem travar (medido no boot atual) tira 1;
//   - nível >= `threshold` = alerta de saúde na telemetria (não bloqueia a válvula);
//   - firmware diferente do que contou os travamentos começa do zero (o defeito era da outra versão).
// O relógio de parede não entra na conta: no boot ele pode não existir ainda.
namespace crashslow {

inline uint8_t onBoot(uint8_t level, bool abnormalReset, bool sameFirmware, uint8_t maxLevel) {
  if (!sameFirmware) return 0;                // o travamento que causou este boot foi da versão anterior
  if (level > maxLevel) level = maxLevel;     // valor estragado na NVS não vira alerta eterno
  if (abnormalReset && level < maxLevel) level = static_cast<uint8_t>(level + 1U);
  return level;
}

inline bool alertOn(uint8_t level, uint8_t threshold) {
  return threshold > 0 && level >= threshold;
}

// Quantos "furos" já venceram neste boot (um a cada leakMs de uso). leakMs == 0 desliga o vazamento.
inline uint32_t leaksDue(uint64_t uptimeMs, uint32_t leakMs) {
  if (leakMs == 0) return 0;
  const uint64_t n = uptimeMs / leakMs;
  return n > 0xFFFFFFFFULL ? 0xFFFFFFFFU : static_cast<uint32_t>(n);
}

// Aplica os furos vencidos e ainda não aplicados. `done` = quantos já foram aplicados neste boot.
inline uint8_t afterLeak(uint8_t level, uint32_t due, uint32_t& done) {
  while (done < due && level > 0) {
    level = static_cast<uint8_t>(level - 1U);
    done++;
  }
  if (done < due) done = due;  // nível já em zero: nada a tirar, não acumula "crédito"
  return level;
}

}  // namespace crashslow

// v5.35.2 (FW-SD-REMOUNT-FRAG-01). Caixa-preta de 16 a 21/12/2026: a conferência de gravação da fila falhou
// 37 vezes em 6 dias (o cartão diz que gravou e o arquivo não cresce); 33 se resolveram na 2ª ou 3ª tentativa
// e 4 viraram remontagem do cartão. Nas 3 remontagens com memória registrada o maior bloco livre caiu ~13 a
// 18 KB de uma vez (38.900 -> 20.468 B em 21/12 14:11Z) e só voltou com reinício; duas delas terminaram em queda
// da nuvem (18/12, 30 min) e em reinício `mem_frag` (21/12). Causa provável, conferida no código do ESP-IDF
// 4.4.7: remontar libera e pede de novo o bloco do FAT (~18 KB), e o alocador (TLSF) arredonda o pedido para
// cima, não reaproveita o buraco do mesmo tamanho e corta o maior bloco.
//   - retryDelayMs: mais paciência antes de remontar (a remontagem não cura a falha e custa memória);
//   - fragmented  : a remontagem derrubou o maior bloco abaixo do que a conexão segura (TLS) precisa?
namespace sdremount {

// Espera antes da regravação nº `retry` (0 = a primeira, imediata).
inline uint32_t retryDelayMs(uint32_t retry, uint32_t d1, uint32_t d2, uint32_t d3) {
  if (retry == 0) return 0;
  if (retry == 1) return d1;
  if (retry == 2) return d2;
  return d3;
}

// Piso do maior bloco: com o MQTT de pé o TLS já está alocado (sobra menos); sem ele, o piso é o que o
// handshake precisa.
inline uint32_t floorBytes(bool mqttConnected, uint32_t floorOnline, uint32_t floorOffline) {
  return mqttConnected ? floorOnline : floorOffline;
}

inline bool fragmented(uint32_t blockBefore, uint32_t blockAfter, uint32_t minDrop, uint32_t floor) {
  if (blockBefore == 0 || blockAfter >= blockBefore) return false;  // sem medida, ou não caiu
  return (blockBefore - blockAfter) >= minDrop && blockAfter < floor;
}

}  // namespace sdremount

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
