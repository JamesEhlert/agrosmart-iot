#pragma once
// =====================================================================================
// v5.33.2: travas do OTA para o jardim (só OTA depois da instalação). Regras puras, sem Arduino,
// testadas no PC (test_host/ota_guard_host_test.cpp).
//  - FW-OTA-RACE-01: entre "job retirado da fila" e "download em andamento" havia um instante em
//    que nenhuma marca estava ligada e o botão/agenda/emergência podiam abrir a válvula. A marca
//    `preparing` cobre esse intervalo e é desligada por guarda (RAII) em TODA saída da função.
//  - FW-OTA-BUDGET-01: o teto do OTA vale para começar uma tentativa E para o download em curso
//    (com uma folga), para a estação não ficar sem MQTT além do que a fila de RAM aguenta.
//  - FW-OTA-DIAG-01: OTA interrompido por reinício: o motivo real (energia, travamento, reset).
//  - v5.35.2 (FW-OTA-ACK-ORDER-01): marca "em andamento" que sobrou de um OTA que terminou.
// =====================================================================================
#include <stdint.h>
#include <string.h>

namespace otaguard {

// Alguma etapa do OTA em curso: não abrir a válvula (botão, agenda, emergência, comando).
inline bool busy(bool inProgress, bool jobPending, bool preparing) {
  return inProgress || jobPending || preparing;
}

// Liga a marca ao nascer e desliga ao sair do escopo (return, break, fim da função).
class FlagGuard {
 public:
  explicit FlagGuard(volatile bool& flag) : f_(flag) { f_ = true; }
  ~FlagGuard() { f_ = false; }
  FlagGuard(const FlagGuard&) = delete;
  FlagGuard& operator=(const FlagGuard&) = delete;
 private:
  volatile bool& f_;
};

// Tempo que falta até o prazo, sem sinal (vale com o millis() dando a volta em 49,7 dias).
inline uint32_t leftMs(uint32_t nowMs, uint32_t deadlineMs, uint32_t startMs) {
  const uint32_t total = deadlineMs - startMs;
  const uint32_t used = nowMs - startMs;
  return used >= total ? 0u : total - used;
}

// Vale a pena abrir uma conexão nova? Com menos que `minAttemptMs`, o handshake TLS e o pedido
// não terminam antes do prazo: melhor encerrar com `ota_deadline` do que começar.
inline bool canStartAttempt(uint32_t nowMs, uint32_t deadlineMs, uint32_t startMs, uint32_t minAttemptMs) {
  return leftMs(nowMs, deadlineMs, startMs) >= minAttemptMs;
}

// O download em curso passou do prazo + folga? (a folga deixa terminar um arquivo quase completo)
inline bool streamOverBudget(uint32_t nowMs, uint32_t deadlineMs, uint32_t startMs, uint32_t graceMs) {
  const uint32_t total = deadlineMs - startMs;
  const uint32_t used = nowMs - startMs;
  return used >= total && (used - total) >= graceMs;
}

// Motivo do reinício que interrompeu um download OTA (resumo do esp_reset_reason()).
enum InterruptKind : uint8_t { IntPower = 0, IntCrash = 1, IntSoftware = 2, IntExternal = 3, IntUnknown = 4 };

// Detalhe do ACK (o `reason` continua `ota_power_loss` por compatibilidade com a nuvem e o site).
inline const char* interruptDetail(InterruptKind k) {
  switch (k) {
    case IntPower:    return "interrupted_by_power_loss";
    case IntCrash:    return "interrupted_by_crash";
    case IntSoftware: return "interrupted_by_software_reset";
    case IntExternal: return "interrupted_by_external_reset";
    default:          return "interrupted_unknown_reset";
  }
}

inline const char* interruptText(InterruptKind k) {
  switch (k) {
    case IntPower:    return "queda de energia";
    case IntCrash:    return "travamento (pânico/watchdog)";
    case IntSoftware: return "reinício pelo próprio firmware";
    case IntExternal: return "reset externo (botão EN ou supervisor)";
    default:          return "reinício de motivo desconhecido";
  }
}

// v5.35.2 (FW-OTA-ACK-ORDER-01): no fim de um OTA que deu certo, a pendência de verificação é gravada ANTES
// de a marca "download em andamento" ser apagada (antes era o contrário, e uma queda de energia entre as duas
// gravações deixava o comando sem resposta final). Com a ordem nova, a queda nesse instante deixa as duas na
// NVS. No boot, a marca do MESMO comando que já tem verificação pendente é sobra: o download terminou. Ela é
// apagada sem ACK "failed"; quem responde é a verificação da versão nova (ou o aviso de volta de versão).
inline bool inProgressMarkIsLeftover(const char* inProgCmd, const char* pendingCmd, bool selfTestPending) {
  if (!selfTestPending || inProgCmd == nullptr || pendingCmd == nullptr) return false;
  if (inProgCmd[0] == '\0') return false;
  return strcmp(inProgCmd, pendingCmd) == 0;
}

}  // namespace otaguard
