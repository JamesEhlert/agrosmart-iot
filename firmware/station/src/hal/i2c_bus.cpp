/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/hal/i2c_bus.cpp
 * REVISÃO: 2026-12-07 UTC (v5.29.1)
 * PROPÓSITO: Saúde do barramento I2C (FW-02) e AHT com prazo (FW-I2C-2). Ver i2c_bus.h.
 * ===================================================================================
 */
#include "hal/i2c_bus.h"

#include <Wire.h>
#include "config/app_config.h"
#include "config/board_pins.h"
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

static uint8_t          s_presentMask = 0;  // quem respondeu no boot (só esses são vigiados)
static i2chealth::State s_health;
static uint32_t         s_lastCheckMs = 0;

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
  return false;
}

void i2cBusInit() {
  if (!lockSem(i2cMutex, I2C_MUTEX_WAIT_MS)) return;
  uint8_t m = 0;
  if (probeLocked(I2C_ADDR_OLED)) m |= BIT_OLED;
  if (probeLocked(I2C_ADDR_RTC))  m |= BIT_RTC;
  if (probeLocked(I2C_ADDR_AHT))  m |= BIT_AHT;
  s_presentMask = m;
  unlockSem(i2cMutex);
  LOGI("[I2C] Barramento no boot: OLED=%d RTC=%d AHT=%d%s",
       (m & BIT_OLED) ? 1 : 0, (m & BIT_RTC) ? 1 : 0, (m & BIT_AHT) ? 1 : 0,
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

bool ahtReadLocked(float& tempC, float& humPct) {
  uint8_t cmd[3] = {AHT_CMD_TRIGGER, 0x33, 0x00};
  if (!ahtWriteLocked(cmd, 3)) return false;
  if (!ahtWaitReadyLocked(AHT_WAIT_TIMEOUT_MS)) return false;
  uint8_t d[6];
  if (!ahtReadBytesLocked(d, 6)) return false;
  if (d[0] & aht::STATUS_BUSY) return false;
  aht::convert(d, tempC, humPct);
  return true;
}
