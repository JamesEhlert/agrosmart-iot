// =====================================================================================
// v5.27.0: testes nativos (PC) da lógica pura dos botões e do display.
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -I../include local_input_host_test.cpp -o t && ./t
// Não faz parte do build da placa (fica fora de src/ e test/).
// =====================================================================================
#include "core/local_input.h"
#include <cstdio>
#include <cstring>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

using namespace agrobtn;
static const Config kIrr{30, 1000, 10000, 1000};
static const Config kDisp{30, 0, 10000, 1000};

// Roda o botão de t0 até t1 (passo 10 ms) com a leitura fixa; devolve os eventos em ordem.
static int run(Button& b, bool raw, uint32_t& t, uint32_t untilMs, Event* out, int cap) {
  int n = 0;
  for (; t < untilMs; t += 10) {
    Event e = b.update(raw, t);
    if (e != None && n < cap) out[n++] = e;
  }
  return n;
}

static void testTapAndHold() {
  Button b(kIrr); uint32_t t = 0; Event ev[8];
  b.begin(false, t);
  int n = run(b, true, t, 20, ev, 8);           // 20 ms: ainda no anti-repique
  CHECK(n == 0);
  n = run(b, true, t, 900, ev, 8);              // aperto válido, sem chegar a 1 s
  CHECK(n == 1 && ev[0] == PressEdge);
  n = run(b, false, t, 1000, ev, 8);            // soltou antes de 1 s
  CHECK(n == 1 && ev[0] == Released);
  n = run(b, true, t, 2200, ev, 8);             // segurou mais de 1 s
  CHECK(n == 2 && ev[0] == PressEdge && ev[1] == HoldReached);
  n = run(b, true, t, 5000, ev, 8);             // continua segurando: Hold não repete
  CHECK(n == 0);
  n = run(b, false, t, 5200, ev, 8);
  CHECK(n == 1 && ev[0] == Released);
}

static void testBounceIgnored() {
  Button b(kDisp); uint32_t t = 0;
  b.begin(false, t);
  int edges = 0;
  for (int i = 0; i < 20; ++i, t += 10) if (b.update(i % 2 == 0, t) == PressEdge) ++edges;  // repique de 10 ms
  CHECK(edges == 0);
}

static void testStuckAtBoot() {
  Button b(kIrr); uint32_t t = 0; Event ev[8];
  b.begin(true, t);                              // já apertado ao ligar
  int n = run(b, true, t, 5000, ev, 8);
  CHECK(n == 0);                                 // nunca vale como aperto nem "segurar"
  n = run(b, true, t, 10100, ev, 8);
  CHECK(n == 1 && ev[0] == StuckDetected && b.stuck());
  n = run(b, false, t, 10500, ev, 8);
  CHECK(n == 0 && b.stuck());                    // solto há pouco: continua travado
  n = run(b, false, t, 11700, ev, 8);
  CHECK(n == 1 && ev[0] == StuckCleared && !b.stuck() && b.armed());
  n = run(b, true, t, 13000, ev, 8);
  CHECK(n == 2 && ev[0] == PressEdge && ev[1] == HoldReached);  // volta a funcionar
}

static void testBootPressedThenReleased() {
  Button b(kIrr); uint32_t t = 0; Event ev[8];
  b.begin(true, t);
  int n = run(b, true, t, 3000, ev, 8);
  CHECK(n == 0);
  n = run(b, false, t, 3100, ev, 8);
  CHECK(n == 0 && b.armed() && !b.stuck());      // soltou: passa a valer, sem evento
  n = run(b, true, t, 3300, ev, 8);
  CHECK(n == 1 && ev[0] == PressEdge);
}

static void testStuckDuringUse() {
  Button b(kIrr); uint32_t t = 0; Event ev[8];
  b.begin(false, t);
  int n = run(b, true, t, 10200, ev, 8);
  CHECK(n == 3 && ev[0] == PressEdge && ev[1] == HoldReached && ev[2] == StuckDetected);
  n = run(b, false, t, 10300, ev, 8);
  CHECK(n == 0);                                 // soltar o travado não gera Released
  n = run(b, true, t, 10600, ev, 8);
  CHECK(n == 0);                                 // apertado antes de rearmar: ignorado
}

static void testWrap() {
  Button b(kIrr); uint32_t t = 0xFFFFFF00u; Event ev[8];
  b.begin(false, t);
  uint32_t end = t + 1500;                       // passa por zero
  int n = 0;
  for (; t != end; t += 10) { Event e = b.update(true, t); if (e != None && n < 8) ev[n++] = e; }
  CHECK(n == 2 && ev[0] == PressEdge && ev[1] == HoldReached);
}

static void testDisplayDefaultOff() {
  agrodisp::Model m; uint32_t t = 1000;
  m.begin(false, t, 60000);
  CHECK(m.isOn(t) && m.leftS(t) == 60);          // boot: 60 s aceso
  CHECK(!m.isOn(t + 60000));                     // depois volta ao padrão (apagado)
  t += 70000;
  CHECK(m.tap(t, 300000) == agrodisp::TurnedOn && m.isOn(t) && m.leftS(t) == 300);
  CHECK(m.tap(t + 1000, 300000) == agrodisp::TurnedOff && !m.isOn(t + 1000));
  m.setOnFor(t, 1800000);
  CHECK(m.leftS(t) == 1800);
  CHECK(!m.isOn(t + 1800000));
  m.setOnFor(t, 5000); m.turnOff();
  CHECK(!m.isOn(t) && m.leftS(t) == 0);
}

static void testDisplayDefaultOn() {
  agrodisp::Model m; uint32_t t = 0;
  m.begin(true, t, 60000);
  CHECK(m.isOn(t) && m.leftS(t) == 0);           // sempre ligado: sem contagem
  CHECK(m.tap(t, 300000) == agrodisp::TurnedOff && !m.isOn(t + 999999));  // apagado até nova ação
  CHECK(m.tap(t + 1, 300000) == agrodisp::TurnedOn && m.isOn(t + 1) && m.leftS(t + 1) == 0);
  m.setDefault(false);
  CHECK(!m.isOn(t));
  m.setDefault(true);
  CHECK(m.isOn(t));
}

static void testDisplayWrap() {
  agrodisp::Model m; uint32_t t = 0xFFFFF000u;
  m.begin(false, t, 0);
  CHECK(!m.isOn(t));
  m.setOnFor(t, 10000);
  CHECK(m.isOn(t + 5000) && m.leftS(t + 5000) == 5);
  CHECK(!m.isOn(t + 10000));
}

static void testLocalIds() {
  char id[48];
  CHECK(agrolocal::makeEventId(id, sizeof(id), "0123456789ABCDEF", 7, "on") && strcmp(id, "loc-0123456789ABCDEF-7-on") == 0);
  CHECK(agrolocal::makeEventId(id, sizeof(id), "0123456789ABCDEF", 4294967295u, "disp") && strlen(id) < 48);
  char tiny[8];
  // v5.34.1 (FW-BUILD-GCC15-01): tamanho "volatile" para o compilador não ver a truncagem (proposital aqui)
  // em tempo de compilação; alguns GCC 15 com -O1 transformam isso em erro de -Werror=format-truncation.
  volatile size_t tinySz = sizeof(tiny);
  CHECK(!agrolocal::makeEventId(tiny, tinySz, "0123456789ABCDEF", 1, "on"));
  CHECK(agrolocal::isLocalPrefix("loc-x") && agrolocal::isLocalPrefix("LOC-x") && !agrolocal::isLocalPrefix("cmd-loc-"));
  CHECK(!agrolocal::isLocalPrefix("lo") && !agrolocal::isLocalPrefix(nullptr));
  CHECK(agrolocal::parseDisplayMode("on") == agrolocal::ModeOn);
  CHECK(agrolocal::parseDisplayMode("default_off") == agrolocal::ModeDefaultOff);
  CHECK(agrolocal::parseDisplayMode("ON") == agrolocal::ModeInvalid);
  CHECK(agrolocal::validDisplayMinutes(1) && agrolocal::validDisplayMinutes(120) && !agrolocal::validDisplayMinutes(0) && !agrolocal::validDisplayMinutes(121));
  CHECK(agrolocal::validBtnMinutes(15) && !agrolocal::validBtnMinutes(16) && !agrolocal::validBtnMinutes(-1));
}

int main() {
  testTapAndHold();
  testBounceIgnored();
  testStuckAtBoot();
  testBootPressedThenReleased();
  testStuckDuringUse();
  testWrap();
  testDisplayDefaultOff();
  testDisplayDefaultOn();
  testDisplayWrap();
  testLocalIds();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
