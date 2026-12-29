/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/services/diagnostics_service.cpp
 * RESPONSÁVEL PELA ALTERAÇÃO: Revisão de Segurança (Bloco 2 — F4.2 Tópico ack_receipt)
 * REVISÃO: 2026-12-19 UTC (v5.35.2: travamento lento, sys.crash_slow, FW-CRASH-SLOW-01);
 *          2026-12-08 (v5.31.0: sensors.pressure_hpa, sys.bmp_*, sys.aht_hum_frozen,
 *          sys.aht_drift, sys.battery_*, sys.stk); 2026-12-07 (v5.30.3: sys.ack_outbox_free;
 *          v5.30.1: schema 3, contadores de erro só quando > 0 (FW-JSON-2);
 *          v5.30.0: sys.sd_free_mb, sd_used_pct, hist_days, hist_del, aht_frozen;
 *          v5.29.1: modo seguro por reinícios em série (FW-04); sys.i2c_err,
 *          i2c_rec, heap_min_up, safe, crash_streak; sensores com 2 casas e corte de campos de
 *          diagnóstico se a linha passar do limite do cartão (FW-JSON-1);
 *          v5.28.1: sys.sd_repair, sd_lost, sd_vfail, sd_boot_try, heap_min, heap_blk;
 *          v5.28.0: sys.csv_err, sys.sd_del_err, sys.sd_torn, sys.q_full)
 * PROPÓSITO: Implementação das métricas de diagnóstico, identificação de boot,
 *            tópicos MQTT isolados (`command` vs `ack_receipt`) e serialização JSON
 *            de Telemetria (Schema V3 desde a v5.30.1: contadores de erro só quando > 0) e Presença.
 * ===================================================================================
 */
#include "services/diagnostics_service.h"
#include "services/local_controls.h"
#include "core/ack_outbox.h"
#include "core/time_math.h"
#include "core/valve_controller.h"
#include "core/health_rules.h"
#include "core/telemetry_json.h"
#include "core/soil_reading.h"
#include "hal/nvs_store.h"
#include "hal/rtc_time_service.h"
#include "hal/sensor_drivers.h"
#include "hal/sd_telemetry_wal.h"
#include "hal/i2c_bus.h"
#include "services/mqtt_link.h"
#include "services/ota_manager.h"
#include "services/logger.h"
#include "services/wdx_link.h"
#include "services/blackbox.h"
#include "tasks/rtos_sync.h"
#include <ArduinoJson.h>
#include <Preferences.h>
#include <WiFi.h>
#include <esp_heap_caps.h>
#ifdef ESP32
#include <esp_task_wdt.h>
#endif

#if __has_include("secrets.h")
  #include "secrets.h"
#else
  #error "secrets.h não encontrado. Garanta que está em firmware/include/secrets.h"
#endif

extern volatile bool g_wifiConnected;

char g_topicTelemetry[128];
char g_topicCommand[128];
char g_topicAck[128];
char g_topicAckReceipt[128];
char g_topicPresence[128];

char     g_runningPartition[16] = "unknown";
bool     g_partitionNeedsVerify = false;
bool     g_appSelfTestPending   = false;
uint32_t g_wifiConnectedSinceMs = 0;

std::atomic<uint32_t> g_sdWriteErrors{0};
std::atomic<uint32_t> g_sdCorruptLines{0};
std::atomic<uint32_t> g_wifiDisconnects{0};
std::atomic<uint32_t> g_mqttReconnects{0};
std::atomic<uint32_t> g_mqttSessionSeq{0};
std::atomic<uint32_t> g_sensorErrAHT{0};
std::atomic<uint32_t> g_rainInterlocks{0};
std::atomic<uint32_t> g_ackDrops{0};
std::atomic<uint32_t> g_cmdRejected{0};  // v5.25.2 (Fase 3C)
std::atomic<uint32_t> g_telemetryDropped{0};
std::atomic<uint8_t>  g_wdtAddFail{0};  // v5.33.2 (FW-WDT-CHK-01): tarefas que não entraram no watchdog

uint32_t    g_bootCount   = 0;

// v5.25.0 (Fase 3B): modo seguro de energia
uint8_t           g_brownoutStreak = 0;
std::atomic<bool> g_brownoutStreakClearRequested{false};
static volatile bool     s_powerSafeModeActive  = false;
static volatile uint32_t s_powerSafeModeUntilMs = 0;

static void initBrownoutSafeMode(esp_reset_reason_t rr) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  uint8_t streak = p.isKey(K_BO_STREAK) ? p.getUChar(K_BO_STREAK, 0) : 0;
  if (rr == ESP_RST_BROWNOUT) {
    if (streak < 255) streak++;
    p.putUChar(K_BO_STREAK, streak);
  }
  p.end();
  g_brownoutStreak = streak;
  if (streak >= POWER_SAFE_MODE_BROWNOUT_THRESHOLD) {
    s_powerSafeModeUntilMs = msNow() + POWER_SAFE_MODE_DURATION_MS;
    s_powerSafeModeActive = true;
    LOGE("[POWER][SAFE-MODE] %u brownouts seguidos: comandos ON bloqueados por %lu min. Verifique a fonte!",
         static_cast<unsigned>(streak), static_cast<unsigned long>(POWER_SAFE_MODE_DURATION_MS / 60000UL));
  } else if (streak > 0) {
    LOGW("[POWER] Serie de brownouts=%u (limite=%u).", static_cast<unsigned>(streak),
         static_cast<unsigned>(POWER_SAFE_MODE_BROWNOUT_THRESHOLD));
  }
}

// v5.29.1 (FW-04): série de reinícios anormais (panic/watchdog) com menos de CRASH_STREAK_CLEAR_MS de uso
// (3 min até a 5.35.0; 10 min desde a 5.35.1, FW-CRASH-WINDOW-01).
uint8_t                  g_crashStreak = 0;
// v5.35.2 (FW-CRASH-SLOW-01): nível do travamento "lento" (balde furado; regra em core/health_rules.h).
std::atomic<uint8_t>     g_crashSlow{0};
static uint32_t          s_crashSlowLeaksDone = 0;  // furos já aplicados neste boot
std::atomic<uint32_t>    g_heapMinUptimeS{0};
static volatile bool     s_crashSafeModeActive  = false;
static volatile uint32_t s_crashSafeModeUntilMs = 0;
static bool              s_crashStreakCleared   = false;

void initCrashLoopGuard() {
  esp_reset_reason_t rr = esp_reset_reason();
  bool abnormal = (rr == ESP_RST_PANIC || rr == ESP_RST_INT_WDT ||
                   rr == ESP_RST_TASK_WDT || rr == ESP_RST_WDT);
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  uint8_t streak = p.isKey(K_CRASH_STREAK) ? p.getUChar(K_CRASH_STREAK, 0) : 0;
  uint8_t next = crashloop::nextStreak(streak, abnormal);
  if (next != streak) p.putUChar(K_CRASH_STREAK, next);
  // v5.35.2 (FW-CRASH-SLOW-01): conta de longo prazo. Travamento de outra versão não conta para esta.
  String slowVer = p.isKey(K_CRASH_SLOW_V) ? p.getString(K_CRASH_SLOW_V, "") : String("");
  const bool sameFw = (strcmp(slowVer.c_str(), FW_VERSION) == 0);
  const uint8_t slowOld = p.isKey(K_CRASH_SLOW) ? p.getUChar(K_CRASH_SLOW, 0) : 0;
  const uint8_t slowNew = crashslow::onBoot(slowOld, abnormal, sameFw, CRASH_SLOW_MAX_LEVEL);
  if (!sameFw) p.putString(K_CRASH_SLOW_V, FW_VERSION);
  if (slowNew != slowOld) {
    if (slowNew == 0) p.remove(K_CRASH_SLOW);
    else p.putUChar(K_CRASH_SLOW, slowNew);
  }
  p.end();
  g_crashStreak = next;
  g_crashSlow.store(slowNew);
  if (crashslow::alertOn(slowNew, CRASH_SLOW_ALERT_LEVEL)) {
    LOGE("[CRASH-SLOW] Nível %u de %u (alerta a partir de %u; último reinício: %s): a estação vem travando "
         "de tempos em tempos. Telemetria com health=alert; a válvula NÃO é bloqueada. Cada %lu h sem travar tira 1.",
         static_cast<unsigned>(slowNew), static_cast<unsigned>(CRASH_SLOW_MAX_LEVEL),
         static_cast<unsigned>(CRASH_SLOW_ALERT_LEVEL), resetReasonName(rr),
         static_cast<unsigned long>(CRASH_SLOW_LEAK_MS / 3600000UL));
  } else if (slowNew > 0) {
    LOGW("[CRASH-SLOW] Nível %u (alerta a partir de %u; cada %lu h sem travar tira 1).",
         static_cast<unsigned>(slowNew), static_cast<unsigned>(CRASH_SLOW_ALERT_LEVEL),
         static_cast<unsigned long>(CRASH_SLOW_LEAK_MS / 3600000UL));
  }
  if (crashloop::safeModeOn(next, CRASH_LOOP_THRESHOLD)) {
    s_crashSafeModeUntilMs = msNow() + CRASH_SAFE_MODE_DURATION_MS;
    s_crashSafeModeActive = true;
    LOGE("[CRASH-LOOP][SAFE-MODE] %u reinícios anormais seguidos (último: %s): LIGAR bloqueado por %lu min. "
         "Wi-Fi, MQTT, telemetria e OTA continuam para diagnóstico.",
         static_cast<unsigned>(next), resetReasonName(rr),
         static_cast<unsigned long>(CRASH_SAFE_MODE_DURATION_MS / 60000UL));
  } else if (next > 0) {
    LOGW("[CRASH-LOOP] Série de reinícios anormais=%u (limite=%u; zera com %lu min de uso).",
         static_cast<unsigned>(next), static_cast<unsigned>(CRASH_LOOP_THRESHOLD),
         static_cast<unsigned long>(CRASH_STREAK_CLEAR_MS / 60000UL));
  }
}

bool crashSafeModeActive() {
  if (!s_crashSafeModeActive) return false;
  if (timeReached(msNow(), s_crashSafeModeUntilMs)) {
    s_crashSafeModeActive = false;
    return false;
  }
  return true;
}

// v5.35.2 (FW-CRASH-SLOW-01): cada CRASH_SLOW_LEAK_MS de uso seguido sem travar tira 1 do nível.
static void crashSlowTick() {
  const uint8_t level = g_crashSlow.load();
  if (level == 0) return;
  const uint32_t due = crashslow::leaksDue(uptimeMs64(), CRASH_SLOW_LEAK_MS);
  if (due <= s_crashSlowLeaksDone) return;
  uint32_t done = s_crashSlowLeaksDone;
  const uint8_t next = crashslow::afterLeak(level, due, done);
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;  // NVS ocupada: tenta de novo na próxima volta
  if (next == 0) {
    if (p.isKey(K_CRASH_SLOW)) p.remove(K_CRASH_SLOW);
  } else {
    p.putUChar(K_CRASH_SLOW, next);
  }
  p.end();
  s_crashSlowLeaksDone = done;
  g_crashSlow.store(next);
  LOGI("[CRASH-SLOW] Nível %u -> %u (%lu h de uso sem travar).", static_cast<unsigned>(level),
       static_cast<unsigned>(next), static_cast<unsigned long>(CRASH_SLOW_LEAK_MS / 3600000UL));
}

static void crashLoopTick(uint32_t nowMs) {
  crashSlowTick();
  if (s_crashSafeModeActive && timeReached(nowMs, s_crashSafeModeUntilMs)) {
    s_crashSafeModeActive = false;
    LOGW("[CRASH-LOOP][SAFE-MODE] Modo seguro expirou (30 min estável); LIGAR liberado.");
  }
  if (s_crashStreakCleared || g_crashStreak == 0) return;
  (void)nowMs;
  if (uptimeMs64() < CRASH_STREAK_CLEAR_MS) return;  // v5.33.0 (FW-WRAP-01): uptime em 64 bits
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (p.isKey(K_CRASH_STREAK)) p.remove(K_CRASH_STREAK);
  p.end();
  s_crashStreakCleared = true;
  LOGI("[CRASH-LOOP] Série de reinícios anormais zerada (%lu min de uso sem travar).",
       static_cast<unsigned long>(CRASH_STREAK_CLEAR_MS / 60000UL));
  g_crashStreak = 0;
}

void heapMinWatchTick(const char* where) {
  static std::atomic<uint32_t> s_logged{0};
  uint32_t cur = static_cast<uint32_t>(esp_get_minimum_free_heap_size());
  uint32_t last = s_logged.load();
  if (!heapwatch::shouldLogNewMin(last, cur, HEAP_MIN_LOG_STEP_BYTES)) return;
  if (!s_logged.compare_exchange_strong(last, cur)) return;  // outra task acabou de registrar
  uint32_t up = static_cast<uint32_t>(msNow() / 1000UL);
  g_heapMinUptimeS.store(up ? up : 1U);
  bool valveOn = false;
  uint32_t offAt = 0;
  valveReadStateAtomic(valveOn, offAt);
  if (last == 0) {
    LOGI("[MEM] Mínimo de RAM desde o boot: %lu B (uptime=%lus, em %s).",
         static_cast<unsigned long>(cur), static_cast<unsigned long>(up), where ? where : "-");
    return;
  }
  LOGW("[MEM] NOVO MÍNIMO de RAM: %lu B (antes %lu B) | uptime=%lus | ponto=%s | livre=%lu B | maior bloco=%lu B "
       "| wifi=%d mqtt=%d ota=%d sd=%d valvula=%d",
       static_cast<unsigned long>(cur), static_cast<unsigned long>(last), static_cast<unsigned long>(up),
       where ? where : "-", static_cast<unsigned long>(esp_get_free_heap_size()),
       static_cast<unsigned long>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT)),
       g_wifiConnected ? 1 : 0, g_mqttConnected ? 1 : 0, g_otaInProgress ? 1 : 0, g_sdOk ? 1 : 0,
       valveOn ? 1 : 0);
}

bool powerSafeModeActive() {
  if (!s_powerSafeModeActive) return false;
  if (timeReached(msNow(), s_powerSafeModeUntilMs)) {
    s_powerSafeModeActive = false;
    return false;
  }
  return true;
}

void powerStabilityTick(uint32_t nowMs) {
  crashLoopTick(nowMs);  // v5.29.1 (FW-04)
  if (s_powerSafeModeActive && timeReached(nowMs, s_powerSafeModeUntilMs)) {
    s_powerSafeModeActive = false;
    LOGW("[POWER][SAFE-MODE] Modo seguro expirou; comandos ON liberados.");
  }
  if (g_brownoutStreak == 0) {
    g_brownoutStreakClearRequested.store(false);
    return;
  }
  bool byCycle = g_brownoutStreakClearRequested.exchange(false);
  bool byUptime = uptimeMs64() >= POWER_BROWNOUT_STREAK_CLEAR_MS;  // v5.33.0 (FW-WRAP-01)
  if (!byCycle && !byUptime) return;
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (p.isKey(K_BO_STREAK)) p.remove(K_BO_STREAK);
  p.end();
  LOGI("[POWER] Serie de brownouts zerada (%s).", byCycle ? "rega_completa" : "uptime_estavel");
  g_brownoutStreak = 0;
}
char        g_bootId[17]  = {0};
const char* g_resetReason = "unknown";

void buildMqttTopics() {
  snprintf(g_topicTelemetry,  sizeof(g_topicTelemetry),  "%s/%s/telemetry",   AGROSMART_TOPIC_PREFIX, THINGNAME);
  snprintf(g_topicCommand,    sizeof(g_topicCommand),    "%s/%s/command",     AGROSMART_TOPIC_PREFIX, THINGNAME);
  snprintf(g_topicAck,        sizeof(g_topicAck),        "%s/%s/ack",         AGROSMART_TOPIC_PREFIX, THINGNAME);
  snprintf(g_topicAckReceipt, sizeof(g_topicAckReceipt), "%s/%s/ack_receipt", AGROSMART_TOPIC_PREFIX, THINGNAME);
  snprintf(g_topicPresence,   sizeof(g_topicPresence),   "%s/%s/presence",    AGROSMART_TOPIC_PREFIX, THINGNAME);
}

const char* resetReasonName(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:   return "poweron";
    case ESP_RST_EXT:       return "ext_reset";
    case ESP_RST_SW:        return "sw_reset";
    case ESP_RST_PANIC:     return "panic";
    case ESP_RST_INT_WDT:   return "int_wdt";
    case ESP_RST_TASK_WDT:  return "task_wdt";
    case ESP_RST_WDT:       return "other_wdt";
    case ESP_RST_DEEPSLEEP: return "deepsleep";
    case ESP_RST_BROWNOUT:  return "brownout";
    case ESP_RST_SDIO:      return "sdio";
    default:                return "unknown";
  }
}

void persistBootCount() {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  p.putUInt(K_BOOT_CNT, g_bootCount);
  p.end();
}

bool wdtAddCurrentTask(const char* taskName) {
#ifdef ESP32
  const esp_err_t err = esp_task_wdt_add(NULL);
  if (err == ESP_OK) return true;
  if (g_wdtAddFail.load() < 255) g_wdtAddFail++;
  LOGE("[WDT] Tarefa '%s' NÃO entrou no watchdog (err=0x%x): travamento dela não seria detectado; "
       "OTA desta versão não será aprovado.", taskName ? taskName : "?", static_cast<unsigned>(err));
  return false;
#else
  (void)taskName;
  return true;
#endif
}

void restartWithIntent(const char* why) {
  restartIntentRecord(why);
  delay(50);  // deixa a linha [REBOOT] sair pela serial
  ESP.restart();
}

void initBootDiagnostics() {
  g_resetReason = resetReasonName(esp_reset_reason());
  Preferences p;
  if (p.begin(NVS_NS, true)) {
    g_bootCount = p.getUInt(K_BOOT_CNT, 0);
    p.end();
  }
  g_bootCount++;
  persistBootCount();
  initBrownoutSafeMode(esp_reset_reason());
  uint32_t r1 = static_cast<uint32_t>(esp_random());
  uint32_t r2 = static_cast<uint32_t>(esp_random());
  snprintf(g_bootId, sizeof(g_bootId), "%08lX%08lX",
           static_cast<unsigned long>(r1), static_cast<unsigned long>(r2));
  LOGM("[BOOT][DIAG] boot_id=%s | boot_count=%lu | reset_reason=%s",
       g_bootId, static_cast<unsigned long>(g_bootCount), g_resetReason);
}

void printConfig() {
  RuntimeConfig c = cfgGet();
  uint32_t freeHeap = esp_get_free_heap_size();
  uint32_t maxBlock = heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);
  LOGI("FW=%s | PART=%s | THING=%s | schema=%d | freeHeap=%lu B | maxContigBlock=%lu B",
       FW_VERSION, g_runningPartition, THINGNAME, TELEMETRY_SCHEMA_VERSION,
       static_cast<unsigned long>(freeHeap),
       static_cast<unsigned long>(maxBlock));
  LOGI("[MQTT] telemetry=%s | command=%s | ack=%s | ack_receipt=%s | presence=%s",
       g_topicTelemetry, g_topicCommand, g_topicAck, g_topicAckReceipt, g_topicPresence);
  LOGI("[NVS] tele_int=%lu ms, soil(dry=%d wet=%d), seq=%lu, pend_off=%lu, boot_cnt=%lu",
       static_cast<unsigned long>(c.telemetry_interval_ms), c.soil_raw_dry, c.soil_raw_wet,
       static_cast<unsigned long>(g_telemetrySeq.load()), static_cast<unsigned long>(g_pendingOffset),
       static_cast<unsigned long>(g_bootCount));
}

void makeTelemetryId(char* out, size_t outSz, uint32_t ts, uint32_t seq) {
  snprintf(out, outSz, "%s:%lu:%lu", THINGNAME, static_cast<unsigned long>(ts), static_cast<unsigned long>(seq));
}

bool buildPresenceJson(const char* state, const char* kind, uint32_t sessionSeq,
                       char* out, size_t outSz, uint32_t& outLen) {
  if (!state || !out || outSz < 8) return false;

  static StaticJsonDocument<448> doc;
  doc.clear();

  doc["device_id"] = THINGNAME;
  doc["state"] = state;
  doc["kind"]  = kind ? kind : "evt";
  doc["fw"]    = FW_VERSION;
  doc["part"]  = g_runningPartition;
  doc["uptime_ms"] = msNow();
  doc["boot_id"] = g_bootId;
  doc["boot_count"] = g_bootCount;
  doc["session_seq"] = sessionSeq;
  doc["reset_reason"] = g_resetReason;
  // v5.25.1 (Fase 3B): true enquanto a particao nova esta em observacao (ainda reversivel)
  doc["ota_pending_verify"] = (g_partitionNeedsVerify || g_appSelfTestPending);

  uint32_t curEpoch = epochNow();
  if (isValidEpoch(curEpoch)) {
    doc["epoch"] = curEpoch;
  }

  // v5.25.2 (Fase 3C): IP local nao e mais enviado a nuvem (minimizacao de dados).

  outLen = static_cast<uint32_t>(serializeJson(doc, out, outSz));
  if (outLen == 0 || outLen >= outSz) return false;
  out[outLen] = '\0';
  return true;
}

bool buildTelemetryJson(const TelemetryData& d, char* out, size_t outSz, uint32_t& outLen) {
  // v5.31.0: 2048 -> 2560 (pressão, bmp_*, stk e bateria: ~13 membros a mais; estimativa da
  // versão anterior ~1,6 KB de 2 KB). Estático (.bss), não sai do heap. overflowed() continua vigiando.
  static StaticJsonDocument<2560> doc;  // v5.26.0: +campos do outbox v2
  doc.clear();

  RuntimeConfig cfgSnap = cfgGet();

  doc["device_id"] = THINGNAME;
  doc["timestamp"] = d.timestamp;
  doc["telemetry_seq"] = d.seq;

  char tid[80];
  makeTelemetryId(tid, sizeof(tid), d.timestamp, d.seq);
  doc["telemetry_id"] = tid;

  JsonObject s = doc.createNestedObject("sensors");
  teljson::setFixed2(s, "air_temp", d.air_temp);       // v5.29.1: "27.31" (era "27.30999947")
  teljson::setFixed2(s, "air_humidity", d.air_hum);
  s["soil_moisture"] = d.soil_moisture;
  s["soil_raw"] = d.soil_raw;
  s["soil_fault"] = d.soil_fault;
  // SOIL-DIAG-01: tipo da falha só quando há falha ("high" = fora do solo/saturado, "low" = cabo/alimentação)
  if (const char* soilKind = soilread::kindLabel(static_cast<soilread::Kind>(d.soil_fault_kind))) {
    s["soil_fault_kind"] = soilKind;
  }
  s["soil_mv"] = d.soil_mv;
  s["light_level"] = d.light_level;
  s["rain_raw"] = d.rain_raw;
  s["rain_pct"] = d.rain_pct;
  s["rain_detected"] = d.rain_detected;
  teljson::setFixed2(s, "uv_index", d.uv_index);
  // v5.31.0 (SENS-01): só com leitura boa do BMP280 (ausente = sem barômetro ou leitura ruim)
  if (d.pressure_valid) teljson::setFixed2(s, "pressure_hpa", d.pressure_hpa);

  const char* tsSourceSnapshot = "rtc";
  if (lockSem(tsMutex, 10)) {
    tsSourceSnapshot = g_lastTsSource;
    unlockSem(tsMutex);
  }

  // v5.31.0: barômetro que existe e não responde também é alerta (plaquinha sem BMP não é)
  bool anyHardwareAlert = (!g_sdOk || !g_rtcOk || !g_ahtOk || d.soil_fault || (bmpAddress() != 0 && !g_bmpOk));

  JsonObject sys = doc.createNestedObject("sys");
  // v5.30.1 (FW-JSON-2, schema 3): contadores de ERRO via teljson::setCounter -> só entram
  // quando > 0 (ausente = 0). Estado e identificação continuam sempre presentes.
  sys["fw"] = FW_VERSION;
  sys["part"] = g_runningPartition;
  sys["schema"] = TELEMETRY_SCHEMA_VERSION;
  sys["health"] = anyHardwareAlert ? "alert" : "ok";
  sys["uptime_s"] = static_cast<uint32_t>(msNow() / 1000UL);
  sys["heap"] = d.sampled_heap > 0 ? d.sampled_heap : static_cast<uint32_t>(esp_get_free_heap_size());
  if (d.sampled_wifi_conn) {
    sys["rssi"] = d.sampled_rssi;
  } else if (g_wifiConnected) {
    sys["rssi"] = WiFi.RSSI();
  }

  sys["boot_id"] = g_bootId;
  sys["boot_count"] = g_bootCount;
  sys["session_seq"] = g_mqttSessionSeq.load();
  sys["reset_reason"] = g_resetReason;
  sys["ts_source"] = tsSourceSnapshot;
  sys["tele_int_ms"] = cfgSnap.telemetry_interval_ms;
  sys["soil_dry"] = cfgSnap.soil_raw_dry;
  sys["soil_wet"] = cfgSnap.soil_raw_wet;
  sys["wifi_disc"] = g_wifiDisconnects.load();
  sys["mqtt_reconn"] = g_mqttReconnects.load();
  sys["aht_err"] = g_sensorErrAHT.load();
  teljson::setCounter(sys, "bmp_err", g_sensorErrBMP.load());  // v5.31.0 (SENS-01)
  if (d.pressure_valid) teljson::setFixed2(sys, "bmp_temp", d.bmp_temp);
  teljson::setCounter(sys, "rain_interlocks", g_rainInterlocks.load());
  teljson::setCounter(sys, "ack_drops", g_ackDrops.load());
  teljson::setCounter(sys, "cmd_rejected", g_cmdRejected.load());  // v5.25.2 (Fase 3C)
  if (lockSem(durableAckMutex, 10)) {
    unsigned pendingAcks = 0, usedAcks = 0;
    for (unsigned i = 0; i < agroack::CAPACITY; ++i) {
      if (g_durableAcks.records[i].kind != agroack::Empty) ++usedAcks;
      if (g_durableAcks.records[i].kind == agroack::Terminal) ++pendingAcks;
    }
    sys["ack_outbox_pending"] = pendingAcks;
    sys["ack_outbox_used"] = usedAcks;
    // v5.30.3 (FW-ACK-7): vagas realmente livres (vazias + entregues, que são reaproveitáveis).
    // `ack_outbox_used` conta as entregues como ocupadas e o site mostrava "0 de 8 livres".
    sys["ack_outbox_free"] = g_durableAcks.freeSlots();
    sys["ack_outbox_fault"] = g_durableAcks.fault;
    // v5.26.0 (Fase 4.0-E): saúde do outbox v2
    teljson::setCounter(sys, "ack_evicted", g_durableAcks.evicted);
    teljson::setCounter(sys, "ack_repaired", g_durableAcks.repaired);
    teljson::setCounter(sys, "ack_write_fail", g_durableAcks.writeFailures);
    if (g_durableAcks.fault) sys["health"] = "alert";
    unlockSem(durableAckMutex);
  } else {
    sys["ack_outbox_pending"] = nullptr;
    sys["ack_outbox_fault"] = nullptr;
  }
  teljson::setCounter(sys, "ack_besteffort", g_ackBestEffort.load());
  teljson::setCounter(sys, "ack_abandoned", g_ackAbandoned.load());
  sys["flood_rejects"] = g_floodRejects.load();
  {
    int32_t nvsFree = g_nvsFreeEntries.load();
    if (nvsFree >= 0) sys["nvs_free"] = nvsFree; else sys["nvs_free"] = nullptr;
  }
  teljson::setCounter(sys, "telemetry_dropped", g_telemetryDropped.load());

  sys["sd_ok"] = g_sdOk;
  sys["rtc_ok"] = g_rtcOk;
  sys["aht_ok"] = g_ahtOk;
  sys["soil_fault"] = d.soil_fault;
  teljson::setCounter(sys, "sd_err", g_sdWriteErrors.load());
  // v5.32.2 (FW-SD-HEALTH-01): há quanto tempo foi o último erro (o site separa "recuperou" de "recente")
  if (g_sdWriteErrors.load() > 0) sys["sd_err_ago"] = sdSecondsSinceLastError();
  teljson::setCounter(sys, "corrupt_lines", g_sdCorruptLines.load());
  // v5.28.0: saúde do cartão (histórico CSV, remoções, caudas cortadas, fila cheia)
  teljson::setCounter(sys, "csv_err", g_csvErrors.load());
  teljson::setCounter(sys, "sd_del_err", g_sdDeleteErrors.load());
  teljson::setCounter(sys, "sd_torn", g_sdTornTails.load());
  teljson::setCounter(sys, "q_full", g_queueFullRejects.load());
  // v5.28.1: conferência da fila, montagem do boot e saúde da memória (OTA)
  teljson::setCounter(sys, "sd_repair", g_sdAppendRepairs.load());
  teljson::setCounter(sys, "sd_lost", g_sdAppendLost.load());
  teljson::setCounter(sys, "sd_vfail", g_sdVerifyFails.load());
  sys["sd_boot_try"] = g_sdBootAttempts;
  sys["heap_min"] = static_cast<uint32_t>(esp_get_minimum_free_heap_size());
  sys["heap_blk"] = static_cast<uint32_t>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT));
  // v5.29.1 (FW-MEM-3): quando (segundos de uso) o mínimo de RAM aconteceu
  if (g_heapMinUptimeS.load() > 0) sys["heap_min_up"] = g_heapMinUptimeS.load();
  // v5.29.1 (FW-02): barramento I2C (só quando houve problema, para não gastar a linha)
  if (g_i2cErrors.load() > 0) sys["i2c_err"] = g_i2cErrors.load();
  if (g_i2cRecoveries.load() > 0) sys["i2c_rec"] = g_i2cRecoveries.load();
  // v5.29.1 (FW-04): modo seguro ativo (energia e/ou travamentos) e série de travamentos
  {
    bool pw = powerSafeModeActive();
    bool cr = crashSafeModeActive();
    if (pw || cr) {
      sys["safe"] = (pw && cr) ? "power+crash" : (pw ? "power" : "crash");
      sys["health"] = "alert";
    }
    if (g_crashStreak > 0) sys["crash_streak"] = g_crashStreak;
    // v5.35.2 (FW-CRASH-SLOW-01): travamento lento. Só avisa; não entra em sys.safe porque não bloqueia nada.
    const uint8_t slow = g_crashSlow.load();
    if (slow > 0) sys["crash_slow"] = slow;
    if (crashslow::alertOn(slow, CRASH_SLOW_ALERT_LEVEL)) sys["health"] = "alert";
  }
  // v5.30.0 (SD-6): uso do cartão e histórico guardado
  if (g_sdSpaceKnown.load()) {
    sys["sd_free_mb"] = g_sdFreeMb.load();
    sys["sd_used_pct"] = g_sdUsedPct.load();
  }
  {
    int32_t od = g_histOldestDay.load();
    if (od >= 0 && isValidEpoch(d.timestamp)) {
      int32_t today = static_cast<int32_t>(d.timestamp / 86400UL);
      if (today >= od) sys["hist_days"] = today - od + 1;
    }
  }
  if (g_histDeleted.load() > 0) sys["hist_del"] = g_histDeleted.load();
  if (g_ahtFrozen.load()) sys["aht_frozen"] = 1;  // v5.30.0 (FW-07)
  if (g_ahtHumFrozen.load()) sys["aht_hum_frozen"] = 1;  // v5.31.0 (SENS-02)
  if (g_ahtBmpDrift.load()) sys["aht_drift"] = 1;

  sys["valve_state"] = d.sampled_valve_state;
  if (d.sampled_valve_state == 1) {
    sys["valve_remaining_s"] = d.sampled_valve_rem_s;
  }
  // v5.31.0 (BAT-01): com ENABLE_BATTERY_MONITOR=0 (padrão) continua sempre false, como antes.
  sys["battery_present"] = d.battery_present;
  if (d.battery_present) {
    teljson::setFixed2(sys, "battery_v", d.battery_v);
    sys["battery_pct"] = d.battery_pct;
    if (g_batteryLow.load()) sys["battery_low"] = 1;
  }
  // v5.31.0 (FW-MEM-6): pilha mínima livre de cada task desde o boot, em bytes (para reduzir as
  // pilhas com segurança depois de 1 semana de dados; hoje 34 KB são reservados no boot).
  {
    JsonObject stk = sys.createNestedObject("stk");
    if (g_taskNet) stk["net"] = static_cast<uint32_t>(uxTaskGetStackHighWaterMark(g_taskNet));
    if (g_taskSensors) stk["sen"] = static_cast<uint32_t>(uxTaskGetStackHighWaterMark(g_taskSensors));
    if (g_taskValve) stk["vlv"] = static_cast<uint32_t>(uxTaskGetStackHighWaterMark(g_taskValve));
    if (g_taskButtons) stk["btn"] = static_cast<uint32_t>(uxTaskGetStackHighWaterMark(g_taskButtons));
    if (g_taskDisplay) stk["dsp"] = static_cast<uint32_t>(uxTaskGetStackHighWaterMark(g_taskDisplay));
  }
  localControlsFillSys(sys);  // v5.27.0: display e botões (disp, disp_def, disp_left_s, btn_min, btn_fault)

  // v5.28.2: pending_bytes = ainda não enviado; tel_unconf = enviado aguardando confirmação
  uint32_t pendSz = sdQueueUnsentBytes();
  sys["tel_unconf"] = sdTelInflightLines();
  sys["tel_resent"] = g_telResent.load();
  // v5.29.0 (FW-06): último reinício controlado e quantos nas últimas 24 h
  if (g_rbLastWhy[0]) sys["rb_why"] = static_cast<const char*>(g_rbLastWhy);
  teljson::setCounter(sys, "wdt_add_fail", g_wdtAddFail.load());  // v5.33.2 (FW-WDT-CHK-01): só aparece se > 0
  // v5.35.0 (FW-WDX-01): supervisor C3. sys.wdx sempre (off/absent/ok/irregular/reset); sys.wdx_n só > 0.
  sys["wdx"] = wdxPeerName();
  teljson::setCounter(sys, "wdx_n", wdxResetCount());
  teljson::setCounter(sys, "rb_24h", g_rbCount24h);
  // v5.34.0 (FW-BLACKBOX-01): caixa-preta (só aparecem quando > 0)
  teljson::setCounter(sys, "bb_drop", bbDroppedLines());
  teljson::setCounter(sys, "bb_cap", bbCapLines());
  teljson::setCounter(sys, "bb_err", bbWriteErrors());
  if (lockSem(sdMutex, 20)) {
    sys["pending_bytes"] = pendSz;
    sys["pending_off"] = g_pendingOffset;
    sys["pending_seg_r"] = g_pendingSegRead;
    sys["pending_seg_w"] = g_pendingSegWrite;
    unlockSem(sdMutex);
  } else {
    sys["pending_bytes"] = pendSz;
  }

  if (doc.overflowed()) {
    LOGE("[JSON] StaticJsonDocument estourou capacidade em buildTelemetryJson!");
    return false;
  }

  // v5.29.1 (FW-JSON-1): a linha inteira vai para a fila do cartão (máx. PENDING_LINE_MAX).
  // Se passar, tira contadores de diagnóstico em vez de perder a leitura.
  {
    size_t maxLen = (outSz > 0 && outSz - 1 < PENDING_LINE_MAX) ? outSz - 1 : PENDING_LINE_MAX;
    uint8_t trimmed = teljson::trimToFit(doc, maxLen);
    if (trimmed > 0) {
      sys["tel_trim"] = trimmed;
      static uint32_t s_trimLogs = 0;
      if (s_trimLogs++ < 5) {
        LOGW("[JSON] Telemetria passou do limite da linha (%u B): %u campo(s) de diagnóstico omitidos (sys.tel_trim).",
             static_cast<unsigned>(maxLen), static_cast<unsigned>(trimmed));
      }
    }
  }

  size_t needed = measureJson(doc) + 1;
  if (needed > outSz) {
    LOGE("[JSON] buffer pequeno: needed=%u outSz=%u", static_cast<unsigned>(needed), static_cast<unsigned>(outSz));
    return false;
  }

  outLen = static_cast<uint32_t>(serializeJson(doc, out, outSz));
  return outLen > 0;
}
