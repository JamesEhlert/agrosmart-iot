/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/services/wdx_link.cpp
 * REVISÃO: 2026-12-16 UTC (v5.35.0, FW-WDX-01: lado da estação do supervisor externo ESP32-C3)
 * PROPÓSITO: Pinos, relógio, NVS e telemetria do sinal de vida. Regras em core/wdx_station.h.
 *   - esp_timer de 250 ms (ESP_TIMER_TASK, sem log nem Flash dentro): tick da classe Station, grava o D4.
 *   - Presença das tarefas: wdtFeedAndCheckIn() ao lado de cada alimentação do watchdog de 120 s.
 *   - sys.wdx_n: a tarefa Net grava na NVS 1x por anúncio de reset do C3 (nunca dentro do esp_timer).
 * ===================================================================================
 */
#include "services/wdx_link.h"

#include <Arduino.h>
#include <Preferences.h>
#include <atomic>
#include <esp_timer.h>
#ifdef ESP32
#include <esp_task_wdt.h>
#endif
#include <stdio.h>

#include "config/app_config.h"
#include "config/board_pins.h"
#include "core/wdx_station.h"
#include "services/logger.h"
#include "tasks/rtos_sync.h"

namespace {

wdxst::Station s_station(WDX_ENABLED != 0);
portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
esp_timer_handle_t s_timer = nullptr;
std::atomic<bool> s_started{false};

std::atomic<uint8_t> s_peer{static_cast<uint8_t>(WDX_ENABLED ? wdx::Peer::Absent : wdx::Peer::Off)};
std::atomic<uint32_t> s_resetEventsRam{0};  // anúncios vistos neste boot (o tick soma)
uint32_t s_wdxNnvs = 0;                       // valor gravado na NVS (só a tarefa Net mexe depois do init)
std::atomic<uint32_t> s_wdxNpub{0};           // o que vai para a telemetria
uint32_t s_resetEventsPersisted = 0;          // quantos anúncios deste boot já foram para a NVS
uint8_t s_lastLoggedPeer = 0xFF;
uint32_t s_lastWindowEdges = 0;

#if AGROSMART_BENCH_FAULTS
std::atomic<uint8_t> s_dropMask{0};
#endif

uint8_t taskIdOfCurrent() {
  const TaskHandle_t me = xTaskGetCurrentTaskHandle();
  if (me == nullptr) return wdxst::T_COUNT;
  if (me == g_taskValve) return wdxst::T_VALVE;
  if (me == g_taskSensors) return wdxst::T_SENSORS;
  if (me == g_taskNet) return wdxst::T_NET;
  if (me == g_taskDisplay) return wdxst::T_DISPLAY;
  if (me == g_taskButtons) return wdxst::T_BUTTONS;
  return wdxst::T_COUNT;
}

void checkIn(uint8_t id) {
  if (id >= wdxst::T_COUNT) return;
#if AGROSMART_BENCH_FAULTS
  if (s_dropMask.load() & (1u << id)) return;  // c3 tarefa: a tarefa "presa" segue alimentando o watchdog
#endif
  const uint32_t now = msNow();
  portENTER_CRITICAL(&s_mux);
  s_station.checkIn(id, now);
  portEXIT_CRITICAL(&s_mux);
}

void onTick(void*) {
  const uint32_t now = msNow();
#if !ENABLE_OLED
  // Sem display não existe a tarefa Display: ela não pode segurar o sinal de vida.
  portENTER_CRITICAL(&s_mux);
  s_station.checkIn(wdxst::T_DISPLAY, now);
  portEXIT_CRITICAL(&s_mux);
#endif
  const uint8_t d13 = static_cast<uint8_t>(digitalRead(PIN_WDX_PEER_IN) == HIGH ? 1 : 0);
  wdxst::TickOut o;
  portENTER_CRITICAL(&s_mux);
  o = s_station.tick(now, d13);
  if (o.windowClosed) s_lastWindowEdges = s_station.lastWindowEdges();
  portEXIT_CRITICAL(&s_mux);
  if (o.d4Changed) digitalWrite(PIN_WDX_BEAT_OUT, o.d4Level ? HIGH : LOW);
  s_peer.store(static_cast<uint8_t>(o.peer));
  if (o.resetEvent) s_resetEventsRam++;
}

}  // namespace

void wdxInit() {
  // D4 em 0 desde já (o C3 só arma depois de 3 trocas espaçadas: o boot nunca arma nada sozinho).
  digitalWrite(PIN_WDX_BEAT_OUT, LOW);
  pinMode(PIN_WDX_BEAT_OUT, OUTPUT);
  digitalWrite(PIN_WDX_BEAT_OUT, LOW);
  pinMode(PIN_WDX_PEER_IN, INPUT_PULLDOWN);

  Preferences p;
  if (p.begin(NVS_NS, true)) {
    s_wdxNnvs = p.isKey(K_WDX_N) ? p.getUInt(K_WDX_N, 0) : 0;
    p.end();
  }
  s_wdxNpub.store(s_wdxNnvs);

#if !WDX_ENABLED
  LOGW("[WDX] Supervisor externo DESLIGADO neste build (WDX_ENABLED=0): D4 parado em 0 V, sys.wdx=off.");
  return;
#else
  esp_timer_create_args_t args{};
  args.callback = &onTick;
  args.arg = nullptr;
  args.dispatch_method = ESP_TIMER_TASK;
  args.name = "wdx";
  esp_err_t err = esp_timer_create(&args, &s_timer);
  if (err == ESP_OK) err = esp_timer_start_periodic(s_timer, static_cast<uint64_t>(wdxst::TICK_MS) * 1000ULL);
  if (err == ESP_OK) {
    s_started.store(true);
    LOGI("[WDX] Sinal de vida para o supervisor C3: D4 troca a cada %lu s com as %u tarefas vivas (prazo %lu s); "
         "C3 lido no D13 (janela %lu s). Protocolo v%lu. sys.wdx_n=%lu.",
         static_cast<unsigned long>(wdx::STATION_BEAT_MS / 1000UL), static_cast<unsigned>(wdxst::T_COUNT),
         static_cast<unsigned long>(wdx::STATION_CHECKIN_MAX_AGE_MS / 1000UL),
         static_cast<unsigned long>(wdx::PEER_WINDOW_MS / 1000UL),
         static_cast<unsigned long>(wdx::PROTOCOL_VERSION), static_cast<unsigned long>(s_wdxNnvs));
  } else {
    // Sem o relógio o D4 fica parado: com o C3 ligado, ele reinicia a estação em ~5 min (fecha a válvula).
    LOGE("[WDX] Falha ao criar o relógio do sinal de vida (err=%d): D4 parado.", static_cast<int>(err));
  }
#endif
}

void wdtFeedAndCheckIn() {
#ifdef ESP32
  esp_task_wdt_reset();
#endif
  checkIn(taskIdOfCurrent());
}

void wdxNetTick(uint32_t nowMs) {
  (void)nowMs;
  const uint32_t seen = s_resetEventsRam.load();
  if (seen != s_resetEventsPersisted) {
    const uint32_t add = seen - s_resetEventsPersisted;
    s_resetEventsPersisted = seen;
    s_wdxNnvs += add;
    s_wdxNpub.store(s_wdxNnvs);
    Preferences p;
    if (p.begin(NVS_NS, false)) {
      p.putUInt(K_WDX_N, s_wdxNnvs);
      p.end();
    }
    LOGW("[WDX] O supervisor C3 anunciou que REINICIOU esta estação (sys.wdx=reset, sys.wdx_n=%lu). "
         "Motivo provável: sinal de vida parado por 5 min (tarefa travada ou placa parada).",
         static_cast<unsigned long>(s_wdxNnvs));
  }
  const uint8_t peer = s_peer.load();
  if (peer != s_lastLoggedPeer) {
    const bool first = (s_lastLoggedPeer == 0xFF);
    s_lastLoggedPeer = peer;
    const wdx::Peer pp = static_cast<wdx::Peer>(peer);
    if (pp == wdx::Peer::Ok) {
      LOGM("[WDX] Supervisor C3 presente (sys.wdx=ok, %lu trocas no último minuto).",
           static_cast<unsigned long>(s_lastWindowEdges));
    } else if (pp == wdx::Peer::Absent) {
      // Sem o C3 montado este é o estado normal: só informa (a estação nunca reinicia o C3).
      if (first) LOGI("[WDX] Supervisor C3 ainda não visto no D13 (sys.wdx=absent).");
      else LOGW("[WDX] Supervisor C3 sumiu do D13 há 2 min (sys.wdx=absent): fio solto, C3 sem energia ou dormindo.");
    } else if (pp == wdx::Peer::Irregular) {
      LOGW("[WDX] Sinal do supervisor C3 irregular (%lu trocas/min; esperado 3 a 9): ruído ou C3 reiniciando.",
           static_cast<unsigned long>(s_lastWindowEdges));
    } else if (pp == wdx::Peer::Reset) {
      LOGM("[WDX] Supervisor C3 em anúncio de reset (troca a cada 2 s por 15 min).");
    }
  }
}

const char* wdxPeerName() {
  return wdx::peerName(static_cast<wdx::Peer>(s_peer.load()));
}

uint32_t wdxResetCount() { return s_wdxNpub.load(); }

void wdxSleepNotice() {
  if (s_timer != nullptr) esp_timer_stop(s_timer);  // nada mais mexe no D4 depois daqui
  s_started.store(false);
  for (uint8_t i = 0; i < wdxst::SLEEP_NOTICE_STEPS; ++i) {
    digitalWrite(PIN_WDX_BEAT_OUT, wdxst::sleepNoticeLevel(i) ? HIGH : LOW);
    delay(wdx::SLEEP_BURST_STEP_MS);
  }
  digitalWrite(PIN_WDX_BEAT_OUT, LOW);
  delay(wdx::SLEEP_BURST_TAIL_MS);
  pinMode(PIN_WDX_BEAT_OUT, INPUT);  // solto: o 47 kΩ do lado do C3 segura em 0 durante o sono
}

#if AGROSMART_BENCH_FAULTS
void wdxBenchSetMuted(bool muted) {
  portENTER_CRITICAL(&s_mux);
  s_station.setMuted(muted);
  portEXIT_CRITICAL(&s_mux);
}

bool wdxBenchMuted() {
  portENTER_CRITICAL(&s_mux);
  const bool m = s_station.muted();
  portEXIT_CRITICAL(&s_mux);
  return m;
}

void wdxBenchSetCheckInDropMask(uint8_t m) { s_dropMask.store(m); }
uint8_t wdxBenchCheckInDropMask() { return s_dropMask.load(); }

uint8_t wdxBenchD4Level() {
  portENTER_CRITICAL(&s_mux);
  const uint8_t l = s_station.d4Level();
  portEXIT_CRITICAL(&s_mux);
  return l;
}

void wdxBenchDescribe(char* out, size_t outSz) {
  const uint32_t now = msNow();
  uint32_t age[wdxst::T_COUNT];
  bool healthy, muted;
  uint8_t d4;
  uint32_t edges;
  portENTER_CRITICAL(&s_mux);
  for (uint8_t i = 0; i < wdxst::T_COUNT; ++i) age[i] = s_station.ageMs(i, now);
  healthy = s_station.tasksHealthy(now);
  muted = s_station.muted();
  d4 = s_station.d4Level();
  edges = s_station.edgesInWindow();
  portEXIT_CRITICAL(&s_mux);
  int n = snprintf(out, outSz, "D4=%u %s | tarefas %s | C3=%s (D13 agora=%d, trocas na janela=%lu, ultima janela=%lu) | wdx_n=%lu | presencas(s):",
                   static_cast<unsigned>(d4), muted ? "MUDO" : (s_started.load() ? "trocando" : "PARADO"),
                   healthy ? "ok" : "ATRASADAS", wdxPeerName(), digitalRead(PIN_WDX_PEER_IN) == HIGH ? 1 : 0,
                   static_cast<unsigned long>(edges), static_cast<unsigned long>(s_lastWindowEdges),
                   static_cast<unsigned long>(s_wdxNpub.load()));
  for (uint8_t i = 0; i < wdxst::T_COUNT && n > 0 && static_cast<size_t>(n) < outSz; ++i) {
    if (age[i] == UINT32_MAX) {
      n += snprintf(out + n, outSz - static_cast<size_t>(n), " %s=nunca", wdxst::taskName(i));
    } else {
      n += snprintf(out + n, outSz - static_cast<size_t>(n), " %s=%lu", wdxst::taskName(i),
                    static_cast<unsigned long>(age[i] / 1000UL));
    }
  }
}
#endif
