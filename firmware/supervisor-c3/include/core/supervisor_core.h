// =====================================================================================
// AgroSmart V5 — supervisor C3: máquina de estados (SUP-FW-01, WDX-SLEEP-01, SUP-BAT-01). C++17 puro.
// Sem Arduino: o main.cpp lê os pinos e o relógio, chama onEdge()/tick() e executa a ação devolvida.
// Testado no PC: supervisor-c3/test_host/ (TA-08).
//
// Estados:
//   Disarmed   ao ligar: só observa; arma depois de 3 trocas espaçadas no D4 (regra S5)
//   Armed      vigia: 5 min sem troca -> reset (com carência, série de 3 e teto de 3 por hora)
//   Holdoff    3 resets seguidos sem a estação voltar: espera 1 h e tenta de novo (1 por hora)
//   LowBatWait bateria < 3,45 V e estação calada: deu o ÚNICO reset de fim de bateria; espera 3 min
//              o aviso de sono ou a estação voltar; senão dorme
//   Sleep      o main.cpp coloca o C3 em sono profundo (planSleep diz como ele acorda)
//
// Regras de segurança garantidas aqui (testadas):
//   - nunca reseta sem ter visto a estação viva (Disarmed não reseta);
//   - no mínimo 8 min entre resets (3 min de carência + 5 min sem sinal) e nunca 4 em 60 min;
//   - ação de reset é sempre um pulso (o main.cpp solta o EN depois de 200 ms); nunca "segurar" o EN.
// =====================================================================================
#pragma once
#include <cstdint>

#include "core/battery_judge.h"
#include "protocolo/wdx_protocol.h"
#include "sup_config.h"

namespace sup {

using wdx::reached;

enum class Boot : uint8_t { PowerOn, WakeGpio, WakeTimer };
enum class Mode : uint8_t { Disarmed, Armed, Holdoff, LowBatWait, Sleep };
enum class Act : uint8_t { None, Reset, Sleep };
enum class SleepWhy : uint8_t { None, Notice, LowBattery, NoBeatAfterWake, TimerCheck };
enum class Ev : uint8_t {
  None,
  Armed,          // viu 3 trocas: passou a vigiar
  ArmedPowerBack, // acordou por tempo com a célula carregando: estação já vista viva, vigia de novo
  Reset,          // reset normal (5 min sem sinal)
  ResetLowBat,    // o único reset de fim de bateria
  Recovered,      // a estação voltou depois de um reset
  Holdoff,        // 3 resets seguidos sem volta (ou teto de 60 min): espera
  HoldoffEnd,     // fim da espera: 1 tentativa
  SleepNotice,    // recebeu a rajada "vou dormir"
  SleepEnter,     // vai dormir (motivo em sleepWhy())
};

// Sobrevive ao sono profundo (RTC_DATA_ATTR no main.cpp), não a desligar a energia.
struct Persist {
  uint32_t magic = 0;
  uint8_t seen_alive = 0;         // já viu a estação viva antes de dormir
  uint8_t lowbat_reset_done = 0;  // já deu o reset de fim de bateria nesta descarga
  uint8_t sleep_why = 0;
  uint8_t reserved = 0;
  uint32_t sleeps = 0;
  uint32_t resets_total = 0;
};
constexpr uint32_t PERSIST_MAGIC = 0x53555031u;  // "SUP1"

struct SleepPlan {
  bool wake_gpio_high = false;  // acordar quando o GPIO3 (D4) for a 1
  bool wake_timer = false;
  uint32_t timer_s = 0;
};

// Como dormir. Nunca dorme sem jeito de acordar. Se o D4 estiver em 1 (estação travada em 1), acordar
// pelo GPIO seria imediato e o C3 ficaria num laço: aí só pelo tempo.
inline SleepPlan planSleep(bool peer_level_high, const Battery& b) {
  SleepPlan p;
  p.wake_gpio_high = !peer_level_high;
  p.wake_timer = !(b.valid && b.critical);
  if (!p.wake_gpio_high && !p.wake_timer) p.wake_timer = true;
  p.timer_s = p.wake_timer ? supcfg::SLEEP_CHECK_S : 0;
  return p;
}

class Core {
 public:
  void begin(uint32_t now, Boot boot, Persist& persist, const Battery& b) {
    p_ = &persist;
    if (boot == Boot::PowerOn || p_->magic != PERSIST_MAGIC) {
      *p_ = Persist{};
      p_->magic = PERSIST_MAGIC;
    }
    boot_ = boot;
    mode_ = Mode::Disarmed;
    why_ = SleepWhy::None;
    clearRuntime();
    if (b.valid && b.recovered) p_->lowbat_reset_done = 0;
    if (boot == Boot::WakeGpio) {
      guard_on_ = true;
      guard_until_ = now + supcfg::WAKE_GUARD_MS;
    } else if (boot == Boot::WakeTimer) {
      // Acordou para medir. Célula carregando = a tomada voltou: se a estação já foi vista viva, vigia de
      // novo (ela pode ter travado no boot da volta da energia sem nunca trocar o D4). Senão volta a dormir.
      if (p_->seen_alive && b.valid && b.recovered) {
        mode_ = Mode::Armed;
        live_ref_ = now;
        push(Ev::ArmedPowerBack);
      } else {
        enterSleep(SleepWhy::TimerCheck);
      }
    }
  }

  // Uma troca de nível no GPIO3 (D4 da estação), com o instante em ms.
  void onEdge(uint32_t now) {
    if (mode_ == Mode::Sleep) return;
    if (has_edge_ && now - last_edge_ < wdx::EDGE_DEBOUNCE_MS) return;  // ruído
    // A troca causada pelo próprio reset (EN em 0 solta o D4 e o R2 o leva a 0) não é sinal de vida.
    if (quiet_on_ && !reached(now, quiet_until_)) return;
    quiet_on_ = false;
    has_edge_ = true;
    last_edge_ = now;
    if (notice_) {  // rajada reconhecida: só espera o fio parar
      notice_until_ = now + wdx::SLEEP_SETTLE_MS;
      return;
    }

    // Rajada "vou dormir": 5 trocas em até 1 s.
    burst_[burst_head_] = now;
    burst_head_ = static_cast<uint8_t>((burst_head_ + 1) % wdx::BURST_MIN_EDGES);
    if (burst_n_ < wdx::BURST_MIN_EDGES) ++burst_n_;
    if (burst_n_ >= wdx::BURST_MIN_EDGES) {
      const uint32_t oldest = burst_[burst_head_];  // a próxima a ser sobrescrita = a mais antiga
      if (now - oldest <= wdx::BURST_WINDOW_MS) {
        push(Ev::SleepNotice);
        notice_ = true;
        notice_until_ = now + wdx::SLEEP_SETTLE_MS;
        return;
      }
    }

    // Qualquer troca aceita é sinal de vida, mas nunca encurta a carência depois de um reset.
    if (mode_ == Mode::Armed && static_cast<int32_t>(now - live_ref_) > 0) live_ref_ = now;

    // Trocas espaçadas (>= 5 s): armar e "a estação voltou". Rajada e ruído rápido nunca contam.
    if (has_spaced_ && now - last_spaced_ < wdx::ARM_MIN_GAP_MS) return;
    has_spaced_ = true;
    last_spaced_ = now;
    switch (mode_) {
      case Mode::Disarmed:
        if (++arm_count_ >= supcfg::ARM_EDGES) {
          mode_ = Mode::Armed;
          live_ref_ = now;
          guard_on_ = false;
          p_->seen_alive = 1;
          push(Ev::Armed);
        }
        break;
      case Mode::Armed:
        if (series_ > 0 && ++recover_edges_ >= supcfg::RECOVER_EDGES) recover(now);
        break;
      case Mode::Holdoff:
      case Mode::LowBatWait:
        if (++recover_edges_ >= supcfg::RECOVER_EDGES) recover(now);
        break;
      case Mode::Sleep:
        break;
    }
  }

  // Chamado a cada volta do laço (e logo depois de cada troca). Devolve o que o main.cpp deve fazer.
  Act tick(uint32_t now, const Battery& b) {
    if (b.valid && b.recovered) p_->lowbat_reset_done = 0;
    if (notice_ && mode_ != Mode::Sleep) {
      if (!reached(now, notice_until_)) return Act::None;  // rajada ainda no fio
      notice_ = false;
      enterSleep(SleepWhy::Notice);
      return Act::Sleep;
    }
    switch (mode_) {
      case Mode::Sleep:
        return Act::Sleep;
      case Mode::Disarmed:
        if (guard_on_ && reached(now, guard_until_)) {
          enterSleep(SleepWhy::NoBeatAfterWake);
          return Act::Sleep;
        }
        return Act::None;
      case Mode::LowBatWait:
        if (reached(now, lowbat_until_)) {
          enterSleep(SleepWhy::LowBattery);
          return Act::Sleep;
        }
        return Act::None;
      case Mode::Holdoff:
        if (!reached(now, holdoff_until_)) return Act::None;
        // Fim da espera: 1 tentativa (a série fica a 1 do teto) e decide agora como Armed.
        mode_ = Mode::Armed;
        series_ = static_cast<uint8_t>(supcfg::MAX_SERIES - 1);
        live_ref_ = now - supcfg::TIMEOUT_MS;
        push(Ev::HoldoffEnd);
        return armedTimeout(now, b);
      case Mode::Armed:
        if (!reached(now, live_ref_ + supcfg::TIMEOUT_MS)) return Act::None;
        return armedTimeout(now, b);
    }
    return Act::None;
  }

  Mode mode() const { return mode_; }
  SleepWhy sleepWhy() const { return why_; }
  bool announcing(uint32_t now) const { return announce_on_ && !reached(now, announce_until_); }
  uint8_t series() const { return series_; }
  uint8_t resetsInWindow(uint32_t now) const {
    uint8_t n = 0;
    for (uint8_t i = 0; i < win_n_; ++i)
      if (now - win_[i] < supcfg::RESET_WINDOW_MS) ++n;
    return n;
  }
  const Persist& persist() const { return *p_; }

  // Fila de eventos para o log (o main.cpp esvazia a cada volta).
  Ev popEvent() {
    if (ev_n_ == 0) return Ev::None;
    const Ev e = ev_[ev_tail_];
    ev_tail_ = static_cast<uint8_t>((ev_tail_ + 1) % kEvCap);
    --ev_n_;
    return e;
  }

 private:
  static constexpr uint8_t kEvCap = 8;
  static constexpr uint32_t kResetQuietMs = 800;  // trocas até 1 s depois do início do pulso = efeito do reset

  void clearRuntime() {
    has_edge_ = has_spaced_ = false;
    last_edge_ = last_spaced_ = 0;
    burst_n_ = burst_head_ = 0;
    arm_count_ = 0;
    live_ref_ = 0;
    series_ = 0;
    recover_edges_ = 0;
    win_n_ = 0;
    guard_on_ = false;
    announce_on_ = false;
    notice_ = false;
    quiet_on_ = false;
    ev_n_ = ev_tail_ = 0;
  }

  void push(Ev e) {
    if (ev_n_ >= kEvCap) return;  // log perdido não muda a decisão
    ev_[(ev_tail_ + ev_n_) % kEvCap] = e;
    ++ev_n_;
  }

  bool windowAllows(uint32_t now) const { return resetsInWindow(now) < supcfg::MAX_RESETS_PER_WINDOW; }

  void recordReset(uint32_t now) {
    // Guarda só os 3 mais recentes (o teto é 3): substitui o mais antigo.
    if (win_n_ < supcfg::MAX_RESETS_PER_WINDOW) {
      win_[win_n_++] = now;
    } else {
      uint8_t oldest = 0;
      for (uint8_t i = 1; i < win_n_; ++i)
        if (static_cast<int32_t>(win_[i] - win_[oldest]) < 0) oldest = i;
      win_[oldest] = now;
    }
    announce_on_ = true;
    announce_until_ = now + wdx::C3_ANNOUNCE_MS;
    quiet_on_ = true;
    quiet_until_ = now + supcfg::RESET_PULSE_MS + kResetQuietMs;
    recover_edges_ = 0;
    ++p_->resets_total;
  }

  Act armedTimeout(uint32_t now, const Battery& b) {
    if (b.valid && b.low) {
      // Fim da bateria e estação calada: UM reset para ela acordar e dormir do jeito certo; depois dorme.
      if (!p_->lowbat_reset_done && windowAllows(now)) {
        p_->lowbat_reset_done = 1;
        recordReset(now);
        mode_ = Mode::LowBatWait;
        lowbat_until_ = now + supcfg::GRACE_MS;
        push(Ev::ResetLowBat);
        return Act::Reset;
      }
      enterSleep(SleepWhy::LowBattery);
      return Act::Sleep;
    }
    if (series_ >= supcfg::MAX_SERIES || !windowAllows(now)) {
      mode_ = Mode::Holdoff;
      holdoff_until_ = now + supcfg::HOLDOFF_MS;
      recover_edges_ = 0;
      push(Ev::Holdoff);
      return Act::None;
    }
    ++series_;
    recordReset(now);
    live_ref_ = now + supcfg::GRACE_MS;  // próximo prazo: 3 min de carência + 5 min sem sinal
    push(Ev::Reset);
    return Act::Reset;
  }

  void recover(uint32_t now) {
    series_ = 0;
    recover_edges_ = 0;
    mode_ = Mode::Armed;
    live_ref_ = now;
    push(Ev::Recovered);
  }

  void enterSleep(SleepWhy why) {
    mode_ = Mode::Sleep;
    why_ = why;
    p_->sleep_why = static_cast<uint8_t>(why);
    ++p_->sleeps;
    push(Ev::SleepEnter);
  }

  Persist* p_ = nullptr;
  Boot boot_ = Boot::PowerOn;
  Mode mode_ = Mode::Disarmed;
  SleepWhy why_ = SleepWhy::None;

  bool has_edge_ = false, has_spaced_ = false;
  uint32_t last_edge_ = 0, last_spaced_ = 0;
  uint32_t burst_[wdx::BURST_MIN_EDGES] = {};
  uint8_t burst_n_ = 0, burst_head_ = 0;

  uint8_t arm_count_ = 0;
  uint32_t live_ref_ = 0;
  uint8_t series_ = 0;
  uint8_t recover_edges_ = 0;
  uint32_t win_[supcfg::MAX_RESETS_PER_WINDOW] = {};
  uint8_t win_n_ = 0;
  uint32_t holdoff_until_ = 0;
  uint32_t lowbat_until_ = 0;
  bool guard_on_ = false;
  uint32_t guard_until_ = 0;
  bool announce_on_ = false;
  uint32_t announce_until_ = 0;
  bool notice_ = false;
  uint32_t notice_until_ = 0;
  bool quiet_on_ = false;
  uint32_t quiet_until_ = 0;

  Ev ev_[kEvCap] = {};
  uint8_t ev_n_ = 0, ev_tail_ = 0;
};

inline const char* evName(Ev e) {
  switch (e) {
    case Ev::None: return "none";
    case Ev::Armed: return "armed";
    case Ev::ArmedPowerBack: return "armed_power_back";
    case Ev::Reset: return "reset";
    case Ev::ResetLowBat: return "reset_lowbat";
    case Ev::Recovered: return "recovered";
    case Ev::Holdoff: return "holdoff";
    case Ev::HoldoffEnd: return "holdoff_end";
    case Ev::SleepNotice: return "sleep_notice";
    case Ev::SleepEnter: return "sleep";
  }
  return "?";
}

inline const char* sleepWhyName(SleepWhy w) {
  switch (w) {
    case SleepWhy::None: return "none";
    case SleepWhy::Notice: return "notice";
    case SleepWhy::LowBattery: return "low_battery";
    case SleepWhy::NoBeatAfterWake: return "no_beat_after_wake";
    case SleepWhy::TimerCheck: return "timer_check";
  }
  return "?";
}

}  // namespace sup
