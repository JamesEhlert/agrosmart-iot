// =====================================================================================
// v5.35.3 (FW-AHT-ZERO-01, TA-58): testes nativos (PC) da regra pura core/aht_frame.h:
// CRC-8 do AHT20, bit "ocupado", faixa física e os casos reais dos gráficos (149,8 °C, −29,6 °C, 0 %).
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/aht_frame_host_test.cpp -o t && ./t
// =====================================================================================
#include "core/aht_frame.h"
#include <cmath>
#include <cstdio>
#include <cstring>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

// Monta a resposta de 7 bytes do AHT20 a partir dos valores brutos de 20 bits (status calibrado, CRC certo).
static void frame(uint32_t rawH, uint32_t rawT, uint8_t d[7], uint8_t status = 0x1C) {
  d[0] = status;
  d[1] = static_cast<uint8_t>(rawH >> 12);
  d[2] = static_cast<uint8_t>(rawH >> 4);
  d[3] = static_cast<uint8_t>(((rawH & 0x0F) << 4) | ((rawT >> 16) & 0x0F));
  d[4] = static_cast<uint8_t>(rawT >> 8);
  d[5] = static_cast<uint8_t>(rawT);
  d[6] = ahtframe::crc8(d, 6);
}
static uint32_t rawOfTemp(float c) { return static_cast<uint32_t>(std::lround((c + 50.0) * 0x100000 / 200.0)); }
static uint32_t rawOfHum(float h) { return static_cast<uint32_t>(std::lround(h * 0x100000 / 100.0)); }

static void testCrcVetoresConhecidos() {
  // CRC-8 poly 0x31, início 0xFF, sem reflexão (mesmo do AHT20 e dos SHT da Sensirion).
  const uint8_t check[] = {'1', '2', '3', '4', '5', '6', '7', '8', '9'};
  CHECK(ahtframe::crc8(check, sizeof(check)) == 0xF7);  // valor de conferência do catálogo de CRCs
  const uint8_t beef[] = {0xBE, 0xEF};
  CHECK(ahtframe::crc8(beef, 2) == 0x92);              // exemplo da folha de dados da Sensirion
  CHECK(ahtframe::crc8(nullptr, 0) == 0xFF);
}

static void testLeituraBoa() {
  uint8_t d[7];
  frame(rawOfHum(62.0f), rawOfTemp(23.5f), d);
  float t = -99, h = -99;
  CHECK(ahtframe::decode(d, true, t, h) == ahtframe::Fault::Ok);
  CHECK(std::fabs(t - 23.5f) < 0.01f && std::fabs(h - 62.0f) < 0.01f);
}

static void testCadaBitTrocadoEhPego() {
  // Um bit trocado em QUALQUER dos 6 bytes (ou no próprio CRC) é sempre pego pelo CRC-8.
  uint8_t d[7];
  frame(rawOfHum(55.0f), rawOfTemp(24.0f), d);
  int pegos = 0, total = 0;
  for (int byte = 0; byte < 7; byte++) {
    for (int bit = 0; bit < 8; bit++) {
      if (byte == 0 && bit == 7) continue;  // bit "ocupado": pego antes, como Busy
      uint8_t e[7];
      std::memcpy(e, d, 7);
      e[byte] ^= static_cast<uint8_t>(1u << bit);
      float t = 0, h = 0;
      total++;
      if (ahtframe::decode(e, true, t, h) == ahtframe::Fault::BadCrc) pegos++;
    }
  }
  CHECK(pegos == total && total == 55);
}

static void testCasosReaisDosGraficos() {
  float t = 7, h = 7;
  uint8_t d[7];
  // 149,8 °C (24/11 03:45Z): com o CRC certo seria "impossível"; com o CRC errado, nem chega a converter.
  frame(rawOfHum(1.0f), rawOfTemp(149.8f), d);
  CHECK(ahtframe::decode(d, true, t, h) == ahtframe::Fault::Implausible);
  d[6] ^= 0x10;
  CHECK(ahtframe::decode(d, true, t, h) == ahtframe::Fault::BadCrc);
  // −29,6 °C (05/11 08:15Z)
  frame(rawOfHum(40.0f), rawOfTemp(-29.6f), d);
  CHECK(ahtframe::decode(d, true, t, h) == ahtframe::Fault::Implausible);
  // 0 % de umidade (resposta toda zerada com o CRC dela)
  std::memset(d, 0, 6);
  d[0] = 0x18;
  d[6] = ahtframe::crc8(d, 6);
  CHECK(ahtframe::decode(d, true, t, h) == ahtframe::Fault::Implausible);
  CHECK(t == 7 && h == 7);  // nada escrito quando falha
}

static void testLimitesDaFaixa() {
  CHECK(ahtframe::airPlausible(-20.0f, 50.0f));
  CHECK(ahtframe::airPlausible(70.0f, 100.0f));
  CHECK(!ahtframe::airPlausible(-20.01f, 50.0f));
  CHECK(!ahtframe::airPlausible(70.01f, 50.0f));
  CHECK(!ahtframe::airPlausible(25.0f, 0.0f));
  CHECK(ahtframe::airPlausible(25.0f, 0.01f));
  CHECK(!ahtframe::airPlausible(25.0f, 100.01f));
  CHECK(!ahtframe::airPlausible(NAN, 50.0f));
  CHECK(!ahtframe::airPlausible(25.0f, NAN));
}

static void testOcupadoESemCrc() {
  uint8_t d[7];
  frame(rawOfHum(60.0f), rawOfTemp(22.0f), d, 0x9C);  // bit 7 = ainda medindo
  float t = 0, h = 0;
  CHECK(ahtframe::decode(d, true, t, h) == ahtframe::Fault::Busy);
  frame(rawOfHum(60.0f), rawOfTemp(22.0f), d);
  d[6] = 0x00;  // AHT10 (sem CRC) com AHT_CRC_CHECK = 0: só a faixa vale
  CHECK(ahtframe::decode(d, false, t, h) == ahtframe::Fault::Ok);
  CHECK(ahtframe::decode(d, true, t, h) == ahtframe::Fault::BadCrc);
  CHECK(std::strcmp(ahtframe::faultName(ahtframe::Fault::BadCrc), "crc") == 0);
  CHECK(std::strcmp(ahtframe::faultName(ahtframe::Fault::Implausible), "impossivel") == 0);
}

int main() {
  testCrcVetoresConhecidos();
  testLeituraBoa();
  testCadaBitTrocadoEhPego();
  testCasosReaisDosGraficos();
  testLimitesDaFaixa();
  testOcupadoESemCrc();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail == 0 ? 0 : 1;
}
