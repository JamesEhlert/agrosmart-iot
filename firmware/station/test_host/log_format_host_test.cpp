// =====================================================================================
// v5.34.0 (FW-LOG-FMT-01, LVL-01, MASK-01, RBINTENT-01, NET-01, FW-BLACKBOX-01/02): testes nativos
// (PC) das regras puras do log e da caixa-preta.
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/log_format_host_test.cpp -o t && ./t
// As linhas de exemplo vêm dos logs reais da bancada (12-13/12), com valores trocados por falsos.
// =====================================================================================
#include "core/bb_policy.h"
#include "core/bb_ring.h"
#include "core/log_format.h"
#include "core/log_mask.h"
#include "core/restart_intent.h"
#include "core/wifi_reason.h"
#include <cstdio>
#include <cstring>
#include <string>

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

static std::string masked(const char* in, size_t cap = 384) {
  char b[512];
  snprintf(b, sizeof(b), "%s", in);
  logmask::maskInPlace(b, cap);
  return b;
}

// ---------------------------------------------------------------- formato (FMT-01)
static void testUtc() {
  char b[32];
  // 2026-12-13T21:05:35.493Z = 1797195935 s
  logfmt::formatUtcMs(b, sizeof(b), true, 1797195935493ULL);
  CHECK(std::string(b) == "2026-12-13T21:05:35.493Z");
  CHECK(std::strlen(b) == logfmt::UTC_LEN);
  logfmt::formatUtcMs(b, sizeof(b), false, 1797195935493ULL);
  CHECK(std::string(b) == "----------T--:--:--.---Z");
  logfmt::formatUtcMs(b, sizeof(b), true, 1000ULL);  // 1970: relógio sem hora = marcador
  CHECK(std::string(b) == logfmt::UTC_UNKNOWN);
  logfmt::formatUtcMs(b, sizeof(b), true, 1709164800000ULL);  // 2024-02-29 (bissexto)
  CHECK(std::string(b) == "2024-02-29T00:00:00.000Z");
  logfmt::formatUtcMs(b, sizeof(b), true, 2145916799999ULL);  // último ms aceito
  CHECK(std::string(b) == "2037-12-31T23:59:59.999Z");
  logfmt::formatUtcMs(b, 10, true, 1797195935493ULL);          // buffer curto: corta sem estourar
  CHECK(std::strlen(b) == 9);
}

static void testPrefixos() {
  char t[5];
  logfmt::shortTaskName("loopTask", t); CHECK(std::string(t) == "main");
  logfmt::shortTaskName("Net", t);      CHECK(std::string(t) == "net");
  logfmt::shortTaskName("ValveRT", t);  CHECK(std::string(t) == "valv");
  logfmt::shortTaskName("Buttons", t);  CHECK(std::string(t) == "btn");
  logfmt::shortTaskName("Algo", t);     CHECK(std::string(t) == "algo");
  logfmt::shortTaskName(nullptr, t);    CHECK(std::string(t) == "?");
  char p[96];
  logfmt::formatSerialPrefix(p, sizeof(p), "2026-12-13T21:05:35.493Z", 29379, "WRN", "net");
  CHECK(std::string(p) == "2026-12-13T21:05:35.493Z [     29379][WRN][net ] ");
  logfmt::formatBlackboxPrefix(p, sizeof(p), "2026-12-13T21:05:35.493Z", "19191D1EEB8FAB3D", 29379, "MRK", "ota");
  CHECK(std::string(p) == "2026-12-13T21:05:35.493Z 19191D [     29379][MRK][ota ] ");
  logfmt::formatBlackboxPrefix(p, sizeof(p), logfmt::UTC_UNKNOWN, "", 5, "ERR", "main");
  CHECK(std::string(p) == "----------T--:--:--.---Z ------ [         5][ERR][main] ");
  char d[16];
  logfmt::formatDuration(d, sizeof(d), 45);     CHECK(std::string(d) == "45s");
  logfmt::formatDuration(d, sizeof(d), 278);    CHECK(std::string(d) == "4m38s");
  logfmt::formatDuration(d, sizeof(d), 11520);  CHECK(std::string(d) == "3h12m");
  logfmt::formatDuration(d, sizeof(d), 183600); CHECK(std::string(d) == "2d03h");
}

// ---------------------------------------------------------------- níveis (LVL-01)
static void testNiveis() {
  using namespace logfmt;
  CHECK(levelFromTag("ERR") == L_ERR && levelFromTag("WRN") == L_WRN && levelFromTag("MRK") == L_MRK);
  CHECK(levelFromTag("INF") == L_INF && levelFromTag("DBG") == L_DBG && levelFromTag(nullptr) == L_INF);
  // jardim (2): sem DBG
  CHECK(printsOnSerial(L_ERR, 2) && printsOnSerial(L_WRN, 2) && printsOnSerial(L_INF, 2) && printsOnSerial(L_MRK, 2));
  CHECK(!printsOnSerial(L_DBG, 2));
  // bancada (3): tudo
  CHECK(printsOnSerial(L_DBG, 3));
  // 1: só ERR e WRN (antes INF e WRN andavam juntos)
  CHECK(printsOnSerial(L_WRN, 1) && !printsOnSerial(L_INF, 1) && !printsOnSerial(L_MRK, 1));
  // 0: só ERR
  CHECK(printsOnSerial(L_ERR, 0) && !printsOnSerial(L_WRN, 0));
  // caixa-preta: ERR, WRN e MRK sempre
  CHECK(goesToBlackbox(L_ERR) && goesToBlackbox(L_WRN) && goesToBlackbox(L_MRK));
  CHECK(!goesToBlackbox(L_INF) && !goesToBlackbox(L_DBG));
}

// ---------------------------------------------------------------- máscara (MASK-01)
static void testMascara() {
  // IP local (log de 13/12 21:05:10Z, valor trocado). Só endereços de documentação (RFC 5737:
  // faixas TEST-NET-1/2/3, nunca roteadas), aceitos no ignore-findings.txt do exportador.
  CHECK(masked("[OTA][NET-RECOVERY] Wi-Fi restabelecido em 812 ms! IP=192.0.2.57 RSSI=-71 dBm") ==
        "[OTA][NET-RECOVERY] Wi-Fi restabelecido em 812 ms! IP=<mascarado> RSSI=-71 dBm");
  CHECK(masked("[NET] IP local=198.51.100.2") == "[NET] IP local=<mascarado>");
  // URL assinada (falsa) inteira some
  CHECK(masked("[OTA] url=https://bucket-falso.s3.us-east-2.amazonaws.com/fw/x.bin?X-Amz-Signature=abc123 fim") ==
        "[OTA] url=<mascarado> fim");
  CHECK(masked("pedaço X-Amz-Credential=AKIAFALSO/20261213 resto") == "pedaço <mascarado> resto");
  // endpoint do IoT (falso)
  CHECK(masked("[AWS] host=abcdef123-ats.iot.us-east-2.amazonaws.com porta 8883") ==
        "[AWS] host=<mascarado> porta 8883");
  CHECK(masked("http://exemplo/x") == "<mascarado>");
  // base64 longo (pedaço de certificado falso)
  CHECK(masked("cert MIIDWTCCAkGgAwIBAgIUZm9vYmFyZm9vYmFyZm9vYmFyZm9vYmFyMA0GCSqGSIb3DQEBCwUAME0xSzBJBg fim") ==
        "cert <mascarado> fim");
  // Fica como está: versões, hash curto, hex longo (event_id), command_id, tópicos, RSSI, horários
  const char* keep[] = {
    "[CORE] Arduino ESP32 2.0.17 | ESP-IDF v4.4.7 | Mbed TLS 2.28.7",
    "[OTA][CMD] cmd=ota-1797195903181-185084 version=5.33.2 sha256=0123456789ab sig_len=72",
    "[ACK][RECEIPT] cmd=app-1797058021230-774110 event=2ffc8989aa11bb22cc33dd44ee55ff6600112233445566778899aabbccdd0011 ok",
    "[AWS] MQTT conectado e inscrito em agrosmart/v5/ESP32-AgroSmart-Station-V5/command e .../ack_receipt",
    "[NET] Wi-Fi conectado! RSSI=-86 dBm canal=6 | fora por 4m38s",
    "[BOOT][DIAG] boot_id=19191D1EEB8FAB3D | boot_count=812 | reset_reason=sw_reset",
    "1.2.3 e 203.0.113.4.5 e 999.1.1.1 e 10.0.0",  // não são IPv4 válidos
  };
  for (const char* k : keep) CHECK(masked(k) == k);
  // várias no mesmo texto
  CHECK(masked("a 192.0.2.1 b 192.0.2.2 c") == "a <mascarado> b <mascarado> c");
  char b[64];
  snprintf(b, sizeof(b), "x 192.0.2.1 y");
  CHECK(logmask::maskInPlace(b, sizeof(b)) == 1);
  // buffer quase cheio: a máscara (maior que o IP) corta o fim sem estourar
  char small[16];
  snprintf(small, sizeof(small), "ip 192.0.2.4 fi");
  logmask::maskInPlace(small, sizeof(small));
  CHECK(std::strlen(small) <= 15 && std::strncmp(small, "ip <mascarado>", 14) == 0);
  char tiny[10];
  snprintf(tiny, sizeof(tiny), "192.0.2.9");
  logmask::maskInPlace(tiny, sizeof(tiny));
  CHECK(std::strlen(tiny) == 9 && std::strncmp(tiny, "<mascarad", 9) == 0);
}

// ---------------------------------------------------------------- motivo do Wi-Fi (NET-01)
static void testWifiReason() {
  CHECK(std::string(wifireason::name(201)) == "NO_AP_FOUND");
  CHECK(std::string(wifireason::name(200)) == "BEACON_TIMEOUT");
  CHECK(std::string(wifireason::name(15)) == "4WAY_HANDSHAKE_TIMEOUT");
  CHECK(std::string(wifireason::name(0)) == "SEM_EVENTO");
  CHECK(std::string(wifireason::name(999)) == "OUTRO");
  CHECK(std::string(wifireason::hint(200)) == "sinal fraco/perdido");
  CHECK(std::string(wifireason::hint(201)) == "roteador sumiu (desligado ou longe)");
}

// ---------------------------------------------------------------- intenção (RBINTENT-01)
static void testIntencao() {
  using namespace rbintent;
  Intent in;
  std::memset(&in, 0xA5, sizeof(in));  // "lixo" da RTC depois de ligar a energia
  CHECK(!valid(in));
  make(in, "ota_clean_boot", 105000, 1797195905, 811, "19191D1EEB8FAB3D");
  CHECK(valid(in));
  char b[96];
  describe(b, sizeof(b), "sw_reset", &in);
  CHECK(std::string(b) == "ota_clean_boot");
  describe(b, sizeof(b), "panic", &in);
  CHECK(std::string(b) == "ota_clean_boot (mas travou antes: panic)");
  describe(b, sizeof(b), "sw_reset", nullptr);
  CHECK(std::string(b) == "desconhecida (sw_reset sem registro)");
  describe(b, sizeof(b), "task_wdt", nullptr);
  CHECK(std::string(b) == "nenhuma (travamento)");
  describe(b, sizeof(b), "poweron", &in);
  CHECK(std::string(b) == "nenhuma (energia ligada ou botao EN)");  // v5.34.1 (FW-LOG-ENRESET-01)
  describe(b, sizeof(b), "brownout", nullptr);
  CHECK(std::string(b) == "nenhuma (queda de tensao)");
  // rb_why do boot seguinte: só reinício pedido e o boot imediatamente seguinte
  CHECK(feedsRbWhy("sw_reset", in, 812));
  CHECK(!feedsRbWhy("sw_reset", in, 813));
  CHECK(!feedsRbWhy("panic", in, 812));
  // 1 bit trocado = inválido (CRC)
  in.why[0] ^= 1;
  CHECK(!valid(in));
  in.why[0] ^= 1;
  CHECK(valid(in));
  clear(in);
  CHECK(!valid(in));
  // motivo longo é cortado com '\0'
  make(in, "ota_rollback_crash_after_ota_muito_comprido_demais", 1, 0, 1, "X");
  CHECK(valid(in) && std::strlen(in.why) == sizeof(in.why) - 1);
}

// ---------------------------------------------------------------- anel (BLACKBOX-01/02)
static bbring::Ring g_ring;

static std::string pending(const bbring::Ring& r) {
  std::string s;
  for (uint32_t p = r.tail; p != r.head; p++) s += static_cast<char>(bbring::at(r, p));
  return s;
}

static void testAnel() {
  using namespace bbring;
  std::memset(&g_ring, 0x5A, sizeof(g_ring));
  CHECK(!valid(g_ring));  // lixo da RTC
  reset(g_ring);
  CHECK(valid(g_ring) && used(g_ring) == 0);
  push(g_ring, "abc ", 4, "linha1", 6);
  push(g_ring, "x", 1, "com\nquebra", 10);  // quebra dentro da mensagem vira espaço
  CHECK(pending(g_ring) == "abc linha1\nxcom quebra\n");
  CHECK(countLines(g_ring) == 2);
  char out[64];
  uint32_t lines = 0;
  uint32_t n = peekLines(g_ring, out, sizeof(out), lines);
  CHECK(n == 23 && lines == 2);
  n = peekLines(g_ring, out, 15, lines);  // só cabe a 1a linha inteira
  CHECK(n == 11 && lines == 1);
  consumeUpTo(g_ring, g_ring.tail + n);
  CHECK(pending(g_ring) == "xcom quebra\n");
  CHECK(valid(g_ring));

  // cheio: sai a mais antiga, conta em dropped, e o anel continua só com linhas inteiras
  reset(g_ring);
  char msg[100];
  uint32_t drops = 0;
  for (int i = 0; i < 100; i++) {
    int k = snprintf(msg, sizeof(msg), "linha %03d ......................................", i);
    drops += push(g_ring, msg, static_cast<uint32_t>(k), nullptr, 0);
  }
  CHECK(used(g_ring) <= CAP);
  CHECK(drops == g_ring.dropped && drops > 0);
  CHECK(countLines(g_ring) + drops == 100);
  std::string pend = pending(g_ring);
  CHECK(pend.find("linha 099") != std::string::npos);  // a mais nova sempre fica
  CHECK(pend.compare(0, 6, "linha ") == 0);             // começa no início de uma linha
  CHECK(pend.back() == '\n');

  // dá a volta nos contadores de 32 bits sem errar a conta
  reset(g_ring);
  g_ring.head = g_ring.tail = 0xFFFFFF00U;
  seal(g_ring);
  for (int i = 0; i < 20; i++) push(g_ring, "0123456789012345678901234567890", 31, nullptr, 0);
  CHECK(valid(g_ring) && countLines(g_ring) == 20 && used(g_ring) == 20U * 32U);

  // linha gigante é cortada em MAX_LINE
  reset(g_ring);
  std::string big(2000, 'Z');
  push(g_ring, big.c_str(), static_cast<uint32_t>(big.size()), "fim", 3);
  CHECK(used(g_ring) == MAX_LINE && countLines(g_ring) == 1);

  // consumir com o tail já empurrado por quem escreve (anel cheio entre o peek e o consumo)
  reset(g_ring);
  push(g_ring, "aaaa", 4, nullptr, 0);
  uint32_t t0 = g_ring.tail;
  for (int i = 0; i < 80; i++) push(g_ring, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", 72, nullptr, 0);
  uint32_t tailNow = g_ring.tail;
  consumeUpTo(g_ring, t0 + 5);  // ficou para trás: não mexe
  CHECK(g_ring.tail == tailNow && valid(g_ring));

  // CRC: mexer no cabeçalho sem selar = inválido (como lixo depois de queda de energia)
  g_ring.head += 3;
  CHECK(!valid(g_ring));
}

// ---------------------------------------------------------------- arquivos (BLACKBOX-01)
static void testPolitica() {
  using namespace bbpolicy;
  char p[32];
  int32_t day = 0;
  CHECK(fileForLine("2026-12-13T21:05:35.493Z 19191D [...] x\n", 40, p, sizeof(p), &day));
  CHECK(std::string(p) == "/bb/20261213.txt" && day == daysFromCivil(2026, 12, 13));
  CHECK(!fileForLine("----------T--:--:--.---Z ------ [...]", 36, p, sizeof(p), &day));
  CHECK(std::string(p) == "/bb/sem_hora.txt" && day == -1);
  CHECK(!fileForLine("2106-02-07T06:28:15.000Z", 24, p, sizeof(p)));  // ano impossível
  int32_t d2 = 0;
  CHECK(parseDayFile("20261213.txt", d2) && d2 == daysFromCivil(2026, 12, 13));
  CHECK(!parseDayFile("sem_hora.txt", d2));
  CHECK(!parseDayFile("20261213.csv", d2));
  CHECK(!parseDayFile("2026121.txt", d2));
  const int32_t today = daysFromCivil(2026, 12, 14);
  CHECK(!dayTooOld(today, today, 7));
  CHECK(!dayTooOld(today - 7, today, 7));  // 7 dias atrás fica
  CHECK(dayTooOld(today - 8, today, 7));   // mais velho que 7 sai
  CHECK(!dayTooOld(today + 2, today, 7));  // futuro (relógio voltou): fica
  CHECK(!dayTooOld(today - 30, -1, 7));    // sem hora: nada sai por idade
  CHECK(dayHasRoom(1048000, 576, 1048576) && !dayHasRoom(1048000, 577, 1048576));
  CHECK(overTotalCap(8388609ULL, 8388608ULL) && !overTotalCap(8388608ULL, 8388608ULL));
}

int main() {
  testUtc();
  testPrefixos();
  testNiveis();
  testMascara();
  testWifiReason();
  testIntencao();
  testAnel();
  testPolitica();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail == 0 ? 0 : 1;
}
