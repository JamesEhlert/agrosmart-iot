/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/services/logger.cpp
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-14 UTC (v5.34.0: FW-LOG-FMT-01, LVL-01, MASK-01, MARK-01, FW-BLACKBOX-01)
 * PROPÓSITO: Implementação do sistema de log sincronizado e utilitários de string/hex.
 * CHANGELOG v5.34.0:
 * - Prefixo "<hora UTC com ms> [uptime][NIV][tarefa] " (core/log_format.h). A hora vem do
 *   "relógio do log" (âncora acertada pelo DS3231/NTP), sem ler o I2C a cada linha.
 * - Máscara central (core/log_mask.h) antes de imprimir e antes da caixa-preta.
 * - ERR/WRN/MRK vão para a caixa-preta (bbFeed) qualquer que seja o LOG_LEVEL.
 * - O prefixo é impresso num printf separado: o buffer da mensagem continua 384 B na pilha.
 * ===================================================================================
 */
#include "services/logger.h"
#include "core/log_format.h"
#include "core/log_mask.h"
#include "services/blackbox.h"
#include "tasks/rtos_sync.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

// Relógio do log: hora UTC (ms) = uptime (ms) + s_clockOffsetMs, quando s_clockValid.
static portMUX_TYPE s_clockMux = portMUX_INITIALIZER_UNLOCKED;
static int64_t s_clockOffsetMs = 0;
static bool s_clockValid = false;

void logClockSetUtcMs(uint64_t utcMs) {
  if (!logfmt::plausibleUtcMs(utcMs)) return;
  const int64_t off = static_cast<int64_t>(utcMs) - static_cast<int64_t>(uptimeMs64());
  portENTER_CRITICAL(&s_clockMux);
  s_clockOffsetMs = off;
  s_clockValid = true;
  portEXIT_CRITICAL(&s_clockMux);
}

bool logClockUtcMs(uint64_t& utcMsOut) {
  portENTER_CRITICAL(&s_clockMux);
  const bool ok = s_clockValid;
  const int64_t off = s_clockOffsetMs;
  portEXIT_CRITICAL(&s_clockMux);
  if (!ok) { utcMsOut = 0; return false; }
  const int64_t v = static_cast<int64_t>(uptimeMs64()) + off;
  if (v <= 0 || !logfmt::plausibleUtcMs(static_cast<uint64_t>(v))) { utcMsOut = 0; return false; }
  utcMsOut = static_cast<uint64_t>(v);
  return true;
}

void logPrintFormatted(const char* level, const char* fmt, ...) {
  char msgBuf[384];
  va_list args;
  va_start(args, fmt);
  vsnprintf(msgBuf, sizeof(msgBuf), fmt, args);
  va_end(args);
  msgBuf[sizeof(msgBuf) - 1] = '\0';

  const logfmt::Level lvl = logfmt::levelFromTag(level);
  const bool toSerial = logfmt::printsOnSerial(lvl, LOG_LEVEL);
  const bool toBox = logfmt::goesToBlackbox(lvl);
  if (!toSerial && !toBox) return;

  logmask::maskInPlace(msgBuf, sizeof(msgBuf));  // FW-LOG-MASK-01: antes do serial e da caixa-preta

  uint64_t utcMs = 0;
  const bool timeOk = logClockUtcMs(utcMs);
  char utc[logfmt::UTC_LEN + 1];
  logfmt::formatUtcMs(utc, sizeof(utc), timeOk, utcMs);
  char task4[5];
#ifdef ESP32
  logfmt::shortTaskName(pcTaskGetName(nullptr), task4);
#else
  logfmt::shortTaskName("?", task4);
#endif
  const uint32_t up = msNow();

  if (toSerial) {
    char pre[64];
    logfmt::formatSerialPrefix(pre, sizeof(pre), utc, up, level, task4);
    bool locked = false;
    if (logMutex != nullptr) {
      locked = (xSemaphoreTake(logMutex, pdMS_TO_TICKS(25)) == pdTRUE);
    }
    Serial.printf("%s%s\n", pre, msgBuf);
    if (locked) {
      xSemaphoreGive(logMutex);
    }
  }
  if (toBox) bbFeed(utc, up, level, task4, msgBuf, strlen(msgBuf));
}

void safeCopy(char* dst, size_t dstSz, const char* src) {
  if (!dst || dstSz == 0) return;
  if (!src) { dst[0] = '\0'; return; }
  strncpy(dst, src, dstSz - 1);
  dst[dstSz - 1] = '\0';
}

bool isValidSha256Hex(const char* hexStr) {
  if (!hexStr) return false;
  size_t len = strlen(hexStr);
  if (len != 64) return false;
  for (size_t i = 0; i < 64; i++) {
    char c = hexStr[i];
    bool isDigit = (c >= '0' && c <= '9');
    bool isLower = (c >= 'a' && c <= 'f');
    bool isUpper = (c >= 'A' && c <= 'F');
    if (!isDigit && !isLower && !isUpper) return false;
  }
  return true;
}

void bytesToHexLower(const uint8_t* bytes, size_t len, char* outHex, size_t outSz) {
  if (!outHex || outSz < (len * 2 + 1)) return;
  static const char hexChars[] = "0123456789abcdef";
  for (size_t i = 0; i < len; i++) {
    outHex[i * 2]     = hexChars[(bytes[i] >> 4) & 0x0F];
    outHex[i * 2 + 1] = hexChars[bytes[i] & 0x0F];
  }
  outHex[len * 2] = '\0';
}