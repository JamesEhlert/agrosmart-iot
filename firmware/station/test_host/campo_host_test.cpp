// =====================================================================================
// v5.33.0 ("de campo"): testes nativos (PC) das regras novas da versão que vai para o jardim.
// - FW-WRAP-01: intervalos e prazos com o relógio de 32 bits (millis) perto de 24,8 e 49,7 dias.
// - FW-OTA-PROB-01: período de experiência depois do OTA aprovado (contagem, volta, fim).
// - FW-OFFLINE-SCHED-01: rega de emergência sem internet (todas as travas da decisão).
// Compilar: g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/campo_host_test.cpp -o t && ./t
// =====================================================================================
#include "core/time_math.h"
#include "core/ota_probation.h"
#include "core/wake_gate.h"
#include "core/offline_irrigation.h"
#include <cstdio>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

static const uint32_t DIA = 86400000u;
static const uint32_t MEIA_VOLTA = 0x80000000u;  // 2^31 ms = 24,8 dias

// O defeito real: a recuperação do cartão comparava "agora" com 0 + 30 s. Depois de 24,8 dias de
// uptime isso ficava falso (o cartão não era remontado). Com elapsedAtLeast nunca trava.
static void testCartaoDepoisDe25Dias() {
  const uint32_t cooldown = 30000u;
  uint32_t nunca = 0;  // g_sdLastReinitMs quando o cartão nunca falhou
  CHECK(!timeReached(MEIA_VOLTA + 60000u, nunca + cooldown));       // comportamento antigo (defeito)
  CHECK(elapsedAtLeast(MEIA_VOLTA + 60000u, nunca, cooldown));        // novo: remonta
  CHECK(elapsedAtLeast(25u * DIA, nunca, cooldown));
  CHECK(elapsedAtLeast(40u * DIA, nunca, cooldown));
  CHECK(!elapsedAtLeast(10000u, nunca, cooldown));                    // logo depois do boot: espera
  CHECK(elapsedAtLeast(30000u, nunca, cooldown));
}

static void testElapsedNaVirada() {
  // virada dos 49,7 dias: última tentativa 5 s antes, agora 26 s depois -> 31 s passaram
  uint32_t last = 0xFFFFFFFFu - 4999u;
  CHECK(elapsedAtLeast(25999u, last, 30000u));
  CHECK(!elapsedAtLeast(20000u, last, 30000u));
  // referência muito velha (30 dias): sempre vencido
  CHECK(elapsedAtLeast(31u * DIA, 1u * DIA, 300000u));
  // pior caso aceito: idade de exatamente 2^32 + 10 s parece 10 s -> atrasa no máximo um período
  CHECK(!elapsedAtLeast(10000u, 0u, 30000u));
}

static void testPrazoAgendado() {
  const uint32_t seisH = 21600000u;
  // prazo no futuro dentro do agendamento legítimo: não vence
  CHECK(!deadlineDue(1000u, 1000u + seisH, seisH));
  CHECK(deadlineDue(1000u + seisH, 1000u + seisH, seisH));
  // prazo velho (agendado há 30 dias e nunca renovado, ex.: cartão fora): vence
  CHECK(!timeReached(30u * DIA + 1000u, 120000u));                   // antigo: parecia futuro
  CHECK(deadlineDue(30u * DIA + 1000u, 120000u, seisH));
  // s_spaceNextMs = 0 (pedido de medir já) com 30 dias de uptime
  CHECK(deadlineDue(30u * DIA, 0u, seisH));
  // perto da virada: agendado para depois do zero
  CHECK(!deadlineDue(0xFFFFFF00u, 0x00001000u, seisH));
  CHECK(deadlineDue(0x00001000u, 0x00001000u, seisH));
}

static void testAgrupamentoComReferenciaVelha() {
  using namespace wakegate;
  State s; Decision d;
  d = decide(s, 1000u, 15000u, 0);
  CHECK(d.immediate);
  // a próxima mudança de configuração só chega 30 dias depois: tem que ser imediata
  d = decide(s, 1000u + 30u * DIA, 15000u, 0);
  CHECK(d.immediate && d.deferAtMs == 0);
  // e o agrupamento normal continua: 2 s depois é adiada
  d = decide(s, 3000u + 30u * DIA, 15000u, 0);
  CHECK(!d.immediate && d.deferAtMs == 16000u + 30u * DIA);
}

static void testExperienciaConta() {
  using namespace otaprob;
  State s; s.active = true;
  CHECK(onBoot(s, true, ResetNormal, 3) == None && s.crashes == 0);   // reinício pedido pelo firmware
  CHECK(onBoot(s, true, ResetPower, 3) == None && s.crashes == 0);    // queda de energia / brownout
  CHECK(onBoot(s, true, ResetCrash, 3) == Count && s.crashes == 1);
  CHECK(onBoot(s, true, ResetPower, 3) == None && s.crashes == 1);
  CHECK(onBoot(s, true, ResetCrash, 3) == Count && s.crashes == 2);
  CHECK(onBoot(s, true, ResetCrash, 3) == Rollback && s.crashes == 3);
}

static void testExperienciaOutraVersao() {
  using namespace otaprob;
  State s; s.active = true; s.crashes = 2;
  CHECK(onBoot(s, false, ResetCrash, 3) == None);   // outra versão instalada: período não vale
  CHECK(!s.active && s.crashes == 0);
  State inativo;
  CHECK(onBoot(inativo, true, ResetCrash, 3) == None && inativo.crashes == 0);
}

static void testExperienciaFim() {
  using namespace otaprob;
  const uint32_t P = 24u * 3600u;
  const uint32_t aprov = 1765500000u;
  CHECK(!finished(aprov, aprov + 3600u, true, 3600000ull, P));
  CHECK(finished(aprov, aprov + P, true, 1000ull, P));                 // hora real: 24 h depois (com reinícios no meio)
  CHECK(!finished(aprov, aprov + P, false, 1000ull, P));               // sem hora válida agora: usa o uptime
  CHECK(finished(0u, 0u, false, 24ull * 3600000ull, P));               // aprovado sem hora: 24 h seguidas ligada
  CHECK(!finished(aprov, aprov - 100u, true, 1000ull, P));             // relógio voltou para trás: não encerra
  CHECK(finished(aprov, aprov - 100u, true, 24ull * 3600000ull, P));
  CHECK(finished(0u, 0u, false, 30ull * 86400000ull, P));              // 64 bits: sem virada
}

static void testPodeVoltar() {
  using namespace otaprob;
  CHECK(canRollbackTo(true, false, "5.32.2", "5.33.0"));
  CHECK(!canRollbackTo(false, false, "5.32.2", "5.33.0"));            // outra partição vazia
  CHECK(!canRollbackTo(true, true, "5.32.2", "5.33.0"));              // marcada como ruim
  CHECK(!canRollbackTo(true, false, "5.33.0", "5.33.0"));             // mesma versão
  CHECK(!canRollbackTo(true, false, "", "5.33.0"));
  CHECK(!canRollbackTo(true, false, nullptr, "5.33.0"));
}

// ---- FW-OFFLINE-SCHED-01: rega de emergência ----
static const offirr::Params kEmg{24u * 3600u, 5u * 60000u, 5u * 3600000u, 24u * 3600u, 35, 600u};
static const uint32_t T0 = 1765497600u;  // 12/12/2025 00:00Z (só um epoch válido)

static offirr::Inputs emgOk() {
  offirr::Inputs in{};
  in.epochValid = true;
  in.nowEp = T0 + 25u * 3600u;   // 25 h depois da última nuvem
  in.haveLastCloud = true;
  in.lastCloudEp = T0;
  in.haveLastEmg = false;
  in.bootOfflineMs = 10u * 60000u;
  in.soilFault = false;
  in.soilPct = 20;
  in.soilEp = in.nowEp - 30u;
  in.raining = false;
  in.valveOpen = false;
  in.safeMode = false;
  return in;
}

static void testEmergenciaRega() {
  using namespace offirr;
  CHECK(decide(emgOk(), kEmg) == Fire);
  offirr::Inputs in = emgOk(); in.soilPct = 0;  CHECK(decide(in, kEmg) == Fire);           // solo bem seco
  in = emgOk(); in.nowEp = T0 + 30u * 86400u; in.soilEp = in.nowEp; CHECK(decide(in, kEmg) == Fire);  // 30 dias sem nuvem
  in = emgOk(); in.haveLastEmg = true; in.lastEmgEp = in.nowEp - 24u * 3600u; CHECK(decide(in, kEmg) == Fire);  // ontem
}

static void testEmergenciaNaoRega() {
  using namespace offirr;
  offirr::Inputs in = emgOk(); in.epochValid = false;               CHECK(decide(in, kEmg) == NoClock);
  in = emgOk(); in.haveLastCloud = false;                            CHECK(decide(in, kEmg) == NoCloudMark);
  in = emgOk(); in.lastCloudEp = 0;                                  CHECK(decide(in, kEmg) == NoCloudMark);
  in = emgOk(); in.nowEp = T0 - 10u; in.soilEp = in.nowEp;           CHECK(decide(in, kEmg) == ClockBehind);
  in = emgOk(); in.nowEp = T0 + 24u * 3600u - 1u; in.soilEp = in.nowEp; CHECK(decide(in, kEmg) == NotLongEnough);
  in = emgOk(); in.nowEp = T0 + 24u * 3600u; in.soilEp = in.nowEp;   CHECK(decide(in, kEmg) == Fire);  // exatamente 24 h
  in = emgOk(); in.bootOfflineMs = 4u * 60000u;                      CHECK(decide(in, kEmg) == BootWindow);  // antes da proteção de 180 s + folga
  in = emgOk(); in.bootOfflineMs = 5u * 3600000u + 1u;               CHECK(decide(in, kEmg) == BootWindow);  // não cabe antes do reinício das 6 h
  in = emgOk(); in.haveLastEmg = true; in.lastEmgEp = in.nowEp - 3600u; CHECK(decide(in, kEmg) == AlreadyToday);
  in = emgOk(); in.haveLastEmg = true; in.lastEmgEp = in.nowEp + 60u;   CHECK(decide(in, kEmg) == ClockBehind);
  in = emgOk(); in.valveOpen = true;                                 CHECK(decide(in, kEmg) == Busy);
  in = emgOk(); in.safeMode = true;                                  CHECK(decide(in, kEmg) == Busy);
  in = emgOk(); in.raining = true;                                   CHECK(decide(in, kEmg) == Raining);
  in = emgOk(); in.soilFault = true; in.soilPct = 0;                 CHECK(decide(in, kEmg) == SoilFault);  // falha com 0 % nunca rega
  in = emgOk(); in.soilEp = 0;                                       CHECK(decide(in, kEmg) == SoilStale);
  in = emgOk(); in.soilEp = in.nowEp - 601u;                         CHECK(decide(in, kEmg) == SoilStale);
  in = emgOk(); in.soilEp = in.nowEp + 5u;                           CHECK(decide(in, kEmg) == SoilStale);
  in = emgOk(); in.soilPct = 35;                                     CHECK(decide(in, kEmg) == SoilWet);
  in = emgOk(); in.soilPct = 80;                                     CHECK(decide(in, kEmg) == SoilWet);
  in = emgOk(); in.soilPct = -1;                                     CHECK(decide(in, kEmg) == SoilWet);
  CHECK(verdictName(Fire)[0] != '?' && verdictName(Busy)[0] != '?');
}

int main() {
  testCartaoDepoisDe25Dias();
  testElapsedNaVirada();
  testPrazoAgendado();
  testAgrupamentoComReferenciaVelha();
  testExperienciaConta();
  testExperienciaOutraVersao();
  testExperienciaFim();
  testPodeVoltar();
  testEmergenciaRega();
  testEmergenciaNaoRega();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
