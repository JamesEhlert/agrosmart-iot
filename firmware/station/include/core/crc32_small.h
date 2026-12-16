#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/crc32_small.h
 * REVISÃO: 2026-12-14 UTC (v5.34.0, FW-BLACKBOX-02 e FW-LOG-RBINTENT-01)
 * PROPÓSITO: CRC-32 (IEEE, o mesmo do zip) sem tabela, para conferir as estruturas guardadas na
 *   memória RTC (que sobrevive a reinício por software, pânico e watchdog, mas nasce com lixo
 *   quando a energia liga). Só cabeçalhos pequenos (< 100 B): sem tabela = zero RAM.
 * ===================================================================================
 */
#include <stddef.h>
#include <stdint.h>

namespace crcsmall {

inline uint32_t crc32(const void* data, size_t n, uint32_t crc = 0) {
  const uint8_t* p = static_cast<const uint8_t*>(data);
  crc = ~crc;
  for (size_t i = 0; i < n; i++) {
    crc ^= p[i];
    for (int k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xEDB88320U & (0U - (crc & 1U)));
  }
  return ~crc;
}

}  // namespace crcsmall
