// Barramento I2C falso (test_host/health): aparelhos presentes, barramento morto, SDA preso,
// e um AHT programável (ocupado para sempre, leitura que falha, bytes de medida).
#pragma once
#include <cstdint>
#include <cstddef>
#include <vector>
struct FakeBus {
  bool oled = true, rtc = true, aht = true;
  bool dead = false;            // nenhum aparelho responde (barramento preso)
  int sdaStuckPulses = 0;       // SDA preso: solta depois de N pulsos no SCL (0 = livre)
  bool fixedByRecovery = true;  // a recuperação (end+pulsos+begin) cura o "dead"
  // AHT
  int ahtBusyReads = 3;         // quantas leituras de status respondem "ocupado"
  bool ahtBusyForever = false;
  bool ahtStatusReadFails = false;
  bool ahtCalibrated = true;
  uint8_t ahtData[6] = {0x1C, 0x80, 0x00, 0x08, 0x00, 0x00};
  // v5.35.3 (FW-AHT-ZERO-01): o 7º byte é o CRC-8 do AHT20 (calculado pelo teste); ahtBadCrcReads = quantas
  // leituras de 7 bytes chegam com o CRC trocado (ruído passageiro); ahtBadCrcForever = todas.
  int ahtBadCrcReads = 0;
  bool ahtBadCrcForever = false;
  int ahtDataReads = 0;
  // v5.31.0 (SENS-01): BMP280 falso, modelo de registradores (ponteiro + leitura sequencial)
  uint8_t bmpAddr = 0;          // 0 = sem barômetro; 0x76 ou 0x77
  uint8_t bmpChipId = 0x58;
  uint8_t bmpCalib[24] = {0};
  uint8_t bmpData[6] = {0};
  uint8_t bmpPtr = 0;
  int bmpMeasuringReads = 1;    // quantas leituras de status respondem "medindo"
  bool bmpMeasuringForever = false;
  bool bmpReadFails = false;    // toda leitura falha
  int bmpMeasLeft = 0, bmpImLeft = 0, bmpResets = 0, bmpForced = 0;
  // contadores
  int ends = 0, begins = 0, pulses = 0, statusReads = 0, triggers = 0, probes = 0;
  int sclLevel = 1, sdaLevel = 1;
  std::vector<uint8_t> rx;
  uint8_t txAddr = 0;
  std::vector<uint8_t> tx;
};
extern FakeBus g_bus;
class TwoWire {
 public:
  void beginTransmission(uint8_t a) { g_bus.txAddr = a; g_bus.tx.clear(); }
  size_t write(const uint8_t* b, size_t n) { g_bus.tx.insert(g_bus.tx.end(), b, b + n); return n; }
  size_t write(uint8_t b) { g_bus.tx.push_back(b); return 1; }  // v5.31.0
  uint8_t endTransmission();
  uint8_t endTransmission(bool) { return endTransmission(); }   // v5.31.0: repeated start
  uint8_t requestFrom(uint8_t addr, uint8_t n);
  int available() { return static_cast<int>(g_bus.rx.size()); }
  int read() { if (g_bus.rx.empty()) return -1; int v = g_bus.rx.front(); g_bus.rx.erase(g_bus.rx.begin()); return v; }
  bool end() { g_bus.ends++; return true; }
  bool begin(int, int, uint32_t = 0) {
    g_bus.begins++;
    if (g_bus.fixedByRecovery && g_bus.ends > 0) g_bus.dead = false;
    return true;
  }
};
extern TwoWire Wire;
