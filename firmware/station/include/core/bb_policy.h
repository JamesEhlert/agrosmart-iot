#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/bb_policy.h
 * REVISÃO: 2026-12-14 UTC (v5.34.0, FW-BLACKBOX-01)
 * PROPÓSITO: Regras puras (testadas no PC) dos arquivos da caixa-preta no cartão:
 *   - um arquivo por dia UTC: /bb/AAAAMMDD.txt, escolhido pela hora da PRÓPRIA linha (as linhas
 *     do boot anterior que estavam na memória RTC vão para o dia delas);
 *   - linha sem hora válida (boot sem relógio e sem internet): /bb/sem_hora.txt (teto 64 KB;
 *     passou, o arquivo recomeça). A linha tem o boot_id, então dá para separar os boots;
 *   - apaga os dias mais velhos que BB_KEEP_DAYS (7) e, se a pasta passar de 8 MB, o dia mais
 *     antigo primeiro (nunca o de hoje);
 *   - teto de 1 MB por dia: passou, para de gravar naquele dia (conta sys.bb_cap).
 * ===================================================================================
 */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

namespace bbpolicy {

static constexpr const char* FOLDER = "/bb";
static constexpr const char* NODATE_FILE = "/bb/sem_hora.txt";
static constexpr const char* NODATE_BASE = "sem_hora.txt";

inline bool dig(char c) { return c >= '0' && c <= '9'; }
inline int num(const char* s, int n) {
  int v = 0;
  for (int i = 0; i < n; i++) v = v * 10 + (s[i] - '0');
  return v;
}

// Dias desde 1970-01-01 (Howard Hinnant, days_from_civil).
inline int32_t daysFromCivil(int y, int m, int d) {
  y -= m <= 2 ? 1 : 0;
  const int era = (y >= 0 ? y : y - 399) / 400;
  const unsigned yoe = static_cast<unsigned>(y - era * 400);
  const unsigned mp = static_cast<unsigned>(m > 2 ? m - 3 : m + 9);
  const unsigned doy = (153U * mp + 2U) / 5U + static_cast<unsigned>(d) - 1U;
  const unsigned doe = yoe * 365U + yoe / 4U - yoe / 100U + doy;
  return static_cast<int32_t>(era * 146097 + static_cast<int>(doe) - 719468);
}

inline bool plausible(int y, int m, int d) { return y >= 2020 && y <= 2037 && m >= 1 && m <= 12 && d >= 1 && d <= 31; }

// Caminho do arquivo do dia ("/bb/AAAAMMDD.txt", 16 caracteres). v5.34.1 (FW-BUILD-GCC15-01): campos
// limitados aos dígitos do formato para o GCC 15 provar que cabe (-Werror=format-truncation no ASan).
static constexpr size_t DAY_PATH_LEN = 16;
inline void dayFilePath(char* out, size_t sz, int y, int m, int d) {
  snprintf(out, sz, "%s/%04u%02u%02u.txt", FOLDER, static_cast<unsigned>(y) % 10000U,
           static_cast<unsigned>(m) % 100U, static_cast<unsigned>(d) % 100U);
}

// A linha começa com "AAAA-MM-DDT"? Devolve o caminho do arquivo do dia; senão o sem_hora.
// Devolve true quando achou data.
inline bool fileForLine(const char* line, size_t n, char* out, size_t sz, int32_t* dayOut = nullptr) {
  if (line && n >= 11 && dig(line[0]) && dig(line[1]) && dig(line[2]) && dig(line[3]) && line[4] == '-' &&
      dig(line[5]) && dig(line[6]) && line[7] == '-' && dig(line[8]) && dig(line[9]) && line[10] == 'T') {
    const int y = num(line, 4), m = num(line + 5, 2), d = num(line + 8, 2);
    if (plausible(y, m, d)) {
      dayFilePath(out, sz, y, m, d);
      if (dayOut) *dayOut = daysFromCivil(y, m, d);
      return true;
    }
  }
  snprintf(out, sz, "%s", NODATE_FILE);
  if (dayOut) *dayOut = -1;
  return false;
}

// "20261213.txt" -> dia (desde 1970). Outros nomes: false (não são da caixa-preta, não mexer).
inline bool parseDayFile(const char* base, int32_t& day) {
  if (!base) return false;
  for (int i = 0; i < 8; i++) if (!dig(base[i])) return false;
  if (base[8] != '.' || base[9] != 't' || base[10] != 'x' || base[11] != 't' || base[12] != '\0') return false;
  const int y = num(base, 4), m = num(base + 4, 2), d = num(base + 6, 2);
  if (!plausible(y, m, d)) return false;
  day = daysFromCivil(y, m, d);
  return true;
}

// Dia sai por idade? (mais velho que keepDays; hoje nunca; data no futuro = relógio voltou: fica)
inline bool dayTooOld(int32_t day, int32_t today, uint32_t keepDays) {
  if (today < 0 || day >= today) return false;
  return static_cast<uint32_t>(today - day) > keepDays;
}

// Pasta acima do teto total? (o chamador apaga o dia mais antigo que não seja hoje, e repete)
inline bool overTotalCap(uint64_t totalBytes, uint64_t capBytes) { return totalBytes > capBytes; }

// Ainda cabe no dia? (o teto vale por arquivo do dia; o sem_hora usa o próprio teto)
inline bool dayHasRoom(uint32_t fileBytes, uint32_t addBytes, uint32_t capBytes) {
  return static_cast<uint64_t>(fileBytes) + addBytes <= capBytes;
}

}  // namespace bbpolicy
