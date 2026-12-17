#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/wdx_station.h
 * REVISÃO: 2026-12-16 UTC (v5.35.0, FW-WDX-01: lado da estação do supervisor externo ESP32-C3)
 * PROPÓSITO: A decisão do sinal de vida da estação, em C++17 puro (sem Arduino), testada no PC
 *            (test_host/wdx_station_host_test.cpp) contra o MESMO protocolo que o C3 usa:
 *            supervisor-c3/include/protocolo/wdx_protocol.h (incluído, nunca copiado; o build passa
 *            -I ../supervisor-c3/include/protocolo, caminho igual no privado e no público).
 *
 *   - D4 (estação -> C3): troca de nível a cada 10 s SÓ se as 5 tarefas críticas deram presença nos
 *     últimos 150 s (wdx::BeatGate + wdx::StationBeat). Tarefa sumida = fio parado = o C3 reinicia a
 *     estação depois de 5 min (o watchdog interno de 120 s age antes, se ele estiver funcionando).
 *   - D13 (C3 -> estação): o nível é AMOSTRADO a cada tick (250 ms no ESP32) e cada mudança soma uma troca.
 *     O C3 troca no mínimo a cada 2 s, então 250 ms nunca perde troca e um pico curto de ruído quase
 *     nunca cai no instante da amostra (por isso não há interrupção). A cada 60 s a janela vai para o
 *     wdx::PeerTracker: ok / absent / irregular / reset (sys.wdx).
 *   - Mudo (só o build de bancada, `c3 mudo`): o D4 para como se a estação tivesse travado, o resto
 *     continua. No build de campo nada chama setMuted().
 *
 * Quem chama (services/wdx_link.cpp): um esp_timer de 250 ms (tick) e as tarefas, junto de cada
 * esp_task_wdt_reset() (checkIn). O link protege esta classe com um spinlock: ela não é thread-safe.
 * ===================================================================================
 */
#include <cstddef>
#include <cstdint>

#include "wdx_protocol.h"

namespace wdxst {

// Tarefas que precisam estar vivas para o D4 trocar (as 5 do main.cpp, todas no watchdog de 120 s).
enum Task : uint8_t { T_VALVE = 0, T_SENSORS, T_NET, T_DISPLAY, T_BUTTONS, T_COUNT };

inline const char* taskName(uint8_t t) {
  switch (t) {
    case T_VALVE: return "valve";
    case T_SENSORS: return "sensors";
    case T_NET: return "net";
    case T_DISPLAY: return "dsp";
    case T_BUTTONS: return "btn";
  }
  return "?";
}

constexpr uint32_t TICK_MS = 250;  // período do esp_timer do link

static_assert(TICK_MS * 4 <= wdx::C3_BEAT_ANNOUNCE_MS,
              "a amostra do D13 precisa ser bem mais rápida que a troca mais rápida do C3 (2 s)");

struct TickOut {
  bool d4Changed = false;   // grave o nível novo no D4 agora
  uint8_t d4Level = 0;      // nível que o D4 deve ter
  bool windowClosed = false;  // fechou uma janela de 60 s do D13 nesta chamada
  wdx::Peer peer = wdx::Peer::Off;  // estado do C3 depois desta chamada
  bool resetEvent = false;  // entrou em "reset" agora (o C3 anunciou que reiniciou a estação): some 1 no wdx_n
};

class Station {
 public:
  explicit Station(bool enabled) : enabled_(enabled), tracker_(enabled) {}

  void checkIn(uint8_t task, uint32_t now) {
    if (task >= T_COUNT) return;
    gate_.checkIn(task, now);
    seen_[task] = true;  // cópia só para diagnóstico (o BeatGate do protocolo não expõe as idades)
    last_[task] = now;
  }

  // Só o build de bancada chama (c3 mudo). Mudo = o D4 para no nível em que está.
  void setMuted(bool m) { muted_ = m; }
  bool muted() const { return muted_; }

  bool enabled() const { return enabled_; }
  bool tasksHealthy(uint32_t now) const { return gate_.healthy(now); }
  uint8_t d4Level() const { return beat_.level(); }
  wdx::Peer peer() const { return tracker_.state(); }
  uint32_t resetEvents() const { return tracker_.resetEvents(); }
  uint32_t edgesInWindow() const { return edges_; }

  // d13 = nível lido agora no D13 (0/1).
  TickOut tick(uint32_t now, uint8_t d13) {
    TickOut o;
    // D4: o StationBeat cuida do relógio de 10 s; mudo conta como tarefa doente (fio parado).
    const bool healthy = !muted_ && gate_.healthy(now);
    o.d4Changed = beat_.tick(now, enabled_, healthy);
    o.d4Level = beat_.level();

    // D13: troca = nível diferente da amostra anterior.
    if (!enabled_) {
      o.peer = tracker_.state();
      return o;
    }
    d13 = d13 ? 1 : 0;
    if (!haveLast_) {
      haveLast_ = true;
      last13_ = d13;
      windowStart_ = now;
    } else if (d13 != last13_) {
      last13_ = d13;
      if (edges_ < 0xFFFFu) ++edges_;
    }
    if (static_cast<uint32_t>(now - windowStart_) >= wdx::PEER_WINDOW_MS) {
      const uint32_t before = tracker_.resetEvents();
      tracker_.onWindow(edges_);
      o.windowClosed = true;
      o.resetEvent = tracker_.resetEvents() != before;
      lastWindowEdges_ = edges_;
      edges_ = 0;
      windowStart_ = now;
    }
    o.peer = tracker_.state();
    return o;
  }

  uint32_t lastWindowEdges() const { return lastWindowEdges_; }

  // Idade da presença de cada tarefa (para o `c3 estado` da bancada e o log). UINT32_MAX = nunca viu.
  uint32_t ageMs(uint8_t task, uint32_t now) const {
    if (task >= T_COUNT || !seen_[task]) return UINT32_MAX;
    return now - last_[task];
  }

 private:
  bool enabled_;
  bool muted_ = false;
  wdx::BeatGate<T_COUNT> gate_;
  wdx::StationBeat beat_;
  wdx::PeerTracker tracker_;
  bool haveLast_ = false;
  uint8_t last13_ = 0;
  uint32_t windowStart_ = 0;
  uint32_t edges_ = 0;
  uint32_t lastWindowEdges_ = 0;
  bool seen_[T_COUNT] = {};
  uint32_t last_[T_COUNT] = {};
};

// Aviso de sono (WDX-SLEEP-01): níveis do D4 em ordem, cada um por SLEEP_BURST_STEP_MS, e depois o D4 em
// 0 por SLEEP_BURST_TAIL_MS. O link só percorre esta lista (nada de lógica no código do ESP32).
inline uint8_t sleepNoticeLevel(uint8_t step) { return wdx::sleepBurstLevel(step); }
constexpr uint8_t SLEEP_NOTICE_STEPS = wdx::SLEEP_BURST_STEPS;

}  // namespace wdxst
