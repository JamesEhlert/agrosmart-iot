#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/tel_live_ring.h
 * REVISÃO: 2026-12-12 UTC (v5.33.0, FW-TEL-RAM-01)
 * PROPÓSITO: Guarda na RAM as leituras enviadas DIRETO para a nuvem (cartão fora ou falhando)
 *   até a mesma confirmação da fila do cartão: a sessão MQTT continuar viva por g_telConfirmMs
 *   (2 x keepalive + folga) depois do envio. Se a sessão cair antes, as leituras voltam para a
 *   fila de RAM e são enviadas de novo (ou gravadas no cartão, se ele voltou).
 *   Motivo (12/12, teste da fila): com o cartão fora, as leituras seq 258023 e 258031 saíram
 *   "publish OK" (QoS 0, só entrou no socket) e o roteador caiu 6–7 s depois: sumiram.
 *   Lógica pura (sem FreeRTOS/Arduino) para testar no PC: test_host/tel_live_ring_host_test.cpp.
 * ===================================================================================
 */
#include <stddef.h>
#include <stdint.h>

namespace telring {

template <typename T, size_t N>
class LiveRing {
 public:
  static_assert(N > 0, "LiveRing precisa de pelo menos 1 vaga");

  /**
   * Guarda uma leitura enviada direto. Cheio = a mais antiga sai (devolvida em `evicted`, se
   * não for nula) e a função devolve true; com N vagas e 1 leitura a cada 30 s, a mais antiga
   * já passou da janela de confirmação, então em uso normal nada se perde.
   */
  bool push(const T& item, uint32_t nowMs, uint32_t session, T* evicted) {
    bool dropped = false;
    if (count_ == N) {
      if (evicted) *evicted = buf_[head_].item;
      head_ = (head_ + 1) % N;
      count_--;
      dropped = true;
    }
    Entry& e = buf_[(head_ + count_) % N];
    e.item = item;
    e.sentMs = nowMs;
    e.session = session;
    count_++;
    return dropped;
  }

  /** Remove do começo as leituras confirmadas: mesma sessão e enviadas há >= confirmMs. */
  size_t confirm(uint32_t nowMs, uint32_t session, uint32_t confirmMs) {
    size_t n = 0;
    while (count_ > 0) {
      const Entry& e = buf_[head_];
      if (e.session != session) break;
      if (static_cast<uint32_t>(nowMs - e.sentMs) < confirmMs) break;  // aritmética com volta do millis()
      head_ = (head_ + 1) % N;
      count_--;
      n++;
    }
    return n;
  }

  /** true se alguma leitura guardada foi enviada numa sessão diferente da atual. */
  bool hasOtherSession(uint32_t session) const {
    for (size_t i = 0; i < count_; i++) {
      if (buf_[(head_ + i) % N].session != session) return true;
    }
    return false;
  }

  size_t size() const { return count_; }
  static constexpr size_t capacity() { return N; }
  /** 0 = a mais antiga. */
  const T& at(size_t i) const { return buf_[(head_ + i) % N].item; }
  void clear() { head_ = 0; count_ = 0; }

 private:
  struct Entry {
    T item;
    uint32_t sentMs;
    uint32_t session;
  };
  Entry buf_[N] = {};
  size_t head_ = 0;
  size_t count_ = 0;
};

}  // namespace telring
