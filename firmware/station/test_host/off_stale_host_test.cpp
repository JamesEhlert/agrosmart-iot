// =====================================================================================
// v5.33.0 (FW-OFF-STALE-01, junto do CMD-OFF-LOST-01): testes nativos (PC) da regra
// "DESLIGAR reentregue na reconexão não fecha uma rega MAIS NOVA".
// Compilar: g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/off_stale_host_test.cpp -o t && ./t
// =====================================================================================
#include "core/off_stale.h"
#include "config/app_config.h"
#include <cstdio>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

using agrooff::offIsStale;
using agrooff::OFF_STALE_SKEW_S;

int main() {
  const uint32_t T = 1797044216u;  // 12/12/2026 02:56:56Z (LIGAR de 600 s do incidente)

  // 1. O caso do incidente: OFF emitido DEPOIS do início e mirando a rega ativa -> fecha.
  CHECK(!offIsStale(1797044232, T, "app-1797044216371-822900", "app-1797044216371-822900"));
  // 2. OFF que mira a rega ativa fecha mesmo se o relógio disser que é "velho" (mira vence o tempo).
  CHECK(!offIsStale(T - 600, T, "app-A", "app-A"));
  // 3. OFF de uma rega antiga, emitido muito antes de a rega ativa (botão) começar -> não fecha.
  CHECK(offIsStale(T - 60, T, "app-antiga", "loc-32C09A14169ECD72-5-btn"));
  // 4. Sem cancel_command_id e emitido antes do início -> não fecha.
  CHECK(offIsStale(T - 60, T, "", "loc-X"));
  CHECK(offIsStale(T - 60, T, nullptr, "loc-X"));
  // 5. Dentro da folga do relógio (servidor x NTP) -> fecha.
  CHECK(!offIsStale(static_cast<int64_t>(T) - OFF_STALE_SKEW_S, T, "", "loc-X"));
  CHECK(offIsStale(static_cast<int64_t>(T) - OFF_STALE_SKEW_S - 1, T, "", "loc-X"));
  // 6. Dúvida = fecha: sem issued_at, sem hora de início, sem rega ativa.
  CHECK(!offIsStale(0, T, "", "loc-X"));
  CHECK(!offIsStale(-5, T, "", "loc-X"));
  CHECK(!offIsStale(T - 60, 0, "", "loc-X"));
  CHECK(!offIsStale(T - 60, T, "", ""));
  CHECK(!offIsStale(T - 60, T, "", nullptr));
  // 7. OFF emitido depois do início, sem mirar -> fecha (pedido mais novo que a rega).
  CHECK(!offIsStale(T + 30, T, "", "loc-X"));
  // 8. A folga é pequena (segundos, não minutos) e a sessão é persistente nesta versão.
  CHECK(OFF_STALE_SKEW_S > 0 && OFF_STALE_SKEW_S <= 10);
  CHECK(MQTT_CLEAN_SESSION == false);

  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
