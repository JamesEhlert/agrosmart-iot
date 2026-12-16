// =====================================================================================
// v5.30.5 (FW-LOG-3): testes nativos (PC) do resumo de log de quedas longas de rede.
// v5.34.1: + FW-LOG-FLUSH-01 (linha do fim do envio do cartão) e FW-KEEPALIVE-01 (keepalive 30 s).
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -I../include net_log_host_test.cpp -o t && ./t
// Cenário real (08/12 01:09–01:22Z, roteador desligado ~12 min): 24 reinícios do rádio = 24 linhas
// "Reiniciando rádio" + 24 "[BACKOFF]" + 24 "Sem sessão MQTT". Agora: 3 linhas + resumos.
// =====================================================================================
#include "core/log_gate.h"
#include "config/app_config.h"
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

// v5.34.1 (FW-LOG-FLUSH-01): "[SD][FLUSH] fim" só em INF quando conta algo. TB-45 de 16/12: 1 h parada
// = 281,7 linhas/h (meta <= 30/h), 429 delas eram essa linha a cada 15 s, mesmo com sent=0.
static void testFlushFimSoQuandoContaAlgo() {
  CHECK(!flushEndIsInfo(0, false, 0));        // rodada vazia
  CHECK(flushEndIsInfo(1, false, 0));         // publish falhou
  CHECK(flushEndIsInfo(0, true, 0));          // erro de leitura do cartão
  CHECK(flushEndIsInfo(0, false, 1100));      // fila atrasada drenando (depois de uma queda)
  // 1 h parada: rodada a cada 15 s, leitura a cada 30 s (metade das rodadas envia 1 linha, fila zera)
  int inf = 0;
  int rodadas = 0;
  for (uint32_t t = 0; t < 3600000u; t += PENDING_FLUSH_EVERY_MS_DEFAULT) {
    rodadas++;
    if (flushEndIsInfo(0, false, 0)) inf++;  // enviou 0 ou 1 linha e a fila zerou
  }
  CHECK(rodadas == 240 && inf == 0);           // antes: 240 linhas INF por hora
  // orçamento do monitor parado (meta do TB-45 <= 30/h): heartbeat da presença a cada 5 min = 12/h
  const int heartbeatsPorHora = static_cast<int>(3600000u / PRESENCE_HEARTBEAT_EVERY_MS);
  CHECK(inf + heartbeatsPorHora <= 30);
  // depois de uma queda a fila drena em rodadas de até 30 linhas: o INF aparece só enquanto há atraso
  uint32_t pend = 40u * 1100u;  // ~40 leituras acumuladas
  int infDreno = 0;
  while (true) {
    const uint32_t lote = 30u * 1100u;
    pend = pend > lote ? pend - lote : 0;
    if (flushEndIsInfo(0, false, pend)) infDreno++;
    if (pend == 0) break;
  }
  CHECK(infDreno == 1);  // 1 rodada ainda com atraso; a que zera a fila já vai em DBG
}

// v5.34.1 (FW-KEEPALIVE-01): keepalive 30 s (mínimo da AWS e sem cobrança do PINGREQ); a AWS marca
// offline em 1,5 x keepalive. A janela de confirmação da telemetria (FW-TEL-1) acompanha.
static void testKeepalive() {
  CHECK(MQTT_KEEPALIVE_S == 30u);                                  // não baixar: abaixo de 30 s a AWS cobra
  CHECK(MQTT_KEEPALIVE_S * 3u / 2u == 45u);                        // offline detectado pela AWS em ~45 s (antes 90 s)
  CHECK(TEL_CONFIRM_MS == 75000u);                                 // 2 x 30 + 15 s
  CHECK(TEL_CONFIRM_MS > 2u * MQTT_KEEPALIVE_S * 1000u);           // > o tempo do PubSubClient derrubar uma conexão morta
  CHECK(TEL_LIVE_RING_LEN * DEFAULT_TELEMETRY_INTERVAL_MS > TEL_CONFIRM_MS);  // fila de RAM cobre a janela (bancada, 30 s)
}

int main() {
  testRajadaDepoisResumo();
  testFlushFimSoQuandoContaAlgo();
  testKeepalive();
  testQuedaReal12min();
  testEstouroDoMillis();
  testSupervisor();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail == 0 ? 0 : 1;
}
