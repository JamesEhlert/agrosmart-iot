/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/services/blackbox.cpp
 * REVISÃO: 2026-12-14 UTC (v5.34.0, FW-BLACKBOX-01, FW-BLACKBOX-02 e FW-LOG-RBINTENT-01)
 * PROPÓSITO: Caixa-preta no cartão e intenção de reinício (ver services/blackbox.h).
 *   Regras puras: core/bb_ring.h (anel), core/bb_policy.h (arquivos), core/restart_intent.h.
 *   Memória: ~2,1 KB na RTC lenta (anel + intenção) e ~0,6 KB de RAM comum (buffer do lote e
 *   estado). Testado no PC: test_host/blackbox/.
 * ===================================================================================
 */
#include "services/blackbox.h"
#include "config/app_config.h"
#include "core/bb_policy.h"
#include "core/bb_ring.h"
#include "core/log_format.h"
#include "core/restart_intent.h"
#include "hal/sd_telemetry_wal.h"
#include "services/diagnostics_service.h"
#include "services/logger.h"
#include "tasks/rtos_sync.h"
#include <SD.h>
#include <esp_attr.h>
#include <esp_heap_caps.h>
#include <string.h>

// Memória RTC lenta: sobrevive a reinício por software, pânico e watchdog (não à energia).
static RTC_NOINIT_ATTR bbring::Ring s_ring;
static RTC_NOINIT_ATTR rbintent::Intent s_rtcIntent;

static portMUX_TYPE s_bbMux = portMUX_INITIALIZER_UNLOCKED;
static volatile bool s_ready = false;

// Estado do boot (lido do RTC em bbBootInit)
static bool s_ringWasValid = false;
static uint32_t s_prevPendingLines = 0;
static uint32_t s_droppedAtBoot = 0;
static uint32_t s_droppedNoted = 0;
static rbintent::Intent s_prevIntent;
static bool s_prevIntentValid = false;

// Gravação (só a tarefa de rede mexe aqui)
static char s_buf[bbring::MAX_LINE + 32];
static char s_curPath[24] = "";
static uint32_t s_curSize = 0;
static int32_t s_curDay = -1;
static int32_t s_capNotedDay = -2;
static uint32_t s_lastFlushMs = 0;
static uint32_t s_backoffUntilMs = 0;
static bool s_backoff = false;
static bool s_dirOk = false;
static bool s_hkDue = true;  // a 1a gravação do boot confere a pasta
static uint32_t s_nextHkMs = 0;
static uint32_t s_capLines = 0;
static uint32_t s_writeErrors = 0;
static uint32_t s_nodateResets = 0;

static uint32_t ringDroppedSnapshot() {
  portENTER_CRITICAL(&s_bbMux);
  uint32_t d = s_ring.dropped;
  portEXIT_CRITICAL(&s_bbMux);
  return d;
}

uint32_t bbDroppedLines() { return s_ready ? ringDroppedSnapshot() - s_droppedAtBoot : 0; }
uint32_t bbCapLines() { return s_capLines; }
uint32_t bbWriteErrors() { return s_writeErrors; }

void bbBootInit(bool powerOn) {
  if (powerOn || !bbring::valid(s_ring)) {
    s_ringWasValid = false;
    bbring::reset(s_ring);
    s_prevPendingLines = 0;
  } else {
    s_ringWasValid = true;
    s_prevPendingLines = bbring::countLines(s_ring);
  }
  s_droppedAtBoot = s_ring.dropped;
  s_droppedNoted = s_ring.dropped;
  s_prevIntentValid = !powerOn && rbintent::valid(s_rtcIntent);
  if (s_prevIntentValid) s_prevIntent = s_rtcIntent;
  rbintent::clear(s_rtcIntent);  // vale uma vez só
  // Estado da gravação começa do zero a cada boot (na placa a RAM já nasce zerada; aqui fica explícito).
  s_curPath[0] = '\0';
  s_curSize = 0;
  s_curDay = -1;
  s_capNotedDay = -2;
  s_lastFlushMs = 0;
  s_backoff = false;
  s_dirOk = false;
  s_hkDue = true;
  s_nextHkMs = 0;
  s_capLines = 0;
  s_writeErrors = 0;
  s_nodateResets = 0;
  s_ready = true;
}

void bbFeed(const char* utc, uint32_t uptimeMs, const char* level, const char* task4,
            const char* msg, size_t msgLen) {
  if (!s_ready) return;
  char pre[64];
  const size_t np = logfmt::formatBlackboxPrefix(pre, sizeof(pre), utc, g_bootId, uptimeMs, level, task4);
  portENTER_CRITICAL(&s_bbMux);
  bbring::push(s_ring, pre, static_cast<uint32_t>(np), msg, static_cast<uint32_t>(msgLen));
  portEXIT_CRITICAL(&s_bbMux);
}

void restartIntentRecord(const char* why) {
  uint64_t utcMs = 0;
  const uint32_t epoch = logClockUtcMs(utcMs) ? static_cast<uint32_t>(utcMs / 1000ULL) : 0;
  const uint32_t upS = static_cast<uint32_t>(uptimeMs64() / 1000ULL);
  rbintent::make(s_rtcIntent, why, upS, epoch, g_bootCount, g_bootId);
  char dur[16];
  logfmt::formatDuration(dur, sizeof(dur), upS);
  LOGM("[REBOOT] Reinício por software: intencao=%s | este boot durou %s.", s_rtcIntent.why, dur);
}

void bbLogBootSummary(const char* resetReason) {
  char intent[64];
  rbintent::describe(intent, sizeof(intent), resetReason, s_prevIntentValid ? &s_prevIntent : nullptr);
  char prev[128] = "";
  if (s_prevIntentValid) {
    char dur[16], when[28];
    logfmt::formatDuration(dur, sizeof(dur), s_prevIntent.uptimeS);
    logfmt::formatUtcMs(when, sizeof(when), s_prevIntent.epoch != 0, static_cast<uint64_t>(s_prevIntent.epoch) * 1000ULL);
    snprintf(prev, sizeof(prev), " | boot anterior %.6s (n %lu) durou %s | pedido em %s", s_prevIntent.bootId,
             static_cast<unsigned long>(s_prevIntent.bootCount), dur, when);
  }
  LOGM("[BOOT] reset=%s intencao=%s%s | caixa-preta: memoria RTC %s, %lu linha(s) do boot anterior a gravar",
       resetReason ? resetReason : "?", intent, prev, s_ringWasValid ? "ok" : "zerada",
       static_cast<unsigned long>(s_prevPendingLines));
}

void bbFillRbWhy(char* dst, size_t dstSz, const char* resetReason, uint32_t bootCount) {
  if (!dst || dstSz == 0 || dst[0] != '\0' || !s_prevIntentValid) return;
  if (!rbintent::feedsRbWhy(resetReason, s_prevIntent, bootCount)) return;
  snprintf(dst, dstSz, "%s", s_prevIntent.why);
}

// ---------------------------------------------------------------------------------------
// Gravação no cartão (tarefa de rede, com o sdMutex)
// ---------------------------------------------------------------------------------------

static const char* baseOf(const char* name) {
  if (!name) return "";
  const char* s = strrchr(name, '/');
  return s ? s + 1 : name;
}

static uint32_t fileSizeLocked(const char* path) {
  if (!SD.exists(path)) return 0;
  File f = SD.open(path, FILE_READ);
  if (!f) return 0;
  uint32_t sz = static_cast<uint32_t>(f.size());
  f.close();
  return sz;
}

static bool appendLocked(const char* path, const char* data, size_t n) {
  File f = SD.open(path, FILE_APPEND);
  if (!f) return false;
  size_t w = f.write(reinterpret_cast<const uint8_t*>(data), n);
  f.close();
  return w == n;
}

static bool ensureDirLocked() {
  if (s_dirOk && SD.exists(bbpolicy::FOLDER)) return true;
  s_dirOk = SD.exists(bbpolicy::FOLDER) || SD.mkdir(bbpolicy::FOLDER);
  return s_dirOk;
}

// Apaga os dias velhos e segura a pasta abaixo do teto total. Nunca apaga o dia de hoje.
static void housekeepLocked(int32_t today) {
  struct Day { int32_t day; uint32_t size; };
  Day days[40];
  int n = 0;
  uint64_t total = 0;
  File d = SD.open(bbpolicy::FOLDER);
  if (!d || !d.isDirectory()) { if (d) d.close(); return; }
  for (File f = d.openNextFile(); f; f = d.openNextFile()) {
    if (!f.isDirectory()) {
      const uint32_t sz = static_cast<uint32_t>(f.size());
      total += sz;
      int32_t day = 0;
      if (bbpolicy::parseDayFile(baseOf(f.name()), day) && n < 40) days[n++] = {day, sz};
    }
    f.close();
  }
  d.close();
  for (int i = 1; i < n; i++) {  // ordem crescente (poucos arquivos)
    Day k = days[i];
    int j = i - 1;
    while (j >= 0 && days[j].day > k.day) { days[j + 1] = days[j]; j--; }
    days[j + 1] = k;
  }
  uint32_t removed = 0;
  for (int i = 0; i < n; i++) {
    const bool old = bbpolicy::dayTooOld(days[i].day, today, BB_KEEP_DAYS);
    const bool overCap = bbpolicy::overTotalCap(total, BB_TOTAL_CAP_BYTES) && days[i].day != today &&
                         i < n - 1;  // nunca o mais novo
    if (!old && !overCap) continue;
    char path[32];
    int y = 0, m = 0, dd = 0;
    logfmt::civilFromDays(days[i].day, y, m, dd);
    bbpolicy::dayFilePath(path, sizeof(path), y, m, dd);  // v5.34.1 (FW-BUILD-GCC15-01)
    if (SD.remove(path)) {
      removed++;
      total -= days[i].size;
      if (strcmp(path, s_curPath) == 0) { s_curPath[0] = '\0'; s_curSize = 0; }
    }
  }
  if (removed > 0) {
    LOGI("[BB] Limpeza da caixa-preta: %lu dia(s) apagado(s) | pasta com %lu KB | guarda %lu dias, teto %lu MB",
         static_cast<unsigned long>(removed), static_cast<unsigned long>(total / 1024ULL),
         static_cast<unsigned long>(BB_KEEP_DAYS), static_cast<unsigned long>(BB_TOTAL_CAP_BYTES / (1024ULL * 1024ULL)));
  }
}

static int32_t todayDay() {
  uint64_t utcMs = 0;
  if (!logClockUtcMs(utcMs)) return -1;
  return static_cast<int32_t>(utcMs / 86400000ULL);
}

void bbFlushTick(bool canWrite, bool canDelete) {
  if (!s_ready || !g_sdOk || !canWrite) return;
  const uint32_t now = msNow();
  if (s_backoff) {
    if (static_cast<int32_t>(now - s_backoffUntilMs) < 0) return;
    s_backoff = false;
  }
  portENTER_CRITICAL(&s_bbMux);
  const uint32_t pending = bbring::used(s_ring);
  portEXIT_CRITICAL(&s_bbMux);
  const bool hkTime = s_hkDue || (s_nextHkMs != 0 && static_cast<int32_t>(now - s_nextHkMs) >= 0);
  const bool flushTime = pending > 0 && (pending >= bbring::CAP / 2U || static_cast<uint32_t>(now - s_lastFlushMs) >= BB_FLUSH_EVERY_MS);
  if (!flushTime && !(hkTime && canDelete)) return;
  if (heap_caps_get_free_size(MALLOC_CAP_8BIT) < BB_MIN_FREE_HEAP) {  // FW-SD-RAM-02: RAM baixa, não abre arquivo
    s_lastFlushMs = now;
    return;
  }
  if (!lockSem(sdMutex, 200)) return;  // cartão ocupado: próxima volta
  if (!ensureDirLocked()) {
    unlockSem(sdMutex);
    s_writeErrors++;
    s_backoff = true;
    s_backoffUntilMs = now + BB_WRITE_FAIL_BACKOFF_MS;
    return;
  }
  uint32_t written = 0;
  while (flushTime && written < BB_FLUSH_MAX_BYTES_PER_TICK) {
    uint32_t lines = 0;
    portENTER_CRITICAL(&s_bbMux);
    const uint32_t tail0 = s_ring.tail;
    const uint32_t n = bbring::peekLines(s_ring, s_buf, sizeof(s_buf) - 1U, lines);
    const uint32_t droppedNow = s_ring.dropped;
    portEXIT_CRITICAL(&s_bbMux);
    if (n == 0) break;
    s_buf[n] = '\0';

    // Lote = linhas seguidas do mesmo arquivo (a 1a decide).
    char path[24];
    int32_t day = -1;
    bbpolicy::fileForLine(s_buf, n, path, sizeof(path), &day);
    uint32_t m = 0, glines = 0;
    while (m < n) {
      const char* nl = static_cast<const char*>(memchr(s_buf + m, '\n', n - m));
      const uint32_t end = nl ? static_cast<uint32_t>(nl - s_buf) + 1U : n;
      char p2[24];
      bbpolicy::fileForLine(s_buf + m, end - m, p2, sizeof(p2));
      if (m > 0 && strcmp(p2, path) != 0) break;
      m = end;
      glines++;
    }

    if (strcmp(path, s_curPath) != 0) {
      snprintf(s_curPath, sizeof(s_curPath), "%s", path);
      s_curSize = fileSizeLocked(path);
      if (day >= 0 && day != s_curDay) { s_curDay = day; s_hkDue = true; }
    }
    const bool nodate = (day < 0);
    const uint32_t cap = nodate ? BB_NODATE_CAP_BYTES : BB_DAY_CAP_BYTES;
    if (!bbpolicy::dayHasRoom(s_curSize, m, cap)) {
      if (nodate) {  // sem hora: o arquivo recomeça (as linhas têm o boot_id)
        SD.remove(path);
        s_curSize = 0;
        s_nodateResets++;
      } else {
        if (s_capNotedDay != day) {
          static const char NOTE[] = "# [BB] teto de 1 MB deste dia atingido: o resto do dia nao e gravado (sys.bb_cap)\n";
          if (appendLocked(path, NOTE, sizeof(NOTE) - 1U)) s_curSize += sizeof(NOTE) - 1U;
          s_capNotedDay = day;
        }
        s_capLines += glines;
        portENTER_CRITICAL(&s_bbMux);
        bbring::consumeUpTo(s_ring, tail0 + m);
        portEXIT_CRITICAL(&s_bbMux);
        written += m;
        continue;
      }
    }
    if (droppedNow != s_droppedNoted) {  // conta no arquivo que algo se perdeu antes daqui
      char note[96];
      int k = snprintf(note, sizeof(note), "# [BB] %lu linha(s) perdida(s) antes daqui (anel cheio ou cartao fora)\n",
                       static_cast<unsigned long>(droppedNow - s_droppedNoted));
      if (k > 0 && appendLocked(path, note, static_cast<size_t>(k))) s_curSize += static_cast<uint32_t>(k);
      s_droppedNoted = droppedNow;
    }
    if (!appendLocked(path, s_buf, m)) {
      s_writeErrors++;
      s_backoff = true;
      s_backoffUntilMs = now + BB_WRITE_FAIL_BACKOFF_MS;
      s_curPath[0] = '\0';  // relê o tamanho na próxima
      break;                // não consome: tenta de novo depois
    }
    s_curSize += m;
    written += m;
    portENTER_CRITICAL(&s_bbMux);
    bbring::consumeUpTo(s_ring, tail0 + m);
    portEXIT_CRITICAL(&s_bbMux);
  }
  if (flushTime) s_lastFlushMs = now;
  const bool hkNow = canDelete && (s_hkDue || (s_nextHkMs != 0 && static_cast<int32_t>(now - s_nextHkMs) >= 0));
  if (hkNow && !s_backoff) {
    housekeepLocked(todayDay());
    s_hkDue = false;
    s_nextHkMs = now + BB_HK_EVERY_MS;
    if (s_nextHkMs == 0) s_nextHkMs = 1;
  }
  unlockSem(sdMutex);
}
