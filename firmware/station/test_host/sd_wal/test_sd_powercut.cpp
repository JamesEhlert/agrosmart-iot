/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/test_host/sd_wal/test_sd_powercut.cpp
 * REVISÃO: 2026-12-17 UTC (v5.35.1, TA-46: campanha de queda de energia no cartão)
 * PROPÓSITO: O sd_telemetry_wal.cpp REAL contra o cartão de mentira, com a energia caindo em
 *   CADA BYTE da gravação de uma leitura, de 4 jeitos (arquivo cortado; cortado + lixo; cortado +
 *   setor zerado; arquivo que voltou ao tamanho de antes), com o cursor da NVS atrasado ou não,
 *   seguido de boot, novas leituras e envio. O que NUNCA pode acontecer:
 *     I1. chegar à nuvem uma linha que não seja byte a byte uma leitura original (nada corrompido);
 *     I2. sumir uma leitura que já estava inteira no cartão antes da queda, ou gravada depois;
 *     I3. a fila travar (sobrar o que enviar depois de um número fixo de rodadas).
 *   Só a leitura que estava sendo gravada no instante da queda pode se perder (no máximo 1).
 * ===================================================================================
 */
#include <Arduino.h>
#include <SD.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <atomic>
#include <cstdio>
#include <set>
#include <string>
#include <vector>
#include "core/sd_layout.h"
#include "hal/sd_telemetry_wal.h"

extern MockFs g_fs;
extern std::vector<std::string> g_published;
extern int g_publishFailAfter, g_semBusy;
extern uint32_t g_pendingOffset, g_pendingSegRead, g_pendingSegWrite, g_offDirty;
extern uint32_t g_nvsOff, g_nvsR, g_nvsW;
extern std::atomic<uint32_t> g_sdCorruptLines, g_telemetryDropped, g_sdWriteErrors;
extern PubSubClient client;

static long g_ok = 0, g_fail = 0;
#define CHECK(cond) do { if (cond) { g_ok++; } else { g_fail++; if (g_fail < 25) printf("  FALHOU %s:%d  %s\n", __FILE__, __LINE__, #cond); } } while (0)

static uint32_t g_rng = 0xCA57A0u;
static uint32_t rnd() { g_rng ^= g_rng << 13; g_rng ^= g_rng >> 17; g_rng ^= g_rng << 5; return g_rng; }

static void freshCard() {
  g_fs = MockFs();
  g_fs.maxFiles = SD_MAX_OPEN_FILES;
  g_fs.nodes["/queue"].dir = true;
  g_published.clear();
  g_publishFailAfter = -1;
  g_semBusy = 0;
  g_pendingOffset = g_pendingSegRead = g_pendingSegWrite = 0;
  g_offDirty = 0;
  g_nvsOff = g_nvsR = g_nvsW = 0;
  g_sdCorruptLines = 0; g_telemetryDropped = 0;
  g_csvErrors = 0; g_sdDeleteErrors = 0; g_sdTornTails = 0; g_queueFullRejects = 0;
  g_sdOk = true;
  g_queueBytesDirty = true;
  client.conn = true;
  g_sdAppendRepairs = 0; g_sdAppendLost = 0; g_sdVerifyFails = 0;
  sdInit();
  g_telConfirmMs = 0;
  g_telResent = 0;
}
static std::string line(uint32_t seq) {
  char b[200];
  // tamanho variável (como a leitura real, que muda com os números) para o corte cair em todo lugar
  snprintf(b, sizeof(b), "{\"timestamp\":%u,\"telemetry_seq\":%u,\"telemetry_id\":\"TEST-THING:%u:%u\",\"sys\":{\"pad\":\"%.*s\"}}",
           1796500000u + seq, seq, 1796500000u + seq, seq, static_cast<int>(8 + (seq * 7u) % 40u),
           "abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyz");
  return b;
}
static bool appendSeq(uint32_t seq) { std::string l = line(seq); return sdAppendPendingLine(l.c_str(), static_cast<uint32_t>(l.size())); }
static std::string segPath(uint32_t id) { char p[64]; queueMakeSegPath(id, p, sizeof(p)); return p; }
static void drain(int rounds) { for (int i = 0; i < rounds; i++) pendingFlushTick(true); }

// A energia voltou: a RAM zerou, o cursor é o que estava na NVS, o cartão é o que sobrou.
static void rebootStation() {
  g_pendingOffset = g_nvsOff; g_pendingSegRead = g_nvsR; g_pendingSegWrite = g_nvsW; g_offDirty = 0;
  sdInit();
  sdReconcilePendingState("boot");
}

enum CutKind { CutTruncate, CutGarbage, CutZeros, CutSizeRevert, CutKinds };

struct Totals { long scenarios = 0, lostInFlight = 0, resent = 0, corruptRejected = 0; };

static void scenario(uint32_t nBefore, uint32_t drainBefore, bool persistCursor, CutKind kind, uint32_t cutByte,
                     uint32_t nAfter, Totals& tot) {
  freshCard();
  std::set<std::string> originals;
  for (uint32_t s = 1; s <= nBefore + 1 + nAfter; s++) originals.insert(line(s));

  for (uint32_t s = 1; s <= nBefore; s++) CHECK(appendSeq(s));
  if (drainBefore > 0) {  // parte da fila já foi enviada antes da queda
    g_publishFailAfter = static_cast<int>(drainBefore);
    drain(2);
    g_publishFailAfter = -1;
  }
  if (persistCursor) { extern void persistOffsetIfNeeded(bool); persistOffsetIfNeeded(true); }
  std::set<uint32_t> sentBefore;
  for (auto& p : g_published) sentBefore.insert(static_cast<uint32_t>(atoi(p.c_str() + p.find("\"telemetry_seq\":") + 16)));

  // a leitura nBefore+1 está sendo gravada quando a energia cai no byte `cutByte` dela
  const std::string seg = segPath(g_pendingSegWrite);
  const size_t sizeBefore = g_fs.nodes.count(seg) ? g_fs.nodes[seg].data.size() : 0;
  CHECK(appendSeq(nBefore + 1));
  std::string& d = g_fs.nodes[seg].data;
  const size_t full = d.size();
  size_t keep = sizeBefore + cutByte;
  if (keep > full) keep = full;
  bool inFlightComplete = (keep == full);
  switch (kind) {
    case CutTruncate: d.resize(keep); break;
    case CutGarbage: {
      d.resize(keep);
      const uint32_t g = 1 + rnd() % 40;
      for (uint32_t i = 0; i < g; i++) d.push_back(static_cast<char>(rnd() & 0xFF));
      inFlightComplete = false;  // com lixo colado, a linha em curso só vale se o '\n' dela chegou
      if (keep == full) inFlightComplete = true;
      break;
    }
    case CutZeros: {
      d.resize(keep);
      d.append(64 + rnd() % 448, '\0');  // tamanho do arquivo gravado, dados do setor não
      break;
    }
    case CutSizeRevert: d.resize(sizeBefore); inFlightComplete = false; break;  // a entrada de diretório não foi atualizada
    default: break;
  }
  const size_t publishedBeforeCut = g_published.size();

  rebootStation();
  for (uint32_t s = nBefore + 2; s <= nBefore + 1 + nAfter; s++) CHECK(appendSeq(s));
  drain(40);

  // I1: nada corrompido chega à nuvem
  std::set<uint32_t> got;
  for (size_t i = 0; i < g_published.size(); i++) {
    const std::string& p = g_published[i];
    const bool original = originals.count(p) > 0;
    CHECK(original);
    if (original) got.insert(static_cast<uint32_t>(atoi(p.c_str() + p.find("\"telemetry_seq\":") + 16)));
    if (i >= publishedBeforeCut && original) {
      const uint32_t q = static_cast<uint32_t>(atoi(p.c_str() + p.find("\"telemetry_seq\":") + 16));
      if (sentBefore.count(q)) tot.resent++;
    }
  }
  // I2: tudo o que estava inteiro no cartão antes da queda e tudo o que veio depois chegou
  for (uint32_t s = 1; s <= nBefore; s++) CHECK(got.count(s) == 1);
  for (uint32_t s = nBefore + 2; s <= nBefore + 1 + nAfter; s++) CHECK(got.count(s) == 1);
  if (inFlightComplete) CHECK(got.count(nBefore + 1) == 1);
  if (!got.count(nBefore + 1)) tot.lostInFlight++;
  // I3: a fila não travou
  CHECK(sdQueueUnsentBytes() == 0);
  tot.corruptRejected += static_cast<long>(g_sdCorruptLines.load());
  tot.scenarios++;
}

int main() {
  Totals tot;
  // Varredura completa: cada byte da leitura em gravação x 4 tipos de corte x cursor gravado ou atrasado
  for (uint32_t nBefore = 0; nBefore <= 6; nBefore += 3) {
    const uint32_t len = static_cast<uint32_t>(line(nBefore + 1).size()) + 1;  // + '\n'
    for (uint32_t cut = 0; cut <= len; cut++) {
      for (int k = 0; k < CutKinds; k++) {
        for (int persist = 0; persist < 2; persist++) {
          const uint32_t drainBefore = nBefore == 0 ? 0 : (cut % (nBefore + 1));
          scenario(nBefore, drainBefore, persist == 1, static_cast<CutKind>(k), cut, 1 + cut % 3, tot);
        }
      }
    }
  }
  // Sorteio: filas maiores, envio parcial antes da queda, corte em qualquer byte
  for (int i = 0; i < 1500; i++) {
    const uint32_t nBefore = rnd() % 60;
    const uint32_t len = static_cast<uint32_t>(line(nBefore + 1).size()) + 1;
    scenario(nBefore, nBefore ? rnd() % (nBefore + 1) : 0, (rnd() & 1) != 0, static_cast<CutKind>(rnd() % CutKinds),
             rnd() % (len + 1), rnd() % 25, tot);
  }
  printf("  campanha: %ld quedas de energia simuladas; leitura em gravacao perdida em %ld (no maximo 1 por queda); "
         "%ld reenvios (aceitos pela nuvem); %ld pedacos cortados recusados sem ir para a nuvem\n",
         tot.scenarios, tot.lostInFlight, tot.resent, tot.corruptRejected);
  CHECK(tot.scenarios > 2500);
  CHECK(tot.lostInFlight <= tot.scenarios);
  printf("cartao (queda de energia): %ld verificacoes OK, %ld falha(s)\n", g_ok, g_fail);
  return g_fail == 0 ? 0 : 1;
}
