/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/hal/i2c_bus.cpp
 * REVISÃO: 2026-12-21 UTC (v5.35.3: CRC e faixa do AHT20, FW-AHT-ZERO-01; v5.31.0: BMP280, SENS-01; v5.29.1)
 * PROPÓSITO: Saúde do barramento I2C (FW-02), AHT com prazo (FW-I2C-2) e BMP280 com prazo
 *            (SENS-01). Ver i2c_bus.h.
 * ===================================================================================
 */
#include "hal/i2c_bus.h"

#include <Wire.h>
#include "config/app_config.h"
#include "config/board_pins.h"
#include "core/bmp280_math.h"
#include "core/health_rules.h"
#include "core/time_math.h"
#include "hal/oled_display.h"
#include "hal/sensor_drivers.h"
#include "services/logger.h"
#include "tasks/rtos_sync.h"

std::atomic<uint32_t> g_i2cErrors{0};
std::atomic<uint32_t> g_i2cRecoveries{0};
std::atomic<uint32_t> g_i2cGeneration{0};

static constexpr uint8_t BIT_OLED = 0x01;
static constexpr uint8_t BIT_RTC  = 0x02;
static constexpr uint8_t BIT_AHT  = 0x04;
static constexpr uint8_t BIT_BMP  = 0x08;  // v5.31.0

static uint8_t          s_presentMask = 0;  // quem respondeu no boot (só esses são vigiados)
static i2chealth::State s_health;
static uint32_t         s_lastCheckMs = 0;
static uint8_t          s_bmpAddr = 0;      // v5.31.0: 0x76/0x77 achado no boot
static bmp280::Calib    s_bmpCal;

// AHT10/AHT20 (mesmos códigos da Adafruit_AHTX0 2.0.5)
static constexpr uint8_t AHT_CMD_CALIBRATE = 0xE1;
static constexpr uint8_t AHT_CMD_TRIGGER   = 0xAC;
static constexpr uint8_t AHT_CMD_SOFTRESET = 0xBA;

static bool probeLocked(uint8_t addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

static bool anyPresentRespondsLocked() {
  if ((s_presentMask & BIT_RTC) && probeLocked(I2C_ADDR_RTC)) return true;
  if ((s_presentMask & BIT_AHT) && probeLocked(I2C_ADDR_AHT)) return true;
  if ((s_presentMask & BIT_OLED) && probeLocked(I2C_ADDR_OLED)) return true;
  if ((s_presentMask & BIT_BMP) && s_bmpAddr && probeLocked(s_bmpAddr)) return true;
  return false;
}

void i2cBusInit() {
  if (!lockSem(i2cMutex, I2C_MUTEX_WAIT_MS)) return;
  uint8_t m = 0;
  if (probeLocked(I2C_ADDR_OLED)) m |= BIT_OLED;
  if (probeLocked(I2C_ADDR_RTC))  m |= BIT_RTC;
  if (probeLocked(I2C_ADDR_AHT))  m |= BIT_AHT;
  s_bmpAddr = 0;
  if (probeLocked(I2C_ADDR_BMP_A)) { m |= BIT_BMP; s_bmpAddr = I2C_ADDR_BMP_A; }
  else if (probeLocked(I2C_ADDR_BMP_B)) { m |= BIT_BMP; s_bmpAddr = I2C_ADDR_BMP_B; }
  s_presentMask = m;
  unlockSem(i2cMutex);
  LOGI("[I2C] Barramento no boot: OLED=%d RTC=%d AHT=%d BMP=%s%s",
       (m & BIT_OLED) ? 1 : 0, (m & BIT_RTC) ? 1 : 0, (m & BIT_AHT) ? 1 : 0,
       s_bmpAddr == I2C_ADDR_BMP_A ? "0x76" : (s_bmpAddr == I2C_ADDR_BMP_B ? "0x77" : "0"),
       m ? "" : " (nenhum aparelho: vigilância desligada)");
}

// Recuperação padrão de barramento (NXP UM10204, "bus clear"): um escravo que parou no meio
// de um byte segura o SDA em 0; até 9 pulsos no SCL o fazem terminar o byte e soltar o SDA;
// depois uma condição de STOP zera a máquina de estados de todos. Exige o i2cMutex.
static bool busRecoverLocked(const char* who) {
  // saída em dreno aberto COM entrada ligada (OUTPUT no ESP32 = 0x03 inclui a leitura),
  // para conferir o nível real das linhas enquanto pulsa.
  const uint8_t odMode = static_cast<uint8_t>(OUTPUT | OPEN_DRAIN | PULLUP);
  Wire.end();
  pinMode(PIN_I2C_SDA, odMode);
  pinMode(PIN_I2C_SCL, odMode);
  digitalWrite(PIN_I2C_SDA, HIGH);
  digitalWrite(PIN_I2C_SCL, HIGH);
  delayMicroseconds(10);
  bool sclHeldLow = (digitalRead(PIN_I2C_SCL) == LOW);
  bool sdaWasLow = (digitalRead(PIN_I2C_SDA) == LOW);
  int pulses = 0;
  while (digitalRead(PIN_I2C_SDA) == LOW && pulses < 9) {
    digitalWrite(PIN_I2C_SCL, LOW);
    delayMicroseconds(5);
    digitalWrite(PIN_I2C_SCL, HIGH);
    delayMicroseconds(5);
    pulses++;
  }
  // STOP: SDA sobe com o SCL em 1
  digitalWrite(PIN_I2C_SDA, LOW);
  delayMicroseconds(5);
  digitalWrite(PIN_I2C_SCL, HIGH);
  delayMicroseconds(5);
  digitalWrite(PIN_I2C_SDA, HIGH);
  delayMicroseconds(10);
  bool sdaFree = (digitalRead(PIN_I2C_SDA) == HIGH);
  bool sclFree = (digitalRead(PIN_I2C_SCL) == HIGH);

  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);  // mesma chamada do boot (mesma frequência)

  if (s_presentMask & BIT_AHT) g_ahtOk = ahtBeginLocked();
  if (s_presentMask & BIT_BMP) g_bmpOk = bmpBeginLocked();  // v5.31.0
#if ENABLE_OLED
  // reenvia a inicialização (o painel pode ter perdido a configuração); begin() acende o
  // painel e o display redesenha/apaga no próximo ciclo (g_i2cGeneration).
  if (s_presentMask & BIT_OLED) display.begin(SSD1306_SWITCHCAPVCC, I2C_ADDR_OLED, false, false);
#endif
  g_i2cGeneration++;
  g_i2cRecoveries++;
  bool ok = anyPresentRespondsLocked();
  LOGW("[I2C][RECOVERY] (%s) #%lu: SDA preso=%d pulsos=%d SCL preso=%d -> SDA livre=%d SCL livre=%d | barramento %s",
       who ? who : "-", static_cast<unsigned long>(g_i2cRecoveries.load()),
       sdaWasLow ? 1 : 0, pulses, sclHeldLow ? 1 : 0, sdaFree ? 1 : 0, sclFree ? 1 : 0,
       ok ? "OK" : "AINDA SEM RESPOSTA (verifique fios/alimentação; nova tentativa mais tarde)");
  return ok;
}

void i2cHealthTick(const char* who) {
  if (s_presentMask == 0) return;
  uint32_t now = msNow();
  if (s_lastCheckMs != 0 && static_cast<uint32_t>(now - s_lastCheckMs) < I2C_HEALTH_CHECK_EVERY_MS) return;
  if (!lockSem(i2cMutex, 20)) return;  // barramento em uso: fica para a próxima
  now = msNow();
  if (s_lastCheckMs != 0 && static_cast<uint32_t>(now - s_lastCheckMs) < I2C_HEALTH_CHECK_EVERY_MS) {
    unlockSem(i2cMutex);
    return;
  }
  s_lastCheckMs = (now == 0) ? 1U : now;

  uint16_t failsBefore = s_health.consecFails;
  bool ok = anyPresentRespondsLocked();
  if (!ok) {
    g_i2cErrors++;
    if (failsBefore == 0) LOGW("[I2C] Nenhum aparelho respondeu à sondagem (%s).", who ? who : "-");
  } else if (failsBefore > 0) {
    LOGI("[I2C] Barramento respondeu de novo após %u sondagem(ns) sem resposta.",
         static_cast<unsigned>(failsBefore));
  }
  if (i2chealth::onProbe(s_health, ok, now, I2C_RECOVER_AFTER_FAILS, I2C_RECOVER_STUCK_MS,
                         I2C_RECOVER_MIN_GAP_MS, I2C_RECOVER_MAX_GAP_MS)) {
    bool okAfter = busRecoverLocked(who);
    i2chealth::onRecovery(s_health, msNow(), okAfter);
  }
  unlockSem(i2cMutex);
}

// ------------------------------- AHT com prazo -------------------------------
static bool ahtWriteLocked(const uint8_t* b, size_t n) {
  Wire.beginTransmission(I2C_ADDR_AHT);
  Wire.write(b, n);
  return Wire.endTransmission() == 0;
}

static bool ahtReadBytesLocked(uint8_t* b, uint8_t n) {
  uint8_t got = static_cast<uint8_t>(Wire.requestFrom(I2C_ADDR_AHT, n));
  if (got != n) {
    while (Wire.available()) Wire.read();
    return false;
  }
  for (uint8_t i = 0; i < n; i++) b[i] = static_cast<uint8_t>(Wire.read());
  return true;
}

// Espera o bit "ocupado" sair. Leitura que falha = desiste na hora (a biblioteca tratava a
// falha como 0xFF = ocupado e esperava para sempre).
static bool ahtWaitReadyLocked(uint32_t maxMs) {
  uint32_t t0 = millis();
  for (;;) {
    uint8_t st = 0;
    if (!ahtReadBytesLocked(&st, 1)) return false;
    if (!(st & aht::STATUS_BUSY)) return true;
    if (static_cast<uint32_t>(millis() - t0) >= maxMs) return false;
    delay(10);
  }
}

bool ahtBeginLocked() {
  delay(20);  // 20 ms para ligar (igual à biblioteca)
  if (!probeLocked(I2C_ADDR_AHT)) return false;
  uint8_t cmd[3] = {AHT_CMD_SOFTRESET, 0, 0};
  if (!ahtWriteLocked(cmd, 1)) return false;
  delay(20);
  if (!ahtWaitReadyLocked(AHT_WAIT_TIMEOUT_MS)) return false;
  cmd[0] = AHT_CMD_CALIBRATE;
  cmd[1] = 0x08;
  cmd[2] = 0x00;
  ahtWriteLocked(cmd, 3);  // pode "falhar" nos AHT20 novos (igual à biblioteca)
  if (!ahtWaitReadyLocked(AHT_WAIT_TIMEOUT_MS)) return false;
  uint8_t st = 0;
  if (!ahtReadBytesLocked(&st, 1)) return false;
  return (st & aht::STATUS_CALIBRATED) != 0;
}

// v5.35.3 (FW-AHT-ZERO-01): lê os 7 bytes (o 7º é o CRC-8 do AHT20) e só aceita medida com CRC certo e
// valor possível. CRC errado = relê o MESMO resultado (sem medir de novo) até AHT_CRC_REREADS vezes.
bool ahtReadLocked(float& tempC, float& humPct, ahtframe::Fault* why) {
  ahtframe::Fault f = ahtframe::Fault::Bus;
  uint8_t cmd[3] = {AHT_CMD_TRIGGER, 0x33, 0x00};
  if (ahtWriteLocked(cmd, 3) && ahtWaitReadyLocked(AHT_WAIT_TIMEOUT_MS)) {
    for (uint8_t tentativa = 0; tentativa <= AHT_CRC_REREADS; tentativa++) {
      uint8_t d[ahtframe::FRAME_LEN];
      if (!ahtReadBytesLocked(d, static_cast<uint8_t>(ahtframe::FRAME_LEN))) {
        f = ahtframe::Fault::Bus;
        break;
      }
      f = ahtframe::decode(d, AHT_CRC_CHECK != 0, tempC, humPct);
      if (f != ahtframe::Fault::BadCrc) break;
    }
  }
  if (why) *why = f;
  return f == ahtframe::Fault::Ok;
}

// ------------------------------- BMP280 com prazo (v5.31.0, SENS-01) -------------------------------
uint8_t bmpAddress() { return s_bmpAddr; }

static bool bmpWriteRegLocked(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(s_bmpAddr);
  Wire.write(reg);
  Wire.write(val);
  return Wire.endTransmission() == 0;
}

static bool bmpReadRegsLocked(uint8_t reg, uint8_t* b, uint8_t n) {
  Wire.beginTransmission(s_bmpAddr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;   // repeated start (como a folha de dados)
  uint8_t got = static_cast<uint8_t>(Wire.requestFrom(s_bmpAddr, n));
  if (got != n) {
    while (Wire.available()) Wire.read();
    return false;
  }
  for (uint8_t i = 0; i < n; i++) b[i] = static_cast<uint8_t>(Wire.read());
  return true;
}

bool bmpBeginLocked() {
  if (s_bmpAddr == 0 || !probeLocked(s_bmpAddr)) return false;
  uint8_t id = 0;
  if (!bmpReadRegsLocked(bmp280::REG_ID, &id, 1)) return false;
  if (!bmp280::chipIdSupported(id)) {
    LOGW("[BMP] Chip 0x%02X em 0x%02X não é BMP280/BME280: barômetro desligado.", id, s_bmpAddr);
    return false;
  }
  if (!bmpWriteRegLocked(bmp280::REG_RESET, bmp280::RESET_WORD)) return false;
  delay(5);  // 2 ms de partida (folha de dados) com folga
  uint32_t t0 = millis();
  for (;;) {  // espera a cópia da calibração para os registradores (bit 0 do status)
    uint8_t st = 0;
    if (!bmpReadRegsLocked(bmp280::REG_STATUS, &st, 1)) return false;
    if (!(st & 0x01)) break;
    if (static_cast<uint32_t>(millis() - t0) >= BMP_WAIT_TIMEOUT_MS) return false;
    delay(2);
  }
  uint8_t raw[24];
  if (!bmpReadRegsLocked(bmp280::REG_CALIB, raw, sizeof(raw))) return false;
  if (!bmp280::parseCalib(raw, s_bmpCal)) {
    LOGW("[BMP] Calibração inválida em 0x%02X: barômetro desligado.", s_bmpAddr);
    return false;
  }
  if (!bmpWriteRegLocked(bmp280::REG_CONFIG, bmp280::CONFIG_FILTER_OFF)) return false;
  return true;  // fica em repouso; cada leitura pede 1 medida forçada
}

bool bmpReadLocked(float& pressureHpa, float& tempC) {
  if (s_bmpAddr == 0) return false;
  if (!bmpWriteRegLocked(bmp280::REG_CTRL, bmp280::CTRL_FORCED_X1)) return false;
  delay(7);  // medida forçada x1: 6,4 ms no pior caso
  uint32_t t0 = millis();
  for (;;) {
    uint8_t st = 0;
    if (!bmpReadRegsLocked(bmp280::REG_STATUS, &st, 1)) return false;
    if (!(st & bmp280::STATUS_MEASURING)) break;
    if (static_cast<uint32_t>(millis() - t0) >= BMP_WAIT_TIMEOUT_MS) return false;
    delay(2);
  }
  uint8_t d[6];
  if (!bmpReadRegsLocked(bmp280::REG_DATA, d, sizeof(d))) return false;
  int32_t adcP = 0, adcT = 0;
  bmp280::rawFromBytes(d, adcP, adcT);
  if (!bmp280::rawValid(adcP, adcT)) return false;
  int32_t tFine = 0;
  int32_t tCenti = bmp280::compensateT(adcT, s_bmpCal, tFine);
  uint32_t pQ = bmp280::compensateP(adcP, s_bmpCal, tFine);
  if (pQ == 0) return false;
  float hpa = bmp280::q24_8ToHpa(pQ);
  if (!bmp280::pressureValidHpa(hpa)) return false;
  pressureHpa = hpa;
  tempC = static_cast<float>(tCenti) / 100.0f;
  return true;
}
