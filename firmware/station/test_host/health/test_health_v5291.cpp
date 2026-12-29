/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/test_host/health/test_health_v5291.cpp
 * REVISÃO: 2026-12-08 UTC (v5.31.0: BMP280, falha por canal e bateria — t32..t44; v5.29.1)
 * PROPÓSITO: Testes no PC (g++, sem a placa) do supervisor de saúde da v5.29.1:
 *   - regras puras (core/health_rules.h): recuperação do I2C, série de travamentos, mínimo de RAM,
 *     conversão do AHT igual à da Adafruit_AHTX0 2.0.5;
 *   - o hal/i2c_bus.cpp REAL contra um barramento falso: AHT ocupado para sempre e leitura que
 *     falha (a biblioteca travava; aqui tem prazo), recuperação com 9 pulsos, espera crescente;
 *   - core/telemetry_json.h com o ArduinoJson REAL: 2 casas e corte que cabe na linha do cartão.
 * COMO RODAR: bash firmware/test_host/health/rodar_testes.sh
 * ===================================================================================
 */
#include <Arduino.h>
#include <Wire.h>
#include <atomic>
#include <cstdarg>
#include <cstring>
#include <string>
#include <vector>
#include "config/app_config.h"
#include "config/board_pins.h"
#include "core/battery_math.h"
#include "core/bmp280_math.h"
#include "core/health_rules.h"
#include "core/telemetry_json.h"
#include "core/url_parts.h"
#include "core/ota_wifi_policy.h"
#include "hal/i2c_bus.h"
#include "hal/oled_display.h"
#include "tasks/rtos_sync.h"

// ------------------------------- ambiente falso -------------------------------
uint64_t g_fakeUs = 1000000ULL;  // começa em 1 s (msNow() != 0)
int g_semBusy = 0;
FakeBus g_bus;
TwoWire Wire;
volatile bool g_ahtOk = false;
volatile bool g_bmpOk = false;  // v5.31.0
SemaphoreHandle_t i2cMutex = reinterpret_cast<void*>(1);
Adafruit_SSD1306 display(128, 64, &Wire, -1);
static std::vector<std::string> g_logs;

void logPrintFormatted(const char* level, const char* fmt, ...) {
  char buf[512];
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  g_logs.push_back(std::string(level) + " " + buf);
}

static bool present(uint8_t a) {
  if (g_bus.dead) return false;
  return (a == I2C_ADDR_OLED && g_bus.oled) || (a == I2C_ADDR_RTC && g_bus.rtc) || (a == I2C_ADDR_AHT && g_bus.aht) ||
         (g_bus.bmpAddr != 0 && a == g_bus.bmpAddr);
}
static int s_ahtBusyLeft = 0;
uint8_t TwoWire::endTransmission() {
  if (g_bus.tx.empty()) g_bus.probes++;
  if (!present(g_bus.txAddr)) return g_bus.dead ? 5 : 2;
  if (g_bus.txAddr == I2C_ADDR_AHT && !g_bus.tx.empty() && g_bus.tx[0] == 0xAC) {
    g_bus.triggers++;
    s_ahtBusyLeft = g_bus.ahtBusyReads;
  }
  if (g_bus.txAddr == I2C_ADDR_AHT && !g_bus.tx.empty() && g_bus.tx[0] == 0xBA) s_ahtBusyLeft = 1;
  if (g_bus.bmpAddr != 0 && g_bus.txAddr == g_bus.bmpAddr && !g_bus.tx.empty()) {   // v5.31.0
    if (g_bus.bmpReadFails) return 2;
    g_bus.bmpPtr = g_bus.tx[0];
    if (g_bus.tx.size() >= 2) {
      if (g_bus.tx[0] == 0xE0 && g_bus.tx[1] == 0xB6) { g_bus.bmpResets++; g_bus.bmpImLeft = 1; }
      if (g_bus.tx[0] == 0xF4 && (g_bus.tx[1] & 0x03) == 0x01) { g_bus.bmpForced++; g_bus.bmpMeasLeft = g_bus.bmpMeasuringReads; }
    }
  }
  return 0;
}
uint8_t TwoWire::requestFrom(uint8_t addr, uint8_t n) {
  g_bus.rx.clear();
  if (!present(addr)) return 0;
  if (g_bus.bmpAddr != 0 && addr == g_bus.bmpAddr) {   // v5.31.0
    if (g_bus.bmpReadFails) return 0;
    for (uint8_t i = 0; i < n; i++) {
      uint8_t r = static_cast<uint8_t>(g_bus.bmpPtr + i), v = 0;
      if (r == 0xD0) v = g_bus.bmpChipId;
      else if (r == 0xF3) {
        if (g_bus.bmpMeasuringForever || g_bus.bmpMeasLeft > 0) { v |= 0x08; if (g_bus.bmpMeasLeft > 0) g_bus.bmpMeasLeft--; }
        if (g_bus.bmpImLeft > 0) { v |= 0x01; g_bus.bmpImLeft--; }
      } else if (r >= 0x88 && r < 0x88 + 24) v = g_bus.bmpCalib[r - 0x88];
      else if (r >= 0xF7 && r < 0xF7 + 6) v = g_bus.bmpData[r - 0xF7];
      g_bus.rx.push_back(v);
    }
    return n;
  }
  if (addr == I2C_ADDR_AHT && n == 1) {
    g_bus.statusReads++;
    if (g_bus.ahtStatusReadFails) return 0;
    uint8_t st = g_bus.ahtCalibrated ? 0x08 : 0x00;
    if (g_bus.ahtBusyForever || s_ahtBusyLeft > 0) {
      st |= 0x80;
      if (s_ahtBusyLeft > 0) s_ahtBusyLeft--;
    }
    g_bus.rx.push_back(st);
    return 1;
  }
  if (addr == I2C_ADDR_AHT && n == 7) {  // v5.35.3: medida + CRC-8 do AHT20
    g_bus.ahtDataReads++;
    g_bus.rx.assign(g_bus.ahtData, g_bus.ahtData + 6);
    uint8_t crc = ahtframe::crc8(g_bus.ahtData, 6);
    if (g_bus.ahtBadCrcForever || g_bus.ahtBadCrcReads > 0) {
      crc ^= 0x01;
      if (g_bus.ahtBadCrcReads > 0) g_bus.ahtBadCrcReads--;
    }
    g_bus.rx.push_back(crc);
    return 7;
  }
  if (addr == I2C_ADDR_AHT && n == 6) {
    g_bus.rx.assign(g_bus.ahtData, g_bus.ahtData + 6);
    return 6;
  }
  for (uint8_t i = 0; i < n; i++) g_bus.rx.push_back(0);
  return n;
}
void pinMode(int, uint8_t) {}
void digitalWrite(int pin, int v) {
  if (pin == PIN_I2C_SCL) {
    if (g_bus.sclLevel == 0 && v == 1 && g_bus.sdaStuckPulses > 0) {
      g_bus.sdaStuckPulses--;
      g_bus.pulses++;
    } else if (g_bus.sclLevel == 0 && v == 1) {
      g_bus.pulses++;
    }
    g_bus.sclLevel = v;
  } else if (pin == PIN_I2C_SDA) {
    g_bus.sdaLevel = v;
  }
}
int digitalRead(int pin) {
  if (pin == PIN_I2C_SDA) return (g_bus.sdaStuckPulses > 0) ? 0 : g_bus.sdaLevel;
  if (pin == PIN_I2C_SCL) return g_bus.sclLevel;
  return 1;
}

// ------------------------------- mini framework -------------------------------
static int g_checks = 0, g_fails = 0, g_tests = 0;
#define CHECK(cond)                                                                    \
  do {                                                                                 \
    g_checks++;                                                                        \
    if (!(cond)) { g_fails++; printf("  FALHOU linha %d: %s\n", __LINE__, #cond); }    \
  } while (0)
#define TEST(name) static void name(); struct name##_reg { name##_reg() { tests().push_back({#name, name}); } } name##_inst; static void name()
struct T { const char* n; void (*f)(); };
static std::vector<T>& tests() { static std::vector<T> v; return v; }

static void resetBus() {
  g_bus = FakeBus();
  s_ahtBusyLeft = 0;
  g_semBusy = 0;
  g_logs.clear();
}
static bool logHas(const char* frag) {
  for (auto& l : g_logs) if (l.find(frag) != std::string::npos) return true;
  return false;
}

// Fórmula copiada de Adafruit_AHTX0::getEvent 2.0.5 (referência)
static void refAht(const uint8_t* data, float& t, float& hm) {
  uint32_t h = data[1]; h <<= 8; h |= data[2]; h <<= 4; h |= data[3] >> 4;
  hm = ((float)h * 100) / 0x100000;
  uint32_t tdata = data[3] & 0x0F; tdata <<= 8; tdata |= data[4]; tdata <<= 8; tdata |= data[5];
  t = ((float)tdata * 200 / 0x100000) - 50;
}

// =============================== regras puras ===============================
TEST(t01_i2c_regra_5_falhas_seguidas) {
  i2chealth::State s;
  uint32_t t = 1000;
  for (int i = 0; i < 4; i++) { CHECK(!i2chealth::onProbe(s, false, t, 5, 30000, 60000, 600000)); t += 2000; }
  CHECK(i2chealth::onProbe(s, false, t, 5, 30000, 60000, 600000));  // 5ª
  CHECK(s.consecFails == 5);
}
TEST(t02_i2c_sucesso_zera) {
  i2chealth::State s;
  for (int i = 0; i < 4; i++) i2chealth::onProbe(s, false, 1000 + i * 2000, 5, 30000, 60000, 600000);
  CHECK(!i2chealth::onProbe(s, true, 9000, 5, 30000, 60000, 600000));
  CHECK(s.consecFails == 0 && s.firstFailMs == 0);
  CHECK(!i2chealth::onProbe(s, false, 11000, 5, 30000, 60000, 600000));  // série nova
}
TEST(t03_i2c_regra_30s_com_sondagens_espacadas) {
  i2chealth::State s;
  CHECK(!i2chealth::onProbe(s, false, 1000, 5, 30000, 60000, 600000));
  CHECK(!i2chealth::onProbe(s, false, 11000, 5, 30000, 60000, 600000));
  CHECK(!i2chealth::onProbe(s, false, 21000, 5, 30000, 60000, 600000));
  CHECK(i2chealth::onProbe(s, false, 31000, 5, 30000, 60000, 600000));  // 30 s falhando
}
TEST(t04_i2c_espera_crescente_e_teto) {
  CHECK(i2chealth::backoffMs(0, 60000, 600000) == 60000);
  CHECK(i2chealth::backoffMs(1, 60000, 600000) == 60000);
  CHECK(i2chealth::backoffMs(2, 60000, 600000) == 120000);
  CHECK(i2chealth::backoffMs(3, 60000, 600000) == 240000);
  CHECK(i2chealth::backoffMs(4, 60000, 600000) == 480000);
  CHECK(i2chealth::backoffMs(5, 60000, 600000) == 600000);
  CHECK(i2chealth::backoffMs(60000, 60000, 600000) == 600000);
}
TEST(t05_i2c_contador_vira_sem_estourar) {
  i2chealth::State s;
  s.consecFails = 0xFFFF;
  s.firstFailMs = 5;
  i2chealth::onProbe(s, false, 0xFFFFFFF0u, 5, 30000, 60000, 600000);
  CHECK(s.consecFails == 0xFFFF);
  // relógio deu a volta (49 dias): a diferença sem sinal continua certa
  i2chealth::State r;
  CHECK(!i2chealth::onProbe(r, false, 0xFFFFF000u, 5, 30000, 60000, 600000));
  CHECK(i2chealth::onProbe(r, false, 0xFFFFF000u + 31000u, 5, 30000, 60000, 600000));
}
TEST(t06_crashloop_serie) {
  uint8_t s = 0;
  s = crashloop::nextStreak(s, true);  CHECK(s == 1);
  s = crashloop::nextStreak(s, false); CHECK(s == 1);  // ligar na tomada não zera (só 3 min de uso)
  s = crashloop::nextStreak(s, true);  CHECK(s == 2);  CHECK(!crashloop::safeModeOn(s, 3));
  s = crashloop::nextStreak(s, true);  CHECK(s == 3);  CHECK(crashloop::safeModeOn(s, 3));
  CHECK(crashloop::nextStreak(255, true) == 255);
  CHECK(!crashloop::safeModeOn(200, 0));  // limite 0 = desligado
}
TEST(t07_heapwatch_degrau_de_1KB) {
  CHECK(heapwatch::shouldLogNewMin(0, 60000, 1024));      // 1º do boot
  CHECK(!heapwatch::shouldLogNewMin(60000, 59500, 1024)); // caiu só 500 B
  CHECK(heapwatch::shouldLogNewMin(60000, 58976, 1024));  // caiu 1024 B
  CHECK(!heapwatch::shouldLogNewMin(60000, 61000, 1024)); // mínimo não sobe
}
TEST(t08_aht_conversao_igual_a_adafruit) {
  uint32_t x = 12345;
  for (int i = 0; i < 20000; i++) {
    uint8_t d[6];
    for (int k = 0; k < 6; k++) { x = x * 1103515245u + 12345u; d[k] = static_cast<uint8_t>(x >> 16); }
    float t1, h1, t2, h2;
    aht::convert(d, t1, h1);
    refAht(d, t2, h2);
    if (t1 != t2 || h1 != h2) { CHECK(false); break; }
  }
  uint8_t mid[6] = {0x1C, 0x80, 0x00, 0x08, 0x00, 0x00};
  float t, h;
  aht::convert(mid, t, h);
  CHECK(h == 50.0f && t == 50.0f);
  CHECK(true);
}

// ========================= i2c_bus.cpp real (AHT com prazo) =========================
TEST(t09_aht_leitura_normal) {
  resetBus();
  float t = 0, h = 0;
  CHECK(ahtReadLocked(t, h));
  CHECK(t == 50.0f && h == 50.0f);
  CHECK(g_bus.triggers == 1);
}
// v5.35.3 (FW-AHT-ZERO-01, TA-58): 7 bytes com CRC; CRC errado relê o MESMO resultado sem medir de novo.
TEST(t09b_aht_crc_errado_uma_vez_rele_sem_medir_de_novo) {
  resetBus();
  g_bus.ahtBadCrcReads = 1;
  float t = 0, h = 0;
  ahtframe::Fault why = ahtframe::Fault::Bus;
  CHECK(ahtReadLocked(t, h, &why));
  CHECK(why == ahtframe::Fault::Ok && t == 50.0f && h == 50.0f);
  CHECK(g_bus.triggers == 1 && g_bus.ahtDataReads == 2);
}
TEST(t09c_aht_crc_sempre_errado_descarta) {
  resetBus();
  g_bus.ahtBadCrcForever = true;
  float t = 7, h = 7;
  ahtframe::Fault why = ahtframe::Fault::Ok;
  CHECK(!ahtReadLocked(t, h, &why));
  CHECK(why == ahtframe::Fault::BadCrc);
  CHECK(t == 7 && h == 7);  // nada escrito: a tarefa manda 0/0 com aht_ok = false
  CHECK(g_bus.ahtDataReads == 1 + static_cast<int>(AHT_CRC_REREADS));
}
TEST(t09d_aht_valor_impossivel_com_crc_certo_descarta) {
  resetBus();
  // 149,8 °C e ~1 % (24/11/2026 03:45Z): temperatura bruta 0xFFC4F, umidade bruta 0x028F5
  const uint8_t d[6] = {0x1C, 0x02, 0x8F, 0x5F, 0xFC, 0x4F};
  memcpy(g_bus.ahtData, d, 6);
  float t = 0, h = 0;
  ahtframe::Fault why = ahtframe::Fault::Ok;
  CHECK(!ahtReadLocked(t, h, &why));
  CHECK(why == ahtframe::Fault::Implausible);
  CHECK(g_bus.ahtDataReads == 1);  // CRC certo: não relê
}
TEST(t09e_aht_falha_de_barramento_diz_o_motivo) {
  resetBus();
  g_bus.aht = false;
  float t = 0, h = 0;
  ahtframe::Fault why = ahtframe::Fault::Ok;
  CHECK(!ahtReadLocked(t, h, &why));
  CHECK(why == ahtframe::Fault::Bus);
  CHECK(!ahtReadLocked(t, h));  // why é opcional
}
TEST(t10_aht_ocupado_para_sempre_desiste_no_prazo) {
  resetBus();
  g_bus.ahtBusyForever = true;
  uint32_t t0 = millis();
  float t = 0, h = 0;
  CHECK(!ahtReadLocked(t, h));
  uint32_t dt = millis() - t0;
  CHECK(dt >= AHT_WAIT_TIMEOUT_MS && dt <= AHT_WAIT_TIMEOUT_MS + 20);  // a biblioteca: para sempre
}
TEST(t11_aht_leitura_de_status_falha_desiste_na_hora) {
  resetBus();
  g_bus.ahtStatusReadFails = true;  // a biblioteca lia 0xFF = "ocupado" e ficava presa
  uint32_t t0 = millis();
  float t = 0, h = 0;
  CHECK(!ahtReadLocked(t, h));
  CHECK(millis() - t0 < 5);
  CHECK(g_bus.statusReads == 1);
}
TEST(t12_aht_begin) {
  resetBus();
  CHECK(ahtBeginLocked());
  resetBus();
  g_bus.aht = false;
  CHECK(!ahtBeginLocked());
  resetBus();
  g_bus.ahtCalibrated = false;
  CHECK(!ahtBeginLocked());
  resetBus();
  g_bus.ahtBusyForever = true;
  uint32_t t0 = millis();
  CHECK(!ahtBeginLocked());
  CHECK(millis() - t0 <= 20 + 20 + AHT_WAIT_TIMEOUT_MS + 20);
}

// ====================== i2c_bus.cpp real (saúde do barramento) ======================
// i2c_bus.cpp guarda estado estático: os testes abaixo rodam em sequência, com o tempo andando.
TEST(t13_boot_anota_aparelhos_e_sondagem_limitada) {
  resetBus();
  i2cBusInit();
  CHECK(logHas("OLED=1 RTC=1 AHT=1"));
  int p0 = g_bus.probes;
  i2cHealthTick("t");
  i2cHealthTick("t");  // mesma janela de 2 s: não sonda de novo
  CHECK(g_bus.probes - p0 == 1);  // RTC respondeu: 1 sondagem basta
  delay(2000);
  i2cHealthTick("t");
  CHECK(g_bus.probes - p0 == 2);
  CHECK(g_i2cErrors.load() == 0);
}
TEST(t14_mutex_ocupado_pula) {
  delay(2000);
  int p0 = g_bus.probes;
  g_semBusy = 1;
  i2cHealthTick("t");
  g_semBusy = 0;
  CHECK(g_bus.probes == p0);
}
TEST(t15_barramento_preso_recupera_na_5a_falha_com_9_pulsos) {
  g_bus.dead = true;
  g_bus.sdaStuckPulses = 9;
  g_bus.fixedByRecovery = true;
  uint32_t gen0 = g_i2cGeneration.load();
  int oled0 = display.beginCalls;
  for (int i = 0; i < 4; i++) { delay(2000); i2cHealthTick("t"); }
  CHECK(g_i2cRecoveries.load() == 0);
  CHECK(g_i2cErrors.load() == 4);
  delay(2000);
  i2cHealthTick("t");  // a recuperação "conserta" o barramento falso ao reiniciar o Wire
  CHECK(g_i2cErrors.load() == 5);
  CHECK(g_i2cRecoveries.load() == 1);
  CHECK(g_bus.ends == 1 && g_bus.begins == 1);
  CHECK(g_bus.pulses == 9);
  CHECK(g_i2cGeneration.load() == gen0 + 1);
  CHECK(display.beginCalls == oled0 + 1);
  CHECK(!display.lastPeriphBegin && !display.lastReset);  // não reinicia o Wire nem o pino de reset
  CHECK(logHas("[I2C][RECOVERY]"));
}
TEST(t16_recuperacao_que_nao_resolve_espera_cada_vez_mais) {
  // barramento continua morto depois da recuperação (precisa de intervenção física)
  g_bus.dead = true;
  g_bus.fixedByRecovery = false;
  std::vector<uint32_t> at;
  uint32_t start = millis();
  uint32_t last = g_i2cRecoveries.load();
  for (int i = 0; i < 1200; i++) {  // 40 min de sondagens a cada 2 s
    delay(2000);
    i2cHealthTick("t");
    if (g_i2cRecoveries.load() != last) { last = g_i2cRecoveries.load(); at.push_back(millis() - start); }
  }
  CHECK(at.size() >= 5);
  for (size_t i = 1; i < at.size(); i++) {
    uint32_t gap = at[i] - at[i - 1];
    uint32_t expect = i2chealth::backoffMs(static_cast<uint16_t>(i), 60000, 600000);
    if (gap + 2000 < expect || gap > expect + 2000) { printf("  gap[%zu]=%u esperado~%u\n", i, gap, expect); CHECK(false); }
  }
  CHECK(at.size() < 12);  // nada de martelar o barramento
}
TEST(t17_barramento_volta_zera_tudo) {
  g_bus.dead = false;
  delay(2000);
  uint32_t rec0 = g_i2cRecoveries.load();
  i2cHealthTick("t");
  CHECK(logHas("respondeu de novo"));
  for (int i = 0; i < 10; i++) { delay(2000); i2cHealthTick("t"); }
  CHECK(g_i2cRecoveries.load() == rec0);
}

// =================== telemetry_json.h com o ArduinoJson real ===================
static void buildTypical(JsonDocument& doc, char* tid, char* boot, int extraCounters) {
  doc.clear();
  doc["device_id"] = "ESP32-AgroSmart-Station-V5";
  doc["timestamp"] = 1796000000u;
  doc["telemetry_seq"] = 245123u;
  doc["telemetry_id"] = tid;
  JsonObject s = doc.createNestedObject("sensors");
  teljson::setFixed2(s, "air_temp", roundf(27.3123f * 100) / 100);
  teljson::setFixed2(s, "air_humidity", roundf(61.2f * 100) / 100);
  s["soil_moisture"] = 43;
  teljson::setFixed2(s, "uv_index", roundf(0.4213f * 100) / 100);
  JsonObject y = doc.createNestedObject("sys");
  y["fw"] = "5.29.1"; y["part"] = "app1"; y["health"] = "ok"; y["boot_id"] = boot;
  y["uptime_s"] = 86400; y["heap"] = 88000; y["heap_min"] = 18800; y["valve_state"] = 0;
  y["pending_bytes"] = 0; y["session_seq"] = 12;
  for (const char* k : teljson::TRIM_ORDER) y[k] = 4000000000u;  // contadores enormes
  for (int i = 0; i < extraCounters; i++) {
    char key[24];
    snprintf(key, sizeof(key), "x_extra_%02d", i);
    y[std::string(key)] = 4000000000u;  // copia a chave
  }
}
TEST(t18_dois_casas_e_buffer_copiado) {
  StaticJsonDocument<512> doc;
  JsonObject o = doc.to<JsonObject>();
  teljson::setFixed2(o, "a", 27.30999947f);
  teljson::setFixed2(o, "b", 0.0f);
  teljson::setFixed2(o, "c", -0.004f);
  char junk[64];
  memset(junk, 'Z', sizeof(junk));  // reaproveita a pilha: se fosse ponteiro, sujaria
  (void)junk;
  std::string out;
  serializeJson(doc, out);
  CHECK(out == "{\"a\":27.31,\"b\":0.00,\"c\":-0.00}");
  StaticJsonDocument<128> d2;
  JsonObject o2 = d2.to<JsonObject>();
  teljson::setFixed2(o2, "nan", NAN);  // valor inválido: comportamento antigo
  std::string o2s;
  serializeJson(d2, o2s);
  CHECK(o2s.find("27.31") == std::string::npos);
  CHECK(o2s.find("\"nan\":") != std::string::npos);
}
TEST(t19_corte_cabe_na_linha_e_preserva_o_essencial) {
  DynamicJsonDocument doc(8192);
  char tid[80] = "ESP32-AgroSmart-Station-V5:1796000000:245123";
  char boot[17] = "ABCDEF0123456789";
  buildTypical(doc, tid, boot, 20);
  size_t before = measureJson(doc);
  CHECK(before > PENDING_LINE_MAX);
  uint8_t n = teljson::trimToFit(doc, PENDING_LINE_MAX);
  CHECK(n > 0);
  doc["sys"]["tel_trim"] = n;
  CHECK(measureJson(doc) <= PENDING_LINE_MAX);
  JsonObject y = doc["sys"];
  CHECK(!y.containsKey("disp_tap_ign"));   // o menos útil sai primeiro (v5.30.4)
  for (const char* k : {"fw", "part", "health", "boot_id", "uptime_s", "heap", "heap_min", "valve_state",
                        "pending_bytes", "session_seq", "tel_trim"}) {
    CHECK(y.containsKey(k));
  }
  CHECK(doc["sensors"]["air_temp"].is<float>() || doc["sensors"].containsKey("air_temp"));
  CHECK(doc.containsKey("telemetry_id"));
}
TEST(t19b_corte_tira_so_o_necessario) {
  DynamicJsonDocument doc(8192);
  char tid[80] = "ESP32-AgroSmart-Station-V5:1796000000:245123";
  char boot[17] = "ABCDEF0123456789";
  int extras = 0;
  do { buildTypical(doc, tid, boot, extras++); } while (measureJson(doc) <= PENDING_LINE_MAX && extras < 60);
  size_t before = measureJson(doc);
  CHECK(before > PENDING_LINE_MAX && before < PENDING_LINE_MAX + 40);  // passou só um pouco
  uint8_t n = teljson::trimToFit(doc, PENDING_LINE_MAX);
  size_t total = sizeof(teljson::TRIM_ORDER) / sizeof(teljson::TRIM_ORDER[0]);
  CHECK(n > 0 && n < total / 2);
  JsonObject y = doc["sys"];
  CHECK(y.containsKey("pending_off") && y.containsKey("tel_resent"));  // os mais úteis ficam
  CHECK(!y.containsKey(teljson::TRIM_ORDER[0]));
  CHECK(measureJson(doc) + teljson::TRIM_MARK_BYTES <= PENDING_LINE_MAX);
}
TEST(t20_linha_que_ja_cabe_nao_muda) {
  DynamicJsonDocument doc(8192);
  char tid[80] = "x";
  char boot[17] = "ABCDEF0123456789";
  buildTypical(doc, tid, boot, 0);
  JsonObject y = doc["sys"];
  for (const char* k : teljson::TRIM_ORDER) y.remove(k);
  size_t before = measureJson(doc);
  CHECK(before < PENDING_LINE_MAX);
  CHECK(teljson::trimToFit(doc, PENDING_LINE_MAX) == 0);
  CHECK(measureJson(doc) == before);
}
TEST(t21_sem_sys_nao_corta) {
  DynamicJsonDocument doc(4096);
  std::string big(1700, 'a');
  doc["blob"] = big;
  CHECK(teljson::trimToFit(doc, PENDING_LINE_MAX) == 0);  // o chamador recusa como antes
}

// ---- v5.30.0 (FW-07): sensor de temperatura/umidade congelado ----
TEST(t22_sensor_congelado_so_depois_do_prazo) {
  sensorwatch::State s;
  const uint32_t H = 6u * 3600u * 1000u;
  CHECK(!sensorwatch::update(s, true, 23.43f, 61.20f, 1000, H));
  CHECK(!sensorwatch::update(s, true, 23.43f, 61.20f, 1000 + H - 1, H));  // ainda dentro do prazo
  CHECK(sensorwatch::update(s, true, 23.43f, 61.20f, 1000 + H, H));       // 6 h iguais: congelado
  CHECK(sensorwatch::update(s, false, 0.0f, 0.0f, 1000 + H + 5, H));       // leitura falha não muda nada
  CHECK(!sensorwatch::update(s, true, 23.44f, 61.20f, 1000 + H + 9, H));   // mudou 0,01: voltou
}
TEST(t23_umidade_100_sozinha_nao_e_congelamento) {
  sensorwatch::State s;
  const uint32_t H = 1000;
  sensorwatch::update(s, true, 20.10f, 100.0f, 0, H);
  CHECK(!sensorwatch::update(s, true, 20.30f, 100.0f, 5000, H));  // umidade 100% mas a temperatura anda
  CHECK(!sensorwatch::update(s, true, 20.50f, 100.0f, 9000, H));
}
TEST(t23b_so_a_umidade_mudando_tambem_e_sensor_vivo) {
  sensorwatch::State s;
  const uint32_t H = 1000;
  sensorwatch::update(s, true, 22.00f, 50.0f, 0, H);
  CHECK(!sensorwatch::update(s, true, 22.00f, 51.0f, 5000, H));  // temperatura parada, umidade anda
  CHECK(!sensorwatch::update(s, true, 22.00f, 52.0f, 9000, H));
}
TEST(t24_congelado_atravessa_o_estouro_do_millis) {
  sensorwatch::State s;
  const uint32_t H = 10000;
  sensorwatch::update(s, true, 1.0f, 2.0f, 0xFFFFF000u, H);
  CHECK(sensorwatch::update(s, true, 1.0f, 2.0f, 0xFFFFF000u + H, H));  // passa por 0
}

// ---- v5.30.1 (FW-JSON-2): contador de erro só quando > 0 ----
TEST(t25_setcounter_omite_zero_e_mantem_valor) {
  StaticJsonDocument<512> doc;
  JsonObject sys = doc.createNestedObject("sys");
  teljson::setCounter(sys, "sd_err", 0u);
  teljson::setCounter(sys, "q_full", static_cast<uint32_t>(3));
  teljson::setCounter(sys, "rb_24h", static_cast<uint8_t>(0));
  teljson::setCounter(sys, "btn_fault", 2u);
  CHECK(!sys.containsKey("sd_err"));
  CHECK(!sys.containsKey("rb_24h"));
  CHECK(sys["q_full"].as<uint32_t>() == 3);
  CHECK(sys["btn_fault"].as<unsigned>() == 2);
}
TEST(t26_linha_tipica_cabe_com_folga) {
  // Linha típica medida em 07/12 (5.30.0): os mesmos campos, contadores zerados via setCounter.
  StaticJsonDocument<2048> doc;
  doc["device_id"] = "ESP32-AgroSmart-Station-V5";
  doc["timestamp"] = 1796672596u; doc["telemetry_seq"] = 245469u;
  doc["telemetry_id"] = "ESP32-AgroSmart-Station-V5:1796672596:245469";
  JsonObject s = doc.createNestedObject("sensors");
  teljson::setFixed2(s, "air_temp", 22.41f); teljson::setFixed2(s, "air_humidity", 71.21f);
  s["soil_moisture"] = 0; s["soil_raw"] = 3470; s["soil_fault"] = false; s["light_level"] = 5;
  s["rain_raw"] = 4095; s["rain_pct"] = 0; s["rain_detected"] = false; teljson::setFixed2(s, "uv_index", 0.0f);
  JsonObject y = doc.createNestedObject("sys");
  y["fw"] = "5.30.1"; y["part"] = "app1"; y["schema"] = 3; y["health"] = "ok"; y["uptime_s"] = 798; y["heap"] = 45784;
  y["rssi"] = -75; y["boot_id"] = "9BC9FA5D07A6B5B2"; y["boot_count"] = 2439; y["session_seq"] = 1;
  y["reset_reason"] = "sw_reset"; y["ts_source"] = "rtc"; y["tele_int_ms"] = 30000; y["soil_dry"] = 3000;
  y["soil_wet"] = 1200; y["wifi_disc"] = 0; y["mqtt_reconn"] = 0; y["aht_err"] = 0;
  const char* zeros[] = {"rain_interlocks", "ack_drops", "cmd_rejected", "ack_evicted", "ack_repaired",
                         "ack_write_fail", "ack_besteffort", "ack_abandoned", "telemetry_dropped", "sd_err",
                         "corrupt_lines", "csv_err", "sd_del_err", "sd_torn", "q_full", "sd_repair", "sd_lost",
                         "sd_vfail", "rb_24h", "btn_fault"};
  for (const char* k : zeros) teljson::setCounter(y, k, 0u);
  y["ack_outbox_pending"] = 0; y["ack_outbox_used"] = 1; y["ack_outbox_fault"] = false; y["flood_rejects"] = 0;
  y["nvs_free"] = 310; y["sd_ok"] = true; y["rtc_ok"] = true; y["aht_ok"] = true; y["soil_fault"] = false;
  y["sd_boot_try"] = 1; y["heap_min"] = 20048; y["heap_blk"] = 34804; y["heap_min_up"] = 15;
  y["sd_free_mb"] = 229; y["sd_used_pct"] = 3; y["hist_days"] = 158; y["hist_del"] = 51;
  y["valve_state"] = 1; y["valve_remaining_s"] = 600; y["battery_present"] = false; y["disp"] = 0;
  y["disp_def"] = 0; y["disp_left_s"] = 0; y["btn_min"] = 1; y["tel_unconf"] = 5; y["tel_resent"] = 14;
  y["pending_bytes"] = 0; y["pending_off"] = 133066; y["pending_seg_r"] = 2; y["pending_seg_w"] = 2;
  size_t n = measureJson(doc);
  printf("    linha tipica v5.30.1 (valvula ligada): %u B\n", static_cast<unsigned>(n));
  CHECK(n < 1250);                                   // antes: ~1.470 B
  CHECK(teljson::trimToFit(doc, 1500) == 0);         // nada cortado
  CHECK(y.containsKey("flood_rejects"));             // o site usa este campo como marcador
}

// v5.30.4: t27, t28 e t32 (fila do display, core/display_event_queue.h) saíram junto com a fila,
// substituída pela proteção do botão (core/display_tap_policy.h, test_host/display_tap_host_test.cpp).

// ---- v5.30.1 (FW-OTA-5): nome do servidor da URL do OTA ----
TEST(t29_url_host) {
  char h[64];
  CHECK(urlparts::host("https://bucket.s3.us-east-2.amazonaws.com/fw/5.30.1.bin?X-Amz-Signature=abc", h, sizeof(h)) &&
        strcmp(h, "bucket.s3.us-east-2.amazonaws.com") == 0);
  CHECK(urlparts::host("https://exemplo.com:8443/x", h, sizeof(h)) && strcmp(h, "exemplo.com") == 0);
  CHECK(urlparts::host("https://exemplo.com", h, sizeof(h)) && strcmp(h, "exemplo.com") == 0);
  CHECK(!urlparts::host("ftp://exemplo.com/x", h, sizeof(h)));
  CHECK(!urlparts::host("https:///x", h, sizeof(h)));
  CHECK(!urlparts::host("https://user@exemplo.com/", h, sizeof(h)));   // nunca userinfo
  char tiny[5];
  CHECK(!urlparts::host("https://exemplo.com/", tiny, sizeof(tiny)));  // não cabe: recusa, sem cortar
  CHECK(!urlparts::host(nullptr, h, sizeof(h)));
}

// ---- v5.30.2 (FW-MEM-4): espera do Wi-Fi no OTA sem religar o rádio a cada tentativa ----
TEST(t30_ota_wifi_espera_reassocia_e_reinicia_uma_vez) {
  const uint32_t L = 20000, R = 45000;
  CHECK(otawifi::next(0, false, false, L, R) == otawifi::Wait);
  CHECK(otawifi::next(19999, false, false, L, R) == otawifi::Wait);
  CHECK(otawifi::next(20000, false, false, L, R) == otawifi::Reassociate);
  CHECK(otawifi::next(30000, true, false, L, R) == otawifi::Wait);          // reassociação 1x por espera
  CHECK(otawifi::next(45000, true, false, L, R) == otawifi::RestartRadio);
  CHECK(otawifi::next(59000, true, true, L, R) == otawifi::Wait);           // reinício 1x por OTA
  CHECK(otawifi::next(45000, false, true, L, R) == otawifi::Reassociate);    // próxima espera: só reassocia
}
TEST(t31_ota_wifi_simula_7_tentativas_sem_roteador) {
  // 7 esperas de 60 s (como em 07/12): até a 5.30.1 eram 7 reinícios do rádio; agora 1.
  int restarts = 0, reassoc = 0;
  bool used = false;
  for (int attempt = 0; attempt < 7; attempt++) {
    bool light = false;
    for (uint32_t el = 0; el < 60000; el += 250) {
      otawifi::Action a = otawifi::next(el, light, used, 20000, 45000);
      if (a == otawifi::Reassociate) { light = true; reassoc++; }
      if (a == otawifi::RestartRadio) { used = true; light = true; restarts++; }
    }
  }
  CHECK(restarts == 1);
  CHECK(reassoc == 7);   // 1 por espera (na 1a, aos 20 s, antes do reinício aos 45 s)
}

// ---- v5.31.0 (SENS-01): BMP280 — matemática com o exemplo da folha de dados (BST-BMP280-DS001 3.12) ----
static void fillDatasheetBmp() {
  const uint16_t cal[12] = {27504, 26435, static_cast<uint16_t>(-1000), 36477, static_cast<uint16_t>(-10685), 3024,
                            2855, 140, static_cast<uint16_t>(-7), 15500, static_cast<uint16_t>(-14600), 6000};
  for (int i = 0; i < 12; i++) { g_bus.bmpCalib[2 * i] = cal[i] & 0xFF; g_bus.bmpCalib[2 * i + 1] = cal[i] >> 8; }
  const uint8_t d[6] = {0x65, 0x5A, 0xC0, 0x7E, 0xED, 0x00};  // adc_P = 415148, adc_T = 519888
  for (int i = 0; i < 6; i++) g_bus.bmpData[i] = d[i];
}

TEST(t32_bmp_compensacao_igual_folha_de_dados) {
  resetBus(); fillDatasheetBmp();
  bmp280::Calib c;
  CHECK(bmp280::parseCalib(g_bus.bmpCalib, c));
  CHECK(c.T1 == 27504 && c.T3 == -1000 && c.P1 == 36477 && c.P6 == -7 && c.P8 == -14600);
  int32_t aP = 0, aT = 0;
  bmp280::rawFromBytes(g_bus.bmpData, aP, aT);
  CHECK(aP == 415148 && aT == 519888);
  int32_t tFine = 0;
  CHECK(bmp280::compensateT(aT, c, tFine) == 2508);   // 25,08 °C
  CHECK(tFine == 128422);
  uint32_t p = bmp280::compensateP(aP, c, tFine);
  // referência: a fórmula em ponto flutuante da folha de dados (seção 8.1) dá 100653,27 Pa; a inteira
  // de 64 bits dá 25767233/256 = 100653,25 Pa (diferença de 0,01 Pa, arredondamento do Q24.8)
  CHECK(p >= 25767225u && p <= 25767240u);
  float hpa = bmp280::q24_8ToHpa(p);
  CHECK(hpa > 1006.52f && hpa < 1006.54f);
}
TEST(t33_bmp_calibracao_e_faixa_invalidas) {
  uint8_t zero[24] = {0};
  bmp280::Calib c;
  CHECK(!bmp280::parseCalib(zero, c));                   // P1 = 0 dividiria por zero
  CHECK(bmp280::compensateP(415148, c, 128422) == 0);    // e mesmo assim não divide
  uint8_t semP1[24] = {0};
  semP1[0] = 0x70; semP1[1] = 0x6B;                       // T1 ok, P1 = 0
  CHECK(!bmp280::parseCalib(semP1, c));
  CHECK(!bmp280::pressureValidHpa(299.9f) && !bmp280::pressureValidHpa(1100.1f));
  CHECK(bmp280::pressureValidHpa(300.0f) && bmp280::pressureValidHpa(1013.25f));
  const uint8_t semMedida[6] = {0x80, 0x00, 0x00, 0x80, 0x00, 0x00};
  int32_t aP = 0, aT = 0;
  bmp280::rawFromBytes(semMedida, aP, aT);
  CHECK(!bmp280::rawValid(aP, aT));
  CHECK(bmp280::chipIdSupported(0x58) && bmp280::chipIdSupported(0x60) && !bmp280::chipIdSupported(0x55));
  CHECK(bmp280::CTRL_FORCED_X1 == 0x25);
}
TEST(t34_bmp_driver_real_le_pressao_no_0x76) {
  resetBus(); fillDatasheetBmp(); g_bus.bmpAddr = 0x76;
  i2cBusInit();
  CHECK(bmpAddress() == 0x76);
  bool ok = false;
  { ok = bmpBeginLocked(); }
  CHECK(ok);
  CHECK(g_bus.bmpResets == 1);
  float p = 0, tC = 0;
  CHECK(bmpReadLocked(p, tC));
  CHECK(g_bus.bmpForced == 1);
  CHECK(p > 1006.52f && p < 1006.54f);
  CHECK(tC > 25.07f && tC < 25.09f);
}
TEST(t35_bmp_no_0x77_e_ausente) {
  resetBus(); fillDatasheetBmp(); g_bus.bmpAddr = 0x77;
  i2cBusInit();
  CHECK(bmpAddress() == 0x77);
  CHECK(bmpBeginLocked());
  resetBus();               // plaquinha antiga, sem barômetro
  i2cBusInit();
  CHECK(bmpAddress() == 0);
  float p = 0, tC = 0;
  CHECK(!bmpBeginLocked());
  CHECK(!bmpReadLocked(p, tC));
}
TEST(t36_bmp_chip_errado_ou_calibracao_vazia_nao_liga) {
  resetBus(); fillDatasheetBmp(); g_bus.bmpAddr = 0x76; g_bus.bmpChipId = 0x55;
  i2cBusInit();
  CHECK(!bmpBeginLocked());
  resetBus(); g_bus.bmpAddr = 0x76;   // calibração toda zero
  i2cBusInit();
  CHECK(!bmpBeginLocked());
}
TEST(t37_bmp_medindo_para_sempre_desiste_com_prazo) {
  resetBus(); fillDatasheetBmp(); g_bus.bmpAddr = 0x76;
  i2cBusInit();
  CHECK(bmpBeginLocked());
  g_bus.bmpMeasuringForever = true;
  uint64_t t0 = g_fakeUs;
  float p = 0, tC = 0;
  CHECK(!bmpReadLocked(p, tC));
  uint32_t gastoMs = static_cast<uint32_t>((g_fakeUs - t0) / 1000ULL);
  CHECK(gastoMs <= BMP_WAIT_TIMEOUT_MS + 20);   // com prazo, nunca segura o i2cMutex até o watchdog
}
TEST(t38_bmp_leitura_que_falha_e_valor_fora_da_faixa) {
  resetBus(); fillDatasheetBmp(); g_bus.bmpAddr = 0x76;
  i2cBusInit();
  CHECK(bmpBeginLocked());
  g_bus.bmpReadFails = true;
  float p = 0, tC = 0;
  CHECK(!bmpReadLocked(p, tC));
  g_bus.bmpReadFails = false;
  const uint8_t vacuo[6] = {0xFF, 0xFF, 0xF0, 0x7E, 0xED, 0x00};   // pressão bruta máxima = valor absurdo
  for (int i = 0; i < 6; i++) g_bus.bmpData[i] = vacuo[i];
  CHECK(!bmpReadLocked(p, tC));
}
TEST(t39_bmp_conta_na_saude_do_barramento) {
  resetBus(); fillDatasheetBmp(); g_bus.bmpAddr = 0x76; g_bus.oled = false; g_bus.rtc = false; g_bus.aht = false;
  i2cBusInit();   // só o barômetro no barramento: ele sozinho mantém a vigilância ligada
  bool achou = false;
  for (auto& l : g_logs) if (l.find("BMP=0x76") != std::string::npos) achou = true;
  CHECK(achou);
  uint32_t errAntes = g_i2cErrors.load();
  for (int i = 0; i < 5; i++) { g_fakeUs += 3000000ULL; i2cHealthTick("t39"); }
  CHECK(g_i2cErrors.load() == errAntes);   // o barômetro responde: barramento saudável
}

// ---- v5.31.0 (SENS-02): falha por canal ----
TEST(t40_umidade_parada_com_temperatura_variando) {
  sensorwatch::HumState s;
  const uint32_t H = 3600000UL;
  CHECK(!sensorwatch::updateHum(s, true, 20.0f, 63.10f, 0, 6 * H, 24 * H, 99.5f, 1.0f));
  CHECK(!sensorwatch::updateHum(s, true, 23.0f, 63.10f, 5 * H, 6 * H, 24 * H, 99.5f, 1.0f));
  CHECK(sensorwatch::updateHum(s, true, 24.0f, 63.10f, 6 * H, 6 * H, 24 * H, 99.5f, 1.0f));     // 6 h, variou 4 °C
  CHECK(sensorwatch::updateHum(s, false, 0.0f, 0.0f, 7 * H, 6 * H, 24 * H, 99.5f, 1.0f));       // leitura ruim não mexe
  CHECK(!sensorwatch::updateHum(s, true, 24.0f, 63.20f, 8 * H, 6 * H, 24 * H, 99.5f, 1.0f));    // voltou a variar
  sensorwatch::HumState q;   // temperatura parada também (FW-07 cuida): não acusa por canal
  sensorwatch::updateHum(q, true, 20.0f, 50.0f, 0, 6 * H, 24 * H, 99.5f, 1.0f);
  CHECK(!sensorwatch::updateHum(q, true, 20.5f, 50.0f, 7 * H, 6 * H, 24 * H, 99.5f, 1.0f));
}
TEST(t41_umidade_saturada_so_acusa_depois_de_24h) {
  sensorwatch::HumState s;
  const uint32_t H = 3600000UL;
  sensorwatch::updateHum(s, true, 12.0f, 100.0f, 0, 6 * H, 24 * H, 99.5f, 1.0f);
  CHECK(!sensorwatch::updateHum(s, true, 18.0f, 100.0f, 12 * H, 6 * H, 24 * H, 99.5f, 1.0f));  // noite de neblina: ok
  CHECK(sensorwatch::updateHum(s, true, 25.0f, 100.0f, 24 * H, 6 * H, 24 * H, 99.5f, 1.0f));   // dia inteiro em 100%
}
TEST(t42_aht_x_bmp_divergindo) {
  sensorwatch::DriftState s;
  const uint32_t M = 60000UL;
  CHECK(!sensorwatch::updateDrift(s, true, 25.0f, 24.5f, 0, 30 * M, 3.0f));
  CHECK(!sensorwatch::updateDrift(s, true, 30.0f, 25.0f, 1 * M, 30 * M, 3.0f));
  CHECK(!sensorwatch::updateDrift(s, true, 30.0f, 25.0f, 30 * M, 30 * M, 3.0f));   // 29 min
  CHECK(sensorwatch::updateDrift(s, true, 30.0f, 25.0f, 31 * M, 30 * M, 3.0f));
  CHECK(sensorwatch::updateDrift(s, false, 0.0f, 0.0f, 40 * M, 30 * M, 3.0f));
  CHECK(!sensorwatch::updateDrift(s, true, 25.1f, 25.0f, 41 * M, 30 * M, 3.0f));   // concordaram: zera
  CHECK(!sensorwatch::updateDrift(s, true, 20.0f, 25.0f, 42 * M, 30 * M, 3.0f));   // vale nos dois sentidos...
  CHECK(sensorwatch::updateDrift(s, true, 20.0f, 25.0f, 73 * M, 30 * M, 3.0f));    // ...e reconta do zero
}

// ---- v5.31.0 (BAT-01): bateria de reserva ----
TEST(t43_bateria_tensao_presenca_e_porcentagem) {
  CHECK(battery::pinMvToBatteryV(2100, 2.0f) > 4.199f && battery::pinMvToBatteryV(2100, 2.0f) < 4.201f);
  CHECK(battery::pinMvToBatteryV(2100, 0.5f) > 2.099f);                  // razão < 1 vira 1 (nunca "encolhe")
  CHECK(!battery::present(0.12f, 2.5f) && battery::present(3.7f, 2.5f));
  CHECK(battery::percent(4.20f, 3.30f, 4.20f) == 100 && battery::percent(3.30f, 3.30f, 4.20f) == 0);
  CHECK(battery::percent(3.75f, 3.30f, 4.20f) == 50);
  CHECK(battery::percent(3.755f, 3.30f, 4.20f) == 51);   // arredonda (50,56%)
  CHECK(battery::percent(5.0f, 3.30f, 4.20f) == 100 && battery::percent(1.0f, 3.30f, 4.20f) == 0);
  CHECK(battery::percent(4.0f, 4.2f, 4.2f) == 0);                        // faixa inválida
  CHECK(battery::smooth(0.0f, false, 4.0f, 0.3f) == 4.0f);
  float s = battery::smooth(4.0f, true, 3.0f, 0.3f);
  CHECK(s > 3.69f && s < 3.71f);
}
TEST(t44_bateria_fraca_com_histerese) {
  bool low = battery::lowState(false, 3.49f, 3.50f, 0.10f);
  CHECK(low);
  CHECK(battery::lowState(low, 3.55f, 3.50f, 0.10f));    // perto do limite: continua fraca (sem piscar)
  CHECK(!battery::lowState(low, 3.60f, 3.50f, 0.10f));   // só sai com folga
  CHECK(!battery::lowState(false, 3.55f, 3.50f, 0.10f));
}

int main() {
  for (auto& t : tests()) {
    int f0 = g_fails;
    g_tests++;
    t.f();
    printf("%s %s\n", g_fails == f0 ? "[OK]  " : "[FALHOU]", t.n);
  }
  printf("\n%d testes, %d verificacoes, %d falhas\n", g_tests, g_checks, g_fails);
  return g_fails == 0 ? 0 : 1;
}
