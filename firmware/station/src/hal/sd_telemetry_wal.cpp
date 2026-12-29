/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/hal/sd_telemetry_wal.cpp
 * RESPONSÁVEL PELA ALTERAÇÃO: Organização e robustez do cartão SD (v5.28.0)
 * REVISÃO: 2026-12-16 UTC (v5.34.1 FW-LOG-FLUSH-01: "[SD][FLUSH] fim" em INF só com falha, erro de leitura
 *          ou fila drenando; a rodada normal vai em DBG)
 * REVISÃO ANTERIOR: 2026-12-12 UTC (v5.33.0 FW-SD-SKIP-01: falha no meio da linha = erro de leitura; linha inválida
 *          é relida antes do descarte)
 * REVISÃO ANTERIOR: 2026-12-06 UTC
 * PROPÓSITO: Implementação da fila persistente WAL no MicroSD (/queue) protegida por
 *            sdMutex, envio Store-and-Forward e esvaziamento seguro antes de reboot.
 * CHANGELOG 2026-12-10 (v5.32.2) - cartão tirado e recolocado na bancada:
 * - FW-SD-RAM-01: montagem com SD_MAX_OPEN_FILES (3) vagas de arquivo em vez das 5 do núcleo
 *   (~4,1 KB de RAM por vaga). A estação abre 1 arquivo por vez, sempre com o sdMutex.
 * - FW-SD-HEALTH-01: sdSecondsSinceLastError() alimenta sys.sd_err_ago (o site separa um erro
 *   antigo já recuperado de um cartão falhando agora).
 * CHANGELOG 2026-12-07 (v5.30.0) - cartão sem surpresa:
 * - SD-5: o teto da fila deixa de ser fixo em 16 MB (~4 dias sem internet a 1,36 KB/30 s) e
 *   cresce enquanto sobrar QUEUE_FREE_RESERVE_BYTES livre no cartão, até QUEUE_MAX_BYTES_HARD
 *   (64 MB, ~16 dias). Sem medida do cartão: o teto antigo (16 MB). Bateu no teto: pede uma
 *   limpeza urgente do histórico (a fila vale mais que o histórico CSV, que já está na nuvem).
 * - SD-2: sdHousekeepingRun() apaga dias do /historico mais velhos que HIST_RETENTION_DAYS (180)
 *   ou, com o cartão abaixo de HIST_MIN_FREE_PCT (20%) livre, os mais antigos primeiro; nunca o
 *   dia de hoje, nunca sem relógio válido, nunca /queue nem /historico/sem_data; no máximo
 *   SD_HK_MAX_DELETES_PER_PASS por rodada (continua 15 s depois); pastas vazias saem.
 * - SD-6: uso do cartão (sys.sd_free_mb, sys.sd_used_pct) a cada 10 min e dias de histórico
 *   guardados (sys.hist_days), dias apagados (sys.hist_del).
 * - Pedido urgente com intervalo mínimo (15 s depois de apagar algo, 60 s se nada saiu): com a
 *   fila cheia e nada para apagar, as recusas não viram um laço de medidas no cartão.
 * - Relógio inválido: nada é apagado; o aviso sai uma vez por episódio.
 * - Log [SD][HIST] quando apaga e um resumo ("Verificação") na primeira rodada de cada boot.
 * CHANGELOG 2026-12-07 (v5.30.2):
 * - Conferência que falhou e foi corrigida vira aviso (WRN), com uma linha de "corrigida" também
 *   na 2a tentativa; ERR fica para falha de verdade ou perda.
 * CHANGELOG 2026-12-07 (v5.30.1):
 * - "histórico desde" correto também na rodada parcial (antes: "-" até a limpeza terminar).
 * CHANGELOG 2026-12-06 (v5.28.1):
 * - Montagem no boot com novas tentativas (sdInitBoot) e auto-recuperação a cada 5 s nos 2
 *   primeiros minutos: o cartão falhava sempre na 1a montagem (f_mount (3)) e só voltava aos 30 s.
 * - Migração para /historico roda na PRIMEIRA montagem bem-sucedida do boot (antes só rodava se a
 *   montagem do setup() desse certo; por isso a 5.28.0 nunca migrou).
 * - Fila: cada gravação é conferida (tamanho real do arquivo depois de fechar). As últimas
 *   SD_WAL_VERIFY_RING linhas ficam em RAM; se o arquivo aparecer MENOR que o esperado (uma
 *   gravação anterior sumiu: seq 240738 em 2026-12-06), as linhas perdidas são regravadas.
 *   Métricas: sys.sd_repair, sys.sd_lost, sys.sd_vfail, sys.sd_boot_try.
 * - Drenagem antes do reboot tenta remontar o cartão e, sem cartão, publica direto no MQTT.
 * CHANGELOG 2026-12-06 (v5.28.0):
 * - Histórico CSV em /historico/AAAA/MM/telemetria_AAAA-MM-DD.csv (data UTC da amostra),
 *   cabeçalho em todo arquivo novo; migração única que MOVE os CSV da raiz (FAT16: raiz
 *   limitada a 512 entradas). Falha no CSV não marca mais o cartão como defeituoso.
 * - Leitura da fila com resultado explícito (OK/EOF/AUSENTE/ERRO): ERRO interrompe a rodada
 *   sem pular o segmento (antes o cursor podia passar por cima de dados não enviados).
 * - Remoção de segmento conferida; falhas são repetidas no reconcile. Segmento antigo abaixo
 *   do cursor sem origem conhecida é REENVIADO uma vez (a gravação na nuvem é idempotente:
 *   chave device_id + timestamp).
 * - Cauda cortada (queda de energia no meio da gravação) é selada com '\n' no boot/reinit.
 * - Validação de linha completa (JSON balanceado + uma telemetry_id).
 * - Nome de segmento estrito; falha ao listar /queue não zera mais o cursor.
 * - Fila cheia conta em g_queueFullRejects; a perda continua contada por quem descarta.
 * CHANGELOG 2026-11-21 (v5.23.2):
 * - Corrige reconciliação em `sdReconcilePendingState()` que revertia `g_pendingSegWrite`
 *   para `maxSeg` após rotação de segmento cheio (causava repetição de `Rotacionado para seg=N`).
 * - Zera ponteiros (`segR=0, segW=0, off=0`) ao remover o último segmento drenado.
 * ===================================================================================
 */
#include "hal/sd_telemetry_wal.h"
#include "config/board_pins.h"
#include "core/health_rules.h"
#include "core/log_gate.h"
#include "core/sd_layout.h"
#include "core/sd_space.h"
#include "core/time_math.h"
#include "hal/nvs_store.h"
#include "hal/rtc_time_service.h"
#include "services/diagnostics_service.h"
#include "services/wdx_link.h"
#include "services/logger.h"
#include "tasks/rtos_sync.h"
#include <SPI.h>
#include <SD.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <esp_task_wdt.h>
#include <esp_timer.h>

extern PubSubClient  client;
extern volatile bool g_mqttConnected;

void flushAckQueueTick();
bool mqttPublish(const char* topic, const uint8_t* payload, uint32_t len, bool retained = false);

volatile bool g_sdOk = false;
char          g_netSharedJsonBuf[1536];

std::atomic<uint32_t> g_cachedQueueBytes{0};
std::atomic<bool>     g_queueBytesDirty{true};
uint32_t              g_appendCounter  = 0;
uint32_t              g_sdLastReinitMs = 0;

std::atomic<uint32_t> g_csvErrors{0};
std::atomic<uint32_t> g_sdDeleteErrors{0};
std::atomic<uint32_t> g_sdTornTails{0};
std::atomic<uint32_t> g_queueFullRejects{0};
// v5.30.0 (SD-2/SD-5/SD-6): espaço do cartão e limpeza do histórico
std::atomic<uint32_t> g_sdFreeMb{0};
std::atomic<uint32_t> g_sdUsedPct{0};
std::atomic<bool>     g_sdSpaceKnown{false};
std::atomic<uint32_t> g_histDeleted{0};
std::atomic<int32_t>  g_histOldestDay{-1};
static uint64_t       s_sdTotalBytes = 0;   // protegidos pelo sdMutex
static uint64_t       s_sdFreeBytes = 0;
static uint64_t       s_queueAtRefresh = 0;
static uint32_t       s_hkUrgentNotBeforeMs = 0;  // intervalo mínimo entre limpezas "urgentes"
static bool           s_hkClockWarned = false;
static bool           s_hkSummaryLogged = false;  // resumo uma vez por boot  // tamanho da fila no instante da medida do espaço
static bool           s_sdStatsOk = false;
static uint32_t       s_spaceNextMs = 0;
static uint32_t       s_hkNextMs = SD_HK_FIRST_DELAY_MS;
static std::atomic<bool> s_hkUrgent{false};
uint32_t              g_histMigrated = 0;
// v5.28.1
std::atomic<uint32_t> g_sdAppendRepairs{0};  // linhas da fila regravadas a partir da RAM
std::atomic<uint32_t> g_sdAppendLost{0};     // trechos perdidos sem cópia em RAM
std::atomic<uint32_t> g_sdVerifyFails{0};    // conferências pós-gravação que falharam
uint32_t              g_sdBootAttempts = 0;  // tentativas usadas na montagem do boot
static bool           s_migrationDone = false;

// ---- v5.28.1: conferência da fila (WAL-VERIFY) ----
struct WalRecent {
  uint32_t seg;
  uint32_t off;
  uint16_t len;
  char     line[PENDING_LINE_MAX + 1];
};
static WalRecent s_walRecent[SD_WAL_VERIFY_RING];
static uint8_t   s_walRecentCount = 0;   // mais antiga primeiro
static bool      s_walTrackValid = false;
static uint32_t  s_walTrackSeg = 0;
static uint32_t  s_walTrackSize = 0;     // tamanho esperado do segmento após a última gravação

/** Esquece o que sabe do segmento de escrita (remoção, remontagem, troca de segmento). */
static void walTrackInvalidate() {
  s_walTrackValid = false;
  s_walRecentCount = 0;
}

static void walRecentPush(uint32_t seg, uint32_t off, const char* line, uint32_t len) {
  if (len > PENDING_LINE_MAX) return;
  if (s_walRecentCount == SD_WAL_VERIFY_RING) {
    memmove(&s_walRecent[0], &s_walRecent[1], sizeof(WalRecent) * (SD_WAL_VERIFY_RING - 1));
    s_walRecentCount--;
  }
  WalRecent& r = s_walRecent[s_walRecentCount++];
  r.seg = seg;
  r.off = off;
  r.len = static_cast<uint16_t>(len);
  memcpy(r.line, line, len);
  r.line[len] = '\0';
}

static uint32_t walFileSizeLocked(const char* path) {
  uint32_t sz = 0;
  if (SD.exists(path)) {
    File s = SD.open(path, FILE_READ);
    if (s) { sz = static_cast<uint32_t>(s.size()); s.close(); }
  }
  return sz;
}

static bool walWriteLineLocked(const char* path, const char* line, uint32_t len) {
  File f = SD.open(path, FILE_APPEND);
  if (!f) return false;
  size_t w = f.write(reinterpret_cast<const uint8_t*>(line), len);
  size_t w2 = f.write('\n');
  f.flush();
  f.close();
  return (w == len) && (w2 == 1);
}

// Segmentos já ENTREGUES cuja remoção falhou nesta execução: o reconcile tenta de novo.
static uint32_t s_undeletedSegs[8];
static uint32_t s_undeletedCount = 0;
// Último segmento antigo reenviado por precaução (evita reenviar em laço se o cartão
// recusar a remoção sempre).
static uint32_t s_replayedFromSeg = 0xFFFFFFFFUL;

// ======================================================================================
// v5.28.2 (FW-TEL-1): CONFIRMACAO ADIADA DA TELEMETRIA
// A telemetria vai em QoS 0: publish() OK so quer dizer que os bytes sairam da placa. No teste
// de 06-07/12 a seq 241004 foi "enviada" no segundo em que o roteador desligou e se perdeu.
// Agora o envio avanca um cursor SO EM RAM (marcas); o cursor gravado na NVS (g_pendingSegRead/
// g_pendingOffset, que manda apagar segmentos) so avanca quando a mesma sessao MQTT continua
// viva por g_telConfirmMs depois do envio (2 x keepalive + folga: se a conexao tivesse morrido,
// o PubSubClient ja teria derrubado a sessao por falta de PINGRESP). Se a sessao cair antes,
// as linhas voltam a ser enviadas (a nuvem grava por device_id + timestamp: reenvio nao duplica).
// ======================================================================================
uint32_t g_telConfirmMs = TEL_CONFIRM_MS;          // 0 = confirma na hora (comportamento antigo)
std::atomic<uint32_t> g_telResent{0};              // sys.tel_resent
std::atomic<uint32_t> g_telInflightBytes{0};
std::atomic<uint32_t> g_telInflightLines{0};       // sys.tel_unconf

struct TelMark { uint32_t seg; uint32_t off; uint32_t sentMs; uint32_t bytes; uint32_t lines; };
static TelMark  s_telMarks[TEL_INFLIGHT_MARKS];
static uint32_t s_telMarkCount = 0;
static uint32_t s_telBaseSeg = 0, s_telBaseOff = 0;   // cursor gravado quando as marcas valem
static uint32_t s_telSession = 0;                      // sessao MQTT das marcas

static bool posLE(uint32_t aSeg, uint32_t aOff, uint32_t bSeg, uint32_t bOff) {
  return (aSeg < bSeg) || (aSeg == bSeg && aOff <= bOff);
}

/** Descarta as marcas: as linhas enviadas sem confirmacao voltam a ser enviadas. */
static void telInflightReset(const char* why) {
  uint32_t lines = g_telInflightLines.load();
  if (lines > 0) {
    g_telResent += lines;
    LOGW("[SD][TEL] %lu leitura(s) enviada(s) sem confirmacao voltam para a fila (%s): serao reenviadas (idempotente).",
         static_cast<unsigned long>(lines), why ? why : "-");
  }
  s_telMarkCount = 0;
  g_telInflightBytes.store(0);
  g_telInflightLines.store(0);
}

/** As marcas ainda valem para o cursor gravado atual? (chamar com o sdMutex ou na task de rede) */
static void telRevalidate(const char* why) {
  if (s_telMarkCount == 0) {
    s_telBaseSeg = g_pendingSegRead; s_telBaseOff = g_pendingOffset;
    return;
  }
  if (s_telBaseSeg == g_pendingSegRead && s_telBaseOff == g_pendingOffset) return;
  // O reconcile pode ter normalizado (seg, fim) -> (seg+1, 0) ao apagar um segmento consumido:
  // ainda vale se o cursor so andou para frente e nao passou da primeira marca.
  if (posLE(s_telBaseSeg, s_telBaseOff, g_pendingSegRead, g_pendingOffset) &&
      posLE(g_pendingSegRead, g_pendingOffset, s_telMarks[0].seg, s_telMarks[0].off)) {
    s_telBaseSeg = g_pendingSegRead; s_telBaseOff = g_pendingOffset;
    return;
  }
  telInflightReset(why);
  s_telBaseSeg = g_pendingSegRead; s_telBaseOff = g_pendingOffset;
}

uint32_t sdTelInflightLines() { return g_telInflightLines.load(); }

uint32_t sdQueueUnsentBytes() {
  uint32_t t = sdQueueTotalBytes(false);
  uint32_t f = g_telInflightBytes.load();
  return t > f ? t - f : 0;
}

static const char* baseNameOf(const char* name) {
  const char* b = strrchr(name, '/');
  return b ? (b + 1) : name;
}

/** Remove e confere. Arquivo que já não existe conta como removido. */
static bool sdRemoveVerifiedLocked(const char* path) {
  walTrackInvalidate();  // v5.28.1: o índice do segmento pode ser reusado depois da remoção
  if (SD.remove(path)) return true;
  if (!SD.exists(path)) return true;
  g_sdDeleteErrors++;
  LOGW("[SD][DEL] Falha ao remover %s (total=%lu).", path,
       static_cast<unsigned long>(g_sdDeleteErrors.load()));
  return false;
}

static void rememberUndeleted(uint32_t segId) {
  for (uint32_t i = 0; i < s_undeletedCount; i++) {
    if (s_undeletedSegs[i] == segId) return;
  }
  if (s_undeletedCount < (sizeof(s_undeletedSegs) / sizeof(s_undeletedSegs[0]))) {
    s_undeletedSegs[s_undeletedCount++] = segId;
  }
}

void queueMakeSegPath(uint32_t segId, char* out, size_t outSz) {
  snprintf(out, outSz, "%s/q_%08lu.ndjson", QUEUE_DIR, static_cast<unsigned long>(segId));
}

bool sdQueueEnsureDirLocked() {
  if (SD.exists(QUEUE_DIR)) return true;
  bool ok = SD.mkdir(QUEUE_DIR);
  if (!ok) LOGE("[SD][QUEUE] Falha ao criar dir %s", QUEUE_DIR);
  return ok;
}

/**
 * v5.28.0: lista /queue com nome estrito (q_ + 8 dígitos + .ndjson).
 * Retorna -1 se a pasta não pôde ser aberta (erro de mídia), 0 se vazia, 1 se há segmentos.
 */
static int sdQueueScanLocked(uint32_t& minSeg, uint32_t& maxSeg, uint32_t& count) {
  minSeg = 0xFFFFFFFFUL;
  maxSeg = 0;
  count = 0;

  File dir = SD.open(QUEUE_DIR);
  if (!dir) return SD.exists(QUEUE_DIR) ? -1 : 0;

  for (File f = dir.openNextFile(); f; f = dir.openNextFile()) {
    uint32_t id = 0;
    if (!f.isDirectory() && sdlayout::parseSegmentName(baseNameOf(f.name()), id)) {
      if (id < minSeg) minSeg = id;
      if (id > maxSeg) maxSeg = id;
      count++;
    }
    f.close();
  }

  dir.close();
  return count > 0 ? 1 : 0;
}

bool sdQueueFindMinMaxLocked(uint32_t& minSeg, uint32_t& maxSeg, uint32_t& count) {
  return sdQueueScanLocked(minSeg, maxSeg, count) > 0;
}

/**
 * v5.28.0: tamanho do segmento distinguindo ausência de falha de leitura.
 * Retorna 1 (ok, outSize válido), 0 (não existe) ou -1 (existe mas não abriu).
 */
static int sdQueueSegSizeExLocked(uint32_t segId, uint32_t& outSize) {
  outSize = 0;
  char path[64];
  queueMakeSegPath(segId, path, sizeof(path));
  if (!SD.exists(path)) return 0;
  File f = SD.open(path, FILE_READ);
  if (!f) return -1;
  outSize = static_cast<uint32_t>(f.size());
  f.close();
  return 1;
}

uint32_t sdQueueSegSizeLocked(uint32_t segId) {
  char path[64];
  queueMakeSegPath(segId, path, sizeof(path));
  if (!SD.exists(path)) return 0;
  File f = SD.open(path, FILE_READ);
  if (!f) return 0;
  uint32_t s = static_cast<uint32_t>(f.size());
  f.close();
  return s;
}

uint32_t sdQueueComputeTotalBytesLocked() {
  if (!SD.exists(QUEUE_DIR)) {
    g_cachedQueueBytes.store(0);
    g_queueBytesDirty.store(false);
    return 0;
  }

  uint32_t minSeg = 0, maxSeg = 0, count = 0;
  if (!sdQueueFindMinMaxLocked(minSeg, maxSeg, count)) {
    g_cachedQueueBytes.store(0);
    g_queueBytesDirty.store(false);
    return 0;
  }

  uint32_t rSeg = g_pendingSegRead;
  uint32_t wSeg = g_pendingSegWrite;
  if (rSeg < minSeg) rSeg = minSeg;
  if (wSeg > maxSeg) wSeg = maxSeg;
  if (rSeg > wSeg) { rSeg = minSeg; wSeg = maxSeg; }

  uint64_t total = 0;
  uint32_t scannedSegs = 0;
  for (uint32_t s = rSeg; s <= wSeg; s++) {
    total += sdQueueSegSizeLocked(s);
    if (s == wSeg || ++scannedSegs >= 256) break;
  }

  uint32_t rSize = sdQueueSegSizeLocked(rSeg);
  if (rSize > 0 && g_pendingOffset < rSize) {
    total -= static_cast<uint64_t>(g_pendingOffset);
  }
  if (total > 0xFFFFFFFFULL) total = 0xFFFFFFFFULL;

  uint32_t finalBytes = static_cast<uint32_t>(total);
  g_cachedQueueBytes.store(finalBytes);
  g_queueBytesDirty.store(false);
  return finalBytes;
}

uint32_t sdQueueTotalBytes(bool forceRecalc) {
  if (!g_sdOk) return 0;
  if (!forceRecalc && !g_queueBytesDirty.load()) {
    return g_cachedQueueBytes.load();
  }
  if (!lockSem(sdMutex, 500)) {
    return g_cachedQueueBytes.load();
  }
  uint32_t val = sdQueueComputeTotalBytesLocked();
  unlockSem(sdMutex);
  return val;
}

/**
 * v5.28.0: se o segmento termina sem '\n' (energia caiu no meio da gravação), acrescenta
 * '\n'. O pedaço cortado vira uma linha própria, recusada na leitura como corrompida, e a
 * próxima amostra não gruda nele.
 */
static void sdSealTornTailLocked(uint32_t segId) {
  char path[64];
  queueMakeSegPath(segId, path, sizeof(path));
  if (!SD.exists(path)) return;
  File r = SD.open(path, FILE_READ);
  if (!r) return;
  size_t sz = r.size();
  int last = -1;
  if (sz > 0 && r.seek(sz - 1)) last = r.read();
  r.close();
  if (sz == 0 || last == '\n' || last < 0) return;
  File a = SD.open(path, FILE_APPEND);
  if (!a) return;
  size_t w = a.write('\n');
  a.flush();
  a.close();
  if (w == 1) {
    g_sdTornTails++;
    g_queueBytesDirty.store(true);
    LOGW("[SD][WAL] Cauda cortada selada em %s (total=%lu).", path,
         static_cast<unsigned long>(g_sdTornTails.load()));
  }
}

/**
 * v5.28.1: o segmento de escrita está MENOR que o esperado (uma gravação anterior sumiu).
 * Sela a cauda (se cortada no meio de uma linha) e regrava, em ordem, as cópias em RAM das
 * linhas que não estão mais inteiras no arquivo. Reenvio é permitido (a nuvem é idempotente
 * pela chave device_id+timestamp); perda não.
 */
static uint32_t walRepairLocked(const char* path, uint32_t seg, uint32_t sizeNow) {
  telInflightReset("wal_repair");  // v5.28.2: as posicoes das marcas deixam de valer
  sdSealTornTailLocked(seg);
  uint32_t repaired = 0;
  bool firstLost = true;
  for (uint8_t i = 0; i < s_walRecentCount; i++) {
    WalRecent& r = s_walRecent[i];
    if (r.seg != seg) continue;
    if (r.off + r.len + 1 <= sizeNow) continue;  // inteira no arquivo
    if (firstLost) {
      firstLost = false;
      if (r.off > sizeNow) {
        g_sdAppendLost++;  // havia linhas perdidas antes da cópia mais antiga em RAM
        LOGE("[SD][WAL-VERIFY] Trecho %lu..%lu de %s perdido sem cópia em RAM (perdas=%lu).",
             static_cast<unsigned long>(sizeNow), static_cast<unsigned long>(r.off), path,
             static_cast<unsigned long>(g_sdAppendLost.load()));
      }
    }
    uint32_t newOff = walFileSizeLocked(path);
    if (!walWriteLineLocked(path, r.line, r.len)) break;
    r.off = newOff;
    repaired++;
  }
  if (firstLost) {
    g_sdAppendLost++;  // nenhuma cópia cobria o trecho que sumiu
    LOGE("[SD][WAL-VERIFY] %s encolheu e nenhuma cópia em RAM cobre o trecho (perdas=%lu).", path,
         static_cast<unsigned long>(g_sdAppendLost.load()));
  }
  g_sdAppendRepairs += repaired;
  g_queueBytesDirty.store(true);

  // O leitor já tinha passado do ponto de corte: volta para o fim atual (as linhas regravadas
  // serão lidas de novo; reenvio é idempotente).
  if (g_pendingSegRead == seg) {
    uint32_t sz = walFileSizeLocked(path);
    if (g_pendingOffset > sz) {
      g_pendingOffset = sz;
      g_offDirty++;
    }
  }
  LOGW("[SD][WAL-VERIFY] %lu linha(s) regravada(s) em %s (total=%lu).",
       static_cast<unsigned long>(repaired), path,
       static_cast<unsigned long>(g_sdAppendRepairs.load()));
  return repaired;
}

void sdReconcilePendingState(const char* reason) {
  if (!g_sdOk) return;
  if (!lockSem(sdMutex, 3000)) return;
  const uint32_t walSegBefore = g_pendingSegWrite;  // v5.28.1

  LOGD("[SD][RECONCILE] Iniciando reconciliação WAL (motivo=%s)...", reason ? reason : "-");

  // v5.28.0: se /queue existe mas não pôde ser listada, não mexe no cursor (antes zerava).
  {
    uint32_t a = 0, b = 0, n = 0;
    if (sdQueueScanLocked(a, b, n) < 0) {
      LOGW("[SD][RECONCILE] /queue ilegível agora (motivo=%s); cursor preservado.", reason ? reason : "-");
      unlockSem(sdMutex);
      return;
    }
  }

  bool hasBak = SD.exists(PENDING_BAK_FILENAME);
  bool hasTmp = SD.exists(PENDING_TMP_FILENAME);
  bool hasLegacy = SD.exists(PENDING_FILENAME);

  if (hasBak) {
    if (!hasLegacy) {
      if (SD.rename(PENDING_BAK_FILENAME, PENDING_FILENAME)) {
        hasLegacy = true;
        g_pendingOffset = 0;
      }
    } else {
      SD.remove(PENDING_BAK_FILENAME);
    }
  }
  if (hasTmp) {
    SD.remove(PENDING_TMP_FILENAME);
  }

  sdQueueEnsureDirLocked();

  uint32_t minSeg = 0, maxSeg = 0, segCount = 0;
  bool hasSegs = sdQueueFindMinMaxLocked(minSeg, maxSeg, segCount);

  if (hasLegacy && !hasSegs) {
    char seg0[64];
    queueMakeSegPath(0, seg0, sizeof(seg0));
    SD.remove(seg0);
    if (SD.rename(PENDING_FILENAME, seg0)) {
      g_pendingSegRead = 0;
      g_pendingSegWrite = 0;
      uint32_t s0 = sdQueueSegSizeLocked(0);
      if (g_pendingOffset > s0) g_pendingOffset = 0;
      g_offDirty++;
      persistOffsetIfNeeded(true);
    }
  }

  hasSegs = sdQueueFindMinMaxLocked(minSeg, maxSeg, segCount);

  if (!hasSegs) {
    if (g_pendingSegRead != 0 || g_pendingSegWrite != 0 || g_pendingOffset != 0) {
      g_pendingSegRead = 0;
      g_pendingSegWrite = 0;
      g_pendingOffset = 0;
      g_offDirty++;
      persistOffsetIfNeeded(true);
    }
    g_cachedQueueBytes.store(0);
    g_queueBytesDirty.store(false);
    unlockSem(sdMutex);
    return;
  }

  // v5.28.0: segmentos já entregues cuja remoção falhou antes: tenta de novo.
  if (s_undeletedCount > 0) {
    uint32_t keep = 0;
    for (uint32_t i = 0; i < s_undeletedCount; i++) {
      char pth[64];
      queueMakeSegPath(s_undeletedSegs[i], pth, sizeof(pth));
      if (!sdRemoveVerifiedLocked(pth)) s_undeletedSegs[keep++] = s_undeletedSegs[i];
    }
    s_undeletedCount = keep;
    hasSegs = sdQueueFindMinMaxLocked(minSeg, maxSeg, segCount);
    if (!hasSegs) {
      if (g_pendingSegRead != 0 || g_pendingSegWrite != 0 || g_pendingOffset != 0) {
        g_pendingSegRead = 0;
        g_pendingSegWrite = 0;
        g_pendingOffset = 0;
        g_offDirty++;
        persistOffsetIfNeeded(true);
      }
      g_cachedQueueBytes.store(0);
      g_queueBytesDirty.store(false);
      unlockSem(sdMutex);
      return;
    }
  }

  // v5.28.0: segmento ABAIXO do cursor que não sabemos se foi entregue (ex.: sobra de um
  // reinício entre enviar e apagar, ou do defeito antigo que pulava segmentos). Na dúvida,
  // reenvia uma vez: a nuvem grava por device_id + timestamp, então reenviar não duplica.
  if (minSeg < g_pendingSegRead && minSeg != s_replayedFromSeg) {
    bool known = false;
    for (uint32_t i = 0; i < s_undeletedCount; i++) {
      if (s_undeletedSegs[i] == minSeg) known = true;
    }
    if (!known) {
      LOGW("[SD][RECONCILE] Segmento %lu abaixo do cursor (segR=%lu): reenviando por segurança (idempotente).",
           static_cast<unsigned long>(minSeg), static_cast<unsigned long>(g_pendingSegRead));
      s_replayedFromSeg = minSeg;
      g_pendingSegRead = minSeg;
      g_pendingOffset = 0;
      g_offDirty++;
    }
  }

  if (g_pendingSegRead < minSeg) {
    g_pendingSegRead = minSeg;
    g_pendingOffset = 0;
    g_offDirty++;
  }

  // Preserva g_pendingSegWrite == maxSeg + 1 quando o segmento anterior acabou de rotacionar
  // ao atingir 256 KiB e o novo arquivo ainda não recebeu sua primeira gravação.
  bool isFreshRotatedWriteSeg =
    (g_pendingSegWrite == (maxSeg + 1)) &&
    (sdQueueSegSizeLocked(maxSeg) >= QUEUE_SEGMENT_MAX_BYTES);

  if (g_pendingSegWrite < minSeg || (g_pendingSegWrite > maxSeg && !isFreshRotatedWriteSeg)) {
    g_pendingSegWrite = maxSeg;
    g_offDirty++;
  }
  if (g_pendingSegRead > g_pendingSegWrite) {
    g_pendingSegRead = minSeg;
    g_pendingSegWrite = isFreshRotatedWriteSeg ? (maxSeg + 1) : maxSeg;
    g_pendingOffset = 0;
    g_offDirty++;
  }

  uint32_t rSize = 0;
  int rState = sdQueueSegSizeExLocked(g_pendingSegRead, rSize);
  if (rState < 0) {
    // v5.28.0: o segmento atual existe mas não abriu agora: NÃO avança (antes pulava dados).
    LOGW("[SD][RECONCILE] Segmento %lu ilegível agora (motivo=%s); cursor mantido.",
         static_cast<unsigned long>(g_pendingSegRead), reason ? reason : "-");
  } else if (rSize == 0) {
    if (g_pendingSegRead < maxSeg) {
      g_pendingSegRead++;
      g_pendingOffset = 0;
      g_offDirty++;
    } else {
      g_pendingSegRead = maxSeg;
      if (!isFreshRotatedWriteSeg) g_pendingSegWrite = maxSeg;
      g_pendingOffset = 0;
      g_offDirty++;
    }
  } else if (g_pendingOffset > rSize) {
    g_pendingOffset = 0;
    g_offDirty++;
  } else if (g_pendingOffset == rSize && rSize > 0) {
    char path[64];
    queueMakeSegPath(g_pendingSegRead, path, sizeof(path));
    if (!sdRemoveVerifiedLocked(path)) rememberUndeleted(g_pendingSegRead);
    if (g_pendingSegRead < maxSeg) {
      g_pendingSegRead++;
      g_pendingOffset = 0;
    } else {
      g_pendingSegRead = 0;
      g_pendingSegWrite = 0;
      g_pendingOffset = 0;
    }
    g_offDirty++;
  }

  // v5.28.0: no boot/reinit, sela a cauda cortada por queda de energia no meio da gravação.
  if (reason && (strcmp(reason, "boot") == 0 || strcmp(reason, "reinit") == 0)) {
    sdSealTornTailLocked(g_pendingSegWrite);
    if (maxSeg != g_pendingSegWrite) sdSealTornTailLocked(maxSeg);
  }

  if (g_pendingSegWrite != walSegBefore) walTrackInvalidate();  // v5.28.1
  if (g_offDirty > 0) persistOffsetIfNeeded(true);
  uint32_t totalB = sdQueueComputeTotalBytesLocked();
  LOGD("[SD][RECONCILE] Concluído: segR=%lu segW=%lu off=%lu totalBytes=%lu",
       static_cast<unsigned long>(g_pendingSegRead),
       static_cast<unsigned long>(g_pendingSegWrite),
       static_cast<unsigned long>(g_pendingOffset),
       static_cast<unsigned long>(totalB));
  unlockSem(sdMutex);
}

// v5.35.2 (FW-SD-REMOUNT-FRAG-01): o cartão está montado (estruturas do FAT alocadas), mesmo que marcado
// com erro? A tarefa de rede usa para comparar a memória antes e depois de uma REmontagem.
static volatile bool s_sdMounted = false;
bool sdIsMounted() { return s_sdMounted; }

bool sdBeginWithFreq(uint32_t freqHz) {
  SPI.begin(18, 19, 23, SD_CS_PIN);
  bool ok = SD.begin(SD_CS_PIN, SPI, freqHz, "/sd", SD_MAX_OPEN_FILES);  // v5.32.2 (FW-SD-RAM-01)
  if (ok && SD.cardType() != CARD_NONE) {
    LOGM("[SD] OK (SPI=%lu Hz) type=%d", static_cast<unsigned long>(freqHz), static_cast<int>(SD.cardType()));
    return true;
  }
  LOGW("[SD] FAIL (SPI=%lu Hz)", static_cast<unsigned long>(freqHz));
  return false;
}

bool sdInit() {
  if (lockSem(sdMutex, 2000)) {
    walTrackInvalidate();  // v5.28.1: remontagem: o tamanho em cache não vale mais
    telInflightReset("sd_init");  // v5.28.2
    SD.end();
    bool ok = sdBeginWithFreq(SD_SPI_FREQ_PRIMARY);
    if (!ok) ok = sdBeginWithFreq(SD_SPI_FREQ_FALLBACK);
    g_sdOk = ok;
    s_sdMounted = ok;  // v5.35.2 (FW-SD-REMOUNT-FRAG-01)
    g_queueBytesDirty.store(true);
    s_sdStatsOk = false;      // v5.30.0: cartão (re)montado: mede o espaço de novo
    g_sdSpaceKnown.store(false);
    s_spaceNextMs = 0;
    unlockSem(sdMutex);

    // v5.28.0: o CSV do dia é criado (com cabeçalho) na primeira linha, em /historico.
  } else {
    LOGW("[SD] Mutex ocupado na init.");
    g_sdOk = false;
  }
  return g_sdOk;
}

// v5.32.2 (FW-SD-HEALTH-01): quando foi o último erro. Em segundos do relógio de 64 bits do
// sistema (não dá a volta em 49 dias como o millis). O site usa sys.sd_err_ago para saber se o
// erro é antigo (cartão recuperado) ou recente.
static std::atomic<uint32_t> s_sdLastErrUptimeS{0};
static uint32_t sdUptimeSeconds() { return static_cast<uint32_t>(esp_timer_get_time() / 1000000LL); }

uint32_t sdSecondsSinceLastError() {
  uint32_t now = sdUptimeSeconds();
  uint32_t last = s_sdLastErrUptimeS.load();
  return now >= last ? now - last : 0;
}

void sdMarkErrorAndTriggerReinit(const char* context) {
  g_sdWriteErrors++;
  s_sdLastErrUptimeS.store(sdUptimeSeconds());
  LOGE("[SD][ERR] Falha em '%s' (total_err=%lu). Marcando SD para auto-reinit.",
       context, static_cast<unsigned long>(g_sdWriteErrors.load()));
  g_sdOk = false;
}

bool sdInitBoot() {
  // v5.28.1: a 1a montagem falhava em todos os boots (cartão ainda não pronto). Tenta de novo
  // com espera crescente antes de desistir (o resto fica com a auto-recuperação).
  for (uint32_t i = 0; i < SD_BOOT_MOUNT_ATTEMPTS; i++) {
    g_sdBootAttempts = i + 1;
    if (sdInit()) {
      if (i > 0) {
        LOGM("[SD] Montado na tentativa %lu/%lu do boot.", static_cast<unsigned long>(i + 1),
             static_cast<unsigned long>(SD_BOOT_MOUNT_ATTEMPTS));
      }
      return true;
    }
    if (i + 1 < SD_BOOT_MOUNT_ATTEMPTS) {
      uint32_t waitMs = SD_BOOT_RETRY_BASE_MS << i;  // 250, 500, 1000 ms
      LOGW("[SD] Montagem do boot falhou (tentativa %lu/%lu); nova tentativa em %lu ms...",
           static_cast<unsigned long>(i + 1), static_cast<unsigned long>(SD_BOOT_MOUNT_ATTEMPTS),
           static_cast<unsigned long>(waitMs));
      delay(waitMs);
    }
  }
  LOGW("[SD] Cartão indisponível no boot; auto-recuperação a cada %lu s.",
       static_cast<unsigned long>(SD_REINIT_COOLDOWN_EARLY_MS / 1000UL));
  return false;
}

uint32_t sdMigrateLegacyCsvOnce(uint32_t budgetMs) {
  if (s_migrationDone || !g_sdOk) return 0;
  s_migrationDone = true;
  return sdMigrateLegacyCsv(budgetMs);
}

void sdTryReinit() {
  uint32_t now = msNow();
  if (g_sdOk) return;
  // v5.33.0 (FW-SURVIVAL-01): no modo seguro por travamentos o cartão fica de fora até ele acabar.
  static bool s_survivalLogged = false;
  if (crashSafeModeActive()) {
    if (!s_survivalLogged) {
      s_survivalLogged = true;
      LOGW("[SURVIVAL] Cartão fora enquanto durar o modo seguro; leituras vão direto para a nuvem.");
    }
    return;
  }
  if (s_survivalLogged) {
    s_survivalLogged = false;
    LOGM("[SURVIVAL] Modo seguro acabou: tentando montar o cartão de novo.");
  }
  uint32_t cooldown = (now < SD_EARLY_WINDOW_MS) ? SD_REINIT_COOLDOWN_EARLY_MS : SD_REINIT_COOLDOWN_MS;
  if (!elapsedAtLeast(now, g_sdLastReinitMs, cooldown)) return;  // v5.33.0 (FW-WRAP-01)

  LOGW("[SD] Tentando auto-recuperação (reinit)...");
  g_sdLastReinitMs = now;
  if (sdInit()) {
    sdReconcilePendingState("reinit");
    sdMigrateLegacyCsvOnce(10000UL);  // v5.28.1: se o boot não montou, migra agora
  }
}

bool isValidJsonEnvelope(const char* line, uint32_t len) {
  // v5.28.0: linha completa (JSON balanceado + exatamente uma telemetry_id)
  return sdlayout::isCompleteTelemetryLine(line, len);
}

bool sdAppendPendingLine(const char* line, uint32_t len) {
  if (!g_sdOk) return false;
  if (len == 0 || len > PENDING_LINE_MAX) return false;

  if ((g_appendCounter++ % RECONCILE_EVERY_APPENDS) == 0 || g_queueBytesDirty.load()) {
    sdReconcilePendingState("append_periodic");
  }

  if (!lockSem(sdMutex, 2500)) {
    LOGW("[SD][QUEUE] mutex ocupado (append).");
    return false;
  }

  if (!sdQueueEnsureDirLocked()) {
    unlockSem(sdMutex);
    sdMarkErrorAndTriggerReinit("mkdir_queue");
    return false;
  }

  if (g_pendingSegWrite < g_pendingSegRead) g_pendingSegWrite = g_pendingSegRead;

  uint32_t currentQueueBytes = g_queueBytesDirty.load()
    ? sdQueueComputeTotalBytesLocked()
    : g_cachedQueueBytes.load();

  // v5.30.0 (SD-5): teto que cresce com o espaço livre (antes: 16 MB fixos). A folga é a da
  // última medida, somada ao tamanho da fila NAQUELE instante (o que a fila cresceu depois já
  // saiu da folga).
  const uint64_t queueCap = sdspace::queueCapBytes(s_sdStatsOk, s_sdFreeBytes, s_queueAtRefresh,
                                                   QUEUE_FREE_RESERVE_BYTES, QUEUE_MAX_BYTES_HARD,
                                                   QUEUE_MAX_BYTES);
  if (static_cast<uint64_t>(currentQueueBytes) + len + 1 > queueCap) {
    // v5.28.0: quem descarta de fato (o chamador) conta em telemetry_dropped; aqui só a recusa.
    g_queueFullRejects++;
    s_hkUrgent.store(true);  // v5.30.0: abre espaço apagando o histórico mais antigo
    LOGE("[SD][QUEUE] Fila no teto (%lu de %lu bytes, recusas=%lu): pedindo limpeza urgente do histórico.",
         static_cast<unsigned long>(currentQueueBytes), static_cast<unsigned long>(queueCap),
         static_cast<unsigned long>(g_queueFullRejects.load()));
    unlockSem(sdMutex);
    return false;
  }

  char path[64];
  queueMakeSegPath(g_pendingSegWrite, path, sizeof(path));

  const uint32_t seg = g_pendingSegWrite;
  uint32_t sizeBefore = walFileSizeLocked(path);

  // v5.28.1: o segmento encolheu desde a nossa última gravação? Então uma gravação anterior
  // sumiu do cartão. Regrava as cópias em RAM antes de seguir.
  if (s_walTrackValid && s_walTrackSeg == seg && sizeBefore < s_walTrackSize) {
    LOGE("[SD][WAL-VERIFY] %s tem %lu B, esperado %lu B: gravação anterior sumiu; regravando da RAM...",
         path, static_cast<unsigned long>(sizeBefore), static_cast<unsigned long>(s_walTrackSize));
    walRepairLocked(path, seg, sizeBefore);
    sizeBefore = walFileSizeLocked(path);
  }

  File f = SD.open(path, FILE_APPEND);
  if (!f) {
    unlockSem(sdMutex);
    sdMarkErrorAndTriggerReinit("open_append_seg");
    return false;
  }

  size_t w = f.write(reinterpret_cast<const uint8_t*>(line), len);
  size_t w2 = f.write('\n');
  f.flush();
  f.close();

  const uint32_t addedBytes = static_cast<uint32_t>(len + 1);
  bool okWrite = (w == len) && (w2 == 1);

  // v5.28.1: confere o tamanho REAL depois de fechar (antes só se somava o que se pediu).
  if (okWrite) {
    uint32_t sizeReal = walFileSizeLocked(path);
    if (sizeReal != sizeBefore + addedBytes) {
      g_sdVerifyFails++;
      // v5.30.2: aviso (não erro): a linha está na RAM e é regravada a seguir. Erro de verdade
      // só se as novas tentativas também falharem (sdMarkErrorAndTriggerReinit) ou houver perda.
      LOGW("[SD][WAL-VERIFY] Conferência falhou em %s: %lu B (esperado %lu B). Regravando da RAM...",
           path, static_cast<unsigned long>(sizeReal),
           static_cast<unsigned long>(sizeBefore + addedBytes));
      okWrite = false;
      uint32_t s2Last = 0;
      if (sizeReal != sizeBefore) {   // gravou pela metade (ou demais): sela a cauda
        sdSealTornTailLocked(seg);
      }
      // v5.29.0 (FW-SD-10): novas tentativas (a 2a depois de uma pausa curta) antes de desistir e
      // remontar o cartão, que custa RAM. v5.35.2 (FW-SD-REMOUNT-FRAG-01): 2 -> SD_APPEND_RETRY_MAX (4),
      // com pausas crescentes (60, 250 e 750 ms). Em 6 dias de caixa-preta, 33 de 37 falhas passaram na
      // 2a ou 3a gravação; as 4 que remontaram fragmentaram a memória e a remontagem não curou a falha.
      for (uint32_t tryN = 0; tryN < SD_APPEND_RETRY_MAX && !okWrite; tryN++) {
        if (tryN > 0) {
          vTaskDelay(pdMS_TO_TICKS(sdremount::retryDelayMs(tryN, SD_APPEND_RETRY_DELAY_MS,
                                                             SD_APPEND_RETRY_DELAY2_MS,
                                                             SD_APPEND_RETRY_DELAY3_MS)));
          uint32_t sNow = walFileSizeLocked(path);
          if (sNow != s2Last) sdSealTornTailLocked(seg);   // a tentativa anterior gravou pela metade
        }
        uint32_t s2 = walFileSizeLocked(path);
        s2Last = s2;
        if (walWriteLineLocked(path, line, len) && walFileSizeLocked(path) == s2 + addedBytes) {
          okWrite = true;
          sizeBefore = s2;
          g_queueBytesDirty.store(true);
          LOGW("[SD][WAL-VERIFY] Gravação corrigida e conferida na %lua tentativa (sem perda).",
               static_cast<unsigned long>(tryN + 2));
        }
      }
    }
  }

  if (okWrite) {
    uint32_t newTotal = g_cachedQueueBytes.fetch_add(addedBytes) + addedBytes;

    uint32_t sizeAfter = sizeBefore + addedBytes;
    walRecentPush(seg, sizeBefore, line, len);
    s_walTrackSeg = seg;
    s_walTrackSize = sizeAfter;
    s_walTrackValid = true;
    LOGD("[SD][WAL] Append OK em %s (+%lu B | segSize=%lu B | filaTotal=%lu B)",
         path, static_cast<unsigned long>(addedBytes),
         static_cast<unsigned long>(sizeAfter),
         static_cast<unsigned long>(newTotal));

    if (sizeAfter >= QUEUE_SEGMENT_MAX_BYTES) {
      g_pendingSegWrite++;
      g_offDirty++;
      persistOffsetIfNeeded(true);
      LOGI("[SD][QUEUE] Rotacionado para seg=%lu", static_cast<unsigned long>(g_pendingSegWrite));
    }
  }

  unlockSem(sdMutex);

  if (!okWrite) {
    sdMarkErrorAndTriggerReinit("verify_write_seg");
    return false;
  }

  return true;
}

SdReadResult sdQueueReadLineEx(uint32_t segId, uint32_t offset, char* outLine, size_t maxLen,
                               uint32_t& nextOffset, uint32_t& segSize, uint32_t& outLen,
                               bool& truncated) {
  outLine[0] = '\0';
  nextOffset = offset;
  segSize = 0;
  outLen = 0;
  truncated = false;

  if (!g_sdOk) return SD_READ_ERROR;
  if (!lockSem(sdMutex, 2000)) return SD_READ_ERROR;  // cartão ocupado: tentar na próxima rodada

  char path[64];
  queueMakeSegPath(segId, path, sizeof(path));

  if (!SD.exists(path)) {
    unlockSem(sdMutex);
    return SD_READ_MISSING;
  }

  File f = SD.open(path, FILE_READ);
  if (!f) {
    unlockSem(sdMutex);
    return SD_READ_ERROR;  // existe mas não abriu: falha de mídia, NÃO é fim de arquivo
  }

  segSize = static_cast<uint32_t>(f.size());
  if (offset >= segSize) {
    f.close();
    unlockSem(sdMutex);
    return SD_READ_EOF;
  }

  if (!f.seek(offset)) {
    f.close();
    unlockSem(sdMutex);
    return SD_READ_ERROR;
  }

  size_t idx = 0;
  bool foundNewline = false;
  bool readFailed = false;  // v5.33.0 (FW-SD-SKIP-01): o cartão parou de responder no meio da linha

  while (f.available()) {
    int rc = f.read();
    if (rc < 0) { readFailed = true; break; }  // ainda havia bytes: falha de mídia, não fim de linha
    char c = static_cast<char>(rc);
    if (c == '\n') { foundNewline = true; break; }
    if (c == '\r') continue;

    if (idx < maxLen - 1) {
      outLine[idx++] = c;
    } else {
      truncated = true;
    }
  }

  outLine[idx] = '\0';
  outLen = static_cast<uint32_t>(idx);

  if (truncated && !foundNewline) {
    while (f.available()) {
      int rc = f.read();
      if (rc < 0 || static_cast<char>(rc) == '\n') break;
    }
  }

  nextOffset = static_cast<uint32_t>(f.position());
  f.close();
  unlockSem(sdMutex);

  // v5.33.0 (FW-SD-SKIP-01): pedaço lido até o cartão falhar não é "linha corrompida" (12/12:
  // o cartão arrancado no meio da leitura virou descarte). Volta como erro e a rodada para.
  if (readFailed) { nextOffset = offset; outLen = 0; outLine[0] = '\0'; return SD_READ_ERROR; }

  // offset < tamanho mas nada foi consumido: leitura falhou (não é fim de arquivo)
  return (nextOffset > offset) ? SD_READ_OK : SD_READ_ERROR;
}

bool sdQueueReadLine(uint32_t segId, uint32_t offset, char* outLine, size_t maxLen,
                     uint32_t& nextOffset, uint32_t& segSize, uint32_t& outLen, bool& truncated) {
  return sdQueueReadLineEx(segId, offset, outLine, maxLen, nextOffset, segSize, outLen, truncated) ==
         SD_READ_OK;
}

/**
 * v5.28.2: confirma (grava na NVS e apaga segmentos consumidos) as marcas que ja passaram
 * g_telConfirmMs com a mesma sessao MQTT viva. Devolve true se confirmou alguma.
 */
static bool telConfirmDue(uint32_t now) {
  if (s_telMarkCount == 0) return false;
  int last = -1;
  for (uint32_t i = 0; i < s_telMarkCount; i++) {
    if (now - s_telMarks[i].sentMs >= g_telConfirmMs) last = static_cast<int>(i);
    else break;
  }
  if (last < 0) return false;
  if (!lockSem(sdMutex, 3000)) return false;

  telRevalidate("cursor_mudou");
  if (s_telMarkCount == 0 || static_cast<uint32_t>(last) >= s_telMarkCount) { unlockSem(sdMutex); return false; }

  const TelMark m = s_telMarks[last];
  bool deleted = false;
  for (uint32_t sg = g_pendingSegRead; sg < m.seg; sg++) {
    char pth[64];
    queueMakeSegPath(sg, pth, sizeof(pth));
    // remoção conferida; se falhar, o reconcile tenta de novo (dados já confirmados)
    if (!sdRemoveVerifiedLocked(pth)) rememberUndeleted(sg);
    deleted = true;
  }
  g_pendingSegRead = m.seg;
  g_pendingOffset = m.off;
  if (g_pendingSegWrite < g_pendingSegRead) g_pendingSegWrite = g_pendingSegRead;
  g_offDirty++;
  persistOffsetIfNeeded(deleted);

  uint32_t cb = 0, cl = 0;
  for (int k = 0; k <= last; k++) { cb += s_telMarks[k].bytes; cl += s_telMarks[k].lines; }
  uint32_t keep = s_telMarkCount - static_cast<uint32_t>(last + 1);
  for (uint32_t k = 0; k < keep; k++) s_telMarks[k] = s_telMarks[k + static_cast<uint32_t>(last + 1)];
  s_telMarkCount = keep;
  uint32_t fb = g_telInflightBytes.load(), fl = g_telInflightLines.load();
  g_telInflightBytes.store(fb > cb ? fb - cb : 0);
  g_telInflightLines.store(fl > cl ? fl - cl : 0);
  if (keep == 0) { g_telInflightBytes.store(0); g_telInflightLines.store(0); }
  s_telBaseSeg = g_pendingSegRead;
  s_telBaseOff = g_pendingOffset;
  sdQueueComputeTotalBytesLocked();
  unlockSem(sdMutex);

  sdReconcilePendingState("post_flush");
  if (lockSem(sdMutex, 3000)) { telRevalidate("reconcile"); unlockSem(sdMutex); }
  return true;
}

bool pendingFlushTick(bool force) {
  RuntimeConfig c = cfgGet();
  static uint32_t lastFlushMs = 0;
  uint32_t now = msNow();

  if (!g_sdOk) return false;
  if (!g_mqttConnected || !client.connected()) {
    if (s_telMarkCount > 0) telInflightReset("mqtt_caiu");  // v5.28.2
    return false;
  }
  // v5.28.2: sessão nova = o que foi enviado na anterior pode não ter chegado.
  const uint32_t session = g_mqttSessionSeq.load();
  if (s_telMarkCount > 0 && s_telSession != session) telInflightReset("nova_sessao_mqtt");

  if (!force && !elapsedAtLeast(now, lastFlushMs, c.pending_flush_every_ms)) return false;  // FW-WRAP-01
  lastFlushMs = now;

  telConfirmDue(now);  // v5.28.2

  uint32_t totalBytes = sdQueueTotalBytes(false);
  if (totalBytes == 0 && !force) return true;

  if (force || g_queueBytesDirty.load()) {
    sdReconcilePendingState(force ? "force_flush" : "pre_flush");
    totalBytes = sdQueueTotalBytes(false);
    if (totalBytes == 0) { if (lockSem(sdMutex, 500)) { telRevalidate("vazia"); unlockSem(sdMutex); } return true; }
  }

  uint32_t start = msNow();
  uint32_t sent = 0;
  uint32_t failures = 0;
  uint32_t skipped = 0;
  uint32_t roundBytes = 0;

  uint32_t workSeg = 0;
  uint32_t workOff = 0;
  uint32_t maxWriteSeg = 0;

  if (lockSem(sdMutex, 500)) {
    telRevalidate("cursor_mudou");
    if (s_telMarkCount > 0) {            // continua de onde o último envio parou
      workSeg = s_telMarks[s_telMarkCount - 1].seg;
      workOff = s_telMarks[s_telMarkCount - 1].off;
    } else {
      workSeg = g_pendingSegRead;
      workOff = g_pendingOffset;
    }
    maxWriteSeg = g_pendingSegWrite;
    unlockSem(sdMutex);
  } else {
    return false;
  }

  const uint32_t startSeg = workSeg, startOff = workOff;
  bool readError = false;
  bool full = s_telMarkCount >= TEL_INFLIGHT_MARKS;   // espera confirmar antes de mandar mais
  if (full) {
    LOGW("[SD][TEL] %lu marcas aguardando confirmação: envio pausado até confirmar.",
         static_cast<unsigned long>(s_telMarkCount));
  }

  while (!full && sent < c.pending_flush_max_items && (msNow() - start) < c.pending_flush_max_ms) {
#ifdef ESP32
    wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif

    if (client.connected()) {
      client.loop();
      flushAckQueueTick();
    }

    if (workSeg > maxWriteSeg) break;

    uint32_t nextOff = workOff;
    uint32_t segSize = 0;
    uint32_t outLen = 0;
    bool truncated = false;

    SdReadResult rr = sdQueueReadLineEx(workSeg, workOff, g_netSharedJsonBuf, sizeof(g_netSharedJsonBuf),
                                        nextOff, segSize, outLen, truncated);

    if (rr == SD_READ_ERROR) {
      // v5.28.0: falha transitória NÃO é fim de arquivo. Para a rodada aqui: o que já foi
      // enviado é registrado; o segmento atual será lido de novo na próxima rodada.
      readError = true;
      LOGW("[SD][FLUSH] Leitura falhou (seg=%lu off=%lu); rodada interrompida sem pular dados.",
           static_cast<unsigned long>(workSeg), static_cast<unsigned long>(workOff));
      break;
    }

    if (rr == SD_READ_EOF || rr == SD_READ_MISSING) {
      if (rr == SD_READ_EOF && segSize < workOff) {
        // v5.28.2: o segmento ficou menor que a posição de envio (cartão perdeu dados):
        // descarta as marcas e recomeça do cursor confirmado (reenvio é idempotente).
        telInflightReset("segmento_encolheu");
        break;
      }
      if (workSeg < maxWriteSeg) {
        // segmento todo enviado (ou já ausente): segue; a remoção só acontece na confirmação
        workSeg++;
        workOff = 0;
        continue;
      }
      break;
    }

    if (!truncated && outLen > 0 && !isValidJsonEnvelope(g_netSharedJsonBuf, outLen)) {
      // v5.33.0 (FW-SD-SKIP-01): antes de descartar, lê a mesma linha de novo. Linha estragada de
      // verdade volta igual; cartão falhando volta com erro ou com outro conteúdo, e aí a rodada
      // para sem pular nada (a linha é lida de novo depois).
      static char s_firstRead[64];
      const uint32_t firstLen = outLen, firstNext = nextOff;
      strncpy(s_firstRead, g_netSharedJsonBuf, sizeof(s_firstRead) - 1);
      s_firstRead[sizeof(s_firstRead) - 1] = '\0';
      uint32_t seg2 = 0, len2 = 0, next2 = workOff;
      bool trunc2 = false;
      SdReadResult rr2 = sdQueueReadLineEx(workSeg, workOff, g_netSharedJsonBuf, sizeof(g_netSharedJsonBuf),
                                           next2, seg2, len2, trunc2);
      if (rr2 == SD_READ_OK && isValidJsonEnvelope(g_netSharedJsonBuf, len2)) {
        LOGW("[SD][FLUSH] Linha (seg=%lu off=%lu) veio estragada e certa na releitura: cartão instável, enviando.",
             static_cast<unsigned long>(workSeg), static_cast<unsigned long>(workOff));
        outLen = len2; nextOff = next2; segSize = seg2; truncated = trunc2;
      } else if (rr2 != SD_READ_OK || len2 != firstLen || next2 != firstNext ||
                 strncmp(s_firstRead, g_netSharedJsonBuf, sizeof(s_firstRead) - 1) != 0) {
        readError = true;
        LOGW("[SD][FLUSH] Linha (seg=%lu off=%lu) mudou na releitura: cartão falhando; rodada interrompida sem descartar.",
             static_cast<unsigned long>(workSeg), static_cast<unsigned long>(workOff));
        break;
      }
    }

    if (truncated || outLen == 0 || !isValidJsonEnvelope(g_netSharedJsonBuf, outLen)) {
      if (outLen > 0) {
        g_sdCorruptLines++;
        LOGW("[SD][FLUSH] Linha corrompida descartada (seg=%lu off=%lu len=%lu)",
             static_cast<unsigned long>(workSeg), static_cast<unsigned long>(workOff), static_cast<unsigned long>(outLen));
      }
      skipped++;
      roundBytes += nextOff - workOff;
      workOff = nextOff;
      if (segSize > 0 && workOff >= segSize && workSeg < maxWriteSeg) {
        workSeg++;
        workOff = 0;
      }
      continue;
    }

    bool okPub = mqttPublish(g_topicTelemetry, reinterpret_cast<const uint8_t*>(g_netSharedJsonBuf), outLen, false);
    if (!okPub) {
      failures++;
      LOGW("[SD][FLUSH] publish falhou. Abortando rodada sem commitar offsets.");
      break;
    }

    sent++;
    roundBytes += nextOff - workOff;
    workOff = nextOff;

    // v5.28.2: só passa para o próximo segmento se ele já existe; no segmento de escrita a
    // posição fica no fim (novas linhas chegam ali e serão lidas na próxima rodada).
    if (segSize > 0 && workOff >= segSize && workSeg < maxWriteSeg) {
      workSeg++;
      workOff = 0;
    }

    vTaskDelay(1);
  }

  bool progressed = (workSeg != startSeg) || (workOff != startOff);
  bool stable = client.connected() && g_mqttConnected && (WiFi.status() == WL_CONNECTED);

  if (progressed && failures == 0 && stable) {
    // v5.28.2: registra a marca; o cursor gravado só avança na confirmação
    if (s_telMarkCount == 0) {
      s_telSession = session;
      s_telBaseSeg = g_pendingSegRead;
      s_telBaseOff = g_pendingOffset;
    }
    s_telMarks[s_telMarkCount++] = TelMark{workSeg, workOff, msNow(), roundBytes, sent + skipped};
    g_telInflightBytes += roundBytes;
    g_telInflightLines += sent + skipped;
    telConfirmDue(msNow());
  } else if (!stable && s_telMarkCount > 0) {
    telInflightReset("conexao_instavel");
  }

  uint32_t unsentAfter = sdQueueUnsentBytes();
  // v5.34.1 (FW-LOG-FLUSH-01): INF só quando conta algo (falha, erro de leitura ou fila drenando);
  // a rodada normal vai em DBG (LOG_LEVEL=3 na bancada). Mesmo texto nos dois níveis.
  if (loggate::flushEndIsInfo(failures, readError, unsentAfter)) {
    LOGI("[SD][FLUSH] fim: sent=%lu skipped=%lu fail=%lu readErr=%d pendingBytes=%lu unconf=%lu took=%lums",
         static_cast<unsigned long>(sent), static_cast<unsigned long>(skipped), static_cast<unsigned long>(failures),
         readError ? 1 : 0, static_cast<unsigned long>(unsentAfter),
         static_cast<unsigned long>(g_telInflightLines.load()), static_cast<unsigned long>(msNow() - start));
  } else {
    LOGD("[SD][FLUSH] fim: sent=%lu skipped=%lu fail=%lu readErr=%d pendingBytes=%lu unconf=%lu took=%lums",
         static_cast<unsigned long>(sent), static_cast<unsigned long>(skipped), static_cast<unsigned long>(failures),
         readError ? 1 : 0, static_cast<unsigned long>(unsentAfter),
         static_cast<unsigned long>(g_telInflightLines.load()), static_cast<unsigned long>(msNow() - start));
  }

  return (sent > 0 && failures == 0 && !readError && unsentAfter == 0);
}

void gracefulDrainBeforeOtaReboot(const char* contextLabel) {
  uint32_t t0 = msNow();
  uint32_t drainedCount = 0;
  uint32_t sentDirect = 0;
  TelemetryData item{};

  // v5.28.1: no OTA de 2026-12-06 o cartão estava fora do ar e 4 amostras foram descartadas.
  if (!g_sdOk) {
    LOGW("[DRAIN] Cartão indisponível: tentando remontar antes do reboot...");
    if (sdInit()) sdReconcilePendingState("reinit");
  }

  if (sensorQueue != nullptr) {
    while (xQueueReceive(sensorQueue, &item, 0) == pdPASS) {
#ifdef ESP32
      wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
      uint32_t payloadLen = 0;
      bool jsonOk = buildTelemetryJson(item, g_netSharedJsonBuf, sizeof(g_netSharedJsonBuf), payloadLen);
      bool queuedOk = false;

      if (g_sdOk && jsonOk) {
        queuedOk = sdAppendPendingLine(g_netSharedJsonBuf, payloadLen);
      }
      bool sentNow = false;
      if (!queuedOk && jsonOk && g_mqttConnected && client.connected()) {
        // v5.28.1: sem cartão, mas com MQTT: publica direto em vez de descartar
        sentNow = mqttPublish(g_topicTelemetry, reinterpret_cast<const uint8_t*>(g_netSharedJsonBuf),
                              payloadLen, false);
        if (sentNow) sentDirect++;
      }

      if (sentNow) {
        LOGI("[DRAIN] Amostra seq=%lu publicada direto no MQTT (cartão indisponível).",
             static_cast<unsigned long>(item.seq));
      } else if (!queuedOk) {
        g_telemetryDropped++;
        LOGW("[DRAIN] Falha ao gravar seq=%lu no SD antes do reboot (dropped=%lu).",
             static_cast<unsigned long>(item.seq),
             static_cast<unsigned long>(g_telemetryDropped.load()));
      } else {
        drainedCount++;
        LOGI("[DRAIN] Amostra seq=%lu (ts=%lu) drenada da RAM para a fila WAL do SD.",
             static_cast<unsigned long>(item.seq),
             static_cast<unsigned long>(item.timestamp));
      }

      if (g_sdOk) {
        sdCsvAppendRow(item, sentNow ? "SENT" : (queuedOk ? "QUEUED" : "DROP"));  // /historico
      }
    }
  }

  persistSeqIfNeeded(true);
  persistOffsetIfNeeded(true);

  uint32_t tsSnap = 0;
  if (lockSem(tsMutex, 50)) {
    tsSnap = g_lastTelemetryTs;
    g_tsDirty = 0;
    unlockSem(tsMutex);
  }
  if (tsSnap > 0) {
    persistLastTsIfNeeded(true, tsSnap);
  }

  LOGI("[DRAIN] Concluído (%s) em %lu ms: %lu amostra(s) salva(s) no SD, %lu publicada(s) direto | NVS sincronizado (seq=%lu, last_ts=%lu).",
       contextLabel ? contextLabel : "reboot",
       static_cast<unsigned long>(msNow() - t0),
       static_cast<unsigned long>(drainedCount),
       static_cast<unsigned long>(sentDirect),
       static_cast<unsigned long>(g_telemetrySeq.load()),
       static_cast<unsigned long>(tsSnap));
}
// ======================================================================================
// v5.28.0: HISTÓRICO CSV EM /historico/AAAA/MM/ (fora da raiz do FAT16)
// ======================================================================================

static bool sdEnsureDirLocked(const char* path) {
  if (SD.exists(path)) return true;
  return SD.mkdir(path);
}

static bool sdEnsureHistoryDirsLocked(const char* yearDir, const char* monthDir) {
  if (!sdEnsureDirLocked(sdlayout::HIST_ROOT)) return false;
  if (!sdEnsureDirLocked(yearDir)) return false;
  if (strcmp(yearDir, monthDir) != 0 && !sdEnsureDirLocked(monthDir)) return false;
  return true;
}

bool sdCsvAppendRow(const TelemetryData& d, const char* status) {
  if (!g_sdOk) return false;

  char yearDir[32], monthDir[40], path[72];
  sdlayout::historyPathsForEpoch(d.timestamp, yearDir, sizeof(yearDir), monthDir, sizeof(monthDir),
                                 path, sizeof(path));

  char tid[80];
  makeTelemetryId(tid, sizeof(tid), d.timestamp, d.seq);
  char row[256];
  int n = snprintf(row, sizeof(row), "%lu,%.2f,%.2f,%d,%d,%d,%d,%d,%.2f,%s,%s,%lu\n",
                   static_cast<unsigned long>(d.timestamp),
                   d.air_temp, d.air_hum,
                   d.soil_moisture, d.light_level,
                   d.rain_raw, d.rain_pct, d.rain_detected ? 1 : 0,
                   d.uv_index,
                   status ? status : "-",
                   tid,
                   static_cast<unsigned long>(d.seq));
  if (n <= 0 || static_cast<size_t>(n) >= sizeof(row)) {
    g_csvErrors++;
    return false;
  }

  if (!lockSem(sdMutex, 1500)) {
    g_csvErrors++;
    return false;
  }

  bool ok = sdEnsureHistoryDirsLocked(yearDir, monthDir);
  bool needHeader = false;
  if (ok) {
    if (!SD.exists(path)) {
      needHeader = true;
    } else {
      File s = SD.open(path, FILE_READ);
      if (s) { needHeader = (s.size() == 0); s.close(); }
    }
    File f = SD.open(path, FILE_APPEND);
    if (!f) {
      ok = false;
    } else {
      if (needHeader) {
        size_t hl = strlen(sdlayout::CSV_HEADER);
        ok = (f.write(reinterpret_cast<const uint8_t*>(sdlayout::CSV_HEADER), hl) == hl) &&
             (f.write('\n') == 1);
      }
      if (ok) {
        ok = (f.write(reinterpret_cast<const uint8_t*>(row), static_cast<size_t>(n)) ==
              static_cast<size_t>(n));
      }
      f.close();
    }
  }
  unlockSem(sdMutex);

  if (!ok) {
    // v5.28.0: o CSV é só uma cópia local; a falha NÃO marca o cartão (a fila continua).
    uint32_t total = ++g_csvErrors;
    if (total <= 3 || (total % 100) == 0) {
      LOGW("[SD][CSV] Falha ao gravar %s (total=%lu). A fila de envio não é afetada.",
           path, static_cast<unsigned long>(total));
    }
  }
  return ok;
}

uint32_t sdMigrateLegacyCsv(uint32_t budgetMs) {
  if (!g_sdOk) return 0;
  const uint32_t t0 = msNow();
  uint32_t moved = 0;
  uint32_t failed = 0;

  // Em lotes: junta nomes, fecha a pasta e só então renomeia (renomear durante a
  // listagem pode pular entradas no FAT).
  for (int round = 0; round < 64; round++) {
    if (timeReached(msNow(), t0 + budgetMs)) break;
    if (!lockSem(sdMutex, 2000)) break;

    char names[16][40];
    uint8_t kinds[16];
    int ys[16], ms[16], ds[16];
    int found = 0;

    File root = SD.open("/");
    if (!root) { unlockSem(sdMutex); break; }
    for (File f = root.openNextFile(); f && found < 16; f = root.openNextFile()) {
      if (!f.isDirectory()) {
        const char* base = baseNameOf(f.name());
        int y = 0, m = 0, d = 0;
        sdlayout::LegacyCsvKind k = sdlayout::classifyRootCsv(base, y, m, d);
        if (k != sdlayout::NOT_LEGACY && strlen(base) < sizeof(names[0])) {
          snprintf(names[found], sizeof(names[0]), "%s", base);
          kinds[found] = static_cast<uint8_t>(k);
          ys[found] = y; ms[found] = m; ds[found] = d;
          found++;
        }
      }
      f.close();
    }
    root.close();

    uint32_t movedThisRound = 0;
    for (int i = 0; i < found; i++) {
      char src[48];
      snprintf(src, sizeof(src), "/%s", names[i]);
      bool done = false;
      for (int attempt = 0; attempt <= 9 && !done; attempt++) {
        char yDir[32], mDir[40], dst[72];
        if (!sdlayout::migrationTarget(names[i], static_cast<sdlayout::LegacyCsvKind>(kinds[i]),
                                       ys[i], ms[i], ds[i], attempt, yDir, sizeof(yDir),
                                       mDir, sizeof(mDir), dst, sizeof(dst))) {
          break;
        }
        if (!sdEnsureHistoryDirsLocked(yDir, mDir)) break;
        if (SD.exists(dst)) continue;  // nunca sobrescreve: tenta o próximo sufixo
        if (SD.rename(src, dst)) {
          done = true;
          LOGD("[SD][MIGRA] %s -> %s", src, dst);
        }
        break;
      }
      if (done) { moved++; movedThisRound++; } else { failed++; }
    }
    unlockSem(sdMutex);

    if (found == 0 || movedThisRound == 0) break;  // terminou, ou nada anda: não insiste
#ifdef ESP32
    wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01) | v5.28.1: pode rodar dentro da task Net (auto-recuperação)
#endif
    vTaskDelay(1);  // cede a CPU entre lotes
  }

  g_histMigrated += moved;
  if (moved > 0 || failed > 0) {
    LOGI("[SD][MIGRA] Histórico organizado: %lu CSV movidos da raiz para %s (falhas=%lu, %lums).",
         static_cast<unsigned long>(moved), sdlayout::HIST_ROOT,
         static_cast<unsigned long>(failed), static_cast<unsigned long>(msNow() - t0));
  }
  return moved;
}

// ======================================================================================
// v5.30.0 (SD-2/SD-5/SD-6): ESPAÇO DO CARTÃO E LIMPEZA DO HISTÓRICO
// ======================================================================================

static bool sdRefreshSpaceLocked() {
  uint64_t total = SD.totalBytes();
  uint64_t used = SD.usedBytes();
  if (total == 0 || used > total) {
    s_sdStatsOk = false;
    g_sdSpaceKnown.store(false);
    return false;
  }
  s_sdTotalBytes = total;
  s_sdFreeBytes = total - used;
  s_queueAtRefresh = g_queueBytesDirty.load() ? sdQueueComputeTotalBytesLocked() : g_cachedQueueBytes.load();
  s_sdStatsOk = true;
  g_sdFreeMb.store(static_cast<uint32_t>(s_sdFreeBytes / sdspace::MB));
  g_sdUsedPct.store(static_cast<uint32_t>((used * 100ULL) / total));
  g_sdSpaceKnown.store(true);
  return true;
}

// Pedido urgente (fila no teto ou pouco espaço) só vale depois do intervalo mínimo: sem isso, com a
// fila cheia e nada para apagar, cada gravação recusada faria uma nova rodada no cartão.
static bool hkUrgentReady(uint32_t now) {
  return s_hkUrgent.load() && deadlineDue(now, s_hkUrgentNotBeforeMs, SD_HK_PERIOD_MS);  // FW-WRAP-01
}
bool sdHousekeepingDue() {
  if (!g_sdOk) return false;
  uint32_t now = msNow();
  return hkUrgentReady(now) || deadlineDue(now, s_hkNextMs, SD_HK_PERIOD_MS) ||
         deadlineDue(now, s_spaceNextMs, SD_HK_PERIOD_MS);  // FW-WRAP-01
}

struct HistEntry { int key; char name[40]; };

// Lista os filhos de `dir` aceitos por `accept` (que devolve a chave de ordenação), em ordem crescente.
static int histListLocked(const char* dir, bool wantDir, int (*accept)(const char*), HistEntry* out, int maxN) {
  File d = SD.open(dir);
  if (!d || !d.isDirectory()) { if (d) d.close(); return -1; }
  int n = 0;
  for (File f = d.openNextFile(); f; f = d.openNextFile()) {
    const char* base = baseNameOf(f.name());
    bool isDir = f.isDirectory();
    int key = (isDir == wantDir) ? accept(base) : -1;
    if (key >= 0 && n < maxN) {
      out[n].key = key;
      snprintf(out[n].name, sizeof(out[n].name), "%s", base);
      n++;
    }
    f.close();
  }
  d.close();
  for (int i = 1; i < n; i++) {  // inserção: poucos itens (anos, meses, dias)
    HistEntry k = out[i];
    int j = i - 1;
    while (j >= 0 && out[j].key > k.key) { out[j + 1] = out[j]; j--; }
    out[j + 1] = k;
  }
  return n;
}
static int acceptYear(const char* b) { int y; return sdspace::parseYearDir(b, y) ? y : -1; }
static int acceptMonth(const char* b) { int m; return sdspace::parseMonthDir(b, m) ? m : -1; }
static int acceptDay(const char* b) {
  int y, m, d;
  return sdspace::parseHistoryDayName(b, y, m, d) ? static_cast<int>(sdspace::daysFromCivil(y, m, d)) : -1;
}

static bool sdDirEmptyLocked(const char* path) {
  File d = SD.open(path);
  if (!d) return false;
  File c = d.openNextFile();
  bool empty = !c;
  if (c) c.close();
  d.close();
  return empty;
}

// Uma rodada. Devolve true se ainda há trabalho (parou pelo limite de apagamentos).
static bool sdHistoryPurgePassLocked(int32_t today, uint32_t& deleted, const char*& why) {
  static HistEntry years[20], months[12], days[40];
  int32_t oldestKept = -1;
  bool more = false, stop = false;
  int ny = histListLocked(sdlayout::HIST_ROOT, true, acceptYear, years, 20);
  for (int iy = 0; iy < ny && !stop; iy++) {
    char ypath[64];
    snprintf(ypath, sizeof(ypath), "%s/%s", sdlayout::HIST_ROOT, years[iy].name);
    int nm = histListLocked(ypath, true, acceptMonth, months, 12);
    for (int im = 0; im < nm && !stop; im++) {
      char mpath[112];
      snprintf(mpath, sizeof(mpath), "%s/%s", ypath, months[im].name);
      int nd = histListLocked(mpath, false, acceptDay, days, 40);
      for (int id = 0; id < nd; id++) {
        bool spaceLow = sdspace::lowSpace(s_sdFreeBytes, s_sdTotalBytes, HIST_MIN_FREE_PCT);
        if (!sdspace::historyDayShouldGo(days[id].key, today, HIST_RETENTION_DAYS, spaceLow)) {
          oldestKept = days[id].key;  // ordem crescente: os próximos são mais novos
          stop = true;
          break;
        }
        // v5.30.1 (FW-LOG-2): ao parar, este dia (ainda no cartão) é o mais antigo que sobrou:
        // os anteriores já saíram, em ordem crescente.
        if (deleted >= SD_HK_MAX_DELETES_PER_PASS) { oldestKept = days[id].key; more = true; stop = true; break; }
        char fpath[160];
        snprintf(fpath, sizeof(fpath), "%s/%s", mpath, days[id].name);
        uint32_t sz = 0;
        { File f = SD.open(fpath, FILE_READ); if (f) { sz = static_cast<uint32_t>(f.size()); f.close(); } }
        if (sdRemoveVerifiedLocked(fpath)) {
          deleted++;
          g_histDeleted++;
          s_sdFreeBytes += sz;
          why = spaceLow ? "espaco" : "idade";
        } else {
          g_sdDeleteErrors++;
          oldestKept = days[id].key;  // não saiu: continua sendo o mais antigo
          more = true; stop = true;  // tenta de novo na próxima rodada
          break;
        }
      }
      if (sdDirEmptyLocked(mpath)) SD.rmdir(mpath);
    }
    if (sdDirEmptyLocked(ypath)) SD.rmdir(ypath);
  }
  g_histOldestDay.store(oldestKept);  // v5.30.1: também na rodada parcial
  return more;
}

void sdHousekeepingRun(uint32_t nowEpoch, bool allowWork) {
  if (!g_sdOk) return;
  uint32_t now = msNow();
  bool spaceDue = deadlineDue(now, s_spaceNextMs, SD_HK_PERIOD_MS);  // v5.33.0 (FW-WRAP-01)
  bool hkDue = hkUrgentReady(now) || deadlineDue(now, s_hkNextMs, SD_HK_PERIOD_MS);
  if (!spaceDue && !hkDue) return;
  if (!lockSem(sdMutex, 500)) return;  // cartão ocupado: fica para a próxima volta
  if (spaceDue || hkDue) {
    sdRefreshSpaceLocked();
    s_spaceNextMs = now + SD_SPACE_REFRESH_MS;
  }
  if (hkDue && s_sdStatsOk && sdspace::lowSpace(s_sdFreeBytes, s_sdTotalBytes, HIST_MIN_FREE_PCT)) {
    s_hkUrgent.store(true);
  }
  if (!hkDue) { unlockSem(sdMutex); return; }
  if (!allowWork) {  // válvula aberta ou OTA: o cartão fica livre para o que importa agora
    unlockSem(sdMutex);
    s_hkNextMs = now + SD_HK_BUSY_RETRY_MS;
    s_hkUrgentNotBeforeMs = now + SD_HK_BUSY_RETRY_MS;
    return;
  }
  int32_t today = isValidEpoch(nowEpoch) ? static_cast<int32_t>(nowEpoch / 86400UL) : -1;
  if (today < 0) {
    unlockSem(sdMutex);
    s_hkNextMs = now + SD_HK_BUSY_RETRY_MS;
    s_hkUrgentNotBeforeMs = now + SD_HK_BUSY_RETRY_MS;
    if (!s_hkClockWarned) {  // uma vez por episódio, não a cada minuto
      s_hkClockWarned = true;
      LOGW("[SD][HIST] Relógio sem hora válida: limpeza do histórico adiada (nada é apagado sem data).");
    }
    return;
  }
  s_hkClockWarned = false;
  uint32_t deleted = 0;
  const char* why = "-";
  bool more = sdHistoryPurgePassLocked(today, deleted, why);
  unlockSem(sdMutex);
  bool stillLow = s_sdStatsOk && sdspace::lowSpace(s_sdFreeBytes, s_sdTotalBytes, HIST_MIN_FREE_PCT);
  s_hkUrgent.store(more && stillLow);
  s_hkNextMs = now + (more ? SD_HK_CONTINUE_MS : SD_HK_PERIOD_MS);
  s_hkUrgentNotBeforeMs = now + (deleted > 0 ? SD_HK_CONTINUE_MS : SD_HK_BUSY_RETRY_MS);
  if (deleted > 0 && lockSem(sdMutex, 500)) { sdRefreshSpaceLocked(); unlockSem(sdMutex); }
  // Log quando apaga algo e, uma vez por boot, um resumo mesmo sem nada apagado (prova de que a
  // rotina rodou e mostra o estado do cartão).
  if (deleted > 0 || !s_hkSummaryLogged) {
    s_hkSummaryLogged = true;
    int32_t od = g_histOldestDay.load();
    char since[16] = "-";
    if (od >= 0) {
      int oy = 0, om = 0, odd = 0;
      sdlayout::civilFromEpoch(static_cast<uint32_t>(od) * 86400UL, oy, om, odd);
      snprintf(since, sizeof(since), "%04d-%02d-%02d", oy, om, odd);
    }
    LOGI("[SD][HIST] %s: %lu dia(s) apagado(s) (motivo=%s) | livre %lu MB (%lu%% usado) | histórico desde %s | retenção %u dias, mínimo %u%% livre%s",
         deleted > 0 ? "Limpeza" : "Verificação", static_cast<unsigned long>(deleted), why,
         static_cast<unsigned long>(g_sdFreeMb.load()), static_cast<unsigned long>(g_sdUsedPct.load()),
         since, static_cast<unsigned>(HIST_RETENTION_DAYS), static_cast<unsigned>(HIST_MIN_FREE_PCT),
         more ? " | continua em 15 s" : "");
  }
}
