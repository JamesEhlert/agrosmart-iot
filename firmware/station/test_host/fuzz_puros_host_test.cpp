// =====================================================================================
// AgroSmart V5 — "fuzz" no PC das funções puras que leem dado NÃO confiável. v5.35.1, TA-46.
// Entrada sorteada (bytes quaisquer, textos quase válidos, tamanhos no limite) em:
//   - memória RTC depois de queda de tensão: anel da caixa-preta (bb_ring.h) e intenção de
//     reinício (restart_intent.h);
//   - texto que vai para o log e passa pelo filtro de segredos (log_mask.h);
//   - URL do OTA (url_parts.h, ota_clean_boot.h);
//   - linha lida do cartão e nome de arquivo da fila (sd_layout).
// Roda com AddressSanitizer + UndefinedBehaviorSanitizer no CI do público: qualquer leitura ou
// escrita fora do lugar derruba o teste. Além disso confere as garantias de cada função.
// Compilar: g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/fuzz_puros_host_test.cpp src/core/sd_layout.cpp
// =====================================================================================
#include "core/bb_ring.h"
#include "core/restart_intent.h"
#include "core/log_mask.h"
#include "core/url_parts.h"
#include "core/ota_clean_boot.h"
#include "core/sd_layout.h"
#include <cstdio>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

static long g_ok = 0, g_fail = 0;
#define CHECK(c) do { if (c) { ++g_ok; } else { ++g_fail; if (g_fail < 20) std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

static uint32_t g_rng = 0xF0221DEAu;
static uint32_t rnd() { g_rng ^= g_rng << 13; g_rng ^= g_rng >> 17; g_rng ^= g_rng << 5; return g_rng; }

static std::string randomText(size_t maxLen, bool nearValid) {
  static const char* bits[] = {"https://", "http://", "x-amz-", "X-Amz-Date=", "X-Amz-Expires=", "amazonaws", "://", "=",
                               "192.0.2.10", "192.0.2.1", "999.1.1.1", "1.2.3", "20261217T165200Z", "900", "&", "?", "/",
                               "QWxhZGRpbjpvcGVuIHNlc2FtZQ", "abcDEF0123456789abcDEF0123456789+/", " ", "\t", "{", "}",
                               "\"telemetry_id\":\"", "\"", "\\", ":", ",", "q_00000001.ndjson", "q_", ".ndjson", "\n"};
  std::string s;
  const size_t n = rnd() % (maxLen + 1);
  while (s.size() < n) {
    if (nearValid && rnd() % 3 != 0) s += bits[rnd() % (sizeof(bits) / sizeof(bits[0]))];
    else s.push_back(static_cast<char>(1 + rnd() % 255));
  }
  if (s.size() > n) s.resize(n);
  return s;
}

static void fuzzAnelDaCaixaPreta() {
  using namespace bbring;
  for (int it = 0; it < 4000; it++) {
    // memória RTC com qualquer conteúdo (queda de tensão): o anel só vale com magic + CRC + tamanho coerente
    auto ring = std::make_unique<Ring>();
    uint8_t* raw = reinterpret_cast<uint8_t*>(ring.get());
    for (size_t i = 0; i < sizeof(Ring); i++) raw[i] = static_cast<uint8_t>(rnd());
    const int mode = it % 4;
    if (mode == 1) { ring->magic = MAGIC; seal(*ring); }                       // cabeçalho "certo", ponteiros sorteados
    if (mode == 2) { ring->magic = MAGIC; ring->tail = rnd(); ring->head = ring->tail + rnd() % (CAP + 1U); seal(*ring); }  // válido, dados lixo
    if (mode == 3) reset(*ring);
    if (!valid(*ring)) { reset(*ring); CHECK(valid(*ring)); CHECK(used(*ring) == 0); }
    // operações sorteadas: nunca passa da capacidade, nunca devolve mais do que cabe, sempre linhas inteiras
    for (int op = 0; op < 60; op++) {
      const uint32_t r = rnd() % 10;
      if (r < 6) {
        const std::string a = randomText(MAX_LINE + 40, false), b = randomText(60, false);
        push(*ring, a.data(), static_cast<uint32_t>(a.size()), (rnd() & 1) ? b.data() : nullptr, static_cast<uint32_t>(b.size()));
      } else if (r < 9) {
        char out[700];
        std::memset(out, 0x5A, sizeof(out));
        const uint32_t maxN = rnd() % 601;
        uint32_t lines = 0;
        const uint32_t n = peekLines(*ring, out, maxN, lines);
        CHECK(n <= maxN);
        CHECK(n == 0 || out[n - 1] == '\n');
        for (size_t k = 601; k < sizeof(out); k++) CHECK(out[k] == 0x5A);  // nada escrito além do pedido
        if (rnd() & 1) consumeUpTo(*ring, ring->tail + n);
      } else {
        consumeUpTo(*ring, rnd());  // posição absurda: não pode estragar o anel
      }
      CHECK(valid(*ring));
      CHECK(used(*ring) <= CAP);
      CHECK(countLines(*ring) <= CAP);
    }
  }
}

static void fuzzIntencaoDeReinicio() {
  using namespace rbintent;
  static const char* reasons[] = {"sw_reset", "poweron", "brownout", "panic", "task_wdt", "int_wdt", "wdt", "external", "deepsleep", "", "???"};
  for (int it = 0; it < 20000; it++) {
    Intent in;
    uint8_t* raw = reinterpret_cast<uint8_t*>(&in);
    for (size_t i = 0; i < sizeof(in); i++) raw[i] = static_cast<uint8_t>(rnd());
    const int mode = it % 3;
    if (mode == 1) { in.magic = MAGIC; in.crc = bodyCrc(in); }  // CRC certo sobre texto SEM terminador
    if (mode == 2) { const std::string w = randomText(80, false); make(in, w.c_str(), rnd(), rnd(), rnd(), "0123456789ABCDEF"); }
    char out[96];
    std::memset(out, 0x5A, sizeof(out));
    const size_t sz = 1 + rnd() % 64;
    const size_t n = describe(out, sz, reasons[rnd() % 11], &in);
    CHECK(n < sz);
    CHECK(std::memchr(out, 0, sz) != nullptr);
    for (size_t k = sz; k < sizeof(out); k++) CHECK(out[k] == 0x5A);
    if (valid(in)) { CHECK(std::strlen(in.why) < sizeof(in.why)); CHECK(std::strlen(in.bootId) < sizeof(in.bootId)); }
    (void)feedsRbWhy(reasons[rnd() % 11], in, rnd() % 3 ? in.bootCount + 1U : rnd());
  }
}

static void fuzzFiltroDoLog() {
  for (int it = 0; it < 60000; it++) {
    const size_t cap = 1 + rnd() % 400;
    std::vector<char> buf(cap + 16, 0x5A);
    const std::string s = randomText(cap + 30, true);
    std::strncpy(buf.data(), s.c_str(), cap);  // pode ficar sem '\0': o filtro tem de fechar o texto
    logmask::maskInPlace(buf.data(), cap);
    CHECK(std::memchr(buf.data(), 0, cap) != nullptr);
    for (size_t k = cap; k < buf.size(); k++) CHECK(buf[k] == 0x5A);  // nada escrito depois do buffer
    // o que sobrou não tem mais endereço de servidor nem cabeçalho de URL assinada
    const std::string outS(buf.data());
    CHECK(outS.find("amazonaws") == std::string::npos);
    CHECK(outS.find("x-amz-") == std::string::npos && outS.find("X-Amz-") == std::string::npos);
    // rodar de novo não muda nada de lugar errado (idempotente quanto à segurança de memória)
    logmask::maskInPlace(buf.data(), cap);
    for (size_t k = cap; k < buf.size(); k++) CHECK(buf[k] == 0x5A);
  }
}

static void fuzzUrlDoOta() {
  for (int it = 0; it < 60000; it++) {
    const std::string u = randomText(300, true);
    char host[64];
    std::memset(host, 0x5A, sizeof(host));
    const size_t outSz = 1 + rnd() % 48;
    const bool ok = urlparts::host(u.c_str(), host, outSz);
    CHECK(std::memchr(host, 0, outSz) != nullptr);
    for (size_t k = outSz; k < sizeof(host); k++) CHECK(host[k] == 0x5A);
    if (ok) {
      CHECK(std::strlen(host) > 0);
      for (const char* p = host; *p; ++p) CHECK((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') || (*p >= '0' && *p <= '9') || *p == '-' || *p == '.');
    }
    const uint32_t exp = otaclean::urlExpiryEpoch(u.c_str());
    const int32_t left = otaclean::secondsLeft(exp, rnd(), (rnd() & 1) != 0);
    (void)otaclean::budgetMs(720000UL, left, 30);
    CHECK(otaclean::budgetMs(720000UL, left, 30) <= 720000UL);
  }
  // datas no limite (ano 2038, fevereiro, campos fora da faixa): nunca passa do prazo fixo
  const char* edge[] = {"https://b/x?X-Amz-Date=20380119T031407Z&X-Amz-Expires=4294967295",
                        "https://b/x?X-Amz-Date=99991231T235959Z&X-Amz-Expires=1800",
                        "https://b/x?X-Amz-Date=20260230T250000Z&X-Amz-Expires=900",
                        "https://b/x?X-Amz-Date=00000000T000000Z&X-Amz-Expires=0",
                        "https://b/x?X-Amz-Expires=900&X-Amz-Date=20261217T1652",
                        "https://b/x?X-Amz-Date=&X-Amz-Expires="};
  for (const char* e : edge) {
    const uint32_t exp = otaclean::urlExpiryEpoch(e);
    CHECK(otaclean::budgetMs(720000UL, otaclean::secondsLeft(exp, 1797526000u, true), 30) <= 720000UL);
  }
}

static void fuzzLinhaDoCartao() {
  for (int it = 0; it < 60000; it++) {
    const std::string l = randomText(700, true);
    // a função recebe (ponteiro, tamanho): o buffer NÃO tem '\0' depois (ASan pega leitura além do fim)
    std::unique_ptr<char[]> exact(new char[l.size() ? l.size() : 1]);
    std::memcpy(exact.get(), l.data(), l.size());
    const bool ok = sdlayout::isCompleteTelemetryLine(exact.get(), static_cast<uint32_t>(l.size()));
    if (ok) { CHECK(l.size() >= 2); CHECK(l.front() == '{' && l.back() == '}'); CHECK(l.find("\"telemetry_id\"") != std::string::npos); }
    uint32_t id = 0;
    const std::string nm = randomText(40, true);
    if (sdlayout::parseSegmentName(nm.c_str(), id)) { CHECK(nm.rfind("q_", 0) == 0); CHECK(nm.size() == std::strlen("q_00000000.ndjson")); }
  }
}

int main() {
  fuzzAnelDaCaixaPreta();
  fuzzIntencaoDeReinicio();
  fuzzFiltroDoLog();
  fuzzUrlDoOta();
  fuzzLinhaDoCartao();
  std::printf("fuzz_puros: %ld verificacoes OK, %ld falhas\n", g_ok, g_fail);
  return g_fail == 0 ? 0 : 1;
}
