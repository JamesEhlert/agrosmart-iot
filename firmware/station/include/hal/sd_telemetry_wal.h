#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/hal/sd_telemetry_wal.h
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-07 UTC (v5.28.2)
 * PROPÓSITO: Fila Write-Ahead Log (WAL) segmentada no cartão MicroSD (/queue),
 *            reconciliação de segmentos, cache atômico O(1) de bytes pendentes,
 *            flush resiliente para nuvem, histórico CSV diário e drain pré-reboot.
 * CHANGELOG v5.28.2 (FW-TEL-1):
 * - O envio da fila avança um cursor só em RAM; o cursor da NVS (que apaga segmentos) só avança
 *   depois de g_telConfirmMs com a mesma sessão MQTT viva. Queda antes disso = reenvio.
 * CHANGELOG v5.28.0:
 * - Histórico CSV em /historico/AAAA/MM/ (a raiz FAT16 tem só 512 entradas) e migração
 *   única que MOVE os CSV antigos da raiz (nada é apagado).
 * - Falha no CSV não derruba mais a fila (contador g_csvErrors).
 * - Leitura da fila distingue OK / fim / ausente / erro: erro nunca pula segmento.
 * - Remoção de segmento conferida (g_sdDeleteErrors) e repetida no reconcile.
 * - Cauda cortada por queda de energia é selada no boot (g_sdTornTails).
 * - Fila cheia conta em g_queueFullRejects (a perda é contada só por quem descarta).
 * - Formato da fila e chaves da NVS inalterados: compatível com voltar para a 5.27.0.
 * ===================================================================================
 */
#include <Arduino.h>
#include <atomic>
#include <stdint.h>
#include <stddef.h>
#include "config/app_config.h"
#include "config/system_types.h"

extern volatile bool g_sdOk;
extern char          g_netSharedJsonBuf[1536];

extern std::atomic<uint32_t> g_cachedQueueBytes;
extern std::atomic<bool>     g_queueBytesDirty;
extern uint32_t              g_appendCounter;
extern uint32_t              g_sdLastReinitMs;

// v5.28.0: métricas do cartão (publicadas em sys.*)
extern std::atomic<uint32_t> g_csvErrors;         // sys.csv_err
extern std::atomic<uint32_t> g_sdDeleteErrors;    // sys.sd_del_err
extern std::atomic<uint32_t> g_sdTornTails;       // sys.sd_torn
extern std::atomic<uint32_t> g_queueFullRejects;  // sys.q_full
extern uint32_t              g_histMigrated;      // CSV movidos da raiz no boot (log)
// v5.28.1
extern std::atomic<uint32_t> g_sdAppendRepairs;   // sys.sd_repair (linhas regravadas da RAM)
extern std::atomic<uint32_t> g_sdAppendLost;      // sys.sd_lost   (trechos perdidos sem cópia)
extern std::atomic<uint32_t> g_sdVerifyFails;     // sys.sd_vfail  (conferência pós-gravação falhou)
extern uint32_t              g_sdBootAttempts;    // sys.sd_boot_try
// v5.28.2 (FW-TEL-1): confirmação adiada da telemetria
extern uint32_t              g_telConfirmMs;      // janela de confirmação (0 = confirma na hora)
extern std::atomic<uint32_t> g_telResent;         // sys.tel_resent (linhas devolvidas para reenvio)
extern std::atomic<uint32_t> g_telInflightLines;  // sys.tel_unconf (enviadas, ainda sem confirmação)
// v5.30.0 (SD-2/SD-5/SD-6): espaço do cartão e limpeza do histórico
extern std::atomic<uint32_t> g_sdFreeMb;          // sys.sd_free_mb
extern std::atomic<uint32_t> g_sdUsedPct;         // sys.sd_used_pct
extern std::atomic<bool>     g_sdSpaceKnown;      // a medida acima vale
extern std::atomic<uint32_t> g_histDeleted;       // sys.hist_del (dias apagados desde o boot)
extern std::atomic<int32_t>  g_histOldestDay;     // dia (desde 1970) mais antigo guardado; -1 = não sabe
/** v5.30.0: true quando há medida de espaço ou limpeza a fazer (barato; chame antes do Run). */
bool sdHousekeepingDue();
/** v5.30.0: mede o espaço e, se for a hora, apaga histórico antigo (SD-2). `allowWork` = válvula
 *  fechada e sem OTA. Nunca toca em /queue. Pega o sdMutex sozinho. */
void sdHousekeepingRun(uint32_t nowEpoch, bool allowWork);

/** Resultado de uma leitura da fila (v5.28.0): erro nunca é confundido com fim. */
enum SdReadResult : uint8_t {
  SD_READ_OK = 0,       // linha lida (pode estar truncada/corrompida: quem lê valida)
  SD_READ_EOF = 1,      // offset no fim do segmento (segmento consumido)
  SD_READ_MISSING = 2,  // segmento não existe no cartão
  SD_READ_ERROR = 3,    // falha transitória (mutex, abrir, seek): NÃO avançar
};
void     queueMakeSegPath(uint32_t segId, char* out, size_t outSz);
bool     sdQueueEnsureDirLocked();
bool     sdQueueFindMinMaxLocked(uint32_t& minSeg, uint32_t& maxSeg, uint32_t& count);
uint32_t sdQueueSegSizeLocked(uint32_t segId);
uint32_t sdQueueComputeTotalBytesLocked();
uint32_t sdQueueTotalBytes(bool forceRecalc = false);
void     sdReconcilePendingState(const char* reason);
bool     sdBeginWithFreq(uint32_t freqHz);
bool     sdInit();
/** v5.28.1: montagem do boot com novas tentativas (SD_BOOT_MOUNT_ATTEMPTS, espera crescente). */
bool     sdInitBoot();
/** v5.28.1: migra a raiz para /historico na primeira montagem bem-sucedida do boot (uma vez). */
uint32_t sdMigrateLegacyCsvOnce(uint32_t budgetMs);
void     sdMarkErrorAndTriggerReinit(const char* context);
/** v5.32.2: segundos desde o último sdMarkErrorAndTriggerReinit (só faz sentido com sd_err > 0). */
uint32_t sdSecondsSinceLastError();
void     sdTryReinit();
bool     sdIsMounted();  // v5.35.2 (FW-SD-REMOUNT-FRAG-01): montado agora (mesmo marcado com erro)

bool     isValidJsonEnvelope(const char* line, uint32_t len);
bool     sdAppendPendingLine(const char* line, uint32_t len);
bool     sdQueueReadLine(uint32_t segId, uint32_t offset, char* outLine, size_t maxLen,
                         uint32_t& nextOffset, uint32_t& segSize, uint32_t& outLen, bool& truncated);
SdReadResult sdQueueReadLineEx(uint32_t segId, uint32_t offset, char* outLine, size_t maxLen,
                               uint32_t& nextOffset, uint32_t& segSize, uint32_t& outLen,
                               bool& truncated);
/** Acrescenta uma linha ao CSV do dia da amostra. Falha só incrementa g_csvErrors. */
bool     sdCsvAppendRow(const TelemetryData& d, const char* status);
/** Move os CSV antigos da raiz para /historico (uma vez por boot, com limite de tempo). */
uint32_t sdMigrateLegacyCsv(uint32_t budgetMs);
bool     pendingFlushTick(bool force = false);
void     gracefulDrainBeforeOtaReboot(const char* contextLabel);
/** v5.28.2: bytes da fila que ainda não foram enviados nenhuma vez (o resto aguarda confirmação). */
uint32_t sdQueueUnsentBytes();
/** v5.28.2: linhas enviadas que ainda aguardam a confirmação (sessão MQTT viva por g_telConfirmMs). */
uint32_t sdTelInflightLines();