#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/services/logger.h
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-14 UTC (v5.34.0: FW-LOG-FMT-01, LVL-01, MASK-01, MARK-01 e FW-BLACKBOX-01)
 * PROPÓSITO: Formatador atômico de logs seriais thread-safe (protegido por logMutex),
 *            macros LOGE/LOGW/LOGM/LOGI/LOGD e utilitários seguros de strings/hexadecimal.
 * CHANGELOG v5.34.0:
 * - Linha com hora UTC da placa (ms), uptime, nível e tarefa (core/log_format.h).
 * - Níveis separados: LOG_LEVEL 0=ERR, 1=+WRN, 2=+INF e marcos (jardim), 3=+DBG (bancada).
 * - LOGM = "marco": linha INF importante (boot, rede, comando, válvula, OTA) que vai também para
 *   a caixa-preta. Aparece no monitor como [MRK].
 * - Filtro central de máscara (core/log_mask.h): URL, X-Amz-, amazonaws, IPv4 e base64 longo.
 * - ERR, WRN e MRK vão para a caixa-preta (services/blackbox.h) qualquer que seja o LOG_LEVEL.
 * ===================================================================================
 */
#include <Arduino.h>
#include <esp_timer.h>
#include <stdint.h>
#include <stddef.h>
#include "config/app_config.h"

inline uint32_t msNow() {
  return static_cast<uint32_t>(millis());
}

/**
 * v5.33.0 (FW-WRAP-01): tempo desde o boot em 64 bits (não dá a volta). Para regras do tipo
 * "depois de X minutos ligada", que com `msNow()` voltariam a ser falsas depois de 24,8 dias.
 */
inline uint64_t uptimeMs64() {
  return static_cast<uint64_t>(esp_timer_get_time()) / 1000ULL;
}

/**
 * Formata e imprime uma linha completa de log na porta Serial de forma sincronizada
 * (protegida por `logMutex`), impedindo que mensagens simultâneas de diferentes tasks
 * do FreeRTOS se misturem na mesma linha.
 */
void logPrintFormatted(const char* level, const char* fmt, ...);

/**
 * v5.34.0 (FW-LOG-FMT-01): acerta o relógio do log (hora UTC em ms agora). Chamado quando a hora
 * fica válida: DS3231 no boot, NTP sincronizado, relógio achado depois da partida. Sem I2C no log.
 */
void logClockSetUtcMs(uint64_t utcMs);

/** v5.34.0: hora UTC (ms) pelo relógio do log; false se ainda não há hora válida. */
bool logClockUtcMs(uint64_t& utcMsOut);

/**
 * Cópia segura de string C com garantia de terminação nula ('\0').
 */
void safeCopy(char* dst, size_t dstSz, const char* src);

/**
 * Verifica se uma string contém exatamente 64 caracteres hexadecimais válidos (SHA-256).
 */
bool isValidSha256Hex(const char* hexStr);

/**
 * Converte um array binário de bytes (ex.: 32 bytes SHA-256) para hexadecimal minúsculo.
 */
void bytesToHexLower(const uint8_t* bytes, size_t len, char* outHex, size_t outSz);

// v5.34.0 (FW-LOG-LVL-01): ERR, WRN e MRK sempre chamam o logger (a caixa-preta grava os três);
// o próprio logger decide se imprime no monitor pelo LOG_LEVEL. INF e DBG somem na compilação.
#define LOGE(fmt, ...) do { logPrintFormatted("ERR", (fmt), ##__VA_ARGS__); } while(0)
#define LOGW(fmt, ...) do { logPrintFormatted("WRN", (fmt), ##__VA_ARGS__); } while(0)
#define LOGM(fmt, ...) do { logPrintFormatted("MRK", (fmt), ##__VA_ARGS__); } while(0)
#define LOGI(fmt, ...) do { if (LOG_LEVEL >= 2) { logPrintFormatted("INF", (fmt), ##__VA_ARGS__); } } while(0)
#define LOGD(fmt, ...) do { if (LOG_LEVEL >= 3) { logPrintFormatted("DBG", (fmt), ##__VA_ARGS__); } } while(0)