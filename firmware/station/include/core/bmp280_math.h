#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/bmp280_math.h
 * REVISÃO: 2026-12-08 UTC (v5.31.0, SENS-01)
 * PROPÓSITO: Matemática PURA do barômetro Bosch BMP280 (sem Wire, sem Arduino), testada no PC
 *            (test_host/sensors_host_test.cpp) com o exemplo da folha de dados.
 *   - Calibração: 24 bytes dos registradores 0x88..0x9F (little-endian; T1 e P1 sem sinal).
 *   - Compensação: fórmulas inteiras oficiais (BST-BMP280-DS001, seção 3.11.3): temperatura em
 *     centésimos de °C (int32) e pressão em Pa no formato Q24.8 (int64 -> uint32).
 *   - Faixa válida da pressão: 300..1100 hPa (faixa de operação do sensor). Fora dela = leitura
 *     inválida (fio solto, sensor ruim): o campo NÃO vai para a telemetria.
 * ===================================================================================
 */
#include <stdint.h>

namespace bmp280 {

static constexpr uint8_t REG_CALIB  = 0x88;  // 24 bytes
static constexpr uint8_t REG_ID     = 0xD0;
static constexpr uint8_t REG_RESET  = 0xE0;
static constexpr uint8_t REG_STATUS = 0xF3;  // bit 3 = medindo
static constexpr uint8_t REG_CTRL   = 0xF4;  // osrs_t[7:5] osrs_p[4:2] mode[1:0]
static constexpr uint8_t REG_CONFIG = 0xF5;  // t_sb[7:5] filter[4:2]
static constexpr uint8_t REG_DATA   = 0xF7;  // 6 bytes: press_msb..temp_xlsb
static constexpr uint8_t RESET_WORD = 0xB6;
static constexpr uint8_t STATUS_MEASURING = 0x08;

// Modo "forçado" com sobreamostragem x1 em T e P e filtro desligado: recomendação da Bosch
// para estação meteorológica (1 medida a cada leitura, ~6,4 ms, sem aquecer o sensor).
static constexpr uint8_t CTRL_FORCED_X1 = static_cast<uint8_t>((1u << 5) | (1u << 2) | 0x01u);  // 0x25
static constexpr uint8_t CONFIG_FILTER_OFF = 0x00;

static constexpr float PRESSURE_MIN_HPA = 300.0f;
static constexpr float PRESSURE_MAX_HPA = 1100.0f;

struct Calib {
  uint16_t T1 = 0; int16_t T2 = 0, T3 = 0;
  uint16_t P1 = 0; int16_t P2 = 0, P3 = 0, P4 = 0, P5 = 0, P6 = 0, P7 = 0, P8 = 0, P9 = 0;
};

// BMP280 = 0x58 (0x56/0x57 nas amostras de engenharia). BME280 (0x60) tem os mesmos registradores
// de temperatura e pressão e é aceito (a umidade dele não é usada: o AHT20 já mede).
inline bool chipIdSupported(uint8_t id) {
  return id == 0x58 || id == 0x56 || id == 0x57 || id == 0x60;
}

inline uint16_t u16le(const uint8_t* b) { return static_cast<uint16_t>(b[0] | (b[1] << 8)); }
inline int16_t s16le(const uint8_t* b) { return static_cast<int16_t>(u16le(b)); }

// false se a calibração for impossível (P1 = 0 dividiria por zero; T1 = 0 = memória vazia).
inline bool parseCalib(const uint8_t raw[24], Calib& c) {
  c.T1 = u16le(raw + 0);  c.T2 = s16le(raw + 2);  c.T3 = s16le(raw + 4);
  c.P1 = u16le(raw + 6);  c.P2 = s16le(raw + 8);  c.P3 = s16le(raw + 10);
  c.P4 = s16le(raw + 12); c.P5 = s16le(raw + 14); c.P6 = s16le(raw + 16);
  c.P7 = s16le(raw + 18); c.P8 = s16le(raw + 20); c.P9 = s16le(raw + 22);
  return c.T1 != 0 && c.P1 != 0;
}

// 6 bytes a partir de 0xF7: pressão e temperatura brutas de 20 bits. 0x80000 = "sem medida"
// (sensor que ainda não mediu nada desde o reset).
inline void rawFromBytes(const uint8_t d[6], int32_t& adcP, int32_t& adcT) {
  adcP = static_cast<int32_t>((static_cast<uint32_t>(d[0]) << 12) | (static_cast<uint32_t>(d[1]) << 4) | (d[2] >> 4));
  adcT = static_cast<int32_t>((static_cast<uint32_t>(d[3]) << 12) | (static_cast<uint32_t>(d[4]) << 4) | (d[5] >> 4));
}
inline bool rawValid(int32_t adcP, int32_t adcT) { return adcP != 0x80000 && adcT != 0x80000; }

// Folha de dados 3.11.3: temperatura em 0,01 °C; t_fine alimenta a compensação da pressão.
inline int32_t compensateT(int32_t adcT, const Calib& c, int32_t& tFine) {
  int32_t var1 = ((((adcT >> 3) - (static_cast<int32_t>(c.T1) << 1))) * static_cast<int32_t>(c.T2)) >> 11;
  int32_t var2 = (((((adcT >> 4) - static_cast<int32_t>(c.T1)) * ((adcT >> 4) - static_cast<int32_t>(c.T1))) >> 12) *
                  static_cast<int32_t>(c.T3)) >> 14;
  tFine = var1 + var2;
  return (tFine * 5 + 128) >> 8;
}

// Folha de dados 3.11.3 (versão 64 bits): pressão em Pa no formato Q24.8 (valor/256 = Pa).
// 0 = divisão por zero evitada (calibração ruim).
inline uint32_t compensateP(int32_t adcP, const Calib& c, int32_t tFine) {
  int64_t var1 = static_cast<int64_t>(tFine) - 128000;
  int64_t var2 = var1 * var1 * static_cast<int64_t>(c.P6);
  var2 = var2 + ((var1 * static_cast<int64_t>(c.P5)) << 17);
  var2 = var2 + (static_cast<int64_t>(c.P4) << 35);
  var1 = ((var1 * var1 * static_cast<int64_t>(c.P3)) >> 8) + ((var1 * static_cast<int64_t>(c.P2)) << 12);
  var1 = (((static_cast<int64_t>(1) << 47) + var1) * static_cast<int64_t>(c.P1)) >> 33;
  if (var1 == 0) return 0;
  int64_t p = 1048576 - adcP;
  p = (((p << 31) - var2) * 3125) / var1;
  var1 = (static_cast<int64_t>(c.P9) * (p >> 13) * (p >> 13)) >> 25;
  var2 = (static_cast<int64_t>(c.P8) * p) >> 19;
  p = ((p + var1 + var2) >> 8) + (static_cast<int64_t>(c.P7) << 4);
  return static_cast<uint32_t>(p);
}

inline float q24_8ToHpa(uint32_t pQ24_8) { return static_cast<float>(pQ24_8) / 25600.0f; }
inline bool pressureValidHpa(float hpa) { return hpa >= PRESSURE_MIN_HPA && hpa <= PRESSURE_MAX_HPA; }

}  // namespace bmp280
