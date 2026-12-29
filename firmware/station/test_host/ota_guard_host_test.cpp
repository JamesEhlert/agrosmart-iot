// =====================================================================================
// v5.33.2: testes nativos (PC) das travas do OTA para o jardim e do motivo do reinício.
//  - FW-OTA-PROB-LOG-01: versão anterior vem da NVS (ota_prev_ver), não do esp_app_desc_t.
//  - FW-RBWHY-01: rb_why só vale para o boot seguinte ao registro.
//  - FW-OTA-RACE-01: marca "preparando" desligada em toda saída (RAII).
//  - v5.35.2 (FW-OTA-ACK-ORDER-01): queda de energia em cada ponto do fim do OTA termina com uma resposta.
//  - FW-OTA-BUDGET-01: teto do OTA para começar tentativa e para o download em curso.
//  - FW-OTA-DIAG-01: detalhe do OTA interrompido por reinício.
//  - FW-OTA-BUDGET-02 (v5.33.3): prazo do download de 12 min, dentro do link e do aviso do site.
// Compilar: g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/ota_guard_host_test.cpp -o t && ./t
// =====================================================================================
#include "core/ota_guard.h"
#include "core/ota_probation.h"
#include "core/reboot_guard.h"
#include "core/ota_clean_boot.h"
#include "config/app_config.h"
#include <cstdio>
#include <cstring>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

using namespace otaguard;
using namespace otaprob;

// Simula a função do OTA com várias saídas antecipadas.
static volatile bool g_prep = false;
static int fakeExecute(int exitAt, bool* seenInside) {
  FlagGuard g(g_prep);
  *seenInside = g_prep;
  if (exitAt == 0) return 0;               // return logo no começo
  for (int i = 0; i < 5; i++) {
    if (exitAt == 1 && i == 2) break;      // break no meio das tentativas
    if (exitAt == 2 && i == 3) return 2;   // return dentro do laço
  }
  return 9;                                // fim normal
}

int main() {
  // ---------- looksLikeVersion ----------
  CHECK(looksLikeVersion("5.33.0"));
  CHECK(looksLikeVersion("5.33.2"));
  CHECK(looksLikeVersion("0.0.1"));
  CHECK(looksLikeVersion("123.456.789"));
  CHECK(!looksLikeVersion(nullptr));
  CHECK(!looksLikeVersion(""));
  CHECK(!looksLikeVersion("esp-idf: v4.4.7-dirty"));   // o que o Arduino grava (TB-32)
  CHECK(!looksLikeVersion("v4.4.7"));
  CHECK(!looksLikeVersion("5.33"));
  CHECK(!looksLikeVersion("5.33.2-rc"));
  CHECK(!looksLikeVersion("5.33.2.x"));
  CHECK(!looksLikeVersion("5..2"));
  CHECK(!looksLikeVersion("5.33."));
  CHECK(!looksLikeVersion(".33.2"));
  CHECK(!looksLikeVersion("1234.1.1"));
  CHECK(!looksLikeVersion("5.33.2 "));
  CHECK(!looksLikeVersion("5.3a.2"));

  // ---------- rollbackCheck ----------
  // Sem imagem válida ou marcada ruim: nunca volta.
  CHECK(rollbackCheck(false, false, "5.33.0", "5.33.2") == RbNoValidApp);
  CHECK(rollbackCheck(true, true, "5.33.0", "5.33.2") == RbMarkedBad);
  CHECK(rollbackCheck(false, true, "5.33.0", "5.33.2") == RbNoValidApp);
  // Versão anterior conhecida e diferente: volta.
  CHECK(rollbackCheck(true, false, "5.33.0", "5.33.2") == RbOk);
  // Mesma versão nas duas partições (ex.: OTA da mesma versão): não volta para a "mesma".
  CHECK(rollbackCheck(true, false, "5.33.2", "5.33.2") == RbSameVersion);
  // Desconhecida (OTA feito pela 5.33.0, que não grava ota_prev_ver; ou texto do ESP-IDF):
  // a imagem é válida, então volta (o caso do 1º OTA 5.33.0 -> 5.33.2 no jardim).
  CHECK(rollbackCheck(true, false, "", "5.33.2") == RbOkUnknownVersion);
  CHECK(rollbackCheck(true, false, nullptr, "5.33.2") == RbOkUnknownVersion);
  CHECK(rollbackCheck(true, false, "esp-idf: v4.4.7", "5.33.2") == RbOkUnknownVersion);
  CHECK(rollbackCheck(true, false, "5.33.0", nullptr) == RbOkUnknownVersion);
  CHECK(rollbackAllowed(RbOk));
  CHECK(rollbackAllowed(RbOkUnknownVersion));
  CHECK(!rollbackAllowed(RbNoValidApp));
  CHECK(!rollbackAllowed(RbMarkedBad));
  CHECK(!rollbackAllowed(RbSameVersion));
  // O defeito antigo (achado no TB-32): canRollbackTo com o texto do ESP-IDF "passava" sempre.
  CHECK(canRollbackTo(true, false, "esp-idf: v4.4.7", "5.33.2"));

  // ---------- whyBelongsToThisBoot (FW-RBWHY-01) ----------
  CHECK(rbguard::whyBelongsToThisBoot(true, 41, 42));    // gravado no boot 41, lido no 42
  CHECK(!rbguard::whyBelongsToThisBoot(true, 41, 43));   // um boot no meio: antigo
  CHECK(!rbguard::whyBelongsToThisBoot(true, 41, 41));   // mesmo boot (não deveria ler)
  CHECK(!rbguard::whyBelongsToThisBoot(false, 41, 42));  // gravado por firmware < 5.33.2
  CHECK(!rbguard::whyBelongsToThisBoot(true, 0, 0));     // contador sem valor
  CHECK(rbguard::whyBelongsToThisBoot(true, 0, 1));      // primeiro boot depois de apagar a NVS
  CHECK(!rbguard::whyBelongsToThisBoot(true, 0xFFFFFFFFu, 0));  // estouro não vale

  // ---------- busy / FlagGuard (FW-OTA-RACE-01) ----------
  CHECK(!busy(false, false, false));
  CHECK(busy(true, false, false));
  CHECK(busy(false, true, false));
  CHECK(busy(false, false, true));
  for (int exitAt = 0; exitAt <= 3; exitAt++) {
    bool inside = false;
    g_prep = false;
    (void)fakeExecute(exitAt, &inside);
    CHECK(inside);     // ligada durante a preparação
    CHECK(!g_prep);    // desligada em toda saída
  }

  // ---------- teto do OTA (FW-OTA-BUDGET-01) ----------
  const uint32_t MIN = OTA_MIN_ATTEMPT_LEFT_MS, GRACE = OTA_STREAM_GRACE_MS;
  CHECK(MIN >= 10000u && MIN <= 60000u);
  CHECK(GRACE >= 30000u && GRACE <= 120000u);
  {
    const uint32_t start = 1000, dl = start + 300000;  // teto de 5 min
    CHECK(leftMs(start, dl, start) == 300000u);
    CHECK(leftMs(dl, dl, start) == 0u);
    CHECK(leftMs(dl + 5, dl, start) == 0u);
    CHECK(canStartAttempt(start, dl, start, MIN));
    CHECK(canStartAttempt(dl - MIN, dl, start, MIN));
    CHECK(!canStartAttempt(dl - MIN + 1, dl, start, MIN));
    CHECK(!canStartAttempt(dl + 1000, dl, start, MIN));
    CHECK(!streamOverBudget(dl - 1, dl, start, GRACE));
    CHECK(!streamOverBudget(dl + GRACE - 1, dl, start, GRACE));
    CHECK(streamOverBudget(dl + GRACE, dl, start, GRACE));
    CHECK(streamOverBudget(dl + GRACE + 1000000, dl, start, GRACE));
  }
  {
    // millis() dá a volta (49,7 dias) no meio do OTA.
    const uint32_t start = 0xFFFFFFFFu - 100000u, dl = start + 300000u;  // dl "menor" que start
    CHECK(dl < start);
    CHECK(canStartAttempt(start + 150000u, dl, start, MIN));      // depois da volta
    CHECK(leftMs(start + 150000u, dl, start) == 150000u);
    CHECK(!canStartAttempt(dl - 1000u, dl, start, MIN));
    CHECK(!streamOverBudget(dl + 1000u, dl, start, GRACE));
    CHECK(streamOverBudget(dl + GRACE, dl, start, GRACE));
  }

  // ---------- prazo do download (FW-OTA-BUDGET-02, v5.33.3) ----------
  {
    using otaclean::budgetMs;
    CHECK(OTA_RESUME_BUDGET_MS == 720000u);
    CHECK(budgetMs(OTA_RESUME_BUDGET_MS, 893, OTA_URL_EXPIRY_MARGIN_S) == 720000u);   // link de 900 s (SendCommand 5.46.1)
    CHECK(budgetMs(OTA_RESUME_BUDGET_MS, 593, OTA_URL_EXPIRY_MARGIN_S) == 573000u);   // link antigo de 600 s: vale o link
    CHECK(budgetMs(OTA_RESUME_BUDGET_MS, otaclean::kUnknownLeft, OTA_URL_EXPIRY_MARGIN_S) == 720000u);
    CHECK(OTA_RESUME_BUDGET_MS > 445600u * 3u / 2u);   // TB-42 (445,6 s) com 50 % de folga
    CHECK(OTA_RESUME_BUDGET_MS + OTA_STREAM_GRACE_MS + 60000u <= 15u * 60u * 1000u);  // aviso do site (15 min)
  }

  // ---------- motivo do OTA interrompido (FW-OTA-DIAG-01) ----------
  CHECK(std::strcmp(interruptDetail(IntPower), "interrupted_by_power_loss") == 0);
  CHECK(std::strcmp(interruptDetail(IntCrash), "interrupted_by_crash") == 0);
  CHECK(std::strcmp(interruptDetail(IntSoftware), "interrupted_by_software_reset") == 0);
  CHECK(std::strcmp(interruptDetail(IntExternal), "interrupted_by_external_reset") == 0);
  CHECK(std::strcmp(interruptDetail(IntUnknown), "interrupted_unknown_reset") == 0);
  CHECK(std::strcmp(interruptDetail(static_cast<InterruptKind>(77)), "interrupted_unknown_reset") == 0);
  for (int k = 0; k <= 4; k++) {
    const char* d = interruptDetail(static_cast<InterruptKind>(k));
    CHECK(std::strlen(d) < 48);  // cabe no campo detail do ACK
    CHECK(interruptText(static_cast<InterruptKind>(k))[0] != '\0');
  }

  // ---------- marca "em andamento" que sobrou de um OTA terminado (v5.35.2, FW-OTA-ACK-ORDER-01) ----------
  CHECK(inProgressMarkIsLeftover("ota-1797644979979-480734", "ota-1797644979979-480734", true));
  CHECK(!inProgressMarkIsLeftover("ota-1797644979979-480734", "ota-1797644979979-480734", false));  // sem verificação pendente
  CHECK(!inProgressMarkIsLeftover("ota-2", "ota-1", true));     // a pendência é de OUTRO comando: este foi interrompido
  CHECK(!inProgressMarkIsLeftover("ota-1", "", true));          // pendência sem comando gravado
  CHECK(!inProgressMarkIsLeftover("", "", true));               // sem marca não há sobra
  CHECK(!inProgressMarkIsLeftover("", "ota-1", true));
  CHECK(!inProgressMarkIsLeftover(nullptr, "ota-1", true));
  CHECK(!inProgressMarkIsLeftover("ota-1", nullptr, true));
  CHECK(!inProgressMarkIsLeftover("ota-1", "ota-10", true));    // prefixo não é igual
  CHECK(!inProgressMarkIsLeftover("OTA-1", "ota-1", true));     // comparação exata
  {
    // Fim do OTA com queda de energia em cada ponto. NVS de mentira: marca, pendência e flag de verificação.
    // Ordem nova: (1) grava a pendência  (2) apaga a marca. O boot decide o que responder.
    struct Nvs { const char* inprog; const char* pendCmd; bool selfTest; };
    const char* cmd = "ota-1797644979979-480734";
    const Nvs pontos[] = {
      {cmd, "", false},   // caiu antes de (1): só a marca
      {cmd, cmd, true},   // caiu entre (1) e (2): as duas
      {"", cmd, true},    // caiu depois de (2): só a pendência
    };
    int semResposta = 0, falhaIndevida = 0;
    for (const Nvs& n : pontos) {
      const bool sobra = inProgressMarkIsLeftover(n.inprog, n.pendCmd, n.selfTest);
      const bool ackFalhou = n.inprog[0] != '\0' && !sobra;   // ACK "failed" do download interrompido
      const bool verifica = n.selfTest;                        // ACK final pela verificação
      if (!ackFalhou && !verifica) semResposta++;
      if (ackFalhou && verifica) falhaIndevida++;
    }
    CHECK(semResposta == 0);     // todo ponto de queda termina com UMA resposta
    CHECK(falhaIndevida == 0);   // e nunca com "failed" junto de uma verificação
    // Na ordem antiga ((1) apaga a marca, (2) grava a pendência) o ponto do meio era {"", "", false}:
    // nem ACK "failed" nem verificação, e o site esperava o aviso de 15 min.
  }

  // ---------- constantes novas ----------
  CHECK(std::strcmp(K_OTA_PREV_VER, "ota_prev_ver") == 0 && std::strlen(K_OTA_PREV_VER) <= 15);  // chave NVS <= 15
  CHECK(std::strcmp(K_RB_WHY_BOOT, "rb_why_boot") == 0 && std::strlen(K_RB_WHY_BOOT) <= 15);
  CHECK(OFFLINE_IRRIG_LOST_MARK_MIN_MS >= 60000u && OFFLINE_IRRIG_LOST_MARK_MIN_MS <= 3600000u);
  CHECK(looksLikeVersion(FW_VERSION));

  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
