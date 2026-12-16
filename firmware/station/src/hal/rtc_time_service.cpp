/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/hal/rtc_time_service.cpp
 * RESPONSÁVEL PELA ALTERAÇÃO: Revisão de Confiabilidade Offline (v5.23.2)
 * REVISÃO: 2026-11-21 UTC
 * PROPÓSITO: Implementação do driver DS3231 protegido por i2cMutex, sincronismo NTP
 *            e normalização monotônica de timestamps.
 * CHANGELOG 2026-12-10 (v5.32.2, FW-RTC-01):
 * - rtcReprobeTick(): o DS3231 era procurado uma única vez, na partida. Em 10/12, na bancada, ele
 *   não respondeu num boot e a estação ficou "RTC não detectado" (dependendo só da hora da
 *   internet) até reiniciar. Agora é procurado de novo a cada 60 s.
 * CHANGELOG 2026-11-21 (v5.23.2):
 * - Adiciona guarda explícita de ano (`2020..2037`) em `getSystemTime()` e
 *   `checkAsyncNTP()`, rejeitando leituras I2C espúrias (ex.: ano 2106).
 * ===================================================================================
 */
#include "hal/rtc_time_service.h"
#include <sys/time.h>
#include "core/time_math.h"
#include "tasks/rtos_sync.h"
#include "services/logger.h"
#include "hal/i2c_bus.h"
#include <Preferences.h>
#include <Wire.h>
#include <time.h>

RTC_DS3231 rtc;
volatile bool g_rtcOk      = false;
volatile bool g_timeSynced = false;

uint32_t    g_lastTelemetryTs = 0;
uint32_t    g_tsDirty         = 0;
const char* g_lastTsSource    = "rtc";

void persistLastTsIfNeeded(bool force, uint32_t tsToSave) {
  if (!force) return;
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  p.putUInt(K_LAST_TS, tsToSave);
  p.end();
  LOGD("[NVS] last_ts=%lu persistido na Flash.", static_cast<unsigned long>(tsToSave));
}

uint32_t normalizeTelemetryTimestamp(uint32_t candidateEpoch) {
  uint32_t ts = candidateEpoch;
  bool shouldPersistNVS = false;

  if (lockSem(tsMutex, 50)) {
    if (isValidEpoch(ts)) {
      if (g_timeSynced && g_lastTelemetryTs > (ts + 3600UL)) {
        LOGW("[TIME][SELF-HEAL] last_ts estava adiantado em relação ao NTP (%lu > %lu). Realinhando.",
             static_cast<unsigned long>(g_lastTelemetryTs), static_cast<unsigned long>(ts));
        g_lastTelemetryTs = ts;
        g_lastTsSource = g_rtcOk ? "rtc" : "ntp_posix";
        shouldPersistNVS = true;
      } else if (ts <= g_lastTelemetryTs) {
        g_lastTsSource = "rtc_adjusted";
        ts = g_lastTelemetryTs + 1;
      } else {
        g_lastTsSource = g_rtcOk ? "rtc" : "ntp_posix";
      }
    } else {
      uint32_t approx = FALLBACK_EPOCH_BASE + static_cast<uint32_t>(msNow() / 1000UL);
      ts = approx;
      g_lastTsSource = "approx";
      if (ts <= g_lastTelemetryTs) {
        ts = g_lastTelemetryTs + 1;
      }
    }

    g_lastTelemetryTs = ts;
    g_tsDirty++;
    if (g_tsDirty >= TS_PERSIST_EVERY) {
      g_tsDirty = 0;
      shouldPersistNVS = true;
    }
    unlockSem(tsMutex);
  }

  if (shouldPersistNVS) {
    persistLastTsIfNeeded(true, ts);
  }
  return ts;
}

DateTime getSystemTime() {
  if (g_rtcOk && lockSem(i2cMutex, I2C_MUTEX_WAIT_MS)) {
    DateTime now = rtc.now();
    unlockSem(i2cMutex);
    uint32_t u = now.unixtime();
    if (now.year() >= 2020 && now.year() < 2038 && isValidEpoch(u)) {
      return now;
    }
  }

  time_t posixNow = time(nullptr);
  if (posixNow > 0 && isValidEpoch(static_cast<uint32_t>(posixNow))) {
    return DateTime(static_cast<uint32_t>(posixNow));
  }

  return DateTime(static_cast<uint32_t>(0));
}

uint32_t epochNow() {
  DateTime nowUTC = getSystemTime();
  uint32_t unixSec = nowUTC.unixtime();
  if (isValidEpoch(unixSec)) {
    return unixSec;
  }

  time_t posixNow = time(nullptr);
  if (posixNow > 0 && isValidEpoch(static_cast<uint32_t>(posixNow))) {
    return static_cast<uint32_t>(posixNow);
  }

  uint32_t lastSnap = 0;
  if (lockSem(tsMutex, 15)) {
    lastSnap = g_lastTelemetryTs;
    unlockSem(tsMutex);
  }
  if (isValidEpoch(lastSnap)) {
    return lastSnap;
  }

  return FALLBACK_EPOCH_BASE + static_cast<uint32_t>(msNow() / 1000UL);
}

void requestAsyncNTP() {
  LOGI("[TIME] Solicitando sincronização NTP em background (%s + 2 reservas)...", NTP_SERVER);
  configTime(0, 0, NTP_SERVER, NTP_SERVER_2, NTP_SERVER_3);  // v5.33.0 (FW-NTP-02)
}

bool checkAsyncNTP() {
  struct tm timeinfo;
  if (getLocalTime(&timeinfo, 10)) {
    int year = timeinfo.tm_year + 1900;
    if (year >= 2020 && year < 2038) {
      if (g_rtcOk && lockSem(i2cMutex, I2C_MUTEX_WAIT_MS)) {
        rtc.adjust(DateTime(year, timeinfo.tm_mon + 1, timeinfo.tm_mday,
                            timeinfo.tm_hour, timeinfo.tm_min, timeinfo.tm_sec));
        unlockSem(i2cMutex);
      }
      g_timeSynced = true;
      {  // v5.34.0 (FW-LOG-FMT-01): relógio do log com os milissegundos da hora da internet
        struct timeval tv;
        if (gettimeofday(&tv, nullptr) == 0) {
          logClockSetUtcMs(static_cast<uint64_t>(tv.tv_sec) * 1000ULL + static_cast<uint64_t>(tv.tv_usec / 1000));
        }
      }
      LOGM("[TIME] Hora sincronizada via NTP com sucesso (%04d-%02d-%02d %02d:%02d:%02d UTC).",
           year, timeinfo.tm_mon + 1, timeinfo.tm_mday,
           timeinfo.tm_hour, timeinfo.tm_min, timeinfo.tm_sec);
      return true;
    }
  }
  return false;
}

// v5.32.2 (FW-RTC-01)
void rtcReprobeTick() {
  if (g_rtcOk) return;
  static uint32_t s_lastTryMs = 0;
  uint32_t nowMs = msNow();
  if (s_lastTryMs != 0 && static_cast<uint32_t>(nowMs - s_lastTryMs) < RTC_REPROBE_EVERY_MS) return;
  s_lastTryMs = (nowMs == 0) ? 1U : nowMs;
  if (!lockSem(i2cMutex, I2C_MUTEX_WAIT_MS)) return;  // barramento em uso: fica para a próxima

  Wire.beginTransmission(I2C_ADDR_RTC);
  bool found = (Wire.endTransmission() == 0) && rtc.begin();
  bool rtcTimeValid = false;
  bool adjusted = false;
  if (found) {
    // A hora da internet, quando já chegou, manda: o relógio pode ter ficado sem bateria ou parado.
    time_t posixNow = time(nullptr);
    if (posixNow > 0 && isValidEpoch(static_cast<uint32_t>(posixNow))) {
      rtc.adjust(DateTime(static_cast<uint32_t>(posixNow)));
      adjusted = true;
    }
    DateTime t = rtc.now();
    rtcTimeValid = t.year() >= 2020 && t.year() < 2038 && isValidEpoch(t.unixtime());
  }
  unlockSem(i2cMutex);
  if (!found) return;

  g_rtcOk = true;  // getSystemTime() confere o ano a cada leitura e cai para a hora POSIX se vier lixo
  if (rtcTimeValid) {
    g_timeSynced = true;
    uint64_t dummy = 0;
    if (!logClockUtcMs(dummy) && lockSem(i2cMutex, I2C_MUTEX_WAIT_MS)) {  // v5.34.0: só se o log ainda não tem hora
      const uint32_t u = rtc.now().unixtime();
      unlockSem(i2cMutex);
      if (isValidEpoch(u)) logClockSetUtcMs(static_cast<uint64_t>(u) * 1000ULL);
    }
  }
  LOGW("[RTC] DS3231 respondeu depois da partida (uptime=%lus): hora %s%s.",
       static_cast<unsigned long>(msNow() / 1000UL),
       rtcTimeValid ? "valida" : "INVALIDA (segue a hora da internet)",
       adjusted ? ", acertada pela internet" : "");
}
