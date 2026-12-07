#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/display_event_queue.h
 * REVISÃO: 2026-12-07 UTC (v5.30.3: idade com sinal; v5.30.1, FW-ACK-5)
 * PROPÓSITO: Fila pequena (RAM) dos eventos do botão do display que ainda não entraram no
 *   outbox durável. Em 07/12 (serial 19:30:13Z) um aperto foi descartado com "vagas livres=0"
 *   quando havia 7 vagas: o mutex do outbox estava ocupado (reenvios do boot gravando na NVS)
 *   e a falha de lock era lida como "zero vagas". Agora:
 *   - outbox OCUPADO -> o evento espera aqui e entra assim que o lock sair (ordem preservada);
 *   - outbox CHEIO (abaixo da folga mínima) -> descartado e contado, como antes (o display é
 *     conveniência; as vagas ficam para LIGAR/DESLIGAR da válvula);
 *   - evento parado há mais de `maxAgeMs` ou fila cheia -> descartado e contado.
 *   Sem alocação dinâmica; usado só pela task dos botões.
 * ===================================================================================
 */
#include <stdint.h>

namespace dispevt {

struct Event {
  bool on = false;
  int32_t durationS = 0;
  uint32_t atMs = 0;
};

enum Decision : uint8_t { Record = 0, Defer = 1, DropFull = 2 };

// Evento novo: se já há eventos esperando, vai para o fim da fila (nunca passa na frente).
inline Decision decide(bool lockOk, unsigned freeSlots, unsigned minFree, bool queueEmpty) {
  if (!queueEmpty || !lockOk) return Defer;
  return freeSlots >= minFree ? Record : DropFull;
}

template <unsigned N>
struct Queue {
  Event items[N];
  unsigned count = 0;

  bool empty() const { return count == 0; }
  const Event& front() const { return items[0]; }
  void pop() {
    if (count == 0) return;
    for (unsigned i = 1; i < count; ++i) items[i - 1] = items[i];
    count--;
  }
  // Fila cheia: sai o mais antigo (o estado mais recente do display é o que importa).
  // Devolve true se precisou descartar um.
  bool push(const Event& e) {
    bool dropped = false;
    if (count == N) { pop(); dropped = true; }
    items[count++] = e;
    return dropped;
  }
  // Descarta (da frente) os que esperam há mais de maxAgeMs. Devolve quantos saíram.
  // v5.30.3 (FW-ACK-6): idade COM SINAL. Em 07/12 21:36:01Z um evento gravado 1 ms DEPOIS do
  // `now` do laço deu idade "negativa" que, sem sinal, virou ~49 dias e foi descartado na hora.
  // Evento "do futuro" (relógio do laço atrasado) tem idade 0; o estouro do millis continua ok.
  unsigned expire(uint32_t nowMs, uint32_t maxAgeMs) {
    unsigned n = 0;
    while (count > 0) {
      int32_t age = static_cast<int32_t>(nowMs - items[0].atMs);
      if (age <= 0 || static_cast<uint32_t>(age) <= maxAgeMs) break;
      pop();
      n++;
    }
    return n;
  }
};

}  // namespace dispevt
