// =====================================================================================
// v5.30.5 (FW-LOG-3): testes nativos (PC) do resumo de log de quedas longas de rede.
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -I../include net_log_host_test.cpp -o t && ./t
// Cenário real (08/12 01:09–01:22Z, roteador desligado ~12 min): 24 reinícios do rádio = 24 linhas
// "Reiniciando rádio" + 24 "[BACKOFF]" + 24 "Sem sessão MQTT". Agora: 3 linhas + resumos.
// =====================================================================================
#include "core/log_gate.h"
#include <cstdio>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)
using namespace loggate;

static void testRajadaDepoisResumo() {
  Gate g; uint32_t om = 99;
  CHECK(hit(g, 0, 3, 300000, om) && om == 0);
  CHECK(hit(g, 30000, 3, 300000, om) && om == 0);
  CHECK(hit(g, 60000, 3, 300000, om) && om == 0);      // 3 primeiros um a um
  CHECK(!hit(g, 90000, 3, 300000, om));                  // 4o: sem linha
  CHECK(!hit(g, 359999, 3, 300000, om));                 // ainda dentro dos 5 min da última linha
  CHECK(hit(g, 360000, 3, 300000, om) && om == 2);       // resumo: 2 eventos sem linha
  CHECK(g.total == 6);
  CHECK(reset(g) == 6);
  CHECK(g.total == 0 && g.suppressed == 0);
  CHECK(hit(g, 400000, 3, 300000, om) && om == 0);       // queda nova: um a um de novo
}

static void testQuedaReal12min() {
  // reinícios a cada ~30 s por 12 min (24), como na bancada
  Gate g; uint32_t om = 0; int linhas = 0; uint32_t somaOmitidos = 0;
  for (uint32_t t = 0; t < 720000; t += 30000) if (hit(g, t, 3, 300000, om)) { linhas++; somaOmitidos += om; }
  CHECK(g.total == 24);
  CHECK(linhas == 5);                                     // 3 + resumos aos 5 e 10 min (aprox.)
  CHECK(somaOmitidos + static_cast<uint32_t>(linhas) + g.suppressed == 24);  // nada some da conta
}

static void testEstouroDoMillis() {
  Gate g; uint32_t om = 0;
  for (int i = 0; i < 3; i++) hit(g, 0xFFFFFF00u, 3, 1000, om);
  CHECK(!hit(g, 0xFFFFFFF0u, 3, 1000, om));
  CHECK(hit(g, 0x00000300u, 3, 1000, om) && om == 1);    // 1024 ms depois, atravessando o estouro
}

static void testSupervisor() {
  CHECK(supervisorEveryMs(30000, 30000, 120000, 300000) == 30000);
  CHECK(supervisorEveryMs(119999, 30000, 120000, 300000) == 30000);
  CHECK(supervisorEveryMs(120000, 30000, 120000, 300000) == 300000);
  // 12 min de queda: avisos aos 30, 60 e 90 s e depois a cada 5 min (390, 690 s) = 5 (antes 24)
  uint32_t last = 0; int n = 0;
  for (uint32_t off = 30000; off <= 720000; off += 1000) {
    if (last == 0 || off - last >= supervisorEveryMs(off, 30000, 120000, 300000)) { last = off; n++; }
  }
  CHECK(n == 5);
}

int main() {
  testRajadaDepoisResumo();
  testQuedaReal12min();
  testEstouroDoMillis();
  testSupervisor();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail == 0 ? 0 : 1;
}
