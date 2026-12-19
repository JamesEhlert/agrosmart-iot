// =====================================================================================
// AgroSmart V5 — campanha no PC: "o mesmo LIGAR nunca abre a válvula duas vezes".
// v5.35.1 (FW-DEDUP-LOCK-01). TA-46.
// Usa a lógica REAL do outbox durável e do livro de idempotência (core/durable_ack.h) contra uma
// NVS de mentira, e injeta:
//   - QUEDA DE ENERGIA em cada gravação da NVS (antes e depois de a gravação valer), seguida de
//     boot, recuperação e reentrega dos mesmos comandos pela nuvem;
//   - ESPERA DE TRAVA VENCIDA nas consultas "já vi este comando?" (outbox e livro), o caso em que
//     o firmware antigo tratava "não consegui olhar" como "nunca vi";
//   - pressão de vagas (8 vagas, 2 de segurança) para o registro sair do outbox e ficar só no livro.
// O que NUNCA pode acontecer: um command_id abrir a válvula mais de 1 vez.
// A última parte prova o defeito antigo: com a reserva sem a conferência, a mesma campanha repete regas.
// Compilar: g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/idempotency_fault_host_test.cpp
// =====================================================================================
#include "core/durable_ack.h"
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>

using namespace agroack;

static int g_ok = 0, g_fail = 0;
#define CHECK(c) do { if (c) { ++g_ok; } else { ++g_fail; std::printf("FALHOU %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

static uint32_t g_rng = 0xA6205EEDu;
static uint32_t rnd() { g_rng ^= g_rng << 13; g_rng ^= g_rng >> 17; g_rng ^= g_rng << 5; return g_rng; }

struct PowerCut {};

struct Nvs {
  Record slots[CAPACITY]{};
  bool present[CAPACITY]{};
  LedgerBlob ledger{};
  bool ledgerPresent = false;
  long budget = -1;       // gravações que ainda valem antes da queda (-1 = sem queda)
  bool cutAfter = false;  // a gravação em que a energia cai chegou a valer?
  unsigned long writes = 0;
  bool tick() {           // true = esta gravação vale
    ++writes;
    if (budget < 0) return true;
    if (budget > 0) { --budget; return true; }
    return false;
  }
};
static int sRead(void* c, unsigned i, Record& r) {
  Nvs* n = static_cast<Nvs*>(c);
  if (!n->present[i]) return 0;
  r = n->slots[i];
  return 1;
}
static bool sWrite(void* c, unsigned i, const Record& r) {
  Nvs* n = static_cast<Nvs*>(c);
  if (!n->tick()) { if (n->cutAfter) { n->slots[i] = r; n->present[i] = true; } throw PowerCut{}; }
  n->slots[i] = r; n->present[i] = true; return true;
}
static bool sErase(void* c, unsigned i) {
  Nvs* n = static_cast<Nvs*>(c);
  if (!n->tick()) { if (n->cutAfter) n->present[i] = false; throw PowerCut{}; }
  n->present[i] = false; return true;
}
static int lRead(void* c, LedgerBlob& b) {
  Nvs* n = static_cast<Nvs*>(c);
  if (!n->ledgerPresent) return 0;
  b = n->ledger; return 1;
}
static bool lWrite(void* c, const LedgerBlob& b) {
  Nvs* n = static_cast<Nvs*>(c);
  if (!n->tick()) { if (n->cutAfter) { n->ledger = b; n->ledgerPresent = true; } throw PowerCut{}; }
  n->ledger = b; n->ledgerPresent = true; return true;
}

static Record mk(const std::string& cmd, Kind kind, uint64_t expiresAt, const char* status) {
  Record r{};
  // event_id estável por comando (32 caracteres), como o do firmware depois de gravado
  char ev[33]; std::snprintf(ev, sizeof(ev), "%032llu", static_cast<unsigned long long>(commandHash(cmd.c_str()) % 100000000000ULL));
  std::memcpy(r.eventId, ev, sizeof(ev));
  std::snprintf(r.commandId, sizeof(r.commandId), "%s", cmd.c_str());
  std::snprintf(r.status, sizeof(r.status), "%s", status);
  std::snprintf(r.action, sizeof(r.action), "%s", "on");
  r.kind = kind; r.expiresAt = expiresAt; r.duration = 30;
  return r;
}

enum LookupFault : unsigned { OutboxLookupTimeout = 1u, LedgerLookupTimeout = 2u };

struct Station {
  Nvs* nvs = nullptr;
  Store store;
  Ledger ledger;
  std::map<std::string, int>* exec = nullptr;
  bool reserveChecks = true;  // false = reserva do firmware até a 5.35.0 (para provar o defeito)

  // Boot do firmware: carrega, e reserva "ativa" vira terminal "não sei se executou" (nunca retoma).
  void boot() {
    store = Store{}; ledger = Ledger{};
    store.begin(Storage{nvs, sRead, sWrite, sErase});
    ledger.begin(LedgerStorage{nvs, lRead, lWrite});
    for (unsigned i = 0; i < CAPACITY; ++i) {
      if (store.blocked[i] || store.records[i].kind != Active) continue;
      Record r = store.records[i];
      r.kind = Terminal;
      std::snprintf(r.status, sizeof(r.status), "failed");
      std::snprintf(r.reason, sizeof(r.reason), "execution_unknown_after_reset");
      store.put(i, r);
    }
  }
  // Mesmo caminho do mqttCallback para um LIGAR. `faults` = consultas que não pegaram a trava a tempo.
  bool deliverOn(const std::string& cmd, uint64_t now, uint64_t expiresAt, unsigned faults) {
    if (!(faults & OutboxLookupTimeout) && store.find(cmd.c_str()) >= 0) return false;  // [ACK][DEDUP]
    if (!(faults & LedgerLookupTimeout) && ledger.contains(cmd.c_str())) return false;  // [ACK][DEDUP_LEDGER]
    if (now > expiresAt) return false;                                                  // command_expired
    const Record r = mk(cmd, Active, expiresAt, "active");
    if (reserveChecks) {
      if (store.reserve(r, now, &ledger) != ReserveOk) return false;
    } else {  // ackReserveOn até a 5.35.0: só olhava o outbox
      if (store.find(cmd.c_str()) >= 0) return false;
      const int slot = store.allocate(now, ClassNormal, &ledger);
      if (slot < 0 || !store.put(static_cast<unsigned>(slot), r)) return false;
    }
    (*exec)[cmd]++;  // só aqui o pino é energizado (a reserva já está gravada)
    return true;
  }
  void finish(const std::string& cmd) {  // fim da rega: terminal na mesma vaga
    const int s = store.find(cmd.c_str());
    if (s < 0 || store.records[s].kind != Active) return;
    Record r = store.records[s];
    r.kind = Terminal; std::snprintf(r.status, sizeof(r.status), "done");
    store.put(static_cast<unsigned>(s), r);
  }
  void receipt(const std::string& cmd) {  // recibo da nuvem: Terminal -> Delivered
    const int s = store.find(cmd.c_str());
    if (s >= 0 && store.records[s].kind == Terminal) store.receipt(store.records[s].eventId, cmd.c_str());
  }
};

// Roteiro fixo por semente: N comandos; cada um chega, executa, termina e recebe recibo; a nuvem
// reentrega comandos antigos (dentro e fora da validade) no meio. Devolve quantas gravações fez.
static unsigned long runScript(uint32_t seed, long cutAt, bool cutAfter, unsigned faultMask, bool reserveChecks,
                               std::map<std::string, int>& exec, unsigned& powerCuts) {
  g_rng = seed;
  Nvs nvs; nvs.budget = cutAt; nvs.cutAfter = cutAfter;
  Station st; st.nvs = &nvs; st.exec = &exec; st.reserveChecks = reserveChecks;
  st.boot();
  const unsigned N = 70;
  uint64_t now = 1797500000ULL;
  std::vector<std::string> ids;
  std::vector<uint64_t> exps;
  unsigned i = 0;
  // estado do roteiro fora do try: depois de uma queda ele CONTINUA do mesmo ponto
  while (i < N) {
    try {
      for (; i < N; ++i) {
        char id[40]; std::snprintf(id, sizeof(id), "cmd-%08x-%03u", static_cast<unsigned>(seed), i);
        if (ids.size() <= i) { ids.push_back(id); exps.push_back(now + 45); }
        unsigned faults = (rnd() % 3 == 0) ? faultMask : 0u;
        st.deliverOn(ids[i], now, exps[i], faults);
        // a nuvem repete o MESMO comando logo depois (reentrega do broker ou do SendCommand)
        faults = (rnd() % 2 == 0) ? faultMask : 0u;
        st.deliverOn(ids[i], now + 1, exps[i], faults);
        st.finish(ids[i]);
        if (rnd() % 4 != 0) st.receipt(ids[i]);
        // reentrega de comandos ANTERIORES: alguns ainda dentro dos 45 s, outros já vencidos
        for (unsigned k = 0; k < 3 && i > 0; ++k) {
          const unsigned j = (rnd() % 8 < 6) ? (i - 1 - (rnd() % (i < 7 ? i : 7))) : (rnd() % i);
          faults = (rnd() % 2 == 0) ? faultMask : 0u;
          st.deliverOn(ids[j], now + 2, exps[j], faults);
          if (rnd() % 2 == 0) st.receipt(ids[j]);
        }
        now += 4;  // 4 s por rodada: os 11 comandos anteriores ainda estão dentro dos 45 s
      }
    } catch (const PowerCut&) {
      ++powerCuts;
      nvs.budget = -1;  // a energia voltou
      st.boot();        // mesma estação, mesma NVS, RAM zerada
      // a nuvem reentrega tudo o que mandou até agora (inclusive o comando que estava em curso)
      for (unsigned j = 0; j <= i && j < ids.size(); ++j) st.deliverOn(ids[j], now + 3, exps[j], 0u);
      ++i; now += 4;
    }
  }
  return nvs.writes;
}

static int maxExec(const std::map<std::string, int>& exec, unsigned* repeated = nullptr) {
  int m = 0; unsigned rep = 0;
  for (const auto& kv : exec) { if (kv.second > m) m = kv.second; if (kv.second > 1) ++rep; }
  if (repeated) *repeated = rep;
  return m;
}

int main() {
  // 0) sem falha nenhuma e com o recibo da nuvem chegando: todo comando novo executa exatamente 1 vez
  //    (a correção não recusa comando bom), inclusive depois de o outbox dar a volta várias vezes.
  {
    std::map<std::string, int> exec;
    Nvs nvs; Station st; st.nvs = &nvs; st.exec = &exec; st.boot();
    uint64_t now = 1797500000ULL;
    for (unsigned i = 0; i < 200; ++i) {
      char id[40]; std::snprintf(id, sizeof(id), "ok-%03u", i);
      CHECK(st.deliverOn(id, now, now + 45, 0u));
      CHECK(!st.deliverOn(id, now + 1, now + 45, 0u));
      CHECK(!st.deliverOn(id, now + 1, now + 45, OutboxLookupTimeout | LedgerLookupTimeout));
      st.finish(id); st.receipt(id);
      CHECK(!st.deliverOn(id, now + 2, now + 45, OutboxLookupTimeout | LedgerLookupTimeout));
      now += 4;
    }
    CHECK(exec.size() == 200);
    CHECK(maxExec(exec) == 1);
  }
  //    no roteiro da campanha (1 em 4 recibos não chega, vagas apertam): nunca mais de 1 vez
  {
    std::map<std::string, int> exec; unsigned cuts0 = 0;
    runScript(1, -1, false, 0u, true, exec, cuts0);
    CHECK(exec.size() >= 20);
    CHECK(maxExec(exec) == 1);
  }
  // 1) queda de energia em CADA gravação da NVS, antes e depois de valer, com as consultas falhando
  unsigned long scenarios = 0; unsigned cuts = 0; unsigned long totalExec = 0;
  for (uint32_t seed = 1; seed <= 6; ++seed) {
    std::map<std::string, int> dry; unsigned c0 = 0;
    const unsigned long writes = runScript(seed, -1, false, OutboxLookupTimeout | LedgerLookupTimeout, true, dry, c0);
    CHECK(maxExec(dry) == 1);
    for (unsigned long k = 0; k < writes; ++k) {
      for (int after = 0; after < 2; ++after) {
        for (unsigned mask = 0; mask < 4; ++mask) {
          std::map<std::string, int> exec;
          runScript(seed, static_cast<long>(k), after == 1, mask, true, exec, cuts);
          ++scenarios;
          const int m = maxExec(exec);
          if (m > 1) { ++g_fail; std::printf("FALHOU semente=%u corte=%lu depois=%d consultas=%u: comando executado %d vezes\n",
                                              static_cast<unsigned>(seed), k, after, mask, m); }
          else ++g_ok;
          for (const auto& kv : exec) totalExec += static_cast<unsigned long>(kv.second);
        }
      }
    }
  }
  CHECK(cuts > 1000);
  CHECK(totalExec > 100000);
  // 2) prova do defeito antigo: a reserva da 5.35.0 (só olhava o outbox), com a consulta ao livro sem trava
  unsigned repeatedOld = 0, repeatedNew = 0;
  for (uint32_t seed = 1; seed <= 6; ++seed) {
    std::map<std::string, int> oldExec, newExec; unsigned c = 0;
    runScript(seed, -1, false, OutboxLookupTimeout | LedgerLookupTimeout, false, oldExec, c);
    runScript(seed, -1, false, OutboxLookupTimeout | LedgerLookupTimeout, true, newExec, c);
    unsigned r = 0; maxExec(oldExec, &r); repeatedOld += r;
    r = 0; maxExec(newExec, &r); repeatedNew += r;
  }
  CHECK(repeatedOld > 0);   // o defeito existia (senão este teste não prova nada)
  CHECK(repeatedNew == 0);  // e a correção fecha
  std::printf("  campanha: %lu cenarios, %u quedas de energia, %lu regas contadas; firmware antigo repetiu %u comando(s), o novo %u\n",
              scenarios, cuts, totalExec, repeatedOld, repeatedNew);
  std::printf("idempotency_fault: %d verificacoes OK, %d falhas\n", g_ok, g_fail);
  return g_fail == 0 ? 0 : 1;
}
