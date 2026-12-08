/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/hal/sensor_drivers.cpp
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-08 UTC
 * CHANGELOG 2026-12-08 (v5.31.0):
 * - SENS-01/SENS-02/BAT-01: estados do barômetro, da falha por canal e da bateria; readBatteryPinMv.
 * CHANGELOG 2026-12-08 (v5.30.6):
 * - FW-TEL-2: requestConfigTelemetry (no máximo 1 coleta por configuração a cada 15 s).
 * PROPÓSITO: Implementação dos filtros ADC, amostragem rápida de chuva e gatilhos
 *            atômicos de despertar da taskSensors.
 * ===================================================================================
 */
#include "hal/sensor_drivers.h"
#include "services/logger.h"
#include "core/wake_gate.h"

volatile bool g_ahtOk = false;
std::atomic<bool> g_ahtFrozen{false};  // v5.30.0 (FW-07)
volatile bool g_bmpOk = false;                // v5.31.0 (SENS-01)
std::atomic<uint32_t> g_sensorErrBMP{0};
std::atomic<bool> g_ahtHumFrozen{false};      // v5.31.0 (SENS-02)
std::atomic<bool> g_ahtBmpDrift{false};
std::atomic<bool> g_batteryLow{false};        // v5.31.0 (BAT-01)

std::atomic<bool>     g_forceImmediateTelemetry{false};
std::atomic<uint32_t> g_deferredTelemetryWakeAtMs{0};

TelemetryData g_latestData{};

void requestImmediateTelemetry(const char* reasonLabel) {
  g_forceImmediateTelemetry.store(true);
  LOGD("[SENSORS][WAKE] Coleta imediata solicitada (motivo=%s).", reasonLabel ? reasonLabel : "-");
}

void requestDeferredTelemetryAfterValve(const char* reasonLabel) {
  uint32_t wakeTarget = msNow() + POST_VALVE_TELEMETRY_DELAY_MS;
  if (wakeTarget == 0) wakeTarget = 1;
  g_deferredTelemetryWakeAtMs.store(wakeTarget);
  LOGD("[SENSORS][DEFER-WAKE] Coleta pós-válvula agendada para +%lums (motivo=%s).",
       static_cast<unsigned long>(POST_VALVE_TELEMETRY_DELAY_MS),
       reasonLabel ? reasonLabel : "-");
}

// v5.30.6 (FW-TEL-2): 14 trocas do display pelo site em 90 s viravam 14 coletas (08/12 02:30Z).
void requestConfigTelemetry(const char* reasonLabel) {
  static wakegate::State s_cfgWake;
  const uint32_t now = msNow();
  wakegate::Decision d = wakegate::decide(s_cfgWake, now, CONFIG_TELEMETRY_MIN_GAP_MS,
                                          g_deferredTelemetryWakeAtMs.load());
  const char* why = reasonLabel ? reasonLabel : "-";
  if (d.immediate) {
    requestImmediateTelemetry(why);
    return;
  }
  if (d.deferAtMs != 0) {
    g_deferredTelemetryWakeAtMs.store(d.deferAtMs);
    LOGD("[SENSORS][CFG-WAKE] Coleta agrupada: marcada para +%lums (motivo=%s).",
         static_cast<unsigned long>(d.deferAtMs - now), why);
    return;
  }
  LOGD("[SENSORS][CFG-WAKE] Coleta já marcada mostra esta mudança (motivo=%s).", why);
}

int readAdcFiltered(int pin) {
  constexpr int N = 9;
  int samples[N];
  for (int i = 1; i < N; i++) {
    samples[i] = analogRead(pin);
    delayMicroseconds(150);
  }
  samples[0] = analogRead(pin);
  for (int i = 1; i < N; i++) {
    int key = samples[i];
    int j = i - 1;
    while (j >= 0 && samples[j] > key) {
      samples[j + 1] = samples[j];
      j--;
    }
    samples[j + 1] = key;
  }
  return (samples[3] + samples[4] + samples[5]) / 3;
}

bool sampleRainSensorNow(int& rawOut, int& pctOut) {
  rawOut = readAdcFiltered(PIN_CHUVA);
  pctOut = constrain(map(rawOut, ADC_MAX_12BIT, RAIN_RAW_WET_LIMIT, 0, 100), 0, 100);
  return (pctOut > RAIN_THRESHOLD_PCT);
}

// v5.31.0 (BAT-01): mesma mediana + média aparada do readAdcFiltered, em mV calibrados.
uint32_t readBatteryPinMv() {
  constexpr int N = 9;
  uint32_t s[N];
  for (int i = 0; i < N; i++) {
    s[i] = static_cast<uint32_t>(analogReadMilliVolts(PIN_BATTERY));
    delayMicroseconds(150);
  }
  for (int i = 1; i < N; i++) {
    uint32_t key = s[i];
    int j = i - 1;
    while (j >= 0 && s[j] > key) { s[j + 1] = s[j]; j--; }
    s[j + 1] = key;
  }
  return (s[3] + s[4] + s[5]) / 3;
}
