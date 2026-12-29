/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/tasks/task_sensors.cpp
 * RESPONSÁVEL PELA ALTERAÇÃO: Revisão de Confiabilidade Offline (v5.23.2)
 * REVISÃO: 2026-11-21 UTC
 * PROPÓSITO: Implementação da taskSensors (AHT20 + BMP280, solo capacitivo, chuva, luz, UV,
 *            preservação de cadência entre reboots e polling de despertar de 250ms).
 * CHANGELOG 2026-12-21 (v5.35.3, FW-AHT-ZERO-01):
 * - AHT religado ANTES da leitura (e não depois da falha): leitura que falha sai com sys.aht_ok = false,
 *   nunca mais 0,0 °C / 0 % com aht_ok = true. CRC do AHT20 e faixa física conferidos em ahtReadLocked;
 *   um LOGW por motivo (barramento, ocupado, crc, impossivel).
 * CHANGELOG 2026-12-08 (v5.31.0):
 * - SENS-01: pressão do BMP280 (mesma janela do i2cMutex do AHT, leitura com prazo). Sem o
 *   barômetro, ou com leitura ruim, o campo simplesmente não vai na telemetria.
 * - SENS-02: falha por canal (umidade parada com a temperatura variando; AHT20 x BMP280).
 * - BAT-01: bateria de reserva (só com ENABLE_BATTERY_MONITOR=1; padrão desligado).
 * CHANGELOG 2026-12-08 (v5.30.6):
 * - Texto do despertar adiado: agora serve à válvula e às mudanças de configuração (FW-TEL-2).
 * CHANGELOG 2026-12-07 (v5.30.0):
 * - FW-07: aviso de sensor de ar travado (temperatura e umidade idênticas por 6 h; 100% de
 *   umidade sozinho não conta). Só registra (sys.aht_frozen), não muda a leitura.
 * CHANGELOG 2026-12-07 (v5.29.1):
 * - FW-I2C-2: AHT lido por hal/i2c_bus com prazo (a biblioteca podia esperar para sempre
 *   segurando o i2cMutex até o watchdog reiniciar a placa). Mesmos valores e contadores.
 * - FW-02: sondagem do barramento I2C a cada ciclo (i2cHealthTick).
 * CHANGELOG 2026-11-21 (v5.23.2):
 * - Preserva o tempo restante até a próxima coleta após reboot via `g_lastTelemetryTs`
 *   (evitando coletas extras que anulavam intervalos de 15/30 min em campo).
 * - Persiste `last_ts` na NVS a cada amostra quando `telemetry_interval_ms >= 5 min`
 *   para manter a cadência mesmo após queda repentina de energia.
 * - Ancora o início do ciclo (`cycleStartMs`) antes da leitura dos sensores,
 *   eliminando o desvio acumulado (+0,53s/amostra) na periodicidade.
 * ===================================================================================
 */
#include "tasks/task_sensors.h"
#include "config/app_config.h"
#include "config/board_pins.h"
#include "config/system_types.h"
#include "core/time_math.h"
#include "core/valve_controller.h"
#include "hal/nvs_store.h"
#include "core/battery_math.h"
#include "core/health_rules.h"
#include "core/soil_reading.h"
#include "hal/i2c_bus.h"
#include "hal/rtc_time_service.h"
#include "hal/sensor_drivers.h"
#include "services/diagnostics_service.h"
#include "services/wdx_link.h"
#include "services/logger.h"
#include "tasks/rtos_sync.h"
#include <WiFi.h>
#include <esp_task_wdt.h>
#include <math.h>

extern volatile bool g_wifiConnected;

static void waitRemainingCadenceOnBoot() {
  RuntimeConfig c = cfgGet();
  uint32_t intervalSec = c.telemetry_interval_ms / 1000UL;
  if (intervalSec < 10UL) return;

  uint32_t lastTs = 0;
  if (lockSem(tsMutex, 50)) {
    lastTs = g_lastTelemetryTs;
    unlockSem(tsMutex);
  }

  uint32_t nowEp = epochNow();
  if (!isValidEpoch(lastTs) || !isValidEpoch(nowEp) || nowEp < lastTs) {
    return;
  }

  uint32_t elapsedSec = nowEp - lastTs;
  if (elapsedSec >= intervalSec) {
    return;
  }

  uint32_t initialRemainingSec = intervalSec - elapsedSec;
  LOGI("[SENSORS][BOOT-CADENCE] Última coleta há %lus (intervalo=%lus). Aguardando %lus para preservar cadência pós-reboot...",
       static_cast<unsigned long>(elapsedSec),
       static_cast<unsigned long>(intervalSec),
       static_cast<unsigned long>(initialRemainingSec));

  uint32_t startWaitMs = msNow();
  uint32_t lastWdtFeedMs = startWaitMs;
  while (true) {
    uint32_t now = msNow();
    if (g_forceImmediateTelemetry.exchange(false)) {
      LOGI("[SENSORS][BOOT-CADENCE] Despertar imediato acionado durante espera pós-boot.");
      break;
    }

    uint32_t deferredTarget = g_deferredTelemetryWakeAtMs.load();
    if (deferredTarget != 0 && timeReached(now, deferredTarget)) {
      g_deferredTelemetryWakeAtMs.store(0);
      LOGI("[SENSORS][BOOT-CADENCE] Despertar adiado (válvula ou configuração) acionado durante espera pós-boot.");
      break;
    }

    uint32_t latestIntervalSec = cfgGet().telemetry_interval_ms / 1000UL;
    uint32_t effectiveRemainingMs = (latestIntervalSec > elapsedSec)
      ? ((latestIntervalSec - elapsedSec) * 1000UL)
      : 0UL;

    uint32_t waitedMs = now - startWaitMs;
    if (waitedMs >= effectiveRemainingMs) break;

    uint32_t leftMs = effectiveRemainingMs - waitedMs;
    uint32_t stepMs = (leftMs > SENSOR_WAKE_POLL_MS) ? SENSOR_WAKE_POLL_MS : leftMs;
    vTaskDelay(pdMS_TO_TICKS(stepMs));

    if (timeReached(msNow(), lastWdtFeedMs + SENSOR_WDT_FEED_MS)) {
      lastWdtFeedMs = msNow();
#ifdef ESP32
      wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
    }
  }
}

void taskSensors(void* pvParameters) {
  (void)pvParameters;
#ifdef ESP32
  wdtAddCurrentTask("sensors");  // v5.33.2 (FW-WDT-CHK-01): retorno conferido
#endif

  waitRemainingCadenceOnBoot();

  for (;;) {
#ifdef ESP32
    wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif

    // Ancora o instante de início ANTES da aquisição para evitar drift acumulado no período
    uint32_t cycleStartMs = msNow();

    g_forceImmediateTelemetry.store(false);
    g_deferredTelemetryWakeAtMs.store(0);

    RuntimeConfig c = cfgGet();
    TelemetryData data{};

    DateTime nowUTC = getSystemTime();
    data.timestamp = normalizeTelemetryTimestamp(nowUTC.unixtime());

    // Em intervalos longos (>= 5 min), salva last_ts na NVS a cada leitura para preservar cadência pós-apagão
    if (c.telemetry_interval_ms >= 300000UL && isValidEpoch(data.timestamp)) {
      persistLastTsIfNeeded(true, data.timestamp);
    }

    data.seq = ++g_telemetrySeq;
    g_seqDirty++;
    persistSeqIfNeeded(false);

    if (lockSem(i2cMutex, I2C_MUTEX_WAIT_MS)) {
      // v5.29.1 (FW-I2C-2): mesma lógica de antes, com leitura/reinício do AHT COM PRAZO
      float tC = 0.0f, rh = 0.0f;
      bool ahtRead = false;
      // v5.35.3 (FW-AHT-ZERO-01): religa ANTES de ler, e não depois da falha. Até a 5.35.2 a leitura que falhava
      // virava 0/0 e o reinício no mesmo ciclo deixava sys.aht_ok = true junto com 0,0 °C / 0 %. Agora aht_ok
      // diz se ESTA leitura valeu. A leitura confere o CRC do AHT20 e a faixa física (core/aht_frame.h).
      if (!g_ahtOk) g_ahtOk = ahtBeginLocked();
      ahtframe::Fault ahtWhy = ahtframe::Fault::Bus;
      if (g_ahtOk && ahtReadLocked(tC, rh, &ahtWhy)) {
        ahtRead = true;
        data.air_temp = roundf(tC * 100.0f) / 100.0f;
        data.air_hum = roundf(rh * 100.0f) / 100.0f;
        // v5.30.0 (FW-07): avisa uma vez quando trava e quando volta
        static sensorwatch::State s_frozen;
        bool was = g_ahtFrozen.load();
        bool now = sensorwatch::update(s_frozen, true, data.air_temp, data.air_hum, msNow(), AHT_FROZEN_HOLD_MS);
        g_ahtFrozen.store(now);
        if (now && !was) {
          LOGW("[AHT] Temperatura e umidade idênticas há %lu h (%.2fC / %.2f%%): sensor possivelmente travado.",
               static_cast<unsigned long>(AHT_FROZEN_HOLD_MS / 3600000UL), data.air_temp, data.air_hum);
        } else if (!now && was) {
          LOGI("[AHT] Sensor voltou a variar.");
        }
      } else {
        g_ahtOk = false;  // o próximo ciclo religa o sensor antes de ler
        data.air_temp = 0.0f;
        data.air_hum = 0.0f;
        g_sensorErrAHT++;
        // Um aviso por motivo (não enche o log com a mesma falha a cada leitura).
        static ahtframe::Fault s_lastWhy = ahtframe::Fault::Ok;
        if (ahtWhy != s_lastWhy) {
          LOGW("[AHT] Leitura descartada (%s); total de falhas %lu.", ahtframe::faultName(ahtWhy),
               static_cast<unsigned long>(g_sensorErrAHT.load()));
          s_lastWhy = ahtWhy;
        }
      }
      // v5.31.0 (SENS-01): barômetro. Sem ele (plaquinha antiga) nada muda.
      if (bmpAddress() != 0) {
        float pHpa = 0.0f, bT = 0.0f;
        if (g_bmpOk && bmpReadLocked(pHpa, bT)) {
          data.pressure_valid = true;
          data.pressure_hpa = roundf(pHpa * 100.0f) / 100.0f;
          data.bmp_temp = roundf(bT * 100.0f) / 100.0f;
        } else {
          g_bmpOk = bmpBeginLocked();
          g_sensorErrBMP++;
        }
      }
      // v5.31.0 (SENS-02): falha POR CANAL; só registra (sys.*), nunca muda a leitura.
      static sensorwatch::HumState s_hum;
      bool wasHum = g_ahtHumFrozen.load();
      bool nowHum = sensorwatch::updateHum(s_hum, ahtRead, data.air_temp, data.air_hum, msNow(),
                                           AHT_HUM_FROZEN_HOLD_MS, AHT_HUM_SAT_HOLD_MS, AHT_HUM_SAT_PCT,
                                           AHT_HUM_MIN_TEMP_SPAN_C);
      g_ahtHumFrozen.store(nowHum);
      if (nowHum && !wasHum) {
        LOGW("[AHT] Umidade parada em %.2f%% enquanto a temperatura variou: canal de umidade possivelmente travado.",
             data.air_hum);
      } else if (!nowHum && wasHum) {
        LOGI("[AHT] Umidade voltou a variar.");
      }
      static sensorwatch::DriftState s_drift;
      bool wasDrift = g_ahtBmpDrift.load();
      bool nowDrift = sensorwatch::updateDrift(s_drift, ahtRead && data.pressure_valid, data.air_temp,
                                               data.bmp_temp, msNow(), AHT_BMP_DRIFT_HOLD_MS, AHT_BMP_DRIFT_MAX_C);
      g_ahtBmpDrift.store(nowDrift);
      if (nowDrift && !wasDrift) {
        LOGW("[AHT] Temperatura do AHT20 (%.2fC) e do BMP280 (%.2fC) diferem há %lu min: um dos dois pode estar com defeito.",
             data.air_temp, data.bmp_temp, static_cast<unsigned long>(AHT_BMP_DRIFT_HOLD_MS / 60000UL));
      } else if (!nowDrift && wasDrift) {
        LOGI("[AHT] AHT20 e BMP280 voltaram a concordar.");
      }
      unlockSem(i2cMutex);
    }
    i2cHealthTick("sensors");  // v5.29.1 (FW-02)
    rtcReprobeTick();          // v5.32.2 (FW-RTC-01): relógio ausente na partida
    heapMinWatchTick("sensors");  // v5.29.1 (FW-MEM-3)

    // SOIL-SAT-01 / SOIL-DIAG-01: a regra é pura (core/soil_reading.h, testada no PC). Leitura fora da
    // faixa é relida no mesmo pacote; só vira falha se nenhuma releitura voltar. Sem trava entre pacotes.
    int rawSolo = readAdcFiltered(PIN_SOLO);
    soilread::Result soil = soilread::confirm(rawSolo, nullptr, 0, SOIL_RAW_MIN_VALID, SOIL_RAW_MAX_VALID);
    if (soil.kind != soilread::Ok) {
      int rereads[SOIL_CONFIRM_REREADS];
      for (int i = 0; i < SOIL_CONFIRM_REREADS; i++) {
        vTaskDelay(pdMS_TO_TICKS(SOIL_CONFIRM_GAP_MS));
        rereads[i] = readAdcFiltered(PIN_SOLO);
      }
      soil = soilread::confirm(rawSolo, rereads, SOIL_CONFIRM_REREADS, SOIL_RAW_MIN_VALID, SOIL_RAW_MAX_VALID);
    }
    data.soil_raw = soil.raw;
    data.soil_fault = (soil.kind != soilread::Ok);
    data.soil_fault_kind = static_cast<uint8_t>(soil.kind);
    data.soil_mv = static_cast<uint16_t>(analogReadMilliVolts(PIN_SOLO));
    data.soil_moisture = data.soil_fault
      ? 0
      : soilread::percent(soil.raw, c.soil_raw_dry, c.soil_raw_wet, SOIL_CALIB_MIN_DELTA);
    {
      // Uma linha na entrada e outra na saída da falha (antes: um aviso por pacote).
      static uint8_t s_prevSoilKind = soilread::Ok;
      if (data.soil_fault_kind != s_prevSoilKind) {
        if (soil.kind == soilread::High) {
          LOGW("[SOIL] Leitura ALTA (raw=%d > %d, %u mV): sensor fora do solo, seco além da escala ou saída acima do ADC.",
               soil.raw, SOIL_RAW_MAX_VALID, static_cast<unsigned>(data.soil_mv));
        } else if (soil.kind == soilread::Low) {
          LOGW("[SOIL] Leitura BAIXA (raw=%d < %d, %u mV): cabo solto ou sensor sem alimentação.",
               soil.raw, SOIL_RAW_MIN_VALID, static_cast<unsigned>(data.soil_mv));
        } else {
          LOGI("[SOIL] Leitura voltou à faixa (raw=%d, %u mV, %d%%).",
               soil.raw, static_cast<unsigned>(data.soil_mv), data.soil_moisture);
        }
        s_prevSoilKind = data.soil_fault_kind;
      }
    }

    int rawLuz = readAdcFiltered(PIN_LUZ);
    data.light_level = constrain(map(rawLuz, 0, ADC_MAX_12BIT, 0, 100), 0, 100);

    data.rain_detected = sampleRainSensorNow(data.rain_raw, data.rain_pct);

    long somaUV = 0;
    for (int i = 0; i < 16; i++) {
      somaUV += analogRead(PIN_UV);
      vTaskDelay(1);
    }
    float uv_raw = (((static_cast<float>(somaUV) / 16.0f) * ADC_VREF_VOLTS) / static_cast<float>(ADC_MAX_12BIT)) / UV_SENSOR_GAIN;
    if (uv_raw < UV_MIN_NOISE_FLOOR) uv_raw = 0.0f;
    data.uv_index = roundf(uv_raw * 100.0f) / 100.0f;

#if ENABLE_BATTERY_MONITOR
    // v5.31.0 (BAT-01): bateria de reserva (divisor no PIN_BATTERY)
    {
      static float s_batV = 0.0f;
      static bool s_haveBat = false;
      float v = battery::pinMvToBatteryV(readBatteryPinMv(), BATTERY_DIVIDER_RATIO);
      s_batV = battery::smooth(s_batV, s_haveBat, v, BATTERY_SMOOTH_ALPHA);
      s_haveBat = true;
      data.battery_present = battery::present(s_batV, BATTERY_PRESENT_MIN_V);
      if (data.battery_present) {
        data.battery_v = roundf(s_batV * 100.0f) / 100.0f;
        data.battery_pct = battery::percent(s_batV, BATTERY_EMPTY_V, BATTERY_FULL_V);
        bool wasLow = g_batteryLow.load();
        bool low = battery::lowState(wasLow, s_batV, BATTERY_LOW_V, BATTERY_LOW_HYST_V);
        g_batteryLow.store(low);
        if (low && !wasLow) LOGW("[BAT] Bateria fraca: %.2f V (%d%%).", data.battery_v, data.battery_pct);
        else if (!low && wasLow) LOGI("[BAT] Bateria recuperada: %.2f V.", data.battery_v);
      } else {
        g_batteryLow.store(false);
      }
    }
#endif

    bool valveOn = false;
    uint32_t offMs = 0;
    valveReadStateAtomic(valveOn, offMs);
    data.sampled_valve_state = valveOn ? 1 : 0;
    data.sampled_valve_rem_s = 0;
    if (valveOn && offMs != 0) {
      uint32_t now = msNow();
      if (!timeReached(now, offMs)) {
        data.sampled_valve_rem_s = static_cast<uint32_t>((offMs - now) / 1000UL);
      }
    }
    data.sampled_heap = static_cast<uint32_t>(esp_get_free_heap_size());
    data.sampled_wifi_conn = g_wifiConnected;
    data.sampled_rssi = g_wifiConnected ? WiFi.RSSI() : 0;

    // v5.34.0 (FW-LOG-LVL-01): INF (antes DBG). Com o nível novo (2 = sem DBG) a linha da leitura
    // continua no monitor: tools/debug/solo_bancada.py depende dela, e no jardim (15-30 min) são
    // 48-96 linhas por dia. Não vai para a caixa-preta (INF).
    LOGI("[SENSORS] seq=%lu ts=%lu temp=%.2fC hum=%.2f%% p=%.2fhPa soil=%d%%(raw=%d fault=%d) luz=%d%% chuva=%d%%(raw=%d det=%d) uv=%.2f soil_mv=%u",
         static_cast<unsigned long>(data.seq), static_cast<unsigned long>(data.timestamp),
         data.air_temp, data.air_hum, data.pressure_valid ? data.pressure_hpa : 0.0f,
         data.soil_moisture, data.soil_raw, static_cast<int>(data.soil_fault),
         data.light_level, data.rain_pct, data.rain_raw, static_cast<int>(data.rain_detected), data.uv_index,
         static_cast<unsigned>(data.soil_mv));

    if (lockSem(dataMutex, 100)) {
      g_latestData = data;
      unlockSem(dataMutex);
    }

    if (xQueueSend(sensorQueue, &data, 0) != pdPASS) {
      g_telemetryDropped++;
      LOGW("[SENSORS] Fila de memória cheia (dropped=%lu)! Descartando amostra mais antiga.",
           static_cast<unsigned long>(g_telemetryDropped.load()));
      TelemetryData dropped{};
      xQueueReceive(sensorQueue, &dropped, 0);
      xQueueSend(sensorQueue, &data, 0);
    }

    uint32_t lastWdtFeedMs = msNow();
    while (true) {
      uint32_t now = msNow();
      if (g_forceImmediateTelemetry.exchange(false)) {
        LOGI("[SENSORS] Despertar imediato acionado! Coletando nova amostra...");
        break;
      }

      uint32_t deferredTarget = g_deferredTelemetryWakeAtMs.load();
      if (deferredTarget != 0 && timeReached(now, deferredTarget)) {
        g_deferredTelemetryWakeAtMs.store(0);
        LOGI("[SENSORS] Despertar adiado (válvula ou configuração) concluído! Coletando nova amostra...");
        break;
      }

      RuntimeConfig latestCfg = cfgGet();
      uint32_t targetIntervalMs = latestCfg.telemetry_interval_ms;
      uint32_t elapsedMs = now - cycleStartMs;
      if (elapsedMs >= targetIntervalMs) break;

      uint32_t remainingMs = targetIntervalMs - elapsedMs;
      uint32_t stepMs = (remainingMs > SENSOR_WAKE_POLL_MS) ? SENSOR_WAKE_POLL_MS : remainingMs;
      vTaskDelay(pdMS_TO_TICKS(stepMs));

      if (timeReached(msNow(), lastWdtFeedMs + SENSOR_WDT_FEED_MS)) {
        lastWdtFeedMs = msNow();
#ifdef ESP32
        wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
      }
    }
  }
}