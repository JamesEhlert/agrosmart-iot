#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/tls_mem_guard.h
 * REVISÃO: 2026-12-19 UTC (v5.35.2)
 * PROPÓSITO: Regra pura (sem hardware) da recuperação rápida quando o handshake TLS do MQTT
 *            falha por FALTA DE MEMÓRIA (FW-MQTT-STUCK-01 / FW-TLS-FRAG-01).
 *
 * Caso real (18/12/2026, fw 5.35.0): depois de uma remontagem do cartão a memória ficou
 * fragmentada (~92 KB livres, maior bloco ~32 KB). O Wi-Fi caiu 18 s e, na volta, 90 handshakes
 * seguidos falharam com -32512 (MBEDTLS_ERR_SSL_ALLOC_FAILED). A única regra que resolvia era a
 * de 30 min sem MQTT (mqtt_stuck): a estação ficou 30 min fora da nuvem e conectou em 7 s depois
 * do reinício. Só um reinício desfragmenta; esperar não ajuda.
 *
 * Regra: N falhas SEGUIDAS por falta de memória, durando pelo menos HOLD, pedem um reinício
 * controlado. Quem chama decide se pode (válvula fechada, sem OTA, limite por 24 h). Falha por
 * outro motivo (rede, tempo esgotado, credencial) zera a série: nesses casos reiniciar não ajuda
 * e valem as regras de sempre (30 min e 6 h). Uma pausa longa entre duas falhas começa série nova.
 * ===================================================================================
 */
#include <stdint.h>

namespace tlsmem {

/**
 * O erro do Mbed TLS é negativo: módulo de alto nível nos bits 7..14 e código de baixo nível nos
 * bits 0..6 (os dois podem vir somados, ex.: -0x4290 = RSA + MPI sem memória).
 * Valores conferidos no Mbed TLS 2.28.7 (o do núcleo Arduino-ESP32 2.0.17) e iguais no 3.6:
 *   SSL -0x7F00 (-32512), X509 -0x2880, PEM -0x1180, PK -0x3F80, ECP -0x4D80, MD -0x5180,
 *   CIPHER -0x6180; baixo nível: MPI -0x0010, ASN1 -0x006A.
 * Zero, positivo (número do socket de uma conexão que deu certo) e -1 (falha de socket) não são.
 */
inline bool isAllocFailure(int err) {
  if (err >= 0) return false;
  const uint32_t u = static_cast<uint32_t>(-static_cast<int64_t>(err));
  if (u > 0x7FFFu) return false;  // fora da faixa de erros do Mbed TLS
  const uint32_t hi = u & 0x7F80u;
  const uint32_t lo = u & 0x007Fu;
  if (lo == 0x10u || lo == 0x6Au) return true;
  if (lo != 0) return false;  // outro código de baixo nível somado: a causa é outra
  return hi == 0x7F00u || hi == 0x2880u || hi == 0x1180u || hi == 0x3F80u || hi == 0x4D80u ||
         hi == 0x5180u || hi == 0x6180u;
}

struct Config {
  uint16_t minStreak;  // falhas seguidas por memória para pedir o reinício
  uint32_t holdMs;     // ...e a série precisa durar pelo menos isto
  uint32_t maxGapMs;   // pausa maior que isto entre duas falhas = série nova
};

struct State {
  uint16_t streak = 0;   // falhas seguidas por falta de memória
  uint32_t firstMs = 0;  // começo da série (ou da última recusa do reinício)
  uint32_t lastMs = 0;   // última falha por memória
  uint32_t total = 0;    // falhas por memória desde o boot (só para o log)
};

enum class Action : uint8_t { None = 0, Reboot = 1 };

/** Conexão MQTT feita: a memória serviu, a série acabou. */
inline void onConnected(State& s) {
  s.streak = 0;
  s.firstMs = 0;
  s.lastMs = 0;
}

/**
 * Uma tentativa de conexão falhou. `memFailure` = o handshake devolveu erro de alocação
 * (isAllocFailure) ou a pré-checagem do maior bloco nem deixou tentar.
 * Relógio em milissegundos sem sinal: a volta do contador (49 dias) não atrapalha.
 */
inline Action onFailure(State& s, bool memFailure, uint32_t nowMs, const Config& c) {
  if (!memFailure) {
    onConnected(s);
    return Action::None;
  }
  if (s.total != UINT32_MAX) s.total++;
  if (s.streak == 0 || static_cast<uint32_t>(nowMs - s.lastMs) > c.maxGapMs) {
    s.streak = 0;
    s.firstMs = nowMs;
  }
  if (s.streak != UINT16_MAX) s.streak++;
  s.lastMs = nowMs;
  if (c.minStreak == 0) return Action::None;  // regra desligada
  if (s.streak >= c.minStreak && static_cast<uint32_t>(nowMs - s.firstMs) >= c.holdMs) return Action::Reboot;
  return Action::None;
}

/**
 * O reinício foi pedido e recusado (válvula aberta, OTA em andamento ou limite de reinícios em
 * 24 h). A série continua, mas o próximo pedido só sai depois de mais um HOLD: sem isto cada
 * tentativa (a cada ~25 s) pediria de novo e encheria o log.
 */
inline void onRebootRefused(State& s, uint32_t nowMs) {
  s.firstMs = nowMs;
}

}  // namespace tlsmem
