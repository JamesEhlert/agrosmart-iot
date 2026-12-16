#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/wifi_reason.h
 * REVISÃO: 2026-12-14 UTC (v5.34.0, FW-LOG-NET-01)
 * PROPÓSITO: Nome do motivo que o rádio Wi-Fi do ESP32 informa quando cai (regra pura).
 *   Os números são os do ESP-IDF (wifi_err_reason_t), iguais no núcleo 2.0.17 e no 3.x.
 *   No jardim isso separa "sinal ruim" (200 BEACON_TIMEOUT) de "roteador desligado/longe"
 *   (201 NO_AP_FOUND) e de "senha/autenticação" (2, 15, 202, 204).
 * ===================================================================================
 */
#include <stdint.h>

namespace wifireason {

inline const char* name(uint16_t r) {
  switch (r) {
    case 0:   return "SEM_EVENTO";
    case 1:   return "UNSPECIFIED";
    case 2:   return "AUTH_EXPIRE";
    case 3:   return "AUTH_LEAVE";
    case 4:   return "ASSOC_EXPIRE";
    case 5:   return "ASSOC_TOOMANY";
    case 6:   return "NOT_AUTHED";
    case 7:   return "NOT_ASSOCED";
    case 8:   return "ASSOC_LEAVE";
    case 9:   return "ASSOC_NOT_AUTHED";
    case 13:  return "IE_INVALID";
    case 14:  return "MIC_FAILURE";
    case 15:  return "4WAY_HANDSHAKE_TIMEOUT";
    case 16:  return "GROUP_KEY_UPDATE_TIMEOUT";
    case 23:  return "802_1X_AUTH_FAILED";
    case 34:  return "MISSING_ACKS";
    case 200: return "BEACON_TIMEOUT";
    case 201: return "NO_AP_FOUND";
    case 202: return "AUTH_FAIL";
    case 203: return "ASSOC_FAIL";
    case 204: return "HANDSHAKE_TIMEOUT";
    case 205: return "CONNECTION_FAIL";
    case 206: return "AP_TSF_RESET";
    case 207: return "ROAMING";
    default:  return "OUTRO";
  }
}

// Explicação curta em português para quem lê o log.
inline const char* hint(uint16_t r) {
  switch (r) {
    case 200: case 34: return "sinal fraco/perdido";
    case 201: return "roteador sumiu (desligado ou longe)";
    case 2: case 15: case 202: case 204: case 23: return "autenticacao (senha ou roteador ocupado)";
    case 8: case 3: return "saida pedida";
    default: return "-";
  }
}

}  // namespace wifireason
