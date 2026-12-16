#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/log_format.h
 * REVISÃO: 2026-12-14 UTC (v5.34.0, FW-LOG-FMT-01 e FW-LOG-LVL-01)
 * PROPÓSITO: Regras puras (sem Arduino, testadas no PC) do formato da linha de log.
 *
 *   Linha do monitor serial (FW-LOG-FMT-01):
 *     2026-12-13T21:05:35.493Z [     29379][WRN][ota ] [OTA][ATTEMPT-FAIL] ...
 *     └── hora UTC da placa ─┘ └─ uptime ─┘ └nível┘└tarefa┘ └── mensagem ──
 *   Sem hora válida (boot sem relógio e sem internet): ----------T--:--:--.---Z.
 *
 *   Linha da caixa-preta (FW-BLACKBOX-01): igual, com os 6 primeiros caracteres do boot_id
 *   depois da hora (um arquivo do dia junta vários boots):
 *     2026-12-13T21:05:35.493Z 19191D [     29379][WRN][ota ] ...
 *
 *   Níveis (FW-LOG-LVL-01), por LOG_LEVEL de compilação:
 *     0 = ERR | 1 = ERR+WRN | 2 = ERR+WRN+INF+MRK (jardim, padrão) | 3 = tudo, com DBG (bancada)
 *   MRK = "marco" (FW-LOG-MARK-01): uma linha INF importante que vai também para a caixa-preta.
 *   A caixa-preta grava ERR, WRN e MRK sempre, qualquer que seja o LOG_LEVEL.
 * ===================================================================================
 */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace logfmt {

enum Level : uint8_t { L_ERR = 0, L_WRN = 1, L_MRK = 2, L_INF = 3, L_DBG = 4 };

// "ERR", "WRN", "MRK", "INF", "DBG" (o que as macros LOGx passam). Desconhecido = INF.
inline Level levelFromTag(const char* t) {
  if (!t || !t[0]) return L_INF;
  switch (t[0]) {
    case 'E': return L_ERR;
    case 'W': return L_WRN;
    case 'M': return L_MRK;
    case 'D': return L_DBG;
    default:  return L_INF;
  }
}

// Vai para o monitor serial com este LOG_LEVEL?
inline bool printsOnSerial(Level l, int logLevel) {
  switch (l) {
    case L_ERR: return true;
    case L_WRN: return logLevel >= 1;
    case L_MRK:
    case L_INF: return logLevel >= 2;
    default:    return logLevel >= 3;
  }
}

// Vai para a caixa-preta? (sempre: erro, aviso e marco)
inline bool goesToBlackbox(Level l) { return l == L_ERR || l == L_WRN || l == L_MRK; }

// Faixa aceita para a hora (a mesma da guarda do relógio: 2020..2037).
static constexpr uint64_t UTC_MS_MIN = 1577836800000ULL;  // 2020-01-01T00:00:00Z
static constexpr uint64_t UTC_MS_MAX = 2145916800000ULL;  // 2038-01-01T00:00:00Z
inline bool plausibleUtcMs(uint64_t ms) { return ms >= UTC_MS_MIN && ms < UTC_MS_MAX; }

// Data civil a partir do número de dias desde 1970-01-01 (Howard Hinnant, civil_from_days).
inline void civilFromDays(int32_t z, int& y, int& m, int& d) {
  z += 719468;
  const int32_t era = (z >= 0 ? z : z - 146096) / 146097;
  const uint32_t doe = static_cast<uint32_t>(z - era * 146097);
  const uint32_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  const int32_t yy = static_cast<int32_t>(yoe) + era * 400;
  const uint32_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
  const uint32_t mp = (5 * doy + 2) / 153;
  d = static_cast<int>(doy - (153 * mp + 2) / 5 + 1);
  m = static_cast<int>(mp < 10 ? mp + 3 : mp - 9);
  y = static_cast<int>(yy + (m <= 2 ? 1 : 0));
}

static constexpr size_t UTC_LEN = 24;  // "2026-12-13T21:05:35.493Z"
static constexpr const char* UTC_UNKNOWN = "----------T--:--:--.---Z";

// Escreve a hora UTC com milissegundos (24 caracteres + '\0'). Sem hora válida, o marcador.
inline size_t formatUtcMs(char* out, size_t sz, bool valid, uint64_t utcMs) {
  if (!out || sz == 0) return 0;
  if (!valid || !plausibleUtcMs(utcMs)) {
    int n = snprintf(out, sz, "%s", UTC_UNKNOWN);
    return n < 0 ? 0 : (static_cast<size_t>(n) < sz ? static_cast<size_t>(n) : sz - 1);
  }
  const uint64_t secs = utcMs / 1000ULL;
  const unsigned ms = static_cast<unsigned>(utcMs % 1000ULL);
  const int32_t days = static_cast<int32_t>(secs / 86400ULL);
  const uint32_t sod = static_cast<uint32_t>(secs % 86400ULL);
  int y = 0, m = 0, d = 0;
  civilFromDays(days, y, m, d);
  // v5.34.1 (FW-BUILD-GCC15-01): cada campo vai limitado ao número de dígitos do formato (o ano já é
  // 2020..2037 pelo plausibleUtcMs). Sem isso o GCC 15 com -O1 não prova que cabe em 24 caracteres e o
  // -Werror=format-truncation quebra o teste com ASan do público. A saída é a mesma.
  const unsigned uy = static_cast<unsigned>(y) % 10000U, um = static_cast<unsigned>(m) % 100U,
                 ud = static_cast<unsigned>(d) % 100U;
  int n = snprintf(out, sz, "%04u-%02u-%02uT%02u:%02u:%02u.%03uZ", uy, um, ud,
                   static_cast<unsigned>(sod / 3600U) % 100U, static_cast<unsigned>((sod / 60U) % 60U),
                   static_cast<unsigned>(sod % 60U), ms % 1000U);
  return n < 0 ? 0 : (static_cast<size_t>(n) < sz ? static_cast<size_t>(n) : sz - 1);
}

// Nome curto (4 letras) da tarefa do FreeRTOS que escreveu a linha.
inline void shortTaskName(const char* in, char out[5]) {
  struct Map { const char* full; const char* shortName; };
  static const Map MAP[] = {
    {"loopTask", "main"}, {"Net", "net"}, {"Sensors", "sens"}, {"ValveRT", "valv"},
    {"Buttons", "btn"},   {"Display", "disp"}, {"esp_timer", "tmr"}, {"arduino_events", "evt"},
    {"IDLE", "idle"},     {"ipc0", "ipc"}, {"ipc1", "ipc"},
  };
  out[0] = '\0';
  if (!in || !in[0]) { memcpy(out, "?", 2); return; }
  for (const Map& e : MAP) {
    if (strcmp(in, e.full) == 0) { snprintf(out, 5, "%s", e.shortName); return; }
  }
  size_t i = 0;
  for (; i < 4 && in[i]; i++) {
    char c = in[i];
    out[i] = (c >= 'A' && c <= 'Z') ? static_cast<char>(c - 'A' + 'a') : c;
  }
  out[i] = '\0';
}

// Prefixo do monitor serial: "<utc> [  uptime][NIV][tarf] " (sem a mensagem).
inline size_t formatSerialPrefix(char* out, size_t sz, const char* utc, uint32_t uptimeMs,
                                 const char* level, const char* task4) {
  int n = snprintf(out, sz, "%s [%10lu][%s][%-4s] ", utc ? utc : UTC_UNKNOWN,
                   static_cast<unsigned long>(uptimeMs), level ? level : "INF", task4 ? task4 : "?");
  return n < 0 ? 0 : (static_cast<size_t>(n) < sz ? static_cast<size_t>(n) : sz - 1);
}

// Prefixo da caixa-preta: "<utc> <boot6> [  uptime][NIV][tarf] ". Boot ainda sem id: "------".
inline size_t formatBlackboxPrefix(char* out, size_t sz, const char* utc, const char* bootId,
                                   uint32_t uptimeMs, const char* level, const char* task4) {
  char b6[7] = "------";
  if (bootId && bootId[0]) {
    size_t i = 0;
    for (; i < 6 && bootId[i]; i++) b6[i] = bootId[i];
    for (; i < 6; i++) b6[i] = '-';
  }
  int n = snprintf(out, sz, "%s %s [%10lu][%s][%-4s] ", utc ? utc : UTC_UNKNOWN, b6,
                   static_cast<unsigned long>(uptimeMs), level ? level : "INF", task4 ? task4 : "?");
  return n < 0 ? 0 : (static_cast<size_t>(n) < sz ? static_cast<size_t>(n) : sz - 1);
}

// Duração legível: "45s", "4m38s", "3h12m", "2d03h".
inline size_t formatDuration(char* out, size_t sz, uint32_t secs) {
  int n;
  if (secs < 60U) n = snprintf(out, sz, "%lus", static_cast<unsigned long>(secs));
  else if (secs < 3600U) n = snprintf(out, sz, "%lum%02lus", static_cast<unsigned long>(secs / 60U),
                                      static_cast<unsigned long>(secs % 60U));
  else if (secs < 86400U) n = snprintf(out, sz, "%luh%02lum", static_cast<unsigned long>(secs / 3600U),
                                       static_cast<unsigned long>((secs / 60U) % 60U));
  else n = snprintf(out, sz, "%lud%02luh", static_cast<unsigned long>(secs / 86400U),
                    static_cast<unsigned long>((secs / 3600U) % 24U));
  return n < 0 ? 0 : (static_cast<size_t>(n) < sz ? static_cast<size_t>(n) : sz - 1);
}

}  // namespace logfmt
