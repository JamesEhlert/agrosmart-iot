#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/aht_frame.h
 * REVISÃO: 2026-12-21 UTC (v5.35.3, FW-AHT-ZERO-01)
 * PROPÓSITO: Regra pura (sem hardware, testada no PC) que decide se a resposta do AHT20 é uma
 *            leitura de verdade antes de ela virar telemetria.
 *
 * Caso real (DATA-QUAL-01, 21/12/2026): os gráficos de 30 dias e 1 ano mostravam 149,8 °C,
 * −29,6 °C e 0 %. Duas causas no firmware:
 *   1) os 6 bytes da medida eram aceitos sem conferir o CRC que o AHT20 manda no 7º byte; um bit
 *      trocado no fio (cabo longo, ruído do relé) vira uma temperatura qualquer;
 *   2) leitura que falhava virava 0,0 °C / 0 % e, se o reinício do sensor desse certo no mesmo
 *      ciclo, a telemetria saía com sys.aht_ok = true (task_sensors.cpp, até a 5.35.2).
 *
 * Regra (o servidor e o site usam a MESMA faixa: resumos 5.1.0, GetTelemetry 5.32.0, site 5.86.1):
 *   - CRC-8 do AHT20 (polinômio x^8+x^5+x^4+1 = 0x31, início 0xFF) sobre os 6 primeiros bytes;
 *   - bit "ocupado" ligado = medida não terminou;
 *   - temperatura do ar fora de −20..70 °C ou umidade fora de (0, 100] % = impossível para o jardim.
 * Quem chama trata qualquer resultado diferente de Ok como leitura que falhou (0/0, aht_ok=false).
 * ===================================================================================
 */
#include <stdint.h>
#include <stddef.h>

#include "core/health_rules.h"  // aht::convert e aht::STATUS_BUSY

namespace ahtframe {

static constexpr size_t FRAME_LEN = 7;         // status + 5 bytes de medida + CRC (AHT20)
static constexpr float AIR_TEMP_MIN_C = -20.0f;  // igual a AIR_TEMP_MIN_C das Lambdas e do site
static constexpr float AIR_TEMP_MAX_C = 70.0f;

enum class Fault : uint8_t {
  Ok = 0,
  Bus = 1,          // escrita/leitura I2C falhou ou o sensor não ficou pronto no prazo
  Busy = 2,         // medida ainda em andamento
  BadCrc = 3,       // CRC do 7º byte não confere
  Implausible = 4,  // CRC certo, mas valor impossível
};

inline const char* faultName(Fault f) {
  switch (f) {
    case Fault::Ok: return "ok";
    case Fault::Bus: return "barramento";
    case Fault::Busy: return "ocupado";
    case Fault::BadCrc: return "crc";
    case Fault::Implausible: return "impossivel";
  }
  return "?";
}

// CRC-8 do AHT20 (datasheet AHT20 v1.1, seção 7.4): polinômio 0x31, valor inicial 0xFF.
inline uint8_t crc8(const uint8_t* d, size_t n) {
  uint8_t crc = 0xFF;
  for (size_t i = 0; i < n; i++) {
    crc ^= d[i];
    for (int b = 0; b < 8; b++) {
      crc = (crc & 0x80) ? static_cast<uint8_t>((crc << 1) ^ 0x31) : static_cast<uint8_t>(crc << 1);
    }
  }
  return crc;
}

inline bool airPlausible(float tempC, float humPct) {
  if (!(tempC >= AIR_TEMP_MIN_C && tempC <= AIR_TEMP_MAX_C)) return false;  // também barra NaN
  return humPct > 0.0f && humPct <= 100.0f;
}

// Confere e converte a resposta de 7 bytes. Só escreve tempC/humPct quando devolve Ok.
inline Fault decode(const uint8_t d[FRAME_LEN], bool checkCrc, float& tempC, float& humPct) {
  if (d[0] & aht::STATUS_BUSY) return Fault::Busy;
  if (checkCrc && crc8(d, 6) != d[6]) return Fault::BadCrc;
  float t = 0.0f, h = 0.0f;
  aht::convert(d, t, h);
  if (!airPlausible(t, h)) return Fault::Implausible;
  tempC = t;
  humPct = h;
  return Fault::Ok;
}

}  // namespace ahtframe
