/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/test_host/sd_wal/test_sd_v528.cpp
 * REVISÃO: 2026-12-07 UTC (v5.30.0: teto da fila pelo espaço livre, limpeza do histórico (SD-2/SD-5);
 *          v5.29.0: 3a tentativa de gravação antes de remontar, FW-SD-10)
 * PROPÓSITO: Testes no PC (g++, sem a placa) do cartão SD:
 *   - regras puras de core/sd_layout (datas, nomes, validação de linha);
 *   - o sd_telemetry_wal.cpp REAL compilado contra um FAT em memória com falhas injetadas
 *     (mutex ocupado, abrir/seek falhando, remoção recusada, cauda cortada, fila cheia,
 *     CSV falhando, migração da raiz).
 * COMO RODAR: firmware/test_host/sd_wal/rodar_testes.sh (ou o comando no topo do script).
 * ===================================================================================
 */
#include <Arduino.h>
#include <SD.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <atomic>
#include <cstdio>
#include <string>
#include <vector>
#include "core/sd_layout.h"
#include "core/sd_space.h"
#include "core/reboot_guard.h"
#include "core/health_rules.h"
#include "hal/sd_telemetry_wal.h"

extern MockFs g_fs;
extern std::vector<std::string> g_published;
extern int g_publishFailAfter, g_semBusy;
extern uint32_t g_pendingOffset, g_pendingSegRead, g_pendingSegWrite, g_offDirty;
extern uint32_t g_nvsOff, g_nvsR, g_nvsW;
extern std::atomic<uint32_t> g_sdCorruptLines, g_telemetryDropped, g_sdWriteErrors;
extern PubSubClient client;
extern bool g_logVerbose;
extern uint32_t g_fakeMillis;
extern bool g_fakeCrashSafe;
extern uint32_t g_sdLastReinitMs;
extern std::atomic<uint32_t> g_mqttSessionSeq;

static int g_fail = 0, g_ok = 0;
#define CHECK(cond) do { if (cond) { g_ok++; } else { g_fail++; printf("  FALHOU %s:%d  %s\n", __FILE__, __LINE__, #cond); } } while (0)
#define TEST(name) static void name(); struct R_##name { R_##name() { tests().push_back({#name, name}); } } r_##name; static void name()
struct T { const char* n; void (*f)(); };
static std::vector<T>& tests() { static std::vector<T> v; return v; }

// ---------- auxiliares ----------
static int g_peakOpenFiles = 0, g_openRefused = 0;  // v5.32.2: somados entre os testes (o resetAll zera o g_fs)
static void resetAll() {
  if (g_fs.peakOpenFiles > g_peakOpenFiles) g_peakOpenFiles = g_fs.peakOpenFiles;
  g_openRefused += g_fs.openRefused;
  g_fs = MockFs();
  g_fs.maxFiles = SD_MAX_OPEN_FILES;  // v5.32.2 (FW-SD-RAM-01): todos os testes rodam com o limite real
  g_fs.nodes["/queue"].dir = true;
  g_published.clear();
  g_publishFailAfter = -1;
  g_semBusy = 0;
  g_pendingOffset = g_pendingSegRead = g_pendingSegWrite = 0;
  g_offDirty = 0;
  g_nvsOff = g_nvsR = g_nvsW = 0;
  g_sdCorruptLines = 0;
  g_telemetryDropped = 0;
  g_csvErrors = 0; g_sdDeleteErrors = 0; g_sdTornTails = 0; g_queueFullRejects = 0;
  g_sdOk = true;
  g_queueBytesDirty = true;
  client.conn = true;
  g_sdAppendRepairs = 0; g_sdAppendLost = 0; g_sdVerifyFails = 0;
  sdInit();  // v5.28.1: zera também o rastreio da fila (estado estático do módulo)
  g_telConfirmMs = 0;  // v5.28.2: testes antigos = confirmação imediata (comportamento anterior)
  g_telResent = 0;
}
static std::string line(uint32_t seq) {
  char b[160];
  snprintf(b, sizeof(b), "{\"timestamp\":%u,\"telemetry_seq\":%u,\"telemetry_id\":\"TEST-THING:%u:%u\",\"sys\":{\"pad\":\"%s\"}}",
           1796500000u + seq, seq, 1796500000u + seq, seq, "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx");
  return b;
}
static std::string segPath(uint32_t id) { char p[64]; queueMakeSegPath(id, p, sizeof(p)); return p; }
static void putSeg(uint32_t id, uint32_t firstSeq, uint32_t n) {
  std::string d;
  for (uint32_t i = 0; i < n; i++) d += line(firstSeq + i) + "\n";
  g_fs.nodes[segPath(id)].data = d;
}
static uint32_t seqOf(const std::string& s) {
  size_t i = s.find("\"telemetry_seq\":"); return i == std::string::npos ? 0 : static_cast<uint32_t>(atoi(s.c_str() + i + 16));
}
static void drainAll(int rounds = 20) { for (int i = 0; i < rounds; i++) pendingFlushTick(true); }
static bool publishedExactly(uint32_t from, uint32_t to) {
  std::vector<uint32_t> got; for (auto& p : g_published) got.push_back(seqOf(p));
  std::vector<uint32_t> want; for (uint32_t s = from; s <= to; s++) want.push_back(s);
  // reenvio é permitido (idempotente na nuvem), perda não: todos presentes, em ordem crescente
  std::vector<uint32_t> uniq;
  for (uint32_t g : got) if (uniq.empty() || uniq.back() != g) uniq.push_back(g);
  std::vector<uint32_t> sorted = uniq; std::sort(sorted.begin(), sorted.end());
  sorted.erase(std::unique(sorted.begin(), sorted.end()), sorted.end());
  return sorted == want;
}

// ================= regras puras =================
TEST(layout_datas_e_caminhos) {
  int y, m, d;
  sdlayout::civilFromEpoch(1796519391u, y, m, d);
  CHECK(y == 2026 && m == 12 && d == 6);
  sdlayout::civilFromEpoch(951782400u, y, m, d);  // 2000-02-29
  CHECK(y == 2000 && m == 2 && d == 29);
  CHECK(sdlayout::isPlausibleDate(2028, 2, 29));
  CHECK(!sdlayout::isPlausibleDate(2026, 2, 29));
  CHECK(!sdlayout::isPlausibleDate(2106, 2, 6));
  char a[32], b[40], f[72];
  CHECK(sdlayout::historyPathsForEpoch(1796519391u, a, sizeof(a), b, sizeof(b), f, sizeof(f)));
  CHECK(std::string(a) == "/historico/2026" && std::string(b) == "/historico/2026/12");
  CHECK(std::string(f) == "/historico/2026/12/telemetria_2026-12-06.csv");
  CHECK(!sdlayout::historyPathsForEpoch(0u, a, sizeof(a), b, sizeof(b), f, sizeof(f)));
  CHECK(std::string(f) == "/historico/sem_data/telemetria_sem_data.csv");
}

TEST(layout_classifica_raiz) {
  int y, m, d;
  CHECK(sdlayout::classifyRootCsv("telemetry_2026-03-06.csv", y, m, d) == sdlayout::LEGACY_DATED && y == 2026 && m == 3 && d == 6);
  CHECK(sdlayout::classifyRootCsv("telemetry_2106-02-06.csv", y, m, d) == sdlayout::LEGACY_UNDATED);
  CHECK(sdlayout::classifyRootCsv("telemetry_default.csv", y, m, d) == sdlayout::LEGACY_UNDATED);
  CHECK(sdlayout::classifyRootCsv("telemetry_2026-3-6.csv", y, m, d) == sdlayout::NOT_LEGACY);
  CHECK(sdlayout::classifyRootCsv("pending_telemetry.ndjson", y, m, d) == sdlayout::NOT_LEGACY);
  CHECK(sdlayout::classifyRootCsv("telemetry_2026-03-06.csv.bak", y, m, d) == sdlayout::NOT_LEGACY);
  char a[32], b[40], o[72];
  CHECK(sdlayout::migrationTarget("telemetry_2026-03-06.csv", sdlayout::LEGACY_DATED, 2026, 3, 6, 0, a, 32, b, 40, o, 72));
  CHECK(std::string(o) == "/historico/2026/03/telemetria_2026-03-06.csv");
  CHECK(sdlayout::migrationTarget("telemetry_2026-03-06.csv", sdlayout::LEGACY_DATED, 2026, 3, 6, 2, a, 32, b, 40, o, 72));
  CHECK(std::string(o) == "/historico/2026/03/telemetria_2026-03-06_raiz2.csv");
  CHECK(sdlayout::migrationTarget("telemetry_2106-02-06.csv", sdlayout::LEGACY_UNDATED, 0, 0, 0, 0, a, 32, b, 40, o, 72));
  CHECK(std::string(o) == "/historico/sem_data/telemetry_2106-02-06.csv");
}

TEST(layout_nome_de_segmento_estrito) {
  uint32_t id = 0;
  CHECK(sdlayout::parseSegmentName("q_00000012.ndjson", id) && id == 12);
  CHECK(!sdlayout::parseSegmentName("q_12.ndjson", id));
  CHECK(!sdlayout::parseSegmentName("q_00000012.ndjson.bak", id));
  CHECK(!sdlayout::parseSegmentName("q_0000001x.ndjson", id));
}

TEST(layout_linha_completa) {
  std::string ok = line(7);
  CHECK(sdlayout::isCompleteTelemetryLine(ok.c_str(), ok.size()));
  std::string cortada = ok.substr(0, 40);
  std::string colada = cortada + line(8);  // cauda cortada + próxima linha (o caso da queda de energia)
  CHECK(!sdlayout::isCompleteTelemetryLine(colada.c_str(), colada.size()));
  std::string duas = line(1) + line(2);
  CHECK(!sdlayout::isCompleteTelemetryLine(duas.c_str(), duas.size()));
  std::string semId = "{\"timestamp\":1,\"telemetry_seq\":2,\"x\":\"}\"}";
  CHECK(!sdlayout::isCompleteTelemetryLine(semId.c_str(), semId.size()));
  std::string comEscape = "{\"telemetry_id\":\"a\\\"}b\",\"v\":1}";
  CHECK(sdlayout::isCompleteTelemetryLine(comEscape.c_str(), comEscape.size()));
}

// ================= fila (código real) =================
TEST(fila_normal_entrega_tudo_e_apaga) {
  resetAll();
  putSeg(0, 1, 5); putSeg(1, 6, 5); putSeg(2, 11, 3);
  g_pendingSegRead = 0; g_pendingSegWrite = 2;
  sdReconcilePendingState("boot");
  drainAll();
  CHECK(publishedExactly(1, 13));
  CHECK(!g_fs.exists(segPath(0)) && !g_fs.exists(segPath(1)));
  CHECK(g_sdDeleteErrors.load() == 0);
}

TEST(fila_erro_de_leitura_nao_pula_segmento) {
  // Antes da 5.28.0: falha ao abrir o segmento 0 fazia a rodada pular para o 1 e gravar o
  // cursor depois dele; o segmento 0 nunca era enviado.
  // Cenário real do defeito: 3 segmentos, o primeiro falha ao abrir uma vez.
  // Na 5.27.0 o segmento 0 ficava órfão para sempre (8 de 12 leituras enviadas).
  resetAll();
  putSeg(0, 1, 4); putSeg(1, 5, 4); putSeg(2, 9, 4);
  g_pendingSegRead = 0; g_pendingSegWrite = 2;
  sdReconcilePendingState("boot");
  g_fs.failOpen.insert(segPath(0));
  pendingFlushTick(true);
  CHECK(g_published.empty());
  CHECK(g_pendingSegRead == 0);  // cursor não andou
  g_fs.failOpen.clear();
  drainAll();
  CHECK(publishedExactly(1, 12));
  CHECK(!g_fs.exists(segPath(0)));
}

TEST(fila_mutex_ocupado_e_seek_falho_nao_pulam) {
  resetAll();
  putSeg(0, 1, 3); putSeg(1, 4, 3);
  g_pendingSegRead = 0; g_pendingSegWrite = 1;
  sdReconcilePendingState("boot");
  g_fs.failSeekCount = 1;
  pendingFlushTick(true);
  CHECK(g_pendingSegRead == 0 && g_pendingOffset == 0);
  drainAll();
  CHECK(publishedExactly(1, 6));
}

TEST(fila_remocao_recusada_e_repetida) {
  resetAll();
  putSeg(0, 1, 3); putSeg(1, 4, 3);
  g_pendingSegRead = 0; g_pendingSegWrite = 1;
  sdReconcilePendingState("boot");
  g_fs.failRemove.insert(segPath(0));
  drainAll(3);
  CHECK(publishedExactly(1, 6));
  CHECK(g_fs.exists(segPath(0)));          // ainda lá (remoção recusada)
  CHECK(g_sdDeleteErrors.load() >= 1);     // e contado
  g_fs.failRemove.clear();
  sdReconcilePendingState("append_periodic");
  CHECK(!g_fs.exists(segPath(0)));         // o reconcile repetiu e removeu
}

TEST(fila_segmento_abaixo_do_cursor_reenviado_uma_vez) {
  // Sobra desconhecida (ex.: reinício entre enviar e apagar): reenviar é seguro.
  resetAll();
  putSeg(3, 1, 2); putSeg(5, 3, 2);
  g_pendingSegRead = 5; g_pendingSegWrite = 5;
  sdReconcilePendingState("boot");
  CHECK(g_pendingSegRead == 3);
  drainAll();
  CHECK(publishedExactly(1, 4));
  CHECK(!g_fs.exists(segPath(3)));
}

TEST(fila_cauda_cortada_selada_no_boot) {
  resetAll();
  std::string d = line(1) + "\n" + line(2).substr(0, 50);  // energia caiu no meio da linha 2
  g_fs.nodes[segPath(0)].data = d;
  g_pendingSegRead = 0; g_pendingSegWrite = 0;
  sdReconcilePendingState("boot");
  CHECK(g_sdTornTails.load() == 1);
  std::string l3 = line(3);
  CHECK(sdAppendPendingLine(l3.c_str(), l3.size()));
  drainAll();
  CHECK(g_published.size() == 2 && seqOf(g_published[0]) == 1 && seqOf(g_published[1]) == 3);
  CHECK(g_sdCorruptLines.load() == 1);  // só o pedaço cortado foi descartado
}

TEST(fila_falha_de_publicacao_nao_grava_cursor) {
  resetAll();
  putSeg(0, 1, 5);
  g_pendingSegRead = 0; g_pendingSegWrite = 0;
  sdReconcilePendingState("boot");
  g_publishFailAfter = 2;
  pendingFlushTick(true);
  CHECK(g_pendingOffset == 0);  // rodada com falha não grava cursor (reenviará: idempotente)
  g_publishFailAfter = -1;
  drainAll();
  CHECK(publishedExactly(1, 5));
}

TEST(fila_cheia_conta_recusa_sem_contar_perda) {
  resetAll();
  g_fs.nodes[segPath(0)].data = std::string(QUEUE_MAX_BYTES - 10, 'x');
  g_queueBytesDirty = true;
  std::string l = line(1);
  CHECK(!sdAppendPendingLine(l.c_str(), l.size()));
  CHECK(g_queueFullRejects.load() == 1);
  CHECK(g_telemetryDropped.load() == 0);  // quem descarta é o chamador (não conta duas vezes)
}

TEST(fila_pasta_ilegivel_nao_zera_cursor) {
  resetAll();
  putSeg(7, 1, 2);
  g_pendingSegRead = 7; g_pendingSegWrite = 7; g_pendingOffset = 10;
  g_fs.failOpen.insert("/queue");
  sdReconcilePendingState("pre_flush");
  CHECK(g_pendingSegRead == 7 && g_pendingOffset == 10);
}

// ================= histórico CSV =================
static TelemetryData sample(uint32_t ts, uint32_t seq) {
  TelemetryData d{}; d.timestamp = ts; d.seq = seq; d.air_temp = 25.5f; d.air_hum = 60; d.soil_moisture = 40;
  return d;
}

TEST(csv_vai_para_historico_com_cabecalho) {
  resetAll();
  CHECK(sdCsvAppendRow(sample(1796519391u, 1), "SENT"));
  CHECK(sdCsvAppendRow(sample(1796519421u, 2), "QUEUED"));
  const std::string p = "/historico/2026/12/telemetria_2026-12-06.csv";
  CHECK(g_fs.exists(p));
  const std::string& data = g_fs.nodes[p].data;
  CHECK(data.rfind("Timestamp,Temp,Umid", 0) == 0);
  CHECK(std::count(data.begin(), data.end(), '\n') == 3);
  CHECK(sdCsvAppendRow(sample(1796519391u + 86400u, 3), "SENT"));  // virou o dia (UTC): arquivo novo também com cabeçalho
  CHECK(g_fs.nodes["/historico/2026/12/telemetria_2026-12-07.csv"].data.rfind("Timestamp,", 0) == 0);
  CHECK(sdCsvAppendRow(sample(0u, 4), "SENT"));
  CHECK(g_fs.exists("/historico/sem_data/telemetria_sem_data.csv"));
  // nenhum CSV na raiz
  int raiz = 0; for (auto& kv : g_fs.nodes) if (MockFs::parent(kv.first) == "/" && !kv.second.dir) raiz++;
  CHECK(raiz == 0);
}

TEST(csv_falhando_nao_derruba_a_fila) {
  resetAll();
  g_fs.failOpen.insert("/historico/2026/12/telemetria_2026-12-06.csv");
  CHECK(!sdCsvAppendRow(sample(1796519391u, 1), "SENT"));
  CHECK(g_csvErrors.load() == 1);
  CHECK(g_sdOk);  // antes da 5.28.0: sdMarkErrorAndTriggerReinit derrubava a fila
  std::string l = line(1);
  CHECK(sdAppendPendingLine(l.c_str(), l.size()));
}

// ================= migração da raiz =================
TEST(migracao_move_sem_apagar_e_e_idempotente) {
  resetAll();
  g_fs.nodes["/telemetry_2026-03-06.csv"].data = "a";
  g_fs.nodes["/telemetry_2026-12-05.csv"].data = "b";
  g_fs.nodes["/telemetry_2106-02-06.csv"].data = "c";
  g_fs.nodes["/telemetry_default.csv"].data = "d";
  g_fs.nodes["/pending_telemetry.bak"].data = "legado";   // não é CSV: fica
  g_fs.nodes["/.Trash-1000"].dir = true;                   // pasta de outro computador: fica
  g_fs.nodes["/historico"].dir = true;
  g_fs.nodes["/historico/2026"].dir = true;
  g_fs.nodes["/historico/2026/12"].dir = true;
  g_fs.nodes["/historico/2026/12/telemetria_2026-12-05.csv"].data = "ja existia";
  uint32_t moved = sdMigrateLegacyCsv(20000);
  CHECK(moved == 4);
  CHECK(g_fs.nodes["/historico/2026/03/telemetria_2026-03-06.csv"].data == "a");
  CHECK(g_fs.nodes["/historico/2026/12/telemetria_2026-12-05.csv"].data == "ja existia");   // nunca sobrescreve
  CHECK(g_fs.nodes["/historico/2026/12/telemetria_2026-12-05_raiz1.csv"].data == "b");
  CHECK(g_fs.nodes["/historico/sem_data/telemetry_2106-02-06.csv"].data == "c");
  CHECK(g_fs.nodes["/historico/sem_data/telemetry_default.csv"].data == "d");
  CHECK(g_fs.exists("/pending_telemetry.bak") && g_fs.exists("/.Trash-1000"));
  CHECK(!g_fs.exists("/telemetry_2026-03-06.csv"));
  CHECK(sdMigrateLegacyCsv(20000) == 0);  // segunda vez: nada a fazer
}

TEST(migracao_101_arquivos_como_no_cartao_real) {
  resetAll();
  uint32_t ts = 1772766000u;  // 2026-03-06
  for (int i = 0; i < 100; i++) {
    int y, m, d; sdlayout::civilFromEpoch(ts + i * 86400u, y, m, d);
    char n[48]; snprintf(n, sizeof(n), "/telemetry_%04d-%02d-%02d.csv", y, m, d);
    g_fs.nodes[n].data = "x";
  }
  g_fs.nodes["/telemetry_default.csv"].data = "x";
  CHECK(sdMigrateLegacyCsv(20000) == 101);
  int raiz = 0; for (auto& kv : g_fs.nodes) if (MockFs::parent(kv.first) == "/" && !kv.second.dir) raiz++;
  CHECK(raiz == 0);
}

TEST(migracao_renomear_recusado_nao_trava) {
  resetAll();
  g_fs.nodes["/telemetry_2026-03-06.csv"].data = "a";
  g_fs.failRename.insert("/telemetry_2026-03-06.csv");
  CHECK(sdMigrateLegacyCsv(20000) == 0);
  CHECK(g_fs.exists("/telemetry_2026-03-06.csv"));  // ficou onde estava, sem perda
}

// ---------- v5.28.1 ----------
extern uint32_t g_fakeMillis;
static std::string seg0() { return g_fs.nodes[segPath(0)].data; }
static size_t endOfLine(const std::string& d, int nLines) {  // posição logo após a n-ésima linha
  size_t p = 0; for (int i = 0; i < nLines; i++) p = d.find('\n', p) + 1; return p;
}
static void appendSeq(uint32_t s) { std::string l = line(s); CHECK(sdAppendPendingLine(l.c_str(), l.size())); }

TEST(wal_regrava_linha_que_sumiu_do_cartao) {  // o caso real da seq 240738
  resetAll();
  for (uint32_t s = 1; s <= 3; s++) appendSeq(s);
  std::string& d = g_fs.nodes[segPath(0)].data;
  d.resize(endOfLine(d, 2));  // a gravação da linha 3 "sumiu" depois de dar certo
  appendSeq(4);
  CHECK(g_sdAppendRepairs == 1);
  CHECK(g_sdAppendLost == 0);
  CHECK(seg0() == line(1) + "\n" + line(2) + "\n" + line(3) + "\n" + line(4) + "\n");
  drainAll();
  CHECK(publishedExactly(1, 4));
}

TEST(wal_perda_maior_que_a_ram_e_contada) {
  resetAll();
  for (uint32_t s = 1; s <= 5; s++) appendSeq(s);
  std::string& d = g_fs.nodes[segPath(0)].data;
  d.resize(endOfLine(d, 1));  // sumiram 2..5; a RAM guarda só as 3 últimas (3, 4, 5)
  appendSeq(6);
  CHECK(g_sdAppendRepairs == 3);
  CHECK(g_sdAppendLost == 1);
  drainAll();
  std::vector<uint32_t> got; for (auto& p : g_published) got.push_back(seqOf(p));
  CHECK((got == std::vector<uint32_t>{1, 3, 4, 5, 6}));
}

TEST(wal_corte_no_meio_da_linha_sela_e_regrava) {
  resetAll();
  for (uint32_t s = 1; s <= 3; s++) appendSeq(s);
  std::string& d = g_fs.nodes[segPath(0)].data;
  d.resize(endOfLine(d, 2) + 10);  // linha 3 cortada no meio
  appendSeq(4);
  CHECK(g_sdTornTails == 1);
  CHECK(g_sdAppendRepairs == 1);
  drainAll();
  CHECK(publishedExactly(1, 4));
  CHECK(g_sdCorruptLines >= 1);  // o pedaço cortado foi recusado, não enviado
}

TEST(wal_gravacao_que_nao_chegou_ao_cartao_e_repetida) {
  resetAll();
  appendSeq(1);
  g_fs.dropWrites = 2;  // linha + '\n' "gravados" mas nada no cartão
  appendSeq(2);
  CHECK(g_sdVerifyFails == 1);
  CHECK(seg0() == line(1) + "\n" + line(2) + "\n");
  drainAll();
  CHECK(publishedExactly(1, 2));
}

TEST(wal_segmento_apagado_depois_de_enviado_nao_e_falso_alarme) {
  resetAll();
  for (uint32_t s = 1; s <= 3; s++) appendSeq(s);
  drainAll();  // envia e apaga o segmento 0
  CHECK(!g_fs.exists(segPath(0)));
  appendSeq(4);  // recria o segmento 0 do zero
  CHECK(g_sdAppendRepairs == 0);
  CHECK(g_sdAppendLost == 0);
  drainAll();
  CHECK(publishedExactly(1, 4));
}

TEST(boot_monta_o_cartao_na_terceira_tentativa) {
  resetAll();
  g_sdOk = false;
  g_fs.failBeginCount = 4;  // cada tentativa = 4 MHz + 1 MHz
  CHECK(sdInitBoot());
  CHECK(g_sdBootAttempts == 3);
  CHECK(g_sdOk);
  g_fs.failBeginCount = 100;
  CHECK(!sdInitBoot());
  CHECK(g_sdBootAttempts == SD_BOOT_MOUNT_ATTEMPTS);
  CHECK(!g_sdOk);
  g_fs.failBeginCount = 0;
}

TEST(auto_recuperacao_migra_a_raiz_uma_vez) {
  resetAll();
  g_fs.nodes["/telemetry_2026-03-06.csv"].data = "a";
  g_sdOk = false;
  g_fakeMillis = 300000;  // fora da janela inicial: espera de 30 s
  sdTryReinit();
  CHECK(g_sdOk);
  CHECK(g_fs.exists("/historico/2026/03/telemetria_2026-03-06.csv"));
  g_fs.nodes["/telemetry_2026-03-07.csv"].data = "b";
  CHECK(sdMigrateLegacyCsvOnce(20000) == 0);  // já migrou neste boot: não roda de novo
  CHECK(g_fs.exists("/telemetry_2026-03-07.csv"));
}

// ================= v5.33.0: versão de campo =================
TEST(sobrevivencia_nao_monta_o_cartao_no_modo_seguro) {  // FW-SURVIVAL-01
  resetAll();
  g_sdOk = false;
  g_fakeMillis = 300000;
  g_fakeCrashSafe = true;
  sdTryReinit();
  CHECK(!g_sdOk);                         // modo seguro: cartão fica de fora
  g_fakeMillis += 60000;
  sdTryReinit();
  CHECK(!g_sdOk);
  g_fakeCrashSafe = false;                // modo seguro acabou
  g_fakeMillis += 60000;
  sdTryReinit();
  CHECK(g_sdOk);                          // monta de novo
}

TEST(cartao_remonta_depois_de_25_dias_ligada) {  // FW-WRAP-01
  resetAll();
  g_sdOk = false;
  g_sdLastReinitMs = 0;                   // o cartão nunca tinha falhado neste boot
  g_fakeMillis = 25u * 86400000u;         // 25 dias de uptime (> 2^31 ms)
  sdTryReinit();
  CHECK(g_sdOk);                          // antes da 5.33.0 esperava até ~49,7 dias
}

// ================= v5.28.2: confirmação adiada da telemetria (FW-TEL-1) =================
static const uint32_t JANELA = 135000;
static void passaTempo(uint32_t ms) { g_fakeMillis += ms; }
static int vezes(uint32_t seq) { int n = 0; for (auto& p : g_published) if (seqOf(p) == seq) n++; return n; }

TEST(tel_queda_antes_da_confirmacao_reenvia) {  // o caso real da seq 241004
  resetAll(); g_telConfirmMs = JANELA;
  for (uint32_t s = 1; s <= 3; s++) appendSeq(s);
  CHECK(pendingFlushTick(true));                 // tudo enviado ao menos uma vez
  CHECK(publishedExactly(1, 3));
  CHECK(g_pendingOffset == 0);                   // mas o cursor gravado não andou
  CHECK(g_fs.exists(segPath(0)));                // e as linhas continuam no cartão
  CHECK(sdTelInflightLines() == 3);
  CHECK(sdQueueUnsentBytes() == 0);              // "pendente" mostra só o que falta enviar
  client.conn = false;                           // roteador desligou
  pendingFlushTick(false);
  CHECK(g_telResent.load() == 3);
  CHECK(sdTelInflightLines() == 0);
  client.conn = true; g_mqttSessionSeq++;        // voltou numa sessão nova
  g_published.clear();
  pendingFlushTick(true);
  CHECK(publishedExactly(1, 3));                 // reenviadas (a nuvem ignora repetidas)
  passaTempo(JANELA + 1000);
  pendingFlushTick(false);                       // sessão viva por 135 s: confirma
  CHECK(sdTelInflightLines() == 0);
  CHECK(!g_fs.exists(segPath(0)));               // agora sim sai do cartão
  CHECK(g_nvsOff == 0 && g_nvsR == 0);
}

TEST(tel_confirma_depois_da_janela_sem_reenviar) {
  resetAll(); g_telConfirmMs = JANELA;
  for (uint32_t s = 1; s <= 5; s++) appendSeq(s);
  pendingFlushTick(true);
  passaTempo(60000);
  appendSeq(6);
  pendingFlushTick(true);                        // 60 s: ainda não confirma as 5 primeiras
  CHECK(sdTelInflightLines() == 6);
  CHECK(g_pendingOffset == 0);
  passaTempo(80000);                             // 140 s depois do 1o envio
  pendingFlushTick(false);
  CHECK(sdTelInflightLines() == 1);              // só a 6 aguarda
  CHECK(g_pendingOffset == endOfLine(seg0(), 5));
  passaTempo(JANELA);
  pendingFlushTick(false);
  CHECK(sdTelInflightLines() == 0);
  for (uint32_t s = 1; s <= 6; s++) CHECK(vezes(s) == 1);   // nenhuma repetida sem queda
}

TEST(tel_sessao_nova_sem_ver_a_queda_reenvia) {
  resetAll(); g_telConfirmMs = JANELA;
  appendSeq(1); appendSeq(2);
  pendingFlushTick(true);
  g_mqttSessionSeq++;                            // reconectou entre duas rodadas
  pendingFlushTick(true);
  CHECK(vezes(1) == 2 && vezes(2) == 2);
  CHECK(g_telResent.load() == 2);
}

TEST(tel_drenagem_com_queda_no_meio_nao_perde) {
  resetAll(); g_telConfirmMs = JANELA;
  putSeg(0, 1, 5); putSeg(1, 6, 5); putSeg(2, 11, 3);
  g_pendingSegRead = 0; g_pendingSegWrite = 2;
  sdReconcilePendingState("boot");
  pendingFlushTick(true);
  CHECK(publishedExactly(1, 13));
  CHECK(g_fs.exists(segPath(0)) && g_fs.exists(segPath(1)));   // nada apagado antes de confirmar
  client.conn = false; pendingFlushTick(false);
  client.conn = true; g_mqttSessionSeq++;
  g_published.clear();
  pendingFlushTick(true);
  CHECK(publishedExactly(1, 13));
  passaTempo(JANELA + 1000);
  pendingFlushTick(false);
  CHECK(!g_fs.exists(segPath(0)) && !g_fs.exists(segPath(1)) && !g_fs.exists(segPath(2)));
  CHECK(g_sdDeleteErrors.load() == 0);
}

TEST(tel_segmento_que_encolheu_recomeca_do_confirmado) {
  resetAll(); g_telConfirmMs = JANELA;
  for (uint32_t s = 1; s <= 3; s++) appendSeq(s);
  pendingFlushTick(true);
  std::string& d = g_fs.nodes[segPath(0)].data;
  d.resize(endOfLine(d, 2));                     // o cartão "perdeu" a linha 3 já enviada
  g_published.clear();
  pendingFlushTick(true);                        // detecta, descarta as marcas...
  pendingFlushTick(true);                        // ...e reenvia do cursor confirmado
  CHECK(vezes(1) >= 1 && vezes(2) >= 1);
  CHECK(g_telResent.load() >= 3);
}

TEST(tel_marcas_cheias_pausam_ate_confirmar) {
  resetAll(); g_telConfirmMs = JANELA;
  for (uint32_t s = 1; s <= TEL_INFLIGHT_MARKS; s++) { appendSeq(s); pendingFlushTick(true); passaTempo(1000); }
  appendSeq(100);
  pendingFlushTick(true);
  CHECK(vezes(100) == 0);                        // pausado: 16 rodadas aguardando confirmação
  passaTempo(JANELA);
  pendingFlushTick(true);
  CHECK(vezes(100) == 1);
  for (uint32_t s = 1; s <= TEL_INFLIGHT_MARKS; s++) CHECK(vezes(s) == 1);
}

TEST(tel_falha_de_publicacao_nao_cria_marca) {
  resetAll(); g_telConfirmMs = JANELA;
  for (uint32_t s = 1; s <= 4; s++) appendSeq(s);
  g_publishFailAfter = 2;
  pendingFlushTick(true);
  CHECK(sdTelInflightLines() == 0);              // rodada com falha: nada conta como enviado
  g_publishFailAfter = -1;
  pendingFlushTick(true);
  CHECK(sdTelInflightLines() == 4);
  CHECK(vezes(1) == 2 && vezes(3) == 1);
}

// ================= v5.29.0: 3a tentativa antes de remontar o cartão (FW-SD-10) =================
TEST(sd_terceira_tentativa_evita_remontar) {   // caso de 07/12 15:15:08Z (verify_write_seg)
  resetAll();
  appendSeq(1);
  uint32_t errAntes = g_sdWriteErrors.load();
  g_fs.dropWrites = 4;   // a gravação original E a 1a repetição "somem"
  appendSeq(2);          // a 3a tentativa grava
  CHECK(g_sdOk);         // cartão não foi marcado para remontar
  CHECK(g_sdWriteErrors.load() == errAntes);
  CHECK(g_sdVerifyFails == 1);
  CHECK(seg0() == line(1) + "\n" + line(2) + "\n");
  drainAll();
  CHECK(publishedExactly(1, 2));
}

// v5.35.2 (FW-SD-REMOUNT-FRAG-01): 5 gravações (original + 4) antes de remontar. Casos reais em que as 3
// gravações antigas falharam em ~190 ms e o cartão foi remontado: 18/12 08:39:33Z, 20/12 05:37:03Z,
// 21/12 01:46:04Z e 21/12 14:11:05Z (a remontagem fragmentou a memória e não curou a falha).
TEST(sd_quarta_e_quinta_tentativas_evitam_remontar) {
  for (int perdidas = 3; perdidas <= 4; ++perdidas) {
    resetAll();
    appendSeq(1);
    uint32_t errAntes = g_sdWriteErrors.load();
    g_fs.dropWrites = 2 * perdidas;   // a gravação original e as primeiras repetições "somem"
    appendSeq(2);
    CHECK(g_sdOk);                    // não remontou
    CHECK(g_sdWriteErrors.load() == errAntes);
    CHECK(g_sdVerifyFails == 1);
    CHECK(seg0() == line(1) + "\n" + line(2) + "\n");   // a linha entrou uma vez só
    drainAll();
    CHECK(publishedExactly(1, 2));
  }
}

TEST(sd_cinco_falhas_seguidas_remonta) {
  resetAll();
  appendSeq(1);
  g_fs.dropWrites = 10;  // nenhuma das 5 gravações chega ao cartão
  std::string l = line(2);
  CHECK(!sdAppendPendingLine(l.c_str(), l.size()));
  CHECK(!g_sdOk);        // aí sim: remonta (e a amostra volta para a fila de RAM no chamador)
  CHECK(sdIsMounted());  // com erro, mas ainda montado: é a medida "antes" da remontagem
  CHECK(seg0() == line(1) + "\n");
}

TEST(sd_pausas_das_regravacoes_e_remontagem_que_fragmenta) {
  // pausas: imediata, 60 ms, 250 ms, 750 ms (e 750 dali em diante)
  CHECK(sdremount::retryDelayMs(0, 60, 250, 750) == 0);
  CHECK(sdremount::retryDelayMs(1, 60, 250, 750) == 60);
  CHECK(sdremount::retryDelayMs(2, 60, 250, 750) == 250);
  CHECK(sdremount::retryDelayMs(3, 60, 250, 750) == 750);
  CHECK(sdremount::retryDelayMs(9, 60, 250, 750) == 750);
  uint32_t total = 0;
  for (uint32_t t = 0; t < SD_APPEND_RETRY_MAX; ++t) {
    total += sdremount::retryDelayMs(t, SD_APPEND_RETRY_DELAY_MS, SD_APPEND_RETRY_DELAY2_MS, SD_APPEND_RETRY_DELAY3_MS);
  }
  CHECK(total == 1060 && total <= 2000);   // a tarefa de rede não fica presa mais que isso
  CHECK(SD_APPEND_RETRY_MAX == 4);

  const uint32_t on = sdremount::floorBytes(true, SD_REMOUNT_FRAG_FLOOR_ONLINE, SD_REMOUNT_FRAG_FLOOR_OFFLINE);
  const uint32_t off = sdremount::floorBytes(false, SD_REMOUNT_FRAG_FLOOR_ONLINE, SD_REMOUNT_FRAG_FLOOR_OFFLINE);
  CHECK(on == 32768 && off == 49152);
  const uint32_t D = SD_REMOUNT_FRAG_MIN_DROP;
  // números da caixa-preta (maior bloco com o MQTT de pé)
  CHECK(sdremount::fragmented(38900, 20468, D, on));    // 21/12 14:11Z
  CHECK(sdremount::fragmented(32756, 19444, D, on));    // 20/12 05:37Z -> mem_frag no dia seguinte
  CHECK(sdremount::fragmented(30708, 18420, D, on));    // 18/12 08:39Z -> 30 min fora da nuvem
  // remontagem que reaproveitou o buraco: nada a fazer
  CHECK(!sdremount::fragmented(38900, 38900, D, on));
  CHECK(!sdremount::fragmented(38900, 36852, D, on));   // caiu 2 KB: abaixo do mínimo
  CHECK(!sdremount::fragmented(20468, 38900, D, on));   // subiu (a remontagem devolveu o bloco)
  CHECK(!sdremount::fragmented(0, 20468, D, on));       // sem medida "antes" (cartão nunca montado neste boot)
  // sem MQTT (TLS liberado): 81.908 -> ~63 KB ainda cabe o handshake; 45.044 -> 26 KB não cabe
  CHECK(!sdremount::fragmented(81908, 63476, D, off));
  CHECK(sdremount::fragmented(45044, 26612, D, off));
  // cartão tirado com o MQTT fora e recolocado com o MQTT de pé
  CHECK(sdremount::fragmented(81908, 20468, D, on));
  // limites exatos
  CHECK(sdremount::fragmented(40000, 40000 - D, D, 40000));
  CHECK(!sdremount::fragmented(40000, 40000 - D + 1, D, 40000));
  CHECK(!sdremount::fragmented(60000, 40000, D, 40000));  // caiu muito, mas ficou no piso
  CHECK(sdremount::fragmented(60000, 39999, D, 40000));
  CHECK(!sdremount::fragmented(0xFFFFFFFFu, 0xFFFFFFFFu, D, on));
  // o reinício "sd_frag" só entra se for o 1º reinício controlado em 24 h
  uint32_t h[3] = {0, 0, 0};
  const uint32_t t0 = 1797800000u;
  CHECK(rbguard::allow(h, 3, t0, SD_FRAG_RB_MAX_PER_24H));
  rbguard::push(h, 3, t0);
  CHECK(!rbguard::allow(h, 3, t0 + 3600, SD_FRAG_RB_MAX_PER_24H));   // já houve um: sd_frag espera
  CHECK(rbguard::allow(h, 3, t0 + 3600, RB_GUARD_MAX_PER_24H));      // mem_frag e mqtt_stuck ainda têm vaga
  CHECK(rbguard::allow(h, 3, t0 + 86400 + 1, SD_FRAG_RB_MAX_PER_24H));
}

// ================= v5.29.0: limite de reinícios controlados (FW-06) =================
TEST(reinicio_controlado_no_maximo_3_em_24h) {
  uint32_t h[3] = {0, 0, 0};
  const uint32_t t0 = 1796659000u;
  CHECK(rbguard::allow(h, 3, t0, 3));
  rbguard::push(h, 3, t0);
  rbguard::push(h, 3, t0 + 1800);
  CHECK(rbguard::allow(h, 3, t0 + 3600, 3));
  rbguard::push(h, 3, t0 + 3600);
  CHECK(!rbguard::allow(h, 3, t0 + 7200, 3));          // 4o em menos de 24 h: não
  CHECK(rbguard::countRecent(h, 3, t0 + 7200) == 3);
  CHECK(rbguard::allow(h, 3, t0 + 86400 + 1, 3));       // o 1o saiu da janela
  CHECK(h[0] == t0 && h[2] == t0 + 3600);
}

TEST(reinicio_controlado_relogio_voltou_nao_libera) {
  uint32_t h[3] = {1796659000u, 1796660000u, 1796661000u};
  CHECK(!rbguard::allow(h, 3, 1000u, 3));               // RTC sem hora: horários "no futuro" contam
}

// ================= v5.30.0: espaço do cartão e histórico (SD-2/SD-5/SD-6) =================
extern uint32_t g_fakeEpoch;
static const uint32_t EP_0712 = 1796601600u;  // 2026-12-07T00:00:00Z
static int32_t dayOf(int y, int m, int d) { return sdspace::daysFromCivil(y, m, d); }
static std::string histFile(int y, int m, int d, size_t bytes = 100) {
  char yd[40], md[48], f[96];
  snprintf(yd, sizeof(yd), "/historico/%04d", y);
  snprintf(md, sizeof(md), "%s/%02d", yd, m);
  snprintf(f, sizeof(f), "%s/telemetria_%04d-%02d-%02d.csv", md, y, m, d);
  g_fs.nodes["/historico"].dir = true; g_fs.nodes[yd].dir = true; g_fs.nodes[md].dir = true;
  g_fs.nodes[f].data = std::string(bytes, 'h');
  return f;
}
static void hkRun(uint32_t epoch, bool allow = true) {
  g_fakeMillis += 7u * 3600u * 1000u;  // passa do período de 6 h e da medida de 10 min
  sdHousekeepingRun(epoch, allow);
}
static void hkResetCounters() { g_histDeleted = 0; g_histOldestDay = -1; }

TEST(sdspace_regras_puras) {
  int y, m, d;
  CHECK(sdspace::parseHistoryDayName("telemetria_2026-06-10.csv", y, m, d) && y == 2026 && m == 6 && d == 10);
  CHECK(sdspace::parseHistoryDayName("telemetria_2026-06-10_raiz2.csv", y, m, d) && d == 10);
  CHECK(!sdspace::parseHistoryDayName("telemetria_sem_data.csv", y, m, d));
  CHECK(!sdspace::parseHistoryDayName("telemetria_2106-02-06.csv", y, m, d));
  CHECK(!sdspace::parseHistoryDayName("telemetria_2026-06-10.csv.bak", y, m, d));
  CHECK(!sdspace::parseHistoryDayName("q_00000001.ndjson", y, m, d));
  CHECK(sdspace::parseYearDir("2026", y) && !sdspace::parseYearDir("sem_data", y) && !sdspace::parseYearDir("1999", y));
  CHECK(sdspace::parseMonthDir("12", m) && !sdspace::parseMonthDir("13", m) && !sdspace::parseMonthDir("1", m));
  // dia civil <-> epoch: o mesmo dia do civilFromEpoch, para 3 mil dias seguidos
  bool ok = true;
  for (uint32_t ep = 1577836800u; ep < 1577836800u + 3000u * 86400u; ep += 86400u) {
    sdlayout::civilFromEpoch(ep, y, m, d);
    if (sdspace::daysFromCivil(y, m, d) != static_cast<int32_t>(ep / 86400u)) ok = false;
  }
  CHECK(ok);
  const uint64_t MB = sdspace::MB;
  CHECK(sdspace::queueCapBytes(false, 999 * MB, 0, 8 * MB, 64 * MB, 16 * MB) == 16 * MB);  // sem medida: antigo
  CHECK(sdspace::queueCapBytes(true, 200 * MB, 1 * MB, 8 * MB, 64 * MB, 16 * MB) == 64 * MB);  // teto absoluto
  CHECK(sdspace::queueCapBytes(true, 20 * MB, 5 * MB, 8 * MB, 64 * MB, 16 * MB) == 17 * MB);   // fila + folga
  CHECK(sdspace::queueCapBytes(true, 4 * MB, 5 * MB, 8 * MB, 64 * MB, 16 * MB) == 5 * MB);     // sem folga
  int32_t t = dayOf(2026, 12, 7);
  CHECK(sdspace::historyDayShouldGo(t - 181, t, 180, false));
  CHECK(!sdspace::historyDayShouldGo(t - 180, t, 180, false));
  CHECK(sdspace::historyDayShouldGo(t - 1, t, 180, true));    // pouco espaço: mesmo recente
  CHECK(!sdspace::historyDayShouldGo(t, t, 180, true));       // nunca o dia de hoje
  CHECK(!sdspace::historyDayShouldGo(t - 400, -1, 180, true)); // nunca sem relógio
}

TEST(hist_apaga_por_idade_e_preserva_o_resto) {
  resetAll(); hkResetCounters();
  g_fs.totalBytes = 238ULL * sdspace::MB;
  std::string velho1 = histFile(2026, 5, 1), velho2 = histFile(2026, 6, 9);
  std::string limite = histFile(2026, 6, 10), novo = histFile(2026, 6, 11), hoje = histFile(2026, 12, 7);
  g_fs.nodes["/historico/sem_data"].dir = true;
  g_fs.nodes["/historico/sem_data/telemetria_sem_data.csv"].data = "x";
  g_fs.nodes["/historico/2026/06/notas.txt"].data = "do usuario";
  g_fs.nodes[segPath(0)].data = line(1) + "\n";
  hkRun(EP_0712 + 3600);
  CHECK(!g_fs.exists(velho1) && !g_fs.exists(velho2));
  CHECK(!g_fs.exists("/historico/2026/05"));  // mês vazio sai
  CHECK(g_fs.exists(limite) && g_fs.exists(novo) && g_fs.exists(hoje));
  CHECK(g_fs.exists("/historico/2026/06/notas.txt"));  // arquivo que não é do histórico: intocado
  CHECK(g_fs.exists("/historico/sem_data/telemetria_sem_data.csv"));
  CHECK(g_fs.exists(segPath(0)));  // a fila nunca é tocada
  CHECK(g_histDeleted.load() == 2);
  CHECK(g_histOldestDay.load() == dayOf(2026, 6, 10));
  CHECK(g_sdSpaceKnown.load() && g_sdFreeMb.load() > 200);
}

TEST(hist_sem_relogio_ou_com_valvula_aberta_nao_apaga) {
  resetAll(); hkResetCounters();
  g_fs.totalBytes = 238ULL * sdspace::MB;
  std::string velho = histFile(2025, 1, 1);
  hkRun(1000u);  // RTC sem hora
  CHECK(g_fs.exists(velho));
  hkRun(EP_0712, false);  // válvula aberta / OTA
  CHECK(g_fs.exists(velho));
  hkRun(EP_0712, true);
  CHECK(!g_fs.exists(velho));
}

TEST(hist_pouco_espaco_apaga_os_mais_antigos_ate_20pct_nunca_hoje) {
  resetAll(); hkResetCounters();
  g_fs.totalBytes = 1000000;
  g_fs.extraUsed = 700000;  // livre ~30% antes do histórico
  std::vector<std::string> dias;
  for (int d = 1; d <= 7; d++) dias.push_back(histFile(2026, 12, d, 30000));  // 210 KB, todos recentes
  // livre = 1000000 - 700000 - 210000 = 90000 (9%): abaixo de 20%
  hkRun(EP_0712 + 3600);
  CHECK(!g_fs.exists(dias[0]) && !g_fs.exists(dias[1]) && !g_fs.exists(dias[2]) && !g_fs.exists(dias[3]));
  CHECK(g_fs.exists(dias[4]) && g_fs.exists(dias[5]));  // parou ao voltar a 20% (210000 livres)
  CHECK(g_fs.exists(dias[6]));  // o dia de hoje fica sempre
  CHECK(g_histDeleted.load() == 4);
}

TEST(hist_limite_por_rodada_continua_depois) {
  resetAll(); hkResetCounters();
  g_fs.totalBytes = 238ULL * sdspace::MB;
  int n = 0;
  for (int m = 1; m <= 3; m++) for (int d = 1; d <= 28; d++) { histFile(2025, m, d); n++; }  // 84 dias velhos
  hkRun(EP_0712);
  CHECK(g_histDeleted.load() == SD_HK_MAX_DELETES_PER_PASS);
  // v5.30.1 (FW-LOG-2): rodada parcial já sabe o dia mais antigo que sobrou (o 41º)
  CHECK(g_histOldestDay.load() == dayOf(2025, 2, 13));
  for (int i = 0; i < 5; i++) hkRun(EP_0712);
  CHECK(g_histDeleted.load() == static_cast<uint32_t>(n));
  CHECK(g_histOldestDay.load() == -1);  // tudo apagado: não há histórico
  CHECK(!g_fs.exists("/historico/2025"));  // ano vazio sai
}

TEST(fila_cresce_com_o_espaco_livre_alem_de_16MB) {
  resetAll(); hkResetCounters();
  g_fs.totalBytes = 238ULL * sdspace::MB;
  g_fs.nodes[segPath(0)].data = std::string(QUEUE_MAX_BYTES - 10, 'x');
  g_queueBytesDirty = true;
  hkRun(EP_0712);  // mede o espaço
  std::string l = line(1);
  CHECK(sdAppendPendingLine(l.c_str(), l.size()));  // na 5.29 era recusada (16 MB fixos)
  CHECK(g_queueFullRejects.load() == 0);
}

TEST(fila_no_teto_recusa_e_pede_limpeza) {
  resetAll(); hkResetCounters();
  g_fs.totalBytes = 100ULL * sdspace::MB;
  g_fs.extraUsed = g_fs.totalBytes - QUEUE_FREE_RESERVE_BYTES - 3000;  // folga de 3000 B para a fila
  hkRun(EP_0712 + 3600);  // mede o espaço (não há histórico para apagar)
  int aceitas = 0;
  for (uint32_t s = 1; s <= 200; s++) {
    std::string l = line(s);
    if (sdAppendPendingLine(l.c_str(), l.size())) aceitas++; else break;
  }
  CHECK(aceitas > 5 && aceitas < 30);       // ~3000 B de folga / ~140 B por linha
  CHECK(g_queueFullRejects.load() == 1);   // bateu no teto: recusou (o chamador guarda na RAM)
  g_fakeMillis += 61000;                   // depois do intervalo mínimo entre rodadas urgentes
  CHECK(sdHousekeepingDue());              // e pediu a limpeza urgente
}

TEST(fila_cheia_sem_historico_nao_martela_o_cartao) {
  resetAll(); hkResetCounters();
  g_fs.totalBytes = 100ULL * sdspace::MB;
  g_fs.extraUsed = g_fs.totalBytes - QUEUE_FREE_RESERVE_BYTES + 1000;  // abaixo da reserva: fila sem folga
  hkRun(EP_0712 + 3600);
  std::string l = line(1);
  CHECK(!sdAppendPendingLine(l.c_str(), l.size()));
  // uma rodada urgente (nada para apagar)...
  g_fakeMillis += 61000;
  CHECK(sdHousekeepingDue());
  sdHousekeepingRun(EP_0712 + 3700, true);
  // ...e novas recusas logo depois NÃO disparam outra antes de 60 s
  for (int i = 0; i < 50; i++) CHECK(!sdAppendPendingLine(l.c_str(), l.size()));
  CHECK(!sdHousekeepingDue());
  g_fakeMillis += 16000;
  CHECK(!sdHousekeepingDue());  // rodada sem nada apagado: espera 60 s, não 15 s
  g_fakeMillis += 45000;
  CHECK(sdHousekeepingDue());
}

TEST(fila_no_teto_apaga_historico_e_volta_a_aceitar) {
  resetAll(); hkResetCounters();
  g_fs.totalBytes = 100ULL * sdspace::MB;
  std::string h1 = histFile(2026, 12, 1, 2000000), h2 = histFile(2026, 12, 2, 2000000);
  // livre = reserva + 3000: a fila quase não tem folga e o cartão está abaixo de 20% livre
  g_fs.extraUsed = g_fs.totalBytes - QUEUE_FREE_RESERVE_BYTES - 3000 - 4000000;
  g_fakeMillis += 7u * 3600u * 1000u;
  sdHousekeepingRun(1000u, true);  // só mede (relógio sem hora: não apaga)
  CHECK(g_fs.exists(h1) && g_fs.exists(h2));
  int aceitas = 0;
  for (uint32_t s = 1; s <= 100; s++) { std::string l = line(s); if (sdAppendPendingLine(l.c_str(), l.size())) aceitas++; else break; }
  CHECK(g_queueFullRejects.load() == 1 && aceitas < 100);
  hkRun(EP_0712 + 3600);  // limpeza urgente: a fila vale mais que o histórico
  CHECK(!g_fs.exists(h1));
  std::string l = line(500);
  CHECK(sdAppendPendingLine(l.c_str(), l.size()));
}

TEST(remontar_o_cartao_zera_a_medida) {
  resetAll(); hkResetCounters();
  g_fs.totalBytes = 238ULL * sdspace::MB;
  hkRun(EP_0712);
  CHECK(g_sdSpaceKnown.load());
  sdInit();
  CHECK(!g_sdSpaceKnown.load());
  g_fs.totalBytes = 0;  // medida falha: volta ao teto antigo de 16 MB
  hkRun(EP_0712);
  CHECK(!g_sdSpaceKnown.load());
}

// v5.32.2 (FW-SD-RAM-01 / FW-SD-HEALTH-01)
TEST(montagem_pede_o_limite_de_arquivos_abertos) {
  resetAll();
  g_fs.maxFiles = 99;
  CHECK(sdInit());
  CHECK(g_fs.maxFiles == SD_MAX_OPEN_FILES);
}

TEST(limite_de_arquivos_abertos_do_cartao_falso_funciona) {
  resetAll();
  g_fs.nodes["/a.txt"]; g_fs.nodes["/b.txt"]; g_fs.nodes["/c.txt"]; g_fs.nodes["/d.txt"];
  {
    File a = SD.open("/a.txt"), b = SD.open("/b.txt"), c = SD.open("/c.txt");
    File dir = SD.open("/");          // pasta não ocupa vaga
    CHECK(a && b && c && dir);
    File d = SD.open("/d.txt");       // 4o arquivo: recusado
    CHECK(!d);
    CHECK(g_fs.openRefused == 1 && g_fs.peakOpenFiles == SD_MAX_OPEN_FILES);
    a.close();
    File d2 = SD.open("/d.txt");      // vaga liberada pelo close
    CHECK(d2);
  }
  CHECK(g_fs.openFiles == 0);
  g_fs.openRefused = 0;               // recusa proposital: não entra na soma final
  g_fs.peakOpenFiles = 0;
}

TEST(tempo_desde_o_ultimo_erro_do_cartao) {
  resetAll();
  uint32_t antes = g_sdWriteErrors.load();
  sdMarkErrorAndTriggerReinit("teste");
  CHECK(g_sdWriteErrors.load() == antes + 1);
  CHECK(sdSecondsSinceLastError() <= 1);
  g_fakeMillis += 3600UL * 1000UL;
  CHECK(sdSecondsSinceLastError() >= 3600 && sdSecondsSinceLastError() <= 3601);
  sdMarkErrorAndTriggerReinit("teste2");   // erro novo: a contagem recomeça
  CHECK(sdSecondsSinceLastError() <= 1);
  g_sdOk = true;
}

// v5.33.0 (FW-SD-SKIP-01): 12/12, o cartão arrancado no meio da leitura de uma linha virou "linha
// corrompida descartada". Pedaço lido até o cartão falhar é erro de leitura (rodada para), nunca descarte.
TEST(cartao_morre_no_meio_da_linha_nao_descarta) {
  resetAll();
  putSeg(0, 1, 4);
  g_pendingSegRead = 0; g_pendingSegWrite = 0;
  sdReconcilePendingState("boot");
  const size_t umaLinha = line(1).size() + 1;
  g_fs.readBudget = static_cast<int>(umaLinha + 40);   // lê a 1a linha inteira e 40 B da 2a, depois falha
  pendingFlushTick(true);
  CHECK(g_sdCorruptLines.load() == 0);
  CHECK(g_published.size() == 1 && seqOf(g_published[0]) == 1);
  g_fs.readBudget = -1;                                // cartão voltou
  drainAll();
  CHECK(publishedExactly(1, 4));
  CHECK(g_sdCorruptLines.load() == 0);
}

TEST(linha_estragada_so_na_primeira_leitura_e_enviada) {
  resetAll();
  putSeg(0, 1, 3);
  g_pendingSegRead = 0; g_pendingSegWrite = 0;
  sdReconcilePendingState("boot");
  g_fs.garbleBytes = 5;   // a 1a leitura da linha 1 sai com lixo no começo; a releitura vem certa
  drainAll();
  CHECK(publishedExactly(1, 3));
  CHECK(g_sdCorruptLines.load() == 0);
}

TEST(linha_estragada_de_verdade_ainda_e_descartada) {
  resetAll();
  std::string d = line(1) + "\n" + std::string("##lixo-gravado-no-cartao##") + "\n" + line(3) + "\n";
  g_fs.nodes[segPath(0)].data = d;
  g_pendingSegRead = 0; g_pendingSegWrite = 0;
  sdReconcilePendingState("boot");
  drainAll();
  CHECK(publishedExactly(1, 1) || (g_published.size() == 2 && seqOf(g_published[0]) == 1 && seqOf(g_published[1]) == 3));
  CHECK(g_sdCorruptLines.load() == 1);   // igual nas duas leituras = estragada de verdade
}

int main() {
  for (auto& t : tests()) {
    int before = g_fail;
    t.f();
    printf("%s %s\n", g_fail == before ? "OK   " : "FALHA", t.n);
  }
  // v5.32.2 (FW-SD-RAM-01): nenhum caminho da fila, do histórico ou da migração pode precisar de mais
  // arquivos abertos do que a montagem reserva.
  resetAll();
  printf("pico de arquivos abertos ao mesmo tempo: %d (limite SD_MAX_OPEN_FILES=%d), aberturas recusadas: %d\n",
         g_peakOpenFiles, static_cast<int>(SD_MAX_OPEN_FILES), g_openRefused);
  CHECK(g_openRefused == 0);
  CHECK(g_peakOpenFiles >= 1 && g_peakOpenFiles <= static_cast<int>(SD_MAX_OPEN_FILES));
  printf("\n%d verificacoes OK, %d falha(s), %zu testes\n", g_ok, g_fail, tests().size());
  return g_fail == 0 ? 0 : 1;
}
