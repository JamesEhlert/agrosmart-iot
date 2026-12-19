// =====================================================================================
// AgroSmart V5 — teste no PC da guarda independente da válvula (core/valve_guard.h).
// v5.35.1 (FW-VALVE-GUARD-PURE-01, FW-VALVE-PINCHK-01, FW-VALVE-ORDER-01). TA-46.
// Parte 1: regras, uma a uma. Parte 2: volta do millis (49,7 dias). Parte 3: campanha de
// falhas injetadas (tarefa da válvula travada, variáveis da RAM corrompidas, estado e pino
// divergentes), milhares de cenários com semente fixa. O que NUNCA pode acontecer:
//   I1. a válvula ficar aberta além do prazo do comando (ou do teto de 900 s) + tolerância
//       + 1 volta da guarda, com qualquer falha injetada;
//   I2. a guarda abrir a válvula.
// Compilar: g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/valve_guard_host_test.cpp
// =====================================================================================
#include "core/valve_guard.h"
#include "config/app_config.h"
#include <cstdio>
#include <cstdint>

using namespace valveguard;

static int g_ok = 0, g_fail = 0;
#define CHECK(c) do { if (c) { ++g_ok; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

static Limits limits() {
  Limits l;
  l.graceMs = VALVE_GUARD_GRACE_MS;
  l.staleMs = VALVE_GUARD_HEARTBEAT_STALE_MS;
  l.maxAheadMs = MAX_VALVE_DURATION_S * 1000UL;
  l.pinTicks = VALVE_GUARD_PIN_MISMATCH_TICKS;
  return l;
}

// As constantes do firmware precisam continuar coerentes entre si (quem mudar uma, vê o teste cair).
static_assert(VALVE_GUARD_TRIP_DEADLINE == TripDeadline, "codigo do motivo DEADLINE mudou");
static_assert(VALVE_GUARD_TRIP_STALL == TripStall, "codigo do motivo STALL mudou");
static_assert(VALVE_GUARD_PIN_MISMATCH_TICKS >= 2, "1 volta so poderia agir numa troca em andamento");
static_assert(VALVE_GUARD_HEARTBEAT_STALE_MS + VALVE_GUARD_PERIOD_MS < WDT_TIMEOUT_SEC * 1000UL,
              "a guarda tem de agir antes do watchdog das tarefas");
static_assert(VALVE_GUARD_GRACE_MS + VALVE_GUARD_PERIOD_MS <= 10000UL,
              "a valvula nao pode passar mais de 10 s do prazo");

// Relações de tempo entre as proteções (v5.35.1): mexer numa constante sem olhar as outras derruba o teste.
static_assert(MAX_VALVE_DURATION_S * 1000ULL + VALVE_GUARD_GRACE_MS < 0x7FFFFFFFULL,
              "prazo maximo tem de caber na conta com sinal do timeReached");
static_assert(TEL_CONFIRM_MS >= (3UL * MQTT_KEEPALIVE_S * 1000UL) / 2UL + 15000UL,
              "a confirmacao da telemetria tem de esperar a AWS perceber a queda (1,5 x keepalive) com folga");
static_assert(VALVE_OFFLINE_FAILSAFE_MS >= 3UL * MQTT_KEEPALIVE_S * 1000UL,
              "fechar por falta de nuvem antes de 3 keepalives fecharia em quedas curtas");
static_assert(VALVE_OFFLINE_FAILSAFE_MS <= MAX_VALVE_DURATION_S * 1000UL,
              "sem nuvem a valvula nao pode ficar aberta mais que o teto");
static_assert(OTA_HTTP_TIMEOUT_MS * 2UL < WDT_TIMEOUT_SEC * 1000UL,
              "uma leitura parada do OTA nao pode chegar perto do watchdog");
static_assert(CRASH_STREAK_CLEAR_MS >= 4UL * WDT_TIMEOUT_SEC * 1000UL,
              "FW-CRASH-WINDOW-01: a serie de travamentos nao pode zerar antes de o watchdog agir");
static_assert(CRASH_STREAK_CLEAR_MS < CRASH_SAFE_MODE_DURATION_MS,
              "o modo seguro tem de durar mais que a janela que o liga");

static uint32_t g_rng = 0x5EEDC0DEu;
static uint32_t rnd() { g_rng ^= g_rng << 13; g_rng ^= g_rng >> 17; g_rng ^= g_rng << 5; return g_rng; }
static uint32_t rndIn(uint32_t lo, uint32_t hi) { return lo + rnd() % (hi - lo + 1U); }

static void regras() {
  const Limits l = limits();
  PinWatch w;
  Input in;
  // fechada e pino fechado: nada
  in = Input{}; in.nowMs = 1000; in.pinCheckEnabled = true; in.pinReadsOpen = false;
  CHECK(decide(in, w, l) == None);
  // aberta, dentro do prazo, tarefa batendo: nada
  in = Input{}; in.stateOpen = true; in.nowMs = 10000; in.offAtMs = 40000; in.capMs = 900000 + 10000; in.heartbeatMs = 9950;
  CHECK(decide(in, w, l) == None);
  // prazo vencido, mas dentro da tolerância: ainda é a tarefa da válvula que fecha
  in.nowMs = 40000 + VALVE_GUARD_GRACE_MS - 1; in.heartbeatMs = in.nowMs - 50;
  CHECK(decide(in, w, l) == None);
  // tolerância vencida: a guarda fecha
  in.nowMs = 40000 + VALVE_GUARD_GRACE_MS; in.heartbeatMs = in.nowMs - 50;
  CHECK(decide(in, w, l) == TripDeadline);
  // aberta sem prazo nenhum: fecha
  in = Input{}; in.stateOpen = true; in.nowMs = 5000; in.offAtMs = 0; in.heartbeatMs = 5000;
  CHECK(decide(in, w, l) == TripDeadline);
  // teto contínuo vencido mesmo com o prazo do comando renovado
  in = Input{}; in.stateOpen = true; in.nowMs = 2000000; in.offAtMs = 2000000 + 600000; in.capMs = 2000000 - VALVE_GUARD_GRACE_MS; in.heartbeatMs = in.nowMs;
  CHECK(decide(in, w, l) == TripDeadline);
  // prazo absurdo (variável corrompida: 3 dias à frente): fecha na hora
  in = Input{}; in.stateOpen = true; in.nowMs = 1000; in.offAtMs = 1000 + 3UL * 86400UL * 1000UL; in.heartbeatMs = 1000;
  CHECK(decide(in, w, l) == TripDeadline);
  // prazo no limite legítimo (900 s à frente): não fecha
  in.offAtMs = 1000 + MAX_VALVE_DURATION_S * 1000UL;
  CHECK(decide(in, w, l) == None);
  in.offAtMs = 1000 + MAX_VALVE_DURATION_S * 1000UL + 1;
  CHECK(decide(in, w, l) == TripDeadline);
  // tarefa da válvula parada há mais de 3 s
  in = Input{}; in.stateOpen = true; in.nowMs = 50000; in.offAtMs = 90000; in.heartbeatMs = 50000 - VALVE_GUARD_HEARTBEAT_STALE_MS;
  CHECK(decide(in, w, l) == None);
  in.heartbeatMs = 50000 - VALVE_GUARD_HEARTBEAT_STALE_MS - 1;
  CHECK(decide(in, w, l) == TripStall);

  // estado fechado e pino aberto: só na 2ª volta seguida
  w = PinWatch{};
  in = Input{}; in.nowMs = 1000; in.pinCheckEnabled = true; in.pinReadsOpen = true;
  CHECK(decide(in, w, l) == None);
  CHECK(decide(in, w, l) == FixPin);
  CHECK(w.mismatchTicks == 0);
  // 1 volta divergente, depois o pino fecha: zera a contagem
  CHECK(decide(in, w, l) == None);
  in.pinReadsOpen = false;
  CHECK(decide(in, w, l) == None);
  in.pinReadsOpen = true;
  CHECK(decide(in, w, l) == None);
  // 1 volta divergente e depois o estado passa a ABERTA (LIGAR em andamento): nada, contagem zerada
  in.stateOpen = true; in.offAtMs = 60000; in.heartbeatMs = in.nowMs;
  CHECK(decide(in, w, l) == None);
  CHECK(w.mismatchTicks == 0);
  // autoteste reprovado: a conferência do pino nunca age
  w = PinWatch{};
  in = Input{}; in.nowMs = 1000; in.pinCheckEnabled = false; in.pinReadsOpen = true;
  for (int i = 0; i < 10; i++) CHECK(decide(in, w, l) == None);
}

static void voltaDoMillis() {
  const Limits l = limits();
  // Varre a virada do contador (2^32 ms = 49,7 dias): o prazo cai antes, em cima e depois da virada.
  for (uint32_t k = 0; k < 4000; k++) {
    const uint32_t start = 0xFFFFFFFFu - rndIn(0, 2000000) + rndIn(0, 1000000);
    const uint32_t durMs = rndIn(1, MAX_VALVE_DURATION_S) * 1000UL;
    PinWatch w;
    Input in; in.stateOpen = true; in.offAtMs = start + durMs; in.capMs = start + MAX_VALVE_DURATION_S * 1000UL;
    if (in.offAtMs == 0 || in.capMs == 0) continue;  // 0 = "sem prazo" (fecha na hora; conferido em regras())
    // 1 ms antes da tolerância: não fecha; na tolerância: fecha.
    in.nowMs = start + durMs + VALVE_GUARD_GRACE_MS - 1; in.heartbeatMs = in.nowMs;
    const bool capDue = static_cast<int32_t>(in.nowMs - (in.capMs + VALVE_GUARD_GRACE_MS)) >= 0;
    if (!capDue) CHECK(decide(in, w, l) == None);
    in.nowMs = start + durMs + VALVE_GUARD_GRACE_MS; in.heartbeatMs = in.nowMs;
    CHECK(decide(in, w, l) == TripDeadline);
    // no instante da abertura: nunca fecha
    in.nowMs = start; in.heartbeatMs = start;
    CHECK(decide(in, w, l) == None);
  }
}

// ---------- campanha: modelo da válvula + tarefa + guarda, 1 ms por passo ----------
enum Fault { FNone, FTaskHang, FOffAtFar, FOffAtZero, FStateLost, FHeartbeatFuture, FCapLost, FCount };

struct Sim {
  bool pin = false, state = false;
  uint32_t offAt = 0, cap = 0, hb = 0;
  bool taskAlive = true;
  uint32_t pinOpenedAt = 0;
};

static void campanha() {
  const Limits l = limits();
  uint32_t scenarios = 0, guardTrips = 0, pinFixes = 0, worstOverMs = 0;
  for (uint32_t s = 0; s < 6000; s++) {
    Sim m; PinWatch w;
    uint32_t now = rnd();  // inclui cenários perto da virada do millis
    const uint32_t durMs = rndIn(1, MAX_VALVE_DURATION_S) * 1000UL;
    const Fault fault = static_cast<Fault>(rnd() % FCount);
    const uint32_t faultAt = rndIn(0, durMs + 2000);
    const uint32_t guardPhase = rnd() % VALVE_GUARD_PERIOD_MS;
    // LIGAR na ordem nova (FW-VALVE-ORDER-01): teto, estado + prazo, pino.
    m.cap = now + MAX_VALVE_DURATION_S * 1000UL;
    m.state = true; m.offAt = now + durMs;
    m.pin = true; m.pinOpenedAt = now; m.hb = now;
    const uint32_t t0 = now;
    bool faultApplied = false;
    const uint32_t horizon = durMs + VALVE_GUARD_GRACE_MS + 4 * VALVE_GUARD_PERIOD_MS + 2000;
    uint32_t closedAfter = 0; bool closed = false;
    // passo de 10 ms para a campanha rodar rápido; a guarda cai sempre num múltiplo exato do período.
    for (uint32_t el = 0; el <= horizon; el += 10) {
      now = t0 + el;
      if (!faultApplied && el >= faultAt) {
        faultApplied = true;
        switch (fault) {
          case FTaskHang: m.taskAlive = false; break;
          case FOffAtFar: m.offAt = now + 86400000UL * rndIn(1, 20); m.taskAlive = false; break;
          case FOffAtZero: m.offAt = 0; m.taskAlive = false; break;
          case FStateLost: m.state = false; m.taskAlive = false; break;  // RAM diz fechada, pino aberto
          case FHeartbeatFuture: m.hb = now + rndIn(1, 60000); m.taskAlive = false; break;
          case FCapLost: m.cap = 0; m.taskAlive = false; break;
          default: break;
        }
      }
      // tarefa da válvula (ciclo de 100 ms): bate o heartbeat e fecha no prazo
      if (m.taskAlive && el % 100 == 0) {
        m.hb = now;
        if (m.state && static_cast<int32_t>(now - m.offAt) >= 0) { m.pin = false; m.state = false; }
      }
      // guarda (500 ms)
      if (el % VALVE_GUARD_PERIOD_MS == guardPhase - (guardPhase % 10)) {
        Input in; in.stateOpen = m.state; in.offAtMs = m.offAt; in.capMs = m.cap; in.heartbeatMs = m.hb; in.nowMs = now;
        in.pinCheckEnabled = true; in.pinReadsOpen = m.pin;
        const bool pinBefore = m.pin;
        const Action a = decide(in, w, l);
        if (a == TripDeadline || a == TripStall) { m.pin = false; m.state = false; guardTrips++; }
        else if (a == FixPin) { m.pin = false; pinFixes++; }
        if (!pinBefore) CHECK(!m.pin);  // I2: a guarda nunca abre
      }
      if (!m.pin && !closed) { closed = true; closedAfter = el; }
      if (closed) CHECK(!m.pin);  // nada reabre
    }
    scenarios++;
    CHECK(closed);
    // I1: aberta no máximo prazo + tolerância + 1 período da guarda (+ as voltas da conferência do pino)
    const uint32_t bound = durMs + VALVE_GUARD_GRACE_MS + VALVE_GUARD_PERIOD_MS +
                           VALVE_GUARD_PIN_MISMATCH_TICKS * VALVE_GUARD_PERIOD_MS;
    CHECK(closedAfter <= bound);
    if (closed && closedAfter > durMs && closedAfter - durMs > worstOverMs) worstOverMs = closedAfter - durMs;
    // com falha que tira a tarefa de cena, quem fechou foi a guarda, e cedo:
    if (fault == FStateLost && faultAt < durMs) {
      CHECK(closedAfter <= faultAt + (VALVE_GUARD_PIN_MISMATCH_TICKS + 1U) * VALVE_GUARD_PERIOD_MS + 10);
    }
    if (fault == FTaskHang && faultAt + VALVE_GUARD_HEARTBEAT_STALE_MS + 2 * VALVE_GUARD_PERIOD_MS < durMs) {
      CHECK(closedAfter <= faultAt + VALVE_GUARD_HEARTBEAT_STALE_MS + 2 * VALVE_GUARD_PERIOD_MS);
    }
    if ((fault == FOffAtFar || fault == FOffAtZero) && faultAt < durMs) {
      CHECK(closedAfter <= faultAt + VALVE_GUARD_PERIOD_MS + 10);
    }
  }
  std::printf("  campanha: %u cenarios, %u fechamentos pela guarda, %u pinos reafirmados, pior atraso alem do prazo = %u ms\n",
              scenarios, guardTrips, pinFixes, worstOverMs);
  CHECK(guardTrips > 1000);
  CHECK(pinFixes > 300);
  CHECK(worstOverMs <= VALVE_GUARD_GRACE_MS + VALVE_GUARD_PERIOD_MS);
}

int main() {
  regras();
  voltaDoMillis();
  campanha();
  std::printf("valve_guard: %d verificacoes OK, %d falhas\n", g_ok, g_fail);
  return g_fail == 0 ? 0 : 1;
}
