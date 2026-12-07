#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/url_parts.h
 * REVISÃO: 2026-12-07 UTC (v5.30.1, FW-OTA-5)
 * PROPÓSITO: Extrai o nome do servidor de uma URL "https://host[:porta]/caminho?..." para o
 *   OTA confirmar que o DNS já responde antes de gastar uma tentativa de download. Puro e
 *   testado no PC; nunca devolve parte do caminho nem da query (onde fica a assinatura).
 * ===================================================================================
 */
#include <stddef.h>
#include <string.h>

namespace urlparts {

inline bool host(const char* url, char* out, size_t outSz) {
  if (url == nullptr || out == nullptr || outSz == 0) return false;
  out[0] = '\0';
  const char* p = nullptr;
  if (strncmp(url, "https://", 8) == 0) p = url + 8;
  else if (strncmp(url, "http://", 7) == 0) p = url + 7;
  else return false;
  size_t n = 0;
  while (p[n] != '\0' && p[n] != '/' && p[n] != ':' && p[n] != '?' && p[n] != '#') {
    char c = p[n];
    bool ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-' || c == '.';
    if (!ok) return false;  // userinfo (@), espaço etc.: não é um host simples
    n++;
  }
  if (n == 0 || n >= outSz) return false;
  memcpy(out, p, n);
  out[n] = '\0';
  return true;
}

}  // namespace urlparts
