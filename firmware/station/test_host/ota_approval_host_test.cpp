// =====================================================================================
// v5.33.0 (FW-OTA-APPROVE-01): testes nativos (PC) das regras de aprovação depois do OTA.
// Achados F01/F02/F03 da auditoria externa de 11/12 (conferidos no código da 5.33.0).
// Compilar: g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/ota_approval_host_test.cpp -o t && ./t
// =====================================================================================
#include "core/ota_approval.h"
#include <cstdio>

using otaapprove::Verdict;
static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

static const uint32_t MIN_HEAP = 25000u;  // OTA_OBSERVATION_MIN_HEAP_BYTES

static void testCaminhoNormal() {
  CHECK(otaapprove::decide(false, 90000u, MIN_HEAP, false) == Verdict::Wait);
  CHECK(otaapprove::decide(true, 90000u, MIN_HEAP, false) == Verdict::Approve);
  CHECK(otaapprove::decide(true, MIN_HEAP, MIN_HEAP, false) == Verdict::Approve);       // fronteira: igual passa
  CHECK(otaapprove::decide(true, MIN_HEAP - 1, MIN_HEAP, false) == Verdict::WaitHeap);  // 24.999 B espera
}

// F01: MQTT perfeito e RAM sobrando não bastam se o verificador do OTA reprovou neste boot.
static void testVerificadorReprovadoNuncaAprova() {
  CHECK(otaapprove::decide(true, 200000u, MIN_HEAP, true) == Verdict::RefuseVerifier);
  CHECK(otaapprove::decide(false, 200000u, MIN_HEAP, true) == Verdict::RefuseVerifier);
  CHECK(otaapprove::decide(true, 1000u, MIN_HEAP, true) == Verdict::RefuseVerifier);
}

// F03: energia caiu entre selecionar a partição e gravar a marca na NVS -> só a pendência física.
static void testPrazoValeComQualquerPendencia() {
  CHECK(otaapprove::deadlineApplies(true, true));
  CHECK(otaapprove::deadlineApplies(true, false));    // caso do achado: antes não tinha prazo
  CHECK(otaapprove::deadlineApplies(false, true));
  CHECK(!otaapprove::deadlineApplies(false, false));  // boot normal: nada a vigiar
}

// F02: erro do bootloader ao aprovar = continua pendente (antes virava "aprovado" na RAM).
static void testErroAoAprovarContinuaPendente() {
  CHECK(otaapprove::stillPendingAfterMark(true, false));
  CHECK(!otaapprove::stillPendingAfterMark(true, true));
  CHECK(!otaapprove::stillPendingAfterMark(false, false));
  CHECK(!otaapprove::stillPendingAfterMark(false, true));
}

static void testNomes() {
  CHECK(otaapprove::verdictName(Verdict::RefuseVerifier)[0] == 'v');
  CHECK(otaapprove::verdictName(Verdict::Approve)[0] == 'a');
}

int main() {
  testCaminhoNormal();
  testVerificadorReprovadoNuncaAprova();
  testPrazoValeComQualquerPendencia();
  testErroAoAprovarContinuaPendente();
  testNomes();
  std::printf("ota_approval: %d verificacoes OK, %d falha(s)\n", g_pass, g_fail);
  return g_fail == 0 ? 0 : 1;
}
