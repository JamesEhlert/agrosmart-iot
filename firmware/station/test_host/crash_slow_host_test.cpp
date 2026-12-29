// =====================================================================================
// v5.35.2 (FW-CRASH-SLOW-01): testes nativos (PC) da conta de longo prazo dos reinícios anormais
// ("travamento lento", regra crashslow em core/health_rules.h).
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -I../include crash_slow_host_test.cpp -o t && ./t
// O que a regra precisa garantir:
//   - a estação que trava de tempos em tempos (mais de 10 min entre um travamento e outro, que a série
//     rápida do FW-04 não vê) acaba em alerta;
//   - a estação saudável, a que só perde energia e a que reinicia de propósito nunca entram em alerta;
//   - o alerta sai sozinho depois de um tempo estável, e versão nova de firmware começa do zero;
//   - valor estragado na NVS não vira alerta eterno.
// A "estação" daqui (struct Estacao) repete a ligação feita em services/diagnostics_service.cpp:
// initCrashLoopGuard() no boot e crashSlowTick() durante o uso.
// =====================================================================================
#include "config/app_config.h"
#include "core/health_rules.h"
#include <cstdint>
#include <cstdio>
#include <cstring>

static int g_fail = 0;
static long long g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)
using namespace crashslow;

static const uint64_t MIN_MS = 60ULL * 1000ULL;
static const uint64_t HORA_MS = 60ULL * MIN_MS;

// ------------------------------- estação de mentira -------------------------------
struct Estacao {
  // "NVS": sobrevive ao reinício
  uint8_t nvsLevel = 0;
  char nvsVer[16] = "";
  // RAM: zera a cada boot
  uint8_t level = 0;
  uint32_t leaksDone = 0;
  uint64_t uptimeMs = 0;
  const char* fw = "5.35.2";
  unsigned nvsWrites = 0;

  void boot(bool abnormal) {
    const bool sameFw = std::strcmp(nvsVer, fw) == 0;
    const uint8_t novo = onBoot(nvsLevel, abnormal, sameFw, CRASH_SLOW_MAX_LEVEL);
    if (!sameFw) { std::snprintf(nvsVer, sizeof(nvsVer), "%s", fw); nvsWrites++; }
    if (novo != nvsLevel) { nvsLevel = novo; nvsWrites++; }
    level = novo;
    leaksDone = 0;
    uptimeMs = 0;
  }
  // avança o uso em passos de 1 min, como o laço que chama crashSlowTick()
  void usar(uint64_t ms) {
    const uint64_t fim = uptimeMs + ms;
    while (uptimeMs < fim) {
      const uint64_t passo = (fim - uptimeMs) < MIN_MS ? (fim - uptimeMs) : MIN_MS;
      uptimeMs += passo;
      tick();
    }
  }
  void tick() {
    if (level == 0) return;
    const uint32_t due = leaksDue(uptimeMs, CRASH_SLOW_LEAK_MS);
    if (due <= leaksDone) return;
    uint32_t done = leaksDone;
    const uint8_t next = afterLeak(level, due, done);
    nvsLevel = next;
    nvsWrites++;
    leaksDone = done;
    level = next;
  }
  bool alerta() const { return alertOn(level, CRASH_SLOW_ALERT_LEVEL); }
};

// ------------------------------- regra, função por função -------------------------------
static void testOnBoot() {
  CHECK(onBoot(0, false, true, 8) == 0);
  CHECK(onBoot(0, true, true, 8) == 1);
  CHECK(onBoot(4, true, true, 8) == 5);
  CHECK(onBoot(4, false, true, 8) == 4);   // energia, OTA, reinício controlado: não soma nem tira
  CHECK(onBoot(8, true, true, 8) == 8);    // teto
  CHECK(onBoot(7, true, true, 8) == 8);
  CHECK(onBoot(255, false, true, 8) == 8); // valor estragado volta para o teto
  CHECK(onBoot(255, true, true, 8) == 8);
  CHECK(onBoot(200, true, true, 0) == 0);  // teto 0 = recurso desligado
  CHECK(onBoot(5, true, false, 8) == 0);   // outra versão: o travamento era dela
  CHECK(onBoot(5, false, false, 8) == 0);
  CHECK(onBoot(255, true, false, 8) == 0);
  for (unsigned l = 0; l < 256; ++l) {
    for (unsigned mx = 0; mx < 256; mx += 5) {
      const uint8_t a = onBoot(static_cast<uint8_t>(l), true, true, static_cast<uint8_t>(mx));
      const uint8_t b = onBoot(static_cast<uint8_t>(l), false, true, static_cast<uint8_t>(mx));
      CHECK(a <= mx && b <= mx);
      CHECK(a >= b && a - b <= 1);
      CHECK(b == (l > mx ? mx : l));
    }
  }
}

static void testAlertOn() {
  CHECK(!alertOn(0, 5));
  CHECK(!alertOn(4, 5));
  CHECK(alertOn(5, 5));
  CHECK(alertOn(8, 5));
  CHECK(!alertOn(255, 0));  // limite 0 = sem alerta
}

static void testLeak() {
  CHECK(leaksDue(0, 1000) == 0);
  CHECK(leaksDue(999, 1000) == 0);
  CHECK(leaksDue(1000, 1000) == 1);
  CHECK(leaksDue(2999, 1000) == 2);
  CHECK(leaksDue(123456, 0) == 0);                              // vazamento desligado
  CHECK(leaksDue(0xFFFFFFFFFFFFFFFFULL, 1) == 0xFFFFFFFFU);     // não estoura
  CHECK(leaksDue(0x100000000ULL, 1) == 0xFFFFFFFFU);            // 2^32 furos: satura, não volta a zero
  CHECK(leaksDue(49ULL * 24ULL * HORA_MS, CRASH_SLOW_LEAK_MS) == 98);  // depois dos 49,7 dias do millis()
  uint32_t done = 0;
  CHECK(afterLeak(5, 0, done) == 5 && done == 0);
  CHECK(afterLeak(5, 1, done) == 4 && done == 1);
  CHECK(afterLeak(4, 1, done) == 4 && done == 1);   // o mesmo furo não tira duas vezes
  CHECK(afterLeak(4, 3, done) == 2 && done == 3);   // dois furos de uma vez (laço atrasado)
  CHECK(afterLeak(2, 10, done) == 0 && done == 10); // não passa de zero e não guarda crédito
  done = 7;
  CHECK(afterLeak(3, 5, done) == 3 && done == 7);   // "due" menor que "done" não mexe em nada
  for (unsigned l = 0; l <= 8; ++l) {
    for (uint32_t due = 0; due < 12; ++due) {
      for (uint32_t d0 = 0; d0 < 12; ++d0) {
        uint32_t d = d0;
        const uint8_t r = afterLeak(static_cast<uint8_t>(l), due, d);
        const uint32_t falta = due > d0 ? due - d0 : 0;
        CHECK(r == (l > falta ? l - falta : 0));
        CHECK(d == (due > d0 ? due : d0));
      }
    }
  }
}

// ------------------------------- cenários de uso -------------------------------
// Trava sempre depois de `intervalo` de uso, por `dias` dias. Devolve em qual travamento o alerta ligou (0 = nunca).
static unsigned travaACada(Estacao& e, uint64_t intervaloMs, unsigned dias) {
  unsigned ligouEm = 0, n = 0;
  uint64_t total = 0;
  e.boot(false);
  while (total < dias * 24ULL * HORA_MS) {
    e.usar(intervaloMs);
    total += intervaloMs;
    e.boot(true);
    n++;
    CHECK(e.level <= CRASH_SLOW_MAX_LEVEL);
    if (e.alerta() && ligouEm == 0) ligouEm = n;
    if (ligouEm != 0 && intervaloMs < CRASH_SLOW_LEAK_MS) CHECK(e.alerta());  // enquanto trava, o alerta fica
  }
  return ligouEm;
}

static void testTravaDeTemposEmTempos() {
  // o caso do achado: trava a cada 11 min (a série rápida, de 10 min, zera antes e nunca vê)
  const uint64_t lentos[] = {11 * MIN_MS, 20 * MIN_MS, HORA_MS, 3 * HORA_MS, 6 * HORA_MS, 11 * HORA_MS,
                             CRASH_SLOW_LEAK_MS - MIN_MS};
  for (uint64_t iv : lentos) {
    Estacao e;
    const unsigned em = travaACada(e, iv, 30);
    CHECK(em == CRASH_SLOW_ALERT_LEVEL);  // liga exatamente no 5º travamento
    CHECK(e.level == CRASH_SLOW_MAX_LEVEL);
  }
  // também vê o laço rápido (1 min), que o FW-04 já trata com o modo seguro
  {
    Estacao e;
    CHECK(travaACada(e, MIN_MS, 1) == CRASH_SLOW_ALERT_LEVEL);
  }
  // travamento raro (um a cada 12 h ou mais de uso): o furo tira o que o travamento pôs; sem alerta
  const uint64_t raros[] = {CRASH_SLOW_LEAK_MS, CRASH_SLOW_LEAK_MS + MIN_MS, 24 * HORA_MS, 72 * HORA_MS};
  for (uint64_t iv : raros) {
    Estacao e;
    CHECK(travaACada(e, iv, 60) == 0);
    CHECK(e.level <= 1);
  }
}

static void testSaudavelNuncaAlerta() {
  // 1 ano ligada, com falta de luz e reinícios controlados (não anormais) em intervalos variados
  Estacao e;
  e.boot(false);
  uint64_t x = 88172645463325252ULL;
  for (int i = 0; i < 2000; ++i) {
    x ^= x << 13; x ^= x >> 7; x ^= x << 17;
    e.usar((x % (30 * HORA_MS)) + 1);
    e.boot(false);
    CHECK(e.level == 0 && !e.alerta());
  }
  CHECK(e.nvsWrites == 1);  // só a versão, uma vez: estação saudável não gasta a NVS
}

static void testAlertaSaiSozinho() {
  Estacao e;
  travaACada(e, 20 * MIN_MS, 1);
  CHECK(e.level == CRASH_SLOW_MAX_LEVEL && e.alerta());
  // parou de travar (por exemplo, o defeito era um cabo): uso contínuo
  const unsigned furosAteSair = CRASH_SLOW_MAX_LEVEL - CRASH_SLOW_ALERT_LEVEL + 1U;
  e.usar(furosAteSair * static_cast<uint64_t>(CRASH_SLOW_LEAK_MS) - MIN_MS);
  CHECK(e.alerta());
  e.usar(MIN_MS);
  CHECK(!e.alerta() && e.level == CRASH_SLOW_ALERT_LEVEL - 1U);
  e.usar((CRASH_SLOW_ALERT_LEVEL - 1U) * static_cast<uint64_t>(CRASH_SLOW_LEAK_MS));
  CHECK(e.level == 0 && e.nvsLevel == 0);
  const unsigned w = e.nvsWrites;
  e.usar(30ULL * 24ULL * HORA_MS);  // um mês estável: nenhuma gravação a mais
  CHECK(e.nvsWrites == w && e.level == 0);
}

static void testQuedaDeEnergiaNaoTiraNemPoe() {
  // nível 3 e a luz cai a cada 11 h: o uso nunca chega às 12 h seguidas, o nível fica onde está
  Estacao e;
  e.boot(false);
  for (int i = 0; i < 3; ++i) { e.usar(HORA_MS); e.boot(true); }
  CHECK(e.level == 3);
  for (int i = 0; i < 50; ++i) { e.usar(11 * HORA_MS); e.boot(false); CHECK(e.level == 3); }
  e.usar(12 * HORA_MS);
  CHECK(e.level == 2);
  e.boot(false);            // o que já vazou fica gravado
  CHECK(e.level == 2);
}

static void testVersaoNovaComecaDoZero() {
  Estacao e;
  travaACada(e, 30 * MIN_MS, 1);
  CHECK(e.alerta());
  e.fw = "5.35.3";
  e.boot(false);             // OTA: reinício pedido
  CHECK(e.level == 0 && !e.alerta() && e.nvsLevel == 0);
  CHECK(std::strcmp(e.nvsVer, "5.35.3") == 0);
  // a versão nova trava no 1º boot e o bootloader volta para a antiga com motivo "panic":
  e.usar(MIN_MS);
  e.boot(true);
  CHECK(e.level == 1);
  e.fw = "5.35.2";
  e.boot(true);              // o travamento era da 5.35.3, não conta para a 5.35.2
  CHECK(e.level == 0);
  // 1º boot depois de atualizar de uma versão que não tinha a chave (5.35.1): começa em zero
  Estacao n;
  n.boot(true);
  CHECK(n.level == 0 && std::strcmp(n.nvsVer, "5.35.2") == 0);
  n.usar(MIN_MS);
  n.boot(true);
  CHECK(n.level == 1);
}

static void testNvsEstragada() {
  Estacao e;
  std::snprintf(e.nvsVer, sizeof(e.nvsVer), "%s", e.fw);
  e.nvsLevel = 0xFF;
  e.boot(false);
  CHECK(e.level == CRASH_SLOW_MAX_LEVEL && e.nvsLevel == CRASH_SLOW_MAX_LEVEL);
  e.usar(static_cast<uint64_t>(CRASH_SLOW_MAX_LEVEL) * CRASH_SLOW_LEAK_MS);
  CHECK(e.level == 0);  // some em tempo limitado
}

// Sequências ao acaso: invariantes que valem sempre.
static void testAoAcaso() {
  uint64_t x = 0x9E3779B97F4A7C15ULL;
  for (int rodada = 0; rodada < 400; ++rodada) {
    Estacao e;
    e.boot(false);
    for (int i = 0; i < 300; ++i) {
      x ^= x << 13; x ^= x >> 7; x ^= x << 17;
      const uint8_t antes = e.level;
      const unsigned op = static_cast<unsigned>(x % 10);
      if (op < 5) {
        const uint64_t ms = (x >> 8) % (20 * HORA_MS);
        const uint64_t upAntes = e.uptimeMs;
        e.usar(ms);
        CHECK(e.level <= antes);  // usar nunca aumenta
        const uint64_t furos = (upAntes + ms) / CRASH_SLOW_LEAK_MS - upAntes / CRASH_SLOW_LEAK_MS;
        CHECK(static_cast<uint64_t>(antes - e.level) == (antes > furos ? furos : static_cast<uint64_t>(antes)));
      } else if (op < 8) {
        e.boot(true);
        CHECK(e.level == (antes < CRASH_SLOW_MAX_LEVEL ? antes + 1 : CRASH_SLOW_MAX_LEVEL));
      } else if (op < 9) {
        e.boot(false);
        CHECK(e.level == antes);
      } else {
        e.fw = (std::strcmp(e.fw, "5.35.2") == 0) ? "5.35.3" : "5.35.2";
        e.boot((x >> 20) & 1U);
        CHECK(e.level == 0);
      }
      CHECK(e.level <= CRASH_SLOW_MAX_LEVEL);
      CHECK(e.level == e.nvsLevel);  // RAM e NVS andam juntas
      CHECK(e.alerta() == (e.level >= CRASH_SLOW_ALERT_LEVEL));
    }
  }
}

static void testConstantes() {
  CHECK(CRASH_SLOW_ALERT_LEVEL > CRASH_LOOP_THRESHOLD);
  CHECK(CRASH_SLOW_MAX_LEVEL >= CRASH_SLOW_ALERT_LEVEL);
  CHECK(CRASH_SLOW_LEAK_MS > CRASH_STREAK_CLEAR_MS);
  CHECK(std::strlen(K_CRASH_SLOW) <= 15 && std::strlen(K_CRASH_SLOW_V) <= 15);  // limite de nome da NVS
  CHECK(std::strcmp(K_CRASH_SLOW, K_CRASH_STREAK) != 0 && std::strcmp(K_CRASH_SLOW, K_CRASH_SLOW_V) != 0);
}

int main() {
  testOnBoot();
  testAlertOn();
  testLeak();
  testTravaDeTemposEmTempos();
  testSaudavelNuncaAlerta();
  testAlertaSaiSozinho();
  testQuedaDeEnergiaNaoTiraNemPoe();
  testVersaoNovaComecaDoZero();
  testNvsEstragada();
  testAoAcaso();
  testConstantes();
  if (g_fail) {
    std::printf("crash_slow: %d FALHA(S), %lld ok\n", g_fail, g_pass);
    return 1;
  }
  std::printf("crash_slow: %lld verificacoes OK\n", g_pass);
  return 0;
}
