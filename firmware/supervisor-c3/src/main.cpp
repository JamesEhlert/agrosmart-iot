// =====================================================================================
// AgroSmart V5 — supervisor externo ESP32-C3 SuperMini (HW-466AB) · sup 1.0.0 (14/12/2026)
// IDs: SUP-FW-01, WDX-SLEEP-01, SUP-BAT-01. Projeto: docs/hardware/supervisor-externo-c3.md § 7.
//
// Este arquivo só mexe em pinos, sono e relógio. As decisões ficam em include/core/ (C++ puro,
// testado no PC em test_host/). Regras que valem aqui:
//   - Wi-Fi e Bluetooth NUNCA são iniciados (nenhum cabeçalho de rádio é incluído; o CI confere);
//   - GPIO10 (EN da estação) só como ENTRADA solta ou DRENO ABERTO em 0 por 200 ms; nunca nível 1;
//   - o C3 não tem fio até a válvula: o pior que ele faz é reiniciar a estação, e reiniciar fecha a válvula.
// Dois builds (platformio.ini): "supermini" (jardim: sono leve, sem log) e "supermini-bancada"
// (sem sono leve, log pela USB do próprio C3).
// =====================================================================================
#include <Arduino.h>

#include "core/battery_judge.h"
#include "core/supervisor_core.h"
#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_sleep.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "protocolo/wdx_protocol.h"
#include "sup_config.h"

#ifndef SUP_VERSION
#define SUP_VERSION "0.0.0-dev"
#endif
#ifndef SUP_LIGHT_SLEEP
#define SUP_LIGHT_SLEEP 1
#endif
#ifndef SUP_LOG
#define SUP_LOG 0
#endif

#if SUP_LOG
#define SUPLOG(...)                                                       \
  do {                                                                    \
    const uint32_t _ms = millis();                                        \
    Serial.printf("[SUP] t=%lu.%03lus ", (unsigned long)(_ms / 1000UL),   \
                  (unsigned long)(_ms % 1000UL));                         \
    Serial.printf(__VA_ARGS__);                                           \
    Serial.print("\n");                                                   \
  } while (0)
#else
#define SUPLOG(...) \
  do {              \
  } while (0)
#endif

static constexpr gpio_num_t kPeer = static_cast<gpio_num_t>(supcfg::PIN_PEER_IN);
static constexpr gpio_num_t kBeat = static_cast<gpio_num_t>(supcfg::PIN_BEAT_OUT);
static constexpr gpio_num_t kEn = static_cast<gpio_num_t>(supcfg::PIN_EN_RESET);

RTC_NOINIT_ATTR static sup::Persist g_persist;  // sobrevive ao sono profundo; validado pela marca (magic)
static sup::Core g_core;
static sup::BatteryJudge g_bat;
static wdx::BeatPacer g_pacer;
static int g_peerLevel = 0;
static int g_beatLevel = 0;
static uint32_t g_nextBatMs = 0;

// ---------------------------------------------------------------- EN da estação (S3, S7)
static void enRelease() {
  gpio_set_direction(kEn, GPIO_MODE_INPUT);
  gpio_set_pull_mode(kEn, GPIO_FLOATING);
}

static void enPulse() {
  gpio_set_level(kEn, 0);                       // registrador em 0 ANTES de virar saída
  gpio_set_direction(kEn, GPIO_MODE_OUTPUT_OD); // dreno aberto: só puxa para 0 V
  delay(supcfg::RESET_PULSE_MS);
  enRelease();
}

static void configurePins() {
  gpio_config_t en = {};
  en.pin_bit_mask = 1ULL << supcfg::PIN_EN_RESET;
  en.mode = GPIO_MODE_INPUT;
  en.pull_up_en = GPIO_PULLUP_DISABLE;
  en.pull_down_en = GPIO_PULLDOWN_DISABLE;
  en.intr_type = GPIO_INTR_DISABLE;
  gpio_config(&en);  // 1º: o EN fica solto antes de qualquer outra coisa

  gpio_config_t in = en;
  in.pin_bit_mask = 1ULL << supcfg::PIN_PEER_IN;  // R2 47 kΩ externo faz o pull-down
  gpio_config(&in);

  gpio_config_t out = en;
  out.pin_bit_mask = 1ULL << supcfg::PIN_BEAT_OUT;
  out.mode = GPIO_MODE_OUTPUT;
  gpio_config(&out);
  gpio_set_level(kBeat, 0);

#if SOC_GPIO_SUPPORT_SLP_SWITCH
  // No sono leve o C3 pode trocar a configuração dos pinos: aqui eles ficam como no laço normal
  // (senão o GPIO1 viraria entrada e a estação veria trocas falsas no D13).
  gpio_sleep_sel_dis(kPeer);
  gpio_sleep_sel_dis(kBeat);
  gpio_sleep_sel_dis(kEn);
#endif
}

// ---------------------------------------------------------------- bateria (SUP-BAT-01)
static uint32_t readCellMv() {
  uint32_t s[9];
  for (int i = 0; i < 9; ++i) s[i] = analogReadMilliVolts(supcfg::PIN_VBAT_ADC);
  return sup::cellMvFromPin(sup::medianOf(s, 9));
}

static void sampleBattery(uint32_t now) {
  g_bat.sample(readCellMv());
  g_nextBatMs = now + supcfg::BAT_PERIOD_MS;
}

// ---------------------------------------------------------------- watchdog do próprio C3
static void configureWatchdog() {
#if ESP_IDF_VERSION_MAJOR >= 5
  esp_task_wdt_config_t cfg = {};
  cfg.timeout_ms = supcfg::TWDT_S * 1000UL;
  cfg.idle_core_mask = 0;
  cfg.trigger_panic = true;
  esp_err_t err = esp_task_wdt_reconfigure(&cfg);
  if (err == ESP_ERR_INVALID_STATE) err = esp_task_wdt_init(&cfg);
  (void)err;
#else
  esp_task_wdt_init(supcfg::TWDT_S, true);  // ESP-IDF 4.4: também reconfigura se já iniciado
#endif
  esp_task_wdt_add(nullptr);  // vigia a tarefa do laço
}

// ---------------------------------------------------------------- sono profundo (WDX-SLEEP-01)
[[noreturn]] static void goDeepSleep() {
  const bool peerHigh = gpio_get_level(kPeer) == 1;
  const sup::SleepPlan plan = sup::planSleep(peerHigh, g_bat.view());
  SUPLOG("sleep why=%s wake_gpio=%d wake_timer_s=%lu cell_mv=%lu valid=%d",
         sup::sleepWhyName(g_core.sleepWhy()), plan.wake_gpio_high ? 1 : 0,
         (unsigned long)plan.timer_s, (unsigned long)g_bat.view().mv, g_bat.view().valid ? 1 : 0);
  enRelease();
  gpio_set_direction(kBeat, GPIO_MODE_INPUT);  // solto: o R4 da estação leva o D13 a 0
  esp_sleep_disable_wakeup_source(ESP_SLEEP_WAKEUP_ALL);
  gpio_wakeup_disable(kPeer);
  if (plan.wake_gpio_high) esp_deep_sleep_enable_gpio_wakeup(1ULL << supcfg::PIN_PEER_IN, ESP_GPIO_WAKEUP_GPIO_HIGH);
  if (plan.wake_timer) esp_sleep_enable_timer_wakeup(static_cast<uint64_t>(plan.timer_s) * 1000000ULL);
#if SUP_LOG
  Serial.flush();
#endif
  esp_deep_sleep_start();
}

static sup::Boot bootKind() {
  switch (esp_sleep_get_wakeup_cause()) {
    case ESP_SLEEP_WAKEUP_GPIO: return sup::Boot::WakeGpio;
    case ESP_SLEEP_WAKEUP_TIMER: return sup::Boot::WakeTimer;
    default: return sup::Boot::PowerOn;
  }
}

[[maybe_unused]] static const char* bootName(sup::Boot b) {
  switch (b) {
    case sup::Boot::PowerOn: return "poweron";
    case sup::Boot::WakeGpio: return "wake_gpio";
    case sup::Boot::WakeTimer: return "wake_timer";
  }
  return "?";
}

static void drainEvents(uint32_t now) {
  for (sup::Ev e = g_core.popEvent(); e != sup::Ev::None; e = g_core.popEvent()) {
    SUPLOG("%s series=%u window=%u resets_total=%lu cell_mv=%lu", sup::evName(e), g_core.series(),
           g_core.resetsInWindow(now), (unsigned long)g_core.persist().resets_total,
           (unsigned long)g_bat.view().mv);
  }
  (void)now;
}

void setup() {
  configurePins();  // EN solto é a 1ª coisa que o C3 faz
  setCpuFrequencyMhz(80);
#if SUP_LOG
  Serial.begin(115200);
  delay(300);
#endif
  configureWatchdog();
  analogSetPinAttenuation(supcfg::PIN_VBAT_ADC, ADC_11db);

  const sup::Boot boot = bootKind();
  const uint32_t now = millis();
  sampleBattery(now);
  g_core.begin(now, boot, g_persist, g_bat.view());
  g_peerLevel = gpio_get_level(kPeer);
  SUPLOG("AgroSmart supervisor C3 sup %s protocolo %lu boot=%s reset_reason=%d cell_mv=%lu valid=%d mode=%u",
         SUP_VERSION, (unsigned long)wdx::PROTOCOL_VERSION, bootName(boot), (int)esp_reset_reason(),
         (unsigned long)g_bat.view().mv, g_bat.view().valid ? 1 : 0, (unsigned)g_core.mode());
}

void loop() {
  esp_task_wdt_reset();
  const uint32_t now = millis();

  const int level = gpio_get_level(kPeer);
  if (level != g_peerLevel) {
    g_peerLevel = level;
    g_core.onEdge(now);
  }
  if (wdx::reached(now, g_nextBatMs)) sampleBattery(now);

  const sup::Act act = g_core.tick(now, g_bat.view());
  drainEvents(now);
  if (act == sup::Act::Reset) {
    enPulse();
  } else if (act == sup::Act::Sleep) {
    goDeepSleep();
  }

  if (g_pacer.due(now, g_core.announcing(now))) {
    g_beatLevel ^= 1;
    gpio_set_level(kBeat, g_beatLevel);
  }

#if SUP_LIGHT_SLEEP
  // Sono leve até a próxima volta; a troca do GPIO3 acorda antes (nível oposto ao atual, então uma troca
  // que acontecer entre a leitura acima e o sono acorda na hora: nenhuma se perde).
  gpio_wakeup_enable(kPeer, g_peerLevel ? GPIO_INTR_LOW_LEVEL : GPIO_INTR_HIGH_LEVEL);
  esp_sleep_enable_gpio_wakeup();
  esp_sleep_enable_timer_wakeup(static_cast<uint64_t>(supcfg::TICK_MS) * 1000ULL);
  esp_light_sleep_start();
#else
  delay(supcfg::POLL_MS);
#endif
}
