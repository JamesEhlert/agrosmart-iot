#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/services/bench_faults.h
 * REVISÃO: 2026-12-16 UTC (v5.35.0, FW-WDX-01: testes do supervisor C3)
 * PROPÓSITO: Travamentos induzidos SÓ no build de bancada (AGROSMART_BENCH_FAULTS=1, gravado pela USB por
 *            tools/ota/gravar_build_bancada_c3.ps1). Comandos "c3 ..." digitados no monitor serial; regras em
 *            core/bench_cli.h; roteiro em docs/processo/roteiro-bancada-c3.md (privado).
 *            No build de campo este arquivo não declara nada e o .cpp fica vazio.
 * ===================================================================================
 */
#include "config/app_config.h"

#if AGROSMART_BENCH_FAULTS
/** Cria a tarefa que lê a serial (núcleo 1, prioridade baixa, fora do watchdog e do sinal de vida) e aplica
 *  os boots mudos guardados na NVS (c3 mudo N). Chamar no fim do setup(), depois de wdxInit(). */
void benchFaultsInit();
#endif
