#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/bb_ring.h
 * REVISÃO: 2026-12-14 UTC (v5.34.0, FW-BLACKBOX-01 e FW-BLACKBOX-02)
 * PROPÓSITO: Anel de linhas da caixa-preta (regra pura, testada no PC).
 *
 *   Na placa, o anel mora na memória RTC (RTC_NOINIT_ATTR): ela sobrevive a reinício por
 *   software, pânico e watchdog (NÃO à falta de energia). O mesmo anel faz dois papéis:
 *     1. fila entre quem escreve o log (qualquer tarefa) e quem grava no cartão (a tarefa de
 *        rede, dona do cartão) - FW-BLACKBOX-01;
 *     2. "últimas linhas antes do travamento" - FW-BLACKBOX-02: depois de um pânico, as linhas
 *        que não tinham chegado ao cartão continuam aqui e são gravadas no boot seguinte.
 *   Sem gastar RAM comum (o TLS precisa dela).
 *
 *   Regras:
 *     - só linhas inteiras, cada uma termina em '\n' (quebras dentro da mensagem viram espaço);
 *     - `head` e `tail` contam bytes desde sempre (dão a volta em 4 GB, a conta continua certa
 *       porque CAP é potência de 2); usado = head - tail;
 *     - anel cheio: sai a linha MAIS ANTIGA (a mais nova é a que explica um travamento) e conta
 *       em `dropped` (vira sys.bb_drop: linhas que não chegaram ao cartão);
 *     - cabeçalho com número mágico + CRC: no 1o boot (energia ligada) a RTC tem lixo e o anel
 *       é zerado; quem chama confere com valid().
 *   Concorrência: quem chama protege push/consume com uma trava (na placa, portMUX).
 * ===================================================================================
 */
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "core/crc32_small.h"

namespace bbring {

static constexpr uint32_t MAGIC = 0x31524242U;  // "BBR1"
static constexpr uint32_t CAP = 2048U;          // potência de 2 (a RTC lenta tem só 8 KB)
static constexpr uint32_t MAX_LINE = 480U;      // linha maior é cortada (o logger produz ~440)
static_assert((CAP & (CAP - 1U)) == 0U, "CAP precisa ser potencia de 2");
static_assert(MAX_LINE * 2U <= CAP, "uma linha nao pode ocupar mais da metade do anel");

struct Ring {
  uint32_t magic;
  uint32_t head;     // bytes escritos desde sempre
  uint32_t tail;     // início da linha mais antiga ainda não gravada no cartão
  uint32_t dropped;  // linhas que saíram do anel sem ir para o cartão
  uint32_t crc;      // CRC dos 4 campos acima
  uint8_t data[CAP];
};

inline uint32_t headerCrc(const Ring& r) {
  const uint32_t v[4] = {r.magic, r.head, r.tail, r.dropped};
  return crcsmall::crc32(v, sizeof(v));
}
inline void seal(Ring& r) { r.crc = headerCrc(r); }
inline uint32_t used(const Ring& r) { return r.head - r.tail; }
inline bool valid(const Ring& r) { return r.magic == MAGIC && r.crc == headerCrc(r) && used(r) <= CAP; }
inline void reset(Ring& r) {
  r.magic = MAGIC;
  r.head = 0;
  r.tail = 0;
  r.dropped = 0;
  seal(r);
}
inline uint8_t at(const Ring& r, uint32_t pos) { return r.data[pos & (CAP - 1U)]; }

// Tira a linha mais antiga (até o '\n'). Sem '\n' (conteúdo estragado): esvazia.
inline void dropOldestLine(Ring& r) {
  for (uint32_t p = r.tail; p != r.head; p++) {
    if (at(r, p) == '\n') { r.tail = p + 1U; r.dropped++; return; }
  }
  r.tail = r.head;
  r.dropped++;
}

// Acrescenta a linha `a` + `b` + '\n' (b pode ser nulo). Corta em MAX_LINE. Devolve quantas
// linhas antigas saíram para caber.
inline uint32_t push(Ring& r, const char* a, uint32_t na, const char* b, uint32_t nb) {
  if (!a) na = 0;
  if (!b) nb = 0;
  if (na > MAX_LINE - 1U) { na = MAX_LINE - 1U; nb = 0; }
  if (na + nb > MAX_LINE - 1U) nb = MAX_LINE - 1U - na;
  const uint32_t total = na + nb + 1U;
  const uint32_t before = r.dropped;
  while (used(r) + total > CAP) dropOldestLine(r);
  uint32_t p = r.head;
  for (uint32_t i = 0; i < na; i++, p++) {
    char c = a[i];
    r.data[p & (CAP - 1U)] = static_cast<uint8_t>((c == '\n' || c == '\r' || c == '\0') ? ' ' : c);
  }
  for (uint32_t i = 0; i < nb; i++, p++) {
    char c = b[i];
    r.data[p & (CAP - 1U)] = static_cast<uint8_t>((c == '\n' || c == '\r' || c == '\0') ? ' ' : c);
  }
  r.data[p & (CAP - 1U)] = '\n';
  r.head = p + 1U;
  seal(r);
  return r.dropped - before;
}

// Copia para `out` as linhas inteiras a partir de `tail`, sem passar de maxN. Não consome.
// Devolve os bytes copiados (0 = vazio ou a 1a linha não coube); `lines` = quantas.
inline uint32_t peekLines(const Ring& r, char* out, uint32_t maxN, uint32_t& lines) {
  lines = 0;
  uint32_t n = 0, lastEnd = 0;
  for (uint32_t p = r.tail; p != r.head && n < maxN; p++) {
    char c = static_cast<char>(at(r, p));
    out[n++] = c;
    if (c == '\n') { lastEnd = n; lines++; }
  }
  return lastEnd;
}

// Marca como gravado até `endPos` (= tail do peek + bytes). Se, entre o peek e aqui, quem escreve
// já empurrou o tail para depois de endPos (anel cheio), não volta para trás.
inline void consumeUpTo(Ring& r, uint32_t endPos) {
  const uint32_t ahead = endPos - r.tail;
  if (ahead <= used(r)) {
    r.tail = endPos;
    seal(r);
  }
}

inline uint32_t countLines(const Ring& r) {
  uint32_t n = 0;
  for (uint32_t p = r.tail; p != r.head; p++) if (at(r, p) == '\n') n++;
  return n;
}

}  // namespace bbring
