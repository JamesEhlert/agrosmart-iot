// =====================================================================================
// v5.33.0 (FW-TEL-RAM-01): testes nativos (PC) da guarda de leituras enviadas DIRETO (cartão fora).
// Cenário real de 12/12 (teste da fila): cartão arrancado -> leitura seq 258023 enviada direto com
// "publish OK" -> roteador cai 7 s depois -> a leitura sumiu. Com a guarda ela volta para a fila.
// Compilar: g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/tel_live_ring_host_test.cpp -o t && ./t
// =====================================================================================
#include "core/tel_live_ring.h"
#include <cstdio>
#include <vector>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

struct Leitura { uint32_t seq; };
static const uint32_t JANELA = 135000u;  // TEL_CONFIRM_MS

// Simula o laço da task de rede: tick decide confirmar ou devolver.
template <size_t N>
static std::vector<uint32_t> tick(telring::LiveRing<Leitura, N>& r, bool live, uint32_t sess, uint32_t now) {
  std::vector<uint32_t> devolvidas;
  if (r.size() == 0) return devolvidas;
  if (!live || r.hasOtherSession(sess)) {
    for (size_t i = 0; i < r.size(); i++) devolvidas.push_back(r.at(i).seq);
    r.clear();
    return devolvidas;
  }
  r.confirm(now, sess, JANELA);
  return devolvidas;
}

static void testCenario12De12() {
  telring::LiveRing<Leitura, 12> r;
  // 00:34:23 seq 258023 enviada direto na sessão 7; 6 s depois o Wi-Fi cai
  r.push({258023}, 1000u, 7, nullptr);
  CHECK(tick(r, true, 7, 5000u).empty());
  CHECK(r.size() == 1);
  auto v = tick(r, false, 7, 7000u);
  CHECK(v.size() == 1 && v[0] == 258023u);  // volta para a fila: não se perde
  CHECK(r.size() == 0);
}

static void testConfirmaDepoisDaJanela() {
  telring::LiveRing<Leitura, 12> r;
  r.push({1}, 0u, 3, nullptr);
  r.push({2}, 30000u, 3, nullptr);
  CHECK(tick(r, true, 3, JANELA - 1).empty());
  CHECK(r.size() == 2);                       // ainda nada confirmado
  tick(r, true, 3, JANELA);
  CHECK(r.size() == 1 && r.at(0).seq == 2);   // a 1 confirmou, a 2 espera
  tick(r, true, 3, JANELA + 30000u);
  CHECK(r.size() == 0);
}

static void testSessaoNovaDevolve() {
  // a conexão caiu e voltou entre dois ticks (reconexão rápida): sessão diferente = não confirma
  telring::LiveRing<Leitura, 12> r;
  r.push({10}, 0u, 4, nullptr);
  auto v = tick(r, true, 5, JANELA + 1);
  CHECK(v.size() == 1 && v[0] == 10u);
  CHECK(r.size() == 0);
}

static void testOrdemMaisAntigaPrimeiro() {
  telring::LiveRing<Leitura, 12> r;
  for (uint32_t s = 1; s <= 5; s++) r.push({s}, s * 1000u, 1, nullptr);
  auto v = tick(r, false, 1, 9000u);
  CHECK(v.size() == 5);
  bool crescente = true;
  for (size_t i = 1; i < v.size(); i++) crescente = crescente && v[i] > v[i - 1];
  CHECK(crescente);
}

static void testCheiaDescartaAMaisAntiga() {
  telring::LiveRing<Leitura, 3> r;
  Leitura fora{0};
  CHECK(!r.push({1}, 0u, 1, &fora));
  CHECK(!r.push({2}, 1u, 1, &fora));
  CHECK(!r.push({3}, 2u, 1, &fora));
  CHECK(r.push({4}, 3u, 1, &fora));
  CHECK(fora.seq == 1);
  CHECK(r.size() == 3 && r.at(0).seq == 2 && r.at(2).seq == 4);
  CHECK(r.capacity() == 3);
}

static void testViradaDoMillis() {
  telring::LiveRing<Leitura, 12> r;
  const uint32_t quase = 0xFFFFFFFFu - 10000u;
  r.push({7}, quase, 2, nullptr);
  tick(r, true, 2, 50000u);                    // passaram ~60 s pela virada: ainda não
  CHECK(r.size() == 1);
  tick(r, true, 2, JANELA);                    // passaram ~145 s: confirma
  CHECK(r.size() == 0);
}

static void testVaziaNaoFazNada() {
  telring::LiveRing<Leitura, 12> r;
  CHECK(tick(r, false, 1, 0u).empty());
  CHECK(r.confirm(1000000u, 1, JANELA) == 0);
  CHECK(!r.hasOtherSession(99));
}

int main() {
  testCenario12De12();
  testConfirmaDepoisDaJanela();
  testSessaoNovaDevolve();
  testOrdemMaisAntigaPrimeiro();
  testCheiaDescartaAMaisAntiga();
  testViradaDoMillis();
  testVaziaNaoFazNada();
  std::printf("tel_live_ring: %d verificacoes OK, %d falha(s)\n", g_pass, g_fail);
  return g_fail == 0 ? 0 : 1;
}
