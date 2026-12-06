/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/core/sd_layout.cpp
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-06 UTC (v5.28.0)
 * PROPÓSITO: Implementação pura das regras de organização do microSD (ver sd_layout.h).
 * ===================================================================================
 */
#include "core/sd_layout.h"
#include <stdio.h>
#include <string.h>

namespace sdlayout {

void civilFromEpoch(uint32_t epoch, int& y, int& m, int& d) {
  // Howard Hinnant, "chrono-Compatible Low-Level Date Algorithms" (days_from_civil inverso).
  int64_t z = static_cast<int64_t>(epoch / 86400UL) + 719468;
  const int64_t era = (z >= 0 ? z : z - 146096) / 146097;
  const uint32_t doe = static_cast<uint32_t>(z - era * 146097);
  const uint32_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  const int64_t yy = static_cast<int64_t>(yoe) + era * 400;
  const uint32_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
  const uint32_t mp = (5 * doy + 2) / 153;
  d = static_cast<int>(doy - (153 * mp + 2) / 5 + 1);
  m = static_cast<int>(mp < 10 ? mp + 3 : mp - 9);
  y = static_cast<int>(yy + (m <= 2 ? 1 : 0));
}

bool isPlausibleDate(int y, int m, int d) {
  if (y < 2020 || y > 2037) return false;
  if (m < 1 || m > 12) return false;
  static const int dim[12] = {31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  if (d < 1 || d > dim[m - 1]) return false;
  if (m == 2 && d == 29) {
    const bool leap = (y % 4 == 0 && y % 100 != 0) || (y % 400 == 0);
    if (!leap) return false;
  }
  return true;
}

bool historyPathsForEpoch(uint32_t epoch,
                          char* yearDir, size_t yearSz,
                          char* monthDir, size_t monthSz,
                          char* file, size_t fileSz) {
  int y = 0, m = 0, d = 0;
  civilFromEpoch(epoch, y, m, d);
  if (!isPlausibleDate(y, m, d)) {
    snprintf(yearDir, yearSz, "%s", HIST_NODATE);
    snprintf(monthDir, monthSz, "%s", HIST_NODATE);
    snprintf(file, fileSz, "%s/telemetria_sem_data.csv", HIST_NODATE);
    return false;
  }
  snprintf(yearDir, yearSz, "%s/%04d", HIST_ROOT, y);
  snprintf(monthDir, monthSz, "%s/%04d/%02d", HIST_ROOT, y, m);
  snprintf(file, fileSz, "%s/%04d/%02d/telemetria_%04d-%02d-%02d.csv", HIST_ROOT, y, m, y, m, d);
  return true;
}

static bool allDigits(const char* s, size_t n) {
  for (size_t i = 0; i < n; i++) {
    if (s[i] < '0' || s[i] > '9') return false;
  }
  return true;
}

static int toInt(const char* s, size_t n) {
  int v = 0;
  for (size_t i = 0; i < n; i++) v = v * 10 + (s[i] - '0');
  return v;
}

LegacyCsvKind classifyRootCsv(const char* baseName, int& y, int& m, int& d) {
  y = m = d = 0;
  if (!baseName) return NOT_LEGACY;
  if (strcmp(baseName, "telemetry_default.csv") == 0) return LEGACY_UNDATED;
  // telemetry_AAAA-MM-DD.csv -> 10 + 10 + 4 = 24 caracteres exatos
  if (strlen(baseName) != 24) return NOT_LEGACY;
  if (strncmp(baseName, "telemetry_", 10) != 0) return NOT_LEGACY;
  const char* p = baseName + 10;
  if (!allDigits(p, 4) || p[4] != '-' || !allDigits(p + 5, 2) || p[7] != '-' ||
      !allDigits(p + 8, 2) || strcmp(p + 10, ".csv") != 0) {
    return NOT_LEGACY;
  }
  y = toInt(p, 4);
  m = toInt(p + 5, 2);
  d = toInt(p + 8, 2);
  return isPlausibleDate(y, m, d) ? LEGACY_DATED : LEGACY_UNDATED;
}

bool migrationTarget(const char* baseName, LegacyCsvKind kind, int y, int m, int d, int attempt,
                     char* yearDir, size_t yearSz, char* monthDir, size_t monthSz,
                     char* outPath, size_t outSz) {
  if (!baseName || kind == NOT_LEGACY || attempt < 0 || attempt > 9) return false;
  char suffix[12] = "";
  if (attempt > 0) snprintf(suffix, sizeof(suffix), "_raiz%d", attempt);
  int n = 0;
  if (kind == LEGACY_DATED) {
    snprintf(yearDir, yearSz, "%s/%04d", HIST_ROOT, y);
    snprintf(monthDir, monthSz, "%s/%04d/%02d", HIST_ROOT, y, m);
    n = snprintf(outPath, outSz, "%s/%04d/%02d/telemetria_%04d-%02d-%02d%s.csv",
                 HIST_ROOT, y, m, y, m, d, suffix);
  } else {
    snprintf(yearDir, yearSz, "%s", HIST_NODATE);
    snprintf(monthDir, monthSz, "%s", HIST_NODATE);
    // mantém o nome original (sem ".csv") para não perder a pista do que era
    char stem[48];
    size_t len = strlen(baseName);
    if (len < 5 || len - 4 >= sizeof(stem)) return false;
    memcpy(stem, baseName, len - 4);
    stem[len - 4] = '\0';
    n = snprintf(outPath, outSz, "%s/%s%s.csv", HIST_NODATE, stem, suffix);
  }
  return n > 0 && static_cast<size_t>(n) < outSz;
}

bool parseSegmentName(const char* baseName, uint32_t& id) {
  id = 0;
  if (!baseName) return false;
  // q_ + 8 dígitos + .ndjson = 2 + 8 + 7 = 17
  if (strlen(baseName) != 17) return false;
  if (baseName[0] != 'q' || baseName[1] != '_') return false;
  if (!allDigits(baseName + 2, 8)) return false;
  if (strcmp(baseName + 10, ".ndjson") != 0) return false;
  uint32_t v = 0;
  for (int i = 2; i < 10; i++) v = v * 10 + static_cast<uint32_t>(baseName[i] - '0');
  id = v;
  return true;
}

bool isCompleteTelemetryLine(const char* line, uint32_t len) {
  if (!line) return false;
  while (len > 0 && (line[len - 1] == ' ' || line[len - 1] == '\r' || line[len - 1] == '\n' ||
                     line[len - 1] == '\t')) {
    len--;
  }
  if (len < 10 || line[0] != '{' || line[len - 1] != '}') return false;

  int depth = 0;
  bool inStr = false;
  bool esc = false;
  for (uint32_t i = 0; i < len; i++) {
    const unsigned char c = static_cast<unsigned char>(line[i]);
    if (c < 0x20) return false;  // controle (inclui \n no meio): linha corrompida
    if (inStr) {
      if (esc) { esc = false; continue; }
      if (c == '\\') { esc = true; continue; }
      if (c == '"') inStr = false;
      continue;
    }
    if (c == '"') { inStr = true; continue; }
    if (c == '{' || c == '[') depth++;
    else if (c == '}' || c == ']') {
      depth--;
      if (depth < 0) return false;
      // o objeto externo só pode fechar no último caractere
      if (depth == 0 && i != len - 1) return false;
    }
  }
  if (inStr || depth != 0) return false;

  // exatamente uma chave "telemetry_id"
  const char* key = "\"telemetry_id\":";
  const size_t klen = strlen(key);
  int count = 0;
  for (uint32_t i = 0; i + klen <= len; i++) {
    if (memcmp(line + i, key, klen) == 0) count++;
  }
  return count == 1;
}

}  // namespace sdlayout
