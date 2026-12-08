#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/ota_clean_boot.h
 * REVISÃO: 2026-12-08 UTC (v5.30.6, FW-MEM-3)
 * PROPÓSITO: Regras puras (sem Arduino, testadas no PC) do "OTA em boot limpo".
 *
 *   Medição de 08/12 02:24–02:26Z (OTA 5.30.4 -> 5.30.5, 2 quedas provocadas): cada abertura
 *   da conexão HTTPS com o S3 consome ~65 KB no pico do handshake TLS. Com a estação rodando
 *   (MQTT liberado, demais tasks vivas) havia 83,7 KB livres na tentativa 1 e 79,2 KB na 2
 *   (maior bloco 43 KB -> 36,9 KB: a RAM fragmenta a cada sessão TLS); o mínimo caiu para
 *   13.928 B. O buffer de entrada do mbedTLS precisa de ~16,7 KB CONTÍGUOS: com pouca folga e a
 *   RAM picotada, o handshake falha por falta de memória (-0x7F00).
 *
 *   O heap do ESP32 não se desfragmenta sozinho (ponteiros não podem ser movidos); o único
 *   "reset" de verdade é reiniciar. No boot havia 201 KB livres e bloco de 110 KB. Por isso,
 *   desde a 5.30.6, o padrão é: recebeu o OTA (assinatura já conferida) -> grava o job na NVS
 *   -> reinicia -> baixa logo depois do Wi-Fi, antes do MQTT. Se a RAM picotar no meio do
 *   download (tentativa >= 2), mais um reinício limpo é permitido se a URL ainda tiver tempo.
 *
 *   otaclean::urlExpiryEpoch — lê X-Amz-Date + X-Amz-Expires (SigV4) ou Expires (SigV2) da URL
 *   pré-assinada e devolve o instante (epoch UTC) em que ela expira; 0 = não deu para ler.
 *   otaclean::decideStart / retryNeedsReboot — decisões, com limite de reinícios por job. Nunca
 *   reinicia com o firmware atual ainda em observação (pending verify): o bootloader entenderia
 *   como falha e voltaria para a versão anterior.
 * ===================================================================================
 */
#include <stdint.h>
#include <string.h>

namespace otaclean {

// Dias desde 1970-01-01 (algoritmo civil de H. Hinnant; válido para o calendário gregoriano).
inline int64_t daysFromCivil(int64_t y, uint32_t m, uint32_t d) {
  y -= m <= 2 ? 1 : 0;
  const int64_t era = (y >= 0 ? y : y - 399) / 400;
  const uint32_t yoe = static_cast<uint32_t>(y - era * 400);
  const uint32_t doy = (153 * (m + (m > 2 ? static_cast<uint32_t>(-3) : 9)) + 2) / 5 + d - 1;
  const uint32_t doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  return era * 146097 + static_cast<int64_t>(doe) - 719468;
}

// Procura o parâmetro `name` (ex.: "X-Amz-Date") na query da URL. Exige que venha logo depois
// de '?' ou '&' e seguido de '='. Devolve o início do valor e o tamanho (até '&' ou fim).
inline const char* findParam(const char* url, const char* name, size_t& lenOut) {
  lenOut = 0;
  if (!url || !name) return nullptr;
  const char* q = strchr(url, '?');
  if (!q) return nullptr;
  const size_t nl = strlen(name);
  const char* p = q;
  while (p && *p) {
    const char* key = p + 1;  // p aponta para '?' ou '&'
    if (strncmp(key, name, nl) == 0 && key[nl] == '=') {
      const char* v = key + nl + 1;
      const char* e = strchr(v, '&');
      lenOut = e ? static_cast<size_t>(e - v) : strlen(v);
      return v;
    }
    p = strchr(key, '&');
  }
  return nullptr;
}

inline bool parseUint(const char* s, size_t n, uint32_t maxVal, uint32_t& out) {
  if (!s || n == 0 || n > 10) return false;
  uint64_t v = 0;
  for (size_t i = 0; i < n; i++) {
    if (s[i] < '0' || s[i] > '9') return false;
    v = v * 10 + static_cast<uint32_t>(s[i] - '0');
  }
  if (v > maxVal) return false;
  out = static_cast<uint32_t>(v);
  return true;
}

// "20261208T022440Z" -> epoch UTC. 0 se o formato não bater.
inline uint32_t parseAmzDate(const char* s, size_t n) {
  if (!s || n != 16 || s[8] != 'T' || s[15] != 'Z') return 0;
  uint32_t y = 0, mo = 0, d = 0, h = 0, mi = 0, se = 0;
  if (!parseUint(s, 4, 9999, y) || !parseUint(s + 4, 2, 12, mo) || !parseUint(s + 6, 2, 31, d) ||
      !parseUint(s + 9, 2, 23, h) || !parseUint(s + 11, 2, 59, mi) || !parseUint(s + 13, 2, 59, se)) {
    return 0;
  }
  if (y < 2020 || mo == 0 || d == 0) return 0;
  int64_t days = daysFromCivil(static_cast<int64_t>(y), mo, d);
  int64_t ep = days * 86400LL + h * 3600LL + mi * 60LL + se;
  if (ep <= 0 || ep > 0xFFFFFFFFLL) return 0;
  return static_cast<uint32_t>(ep);
}

// Instante (epoch UTC) em que a URL pré-assinada deixa de valer. 0 = desconhecido.
inline uint32_t urlExpiryEpoch(const char* url) {
  size_t n = 0;
  const char* d = findParam(url, "X-Amz-Date", n);
  if (d) {
    uint32_t start = parseAmzDate(d, n);
    size_t en = 0;
    const char* e = findParam(url, "X-Amz-Expires", en);
    uint32_t secs = 0;
    if (start && e && parseUint(e, en, 604800UL, secs)) return start + secs;  // SigV4: até 7 dias
    return 0;
  }
  const char* x = findParam(url, "Expires", n);  // SigV2: epoch absoluto
  uint32_t abs = 0;
  if (x && parseUint(x, n, 0xFFFFFFFFUL, abs) && abs > 1577836800UL) return abs;  // > 2020-01-01
  return 0;
}

// Segundos de validade que sobram (pode ser negativo). -1000000 = desconhecido (sem relógio
// válido ou URL sem data): quem chama cai no orçamento fixo de antes.
static constexpr int32_t kUnknownLeft = -1000000;
inline int32_t secondsLeft(uint32_t expiryEpoch, uint32_t nowEpoch, bool nowValid) {
  if (!expiryEpoch || !nowValid) return kUnknownLeft;
  int64_t left = static_cast<int64_t>(expiryEpoch) - static_cast<int64_t>(nowEpoch);
  if (left > 2000000000LL) left = 2000000000LL;
  if (left < -2000000000LL) left = -2000000000LL;
  return static_cast<int32_t>(left);
}

// Orçamento de tempo do download: o menor entre o fixo e o que a URL ainda vale (menos margem).
// Devolve 0 se a URL já expirou (ou vai expirar dentro da margem).
inline uint32_t budgetMs(uint32_t fixedMs, int32_t leftS, int32_t marginS) {
  if (leftS == kUnknownLeft) return fixedMs;
  int64_t usable = static_cast<int64_t>(leftS) - marginS;
  if (usable <= 0) return 0;
  int64_t ms = usable * 1000LL;
  return ms < static_cast<int64_t>(fixedMs) ? static_cast<uint32_t>(ms) : fixedMs;
}

enum class StartAction : uint8_t { Proceed = 0, CleanReboot = 1, AbortLowMem = 2 };

struct StartInput {
  bool fromBoot;        // este job já veio de um reinício limpo
  bool alwaysClean;     // OTA_CLEAN_BOOT_ALWAYS
  bool sdOk;            // sem cartão, as leituras da RAM não teriam onde ficar no reinício
  bool lowMem;          // abaixo dos limites depois de liberar o MQTT
  bool pendingVerify;   // firmware atual ainda em observação: reiniciar faria o bootloader voltar à versão anterior
  uint8_t cleanBoots;   // reinícios limpos já usados por este job
  uint8_t maxCleanBoots;
  int32_t urlLeftS;     // kUnknownLeft = desconhecido
  int32_t minLeftS;     // tempo mínimo de URL para valer a pena reiniciar
};

inline bool timeAllowsReboot(int32_t urlLeftS, int32_t minLeftS) {
  return urlLeftS == kUnknownLeft || urlLeftS >= minLeftS;
}

// Antes da 1ª tentativa (logo depois de liberar o TLS do MQTT).
inline StartAction decideStart(const StartInput& in) {
  const bool canReboot = !in.pendingVerify && !in.fromBoot && in.cleanBoots < in.maxCleanBoots &&
                         timeAllowsReboot(in.urlLeftS, in.minLeftS);
  const bool want = in.lowMem || (in.alwaysClean && in.sdOk);
  if (want && canReboot) return StartAction::CleanReboot;
  if (in.lowMem) return StartAction::AbortLowMem;
  return StartAction::Proceed;
}

// Antes de uma nova tentativa (>= 2) com a RAM abaixo dos limites: reiniciar limpo e baixar do
// zero, se ainda houver reinício disponível e tempo de URL; senão tenta assim mesmo.
inline bool retryNeedsReboot(bool lowMem, bool pendingVerify, uint8_t cleanBoots, uint8_t maxCleanBoots,
                             int32_t urlLeftS, int32_t minLeftS) {
  return lowMem && !pendingVerify && cleanBoots < maxCleanBoots && timeAllowsReboot(urlLeftS, minLeftS);
}

}  // namespace otaclean
