#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/services/blackbox.h
 * REVISÃO: 2026-12-14 UTC (v5.34.0, FW-BLACKBOX-01, FW-BLACKBOX-02 e FW-LOG-RBINTENT-01)
 * PROPÓSITO: "Caixa-preta" da estação: os avisos (WRN), erros (ERR) e marcos (MRK) do log,
 *   gravados no cartão para ler depois, sem o PC com o monitor serial aberto (no jardim não há).
 *
 *   Caminho de uma linha:
 *     LOGW/LOGE/LOGM (qualquer tarefa) -> logger (máscara + hora UTC) -> bbFeed() -> anel na
 *     memória RTC (core/bb_ring.h, 2 KB) -> bbFlushTick() na tarefa de rede (a dona do cartão),
 *     em lote a cada ~5 s -> /bb/AAAAMMDD.txt (core/bb_policy.h).
 *   - Nunca bloqueia válvula nem sensores: o anel não espera; cheio, sai a linha mais antiga
 *     e conta (sys.bb_drop).
 *   - Sem cartão (fora, falhando ou modo de sobrevivência) e com RAM baixa: não grava; as últimas
 *     linhas ficam no anel e vão para o cartão quando ele voltar, mesmo depois de um reinício.
 *   - Pânico/watchdog (FW-BLACKBOX-02): a memória RTC sobrevive, o boot seguinte confere o CRC
 *     e grava no cartão o que faltava (as linhas de antes do travamento).
 *   - Intenção de reinício (FW-LOG-RBINTENT-01): restartIntentRecord() grava o motivo na RTC
 *     antes de todo reinício por software; o boot seguinte explica o reset.
 *   Envio para fora pelo site: FW-BLACKBOX-03 (depois).
 * ===================================================================================
 */
#include <stddef.h>
#include <stdint.h>

/**
 * Logo no início do setup, ANTES da primeira linha de log. `powerOn` = o reset foi energia
 * ligada (a RTC tem lixo): zera o anel e a intenção. Nos outros, confere número mágico + CRC.
 */
void bbBootInit(bool powerOn);

/** Chamado pelo logger para cada linha ERR/WRN/MRK já mascarada. Não bloqueia. */
void bbFeed(const char* utc, uint32_t uptimeMs, const char* level, const char* task4,
            const char* msg, size_t msgLen);

/**
 * Depois do boot_id (initBootDiagnostics): marco do boot com o reset e a intenção do boot
 * anterior ("[BOOT] reset=sw_reset intencao=ota_clean_boot | boot anterior ...").
 */
void bbLogBootSummary(const char* resetReason);

/** sys.rb_why do boot: se ainda vazio e o boot veio de um reinício pedido, usa a intenção. */
void bbFillRbWhy(char* dst, size_t dstSz, const char* resetReason, uint32_t bootCount);

/**
 * Tarefa de rede, a cada volta do laço (barato quando não há o que fazer).
 * `canWrite` = cartão livre para gravar (sem OTA em andamento). `canDelete` = pode apagar dias
 * antigos agora (válvula fechada e sem OTA). Pega o sdMutex sozinho.
 */
void bbFlushTick(bool canWrite, bool canDelete);

/** Grava na RTC a intenção de reinício (motivo, uptime, hora, boot_id). Não reinicia. */
void restartIntentRecord(const char* why);

// Contadores desde o boot (telemetria só quando > 0).
uint32_t bbDroppedLines();  // sys.bb_drop: linhas que saíram do anel sem ir para o cartão
uint32_t bbCapLines();      // sys.bb_cap:  linhas não gravadas porque o dia passou de 1 MB
uint32_t bbWriteErrors();   // sys.bb_err:  gravações no cartão que falharam
