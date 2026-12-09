// =====================================================================================
// v5.30.6 (FW-MEM-3, FW-TEL-2): testes nativos (PC) do OTA em boot limpo e do agrupamento das
// coletas imediatas pedidas por configuração.
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -I../include ota_mem_host_test.cpp -o t && ./t
// Cenário real: OTA de 08/12 02:24Z (URL do S3 com X-Amz-Date/X-Amz-Expires=600; mínimo de RAM
// 13.928 B na tentativa 2) e 14 trocas do display pelo site em ~90 s (02:30:50–02:32:14Z).
// =====================================================================================
#include "core/ota_clean_boot.h"
#include "core/wake_gate.h"
#include <cstdio>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)
using namespace otaclean;

// URL de exemplo no formato do boto3 (SigV4). Valores fictícios.
static const char* kUrlV4 =
    "https://agro-ota-exemplo.s3.us-east-2.amazonaws.com/firmware/v5.30.6/firmware.bin"
    "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=ASIAEXEMPLO%2F20261208%2Fus-east-2%2Fs3%2Faws4_request"
    "&X-Amz-Date=20261208T022440Z&X-Amz-Expires=600&X-Amz-SignedHeaders=host"
    "&X-Amz-Security-Token=TOKENEXEMPLO&X-Amz-Signature=abcdef0123456789";

static void testDataCivil() {
  CHECK(daysFromCivil(1970, 1, 1) == 0);
  CHECK(daysFromCivil(2000, 3, 1) == 11017);
  CHECK(daysFromCivil(2024, 2, 29) == 19782);            // ano bissexto
  // 2026-12-08T02:24:40Z = 1796696680 (bate com o ts das leituras do serial: 1796696688 às 02:24:47Z)
  CHECK(parseAmzDate("20261208T022440Z", 16) == 1796696680UL);
  CHECK(parseAmzDate("20261208T022440", 15) == 0);        // sem Z
  CHECK(parseAmzDate("20261308T022440Z", 16) == 0);       // mês 13
  CHECK(parseAmzDate("2026120XT022440Z", 16) == 0);       // dígito inválido
  CHECK(parseAmzDate("19991208T022440Z", 16) == 0);       // antes de 2020: rejeita
}

static void testExpiracaoDaUrl() {
  CHECK(urlExpiryEpoch(kUrlV4) == 1796696680UL + 600UL);
  // parâmetro com nome parecido não pode enganar (precisa vir depois de ? ou & e antes de =)
  CHECK(urlExpiryEpoch("https://h/x?Y-X-Amz-Date=20261208T022440Z&X-Amz-Expires=600") == 0);
  CHECK(urlExpiryEpoch("https://h/x?X-Amz-Dates=1&X-Amz-Date=20261208T022440Z&X-Amz-Expires=600") ==
        1796696680UL + 600UL);                                                            // nome mais longo não conta
  CHECK(urlExpiryEpoch("https://h/x?X-Amz-Date=20261208T022440Z") == 0);              // sem Expires
  CHECK(urlExpiryEpoch("https://h/x?X-Amz-Date=20261208T022440Z&X-Amz-Expires=abc") == 0);
  CHECK(urlExpiryEpoch("https://h/x?X-Amz-Date=20261208T022440Z&X-Amz-Expires=999999") == 0);  // > 7 dias
  CHECK(urlExpiryEpoch("https://h/x?AWSAccessKeyId=A&Expires=1796697280&Signature=s") == 1796697280UL);  // SigV2
  CHECK(urlExpiryEpoch("https://h/x?Expires=1000") == 0);                              // absurdo
  CHECK(urlExpiryEpoch("https://h/firmware.bin") == 0);                                // sem query
  CHECK(urlExpiryEpoch(nullptr) == 0);
}

static void testTempoEOrcamento() {
  const uint32_t exp = 1796696680UL + 600UL;
  CHECK(secondsLeft(exp, 1796696690UL, true) == 590);
  CHECK(secondsLeft(exp, 1796697400UL, true) == -120);    // já expirou
  CHECK(secondsLeft(exp, 1796696690UL, false) == kUnknownLeft);  // sem relógio válido
  CHECK(secondsLeft(0, 1796696690UL, true) == kUnknownLeft);     // URL sem data
  CHECK(budgetMs(480000UL, kUnknownLeft, 20) == 480000UL);       // desconhecido: orçamento fixo
  CHECK(budgetMs(480000UL, 590, 20) == 480000UL);                 // URL folgada: fixo
  CHECK(budgetMs(480000UL, 300, 20) == 280000UL);                 // URL curta manda
  CHECK(budgetMs(480000UL, 20, 20) == 0);                         // dentro da margem: expirada
  CHECK(budgetMs(480000UL, -5, 20) == 0);
}

static StartInput base() {
  StartInput in{};
  in.fromBoot = false; in.alwaysClean = true; in.sdOk = true; in.lowMem = false; in.pendingVerify = false;
  in.cleanBoots = 0; in.maxCleanBoots = 2; in.urlLeftS = 590; in.minLeftS = 150;
  return in;
}

static void testDecisaoDeInicio() {
  StartInput in = base();
  CHECK(decideStart(in) == StartAction::CleanReboot);            // padrão 5.30.6: reinicia limpo
  in.fromBoot = true; in.cleanBoots = 1;
  CHECK(decideStart(in) == StartAction::Proceed);                // já veio limpo: baixa
  in.lowMem = true;
  CHECK(decideStart(in) == StartAction::AbortLowMem);            // limpo e ainda sem RAM: desiste (sem laço)
  in = base(); in.sdOk = false;
  CHECK(decideStart(in) == StartAction::Proceed);                // sem cartão: não arrisca as leituras da RAM
  in.lowMem = true;
  CHECK(decideStart(in) == StartAction::CleanReboot);            // ... a não ser que falte RAM (iria falhar)
  in = base(); in.alwaysClean = false;
  CHECK(decideStart(in) == StartAction::Proceed);                // chave desligada = comportamento 5.30.5
  in.lowMem = true;
  CHECK(decideStart(in) == StartAction::CleanReboot);            // plano B de antes continua
  in = base(); in.urlLeftS = 100;
  CHECK(decideStart(in) == StartAction::Proceed);                // URL quase vencendo: baixa sem reiniciar
  in.urlLeftS = kUnknownLeft;
  CHECK(decideStart(in) == StartAction::CleanReboot);            // sem relógio: usa o orçamento fixo
  in = base(); in.cleanBoots = 2;
  CHECK(decideStart(in) == StartAction::Proceed);                // limite de reinícios do job
  in = base(); in.pendingVerify = true;
  CHECK(decideStart(in) == StartAction::Proceed);                // em observação: reiniciar = rollback
  in.lowMem = true;
  CHECK(decideStart(in) == StartAction::AbortLowMem);
}

static void testDecisaoNaRetomada() {
  CHECK(retryNeedsReboot(true, false, 1, 2, 400, 150));          // RAM picotada na tentativa 2: reinicia
  CHECK(!retryNeedsReboot(false, false, 1, 2, 400, 150));        // RAM ok: só retoma
  CHECK(!retryNeedsReboot(true, false, 2, 2, 400, 150));         // sem reinício disponível: tenta assim mesmo
  CHECK(!retryNeedsReboot(true, false, 1, 2, 120, 150));         // URL sem tempo para baixar do zero
  CHECK(retryNeedsReboot(true, false, 0, 2, kUnknownLeft, 150));
  CHECK(!retryNeedsReboot(true, true, 0, 2, 400, 150));          // em observação: nunca reinicia
}

static void testAgrupamentoDasColetas() {
  using namespace wakegate;
  State s; Decision d;
  d = decide(s, 1000, 15000, 0);
  CHECK(d.immediate && d.deferAtMs == 0);                         // 1ª troca: coleta na hora
  d = decide(s, 3000, 15000, 0);
  CHECK(!d.immediate && d.deferAtMs == 16000);                    // 2ª dentro de 15 s: adiada para 1000+15000
  d = decide(s, 5000, 15000, 16000);
  CHECK(!d.immediate && d.deferAtMs == 0);                        // 3ª: a adiada já cobre
  d = decide(s, 6000, 15000, 3000);
  CHECK(!d.immediate && d.deferAtMs == 0);                        // adiada da válvula (antes) já mostra o estado
  d = decide(s, 7000, 15000, 30000);
  CHECK(!d.immediate && d.deferAtMs == 0);                        // qualquer adiada marcada cobre
  d = decide(s, 16000, 15000, 0);
  CHECK(!d.immediate && d.deferAtMs == 31000);                    // a adiada das 16 s contou: próxima só +15 s
  d = decide(s, 46000, 15000, 0);
  CHECK(d.immediate);                                             // passou o intervalo: na hora de novo

  // coleta normal da task apagou a adiada (pendente = 0) antes do horário: a próxima mudança
  // continua respeitando o intervalo a partir da adiada (que pode estar no futuro)
  State f; decide(f, 1000, 15000, 0); decide(f, 3000, 15000, 0);   // imediata às 1 s; adiada para 16 s
  d = decide(f, 5000, 15000, 0);
  CHECK(!d.immediate && d.deferAtMs == 31000);

  // cenário da bancada: 14 trocas em ~90 s (a cada ~6,5 s) -> antes 14 coletas; agora no máximo 1
  // coleta por janela de 15 s
  State b; uint32_t pend = 0; int imediatas = 0, adiadas = 0;
  for (int i = 0; i < 14; i++) {
    uint32_t t = 100000u + static_cast<uint32_t>(i) * 6500u;
    if (pend != 0 && static_cast<int32_t>(t - pend) >= 0) { adiadas++; pend = 0; }  // a task coletou
    Decision x = decide(b, t, 15000, pend);
    if (x.immediate) imediatas++;
    if (x.deferAtMs) pend = x.deferAtMs;
  }
  if (pend) adiadas++;
  CHECK(imediatas + adiadas <= 8);                                // ~1 a cada 15 s
  CHECK(imediatas + adiadas >= 6);                                // o estado continua chegando
  std::printf("  (bancada simulada: 14 trocas -> %d coletas: %d na hora + %d adiadas)\n",
              imediatas + adiadas, imediatas, adiadas);

  // estouro do millis
  State w; decide(w, 0xFFFFF000u, 15000, 0);
  Decision y = decide(w, 0xFFFFF000u + 5000u, 15000, 0);
  CHECK(!y.immediate && y.deferAtMs == static_cast<uint32_t>(0xFFFFF000u + 15000u));
  Decision z = decide(w, 0xFFFFF000u + 15000u, 15000, 0);
  CHECK(!z.immediate && z.deferAtMs == static_cast<uint32_t>(0xFFFFF000u + 30000u));  // atravessa o zero
  Decision v = decide(w, 0xFFFFF000u + 45000u, 15000, 0);
  CHECK(v.immediate);
}

int main() {
  testDataCivil();
  testExpiracaoDaUrl();
  testTempoEOrcamento();
  testDecisaoDeInicio();
  testDecisaoNaRetomada();
  testAgrupamentoDasColetas();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
