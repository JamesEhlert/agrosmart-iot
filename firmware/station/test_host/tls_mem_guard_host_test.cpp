// =====================================================================================
// v5.35.2 (FW-MQTT-STUCK-01 / FW-TLS-FRAG-01): testes nativos (PC) da recuperação rápida quando o
// handshake TLS do MQTT falha por falta de memória (core/tls_mem_guard.h).
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -I../include tls_mem_guard_host_test.cpp -o t && ./t
// Cenário real: 18/12/2026 08:54:44Z -> 09:24:16Z (fw 5.35.0): 90 falhas seguidas com
// lastError=-32512 ("SSL - Memory allocation failed"), ~92 KB livres e maior bloco ~32 KB, até o
// reinício mqtt_stuck de 30 min. Com a regra nova o pedido de reinício sai em ~1 a 2 min.
// =====================================================================================
#include "config/app_config.h"
#include "core/tls_mem_guard.h"
#include <cstdint>
#include <cstdio>

static int g_fail = 0;
static long long g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)
using namespace tlsmem;

static const Config kCfg{TLS_MEM_STREAK_MIN, TLS_MEM_HOLD_MS, TLS_MEM_MAX_GAP_MS};

static void testCodigosDeErro() {
  // os 9 códigos de "sem memória" do Mbed TLS (2.28.7 e 3.6)
  CHECK(isAllocFailure(-32512));   // SSL  -0x7F00 (o de 18/12)
  CHECK(isAllocFailure(-0x7F00));
  CHECK(isAllocFailure(-0x2880));  // X509
  CHECK(isAllocFailure(-0x1180));  // PEM
  CHECK(isAllocFailure(-0x3F80));  // PK
  CHECK(isAllocFailure(-0x4D80));  // ECP
  CHECK(isAllocFailure(-0x5180));  // MD
  CHECK(isAllocFailure(-0x6180));  // CIPHER
  CHECK(isAllocFailure(-0x0010));  // MPI (baixo nível, sozinho)
  CHECK(isAllocFailure(-0x006A));  // ASN1 (baixo nível, sozinho)
  CHECK(isAllocFailure(-0x4290));  // RSA_PUBLIC_FAILED (-0x4280) + MPI sem memória
  CHECK(isAllocFailure(-0x4310));  // RSA_PRIVATE_FAILED (-0x4300) + MPI sem memória
  CHECK(isAllocFailure(-0x256A));  // X509_INVALID_FORMAT (-0x2500) + ASN1 sem memória
  // o que NÃO é falta de memória
  CHECK(!isAllocFailure(0));
  CHECK(!isAllocFailure(48));       // número do socket de uma conexão que deu certo (FW-14b)
  CHECK(!isAllocFailure(-1));       // falha de socket do WiFiClientSecure
  CHECK(!isAllocFailure(-0x6800));  // SSL_TIMEOUT
  CHECK(!isAllocFailure(-0x7280));  // SSL_CONN_EOF
  CHECK(!isAllocFailure(-0x7780));  // SSL_FATAL_ALERT_MESSAGE
  CHECK(!isAllocFailure(-0x2700));  // X509_CERT_VERIFY_FAILED (credencial ou relógio)
  CHECK(!isAllocFailure(-0x0050));  // NET_CONN_RESET
  CHECK(!isAllocFailure(-0x004C));  // NET_RECV_FAILED
  CHECK(!isAllocFailure(-0x7F04));  // alto nível de memória + outro baixo nível: não reconhecido
  CHECK(!isAllocFailure(-0x8000));  // fora da faixa do Mbed TLS
  CHECK(!isAllocFailure(INT32_MIN));
  CHECK(!isAllocFailure(INT32_MAX));
  // varredura: só os 7 altos (sem baixo nível) e os 2 baixos (com qualquer alto) contam
  int n = 0;
  for (int e = -0x7FFF; e <= 0; e++) if (isAllocFailure(e)) n++;
  CHECK(n == 7 + 2 * 256);  // 7 altos puros + 2 baixos x 256 valores do campo alto (0..255)
}

static void testRegraBasica() {
  State s;
  // 2 falhas não bastam, mesmo depois do HOLD
  CHECK(onFailure(s, true, 1000, kCfg) == Action::None);
  CHECK(onFailure(s, true, 1000 + TLS_MEM_HOLD_MS + 5000, kCfg) == Action::None);
  CHECK(s.streak == 2);
  // a 3ª, com o HOLD cumprido, pede o reinício
  CHECK(onFailure(s, true, 1000 + TLS_MEM_HOLD_MS + 9000, kCfg) == Action::Reboot);
  CHECK(s.total == 3);

  // 3 falhas rápidas (pico passageiro, ex.: gravação no cartão): ainda não
  State r;
  CHECK(onFailure(r, true, 10, kCfg) == Action::None);
  CHECK(onFailure(r, true, 2010, kCfg) == Action::None);
  CHECK(onFailure(r, true, 6010, kCfg) == Action::None);
  CHECK(onFailure(r, true, 10 + TLS_MEM_HOLD_MS - 1, kCfg) == Action::None);  // 1 ms antes do HOLD
  CHECK(onFailure(r, true, 10 + TLS_MEM_HOLD_MS, kCfg) == Action::Reboot);    // no HOLD exato
}

static void testOutraCausaZeraASerie() {
  State s;
  CHECK(onFailure(s, true, 0, kCfg) == Action::None);
  CHECK(onFailure(s, true, 30000, kCfg) == Action::None);
  CHECK(onFailure(s, false, 50000, kCfg) == Action::None);   // tempo esgotado: rede, não memória
  CHECK(s.streak == 0);
  CHECK(onFailure(s, true, 70000, kCfg) == Action::None);    // série nova começa aqui
  CHECK(onFailure(s, true, 90000, kCfg) == Action::None);
  CHECK(onFailure(s, true, 110000, kCfg) == Action::None);   // 3 falhas, mas só 40 s de série
  CHECK(onFailure(s, true, 130000, kCfg) == Action::Reboot);
  // só falhas de rede: nunca pede (valem as regras de 30 min e 6 h)
  State n;
  for (uint32_t t = 0; t < 7200000UL; t += 25000UL) CHECK(onFailure(n, false, t, kCfg) == Action::None);
  CHECK(n.total == 0);
}

static void testConexaoFeitaZera() {
  State s;
  CHECK(onFailure(s, true, 0, kCfg) == Action::None);
  CHECK(onFailure(s, true, 40000, kCfg) == Action::None);
  onConnected(s);
  CHECK(s.streak == 0 && s.firstMs == 0 && s.lastMs == 0);
  CHECK(s.total == 2);  // o total do boot fica, para o log
  CHECK(onFailure(s, true, 3600000, kCfg) == Action::None);
  CHECK(s.streak == 1);
}

static void testPausaLongaComecaSerieNova() {
  State s;
  CHECK(onFailure(s, true, 0, kCfg) == Action::None);
  CHECK(onFailure(s, true, 20000, kCfg) == Action::None);
  // o Wi-Fi caiu e ninguém tentou por mais que MAX_GAP: a memória pode ter mudado
  const uint32_t t = 20000 + TLS_MEM_MAX_GAP_MS + 1;
  CHECK(onFailure(s, true, t, kCfg) == Action::None);
  CHECK(s.streak == 1 && s.firstMs == t);
  // pausa exatamente igual a MAX_GAP ainda é a mesma série
  State g;
  CHECK(onFailure(g, true, 0, kCfg) == Action::None);
  CHECK(onFailure(g, true, 1000, kCfg) == Action::None);
  CHECK(onFailure(g, true, 1000 + TLS_MEM_MAX_GAP_MS, kCfg) == Action::Reboot);
}

static void testRecusaEsperaOutroHold() {
  State s;
  uint32_t t = 0;
  CHECK(onFailure(s, true, t, kCfg) == Action::None);
  CHECK(onFailure(s, true, t += 30000, kCfg) == Action::None);
  CHECK(onFailure(s, true, t += 30000, kCfg) == Action::Reboot);
  onRebootRefused(s, t);  // válvula aberta, OTA ou limite de 24 h
  int pedidos = 0;
  for (int i = 0; i < 4; i++) {  // tentativas a cada 25 s
    t += 25000;
    if (onFailure(s, true, t, kCfg) == Action::Reboot) { pedidos++; onRebootRefused(s, t); }
  }
  CHECK(pedidos == 1);  // 100 s depois da recusa: só 1 pedido novo (aos 75 s), não 4
  // em 30 min de recusas: no máximo 1 pedido por HOLD
  State r;
  int total = 0;
  for (uint32_t x = 0; x <= 1800000UL; x += 25000UL) {
    if (onFailure(r, true, x, kCfg) == Action::Reboot) { total++; onRebootRefused(r, x); }
  }
  CHECK(total >= 20 && total <= static_cast<int>(1800000UL / TLS_MEM_HOLD_MS));
}

static void testVoltaDoRelogio() {
  // millis() dá a volta em ~49,7 dias: a conta sem sinal continua certa
  State s;
  const uint32_t t0 = UINT32_MAX - 20000U;
  CHECK(onFailure(s, true, t0, kCfg) == Action::None);
  CHECK(onFailure(s, true, t0 + 15000U, kCfg) == Action::None);
  CHECK(onFailure(s, true, t0 + 40000U, kCfg) == Action::None);            // já deu a volta
  CHECK(onFailure(s, true, t0 + TLS_MEM_HOLD_MS + 2000U, kCfg) == Action::Reboot);
}

static void testRegraDesligadaEEstouro() {
  const Config off{0, 0, TLS_MEM_MAX_GAP_MS};
  State s;
  for (uint32_t t = 0; t < 600000UL; t += 5000UL) CHECK(onFailure(s, true, t, off) == Action::None);
  // contadores não dão a volta
  State m;
  m.streak = UINT16_MAX; m.total = UINT32_MAX; m.firstMs = 0; m.lastMs = 100000;
  CHECK(onFailure(m, true, 100500, kCfg) == Action::Reboot);
  CHECK(m.streak == UINT16_MAX && m.total == UINT32_MAX);
}

// O dia 18/12: falhas no ritmo do backoff do firmware (2 s dobrando até 25 s; cada handshake que
// falha leva ~1 s). Mede em quanto tempo sai o pedido de reinício.
static uint32_t simulaEpisodio(uint32_t handshakeMs, uint32_t* tentativas) {
  State s;
  uint32_t t = 0, espera = 2000, n = 0;
  for (;;) {
    t += handshakeMs;
    n++;
    if (onFailure(s, true, t, kCfg) == Action::Reboot) break;
    t += espera;
    espera = espera * 2 > 25000 ? 25000 : espera * 2;
    if (n > 1000) break;
  }
  *tentativas = n;
  return t;
}

static void testEpisodioDe18Dez() {
  uint32_t n = 0;
  const uint32_t t = simulaEpisodio(1000, &n);
  std::printf("  episodio de 18/12 com a regra nova: pedido de reinicio em %lu s, na %lu a tentativa (antes: 1800 s e 91 tentativas)\n",
              static_cast<unsigned long>(t / 1000UL), static_cast<unsigned long>(n));
  CHECK(t >= TLS_MEM_HOLD_MS);
  CHECK(t <= 120000UL);          // no máximo 2 min
  CHECK(n >= TLS_MEM_STREAK_MIN && n <= 8);
  // handshake lento (20 s de limite cada): ainda bem antes dos 30 min
  const uint32_t t2 = simulaEpisodio(20000, &n);
  CHECK(t2 <= 180000UL);
  // o pedido sai antes de a válvula fechar por falta de rede? Não precisa: com a válvula aberta o
  // reinício é adiado por quem chama. O que importa: muito antes dos 30 min da regra antiga.
  CHECK(t * 10 < NET_MQTT_STUCK_REBOOT_MS);
}

// Sequências aleatórias contra um modelo simples e independente da regra.
static uint32_t g_rng = 0x1234ABCDu;
static uint32_t rnd() { g_rng ^= g_rng << 13; g_rng ^= g_rng >> 17; g_rng ^= g_rng << 5; return g_rng; }

static void testAleatorio() {
  for (int caso = 0; caso < 20000; caso++) {
    const Config c{static_cast<uint16_t>(1 + rnd() % 6), 1000U * (rnd() % 181), 1000U * (1 + rnd() % 600)};
    State s;
    uint32_t t = rnd();                  // começa em qualquer ponto do relógio (inclui a volta)
    // modelo: lista dos instantes das falhas por memória da série atual
    uint32_t inicio = 0, ultima = 0, serie = 0;
    for (int passo = 0; passo < 60; passo++) {
      t += 1 + rnd() % 120000U;
      const uint32_t sorte = rnd() % 10;
      if (sorte == 0) { onConnected(s); serie = 0; continue; }
      const bool mem = sorte >= 3;       // 70 % memória, 20 % outra causa
      const Action a = onFailure(s, mem, t, c);
      if (!mem) { serie = 0; CHECK(a == Action::None); continue; }
      if (serie == 0 || static_cast<uint32_t>(t - ultima) > c.maxGapMs) { serie = 0; inicio = t; }
      serie++; ultima = t;
      const bool esperado = serie >= c.minStreak && static_cast<uint32_t>(t - inicio) >= c.holdMs;
      CHECK((a == Action::Reboot) == esperado);
      CHECK(s.streak == serie);
      if (a == Action::Reboot && (rnd() & 1)) { onRebootRefused(s, t); inicio = t; }
    }
  }
}

int main() {
  // As constantes do firmware fazem sentido entre si (o app_config.h também confere em compilação).
  CHECK(TLS_MEM_STREAK_MIN >= 3);
  CHECK(TLS_MEM_HOLD_MS >= 60000UL && TLS_MEM_HOLD_MS * 10 <= NET_MQTT_STUCK_REBOOT_MS);
  CHECK(TLS_MEM_MAX_GAP_MS >= 2 * 25000UL);            // 2 esperas máximas do backoff cabem na pausa
  CHECK(TLS_MEM_RB_MAX_PER_24H >= 1 && TLS_MEM_RB_MAX_PER_24H < RB_GUARD_MAX_PER_24H);  // sobra vaga para mqtt_stuck/mem_frag
  testCodigosDeErro();
  testRegraBasica();
  testOutraCausaZeraASerie();
  testConexaoFeitaZera();
  testPausaLongaComecaSerieNova();
  testRecusaEsperaOutroHold();
  testVoltaDoRelogio();
  testRegraDesligadaEEstouro();
  testEpisodioDe18Dez();
  testAleatorio();
  std::printf("%s: %lld OK, %d falha(s)\n", g_fail ? "FALHOU" : "tls_mem_guard_host_test", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
