#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/telemetry_json.h
 * REVISÃO: 2026-12-08 UTC (v5.30.4: disp_tap_ign/disp_pause no lugar de disp_evt_skip na ordem de corte)
 * REVISÃO ANTERIOR: 2026-12-07 UTC (v5.30.1 FW-JSON-2: setCounter; v5.29.1 FW-JSON-1)
 * PROPÓSITO: Regras do JSON da telemetria, testadas no PC com o ArduinoJson real:
 *   - setFixed2: número com 2 casas ("27.31" em vez de "27.30999947"): é o valor que a
 *     estação já arredondava, sem os dígitos falsos do float; menos bytes por linha.
 *   - trimToFit: a telemetria inteira é UMA linha da fila do cartão (máx. PENDING_LINE_MAX
 *     = 1500 bytes). A linha típica já tem ~1.400 bytes. Se um dia passar do limite, em vez
 *     de perder a leitura (antes: JSON recusado -> amostra descartada ou presa na fila),
 *     tira só contadores de diagnóstico, do menos para o mais útil. Nunca tira sensores,
 *     identificação, válvula, versão, memória nem a fila.
 * ===================================================================================
 */
#include <ArduinoJson.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>

namespace teljson {

inline void setFixed2(JsonObject o, const char* key, float v) {
  if (!isfinite(v)) {  // mantém o comportamento antigo para valor inválido
    o[key] = v;
    return;
  }
  char b[16];
  int n = snprintf(b, sizeof(b), "%.2f", static_cast<double>(v));
  if (n <= 0 || n >= static_cast<int>(sizeof(b))) {
    o[key] = v;
    return;
  }
  o[key] = serialized(static_cast<char*>(b), static_cast<size_t>(n));  // char*: copiado
}

// v5.30.1 (FW-JSON-2): contador de ERRO só entra na linha quando é maior que zero
// (schema 3: ausente = 0). Em 07/12 a linha típica tinha 1.447 B e chegava a 1.472 B com a
// válvula ligada, de 1.500 B possíveis; ~20 contadores quase sempre zerados ocupavam ~310 B.
// O site já lê esses campos com "?? 0". Contadores de estado (wifi_disc, mqtt_reconn,
// aht_err, flood_rejects etc.) continuam sempre presentes.
template <typename T>
inline void setCounter(JsonObject o, const char* key, T v) {
  if (v != 0) o[key] = v;
}

// Do menos útil para o mais útil. Só diagnóstico; a estação continua com tudo na RAM/log.
static const char* const TRIM_ORDER[] = {
  "bb_drop", "bb_cap", "bb_err",  // v5.34.0 (FW-BLACKBOX-01): o cartão já tem o detalhe
  "stk", "bmp_temp",  // v5.31.0: diagnóstico novo sai primeiro
  "disp_tap_ign", "disp_pause", "hist_del", "hist_days", "heap_min_up", "i2c_rec", "i2c_err", "crash_streak",
  "crash_slow",  // v5.35.2 (FW-CRASH-SLOW-01): o health=alert fica; só o número sai
  "ack_evicted", "ack_repaired", "ack_write_fail", "ack_besteffort", "ack_abandoned",
  "flood_rejects", "csv_err", "sd_del_err", "sd_torn", "q_full", "sd_repair", "sd_lost",
  "sd_vfail", "sd_boot_try", "sd_err_ago", "corrupt_lines", "rain_interlocks", "ack_drops",
  "cmd_rejected", "nvs_free", "soil_dry", "soil_wet", "tele_int_ms", "btn_min", "btn_fault",
  "disp_left_s", "disp_def", "tel_resent", "pending_seg_r", "pending_seg_w", "pending_off",
  "sd_used_pct",
};
static constexpr size_t TRIM_MARK_BYTES = 16;  // espaço para ,"tel_trim":NN

// Devolve quantos campos tirou (0 = já cabia). O chamador grava sys.tel_trim e confere de novo.
inline uint8_t trimToFit(JsonDocument& doc, size_t maxLen) {
  if (measureJson(doc) <= maxLen) return 0;
  JsonObject sys = doc["sys"];
  if (sys.isNull()) return 0;
  uint8_t removed = 0;
  for (const char* key : TRIM_ORDER) {
    if (!sys.containsKey(key)) continue;
    sys.remove(key);
    removed++;
    if (measureJson(doc) + TRIM_MARK_BYTES <= maxLen) break;
  }
  return removed;
}

}  // namespace teljson
