// =====================================================================================
// AgroSmart V5 — supervisor C3 (sup 1.0.0): testes no PC (TA-08) da máquina de estados, da bateria e
// do protocolo, com as DUAS pontas simuladas (estação e C3) trocando níveis no D4 e no D13.
// Compilar: g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/supervisor_host_test.cpp -o t && ./t
// Cenários da § 3 de docs/backlog/testes.md cobertos aqui: 2 (estação travada), 4 (estação morta),
// 7 (os dois reiniciando juntos), 10 (firmware antigo, sem sinal) e os de bateria (TB-E13 no PC).
// =====================================================================================
#include <cstdio>
#include <cstring>

#include "core/battery_judge.h"
#include "core/supervisor_core.h"
#include "protocolo/wdx_protocol.h"

static int g_fail = 0, g_pass = 0;
#define CHECK(c)                                                         \
  do {                                                                   \
    if (c) {                                                             \
      ++g_pass;                                                          \
    } else {                                                             \
      ++g_fail;                                                          \
      std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c);         \
    }                                                                    \
  } while (0)

using namespace sup;
using wdx::Peer;

static constexpr uint32_t S = 1000;
static constexpr uint32_t MIN = 60 * S;

static Battery batNone() { return Battery{}; }
static Battery batMv(uint32_t mv, int reads = 3) {
  BatteryJudge j;
  for (int i = 0; i < reads; ++i) j.sample(mv);
  return j.view();
}

// ---------------------------------------------------------------------------------
// Bancada simulada: estação (StationBeat + BeatGate + PeerTracker) <-> C3 (Core + BeatPacer).
// Passo de 50 ms. A estação pode estar viva, travada (D4 parado), sem firmware novo, ou dormindo.
// ---------------------------------------------------------------------------------
struct Bench {
  enum class St { Alive, Hung, OldFw, Asleep, Booting };

  // C3
  Persist persist;
  Core c3;
  wdx::BeatPacer pacer;
  uint8_t d13 = 0;
  bool c3Asleep = false;
  SleepPlan plan;
  uint32_t c3SleepAt = 0;

  // estação
  St st = St::Alive;
  wdx::StationBeat beat;
  wdx::BeatGate<5> gate;
  wdx::PeerTracker tracker{true};
  uint8_t d4 = 0;
  uint32_t peerEdges = 0;
  uint32_t windowStart = 0;
  uint32_t bootUntil = 0;
  bool hangAfterReset = false;  // estação que trava de novo depois de cada reset
  bool asleepAfterReset = false;

  uint32_t now = 0;
  int resets = 0;
  uint32_t resetAt[64] = {};
  Battery bat;

  void start(Boot boot = Boot::PowerOn) {
    c3.begin(now, boot, persist, bat);
    windowStart = now;
  }

  void setD4(uint8_t v) {
    if (v == d4) return;
    d4 = v;
    if (!c3Asleep) c3.onEdge(now);
  }

  void stationReset() {
    ++resets;
    if (resets <= 64) resetAt[resets - 1] = now;
    d4 = 0;  // EN em 0: pinos soltos, R2 leva o GPIO3 a 0 (troca 1->0 se estava em 1)
    if (!c3Asleep) c3.onEdge(now);
    beat = wdx::StationBeat{};
    gate = wdx::BeatGate<5>{};
    if (asleepAfterReset) {
      st = St::Asleep;
    } else {
      st = St::Booting;
      bootUntil = now + 40 * S;  // boot + Wi-Fi + TLS
    }
  }

  // Estação manda a rajada de sono (7 passos de 100 ms) e dorme.
  void stationSleepBurst() {
    for (uint8_t i = 0; i < wdx::SLEEP_BURST_STEPS; ++i) {
      setD4(wdx::sleepBurstLevel(i));
      advance(wdx::SLEEP_BURST_STEP_MS);
    }
    advance(wdx::SLEEP_BURST_TAIL_MS);
    st = St::Asleep;  // solta o D4 (o R2 segura em 0) e entra em sono profundo
    advance(wdx::SLEEP_SETTLE_MS);
  }

  void stepOnce() {
    // ---- estação
    if (st == St::Booting && wdx::reached(now, bootUntil)) st = hangAfterReset ? St::Hung : St::Alive;
    if (st == St::Alive) {
      for (size_t i = 0; i < 5; ++i) gate.checkIn(i, now);
      if (beat.tick(now, true, gate.healthy(now))) setD4(beat.level());
    }
    // ---- C3
    if (c3Asleep) {
      if (plan.wake_gpio_high && d4 == 1) {
        c3Asleep = false;
        pacer = wdx::BeatPacer{};
        c3.begin(now, Boot::WakeGpio, persist, bat);
      } else if (plan.wake_timer && now - c3SleepAt >= plan.timer_s * S) {
        c3Asleep = false;
        pacer = wdx::BeatPacer{};
        c3.begin(now, Boot::WakeTimer, persist, bat);
      }
    }
    if (!c3Asleep) {
      const Act a = c3.tick(now, bat);
      if (a == Act::Reset) {
        stationReset();
      } else if (a == Act::Sleep) {
        plan = planSleep(d4 == 1, bat);
        c3Asleep = true;
        c3SleepAt = now;
        if (d13) {
          d13 = 0;  // pino solto no sono: R4 leva o D13 a 0
          ++peerEdges;
        }
      }
      if (!c3Asleep && pacer.due(now, c3.announcing(now))) {
        d13 ^= 1;
        ++peerEdges;
      }
    }
    // ---- estação lê o D13 em janelas de 60 s
    if (now - windowStart >= wdx::PEER_WINDOW_MS) {
      if (st == St::Alive) tracker.onWindow(peerEdges);
      peerEdges = 0;
      windowStart = now;
    }
  }

  void advance(uint32_t ms) {
    const uint32_t end = now + ms;
    while (static_cast<int32_t>(end - now) > 0) {
      stepOnce();
      now += 50;
    }
  }
};

// ---------------------------------------------------------------------------------
static void testProtocolo() {
  // Rajada: 0,1,0,1,0,1,0; termina em 0; fora da faixa = 0.
  const uint8_t exp[] = {0, 1, 0, 1, 0, 1, 0};
  for (uint8_t i = 0; i < wdx::SLEEP_BURST_STEPS; ++i) CHECK(wdx::sleepBurstLevel(i) == exp[i]);
  CHECK(wdx::sleepBurstLevel(wdx::SLEEP_BURST_STEPS - 1) == 0);
  CHECK(wdx::sleepBurstLevel(200) == 0);
  // A rajada cabe na janela de detecção e é mais rápida que o debounce exige.
  CHECK((wdx::SLEEP_BURST_STEPS - 1) * wdx::SLEEP_BURST_STEP_MS <= wdx::BURST_WINDOW_MS);
  CHECK(wdx::SLEEP_BURST_STEP_MS > wdx::EDGE_DEBOUNCE_MS);
  CHECK(wdx::SLEEP_BURST_STEPS - 1 >= wdx::BURST_MIN_EDGES);
  // O sinal normal nunca parece rajada nem fica abaixo do espaçamento de armar.
  CHECK(wdx::STATION_BEAT_MS > wdx::ARM_MIN_GAP_MS);
  CHECK(wdx::STATION_BEAT_MS * (wdx::BURST_MIN_EDGES - 1) > wdx::BURST_WINDOW_MS);
  // Tempos: o vigia interno (TWDT 120 s) age antes do portão (150 s), que age antes do C3 (300 s).
  CHECK(wdx::STATION_CHECKIN_MAX_AGE_MS > 120000);
  CHECK(supcfg::TIMEOUT_MS > wdx::STATION_CHECKIN_MAX_AGE_MS);
  // D13: 10 s = 6 por minuto (ok); 2 s = 30 por minuto (reset).
  CHECK(wdx::classifyPeerWindow(wdx::PEER_WINDOW_MS / wdx::C3_BEAT_MS) == Peer::Ok);
  CHECK(wdx::classifyPeerWindow(wdx::PEER_WINDOW_MS / wdx::C3_BEAT_ANNOUNCE_MS) == Peer::Reset);
  CHECK(wdx::classifyPeerWindow(0) == Peer::Absent);
  CHECK(wdx::classifyPeerWindow(2) == Peer::Irregular);
  CHECK(wdx::classifyPeerWindow(3) == Peer::Ok);
  CHECK(wdx::classifyPeerWindow(9) == Peer::Ok);
  CHECK(wdx::classifyPeerWindow(10) == Peer::Irregular);
  CHECK(wdx::classifyPeerWindow(19) == Peer::Irregular);
  CHECK(wdx::classifyPeerWindow(20) == Peer::Reset);
  CHECK(std::strcmp(wdx::peerName(Peer::Ok), "ok") == 0);
  CHECK(std::strcmp(wdx::peerName(Peer::Off), "off") == 0);
  CHECK(std::strcmp(wdx::peerName(Peer::Reset), "reset") == 0);

  // PeerTracker: suavização de 2 janelas para absent/irregular; reset conta 1 vez por anúncio.
  wdx::PeerTracker t;
  CHECK(t.state() == Peer::Absent);
  CHECK(t.onWindow(6) == Peer::Ok);
  CHECK(t.onWindow(0) == Peer::Ok);         // 1 janela vazia: ainda ok
  CHECK(t.onWindow(0) == Peer::Absent);     // 2 seguidas: ausente
  CHECK(t.onWindow(30) == Peer::Reset);
  CHECK(t.onWindow(30) == Peer::Reset);
  CHECK(t.resetEvents() == 1);
  CHECK(t.onWindow(15) == Peer::Reset);     // janela do fim do anúncio (mistura): não vira irregular
  CHECK(t.onWindow(6) == Peer::Ok);
  CHECK(t.onWindow(14) == Peer::Ok);
  CHECK(t.onWindow(14) == Peer::Irregular);
  CHECK(t.onWindow(25) == Peer::Reset);
  CHECK(t.resetEvents() == 2);
  wdx::PeerTracker off(false);
  CHECK(off.onWindow(6) == Peer::Off);

  // BeatGate: precisa de TODAS as tarefas, e frescas.
  wdx::BeatGate<3> g;
  CHECK(!g.healthy(0));
  g.checkIn(0, 0);
  g.checkIn(1, 0);
  CHECK(!g.healthy(0));
  g.checkIn(2, 0);
  CHECK(g.healthy(0));
  CHECK(g.healthy(wdx::STATION_CHECKIN_MAX_AGE_MS));
  CHECK(!g.healthy(wdx::STATION_CHECKIN_MAX_AGE_MS + 1));
  g.checkIn(7, 0);  // id fora da faixa: ignorado sem estourar
  // StationBeat: troca a cada 10 s só com tarefas saudáveis; desligado = D4 parado em 0.
  wdx::StationBeat b;
  CHECK(!b.tick(0, true, true));
  CHECK(!b.tick(9999, true, true));
  CHECK(b.tick(10000, true, true) && b.level() == 1);
  CHECK(!b.tick(20000, true, false) && b.level() == 1);  // tarefa doente: não troca
  CHECK(b.tick(30000, true, true) && b.level() == 0);
  CHECK(b.tick(40000, true, true) && b.level() == 1);
  CHECK(!b.tick(50000, false, true) && b.level() == 0);  // WDX_ENABLED=0
  // BeatPacer do C3.
  wdx::BeatPacer p;
  CHECK(!p.due(0, false));
  CHECK(!p.due(9999, false));
  CHECK(p.due(10000, false));
  CHECK(p.due(12000, true));
  CHECK(!p.due(13000, true));
  // Volta do contador de 32 bits.
  CHECK(wdx::reached(5, 0xFFFFFFF0u));
  CHECK(!wdx::reached(0xFFFFFFF0u, 5));
}

static void testBateria() {
  CHECK(cellMvFromPin(2100) == 4200);
  CHECK(cellMvFromPin(1725) == 3450);
  CHECK(cellMvFromPin(2000, 2000, 1010) == 4040);  // ganho de calibração de 1 %
  uint32_t v[9] = {9, 1, 8, 2, 7, 3, 6, 4, 5};
  CHECK(medianOf(v, 9) == 5);
  CHECK(medianOf(v, 0) == 0);

  BatteryJudge j;
  j.sample(0);
  CHECK(!j.view().valid);  // sem bateria (bancada): nada vale
  j.sample(2400);
  CHECK(!j.view().valid && !j.view().critical);
  j.sample(3440);
  j.sample(3440);
  CHECK(j.view().valid && !j.view().low);  // 2 leituras não bastam
  j.sample(3440);
  CHECK(j.view().low);
  j.sample(3480);  // dentro da histerese: continua baixa
  j.sample(3480);
  j.sample(3480);
  CHECK(j.view().low);
  j.sample(3500);
  j.sample(3500);
  CHECK(j.view().low);
  j.sample(3500);
  CHECK(!j.view().low);
  j.sample(3200);
  CHECK(j.view().critical);
  BatteryJudge k;
  k.sample(3400);
  k.sample(3400);
  k.sample(4150);  // tomada voltou: carregando derruba "baixa" e marca recuperada
  CHECK(!k.view().low && k.view().recovered);
  // Leitura inválida no meio zera a contagem.
  BatteryJudge m;
  m.sample(3400);
  m.sample(3400);
  m.sample(0);
  m.sample(3400);
  CHECK(!m.view().low);
}

static void testPlanoDeSono() {
  SleepPlan p = planSleep(false, batNone());
  CHECK(p.wake_gpio_high && p.wake_timer && p.timer_s == supcfg::SLEEP_CHECK_S);
  p = planSleep(false, batMv(3200));
  CHECK(p.wake_gpio_high && !p.wake_timer);  // fim da célula: para de acordar por tempo
  p = planSleep(true, batMv(3800));
  CHECK(!p.wake_gpio_high && p.wake_timer);  // D4 parado em 1: só pelo tempo (senão laço)
  p = planSleep(true, batMv(3200));
  CHECK(!p.wake_gpio_high && p.wake_timer);  // nunca dorme sem jeito de acordar
}

// Cenário 1/10: firmware antigo (sem sinal no D4): o C3 nunca arma nem reseta.
static void testFirmwareAntigo() {
  Bench b;
  b.st = Bench::St::OldFw;
  b.start();
  b.advance(30 * MIN);
  CHECK(b.resets == 0);
  CHECK(b.c3.mode() == Mode::Disarmed);
  b.advance(10 * 60 * MIN);
  CHECK(b.resets == 0);
}

// Funcionamento normal: arma depois de 3 trocas e passa 24 h sem reset; estação vê "ok".
static void testNormal24h() {
  Bench b;
  b.start();
  b.advance(25 * S);
  CHECK(b.c3.mode() == Mode::Disarmed);  // 2 trocas (10 s, 20 s)
  b.advance(10 * S);
  CHECK(b.c3.mode() == Mode::Armed);
  CHECK(b.persist.seen_alive == 1);
  b.advance(24 * 60 * MIN);
  CHECK(b.resets == 0);
  CHECK(b.c3.mode() == Mode::Armed);
  CHECK(b.tracker.state() == Peer::Ok);
  CHECK(b.tracker.resetEvents() == 0);
}

// Cenário 2: estação trava e volta depois de 1 reset; o C3 anuncia por 15 min e a estação vê "reset".
static void testTravaUmaVez() {
  Bench b;
  b.start();
  b.advance(5 * MIN);
  CHECK(b.c3.mode() == Mode::Armed);
  const uint32_t hungAt = b.now;
  b.st = Bench::St::Hung;
  b.advance(4 * MIN);
  CHECK(b.resets == 0);
  b.advance(2 * MIN);
  CHECK(b.resets == 1);
  // Reset entre 5 e 5,2 min depois da última troca (última troca <= 10 s antes do travamento).
  CHECK(b.resetAt[0] - hungAt >= supcfg::TIMEOUT_MS - wdx::STATION_BEAT_MS);
  CHECK(b.resetAt[0] - hungAt <= supcfg::TIMEOUT_MS + 1000);
  CHECK(b.c3.announcing(b.now));
  b.advance(3 * MIN);  // estação volta (boot de 40 s) e vê o anúncio de 2 s
  CHECK(b.tracker.state() == Peer::Reset);
  CHECK(b.tracker.resetEvents() == 1);
  CHECK(b.c3.series() == 0);  // 3 trocas espaçadas depois do reset = voltou
  b.advance(20 * MIN);
  CHECK(!b.c3.announcing(b.now));
  CHECK(b.tracker.state() == Peer::Ok);
  CHECK(b.resets == 1);
  CHECK(b.persist.resets_total == 1);
}

// Cenário 4: estação morta (trava a cada boot): 3 resets com >= 8 min entre eles, depois 1 por hora;
// nunca 4 em qualquer janela de 60 min.
static void testEstacaoMorta() {
  Bench b;
  b.start();
  b.advance(2 * MIN);
  b.hangAfterReset = true;
  b.st = Bench::St::Hung;
  b.advance(6 * 60 * MIN);
  CHECK(b.resets >= 7 && b.resets <= 9);
  for (int i = 1; i < b.resets; ++i) {
    CHECK(b.resetAt[i] - b.resetAt[i - 1] >= supcfg::GRACE_MS + supcfg::TIMEOUT_MS);
  }
  for (int i = 3; i < b.resets; ++i) {
    CHECK(b.resetAt[i] - b.resetAt[i - 3] >= supcfg::RESET_WINDOW_MS);  // teto de 3 por hora
  }
  // Depois da série: 1 tentativa por hora (+ os 8 min de carência e prazo).
  CHECK(b.resetAt[3] - b.resetAt[2] >= supcfg::HOLDOFF_MS);
  CHECK(b.resetAt[4] - b.resetAt[3] >= supcfg::HOLDOFF_MS);
  // Se ela voltar no meio da espera, o C3 sai da espera e zera a série.
  b.hangAfterReset = false;
  b.advance(3 * 60 * MIN);
  CHECK(b.c3.mode() == Mode::Armed);
  CHECK(b.c3.series() == 0);
  const int r = b.resets;
  b.advance(60 * MIN);
  CHECK(b.resets == r);
}

// Cenário 7: os dois reiniciam juntos (queda de energia): o C3 desarma e só arma de novo com sinal.
static void testQuedaDeEnergiaJuntos() {
  Bench b;
  b.start();
  b.advance(5 * MIN);
  b.now += 1000;  // energia volta: os dois ligam do zero
  b.c3 = Core{};
  b.pacer = wdx::BeatPacer{};
  b.persist = Persist{};
  b.start(Boot::PowerOn);
  b.st = Bench::St::Booting;
  b.bootUntil = b.now + 40 * S;
  b.beat = wdx::StationBeat{};
  b.advance(30 * S);
  CHECK(b.c3.mode() == Mode::Disarmed);
  b.advance(2 * MIN);
  CHECK(b.c3.mode() == Mode::Armed);
  CHECK(b.resets == 0);
  // Limite aceito (S5): se a estação travar no 1º boot depois da volta, o C3 não age.
  Bench c;
  c.st = Bench::St::Hung;
  c.start(Boot::PowerOn);
  c.advance(60 * MIN);
  CHECK(c.resets == 0);
}

// Ruído e rajada: trocas rápidas não armam; a rajada faz o C3 dormir e ele acorda com o D4 em 1.
static void testRajadaDeSono() {
  Bench b;
  b.start();
  b.advance(5 * MIN);
  CHECK(b.c3.mode() == Mode::Armed);
  b.stationSleepBurst();
  CHECK(b.c3Asleep);
  CHECK(b.c3.sleepWhy() == SleepWhy::Notice);
  CHECK(b.plan.wake_gpio_high);  // a rajada terminou em 0
  CHECK(b.resets == 0);
  b.advance(2 * 60 * MIN);  // estação dormindo: nada de reset; C3 acorda por tempo e volta a dormir
  CHECK(b.resets == 0);
  CHECK(b.c3Asleep);
  CHECK(b.persist.sleeps >= 4);
  // A tomada volta: estação acorda e troca o D4; o C3 acorda pelo GPIO e arma de novo com 3 trocas.
  b.st = Bench::St::Alive;
  b.beat = wdx::StationBeat{};
  b.advance(15 * S);
  CHECK(!b.c3Asleep);
  CHECK(b.c3.mode() == Mode::Disarmed);
  b.advance(40 * S);
  CHECK(b.c3.mode() == Mode::Armed);
  CHECK(b.resets == 0);

  // Disparo começando com o D4 em 1 também é reconhecido (7 trocas).
  Persist pp;
  Core c;
  c.begin(0, Boot::PowerOn, pp, batNone());
  uint32_t t = 0;
  for (int i = 0; i < 3; ++i) c.onEdge(t += 10 * S);
  CHECK(c.mode() == Mode::Armed);
  for (uint8_t i = 0; i < wdx::SLEEP_BURST_STEPS; ++i) {
    t += 100;
    c.onEdge(t);  // cada passo é uma troca (começando em 1)
  }
  CHECK(c.tick(t + wdx::SLEEP_SETTLE_MS - 1, batNone()) == Act::None);  // espera o fio parar
  CHECK(c.tick(t + wdx::SLEEP_SETTLE_MS, batNone()) == Act::Sleep);
  CHECK(c.mode() == Mode::Sleep && c.sleepWhy() == SleepWhy::Notice);

  // Ruído: trocas a < 30 ms não contam; 4 trocas rápidas não fazem rajada nem armam.
  Persist pn;
  Core n;
  n.begin(0, Boot::PowerOn, pn, batNone());
  n.onEdge(1000);
  n.onEdge(1010);
  n.onEdge(1020);
  n.onEdge(1300);
  n.onEdge(1600);
  n.onEdge(1900);
  CHECK(n.mode() == Mode::Disarmed);  // 1000, 1300, 1600, 1900 = 4 aceitas: não é rajada; não espaçadas
  n.onEdge(2200);                       // 5ª em 1,2 s: fora da janela de 1 s
  CHECK(n.mode() == Mode::Disarmed);
  // Acordou pelo GPIO e ninguém armou: volta a dormir em 5 min (não fica gastando a célula).
  Persist pw;
  Core w;
  w.begin(0, Boot::WakeGpio, pw, batNone());
  CHECK(w.tick(supcfg::WAKE_GUARD_MS - 1, batNone()) == Act::None);
  CHECK(w.tick(supcfg::WAKE_GUARD_MS, batNone()) == Act::Sleep);
  CHECK(w.sleepWhy() == SleepWhy::NoBeatAfterWake);
}

// SUP-BAT-01: bateria baixa e estação calada = UM reset; depois dorme e não reseta mais nesta descarga.
static void testFimDaBateria() {
  Bench b;
  b.bat = batMv(3700);
  b.start();
  b.advance(5 * MIN);
  CHECK(b.c3.mode() == Mode::Armed);
  b.bat = batMv(3420);
  b.st = Bench::St::Hung;
  b.asleepAfterReset = true;  // depois do reset ela vê a bateria e dorme (sem rajada: pior caso)
  b.advance(6 * MIN);
  CHECK(b.resets == 1);
  CHECK(b.persist.lowbat_reset_done == 1);
  b.advance(4 * MIN);  // 3 min de espera sem aviso -> dorme
  CHECK(b.c3Asleep);
  CHECK(b.c3.sleepWhy() == SleepWhy::LowBattery);
  b.advance(10 * 60 * MIN);
  CHECK(b.resets == 1);  // acorda por tempo, mede, volta a dormir: nunca mais reseta
  // Célula no fim: para de acordar por tempo.
  b.bat = batMv(3200);
  b.advance(60 * MIN);
  CHECK(b.c3Asleep && !b.plan.wake_timer);

  // Com o aviso de sono depois do reset de fim de bateria: dorme na hora.
  Bench c;
  c.bat = batMv(3700);
  c.start();
  c.advance(5 * MIN);
  c.bat = batMv(3420);
  c.st = Bench::St::Hung;
  c.hangAfterReset = true;
  c.advance(6 * MIN);
  CHECK(c.resets == 1);
  CHECK(c.c3.mode() == Mode::LowBatWait);
  c.advance(40 * S);  // boot
  c.st = Bench::St::Alive;  // vê a bateria crítica e avisa antes de dormir
  c.stationSleepBurst();
  CHECK(c.c3Asleep && c.c3.sleepWhy() == SleepWhy::Notice);

  // Bateria baixa mas estação viva: nada acontece.
  Bench d;
  d.bat = batMv(3420);
  d.start();
  d.advance(60 * MIN);
  CHECK(d.resets == 0 && d.c3.mode() == Mode::Armed);
}

// A tomada volta e a estação trava no boot sem nunca trocar o D4: o C3 acorda por tempo, vê a célula
// carregando e, como já a tinha visto viva, vigia e reinicia.
static void testVoltaDaTomadaComEstacaoTravada() {
  Bench b;
  b.bat = batMv(3700);
  b.start();
  b.advance(5 * MIN);
  b.bat = batMv(3440);
  b.advance(2 * MIN);
  b.stationSleepBurst();
  CHECK(b.c3Asleep);
  b.advance(20 * MIN);
  b.st = Bench::St::Hung;  // energia volta, estação trava no boot com o D4 em 0
  b.bat = batMv(4100);     // carregando
  b.advance(45 * MIN);     // acorda em até 30 min + 5 min de prazo
  CHECK(b.resets == 1);
  // Sem a célula carregando (energia não voltou), acordar por tempo não arma.
  Persist p;
  p.magic = PERSIST_MAGIC;
  p.seen_alive = 1;
  Core c;
  c.begin(0, Boot::WakeTimer, p, batMv(3440));
  CHECK(c.mode() == Mode::Sleep && c.sleepWhy() == SleepWhy::TimerCheck);
  // Sem bateria medida: também não arma.
  Core d;
  d.begin(0, Boot::WakeTimer, p, batNone());
  CHECK(d.mode() == Mode::Sleep);
  // Nunca viu a estação viva: não arma, mesmo carregando.
  Persist q;
  q.magic = PERSIST_MAGIC;
  Core e;
  e.begin(0, Boot::WakeTimer, q, batMv(4100));
  CHECK(e.mode() == Mode::Sleep);
}

// A estação trava com o D4 em 1: o reset solta o fio (1 -> 0), e essa troca NÃO é sinal de vida
// (nem encurta a carência, nem conta como "voltou").
static void testTravaEmUm() {
  Bench b;
  b.start();
  b.advance(2 * MIN);
  while (b.d4 != 1) b.advance(1 * S);
  b.hangAfterReset = true;
  b.st = Bench::St::Hung;
  b.advance(6 * MIN);
  CHECK(b.resets == 1);
  CHECK(b.c3.series() == 1);  // a troca do reset não "recuperou" a série
  b.advance(6 * MIN);
  CHECK(b.resets == 1);       // carência inteira: 3 + 5 min
  b.advance(2 * MIN);
  CHECK(b.resets == 2);
  CHECK(b.resetAt[1] - b.resetAt[0] >= supcfg::GRACE_MS + supcfg::TIMEOUT_MS);
}

// Volta do millis() (49,7 dias): nada de reset falso nem vigia cego na virada.
static void testVoltaDoContador() {
  Bench b;
  b.now = 0xFFFFFFFFu - 3 * MIN;
  b.start();
  b.advance(30 * MIN);
  CHECK(b.resets == 0);
  CHECK(b.c3.mode() == Mode::Armed);
  b.st = Bench::St::Hung;
  b.advance(6 * MIN);
  CHECK(b.resets == 1);
}

// A memória do RTC sem a marca (lixo) ou num boot por energia é zerada.
static void testPersist() {
  Persist p;
  p.magic = 0xDEADBEEF;
  p.lowbat_reset_done = 1;
  p.resets_total = 99;
  Core c;
  c.begin(0, Boot::WakeGpio, p, batNone());
  CHECK(p.magic == PERSIST_MAGIC && p.resets_total == 0 && p.lowbat_reset_done == 0);
  p.resets_total = 5;
  c.begin(0, Boot::PowerOn, p, batNone());
  CHECK(p.resets_total == 0);
  // Fila de eventos: não estoura com muitos eventos.
  Persist q;
  Core e;
  e.begin(0, Boot::PowerOn, q, batNone());
  for (int i = 0; i < 3; ++i) e.onEdge(static_cast<uint32_t>(10000 * (i + 1)));
  CHECK(e.popEvent() == Ev::Armed);
  CHECK(e.popEvent() == Ev::None);
  CHECK(std::strcmp(evName(Ev::ResetLowBat), "reset_lowbat") == 0);
  CHECK(std::strcmp(sleepWhyName(SleepWhy::Notice), "notice") == 0);
}

int main() {
  testProtocolo();
  testBateria();
  testPlanoDeSono();
  testFirmwareAntigo();
  testNormal24h();
  testTravaUmaVez();
  testEstacaoMorta();
  testQuedaDeEnergiaJuntos();
  testRajadaDeSono();
  testFimDaBateria();
  testVoltaDaTomadaComEstacaoTravada();
  testTravaEmUm();
  testVoltaDoContador();
  testPersist();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
