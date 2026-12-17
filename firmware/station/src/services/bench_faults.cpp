/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/services/bench_faults.cpp
 * REVISÃO: 2026-12-16 UTC (v5.35.0, FW-WDX-01: testes do supervisor C3 na bancada)
 * PROPÓSITO: Travamentos induzidos para provar o supervisor externo ESP32-C3. SÓ no build de bancada
 *            (AGROSMART_BENCH_FAULTS=1, gravado pela USB). No build de campo este arquivo compila vazio.
 *
 * Por que existe cada modo (o C3 só enxerga o D4; o que muda é QUEM deveria agir):
 *   c3 mudo      só o D4 para; a estação segue normal (inclusive a válvula: teste 9, reset com ela ABERTA)
 *   c3 mudo N    idem e os N boots seguintes já nascem mudos (teste 4: estação "morta", série de 3 e 1/h)
 *   c3 tarefa    a tarefa Sensors continua alimentando o watchdog de 120 s mas some do sinal de vida:
 *                o vigia interno NÃO percebe; o BeatGate percebe em 150 s e o C3 reinicia ~5 min depois
 *   c3 trava     os 2 núcleos parados com as interrupções desligadas e os watchdogs internos DESLIGADOS
 *                (o caso "erro que desligou o vigia interno"): só o C3 tira a placa daí, pelo EN
 *   c3 trava1    igual, mas espera o D4 estar em 1 (teste 12: a queda do D4 no reset não conta como vida)
 *   c3 trava wdt os 2 núcleos parados COM os watchdogs internos: o do ESP32 reinicia em < 1 s e o C3 não
 *                deve fazer nada (prova que o vigia interno age primeiro e o C3 não dá reset em dobro)
 *   c3 dorme     aviso de sono (WDX-SLEEP-01) + sono profundo de 3 min: o C3 deve dormir sem reiniciar
 *
 * Travas: comando exato + CONFIRMO em 30 s; travar/dormir só com a válvula fechada e sem rega ativa, e o
 * valveMutex fica preso até o fim (nenhum LIGAR entra no meio). Nenhum comando chega pela internet.
 * ===================================================================================
 */
#include "services/bench_faults.h"

#if AGROSMART_BENCH_FAULTS

#include <Arduino.h>
#include <Preferences.h>
#include <driver/gpio.h>
#include <esp_sleep.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <hal/wdt_hal.h>
#include <soc/rtc_cntl_struct.h>
#include <soc/timer_group_struct.h>
#include <stdio.h>
#include <string.h>

#include "config/board_pins.h"
#include "core/bench_cli.h"
#include "core/valve_controller.h"
#include "core/wdx_station.h"
#include "services/diagnostics_service.h"
#include "services/logger.h"
#include "services/wdx_link.h"
#include "tasks/rtos_sync.h"

// Marca procurada pelo tools/ota/release.ps1 (recusa assinar) e pelo CI (o build de campo NÃO pode ter).
extern "C" __attribute__((used)) const char kAgroBenchMarker[] = "AGROSMART_BUILD_DE_BANCADA_NAO_PUBLICAR";

namespace {

void say(const char* msg) {
  // Direto na serial além do log: o titular está olhando o monitor e precisa ver na hora.
  LOGW("[C3TESTE] %s", msg);
}

bool readLine(char* buf, size_t sz, uint32_t timeoutMs) {
  size_t n = 0;
  const uint32_t start = millis();
  for (;;) {
    while (Serial.available() > 0) {
      const int c = Serial.read();
      if (c < 0) break;
      if (c == '\r' || c == '\n') {
        if (n == 0) continue;  // \r\n ou linha vazia
        buf[n] = '\0';
        return true;
      }
      if (n + 1 < sz) buf[n++] = static_cast<char>(c);
      else n = sz;  // linha longa demais: vira "desconhecida"
    }
    if (timeoutMs != 0 && static_cast<uint32_t>(millis() - start) >= timeoutMs) {
      buf[0] = '\0';
      return false;
    }
    vTaskDelay(pdMS_TO_TICKS(50));
  }
}

bool valveLooksBusy() {
  bool st = false;
  uint32_t off = 0;
  valveReadStateAtomic(st, off);
  return st || g_activeCommandId[0] != '\0';
}

void printHelp() {
  Serial.println();
  Serial.println("==== BUILD DE BANCADA DO SUPERVISOR C3 (nao instalar no jardim) ====");
  Serial.println("c3 estado     sinal de vida, presencas das tarefas, estado do C3, valvula");
  Serial.println("c3 mudo       para so o sinal de vida no D4 (estacao continua normal)       [CONFIRMO]");
  Serial.println("c3 mudo N     idem e os proximos N boots (1 a 8) ja nascem mudos            [CONFIRMO]");
  Serial.println("c3 volta      desfaz mudo, tarefa e os boots mudos");
  Serial.println("c3 tarefa     tarefa Sensors 'presa' sem o watchdog interno perceber        [CONFIRMO]");
  Serial.println("c3 trava      os 2 nucleos parados, watchdogs internos DESLIGADOS (so o C3 salva)  [CONFIRMO, valvula fechada]");
  Serial.println("c3 trava1     igual, esperando o D4 em 1 (teste 12)                         [CONFIRMO, valvula fechada]");
  Serial.println("c3 trava wdt  os 2 nucleos parados COM watchdogs internos (eles agem em <1 s) [CONFIRMO, valvula fechada]");
  Serial.println("c3 dorme      aviso de sono ao C3 + sono profundo de 3 min                  [CONFIRMO, valvula fechada]");
  Serial.println("Anote o horario UTC de cada comando. Roteiro: docs/processo/roteiro-bancada-c3.md");
  Serial.println();
}

void printStatus() {
  char b[256];
  wdxBenchDescribe(b, sizeof(b));
  LOGW("[C3TESTE] %s", b);
  Preferences p;
  uint8_t mb = 0;
  if (p.begin(NVS_NS, true)) {
    mb = p.isKey(K_BENCH_MUTE) ? p.getUChar(K_BENCH_MUTE, 0) : 0;
    p.end();
  }
  LOGW("[C3TESTE] valvula=%s | boots mudos restantes=%u | tarefa presa=%s | reset deste boot=%s",
       valveLooksBusy() ? "ABERTA/rega ativa" : "fechada", static_cast<unsigned>(mb),
       (wdxBenchCheckInDropMask() != 0) ? "sim (sensors)" : "nao", g_resetReason);
}

void storeMuteBoots(uint8_t n) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (n == 0) p.remove(K_BENCH_MUTE);
  else p.putUChar(K_BENCH_MUTE, n);
  p.end();
}

// ---- parada total -------------------------------------------------------------------------------
void IRAM_ATTR spinForever() {
  for (;;) {
    __asm__ __volatile__("nop");
  }
}

void freezeCore0Task(void*) {
  portDISABLE_INTERRUPTS();
  spinForever();
}

void disableWatchdog(wdt_hal_context_t& c) {
  wdt_hal_write_protect_disable(&c);
  wdt_hal_disable(&c);
  wdt_hal_write_protect_enable(&c);
}

// O "erro que desligou o vigia interno": TWDT (MWDT0), watchdog de interrupção (MWDT1) e o do RTC.
// Sem isso o ESP32 se reiniciaria sozinho (o de interrupção em < 1 s) e o teste nunca chegaria ao C3.
void disableInternalWatchdogs() {
  wdt_hal_context_t twdt{};
  twdt.inst = WDT_MWDT0;
  twdt.mwdt_dev = &TIMERG0;
  disableWatchdog(twdt);
  wdt_hal_context_t iwdt{};
  iwdt.inst = WDT_MWDT1;
  iwdt.mwdt_dev = &TIMERG1;
  disableWatchdog(iwdt);
  wdt_hal_context_t rwdt{};
  rwdt.inst = WDT_RWDT;
  rwdt.rwdt_dev = &RTCCNTL;
  disableWatchdog(rwdt);
}

[[noreturn]] void freezeBothCores(bool keepWatchdogs) {
  if (!keepWatchdogs) disableInternalWatchdogs();
  // Esta tarefa está presa ao núcleo 1. Sobe para a prioridade máxima, para o núcleo 0 com a tarefa
  // auxiliar e depois para o próprio núcleo. Nada mais roda: nem o esp_timer (guarda da válvula, sinal de
  // vida), nem a rede. A válvula fica no nível FECHADO gravado antes (o pino mantém o último nível).
  vTaskPrioritySet(nullptr, configMAX_PRIORITIES - 1);
  xTaskCreatePinnedToCore(freezeCore0Task, "c3frz", 2048, nullptr, configMAX_PRIORITIES - 1, nullptr, 0);
  portDISABLE_INTERRUPTS();
  spinForever();
  for (;;) {
  }
}

// Trava o valveMutex (nenhum LIGAR entra) e confere a válvula fechada. Devolve false = cancelado.
bool lockValveClosed() {
  if (!lockSem(valveMutex, 2000)) {
    say("CANCELADO: valvula ocupada (mutex). Tente de novo.");
    return false;
  }
  bool st = false;
  uint32_t off = 0;
  valveReadStateAtomic(st, off);
  if (st || g_activeCommandId[0] != '\0') {
    unlockSem(valveMutex);
    say("CANCELADO: a valvula esta ABERTA ou ha rega ativa. Desligue e repita.");
    return false;
  }
  valvePinWrite(false);  // reforça o nível FECHADO no pino antes de parar
  return true;           // o mutex fica preso: a placa vai parar ou dormir
}

void runFreeze(benchcli::Cmd c) {
  if (!lockValveClosed()) return;
  const bool keepWdt = (c == benchcli::Cmd::FreezeWdt);
  if (c == benchcli::Cmd::FreezeHigh) {
    say("esperando o D4 chegar em 1 (ate 12 s)...");
    const uint32_t t0 = millis();
    while (wdxBenchD4Level() != 1 && static_cast<uint32_t>(millis() - t0) < benchcli::FREEZE_HIGH_WAIT_MS) {
      vTaskDelay(pdMS_TO_TICKS(20));
    }
    if (wdxBenchD4Level() != 1) say("o D4 nao chegou em 1 (tarefas atrasadas?): travando assim mesmo, com o D4 em 0");
  }
  if (keepWdt) {
    LOGE("[C3TESTE] TRAVANDO os 2 nucleos COM os watchdogs internos (D4=%u). Esperado: o ESP32 reinicia sozinho "
         "em < 1 s (reset_reason int_wdt) e o C3 NAO reinicia nada. Conta 1 travamento na serie do modo seguro.",
         static_cast<unsigned>(wdxBenchD4Level()));
  } else {
    LOGE("[C3TESTE] TRAVANDO os 2 nucleos SEM os watchdogs internos (D4=%u, valvula fechada). Esperado: nada "
         "mais neste monitor; o C3 da o reset pelo EN ~5 min depois da ULTIMA troca do D4 (anote a hora).",
         static_cast<unsigned>(wdxBenchD4Level()));
  }
  Serial.flush();
  delay(300);
  freezeBothCores(keepWdt);
}

void runSleep() {
  if (!lockValveClosed()) return;
  LOGE("[C3TESTE] AVISO DE SONO + sono profundo de %lu s (valvula fechada e presa no nivel fechado). Esperado: "
       "o C3 reconhece a rajada, desarma e dorme (sem reset). Volta sozinha; o C3 rearma depois de 3 trocas.",
       static_cast<unsigned long>(benchcli::SLEEP_TEST_S));
  Serial.flush();
  // A válvula fica FECHADA durante o sono: no sono profundo o pino perderia o nível sem a trava (hold).
  // valvePinInitSafe() solta a trava no próximo boot, já com o nível fechado gravado.
  gpio_hold_en(static_cast<gpio_num_t>(PIN_VALVE));
  gpio_deep_sleep_hold_en();
  wdxSleepNotice();
  esp_sleep_enable_timer_wakeup(static_cast<uint64_t>(benchcli::SLEEP_TEST_S) * 1000000ULL);
  Serial.flush();
  esp_deep_sleep_start();
}

void execute(const benchcli::Parsed& p) {
  using benchcli::Cmd;
  switch (p.cmd) {
    case Cmd::Help: printHelp(); break;
    case Cmd::Status: printStatus(); break;
    case Cmd::Mute:
      wdxBenchSetMuted(true);
      say("MUDO: o D4 parou. Esperado: o C3 reinicia a estacao ~300 s depois da ULTIMA troca do D4 (anote a hora).");
      break;
    case Cmd::MuteBoots: {
      storeMuteBoots(p.arg);
      wdxBenchSetMuted(true);
      char m[160];
      snprintf(m, sizeof(m), "MUDO por este e pelos proximos %u boots. 'c3 volta' desfaz. Esperado: 3 resets com >= 8 min "
               "entre eles, depois 1 por hora; nunca 4 em 60 min.", static_cast<unsigned>(p.arg));
      say(m);
      break;
    }
    case Cmd::Resume:
      wdxBenchSetMuted(false);
      wdxBenchSetCheckInDropMask(0);
      storeMuteBoots(0);
      say("VOLTOU: sinal de vida normal (o C3 considera a estacao viva depois de 3 trocas espacadas).");
      break;
    case Cmd::TaskStall:
      wdxBenchSetCheckInDropMask(static_cast<uint8_t>(1u << wdxst::T_SENSORS));
      say("TAREFA PRESA (sensors): o watchdog de 120 s NAO percebe. Esperado: D4 para em ate 150 s e o C3 reinicia "
          "~300 s depois da ultima troca.");
      break;
    case Cmd::Freeze:
    case Cmd::FreezeHigh:
    case Cmd::FreezeWdt: runFreeze(p.cmd); break;
    case Cmd::Sleep: runSleep(); break;
    case Cmd::Unknown: break;
  }
}

void cliTask(void*) {
  char line[benchcli::CMD_LINE_MAX + 2];
  vTaskDelay(pdMS_TO_TICKS(3000));
  printHelp();
  for (;;) {
    if (!readLine(line, sizeof(line), 0)) continue;
    const benchcli::Parsed p = benchcli::parse(line);
    if (p.cmd == benchcli::Cmd::Unknown) {
      if (strncmp(line, "c3", 2) == 0) say("comando desconhecido. Digite: c3 ajuda");
      continue;
    }
    LOGW("[C3TESTE] recebido: %s", line);
    bool ok = true;
    if (benchcli::needsConfirm(p.cmd)) {
      say("Digite CONFIRMO em ate 30 s (qualquer outra coisa cancela).");
      char c[benchcli::CMD_LINE_MAX + 2];
      ok = readLine(c, sizeof(c), benchcli::CONFIRM_TIMEOUT_MS) && benchcli::confirmed(c);
      if (!ok) {
        say("cancelado.");
        continue;
      }
    }
    if (!benchcli::mayRun(p.cmd, ok, false)) continue;
    execute(p);
  }
}

}  // namespace

void benchFaultsInit() {
  LOGE("[C3TESTE] %s: build de bancada v%s. Digite 'c3 ajuda' no monitor serial.", kAgroBenchMarker, FW_VERSION);
  Preferences p;
  uint8_t stored = 0;
  if (p.begin(NVS_NS, true)) {
    stored = p.isKey(K_BENCH_MUTE) ? p.getUChar(K_BENCH_MUTE, 0) : 0;
    p.end();
  }
  if (benchcli::bootIsMute(stored)) {
    wdxBenchSetMuted(true);
    storeMuteBoots(benchcli::nextMuteBoots(stored));
    LOGE("[C3TESTE] Este boot nasce MUDO (c3 mudo N): faltam %u boot(s) mudos depois deste. 'c3 volta' desfaz.",
         static_cast<unsigned>(benchcli::nextMuteBoots(stored)));
  } else if (stored != 0) {
    storeMuteBoots(0);  // valor fora da faixa: ignora e apaga
  }
  // Núcleo 1, prioridade 1, fora do watchdog e do sinal de vida (não é uma das 5 tarefas).
  xTaskCreatePinnedToCore(cliTask, "C3Teste", 4096, nullptr, 1, nullptr, 1);
}

#endif  // AGROSMART_BENCH_FAULTS
