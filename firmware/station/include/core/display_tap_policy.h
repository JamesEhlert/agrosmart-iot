#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/display_tap_policy.h
 * REVISÃO: 2026-12-08 UTC (v5.30.4, FW-BTN-2 + FW-ACK-8)
 * PROPÓSITO: Regras puras (sem Arduino, testadas no PC) da proteção do botão do display.
 *
 *   O que se viu em 07/12 22:10Z: ~110 apertos em 100 s = ~110 registros de 432 B gravados na
 *   NVS, ~110 gravações no Firestore, vagas do outbox disputadas com a válvula e tráfego no
 *   barramento I2C (que o display divide com o relógio e o sensor). Um aperto ainda ficou sem
 *   registro ("vagas livres=3, mínimo=4", FW-ACK-8).
 *
 *   disptap::Limiter — quando um aperto TROCA o display:
 *     - intervalo mínimo entre trocas aceitas (400 ms): aperto antes disso é ignorado;
 *     - mais de N trocas numa janela (10 em 60 s): o botão entra em PAUSA (30 s). O display
 *       fica como está; os apertos da pausa são ignorados e contados. A ação local nunca é
 *       bloqueada para sempre: a pausa acaba sozinha e devolve a cota inteira.
 *
 *   disptap::Burst — UM registro na nuvem por rajada de apertos:
 *     - a rajada fecha 3 s depois do último aperto aceito (ou 30 s depois do primeiro);
 *     - leva o estado final, o nº de trocas, o nº de apertos ignorados e a duração;
 *     - há só UM registro pendente: se não houver vaga no outbox, ele ESPERA (não é mais
 *       descartado) e apertos novos são somados a ele (o primeiro horário é mantido).
 *
 *   Todos os tempos em ms de uptime (uint32 com estouro do millis tratado por subtração).
 *   Sem alocação dinâmica. Usado só pela task dos botões.
 * ===================================================================================
 */
#include <stdint.h>

namespace disptap {

static const unsigned WINDOW_CAP = 16;  // máximo de trocas por janela que a regra suporta

struct LimiterConfig {
  uint32_t minIntervalMs;  // 400: trocas aceitas mais próximas que isso são ignoradas
  unsigned windowMax;      // 10: trocas aceitas permitidas dentro da janela (1..WINDOW_CAP)
  uint32_t windowMs;       // 60000
  uint32_t pauseMs;        // 30000
};

enum Verdict : uint8_t {
  Accept = 0,          // troca o display
  IgnoreInterval = 1,  // cedo demais depois da última troca
  IgnorePaused = 2,    // botão em pausa
  PauseStarted = 3,    // este aperto passou do limite: pausa começa agora (aperto ignorado)
};

inline bool ignored(Verdict v) { return v != Accept; }

class Limiter {
 public:
  explicit Limiter(LimiterConfig c) : cfg_(c) {
    if (cfg_.windowMax < 1) cfg_.windowMax = 1;
    if (cfg_.windowMax > WINDOW_CAP) cfg_.windowMax = WINDOW_CAP;
  }

  // Chamar a cada volta da task (também sem aperto): tira da janela as trocas antigas e
  // encerra a pausa no prazo. Devolve true na volta em que a pausa acabou (para o log).
  bool tick(uint32_t nowMs) {
    prune(nowMs);
    if (paused_ && static_cast<uint32_t>(nowMs - pauseStartMs_) >= cfg_.pauseMs) {
      paused_ = false;
      n_ = 0;  // cota inteira de novo
      return true;
    }
    return false;
  }

  Verdict onPress(uint32_t nowMs) {
    tick(nowMs);
    if (paused_) return IgnorePaused;
    if (hasLast_ && static_cast<uint32_t>(nowMs - lastAcceptMs_) < cfg_.minIntervalMs) return IgnoreInterval;
    if (n_ >= cfg_.windowMax) {
      paused_ = true;
      pauseStartMs_ = nowMs;
      return PauseStarted;
    }
    acc_[n_++] = nowMs;
    lastAcceptMs_ = nowMs;
    hasLast_ = true;
    return Accept;
  }

  bool paused() const { return paused_; }
  unsigned inWindow() const { return n_; }
  // ms até a pausa acabar (0 fora da pausa).
  uint32_t pauseLeftMs(uint32_t nowMs) const {
    if (!paused_) return 0;
    uint32_t el = static_cast<uint32_t>(nowMs - pauseStartMs_);
    return el >= cfg_.pauseMs ? 0 : cfg_.pauseMs - el;
  }

 private:
  // Trocas em ordem de chegada: as mais velhas ficam no começo.
  void prune(uint32_t nowMs) {
    unsigned drop = 0;
    while (drop < n_ && static_cast<uint32_t>(nowMs - acc_[drop]) >= cfg_.windowMs) drop++;
    if (drop == 0) return;
    for (unsigned i = drop; i < n_; ++i) acc_[i - drop] = acc_[i];
    n_ -= drop;
  }

  LimiterConfig cfg_;
  uint32_t acc_[WINDOW_CAP] = {0};
  unsigned n_ = 0;
  bool hasLast_ = false;
  uint32_t lastAcceptMs_ = 0;
  bool paused_ = false;
  uint32_t pauseStartMs_ = 0;
};

struct BurstConfig {
  uint32_t quietMs;  // 3000: rajada fecha depois deste silêncio
  uint32_t maxMs;    // 30000: ou quando passar disto desde o primeiro aperto
};

inline uint16_t sat16(uint32_t v) { return v > 0xFFFFu ? 0xFFFFu : static_cast<uint16_t>(v); }

class Burst {
 public:
  // Troca aceita: abre a rajada (se fechada) e atualiza o estado final.
  void addToggle(uint32_t nowMs, bool on, int32_t durationS) {
    if (!open_) {
      open_ = true;
      firstMs_ = nowMs;
      toggles_ = 0;
      ignored_ = 0;
    }
    lastMs_ = nowMs;
    if (toggles_ < 0xFFFFu) toggles_++;
    finalOn_ = on;
    finalDurationS_ = durationS;
  }
  // Aperto ignorado: só conta se houver rajada aberta (senão vai só para a telemetria).
  void addIgnored() {
    if (open_ && ignored_ < 0xFFFFu) ignored_++;
  }
  bool open() const { return open_; }
  bool ready(uint32_t nowMs, const BurstConfig& c) const {
    if (!open_) return false;
    return static_cast<uint32_t>(nowMs - lastMs_) >= c.quietMs ||
           static_cast<uint32_t>(nowMs - firstMs_) >= c.maxMs;
  }
  void clear() { open_ = false; }

  bool finalOn() const { return finalOn_; }
  int32_t finalDurationS() const { return finalDurationS_; }
  uint16_t toggles() const { return toggles_; }
  uint16_t ignoredPresses() const { return ignored_; }
  // Do primeiro ao último aperto aceito, arredondado ao segundo.
  uint16_t spanS() const { return sat16((static_cast<uint32_t>(lastMs_ - firstMs_) + 500u) / 1000u); }
  // Segundos desde o último aperto aceito (para datar o registro pelo aperto, não pela gravação).
  uint32_t ageS(uint32_t nowMs) const { return static_cast<uint32_t>(nowMs - lastMs_) / 1000u; }

 private:
  bool open_ = false;
  uint32_t firstMs_ = 0, lastMs_ = 0;
  uint16_t toggles_ = 0, ignored_ = 0;
  bool finalOn_ = false;
  int32_t finalDurationS_ = 0;
};

// Horário (epoch) do último aperto: relógio de agora menos a idade. 0 = sem relógio válido.
inline uint32_t lastTapEpoch(uint32_t nowEpoch, bool epochValid, uint32_t ageS) {
  if (!epochValid || nowEpoch <= ageS) return 0;
  return nowEpoch - ageS;
}

}  // namespace disptap
