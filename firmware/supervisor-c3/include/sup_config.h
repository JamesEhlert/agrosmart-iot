// =====================================================================================
// AgroSmart V5 — supervisor externo ESP32-C3 SuperMini (HW-466AB): parâmetros
// sup 1.0.0 (14/12/2026). Projeto: docs/hardware/supervisor-externo-c3.md (privado) § 4, § 7.
// Bateria: § 6 de public-docs/docs/hardware/energia-e-reserva.md (SUP-BAT-01, WDX-SLEEP-01).
// Sem segredos: este firmware não usa rede, senha, certificado nem secrets.h.
// =====================================================================================
#pragma once
#include <cstdint>

namespace supcfg {

// ---------------------------------------------------------------- pinos do C3
// Nenhum fio do C3 vai ao GPIO26 nem ao relé (regra S1): o pior que ele faz é reiniciar a estação.
constexpr int PIN_PEER_IN = 3;   // <- D4 da estação (R1 3,3 kΩ em série, R2 47 kΩ para o GND)
constexpr int PIN_BEAT_OUT = 1;  // -> D13 da estação (R3 3,3 kΩ em série; R4 47 kΩ do lado da estação)
constexpr int PIN_EN_RESET = 10; // -> EN da estação (R5 470 Ω, ponte J1). SÓ entrada ou dreno aberto em 0
constexpr int PIN_VBAT_ADC = 0;  // <- BAT+ por R7/R8 100 kΩ + C7 100 nF (ADC1 canal 0)

// ---------------------------------------------------------------- vigia
constexpr uint8_t ARM_EDGES = 3;              // arma depois de 3 trocas espaçadas desde que ligou (S5)
constexpr uint32_t TIMEOUT_MS = 300000;       // 5 min sem troca no D4 -> reset (> 120 s do TWDT da estação)
constexpr uint32_t RESET_PULSE_MS = 200;      // EN em 0 V por 200 ms (mínimo do ESP32: 50 µs)
constexpr uint32_t GRACE_MS = 180000;         // 3 min de carência depois de cada reset (boot, Wi-Fi, TLS)
constexpr uint8_t RECOVER_EDGES = 3;          // 3 trocas espaçadas depois do reset = a estação voltou
constexpr uint8_t MAX_SERIES = 3;             // até 3 resets seguidos sem a estação voltar...
constexpr uint32_t HOLDOFF_MS = 3600000;      // ...depois espera 1 h e tenta 1 vez por hora
constexpr uint8_t MAX_RESETS_PER_WINDOW = 3;  // teto absoluto: 3 resets em qualquer janela de 60 min
constexpr uint32_t RESET_WINDOW_MS = 3600000;

// ---------------------------------------------------------------- sono (WDX-SLEEP-01, SUP-BAT-01)
constexpr uint32_t WAKE_GUARD_MS = 300000;    // acordou pelo GPIO3 e não armou em 5 min -> volta a dormir
constexpr uint32_t SLEEP_CHECK_S = 1800;      // dormindo, acorda a cada 30 min para medir a célula

// ---------------------------------------------------------------- bateria (mesmos limites da estação)
constexpr uint32_t BAT_VALID_MIN_MV = 2500;   // abaixo disso = "sem medição" (sem bateria, fio solto)
constexpr uint32_t BAT_SLEEP_MV = 3450;       // < 3,45 V: estação dorme; C3 dá no máximo 1 reset e dorme
constexpr uint32_t BAT_SLEEP_EXIT_MV = 3500;  // histerese de 0,05 V para sair de "baixa"
constexpr uint32_t BAT_RECOVERED_MV = 3600;   // >= 3,60 V acordado por tempo = a tomada voltou (carregando)
constexpr uint32_t BAT_EMPTY_MV = 3300;       // < 3,30 V: para de acordar por tempo
constexpr uint8_t BAT_CONFIRM_READS = 3;      // 3 leituras seguidas do mesmo lado do limite
constexpr uint32_t BAT_PERIOD_MS = 30000;     // 1 leitura a cada 30 s
constexpr uint32_t BAT_DIVIDER_RATIO_MILLI = 2000;  // R7 = R8 = 100 kΩ -> célula / 2 no pino
#ifndef SUP_BAT_CAL_GAIN_MILLI
#define SUP_BAT_CAL_GAIN_MILLI 1000  // ajuste com o multímetro na montagem (1 % dos resistores)
#endif
constexpr uint32_t BAT_CAL_GAIN_MILLI = SUP_BAT_CAL_GAIN_MILLI;

// ---------------------------------------------------------------- laço
constexpr uint32_t TICK_MS = 500;   // sono leve de até 500 ms (o GPIO3 acorda antes a cada troca)
constexpr uint32_t POLL_MS = 5;     // bancada (sem sono leve): lê o GPIO3 a cada 5 ms
constexpr uint32_t TWDT_S = 5;      // watchdog do próprio C3: laço travado = reinício (e o EN fica solto)

}  // namespace supcfg
