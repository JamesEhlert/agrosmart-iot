#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/off_stale.h
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-12 UTC (v5.33.0 FW-OFF-STALE-01, junto do CMD-OFF-LOST-01)
 * PROPÓSITO: Regra pura "este DESLIGAR chegou atrasado e não pode fechar uma rega MAIS NOVA?".
 *
 * Com a sessão MQTT persistente (CMD-OFF-LOST-01), o broker reentrega na reconexão um DESLIGAR
 * publicado durante a queda. Se, nesse meio-tempo, a estação começou outra rega (botão da caixa ou
 * rega de emergência), esse DESLIGAR velho não é sobre ela. Regra:
 *   - só é "atrasado" se TUDO for conhecido: issued_at do OFF, hora em que a rega ativa começou
 *     (relógio NTP da estação) e o id da rega ativa;
 *   - o OFF que mira a rega ativa (`cancel_command_id` = ativa) SEMPRE fecha;
 *   - atrasado = emitido mais de OFF_STALE_SKEW_S antes de a rega ativa começar.
 * Em qualquer dúvida a resposta é "não é atrasado" e a válvula FECHA (lado seguro).
 * ===================================================================================
 */
#include <stdint.h>
#include <string.h>

namespace agrooff {

/** Folga entre o relógio do servidor (issued_at) e o NTP da estação. */
static constexpr int64_t OFF_STALE_SKEW_S = 5;

inline bool offIsStale(int64_t offIssuedAt, uint32_t activeStartEpoch,
                       const char* cancelCommandId, const char* activeCommandId) {
  if (offIssuedAt <= 0 || activeStartEpoch == 0) return false;
  if (activeCommandId == nullptr || activeCommandId[0] == '\0') return false;
  if (cancelCommandId != nullptr && cancelCommandId[0] != '\0' &&
      strcmp(cancelCommandId, activeCommandId) == 0) return false;
  return offIssuedAt + OFF_STALE_SKEW_S < static_cast<int64_t>(activeStartEpoch);
}

}  // namespace agrooff
