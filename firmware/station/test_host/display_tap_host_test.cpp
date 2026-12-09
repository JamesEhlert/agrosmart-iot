// =====================================================================================
// v5.30.4 (FW-BTN-2 + FW-ACK-8): testes nativos (PC) da proteção do botão do display.
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -I../include display_tap_host_test.cpp -o t && ./t
// Não faz parte do build da placa (fica fora de src/ e test/).
//
// Cenário real de 07/12 22:10Z: ~110 apertos em 100 s viraram ~110 registros na NVS e no
// Firestore, e um aperto ficou sem registro ("vagas livres=3, mínimo=4").
// =====================================================================================
#include "core/display_tap_policy.h"
#include "core/durable_ack.h"
#include <cstdio>
#include <cstring>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

using namespace disptap;
static const LimiterConfig kCfg{400, 10, 60000, 30000};
static const BurstConfig kBurst{3000, 30000};

static void testIntervalo() {
  Limiter l(kCfg);
  CHECK(l.onPress(1000) == Accept);
  CHECK(l.onPress(1399) == IgnoreInterval);   // 399 ms: cedo demais
  CHECK(l.onPress(1400) == Accept);           // 400 ms exatos: vale
  CHECK(l.onPress(1500) == IgnoreInterval);
  CHECK(l.onPress(1799) == IgnoreInterval);   // o intervalo conta da última troca ACEITA
  CHECK(l.onPress(1800) == Accept);
  CHECK(l.inWindow() == 3);
}

static void testPausaAntiAbuso() {
  Limiter l(kCfg);
  uint32_t t = 10000;
  for (int i = 0; i < 10; i++, t += 500) CHECK(l.onPress(t) == Accept);  // 10 trocas em 4,5 s
  CHECK(l.onPress(t) == PauseStarted);         // a 11a em menos de 60 s: pausa
  CHECK(l.paused());
  CHECK(l.onPress(t + 500) == IgnorePaused);
  CHECK(l.onPress(t + 29999) == IgnorePaused); // 1 ms antes de acabar
  CHECK(l.pauseLeftMs(t + 29000) == 1000);
  CHECK(!l.tick(t + 29999));
  CHECK(l.tick(t + 30000));                    // acabou: avisa uma vez
  CHECK(!l.tick(t + 30001));
  CHECK(!l.paused());
  CHECK(l.inWindow() == 0);                    // cota inteira de volta
  CHECK(l.onPress(t + 30000) == Accept);       // ação local nunca bloqueada para sempre
}

static void testJanelaDesliza() {
  // 1 troca a cada 6 s (dentro do limite): nunca entra em pausa.
  Limiter l(kCfg);
  int pauses = 0;
  for (uint32_t t = 0; t < 10u * 60u * 1000u; t += 6000) if (l.onPress(t) != Accept) pauses++;
  CHECK(pauses == 0);
  // 10 trocas no começo da janela; a 11a, 60 s depois da 1a, já é permitida.
  Limiter m(kCfg);
  for (uint32_t i = 0; i < 10; i++) CHECK(m.onPress(1000 + i * 400) == Accept);
  CHECK(m.onPress(60999) == PauseStarted);     // a 1a (1000) ainda está na janela
  Limiter n(kCfg);
  for (uint32_t i = 0; i < 10; i++) CHECK(n.onPress(1000 + i * 400) == Accept);
  CHECK(n.onPress(61000) == Accept);           // a 1a saiu da janela
}

static void testEstouroDoMillis() {
  Limiter l(kCfg);
  CHECK(l.onPress(0xFFFFFF00u) == Accept);
  CHECK(l.onPress(0x00000010u) == IgnoreInterval);  // 272 ms depois, atravessando o estouro
  CHECK(l.onPress(0x00000090u) == Accept);          // 400 ms depois
  Burst b;
  b.addToggle(0xFFFFF000u, true, 300);
  CHECK(!b.ready(0xFFFFFBB7u, kBurst));            // 2,999 s depois do último aperto
  CHECK(b.ready(0x00000000u, kBurst));             // 4,096 s depois, atravessando o estouro
}

static void testRajadaUmRegistro() {
  // 30 apertos rápidos (a cada 150 ms, como na bancada): poucas trocas, 1 registro só.
  Limiter l(kCfg);
  Burst b;
  bool on = false;
  int records = 0, accepted = 0, ign = 0;
  uint32_t t = 5000;
  for (int i = 0; i < 30; i++, t += 150) {
    for (uint32_t x = t - 150; x < t; x += 20) if (b.ready(x, kBurst)) { records++; b.clear(); }
    Verdict v = l.onPress(t);
    if (v == Accept) { on = !on; b.addToggle(t, on, on ? 300 : 0); accepted++; }
    else { ign++; b.addIgnored(); }
  }
  for (uint32_t x = t; x < t + 10000; x += 20) if (b.ready(x, kBurst)) { records++; b.clear(); }
  CHECK(records == 1);
  CHECK(accepted == 10);                       // 0,4 s de intervalo em 4,5 s: 10 trocas
  CHECK(ign == 20);
}

static void testRajadaConteudo() {
  Burst b;
  CHECK(!b.open());
  b.addIgnored();                              // ignorado sem rajada aberta: não conta nela
  b.addToggle(1000, true, 300);
  b.addIgnored();
  b.addToggle(1600, false, 0);
  b.addToggle(9400, true, 300);
  CHECK(b.toggles() == 3);
  CHECK(b.ignoredPresses() == 1);
  CHECK(b.finalOn() && b.finalDurationS() == 300);
  CHECK(b.spanS() == 8);                       // 8,4 s arredondado
  CHECK(!b.ready(12399, kBurst));              // 2,999 s de silêncio
  CHECK(b.ready(12400, kBurst));               // 3 s
  CHECK(b.ageS(12400) == 3);
  b.clear();
  b.addIgnored();                              // depois de gravado: ignorado não muda o resumo antigo
  CHECK(!b.open() && b.ignoredPresses() == 1);
}

static void testRajadaLongaFechaEm30s() {
  // Trocas a cada 2,5 s (nunca 3 s de silêncio): fecha 30 s depois do primeiro aperto.
  Burst b;
  for (uint32_t t = 0; t <= 27500; t += 2500) b.addToggle(t, (t / 2500) % 2 == 0, 0);
  CHECK(!b.ready(29999, kBurst));
  CHECK(b.ready(30000, kBurst));
}

static void testEsperaVagaSomaNoMesmoRegistro() {
  // FW-ACK-8: sem vaga, o registro espera; apertos novos somam; o 1o horário fica.
  Burst b;
  b.addToggle(1000, true, 300);
  CHECK(b.ready(4000, kBurst));                // pronto, mas sem vaga: NÃO é limpo
  b.addToggle(20000, false, 0);                // apertou de novo enquanto esperava
  b.addIgnored();
  CHECK(b.toggles() == 2 && b.ignoredPresses() == 1);
  CHECK(!b.finalOn());
  CHECK(b.spanS() == 19);
  CHECK(b.ready(30999, kBurst) == true);       // 30 s desde o 1o: grava assim que houver vaga
}

static void testHorarioDoUltimoAperto() {
  CHECK(lastTapEpoch(1796700000u, true, 4) == 1796699996u);
  CHECK(lastTapEpoch(1796700000u, false, 4) == 0);       // sem relógio: 0 (o servidor data)
  CHECK(lastTapEpoch(3u, true, 4) == 0);
}

static void testSaturacao() {
  Burst b;
  for (uint32_t i = 0; i < 70000; i++) { b.addToggle(i, true, 0); b.addIgnored(); }
  CHECK(b.toggles() == 0xFFFF && b.ignoredPresses() == 0xFFFF);
  Burst c;
  c.addToggle(0, true, 0); c.addToggle(0xF0000000u, true, 0);
  CHECK(c.spanS() == 0xFFFF);
  Limiter big(LimiterConfig{400, 99, 60000, 30000});     // windowMax limitado a WINDOW_CAP
  uint32_t t = 0;
  unsigned acc = 0;
  for (int i = 0; i < 40; i++, t += 400) if (big.onPress(t) == Accept) acc++;
  CHECK(acc == WINDOW_CAP);
}

static void testResumoNoRegistro() {
  using namespace agroack;
  Record r{};
  strcpy(r.action, "display");
  r.timestamp = 1796700010u;
  BurstMeta m; m.toggles = 700; m.spanS = 259; m.ignored = 300; m.lastTapEpoch = 1796700006u;  // bytes altos != 0
  putBurstMeta(r, m);
  CHECK(r.reserved[0] == META_DISPLAY_BURST);
  CHECK(r.timestamp == 1796700006u);           // datado pelo último aperto
  BurstMeta g;
  CHECK(getBurstMeta(r, g));
  CHECK(g.toggles == 700 && g.spanS == 259 && g.ignored == 300 && g.lastTapEpoch == 1796700006u);
  Record sem{};                                // todos os outros registros: sem resumo
  strcpy(sem.action, "display");
  CHECK(!getBurstMeta(sem, g));
  Record off{};
  strcpy(off.action, "off");
  off.reserved[0] = META_DISPLAY_BURST; off.reserved[1] = 1;
  CHECK(!getBurstMeta(off, g));                // só vale para action=display
  Record semRelogio{};
  strcpy(semRelogio.action, "display");
  semRelogio.timestamp = 0;
  BurstMeta z; z.toggles = 1;
  putBurstMeta(semRelogio, z);
  CHECK(semRelogio.timestamp == 0);
  // O tamanho do registro (formato da NVS) não mudou.
  CHECK(sizeof(Record) == 432);
}

int main() {
  testIntervalo();
  testPausaAntiAbuso();
  testJanelaDesliza();
  testEstouroDoMillis();
  testRajadaUmRegistro();
  testRajadaConteudo();
  testRajadaLongaFechaEm30s();
  testEsperaVagaSomaNoMesmoRegistro();
  testHorarioDoUltimoAperto();
  testSaturacao();
  testResumoNoRegistro();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail == 0 ? 0 : 1;
}
