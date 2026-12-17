// =====================================================================================
// AgroSmart V5 - v5.35.0 (FW-WDX-01): lado da estação do supervisor C3, testado no PC contra o C3 de verdade.
//
// A estação é a classe REAL do firmware (core/wdx_station.h) e o C3 é a máquina de estados REAL do supervisor
// (supervisor-c3/include/core/supervisor_core.h). Os dois trocam níveis no D4 e no D13 num relógio simulado
// (passo de 50 ms; a estação amostra o D13 a cada 250 ms, como o esp_timer). Cada cenário é um modo do build de
// bancada (core/bench_cli.h): mudo, mudo N boots, tarefa presa, trava com o D4 em 1, trava com o watchdog
// interno ligado e aviso de sono. Também: o padrão do D13 visto pela estação (ok / reset / absent).
//
// Compilar (de firmware/): g++ -std=c++17 -Wall -Wextra -Werror -Iinclude -I../supervisor-c3/include
//   -I../supervisor-c3/include/protocolo test_host/wdx_station_host_test.cpp -o t && ./t
// =====================================================================================
#include <cstdio>
#include <cstring>

#include "core/bench_cli.h"
#include "core/wdx_station.h"
#include "core/battery_judge.h"
#include "core/supervisor_core.h"

static int g_fail = 0, g_pass = 0;
#define CHECK(c)                                                 \
  do {                                                           \
    if (c) {                                                     \
      ++g_pass;                                                  \
    } else {                                                     \
      ++g_fail;                                                  \
      std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); \
    }                                                            \
  } while (0)

using wdx::Peer;
static constexpr uint32_t S = 1000;
static constexpr uint32_t MIN = 60 * S;
static constexpr uint32_t BOOT_MS = 40 * S;  // boot + Wi-Fi + TLS até as 5 tarefas rodarem

struct Bench {
  enum class St { Alive, Booting, Frozen, Asleep };
  // ---- C3 (código real do supervisor)
  sup::Persist persist;
  sup::Core c3;
  wdx::BeatPacer pacer;
  sup::Battery bat;
  sup::SleepPlan plan;
  bool c3Asleep = false;
  uint32_t c3SleepAt = 0;
  uint8_t d13 = 0;

  // ---- estação (código real do firmware)
  bool enabled = true;
  wdxst::Station* st = nullptr;
  St state = St::Booting;
  uint32_t bootUntil = 0;
  uint32_t nextTick = 0;
  uint8_t d4 = 0;
  bool stallSensors = false;    // c3 tarefa
  uint8_t muteBootsStored = 0;  // NVS bench_mute (c3 mudo N)
  bool muteNow = false;         // c3 mudo
  // "vigia interno": se a estação travar com ele ligado, reinicia sozinha depois de internalWdtMs
  bool internalWdt = false;
  uint32_t internalWdtMs = 0;
  uint32_t frozenAt = 0;
  uint32_t wakeAt = 0;

  uint32_t now = 0;
  int resets = 0;         // resets dados pelo C3
  int selfResets = 0;     // reinícios do próprio ESP32 (vigia interno)
  uint32_t resetAt[16] = {};
  uint32_t lastD4EdgeAt = 0;
  uint32_t d4Edges = 0;
  uint32_t stationResetEvents = 0;  // anúncios de reset que a estação contou (sys.wdx_n), somados entre boots

  explicit Bench(bool en = true) : enabled(en) {}
  ~Bench() { delete st; }

  void boot() {
    delete st;
    st = new wdxst::Station(enabled);
    state = St::Booting;
    bootUntil = now + BOOT_MS;
    nextTick = now;
    muteNow = false;
    stallSensors = false;
    if (benchcli::bootIsMute(muteBootsStored)) {
      muteNow = true;
      muteBootsStored = benchcli::nextMuteBoots(muteBootsStored);
    } else {
      muteBootsStored = 0;
    }
  }

  void start() {
    c3.begin(now, sup::Boot::PowerOn, persist, bat);
    boot();
  }

  void setD4(uint8_t v) {
    if (v == d4) return;
    d4 = v;
    lastD4EdgeAt = now;
    ++d4Edges;
    if (!c3Asleep) c3.onEdge(now);
  }

  // EN em 0 (pelo C3) ou reinício interno: pinos soltos, o 47 kΩ do C3 leva o D4 a 0.
  void stationRestart(bool byC3) {
    if (byC3) {
      ++resets;
      if (resets <= 16) resetAt[resets - 1] = now;
    } else {
      ++selfResets;
    }
    stationResetEvents += st ? st->resetEvents() : 0;
    if (d4 != 0) {
      d4 = 0;
      if (!c3Asleep) c3.onEdge(now);
    }
    internalWdt = false;
    boot();
  }

  void freeze(bool withInternalWdt, uint32_t wdtMs = 300) {
    state = St::Frozen;
    frozenAt = now;
    internalWdt = withInternalWdt;
    internalWdtMs = wdtMs;
  }

  // c3 dorme: rajada (níveis do próprio firmware), D4 em 0 por 200 ms, solta e dorme 3 min.
  void sleepNotice(uint32_t sleepMs) {
    for (uint8_t i = 0; i < wdxst::SLEEP_NOTICE_STEPS; ++i) {
      setD4(wdxst::sleepNoticeLevel(i));
      advance(wdx::SLEEP_BURST_STEP_MS);
    }
    setD4(0);
    advance(wdx::SLEEP_BURST_TAIL_MS);
    state = St::Asleep;
    wakeAt = now + sleepMs;
  }

  void step() {
    // ---- estação
    if (state == St::Booting && wdx::reached(now, bootUntil)) state = St::Alive;
    if (state == St::Frozen && internalWdt && now - frozenAt >= internalWdtMs) stationRestart(false);
    if (state == St::Asleep && wdx::reached(now, wakeAt)) {
      stationResetEvents += st->resetEvents();
      boot();  // acorda do sono profundo = boot novo
    }
    if (state == St::Alive && wdx::reached(now, nextTick)) {
      nextTick = now + wdxst::TICK_MS;
      for (uint8_t t = 0; t < wdxst::T_COUNT; ++t) {
        if (t == wdxst::T_SENSORS && stallSensors) continue;
        st->checkIn(t, now);
      }
      st->setMuted(muteNow);
      const wdxst::TickOut o = st->tick(now, d13);
      if (o.d4Changed) setD4(o.d4Level);
    }
    // ---- C3
    if (c3Asleep) {
      if (plan.wake_gpio_high && d4 == 1) {
        c3Asleep = false;
        pacer = wdx::BeatPacer{};
        c3.begin(now, sup::Boot::WakeGpio, persist, bat);
      } else if (plan.wake_timer && now - c3SleepAt >= plan.timer_s * S) {
        c3Asleep = false;
        pacer = wdx::BeatPacer{};
        c3.begin(now, sup::Boot::WakeTimer, persist, bat);
      }
    }
    if (!c3Asleep) {
      const sup::Act a = c3.tick(now, bat);
      if (a == sup::Act::Reset) {
        stationRestart(true);
      } else if (a == sup::Act::Sleep) {
        plan = sup::planSleep(d4 == 1, bat);
        c3Asleep = true;
        c3SleepAt = now;
        d13 = 0;
      }
      if (!c3Asleep && pacer.due(now, c3.announcing(now))) d13 ^= 1;
    }
  }

  void advance(uint32_t ms) {
    const uint32_t end = now + ms;
    while (static_cast<int32_t>(end - now) > 0) {
      step();
      now += 50;
    }
  }

  int resetsIn60Min() const {
    int worst = 0;
    for (int i = 0; i < resets && i < 16; ++i) {
      int n = 0;
      for (int j = i; j < resets && j < 16; ++j)
        if (resetAt[j] - resetAt[i] < 60 * MIN) ++n;
      if (n > worst) worst = n;
    }
    return worst;
  }
};

// Funcionamento normal: D4 troca a cada 10 s, C3 arma, ninguém reinicia, estação vê o C3 "ok".
static void testNormal() {
  Bench b;
  b.start();
  b.advance(2 * 3600 * S);
  CHECK(b.resets == 0);
  CHECK(b.c3.mode() == sup::Mode::Armed);
  CHECK(b.d4Edges >= 710 && b.d4Edges <= 720);  // ~2 h / 10 s, menos os 40 s do boot
  CHECK(b.st->peer() == Peer::Ok);
  CHECK(b.st->lastWindowEdges() >= 5 && b.st->lastWindowEdges() <= 7);
  CHECK(b.st->resetEvents() == 0);
}

// WDX_ENABLED=0: D4 parado em 0, o C3 nunca arma, sys.wdx = off.
static void testDesligado() {
  Bench b(false);
  b.start();
  b.advance(60 * MIN);
  CHECK(b.d4Edges == 0);
  CHECK(b.resets == 0);
  CHECK(b.c3.mode() == sup::Mode::Disarmed);
  CHECK(b.st->peer() == Peer::Off);
  CHECK(std::strcmp(wdx::peerName(b.st->peer()), "off") == 0);
}

// Antes das 5 tarefas darem presença o D4 não troca (o boot nunca arma o C3 com tarefa faltando).
static void testSoComTodasAsTarefas() {
  wdxst::Station s(true);
  uint32_t t = 0, edges = 0;
  for (; t < 5 * MIN; t += wdxst::TICK_MS) {
    for (uint8_t k = 0; k < wdxst::T_COUNT; ++k)
      if (k != wdxst::T_NET) s.checkIn(k, t);  // a tarefa Net nunca começou
    if (s.tick(t, 0).d4Changed) ++edges;
  }
  CHECK(edges == 0);
  s.checkIn(wdxst::T_NET, t);
  for (uint32_t end = t + 30 * S; t < end; t += wdxst::TICK_MS) {
    for (uint8_t k = 0; k < wdxst::T_COUNT; ++k) s.checkIn(k, t);
    if (s.tick(t, 0).d4Changed) ++edges;
  }
  CHECK(edges >= 2 && edges <= 3);
  CHECK(s.ageMs(wdxst::T_VALVE, t) < S);
  wdxst::Station n(true);
  CHECK(n.ageMs(wdxst::T_NET, 0) == UINT32_MAX);
}

// c3 mudo: o C3 reinicia ~300 s depois da ÚLTIMA troca; a estação volta e vê o anúncio 1 vez (sys.wdx_n +1).
static void testMudo() {
  Bench b;
  b.start();
  b.advance(10 * MIN);
  CHECK(b.c3.mode() == sup::Mode::Armed);
  b.muteNow = true;
  const uint32_t mutedAt = b.now;
  const uint32_t lastEdge = b.lastD4EdgeAt;
  b.advance(6 * MIN);
  CHECK(b.resets == 1);
  CHECK(b.resetAt[0] - lastEdge >= supcfg::TIMEOUT_MS && b.resetAt[0] - lastEdge <= supcfg::TIMEOUT_MS + 2 * S);
  CHECK(b.resetAt[0] - mutedAt <= supcfg::TIMEOUT_MS + S);
  // depois do reset: o boot novo não está mudo; o C3 anuncia por 15 min, a estação vê "reset" e soma 1
  b.advance(3 * MIN);
  CHECK(b.st->peer() == Peer::Reset);
  CHECK(b.st->resetEvents() == 1);
  b.advance(15 * MIN);
  CHECK(b.st->peer() == Peer::Ok);
  CHECK(b.st->resetEvents() == 1);  // nunca 2 pelo mesmo anúncio
  b.advance(60 * MIN);
  CHECK(b.resets == 1);
}

// c3 mudo 3: este boot + 3 boots mudos = estação "morta" por 4 boots. Série de 3, espera 1 h, 1 tentativa;
// nunca 4 resets em 60 min; no 5º boot a estação volta ao normal e o C3 para de reiniciar.
static void testMudoBoots() {
  Bench b;
  b.start();
  b.advance(10 * MIN);
  b.muteBootsStored = 3;
  b.muteNow = true;
  b.advance(3 * 3600 * S);
  CHECK(b.resets == 4);
  CHECK(b.resetsIn60Min() <= 3);
  for (int i = 1; i < 3; ++i) CHECK(b.resetAt[i] - b.resetAt[i - 1] >= supcfg::GRACE_MS + supcfg::TIMEOUT_MS);
  CHECK(b.resetAt[3] - b.resetAt[2] >= supcfg::HOLDOFF_MS);
  CHECK(b.muteBootsStored == 0);
  CHECK(!b.muteNow);
  CHECK(b.st->peer() == Peer::Ok);
}

// c3 tarefa: a Sensors some do sinal de vida (sem o vigia interno perceber). D4 para em até 150 s + 10 s;
// o C3 reinicia 300 s depois da última troca.
static void testTarefaPresa() {
  Bench b;
  b.start();
  b.advance(10 * MIN);
  const uint32_t stallAt = b.now;
  b.stallSensors = true;
  b.advance(4 * MIN);
  CHECK(b.resets == 0);
  CHECK(b.lastD4EdgeAt - stallAt <= wdx::STATION_CHECKIN_MAX_AGE_MS + wdx::STATION_BEAT_MS);
  CHECK(b.lastD4EdgeAt - stallAt >= wdx::STATION_CHECKIN_MAX_AGE_MS - wdx::STATION_BEAT_MS);
  b.advance(5 * MIN);
  CHECK(b.resets == 1);
  CHECK(b.resetAt[0] - b.lastD4EdgeAt >= supcfg::TIMEOUT_MS);
}

// c3 trava1: os 2 núcleos parados com o D4 em 1 e sem vigia interno. 1º reset 300 s depois da última troca;
// a queda do D4 no reset não conta como vida (estação que volta a travar só leva o 2º reset >= 8 min depois).
static void testTravaEmUm() {
  Bench b;
  b.start();
  b.advance(10 * MIN);
  while (b.d4 != 1) b.advance(50);
  const uint32_t lastEdge = b.lastD4EdgeAt;
  b.freeze(false);
  b.advance(6 * MIN);
  CHECK(b.resets == 1);
  CHECK(b.resetAt[0] - lastEdge >= supcfg::TIMEOUT_MS && b.resetAt[0] - lastEdge <= supcfg::TIMEOUT_MS + 2 * S);
  b.advance(30 * MIN);
  CHECK(b.resets == 1);  // depois do reset a estação voltou (a trava é de 1 vez)
  CHECK(b.st->peer() == Peer::Ok || b.st->peer() == Peer::Reset);
}

// c3 trava wdt: trava COM o vigia interno: o ESP32 se reinicia em 0,3 s e o C3 não faz nada.
// Também o TWDT de 120 s numa tarefa travada de verdade: 120 s + boot de 40 s < 300 s do C3.
static void testVigiaInternoPrimeiro() {
  Bench b;
  b.start();
  b.advance(10 * MIN);
  b.freeze(true, 300);
  b.advance(10 * MIN);
  CHECK(b.selfResets == 1);
  CHECK(b.resets == 0);
  b.freeze(true, 120 * S);
  b.advance(30 * MIN);
  CHECK(b.selfResets == 2);
  CHECK(b.resets == 0);
  CHECK(b.st->peer() == Peer::Ok);
}

// c3 dorme: rajada do firmware -> o C3 dorme sem reiniciar; a estação acorda 3 min depois, o C3 acorda pelo D4
// e volta a vigiar (arma de novo depois de 3 trocas espaçadas).
static void testAvisoDeSono() {
  Bench b;
  b.start();
  b.advance(10 * MIN);
  CHECK(b.c3.mode() == sup::Mode::Armed);
  b.sleepNotice(benchcli::SLEEP_TEST_S * S);
  b.advance(wdx::SLEEP_SETTLE_MS + S);
  CHECK(b.c3Asleep);
  b.advance(benchcli::SLEEP_TEST_S * S + 2 * MIN);
  CHECK(b.resets == 0);
  CHECK(!b.c3Asleep);
  b.advance(10 * MIN);
  CHECK(b.c3.mode() == sup::Mode::Armed);
  CHECK(b.resets == 0);
}

// D13 visto pela estação: 0 trocas = absent (2 janelas), 6 = ok, 30 = reset (1 evento), 1-2 = irregular (2 janelas).
static void testD13() {
  wdxst::Station s(true);
  uint32_t t = 0, evs = 0;  // evs = quantas vezes o tick mandou somar no sys.wdx_n (o que a NVS grava)
  auto run = [&](uint32_t periodMs, uint32_t durMs) {
    uint8_t lvl = 0;
    uint32_t nextFlip = t + periodMs;
    for (uint32_t end = t + durMs; t < end; t += wdxst::TICK_MS) {
      if (periodMs && t >= nextFlip) {
        lvl ^= 1;
        nextFlip += periodMs;
      }
      if (s.tick(t, lvl).resetEvent) ++evs;
    }
  };
  run(0, 61 * S);
  CHECK(s.peer() == Peer::Absent);  // 1ª janela sem histórico
  run(10 * S, 2 * MIN);
  CHECK(s.peer() == Peer::Ok);
  run(2 * S, 2 * MIN);
  CHECK(s.peer() == Peer::Reset);
  CHECK(s.resetEvents() == 1);
  run(2 * S, 3 * MIN);
  CHECK(s.resetEvents() == 1);
  CHECK(evs == 1);  // 15 min de anúncio = 1 só no wdx_n
  run(10 * S, 2 * MIN);
  CHECK(s.peer() == Peer::Ok);
  run(0, 61 * S);
  CHECK(s.peer() == Peer::Ok);  // no máximo 1 janela vazia: ainda não é "absent"
  run(0, 2 * MIN);
  CHECK(s.peer() == Peer::Absent);
  run(40 * S, 3 * MIN);
  CHECK(s.peer() == Peer::Irregular);
}

// Comandos do monitor serial do build de bancada (core/bench_cli.h).
static void testComandos() {
  using benchcli::Cmd;
  using benchcli::parse;
  CHECK(parse("c3 ajuda").cmd == Cmd::Help);
  CHECK(parse("c3 estado").cmd == Cmd::Status);
  CHECK(parse("c3 mudo").cmd == Cmd::Mute);
  CHECK(parse("c3 mudo 3").cmd == Cmd::MuteBoots && parse("c3 mudo 3").arg == 3);
  CHECK(parse("c3 mudo 8").cmd == Cmd::MuteBoots);
  CHECK(parse("c3 mudo 0").cmd == Cmd::Unknown);
  CHECK(parse("c3 mudo 9").cmd == Cmd::Unknown);
  CHECK(parse("c3 mudo 10").cmd == Cmd::Unknown);
  CHECK(parse("c3 mudo x").cmd == Cmd::Unknown);
  CHECK(parse("c3 volta").cmd == Cmd::Resume);
  CHECK(parse("c3 tarefa").cmd == Cmd::TaskStall);
  CHECK(parse("c3 trava").cmd == Cmd::Freeze);
  CHECK(parse("c3 trava1").cmd == Cmd::FreezeHigh);
  CHECK(parse("c3 trava wdt").cmd == Cmd::FreezeWdt);
  CHECK(parse("c3 dorme").cmd == Cmd::Sleep);
  // nada de "quase igual"
  CHECK(parse("C3 TRAVA").cmd == Cmd::Unknown);
  CHECK(parse("c3  trava").cmd == Cmd::Unknown);
  CHECK(parse(" c3 trava").cmd == Cmd::Unknown);
  CHECK(parse("c3 trava ").cmd == Cmd::Unknown);
  CHECK(parse("c3 travar").cmd == Cmd::Unknown);
  CHECK(parse("").cmd == Cmd::Unknown);
  CHECK(parse(nullptr).cmd == Cmd::Unknown);
  CHECK(parse("c3 trava wdt xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx").cmd == Cmd::Unknown);
  // travas
  CHECK(!benchcli::needsConfirm(Cmd::Help) && !benchcli::needsConfirm(Cmd::Status) && !benchcli::needsConfirm(Cmd::Resume));
  const Cmd perigosos[] = {Cmd::Mute, Cmd::MuteBoots, Cmd::TaskStall, Cmd::Freeze, Cmd::FreezeHigh, Cmd::FreezeWdt, Cmd::Sleep};
  for (Cmd c : perigosos) {
    CHECK(benchcli::needsConfirm(c));
    CHECK(!benchcli::mayRun(c, false, false));
    CHECK(benchcli::mayRun(c, true, false));
  }
  const Cmd param[] = {Cmd::Freeze, Cmd::FreezeHigh, Cmd::FreezeWdt, Cmd::Sleep};
  for (Cmd c : param) {
    CHECK(benchcli::needsValveClosed(c));
    CHECK(!benchcli::mayRun(c, true, true));  // válvula aberta: nunca trava nem dorme
  }
  CHECK(benchcli::mayRun(Cmd::Mute, true, true));  // mudo com a válvula aberta é o teste 9
  CHECK(!benchcli::mayRun(Cmd::Unknown, true, false));
  CHECK(benchcli::confirmed("CONFIRMO"));
  CHECK(!benchcli::confirmed("confirmo") && !benchcli::confirmed("CONFIRMO ") && !benchcli::confirmed("SIM") &&
        !benchcli::confirmed(nullptr));
  // boots mudos: gasta 1 por boot, valor estranho na NVS não deixa a estação muda
  CHECK(benchcli::bootIsMute(1) && benchcli::bootIsMute(8));
  CHECK(!benchcli::bootIsMute(0) && !benchcli::bootIsMute(9) && !benchcli::bootIsMute(255));
  CHECK(benchcli::nextMuteBoots(3) == 2 && benchcli::nextMuteBoots(1) == 0 && benchcli::nextMuteBoots(0) == 0);
  CHECK(benchcli::nextMuteBoots(200) == 0);
}

// Volta do millis() (49,7 dias) com a estação viva e o C3 armado: nenhum reset falso.
static void testVoltaDoContador() {
  Bench b;
  b.now = 0xFFFFFFFFu - 5 * MIN;
  b.start();
  b.advance(30 * MIN);
  CHECK(b.resets == 0);
  CHECK(b.st->peer() == Peer::Ok);
}

int main() {
  testNormal();
  testDesligado();
  testSoComTodasAsTarefas();
  testMudo();
  testMudoBoots();
  testTarefaPresa();
  testTravaEmUm();
  testVigiaInternoPrimeiro();
  testAvisoDeSono();
  testD13();
  testComandos();
  testVoltaDoContador();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
