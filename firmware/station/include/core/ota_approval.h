#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/ota_approval.h
 * REVISÃO: 2026-12-12 UTC (v5.33.0, FW-OTA-APPROVE-01; achados F01/F02/F03 da auditoria externa
 *          de 11/12, conferidos no código)
 * PROPÓSITO: Regras puras da aprovação de uma versão nova depois do OTA (sem ESP-IDF, testáveis no PC:
 *   test_host/ota_approval_host_test.cpp).
 *   - F01: a versão só é aprovada se o verificador de assinatura dela passou no auto-teste do boot.
 *     Sem isso ela ficaria aprovada e recusaria todo OTA seguinte (só o USB consertaria). Recusada,
 *     ela espera o prazo absoluto de 10 min e volta para a versão anterior.
 *   - F02: aprovação só conta quando o bootloader aceitou (esp_ota_mark_app_valid_cancel_rollback
 *     == ESP_OK). Erro = continua pendente e tenta de novo depois de outra janela de MQTT estável.
 *   - F03: o prazo de 10 min vale enquanto a partição estiver pendente no bootloader, mesmo que a
 *     marca da aplicação na NVS não tenha sido gravada (energia caiu no fim do OTA).
 * ===================================================================================
 */
#include <stdint.h>

namespace otaapprove {

enum class Verdict : uint8_t {
  Wait,              // ainda não deu a janela de MQTT estável
  WaitHeap,          // deu a janela, mas a RAM livre está abaixo do mínimo
  RefuseVerifier,    // F01: verificador do OTA reprovado neste boot: nunca aprovar
  Approve,
};

inline const char* verdictName(Verdict v) {
  switch (v) {
    case Verdict::Wait:           return "aguardando";
    case Verdict::WaitHeap:       return "ram_baixa";
    case Verdict::RefuseVerifier: return "verificador_reprovado";
    case Verdict::Approve:        return "aprovar";
  }
  return "?";
}

/** Decide no fim da observação. `stableEnough` = janela contínua de MQTT completa. */
inline Verdict decide(bool stableEnough, uint32_t freeHeap, uint32_t minHeap, bool verifierFailed) {
  if (verifierFailed) return Verdict::RefuseVerifier;  // antes de tudo: não adianta esperar
  if (!stableEnough) return Verdict::Wait;
  if (freeHeap < minHeap) return Verdict::WaitHeap;
  return Verdict::Approve;
}

/** F03: o prazo absoluto de rollback vale se QUALQUER uma das duas pendências existir. */
inline bool deadlineApplies(bool partitionPendingInBootloader, bool appSelfTestPendingInNvs) {
  return partitionPendingInBootloader || appSelfTestPendingInNvs;
}

/** F02: depois de pedir a aprovação ao bootloader, a partição continua pendente se ele recusou. */
inline bool stillPendingAfterMark(bool wasPending, bool markOk) {
  return wasPending && !markOk;
}

}  // namespace otaapprove
