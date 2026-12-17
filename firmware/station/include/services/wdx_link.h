#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/services/wdx_link.h
 * REVISÃO: 2026-12-16 UTC (v5.35.0, FW-WDX-01)
 * PROPÓSITO: Ligação da estação com o supervisor externo ESP32-C3 (pinos D4/D13, esp_timer de 250 ms,
 *            NVS e telemetria). A decisão fica em core/wdx_station.h (testada no PC).
 *
 *  - wdtFeedAndCheckIn(): substitui o esp_task_wdt_reset() em todo o firmware. Alimenta o watchdog de
 *    120 s E dá presença da tarefa atual ao sinal de vida (a tarefa é reconhecida pelo handle).
 *  - Sem tarefa nova: o tick roda no esp_timer (mesma tarefa do relógio da guarda da válvula).
 *  - Nada aqui mexe na válvula. O pior caso de um defeito neste arquivo é o D4 parar e o C3 reiniciar a
 *    estação (no máximo 3 vezes por hora), o que FECHA a válvula.
 * ===================================================================================
 */
#include <stddef.h>
#include <stdint.h>
#include "config/app_config.h"

/** Configura D4 (saída em 0) e D13 (entrada com pull-down), lê sys.wdx_n da NVS e liga o tick.
 *  Chamar no setup() DEPOIS de criar as 5 tarefas (os handles identificam quem deu presença). */
void wdxInit();

/** esp_task_wdt_reset() + presença da tarefa atual no sinal de vida. Pode ser chamada de qualquer
 *  tarefa (tarefa que não é uma das 5 só alimenta o watchdog). */
void wdtFeedAndCheckIn();

/** Chamada pela tarefa Net a cada volta: grava sys.wdx_n na NVS quando o C3 anunciou um reset e
 *  registra no log as mudanças do estado do C3 (fora do esp_timer, que não pode esperar a Flash). */
void wdxNetTick(uint32_t nowMs);

/** Texto do estado do C3 agora ("off", "absent", "ok", "irregular", "reset"): sys.wdx na telemetria. */
const char* wdxPeerName();

/** Quantas vezes, desde sempre, a estação viu o C3 anunciar que a reiniciou: sys.wdx_n (só > 0). */
uint32_t wdxResetCount();

/** Aviso de sono (WDX-SLEEP-01): para o tick, manda a rajada 0,1,0,1,0,1,0 (100 ms cada), segura o D4 em
 *  0 por 200 ms e solta o pino. Bloqueia ~1 s. Só chamar logo antes de um sono profundo de propósito
 *  (hoje: só o `c3 dorme` do build de bancada; depois o FW-PWR-LOWBAT-01). */
void wdxSleepNotice();

#if AGROSMART_BENCH_FAULTS
// ---- só o build de bancada (services/bench_faults.cpp) ----
void wdxBenchSetMuted(bool muted);          // c3 mudo / c3 volta
bool wdxBenchMuted();
void wdxBenchSetCheckInDropMask(uint8_t m);  // c3 tarefa: presenças das tarefas do bit ignoradas
uint8_t wdxBenchCheckInDropMask();
/** Texto de diagnóstico do `c3 estado` (nível do D4, idades das presenças, trocas do D13). */
void wdxBenchDescribe(char* out, size_t outSz);
uint8_t wdxBenchD4Level();
#endif
