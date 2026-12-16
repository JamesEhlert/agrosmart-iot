#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/log_mask.h
 * REVISÃO: 2026-12-14 UTC (v5.34.0, FW-LOG-MASK-01)
 * PROPÓSITO: Filtro central do log (regra pura, testada no PC). Antes de imprimir no monitor
 *   serial ou gravar na caixa-preta, troca por "<mascarado>":
 *     - qualquer palavra com "://" (URL; a URL assinada do OTA nunca pode sair);
 *     - qualquer palavra com "X-Amz-" (pedaço de URL assinada) ou "amazonaws" (endpoint do
 *       AWS IoT ou do S3);
 *     - endereço IPv4 (a.b.c.d, cada parte 0..255);
 *     - sequência longa de base64 (> 60 caracteres, com maiúsculas e minúsculas: certificado,
 *       token). Hash em hexadecimal (só minúsculas ou só maiúsculas) NÃO é mascarado.
 *   Defesa em profundidade: o código já não imprime nada disso; o filtro pega uma linha futura
 *   escrita sem cuidado. Continuam visíveis: device_id/tópicos, command_id, event_id, key_id,
 *   12 caracteres do SHA-256, RSSI, versões (5.33.3 tem 3 partes, não é IP).
 * ===================================================================================
 */
#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace logmask {

static constexpr const char* MASK = "<mascarado>";
static constexpr size_t MASK_LEN = 11;
static constexpr size_t B64_MIN_RUN = 61;

inline bool isDelim(char c) {
  return c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '"' || c == '\'' || c == '<' ||
         c == '>' || c == '(' || c == ')' || c == ',' || c == '|' || c == ';' || c == '[' || c == ']' ||
         c == '{' || c == '}';
}
inline bool isDigit(char c) { return c >= '0' && c <= '9'; }
inline bool isB64(char c) {
  return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || isDigit(c) || c == '+' || c == '/' || c == '=';
}

// Posição de `needle` em s[a, b) sem diferenciar maiúsculas (needle em minúsculas); b se não achou.
inline size_t findCi(const char* s, size_t a, size_t b, const char* needle) {
  const size_t n = strlen(needle);
  if (n == 0 || b < a || b - a < n) return b;
  for (size_t i = a; i + n <= b; i++) {
    size_t k = 0;
    for (; k < n; k++) {
      char c = s[i + k];
      if (c >= 'A' && c <= 'Z') c = static_cast<char>(c - 'A' + 'a');
      if (c != needle[k]) break;
    }
    if (k == n) return i;
  }
  return b;
}

// Troca s[a, b) por MASK. `len` = strlen(s) atual; `cap` = tamanho do buffer. Corta o fim se
// não couber. Devolve o novo comprimento.
inline size_t replaceRange(char* s, size_t cap, size_t len, size_t a, size_t b) {
  if (cap == 0 || a > b || b > len) return len;
  const size_t tail = len - b;  // bytes depois do trecho (sem o '\0')
  size_t newLen = a + MASK_LEN + tail;
  if (newLen > cap - 1) newLen = cap - 1;
  // move o resto (o que couber) para depois da máscara
  if (a + MASK_LEN < cap - 1) {
    size_t keep = newLen - (a + MASK_LEN);  // quanto do resto cabe
    memmove(s + a + MASK_LEN, s + b, keep);
  }
  size_t mcopy = MASK_LEN;
  if (a + mcopy > cap - 1) mcopy = cap - 1 - a;
  memcpy(s + a, MASK, mcopy);
  s[newLen] = '\0';
  return newLen;
}

// IPv4 começando em s[i] (s[i] dígito, sem dígito/ponto antes). Devolve o fim (exclusivo) ou 0.
inline size_t matchIpv4(const char* s, size_t len, size_t i) {
  size_t p = i;
  for (int part = 0; part < 4; part++) {
    size_t start = p;
    unsigned v = 0;
    while (p < len && isDigit(s[p]) && p - start < 3) { v = v * 10U + static_cast<unsigned>(s[p] - '0'); p++; }
    if (p == start || v > 255U) return 0;
    if (p < len && isDigit(s[p])) return 0;  // 4 dígitos ou mais
    if (part < 3) {
      if (p >= len || s[p] != '.') return 0;
      p++;
    }
  }
  if (p < len && (isDigit(s[p]) || (s[p] == '.' && p + 1 < len && isDigit(s[p + 1])))) return 0;
  return p;
}

// Aplica o filtro no próprio buffer. Devolve quantos trechos foram mascarados.
inline unsigned maskInPlace(char* s, size_t cap) {
  if (!s || cap == 0) return 0;
  s[cap - 1] = '\0';
  size_t len = strlen(s);
  unsigned hits = 0;
  size_t i = 0;
  while (i < len) {
    const bool tokenStart = (i == 0) || isDelim(s[i - 1]);
    if (tokenStart && !isDelim(s[i])) {
      size_t j = i;
      while (j < len && !isDelim(s[j])) j++;
      size_t h = findCi(s, i, j, "://");
      const size_t h2 = findCi(s, i, j, "x-amz-");
      const size_t h3 = findCi(s, i, j, "amazonaws");
      if (h2 < h) h = h2;
      if (h3 < h) h = h3;
      if (h < j) {
        // "chave=valor": a chave fica (url=, host=); do valor em diante, até o fim da palavra, some
        size_t a = i;
        for (size_t k = i; k < h; k++) if (s[k] == '=') a = k + 1;
        len = replaceRange(s, cap, len, a, j);
        hits++;
        i = a + MASK_LEN;
        continue;
      }
    }
    // base64 longo (em qualquer ponto da palavra)
    if (isB64(s[i]) && (i == 0 || !isB64(s[i - 1]))) {
      size_t j = i;
      bool up = false, low = false;
      while (j < len && isB64(s[j])) {
        if (s[j] >= 'A' && s[j] <= 'Z') up = true;
        if (s[j] >= 'a' && s[j] <= 'z') low = true;
        j++;
      }
      if (j - i >= B64_MIN_RUN && up && low) {
        len = replaceRange(s, cap, len, i, j);
        hits++;
        i += MASK_LEN;
        continue;
      }
    }
    if (isDigit(s[i]) && (i == 0 || (!isDigit(s[i - 1]) && s[i - 1] != '.'))) {
      size_t e = matchIpv4(s, len, i);
      if (e > 0) {
        len = replaceRange(s, cap, len, i, e);
        hits++;
        i += MASK_LEN;
        continue;
      }
    }
    i++;
  }
  return hits;
}

}  // namespace logmask
