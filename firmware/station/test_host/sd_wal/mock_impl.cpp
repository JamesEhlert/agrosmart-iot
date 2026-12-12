// Implementações falsas das dependências da fila (somente para testes no PC).
#include <Arduino.h>
#include <SD.h>
#include <SPI.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <atomic>
#include <cstdarg>
#include <string>
#include <vector>
#include "config/system_types.h"
#include "hal/nvs_store.h"
#include "hal/rtc_time_service.h"
#include "services/diagnostics_service.h"
#include "tasks/rtos_sync.h"

MockFs g_fs;
SDFS SD;
SPIClass SPI;
WiFiClass WiFi;
PubSubClient client;
volatile bool g_mqttConnected = true;
std::atomic<uint32_t> g_mqttSessionSeq{1};  // v5.28.2: sessão MQTT (troca = reenvio do não confirmado)

uint32_t g_fakeMillis = 1000;
uint32_t millis() { return g_fakeMillis += 3; }
int64_t esp_timer_get_time() { return static_cast<int64_t>(g_fakeMillis) * 1000LL; }  // v5.32.2

// v5.33.0 (FW-SURVIVAL-01): modo seguro por travamentos (o cartão fica de fora enquanto ele durar).
bool g_fakeCrashSafe = false;
bool crashSafeModeActive() { return g_fakeCrashSafe; }

int g_semBusy = 0;  // próximas N tentativas de pegar o mutex falham (cartão "ocupado")
bool mockSemTake(SemaphoreHandle_t, uint32_t) {
  if (g_semBusy > 0) { g_semBusy--; return false; }
  return true;
}
static int s_semDummy;
SemaphoreHandle_t sdMutex = &s_semDummy;
SemaphoreHandle_t tsMutex = &s_semDummy;
QueueHandle_t sensorQueue = nullptr;

std::vector<std::string> g_published;
int g_publishFailAfter = -1;  // >=0: falha depois de N publicações
void flushAckQueueTick() {}
bool mqttPublish(const char*, const uint8_t* payload, uint32_t len, bool) {
  if (g_publishFailAfter == 0) return false;
  if (g_publishFailAfter > 0) g_publishFailAfter--;
  g_published.emplace_back(reinterpret_cast<const char*>(payload), len);
  return true;
}

uint32_t g_pendingOffset = 0, g_pendingSegRead = 0, g_pendingSegWrite = 0;
uint32_t g_offDirty = 0, g_seqDirty = 0;
uint32_t g_nvsOff = 0, g_nvsR = 0, g_nvsW = 0;
void persistOffsetIfNeeded(bool force) {
  if (!force && g_offDirty < 20) return;
  g_nvsOff = g_pendingOffset; g_nvsR = g_pendingSegRead; g_nvsW = g_pendingSegWrite; g_offDirty = 0;
}
void persistSeqIfNeeded(bool) {}
std::atomic<uint32_t> g_telemetrySeq{0};
RuntimeConfig cfgGet() { RuntimeConfig c; c.pending_flush_every_ms = 0; c.pending_flush_max_items = 1000; c.pending_flush_max_ms = 1000000; return c; }

uint32_t g_lastTelemetryTs = 0, g_tsDirty = 0;
void persistLastTsIfNeeded(bool, uint32_t) {}
uint32_t g_fakeEpoch = 1796519391;  // 2026-12-06T01:09:51Z
DateTime getSystemTime() { return DateTime(g_fakeEpoch); }

std::atomic<uint32_t> g_sdWriteErrors{0}, g_sdCorruptLines{0}, g_telemetryDropped{0};
char g_topicTelemetry[128] = "agrosmart/v5/TEST/telemetry";
void makeTelemetryId(char* out, size_t outSz, uint32_t ts, uint32_t seq) {
  snprintf(out, outSz, "TEST-THING:%lu:%lu", static_cast<unsigned long>(ts), static_cast<unsigned long>(seq));
}
bool buildTelemetryJson(const TelemetryData& d, char* out, size_t outSz, uint32_t& outLen) {
  char tid[80]; makeTelemetryId(tid, sizeof(tid), d.timestamp, d.seq);
  int n = snprintf(out, outSz, "{\"timestamp\":%lu,\"telemetry_seq\":%lu,\"telemetry_id\":\"%s\",\"sys\":{\"x\":1}}",
                   static_cast<unsigned long>(d.timestamp), static_cast<unsigned long>(d.seq), tid);
  outLen = static_cast<uint32_t>(n); return n > 0;
}
bool g_logVerbose = false;
void logPrintFormatted(const char* level, const char* fmt, ...) {
  if (!g_logVerbose) return;
  va_list ap; va_start(ap, fmt); fprintf(stderr, "[%s] ", level); vfprintf(stderr, fmt, ap); fprintf(stderr, "\n"); va_end(ap);
}
