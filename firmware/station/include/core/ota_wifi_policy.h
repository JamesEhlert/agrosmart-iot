#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/ota_wifi_policy.h
 * REVISÃO: 2026-12-07 UTC (v5.30.2, FW-MEM-4)
 * PROPÓSITO: O que fazer enquanto o OTA espera o Wi-Fi voltar, em função do tempo sem rede.
 *   Antes (até a 5.30.1) o rádio era desligado e religado no início de CADA tentativa, o que
 *   realocava os buffers do Wi-Fi e fragmentava a RAM (mínimo 22,6 -> 19,5 -> 16,4 KB em dois
 *   OTAs de 07/12). Agora:
 *   - até `lightMs`: só espera (a reconexão automática do core já tenta sozinha);
 *   - a partir de `lightMs`: pede nova associação, 1 vez por espera (rádio continua ligado);
 *   - a partir de `restartMs`: reinicia o rádio, no máximo 1 vez por job de OTA.
 *   Puro e testado no PC.
 * ===================================================================================
 */
#include <stdint.h>

namespace otawifi {

enum Action : uint8_t { Wait = 0, Reassociate = 1, RestartRadio = 2 };

inline Action next(uint32_t elapsedMs, bool reassocDone, bool restartUsedThisJob,
                   uint32_t lightMs, uint32_t restartMs) {
  if (!restartUsedThisJob && elapsedMs >= restartMs) return RestartRadio;
  if (!reassocDone && elapsedMs >= lightMs) return Reassociate;
  return Wait;
}

}  // namespace otawifi
