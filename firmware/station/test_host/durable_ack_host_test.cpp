// =====================================================================================
// Testes nativos (PC) da lógica pura do outbox de ACK v2 e do balde anti-rajada.
// Compilar:  g++ -std=c++17 -Wall -Wextra -Werror -I../include durable_ack_host_test.cpp -o t && ./t
// Não faz parte do build da placa (fica fora de src/ e test/).
// =====================================================================================
#include "core/durable_ack.h"
#include "core/flood_guard.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>

using namespace agroack;

static int g_fail = 0, g_pass = 0;
#define CHECK(c) do { if (c) { ++g_pass; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

// ---------- armazenamento falso com injeção de falhas ----------
struct FakeNvs {
  Record slots[CAPACITY]{};
  bool present[CAPACITY]{};
  bool garbage[CAPACITY]{};
  bool readError[CAPACITY]{};
  bool eraseFails[CAPACITY]{};
  int writeFailsLeft = 0;
  unsigned writes = 0;
  LedgerBlob ledger{};
  bool ledgerPresent = false;
  bool ledgerGarbage = false;
  bool ledgerWriteFails = false;
};
static int fRead(void* c, unsigned i, Record& r) {
  FakeNvs* n = static_cast<FakeNvs*>(c);
  if (n->readError[i]) return -1;
  if (!n->present[i]) return 0;
  r = n->slots[i];
  if (n->garbage[i]) r.crc ^= 0xDEADBEEF;
  return 1;
}
static bool fWrite(void* c, unsigned i, const Record& r) {
  FakeNvs* n = static_cast<FakeNvs*>(c);
  if (n->writeFailsLeft > 0) { --n->writeFailsLeft; return false; }
  n->slots[i] = r; n->present[i] = true; n->garbage[i] = false; ++n->writes; return true;
}
static bool fErase(void* c, unsigned i) {
  FakeNvs* n = static_cast<FakeNvs*>(c);
  if (n->eraseFails[i]) return false;
  n->present[i] = false; n->garbage[i] = false; n->readError[i] = false; return true;
}
static int lRead(void* c, LedgerBlob& b) {
  FakeNvs* n = static_cast<FakeNvs*>(c);
  if (!n->ledgerPresent) return 0;
  b = n->ledger;
  if (n->ledgerGarbage) b.crc ^= 1;
  return 1;
}
static bool lWrite(void* c, const LedgerBlob& b) {
  FakeNvs* n = static_cast<FakeNvs*>(c);
  if (n->ledgerWriteFails) return false;
  n->ledger = b; n->ledgerPresent = true; n->ledgerGarbage = false; return true;
}

static Record mk(const char* cmd, const char* status, const char* action, Kind kind,
                 uint64_t expiresAt, const char* reason = "", int32_t duration = 0) {
  static unsigned seq = 0;
  Record r{};
  std::snprintf(r.eventId, sizeof(r.eventId), "%032u", ++seq);
  std::snprintf(r.commandId, sizeof(r.commandId), "%s", cmd);
  std::snprintf(r.status, sizeof(r.status), "%s", status);
  std::snprintf(r.action, sizeof(r.action), "%s", action);
  std::snprintf(r.reason, sizeof(r.reason), "%s", reason);
  r.kind = kind; r.expiresAt = expiresAt; r.duration = duration;
  return r;
}

struct Rig {
  FakeNvs nvs;
  Store store;
  Ledger ledger;
  void boot() {
    store = Store{};
    ledger = Ledger{};
    store.begin(Storage{&nvs, fRead, fWrite, fErase});
    ledger.begin(LedgerStorage{&nvs, lRead, lWrite});
  }
  // Mesma sequência do firmware: reserva ON (classe normal) -> terminal no mesmo slot.
  int reserveOn(const char* cmd, uint64_t now) {
    int s = store.allocate(now, ClassNormal, &ledger);
    if (s < 0) return -1;
    return store.put(unsigned(s), mk(cmd, "active", "on", Active, now + 120, "", 60)) ? s : -1;
  }
  bool terminalExisting(const char* cmd, const char* reason) {
    int s = store.find(cmd);
    if (s < 0) return false;
    Record r = mk(cmd, "done", "off", Terminal, store.records[s].expiresAt, reason);
    return store.put(unsigned(s), r);
  }
  int terminalNew(const char* cmd, SlotClass cls, uint64_t now, const char* action = "off", uint64_t exp = 0) {
    int s = store.allocate(now, cls, &ledger);
    if (s < 0) return -1;
    return store.put(unsigned(s), mk(cmd, "done", action, Terminal, exp, "manual_off")) ? s : -1;
  }
  void deliverAll() {
    for (unsigned i = 0; i < CAPACITY; ++i)
      if (store.records[i].kind == Terminal) store.receipt(store.records[i].eventId, store.records[i].commandId);
  }
};

static void test_rajada_com_backend_ok() {
  // Cenário real de 23/11 (8 LIGAR dentro de 3 min) e ainda mais: 20 ciclos a cada 9 s.
  Rig g; g.boot();
  uint64_t now = 1795476000;
  char on[32], off[32];
  for (int c = 0; c < 20; ++c, now += 9) {
    std::snprintf(on, sizeof on, "on-%d", c); std::snprintf(off, sizeof off, "off-%d", c);
    CHECK(g.reserveOn(on, now) >= 0);
    g.deliverAll();
    CHECK(g.terminalExisting(on, "manual_off"));   // LIGAR interrompido
    CHECK(g.terminalNew(off, ClassSafety, now + 4) >= 0);  // DESLIGAR comandado: nunca sem vaga
    g.deliverAll();
  }
  CHECK(!g.store.fault);
  CHECK(g.store.evicted > 0);
  CHECK(g.ledger.contains("on-0"));  // memória de idempotência preservada fora do outbox
}

static void test_backend_fora_reserva_do_desligar() {
  Rig g; g.boot();
  uint64_t now = 1795476000;
  int onsAceitos = 0, offsGuardados = 0;
  char id[32];
  for (int c = 0; c < 6; ++c, now += 10) {
    std::snprintf(id, sizeof id, "on-%d", c);
    if (g.reserveOn(id, now) >= 0) { ++onsAceitos; g.terminalExisting(id, "manual_off"); }
    std::snprintf(id, sizeof id, "off-%d", c);
    if (g.terminalNew(id, ClassSafety, now + 2) >= 0) ++offsGuardados;
  }
  CHECK(onsAceitos == 3);         // 3 ON + 3 OFF ocupam 6 vagas; a 4a reserva deixaria < 2 livres
  CHECK(offsGuardados >= 3 + 2);  // os OFF seguintes ainda usam as 2 vagas reservadas
  CHECK(g.store.freeSlots() == 0);
  CHECK(g.terminalNew("off-extra", ClassSafety, now) < 0);  // tudo pendente: só aí recusa
  CHECK(g.store.allocate(now, ClassNormal, &g.ledger) < 0);
  // Backend volta: recibos liberam tudo.
  g.deliverAll();
  CHECK(g.store.freeSlots() == CAPACITY);
  CHECK(g.reserveOn("on-depois", now + 30) >= 0);
}

static void test_registro_corrompido_no_boot() {
  Rig g; g.boot();
  g.reserveOn("on-a", 1795476000);
  g.terminalNew("off-a", ClassSafety, 1795476001);
  g.nvs.garbage[0] = true;   // CRC estragado na vaga 0
  g.nvs.readError[5] = true; // leitura com erro na vaga 5
  g.boot();
  CHECK(!g.store.fault);
  CHECK(g.store.repaired == 2);
  CHECK(g.store.records[0].kind == Empty);
  CHECK(g.store.find("off-a") == 1);
  CHECK(g.reserveOn("on-b", 1795476100) >= 0);  // LIGAR volta a funcionar sem reiniciar
}

static void test_vaga_bloqueada_e_autocura() {
  Rig g;
  g.nvs.readError[2] = true; g.nvs.eraseFails[2] = true;
  g.boot();
  CHECK(g.store.blocked[2]);
  CHECK(!g.store.fault);
  CHECK(g.store.freeSlots() == CAPACITY - 1);
  g.nvs.eraseFails[2] = false;
  CHECK(g.store.healBlocked() == 1);
  CHECK(!g.store.blocked[2]);
  // Todas bloqueadas = degradado; cura devolve.
  Rig h;
  for (unsigned i = 0; i < CAPACITY; ++i) { h.nvs.readError[i] = true; h.nvs.eraseFails[i] = true; }
  h.boot();
  CHECK(h.store.fault);
  for (unsigned i = 0; i < CAPACITY; ++i) h.nvs.eraseFails[i] = false;
  h.store.healBlocked();
  CHECK(!h.store.fault);
}

static void test_falha_de_escrita_transitoria() {
  Rig g; g.boot();
  g.nvs.writeFailsLeft = 3;
  CHECK(g.reserveOn("x1", 1795476000) < 0);
  CHECK(g.reserveOn("x2", 1795476000) < 0);
  CHECK(g.reserveOn("x3", 1795476000) < 0);
  CHECK(g.store.fault);                  // 3 seguidas: degradado (telemetria acusa)
  CHECK(g.reserveOn("x4", 1795476000) >= 0);
  CHECK(!g.store.fault);                 // 1 sucesso: volta ao normal sozinho
  CHECK(g.store.writeFailures == 3);
}

static void test_livro_sem_nvs_nao_descarta() {
  Rig g; g.boot();
  uint64_t now = 1795476000;
  char id[32];
  for (int c = 0; c < 8; ++c) {  // enche com LIGAR entregues dentro do TTL
    std::snprintf(id, sizeof id, "on-%d", c);
    int s = g.store.allocate(now, ClassSafety, &g.ledger);
    g.store.put(unsigned(s), mk(id, "done", "off", Terminal, now + 120));
  }
  g.deliverAll();
  g.nvs.ledgerWriteFails = true;
  CHECK(g.store.allocate(now, ClassSafety, &g.ledger) < 0);  // não descarta sem livro durável
  g.nvs.ledgerWriteFails = false;
  CHECK(g.store.allocate(now, ClassSafety, &g.ledger) >= 0);
  // Expirados (TTL + 60 s) saem sem precisar do livro.
  g.nvs.ledgerWriteFails = true;
  CHECK(g.store.allocate(now + 200, ClassSafety, &g.ledger) >= 0);
}

static void test_tombstone_sai_por_ultimo() {
  Rig g; g.boot();
  uint64_t now = 1795476000;
  for (unsigned i = 0; i < CAPACITY; ++i) {
    char id[16]; std::snprintf(id, sizeof id, "c%u", i);
    Record r = (i == 0) ? mk(id, "failed", "on", Delivered, now + 120, "cancelled_by_off", -1)
                        : mk(id, "done", "off", Terminal, now + 120);
    g.store.put(i, r);
  }
  g.deliverAll();
  int s = g.store.allocate(now, ClassSafety, &g.ledger);
  CHECK(s == 1);  // o mais antigo NÃO tombstone
}

static void test_ordem_de_envio() {
  Rig g; g.boot();
  uint64_t now = 1795476000;
  g.reserveOn("on-1", now);
  g.terminalExisting("on-1", "manual_off");
  int off = g.terminalNew("off-1", ClassSafety, now);
  uint32_t retry[CAPACITY] = {};
  unsigned cursor = 0;
  CHECK(g.store.nextToSend(retry, 1000, cursor) == off);  // DESLIGAR primeiro
  retry[off] = 11000;
  int on = g.store.find("on-1");
  retry[on] = 1800;  // LIGAR interrompido adiado 800 ms
  CHECK(g.store.nextToSend(retry, 1500, cursor) == -1);
  CHECK(g.store.nextToSend(retry, 1800, cursor) == on);
}

static void test_livro_persistencia() {
  FakeNvs n;
  Ledger a; a.begin(LedgerStorage{&n, lRead, lWrite});
  CHECK(!a.wasReset);
  CHECK(a.remember("cmd-1", OutcomeExecuted, 1795476000));
  Ledger b; b.begin(LedgerStorage{&n, lRead, lWrite});
  CHECK(b.contains("cmd-1") && !b.contains("cmd-2"));
  for (int i = 0; i < 60; ++i) { char id[16]; std::snprintf(id, sizeof id, "k%d", i); b.remember(id, OutcomeRejected, 1); }
  CHECK(!b.contains("cmd-1"));  // anel de 48: o mais antigo sai
  n.ledgerGarbage = true;
  Ledger c; c.begin(LedgerStorage{&n, lRead, lWrite});
  CHECK(c.wasReset && !c.contains("k59"));
}

static void test_balde() {
  agroflood::Guard g(agroflood::Config{6, 30000, 2000});
  uint32_t t = 1000;
  for (int i = 0; i < 6; ++i) { CHECK(g.check(t, 0).verdict == agroflood::Allowed); g.consume(t); t += 100; }
  agroflood::Decision d = g.check(t, 0);
  CHECK(d.verdict == agroflood::RateLimited);
  CHECK(d.retryAfterMs > 29000 && d.retryAfterMs <= 30000);
  CHECK(g.check(t + d.retryAfterMs, 0).verdict == agroflood::Allowed);
  // intervalo mínimo após fechar
  agroflood::Guard h(agroflood::Config{6, 30000, 2000});
  d = h.check(5000, 4000);
  CHECK(d.verdict == agroflood::ValveCooldown && d.retryAfterMs == 1000);
  CHECK(h.check(6000, 4000).verdict == agroflood::Allowed);
  // virada do millis()
  agroflood::Guard w(agroflood::Config{2, 1000, 0});
  uint32_t near = 0xFFFFFF00u;
  w.check(near, 0); w.consume(near); w.consume(near);
  CHECK(w.check(near + 0x400u, 0).verdict == agroflood::Allowed);  // passou do zero (1024 ms) sem travar
}

static void test_balde_rajada_23_11() {
  // LIGAR do teste de 23/11 (s desde 23:23:00) e fechamentos ~4 s depois de cada um.
  const uint32_t ons[] = {0, 47, 56, 65, 73, 150, 173, 195, 217, 240};
  agroflood::Guard g(agroflood::Config{6, 30000, 2000});
  int recusas = 0;
  uint32_t lastClose = 0;
  for (uint32_t s : ons) {
    uint32_t t = 10000 + s * 1000;
    if (g.check(t, lastClose).verdict != agroflood::Allowed) { ++recusas; continue; }
    g.consume(t);
    lastClose = t + 3000;
  }
  CHECK(recusas == 0);
}

int main() {
  test_rajada_com_backend_ok();
  test_backend_fora_reserva_do_desligar();
  test_registro_corrompido_no_boot();
  test_vaga_bloqueada_e_autocura();
  test_falha_de_escrita_transitoria();
  test_livro_sem_nvs_nao_descarta();
  test_tombstone_sai_por_ultimo();
  test_ordem_de_envio();
  test_livro_persistencia();
  test_balde();
  test_balde_rajada_23_11();
  std::printf("%d verificacoes OK, %d falhas\n", g_pass, g_fail);
  return g_fail ? 1 : 0;
}
