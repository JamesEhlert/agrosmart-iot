// =====================================================================================
// TA-19 (SOIL-SAT-01 / SOIL-DIAG-01): testes nativos (PC) da classificação da leitura do solo.
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -I../include soil_reading_host_test.cpp -o t && ./t
// Cenário real (10/12 18:07–19:06Z, sensor fora da terra): raw 4095 no ar = "CABO/ADC"; na mão
// 1303–2911 sem falha. A falha do solo faz o agendador pular a rega, então os limites e a regra
// "sem trava" ficam presos por teste.
// =====================================================================================
#include "core/soil_reading.h"
#include <cstdio>
#include <cstring>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)
using namespace soilread;

static constexpr int MINV = 100, MAXV = 4080, DELTA = 100;

// Cópia da conta do map() do Arduino (núcleos 2.x e 3.x) + constrain: a porcentagem não pode mudar.
static int arduinoMapConstrain(int raw, int dry, int wet) {
  const long run = static_cast<long>(wet) - dry;
  const long v = (static_cast<long>(raw) - dry) * 100L / run;
  return static_cast<int>(v < 0 ? 0 : (v > 100 ? 100 : v));
}

static void testLimites() {
  CHECK(classify(99, MINV, MAXV) == Low);
  CHECK(classify(100, MINV, MAXV) == Ok);
  CHECK(classify(4080, MINV, MAXV) == Ok);
  CHECK(classify(4081, MINV, MAXV) == High);
  CHECK(classify(0, MINV, MAXV) == Low);
  CHECK(classify(4095, MINV, MAXV) == High);
  CHECK(classify(-5, MINV, MAXV) == Low);
  CHECK(kindLabel(Ok) == nullptr);
  CHECK(std::strcmp(kindLabel(Low), "low") == 0);
  CHECK(std::strcmp(kindLabel(High), "high") == 0);
}

static void testLeituraBoaNaoRele() {
  int rr[3] = {0, 0, 0};
  Result r = confirm(2314, rr, 3, MINV, MAXV);          // releituras nem deveriam existir
  CHECK(r.kind == Ok && r.raw == 2314 && r.rereads == 0);
  r = confirm(2314, nullptr, 0, MINV, MAXV);
  CHECK(r.kind == Ok && r.raw == 2314);
}

static void testSaturadoConfirmado() {
  int rr[3] = {4095, 4095, 4090};
  Result r = confirm(4095, rr, 3, MINV, MAXV);          // bancada 10/12 18:59:48Z
  CHECK(r.kind == High && r.raw == 4095 && r.rereads == 3);
}

static void testCaboSoltoConfirmado() {
  int rr[3] = {0, 3, 12};
  Result r = confirm(7, rr, 3, MINV, MAXV);
  CHECK(r.kind == Low && r.raw == 0);
}

static void testPicoIsoladoNaoViraFalha() {
  int rr[3] = {3557, 3541, 3560};
  Result r = confirm(4095, rr, 3, MINV, MAXV);          // 1 leitura no teto, as outras boas
  CHECK(r.kind == Ok && r.raw == 3557);                 // mediana das boas
  int rr2[3] = {4095, 3541, 4095};
  r = confirm(4095, rr2, 3, MINV, MAXV);                // uma única boa já basta
  CHECK(r.kind == Ok && r.raw == 3541);
  int rr3[3] = {0, 1850, 0};
  r = confirm(0, rr3, 3, MINV, MAXV);
  CHECK(r.kind == Ok && r.raw == 1850);
}

static void testMisturaAltaBaixa() {
  int rr[3] = {0, 0, 4095};                             // mau contato: maioria baixa
  Result r = confirm(4095, rr, 3, MINV, MAXV);
  CHECK(r.kind != Ok);                                  // nenhuma boa = falha, sempre
  int rr2[3] = {0, 0, 0};
  r = confirm(4095, rr2, 3, MINV, MAXV);
  CHECK(r.kind == Low && r.raw == 0);
  int rr3[1] = {0};                                     // empate 1 x 1: vale a mais recente
  r = confirm(4095, rr3, 1, MINV, MAXV);
  CHECK(r.kind == Low && r.raw == 0);
  int rr4[1] = {4095};
  r = confirm(0, rr4, 1, MINV, MAXV);
  CHECK(r.kind == High && r.raw == 4095);
}

static void testSemReleituraFalhaNaHora() {
  Result r = confirm(4095, nullptr, 0, MINV, MAXV);     // falha "fechada": sem releitura, é falha
  CHECK(r.kind == High && r.raw == 4095 && r.rereads == 0);
  r = confirm(0, nullptr, 0, MINV, MAXV);
  CHECK(r.kind == Low);
}

static void testLimiteDeReleituras() {
  int rr[8] = {4095, 4095, 4095, 4095, 4095, 2000, 2000, 2000};
  Result r = confirm(4095, rr, 8, MINV, MAXV);          // só as MAX_REREADS primeiras contam
  CHECK(r.kind == High && r.rereads == MAX_REREADS);
}

static void testSemTravaEntrePacotes() {
  int alto[3] = {4095, 4095, 4095};
  Result a = confirm(4095, alto, 3, MINV, MAXV);
  Result b = confirm(2594, nullptr, 0, MINV, MAXV);     // pacote seguinte: função sem estado
  CHECK(a.kind == High && b.kind == Ok && b.raw == 2594);
}

static void testPorcentagemIgualAoMap() {
  CHECK(percent(3000, 3000, 1200, DELTA) == 0);
  CHECK(percent(1200, 3000, 1200, DELTA) == 100);
  CHECK(percent(1303, 3000, 1200, DELTA) == 94);        // bancada 19:01:13Z
  CHECK(percent(2911, 3000, 1200, DELTA) == 4);         // bancada 19:02:52Z
  CHECK(percent(3557, 3000, 1200, DELTA) == 0);         // acima do seco = 0 %
  CHECK(percent(500, 3000, 1200, DELTA) == 100);        // abaixo do molhado = 100 %
  const int cal[4][2] = {{3000, 1200}, {2800, 1100}, {4080, 100}, {2300, 2200}};
  for (auto& c : cal)
    for (int raw = 100; raw <= 4080; raw += 7)
      CHECK(percent(raw, c[0], c[1], DELTA) == arduinoMapConstrain(raw, c[0], c[1]));
}

static void testCalibracaoInvalidaUsaPadrao() {
  CHECK(percent(2100, 1500, 1500, DELTA) == percent(2100, 3000, 1200, DELTA));  // sem divisão por zero
  CHECK(percent(2100, 1200, 3000, DELTA) == percent(2100, 3000, 1200, DELTA));  // invertida
  CHECK(percent(2100, 2000, 1950, DELTA) == percent(2100, 3000, 1200, DELTA));  // margem < 100
}

int main() {
  testLimites();
  testLeituraBoaNaoRele();
  testSaturadoConfirmado();
  testCaboSoltoConfirmado();
  testPicoIsoladoNaoViraFalha();
  testMisturaAltaBaixa();
  testSemReleituraFalhaNaHora();
  testLimiteDeReleituras();
  testSemTravaEntrePacotes();
  testPorcentagemIgualAoMap();
  testCalibracaoInvalidaUsaPadrao();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail == 0 ? 0 : 1;
}
