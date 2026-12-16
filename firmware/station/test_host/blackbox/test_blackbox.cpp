// =====================================================================================
// v5.34.0 (FW-BLACKBOX-01/02, FW-LOG-RBINTENT-01): testes no PC da caixa-preta de verdade
// (src/services/blackbox.cpp) contra o FAT em memória dos testes do cartão (sd_wal/mocks/SD.h).
// Uso: bash firmware/test_host/blackbox/rodar_testes.sh
// O "logger" daqui imita o de verdade: só ERR, WRN e MRK chegam à caixa-preta, com a hora UTC
// do relógio falso.
// =====================================================================================
#include <Arduino.h>
#include <SD.h>
#include <atomic>
#include <cstdarg>
#include <string>
#include <vector>
#include "config/app_config.h"
#include "core/bb_policy.h"
#include "core/log_format.h"
#include "services/blackbox.h"
#include "services/logger.h"

// ------------------------------------------------------------------ ambiente falso
MockFs g_fs;
SDFS SD;
int g_critDepth = 0;
uint32_t g_fakeMs = 1000;
uint32_t millis() { return g_fakeMs; }
int64_t esp_timer_get_time() { return static_cast<int64_t>(g_fakeMs) * 1000LL; }
int g_semBusy = 0;
bool mockSemTake(SemaphoreHandle_t, uint32_t) {
  if (g_semBusy > 0) { g_semBusy--; return false; }
  return true;
}
static int s_dummy;
SemaphoreHandle_t sdMutex = &s_dummy;
volatile bool g_sdOk = true;
char g_bootId[17] = "AAAAAA1111111111";
uint32_t g_bootCount = 10;
size_t g_fakeHeap = 40000;
size_t heap_caps_get_free_size(unsigned) { return g_fakeHeap; }

bool g_clockValid = true;
uint64_t g_utcBaseMs = 1797195935000ULL;  // 2026-12-13T21:05:35.000Z quando g_fakeMs = 0
bool logClockUtcMs(uint64_t& out) {
  if (!g_clockValid) { out = 0; return false; }
  out = g_utcBaseMs + g_fakeMs;
  return true;
}
void logClockSetUtcMs(uint64_t) {}

static std::vector<std::string> g_serial;
void logPrintFormatted(const char* level, const char* fmt, ...) {
  char msg[384];
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(msg, sizeof(msg), fmt, ap);
  va_end(ap);
  g_serial.push_back(std::string(level) + " " + msg);
  const logfmt::Level l = logfmt::levelFromTag(level);
  if (!logfmt::goesToBlackbox(l)) return;
  uint64_t utcMs = 0;
  const bool ok = logClockUtcMs(utcMs);
  char utc[32];
  logfmt::formatUtcMs(utc, sizeof(utc), ok, utcMs);
  bbFeed(utc, g_fakeMs, level, "net", msg, strlen(msg));
}

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

static std::string file(const char* p) { return g_fs.nodes.count(p) ? g_fs.nodes[p].data : std::string(); }
static bool has(const char* p) { return g_fs.nodes.count(p) > 0; }
static int countSub(const std::string& s, const std::string& sub) {
  int n = 0;
  for (size_t i = s.find(sub); i != std::string::npos; i = s.find(sub, i + 1)) n++;
  return n;
}
static void tick(uint32_t advanceMs = BB_FLUSH_EVERY_MS, bool canWrite = true, bool canDelete = true) {
  g_fakeMs += advanceMs;
  bbFlushTick(canWrite, canDelete);
}
static void freshCard() {
  g_fs = MockFs();
  g_fs.nodes["/"].dir = true;  // raiz
  g_fs.nodes.erase("/");
  g_sdOk = true;
}
static void bootPowerOn() {
  bbBootInit(true);
}

// ------------------------------------------------------------------ cenários
static void testGravaSoAvisosErrosEMarcos() {
  freshCard();
  g_clockValid = true;
  g_fakeMs = 1000;
  bootPowerOn();
  LOGW("[NET] Wi-Fi caiu: motivo=201 (NO_AP_FOUND)");
  LOGI("[SENSORS] isto é INF e não vai para o cartão");
  LOGE("[SD] erro de teste");
  LOGM("[VALVULA] ON por 30s (cmd=app-1-2)");
  tick(100);  // antes dos 5 s: ainda não grava
  CHECK(!has("/bb/20261213.txt"));
  tick();
  std::string f = file("/bb/20261213.txt");
  CHECK(countSub(f, "\n") == 3);
  CHECK(f.find("[WRN][net ] [NET] Wi-Fi caiu: motivo=201") != std::string::npos);
  CHECK(f.find("[ERR][net ] [SD] erro de teste") != std::string::npos);
  CHECK(f.find("[MRK][net ] [VALVULA] ON por 30s") != std::string::npos);
  CHECK(f.find("isto é INF") == std::string::npos);
  CHECK(f.compare(0, 31, "2026-12-13T21:05:36.000Z AAAAAA") == 0);  // hora UTC + boot_id de 6
  CHECK(g_critDepth == 0);
  CHECK(bbDroppedLines() == 0 && bbCapLines() == 0 && bbWriteErrors() == 0);
}

static void testArquivoPorDiaESemHora() {
  freshCard();
  g_clockValid = true;
  g_fakeMs = 1000;
  bootPowerOn();
  LOGW("dia 13");
  g_utcBaseMs += 86400000ULL;  // o relógio passa para o dia 14
  LOGW("dia 14 a");
  LOGW("dia 14 b");
  g_clockValid = false;
  LOGW("sem hora");
  g_clockValid = true;
  for (int i = 0; i < 4; i++) tick();
  CHECK(countSub(file("/bb/20261213.txt"), "\n") == 1);
  CHECK(countSub(file("/bb/20261214.txt"), "\n") == 2);
  CHECK(file("/bb/sem_hora.txt").find("----------T--:--:--.---Z AAAAAA") == 0);
  g_utcBaseMs -= 86400000ULL;
}

static void testCartaoForaPerdeAsMaisAntigasEConta() {
  freshCard();
  g_clockValid = true;
  g_fakeMs = 1000;
  bootPowerOn();
  g_sdOk = false;
  for (int i = 0; i < 60; i++) LOGW("[NET][SUPERVISOR] linha %02d de uma queda longa com o cartão fora ........", i);
  tick();
  CHECK(!has("/bb/20261213.txt"));
  const uint32_t lost = bbDroppedLines();
  CHECK(lost > 0 && lost < 60);
  g_sdOk = true;
  for (int i = 0; i < 4; i++) tick();
  std::string f = file("/bb/20261213.txt");
  CHECK(f.find("linha(s) perdida(s) antes daqui") != std::string::npos);
  CHECK(f.find("linha 59") != std::string::npos);   // a mais nova ficou
  CHECK(f.find("linha 00 ") == std::string::npos);  // a mais antiga saiu
  CHECK(countSub(f, "[WRN]") + static_cast<int>(lost) == 60);
}

static void testTravamentoLinhasVaoNoBootSeguinte() {
  freshCard();
  g_clockValid = true;
  g_fakeMs = 1000;
  bootPowerOn();
  LOGW("antes do travamento 1");
  LOGE("antes do travamento 2: Guru Meditation daqui a pouco");
  // pânico: nada foi gravado; a RAM some, a memória RTC (o anel) fica
  g_fakeMs = 500;
  snprintf(g_bootId, sizeof(g_bootId), "BBBBBB2222222222");
  bbBootInit(false);
  bbLogBootSummary("panic");
  CHECK(!g_serial.empty() && g_serial.back().find("reset=panic intencao=nenhuma (travamento)") != std::string::npos);
  CHECK(g_serial.back().find("memoria RTC ok, 2 linha(s) do boot anterior a gravar") != std::string::npos);
  for (int i = 0; i < 3; i++) tick();
  std::string f = file("/bb/20261213.txt");
  CHECK(f.find("AAAAAA [") != std::string::npos && f.find("antes do travamento 2") != std::string::npos);
  CHECK(f.find("BBBBBB [") != std::string::npos);  // o marco do boot novo, no mesmo dia
  CHECK(f.find("antes do travamento 1") < f.find("BBBBBB ["));  // ordem preservada
  snprintf(g_bootId, sizeof(g_bootId), "AAAAAA1111111111");
}

static void testIntencaoDeReinicio() {
  freshCard();
  g_fakeMs = 3600000;
  g_bootCount = 41;
  bootPowerOn();
  restartIntentRecord("ota_clean_boot");
  CHECK(g_serial.back().find("[REBOOT] Reinício por software: intencao=ota_clean_boot | este boot durou 1h00m") !=
        std::string::npos);
  // boot seguinte (reset por software)
  g_bootCount = 42;
  bbBootInit(false);
  bbLogBootSummary("sw_reset");
  const std::string& l = g_serial.back();
  CHECK(l.find("reset=sw_reset intencao=ota_clean_boot | boot anterior AAAAAA (n 41) durou 1h00m") != std::string::npos);
  char why[24] = "";
  bbFillRbWhy(why, sizeof(why), "sw_reset", 42);
  CHECK(std::string(why) == "ota_clean_boot");
  char keep[24] = "mem_frag";  // a NVS já disse o motivo deste boot: não troca
  bbFillRbWhy(keep, sizeof(keep), "sw_reset", 42);
  CHECK(std::string(keep) == "mem_frag");
  // a intenção vale uma vez só
  bbBootInit(false);
  bbLogBootSummary("sw_reset");
  CHECK(g_serial.back().find("intencao=desconhecida (sw_reset sem registro)") != std::string::npos);
  // energia ligada: zera tudo, mesmo com intenção gravada
  restartIntentRecord("mem_frag");
  bbBootInit(true);
  bbLogBootSummary("poweron");
  CHECK(g_serial.back().find("intencao=nenhuma (energia ligada ou botao EN)") != std::string::npos);
  CHECK(g_serial.back().find("memoria RTC zerada, 0 linha(s)") != std::string::npos);
}

static void testLimpezaPorIdadeETetoTotal() {
  freshCard();
  g_fs.nodes["/bb"].dir = true;
  for (int d = 1; d <= 13; d++) {
    char p[32];
    snprintf(p, sizeof(p), "/bb/202612%02d.txt", d);
    g_fs.nodes[p].data = std::string(100, 'x');
  }
  g_fs.nodes["/bb/leia.md"].data = "nao e da caixa-preta";
  g_clockValid = true;
  g_fakeMs = 1000;
  bootPowerOn();  // 1a volta do boot confere a pasta (hoje = 13/12)
  tick(10);
  CHECK(!has("/bb/20261205.txt"));  // 8 dias: sai
  CHECK(has("/bb/20261206.txt"));   // 7 dias: fica
  CHECK(has("/bb/20261213.txt"));
  CHECK(has("/bb/leia.md"));
  // com a válvula aberta (canDelete=false) não apaga nada
  freshCard();
  g_fs.nodes["/bb"].dir = true;
  g_fs.nodes["/bb/20261201.txt"].data = "velho";
  bootPowerOn();
  tick(10, true, false);
  CHECK(has("/bb/20261201.txt"));

  // teto total de 8 MB: sai o mais antigo, nunca o de hoje
  freshCard();
  g_fs.nodes["/bb"].dir = true;
  for (int d = 9; d <= 13; d++) {
    char p[32];
    snprintf(p, sizeof(p), "/bb/202612%02d.txt", d);
    g_fs.nodes[p].data = std::string(2u * 1024u * 1024u, 'y');  // 5 x 2 MB = 10 MB
  }
  bootPowerOn();
  g_fakeMs += BB_HK_EVERY_MS;
  tick(10);
  CHECK(!has("/bb/20261209.txt"));
  CHECK(has("/bb/20261210.txt") && has("/bb/20261213.txt"));
}

static void testTetoDoDia() {
  freshCard();
  g_fs.nodes["/bb"].dir = true;
  g_fs.nodes["/bb/20261213.txt"].data = std::string(BB_DAY_CAP_BYTES - 100, 'z');
  g_clockValid = true;
  g_fakeMs = 1000;
  bootPowerOn();
  for (int i = 0; i < 5; i++) LOGW("[X] linha do dia cheio numero %d ......................................", i);
  for (int i = 0; i < 3; i++) tick();
  std::string f = file("/bb/20261213.txt");
  CHECK(countSub(f, "teto de 1 MB deste dia atingido") == 1);
  CHECK(bbCapLines() >= 4);
  CHECK(f.find("linha do dia cheio numero 4") == std::string::npos);
  // o dia seguinte grava de novo
  g_utcBaseMs += 86400000ULL;
  LOGW("[X] dia novo");
  tick();
  CHECK(file("/bb/20261214.txt").find("[X] dia novo") != std::string::npos);
  g_utcBaseMs -= 86400000ULL;
}

static void testSemHoraRecomeca() {
  freshCard();
  g_fs.nodes["/bb"].dir = true;
  g_fs.nodes["/bb/sem_hora.txt"].data = std::string(BB_NODATE_CAP_BYTES - 10, 'q');
  g_clockValid = false;
  g_fakeMs = 1000;
  bootPowerOn();
  LOGW("linha sem hora que passa do teto");
  tick();
  std::string f = file("/bb/sem_hora.txt");
  CHECK(f.size() < 200 && f.find("linha sem hora que passa do teto") != std::string::npos);
  g_clockValid = true;
}

static void testFalhasNaoPerdem() {
  freshCard();
  g_clockValid = true;
  g_fakeMs = 1000;
  bootPowerOn();
  LOGW("primeira");
  tick();  // cria a pasta e o arquivo
  LOGW("segunda: o cartao falha agora");
  g_fs.failOpen.insert("/bb/20261213.txt");
  tick();
  CHECK(bbWriteErrors() == 1);
  g_fs.failOpen.clear();
  tick();  // ainda no intervalo de espera (1 min)
  CHECK(file("/bb/20261213.txt").find("segunda") == std::string::npos);
  tick(BB_WRITE_FAIL_BACKOFF_MS);
  CHECK(file("/bb/20261213.txt").find("segunda") != std::string::npos);
  // RAM baixa: não grava
  LOGW("terceira com RAM baixa");
  g_fakeHeap = 1000;
  tick();
  CHECK(file("/bb/20261213.txt").find("terceira") == std::string::npos);
  g_fakeHeap = 40000;
  tick();
  CHECK(file("/bb/20261213.txt").find("terceira") != std::string::npos);
  // cartão ocupado: tenta na próxima volta
  LOGW("quarta com o cartao ocupado");
  g_semBusy = 1;
  tick();
  CHECK(file("/bb/20261213.txt").find("quarta") == std::string::npos);
  tick(10);
  CHECK(file("/bb/20261213.txt").find("quarta") != std::string::npos);
  // OTA em andamento: não grava
  LOGW("quinta durante o OTA");
  tick(BB_FLUSH_EVERY_MS, false, false);
  CHECK(file("/bb/20261213.txt").find("quinta") == std::string::npos);
  tick();
  CHECK(file("/bb/20261213.txt").find("quinta") != std::string::npos);
  CHECK(g_critDepth == 0);
}

static void testEnergiaZeraOAnel() {
  // energia ligada zera o anel; o boot seguinte (por software) acha o anel válido e vazio.
  // (Lixo com CRC errado é testado direto no anel: test_host/log_format_host_test.cpp.)
  freshCard();
  g_fakeMs = 1000;
  bootPowerOn();
  LOGW("linha que some com a energia");
  bbBootInit(true);
  bbBootInit(false);
  bbLogBootSummary("sw_reset");
  CHECK(g_serial.back().find("memoria RTC ok, 0 linha(s)") != std::string::npos);
}

int main() {
  testGravaSoAvisosErrosEMarcos();
  testArquivoPorDiaESemHora();
  testCartaoForaPerdeAsMaisAntigasEConta();
  testTravamentoLinhasVaoNoBootSeguinte();
  testIntencaoDeReinicio();
  testLimpezaPorIdadeETetoTotal();
  testTetoDoDia();
  testSemHoraRecomeca();
  testFalhasNaoPerdem();
  testEnergiaZeraOAnel();
  std::printf("caixa-preta: %d verificacoes OK, %d falha(s)\n", g_pass, g_fail);
  return g_fail == 0 ? 0 : 1;
}
