#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/bench_cli.h
 * REVISÃO: 2026-12-16 UTC (v5.35.0, FW-WDX-01: testes do supervisor C3 na bancada)
 * PROPÓSITO: Comandos "c3 ..." do monitor serial do BUILD DE BANCADA, em C++17 puro, testados no PC
 *            (test_host/bench_cli_host_test.cpp). Este arquivo só decide QUAL comando foi digitado e
 *            que travas ele exige; quem executa é services/bench_faults.cpp, que só existe no build de
 *            bancada (AGROSMART_BENCH_FAULTS=1). No build de campo ninguém lê a serial.
 *
 * Regras (as mesmas que o teste prova):
 *   - Só a linha inteira, em minúsculas, com espaços simples, vale; o resto é "desconhecido" (nada acontece).
 *   - Todo comando que muda alguma coisa pede CONFIRMO (digitado em até 30 s, exatamente assim).
 *   - Travar ou dormir exige a válvula FECHADA e sem rega ativa (a válvula nunca fica aberta parada).
 *   - "c3 mudo N" aceita só 1 a 8 boots (nada de estação muda para sempre por um erro de digitação).
 * ===================================================================================
 */
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace benchcli {

enum class Cmd : uint8_t {
  Unknown = 0,
  Help,        // c3 ajuda
  Status,      // c3 estado
  Mute,        // c3 mudo           : D4 para; a estação continua normal (válvula pode abrir: teste 9)
  MuteBoots,   // c3 mudo N         : idem e os próximos N boots já nascem mudos (teste 4, estação "morta")
  Resume,      // c3 volta          : desfaz mudo, tarefa e a marca de boots mudos
  TaskStall,   // c3 tarefa         : a tarefa Sensors segue alimentando o watchdog, mas some do sinal de vida
  Freeze,      // c3 trava          : os 2 núcleos parados, interrupções e watchdogs internos desligados
  FreezeHigh,  // c3 trava1         : igual, mas espera o D4 estar em 1 (teste 12)
  FreezeWdt,   // c3 trava wdt      : os 2 núcleos parados COM os watchdogs internos (eles agem antes do C3)
  Sleep,       // c3 dorme          : aviso de sono (WDX-SLEEP-01) e sono profundo de 3 min
};

constexpr uint8_t MUTE_BOOTS_MIN = 1;
constexpr uint8_t MUTE_BOOTS_MAX = 8;
constexpr uint32_t CONFIRM_TIMEOUT_MS = 30000;
constexpr uint32_t SLEEP_TEST_S = 180;
constexpr uint32_t FREEZE_HIGH_WAIT_MS = 12000;  // > 10 s: o D4 passa por 1 dentro de uma troca
constexpr size_t CMD_LINE_MAX = 32;
constexpr const char* CONFIRM_WORD = "CONFIRMO";

struct Parsed {
  Cmd cmd = Cmd::Unknown;
  uint8_t arg = 0;  // MuteBoots: quantos boots
};

inline bool eq(const char* a, const char* b) { return std::strcmp(a, b) == 0; }

// Linha já sem \r\n. Nada de trim generoso: "c3  mudo" ou "C3 MUDO" são desconhecidos de propósito.
inline Parsed parse(const char* line) {
  Parsed p;
  if (line == nullptr) return p;
  const size_t n = std::strlen(line);
  if (n == 0 || n > CMD_LINE_MAX) return p;
  if (eq(line, "c3 ajuda")) p.cmd = Cmd::Help;
  else if (eq(line, "c3 estado")) p.cmd = Cmd::Status;
  else if (eq(line, "c3 mudo")) p.cmd = Cmd::Mute;
  else if (eq(line, "c3 volta")) p.cmd = Cmd::Resume;
  else if (eq(line, "c3 tarefa")) p.cmd = Cmd::TaskStall;
  else if (eq(line, "c3 trava")) p.cmd = Cmd::Freeze;
  else if (eq(line, "c3 trava1")) p.cmd = Cmd::FreezeHigh;
  else if (eq(line, "c3 trava wdt")) p.cmd = Cmd::FreezeWdt;
  else if (eq(line, "c3 dorme")) p.cmd = Cmd::Sleep;
  else if (n == 9 && std::strncmp(line, "c3 mudo ", 8) == 0 && line[8] >= '0' && line[8] <= '9') {
    const uint8_t v = static_cast<uint8_t>(line[8] - '0');
    if (v >= MUTE_BOOTS_MIN && v <= MUTE_BOOTS_MAX) {
      p.cmd = Cmd::MuteBoots;
      p.arg = v;
    }
  }
  return p;
}

inline bool needsConfirm(Cmd c) {
  switch (c) {
    case Cmd::Mute:
    case Cmd::MuteBoots:
    case Cmd::TaskStall:
    case Cmd::Freeze:
    case Cmd::FreezeHigh:
    case Cmd::FreezeWdt:
    case Cmd::Sleep:
      return true;
    default:
      return false;
  }
}

// Comandos que param a placa inteira: com a válvula aberta, a rega ficaria sem controle até o reset.
inline bool needsValveClosed(Cmd c) {
  return c == Cmd::Freeze || c == Cmd::FreezeHigh || c == Cmd::FreezeWdt || c == Cmd::Sleep;
}

inline bool confirmed(const char* line) { return line != nullptr && eq(line, CONFIRM_WORD); }

// Decisão final de executar (testada no PC): comando conhecido, confirmado quando precisa e válvula
// fechada quando precisa. valveOpen = válvula aberta OU rega ativa registrada.
inline bool mayRun(Cmd c, bool confirmedOk, bool valveOpen) {
  if (c == Cmd::Unknown) return false;
  if (needsConfirm(c) && !confirmedOk) return false;
  if (needsValveClosed(c) && valveOpen) return false;
  return true;
}

// Este boot nasce mudo? (valor da NVS lido no boot)
inline bool bootIsMute(uint8_t stored) { return stored >= MUTE_BOOTS_MIN && stored <= MUTE_BOOTS_MAX; }

// Boots mudos guardados na NVS: cada boot gasta 1; nunca passa do máximo, mesmo com a NVS adulterada.
inline uint8_t nextMuteBoots(uint8_t stored) {
  if (stored == 0) return 0;
  if (stored > MUTE_BOOTS_MAX) return 0;  // valor estranho: não fica mudo
  return static_cast<uint8_t>(stored - 1);
}

}  // namespace benchcli
