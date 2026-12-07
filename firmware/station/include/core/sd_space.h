#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/sd_space.h
 * REVISÃO: 2026-12-07 UTC (v5.30.0)
 * PROPÓSITO: Regras puras (sem hardware, testadas no PC) do espaço do cartão:
 *   - SD-5: teto da fila de envio que cresce com o espaço livre (a fila vale mais que o
 *     histórico: o histórico CSV é cópia do que já está no DynamoDB);
 *   - SD-2: quando um dia do histórico /historico/AAAA/MM/telemetria_AAAA-MM-DD.csv pode sair
 *     (idade > retenção, ou cartão com pouco espaço), nunca o dia de hoje;
 *   - nomes de pastas e arquivos do histórico; dia civil <-> número de dias (Howard Hinnant).
 * ===================================================================================
 */
#include <stdint.h>
#include <stddef.h>

namespace sdspace {

static constexpr uint64_t MB = 1024ULL * 1024ULL;

// Número de dias desde 1970-01-01 (algoritmo days_from_civil de Howard Hinnant).
inline int32_t daysFromCivil(int y, int m, int d) {
  y -= m <= 2 ? 1 : 0;
  const int era = (y >= 0 ? y : y - 399) / 400;
  const unsigned yoe = static_cast<unsigned>(y - era * 400);
  const unsigned mp = static_cast<unsigned>(m > 2 ? m - 3 : m + 9);
  const unsigned doy = (153U * mp + 2U) / 5U + static_cast<unsigned>(d) - 1U;
  const unsigned doe = yoe * 365U + yoe / 4U - yoe / 100U + doy;
  return static_cast<int32_t>(era * 146097 + static_cast<int>(doe) - 719468);
}

inline bool isDigits(const char* s, size_t n) {
  for (size_t i = 0; i < n; i++) if (s[i] < '0' || s[i] > '9') return false;
  return true;
}
inline int num(const char* s, size_t n) {
  int v = 0;
  for (size_t i = 0; i < n; i++) v = v * 10 + (s[i] - '0');
  return v;
}

// Pasta do ano: exatamente 4 dígitos, 2020..2037 (mesma faixa da guarda do RTC).
inline bool parseYearDir(const char* base, int& y) {
  if (!base) return false;
  size_t n = 0;
  while (base[n]) n++;
  if (n != 4 || !isDigits(base, 4)) return false;
  y = num(base, 4);
  return y >= 2020 && y <= 2037;
}

// Pasta do mês: exatamente "01".."12".
inline bool parseMonthDir(const char* base, int& m) {
  if (!base || !base[0] || !base[1] || base[2] || !isDigits(base, 2)) return false;
  m = num(base, 2);
  return m >= 1 && m <= 12;
}

// "telemetria_AAAA-MM-DD.csv" ou, vindo da migração, "telemetria_AAAA-MM-DD_raizN.csv".
inline bool parseHistoryDayName(const char* base, int& y, int& m, int& d) {
  static const char P[] = "telemetria_";
  if (!base) return false;
  for (size_t i = 0; i < sizeof(P) - 1; i++) if (base[i] != P[i]) return false;
  const char* s = base + sizeof(P) - 1;  // AAAA-MM-DD...
  for (int i = 0; i < 10; i++) if (!s[i]) return false;
  if (!isDigits(s, 4) || s[4] != '-' || !isDigits(s + 5, 2) || s[7] != '-' || !isDigits(s + 8, 2)) return false;
  const char* rest = s + 10;
  if (rest[0] == '_') {  // _raizN
    static const char R[] = "_raiz";
    for (size_t i = 0; i < sizeof(R) - 1; i++) if (rest[i] != R[i]) return false;
    rest += sizeof(R) - 1;
    if (*rest < '0' || *rest > '9') return false;
    while (*rest >= '0' && *rest <= '9') rest++;
  }
  if (rest[0] != '.' || rest[1] != 'c' || rest[2] != 's' || rest[3] != 'v' || rest[4]) return false;
  y = num(s, 4); m = num(s + 5, 2); d = num(s + 8, 2);
  return y >= 2020 && y <= 2037 && m >= 1 && m <= 12 && d >= 1 && d <= 31;
}

// SD-5: teto da fila. Cresce enquanto sobrar `reserve` livre no cartão, até `hardCap`.
// `queueBytes` = tamanho da fila NO INSTANTE em que `freeBytes` foi medido.
// Sem medida confiável do cartão: o teto antigo (`fallbackCap`, 16 MB).
inline uint64_t queueCapBytes(bool statsOk, uint64_t freeBytes, uint64_t queueBytes,
                              uint64_t reserve, uint64_t hardCap, uint64_t fallbackCap) {
  if (!statsOk) return fallbackCap;
  uint64_t room = freeBytes > reserve ? freeBytes - reserve : 0;
  uint64_t cap = queueBytes + room;
  return cap > hardCap ? hardCap : cap;
}

inline bool lowSpace(uint64_t freeBytes, uint64_t totalBytes, uint32_t minFreePct) {
  return totalBytes > 0 && freeBytes * 100ULL < totalBytes * static_cast<uint64_t>(minFreePct);
}

// SD-2: este dia do histórico pode sair? Nunca sem relógio válido (today < 0) e nunca o dia de
// hoje ou futuro. Sai se passou da retenção OU se o cartão está com pouco espaço.
inline bool historyDayShouldGo(int32_t fileDay, int32_t today, uint32_t retentionDays,
                               bool spaceLow) {
  if (today < 0 || fileDay >= today) return false;
  if (spaceLow) return true;
  return fileDay + static_cast<int32_t>(retentionDays) < today;
}

}  // namespace sdspace
