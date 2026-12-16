// =====================================================================================
// AgroSmart V5 — protocolo de vigia mútua entre a estação (ESP32) e o supervisor (ESP32-C3)
// Versão do protocolo: 1 (sup 1.0.0, 14/12/2026). IDs: SUP-FW-01, FW-WDX-01, WDX-SLEEP-01.
//
// Este cabeçalho é a ÚNICA fonte das regras do fio. Ele é usado pelos dois lados:
//   - supervisor C3 (supervisor-c3/src/main.cpp): BeatPacer e as constantes do D4;
//   - estação (FW-WDX-01, futuro): StationBeat, BeatGate, sleepBurstLevel, PeerTracker.
// Só C++17 puro (sem Arduino), testado no PC em supervisor-c3/test_host/.
//
// Fios (docs/hardware/supervisor-externo-c3.md § 4):
//   D4  da estação -> GPIO3 do C3   "estou viva"  (estação fala, C3 escuta)
//   D13 da estação <- GPIO1 do C3   "estou vivo"  (C3 fala, estação escuta)
//   EN  da estação <- GPIO10 do C3  reset (dreno aberto; nada trafega por aqui além do reset)
//
// Padrões no D4 (estação -> C3):
//   troca de nível a cada 10 s ............ viva (só se todas as tarefas críticas deram presença)
//   rajada: 7 passos de 100 ms, termina em 0 "vou dormir de propósito" (sono por bateria baixa)
//   parado ................................ travada (o C3 reinicia depois de 5 min)
// Padrões no D13 (C3 -> estação), contados em janelas de 60 s:
//   0 trocas = ausente · 3 a 9 = ok (10 s) · 20 ou mais = "reiniciei você" (2 s por 15 min)
//   · o resto = irregular
// =====================================================================================
#pragma once
#include <cstddef>
#include <cstdint>

namespace wdx {

constexpr uint32_t PROTOCOL_VERSION = 1;

// Comparação de tempo segura na volta do contador de 32 bits (millis() volta a 0 em ~49,7 dias).
inline bool reached(uint32_t now, uint32_t deadline) {
  return static_cast<int32_t>(now - deadline) >= 0;
}

// ---------------------------------------------------------------- estação -> C3 (D4)
constexpr uint32_t STATION_BEAT_MS = 10000;              // troca do D4 a cada 10 s
constexpr uint32_t STATION_CHECKIN_MAX_AGE_MS = 150000;  // > 120 s do TWDT: o vigia interno age antes

// Aviso de sono (WDX-SLEEP-01): 0,1,0,1,0,1,0 com 100 ms cada (700 ms). Começando em 0 dá 6 trocas;
// começando em 1, a 1ª passagem para 0 já conta e dá 7. Termina SEMPRE em 0: o C3 dorme acordando com
// o GPIO3 em 1, e um fio parado em 1 o acordaria na hora.
constexpr uint8_t SLEEP_BURST_STEPS = 7;
constexpr uint32_t SLEEP_BURST_STEP_MS = 100;
constexpr uint32_t SLEEP_BURST_TAIL_MS = 200;  // depois da rajada: D4 em 0 por 200 ms, depois solta e dorme

inline uint8_t sleepBurstLevel(uint8_t step) {
  if (step >= SLEEP_BURST_STEPS) return 0;
  return static_cast<uint8_t>(step & 1u);  // 0,1,0,1,0,1,0
}

// Como o C3 reconhece a rajada: 5 trocas aceitas em até 1 s. O sinal normal troca a cada 10 s, então
// 5 trocas em 1 s não acontecem por acaso. Trocas a menos de 30 ms da anterior são ruído e são ignoradas.
constexpr uint8_t BURST_MIN_EDGES = 5;
constexpr uint32_t BURST_WINDOW_MS = 1000;
constexpr uint32_t EDGE_DEBOUNCE_MS = 30;
// Depois de reconhecer a rajada o C3 espera o fio ficar parado por 500 ms antes de dormir: se dormisse no
// meio dela, a próxima subida do D4 o acordaria na hora.
constexpr uint32_t SLEEP_SETTLE_MS = 500;
// Só trocas a pelo menos 5 s da anterior contam para ARMAR ou para "a estação voltou": rajada e ruído
// rápido nunca armam o C3.
constexpr uint32_t ARM_MIN_GAP_MS = 5000;

// Portão do sinal de vida (lado da estação): troca o D4 só se TODAS as tarefas registradas deram
// presença nos últimos 150 s. O timer sozinho não basta: o que manda é a saúde das tarefas.
template <size_t N>
class BeatGate {
 public:
  void checkIn(size_t id, uint32_t now) {
    if (id >= N) return;
    last_[id] = now;
    seen_[id] = true;
  }
  bool healthy(uint32_t now) const {
    for (size_t i = 0; i < N; ++i) {
      if (!seen_[i]) return false;
      if (now - last_[i] > STATION_CHECKIN_MAX_AGE_MS) return false;
    }
    return true;
  }

 private:
  uint32_t last_[N] = {};
  bool seen_[N] = {};
};

// Relógio do sinal de vida da estação: a cada 10 s diz se o D4 deve trocar. enabled=false (WDX_ENABLED=0)
// deixa o D4 parado em 0: o C3 nunca arma.
class StationBeat {
 public:
  // Devolve true quando o nível do D4 deve trocar agora; level() dá o nível novo.
  bool tick(uint32_t now, bool enabled, bool tasksHealthy) {
    if (!started_) {
      started_ = true;
      next_ = now + STATION_BEAT_MS;
      return false;
    }
    if (!reached(now, next_)) return false;
    next_ = now + STATION_BEAT_MS;
    if (!enabled) {
      level_ = 0;
      return false;
    }
    if (!tasksHealthy) return false;  // tarefa sumida: o fio para e o C3 conta os 5 min
    level_ ^= 1u;
    return true;
  }
  uint8_t level() const { return level_; }

 private:
  bool started_ = false;
  uint32_t next_ = 0;
  uint8_t level_ = 0;
};

// ---------------------------------------------------------------- C3 -> estação (D13)
constexpr uint32_t C3_BEAT_MS = 10000;          // normal: troca a cada 10 s (6 por minuto)
constexpr uint32_t C3_BEAT_ANNOUNCE_MS = 2000;  // depois de reiniciar a estação: a cada 2 s (30 por minuto)
constexpr uint32_t C3_ANNOUNCE_MS = 900000;     // por 15 min

class BeatPacer {
 public:
  bool due(uint32_t now, bool announcing) {
    const uint32_t period = announcing ? C3_BEAT_ANNOUNCE_MS : C3_BEAT_MS;
    if (!started_) {
      started_ = true;
      last_ = now;
      return false;
    }
    if (now - last_ >= period) {
      last_ = now;
      return true;
    }
    return false;
  }

 private:
  bool started_ = false;
  uint32_t last_ = 0;
};

// Classificação do D13 na estação, por janela de 60 s.
constexpr uint32_t PEER_WINDOW_MS = 60000;
constexpr uint32_t PEER_OK_MIN = 3;
constexpr uint32_t PEER_OK_MAX = 9;
constexpr uint32_t PEER_RESET_MIN = 20;

enum class Peer : uint8_t { Off, Absent, Ok, Irregular, Reset };

inline Peer classifyPeerWindow(uint32_t edges) {
  if (edges == 0) return Peer::Absent;
  if (edges >= PEER_OK_MIN && edges <= PEER_OK_MAX) return Peer::Ok;
  if (edges >= PEER_RESET_MIN) return Peer::Reset;
  return Peer::Irregular;
}

// Texto de sys.wdx na telemetria (chave curta, FW-JSON-1).
inline const char* peerName(Peer p) {
  switch (p) {
    case Peer::Off: return "off";
    case Peer::Absent: return "absent";
    case Peer::Ok: return "ok";
    case Peer::Irregular: return "irregular";
    case Peer::Reset: return "reset";
  }
  return "irregular";
}

// Estado do supervisor visto pela estação, com suavização: "ausente" e "irregular" só depois de 2 janelas
// seguidas (a janela em que o anúncio de 15 min termina mistura 2 s e 10 s e daria um "irregular" falso;
// o C3 reiniciando sozinho leva ~1 s e não deve virar "ausente"). "ok" e "reset" valem na hora.
// resetEvents() soma cada entrada em "reset" (vai para sys.wdx_n, gravado na NVS 1x por anúncio).
class PeerTracker {
 public:
  explicit PeerTracker(bool enabled = true) : state_(enabled ? Peer::Absent : Peer::Off), enabled_(enabled) {}

  Peer onWindow(uint32_t edges) {
    if (!enabled_) return state_ = Peer::Off;
    const Peer w = classifyPeerWindow(edges);
    if (w == Peer::Ok) {
      pending_ = Peer::Off;
      state_ = Peer::Ok;
    } else if (w == Peer::Reset) {
      pending_ = Peer::Off;
      if (state_ != Peer::Reset) ++resetEvents_;
      state_ = Peer::Reset;
    } else if (first_) {
      state_ = w;  // 1ª janela depois do boot: sem histórico para suavizar
    } else if (pending_ == w) {
      state_ = w;
    } else {
      pending_ = w;  // espera a 2ª janela igual
    }
    first_ = false;
    return state_;
  }
  Peer state() const { return state_; }
  uint32_t resetEvents() const { return resetEvents_; }

 private:
  Peer state_;
  Peer pending_ = Peer::Off;
  bool enabled_;
  bool first_ = true;
  uint32_t resetEvents_ = 0;
};

}  // namespace wdx
