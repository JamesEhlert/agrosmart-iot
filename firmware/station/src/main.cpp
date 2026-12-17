/**
 * ===================================================================================
 * NOME DO PROJETO: AGROSMART PRECISION SYSTEM (AgroSmart Precision IoT V5)
 * ARQUIVO: firmware/src/main.cpp
 * RESPONSÁVEL PELA ALTERAÇÃO: Revisão de Segurança (Fase 3 / Parte B — v5.24.0)
 * ÚLTIMA ATUALIZAÇÃO: 2026-11-22 UTC
 * VERSÃO DO FIRMWARE: 5.24.0 (OTA Assinado ECDSA P-256 + Anti-Downgrade + Self-Test Robusto)
 * CHANGELOG 2026-12-16 (v5.35.0, supervisor externo ESP32-C3):
 * - FW-WDX-01: wdxInit() depois de criar as tarefas (sinal de vida no D4 só com as 5 tarefas vivas; C3 lido
 *   no D13; sys.wdx). Build de bancada (AGROSMART_BENCH_FAULTS=1): benchFaultsInit() com os comandos "c3 ..."
 *   do monitor serial e aviso em vermelho no boot.
 * CHANGELOG 2026-12-14 (v5.34.0, caixa-preta e logs):
 * - FW-BLACKBOX-02: bbBootInit() logo depois do Serial.begin, antes de qualquer log (confere a memória
 *   RTC: anel da caixa-preta e intenção de reinício; energia ligada = zera).
 * - FW-LOG-RBINTENT-01: bbLogBootSummary() diz o reset E a intenção do boot anterior; o motivo vai para
 *   sys.rb_why quando a NVS não tem um deste boot (bbFillRbWhy).
 * - FW-LOG-FMT-01: o relógio do log é acertado pelo DS3231 válido (logClockSetUtcMs).
 * - FW-LOG-MARK-01: banner do boot e "[BOOT] Todas as tasks" viram marco (LOGM).
 * CHANGELOG 2026-12-12 (v5.33.0 "de campo"):
 * - FW-OTA-PROB-01: otaProbationOnBoot() logo depois do contador de travamentos (volta para a versão
 *   anterior se a nova travar 3 vezes nas 24 h depois de aprovada).
 * - FW-SURVIVAL-01: no modo seguro por travamentos o cartão não é montado no boot.
 * - FW-WIFI-PS-01: Wi-Fi sem economia de energia (WIFI_POWER_SAVE=0).
 * CHANGELOG 2026-12-10 (v5.32.1, FW-CORE-01 — bancada):
 * - Compilada no núcleo 2.0.17 (o 3.3.12 deixou ~25 KB a menos de RAM e reiniciou por mem_frag).
 *   O código continua igual nos dois núcleos; o 3.3.12 segue compilando no CI (env -core3).
 * CHANGELOG 2026-12-10 (v5.32.0, FW-CORE-01 — núcleo Arduino ESP32 2.0.17 -> 3.3.x):
 * - Watchdog de tarefas configurado nos dois núcleos (configureTaskWatchdog): no ESP-IDF 5.x o
 *   watchdog já nasce iniciado e esp_task_wdt_init() recusa uma 2ª chamada; agora reconfigura
 *   com o mesmo prazo (120 s) e o mesmo pânico. O resultado vai para o log.
 * - FW-SBOM-01: log [CORE] com as versões do Arduino, do ESP-IDF e do Mbed TLS no boot.
 * - Build falha se o núcleo vier sem rollback de partição (o OTA depende dele).
 * CHANGELOG 2026-12-08 (v5.31.0):
 * - SENS-01: barômetro BMP280 iniciado no boot (com prazo), ao lado do AHT20.
 * - FW-MEM-6: guarda o handle de cada task para medir a pilha mínima livre (sys.stk).
 * CHANGELOG 2026-12-07 (v5.29.1):
 * - FW-04: `initCrashLoopGuard()` logo no início (conta travamentos mesmo que o próximo
 *   aconteça antes do resto do setup); em modo seguro pula a migração de CSV antigos.
 * - FW-02: `i2cBusInit()` anota quem respondeu no barramento; AHT iniciado com prazo.
 * CHANGELOG 2026-12-06 (v5.28.1):
 * - Cartão: `sdInitBoot()` (novas tentativas com espera crescente) e migração única
 *   `sdMigrateLegacyCsvOnce()` (se o boot não montar, a auto-recuperação migra depois).
 * - OTA: `otaLoadBootJobIfAny()` recupera da NVS o job que pediu reboot por falta de memória.
 * CHANGELOG 2026-12-06 (v5.28.0):
 * - Depois do reconcile da fila, `sdMigrateLegacyCsv()` move os CSV antigos da raiz do
 *   cartão para /historico/AAAA/MM/ (só move; nada é apagado; até 20 s por boot).
 * CHANGELOG 2026-11-24 (v5.27.0):
 * - `localControlsInit()` (botões GPIO27/GPIO25 + padrão do display) antes das tasks e
 *   task "Buttons" (prioridade 3, ciclo de 20 ms).
 * CHANGELOG 2026-11-23 (v5.25.0 (Fase 3B)):
 * - Inicialização segura da válvula via `valvePinInitSafe()` (GPIO26 + LED GPIO2).
 * - Cria a guarda independente da válvula (`valveGuardInit()`).
 * - Partição só é aprovada após 90s contínuos de MQTT (`otaObservationTick`).
 * CHANGELOG 2026-11-22 (v5.24.0):
 * - Define `verifyRollbackLater() = true` para manter a partição em PENDING_VERIFY
 *   até a aprovação local de 15s (`approveHardwarePartitionIfStable`).
 * ===================================================================================
 *
 * ARQUITETURA MODULAR (5 CAMADAS):
 * - Camada 1 (config/)  : board_pins.h, app_config.h, system_types.h
 * - Camada 2 (core/)    : durable_ack.h, ack_outbox, time_math, config_validator,
 *                         valve_controller, command_parser
 * - Camada 3 (hal/)     : sensor_drivers, rtc_time_service, nvs_store,
 *                         sd_telemetry_wal, oled_display
 * - Camada 4 (services/): logger, diagnostics_service, mqtt_link, ota_manager
 * - Camada 5 (tasks/)   : rtos_sync, task_valve_control (Prio 4), task_sensors (Prio 3),
 *                         task_network_storage (Prio 2), task_display (Prio 1)
 * ===================================================================================
 */

#include "config/board_pins.h"
#include "config/app_config.h"
#include "config/system_types.h"
#include "core/ack_outbox.h"
#include "core/time_math.h"
#include "core/valve_controller.h"
#include "hal/sensor_drivers.h"
#include "hal/rtc_time_service.h"
#include "hal/nvs_store.h"
#include "hal/sd_telemetry_wal.h"
#include "hal/oled_display.h"
#include "hal/i2c_bus.h"
#include "services/logger.h"
#include "services/blackbox.h"
#include "services/diagnostics_service.h"
#include "services/local_controls.h"
#include "services/ota_manager.h"
#include "services/ota_signature.h"
#include "services/wdx_link.h"
#if AGROSMART_BENCH_FAULTS
#include "services/bench_faults.h"
#endif
#include "tasks/rtos_sync.h"
#include "tasks/task_valve_control.h"
#include "tasks/task_sensors.h"
#include "tasks/task_network_storage.h"
#include "tasks/task_display.h"

#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <esp_task_wdt.h>
#include <esp_idf_version.h>
#include <esp_arduino_version.h>
#include <mbedtls/version.h>
#include <sdkconfig.h>

// v5.32.0 (FW-CORE-01): o OTA assinado depende do rollback de partição (verifyRollbackLater,
// observação de 90 s, ota_rbwhy). Um núcleo sem ele compilaria e perderia a volta automática.
#if defined(ESP32) && !defined(CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE) && !defined(CONFIG_APP_ROLLBACK_ENABLE)
  #error "Nucleo sem CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE: o rollback do OTA nao funcionaria."
#endif

#if __has_include("secrets.h")
  #include "secrets.h"
#else
  #error "secrets.h não encontrado. Garanta que está em firmware/include/secrets.h"
#endif

// Core Arduino ESP32 2.0.17 (esp32-hal-misc.c L207-231) aprovaria a imagem antes
// do setup() se retornasse false. Retornando true, a partição permanece em
// ESP_OTA_IMG_PENDING_VERIFY e o bootloader volta sozinho se houver reset
// (crash/WDT/queda de energia) antes da observação de 90s contínuos de MQTT
// (otaObservationTick -> approveHardwarePartitionIfStable).
extern "C" bool verifyRollbackLater() {
  return true;
}

// v5.32.0 (FW-CORE-01): watchdog de tarefas com 120 s e pânico (reinício) nos dois núcleos.
// ESP-IDF 4.4 (núcleo 2.0.17): esp_task_wdt_init(prazo, pânico) também reconfigura se já iniciado.
// ESP-IDF 5.x (núcleo 3.3.x): recebe uma estrutura e recusa uma 2ª inicialização (o núcleo já
// inicia o watchdog no boot), então reconfigura; vigia a tarefa ociosa só nos núcleos (CPUs) que a
// configuração do ESP-IDF já vigiava, como antes.
static esp_err_t configureTaskWatchdog() {
#if ESP_IDF_VERSION_MAJOR >= 5
  esp_task_wdt_config_t cfg = {};
  cfg.timeout_ms = WDT_TIMEOUT_SEC * 1000UL;
  cfg.idle_core_mask = 0;
#if defined(CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0)
  cfg.idle_core_mask |= (1U << 0);
#endif
#if defined(CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU1)
  cfg.idle_core_mask |= (1U << 1);
#endif
  cfg.trigger_panic = true;
  esp_err_t err = esp_task_wdt_reconfigure(&cfg);
  if (err == ESP_ERR_INVALID_STATE) err = esp_task_wdt_init(&cfg);  // núcleo sem watchdog iniciado
  return err;
#else
  return esp_task_wdt_init(WDT_TIMEOUT_SEC, true);
#endif
}

void setup() {
  // Fail-Safe físico imediato: grava nível FECHADO antes de configurar a saída
  valvePinInitSafe();

  Serial.begin(115200);
  delay(800);
  // v5.34.0 (FW-BLACKBOX-02): antes da 1a linha de log (o logger alimenta o anel da memória RTC).
  // v5.34.1 (FW-LOG-ENRESET-01): no ESP32 clássico o botão EN também dá POWERON (zera o anel, como tirar da tomada).
  bbBootInit(esp_reset_reason() == ESP_RST_POWERON);

#ifdef ESP32
  const esp_err_t wdtErr = configureTaskWatchdog();
#endif

  initRtosSyncPrimitives();
  valveGuardInit();
  initCrashLoopGuard();  // v5.29.1 (FW-04): antes de qualquer periférico
  otaProbationOnBoot();  // v5.33.0 (FW-OTA-PROB-01): pode voltar para a versão anterior e reiniciar

  Serial.println();
  LOGM("[BOOT] === AGROSMART V%s (AUTO-HEALING SUPERVISOR + FAST VALVE ACK + WAL SD + CAIXA-PRETA) INICIANDO ===",
       FW_VERSION);
#ifdef ESP32
  // v5.32.0 (FW-SBOM-01): o que vai dentro do firmware, para conferir CVEs do núcleo pelo log.
  LOGI("[CORE] Arduino ESP32 %d.%d.%d | ESP-IDF %s | Mbed TLS %s",
       ESP_ARDUINO_VERSION_MAJOR, ESP_ARDUINO_VERSION_MINOR, ESP_ARDUINO_VERSION_PATCH,
       esp_get_idf_version(), MBEDTLS_VERSION_STRING);
  if (wdtErr == ESP_OK) {
    LOGI("[WDT] Watchdog de tarefas: %lu s, reinicia a placa se uma tarefa travar.",
         static_cast<unsigned long>(WDT_TIMEOUT_SEC));
  } else {
    LOGE("[WDT] Falha ao configurar o watchdog de tarefas (err=0x%x): o guarda da válvula continua ativo.",
         static_cast<unsigned>(wdtErr));
  }
#endif
#if AGROSMART_BENCH_FAULTS
  LOGE("[TESTE] BUILD DE BANCADA DO SUPERVISOR C3 (v%s): comandos \"c3 ...\" no monitor serial simulam travamentos. "
       "NAO instalar no jardim; volta ao campo pelo OTA da versao assinada.", FW_VERSION);
#endif
#if FIELD_TEST_CRASH_AFTER_S > 0
  LOGE("[TESTE] BUILD DE BANCADA: trava sozinha depois de %lu s ligada. NAO instalar no jardim.",
       static_cast<unsigned long>(FIELD_TEST_CRASH_AFTER_S));
#endif
  otaSignatureSelfTest();  // v5.32.0 (FW-CORE-01): verificador do OTA conferido no núcleo em uso

  buildMqttTopics();

  analogReadResolution(12);
  pinMode(PIN_SOLO, INPUT);
  pinMode(PIN_CHUVA, INPUT);
  pinMode(PIN_LUZ, INPUT);
  pinMode(PIN_UV, INPUT);
  // SOIL-DIAG-01: atenuação de 11 dB explícita por pino (era o padrão implícito do núcleo; os
  // limites 100..4080 e as calibrações gravadas dependem dela). Mesmo valor de antes.
  analogSetPinAttenuation(PIN_SOLO, ADC_11db);
  analogSetPinAttenuation(PIN_CHUVA, ADC_11db);
  analogSetPinAttenuation(PIN_LUZ, ADC_11db);
  analogSetPinAttenuation(PIN_UV, ADC_11db);

  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  i2cBusInit();  // v5.29.1 (FW-02): quem respondeu no boot passa a ser vigiado

#if ENABLE_OLED
  if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    LOGE("[OLED] Falhou iniciar");
  } else {
    display.clearDisplay();
    display.display();
  }
#endif

  g_rtcOk = rtc.begin();
  if (!g_rtcOk) {
    LOGE("[RTC] Falhou iniciar (usando fallback NTP POSIX quando Wi-Fi conectar)");
  } else {
    DateTime rtcNow = rtc.now();
    if (isValidEpoch(rtcNow.unixtime())) {
      g_timeSynced = true;
      logClockSetUtcMs(static_cast<uint64_t>(rtcNow.unixtime()) * 1000ULL);  // v5.34.0 (FW-LOG-FMT-01)
      LOGI("[RTC] Relógio físico DS3231 válido (%04d-%02d-%02d %02d:%02d:%02d UTC).",
           rtcNow.year(), rtcNow.month(), rtcNow.day(),
           rtcNow.hour(), rtcNow.minute(), rtcNow.second());
    }
  }

  if (lockSem(i2cMutex, I2C_MUTEX_WAIT_MS)) {  // v5.29.1 (FW-I2C-2): AHT com prazo
    g_ahtOk = ahtBeginLocked();
    g_bmpOk = bmpBeginLocked();  // v5.31.0 (SENS-01)
    unlockSem(i2cMutex);
  }
  if (!g_ahtOk) LOGE("[AHT] Falhou iniciar");
  if (bmpAddress() == 0) LOGI("[BMP] Barômetro não encontrado (0x76/0x77): pressão fica fora da telemetria.");
  else if (!g_bmpOk) LOGE("[BMP] Falhou iniciar (0x%02X)", bmpAddress());
  else LOGI("[BMP] Barômetro BMP280 pronto em 0x%02X.", bmpAddress());

  inspectFlashPartitionsOnBoot();
  initBootDiagnostics();
  bbLogBootSummary(g_resetReason);  // v5.34.0 (FW-LOG-RBINTENT-01): reset + intenção do boot anterior
  ackInitAndRecover();
  loadFromNVSAndCheckCrashRecovery();
  otaLoadBootJobIfAny();  // v5.28.1: OTA que pediu reboot para baixar com memória limpa
  rbGuardLoad(g_rtcOk ? rtc.now().unixtime() : 0);  // v5.29.0: motivo do último reinício controlado
  bbFillRbWhy(g_rbLastWhy, sizeof(g_rbLastWhy), g_resetReason, g_bootCount);  // v5.34.0 (FW-LOG-RBINTENT-01)
  localControlsInit();  // v5.27.0: depois do boot_id (eventos loc-) e antes das tasks

  // v5.33.0 (FW-SURVIVAL-01): no modo seguro por travamentos o cartão fica de fora (se o travamento
  // vier dele, a placa não entra em laço e o MQTT/OTA de conserto consegue chegar). As leituras vão
  // direto para a nuvem; sem internet, esperam na fila de RAM. Ele volta quando o modo seguro acabar.
  if (crashSafeModeActive()) {
    LOGE("[SURVIVAL] Modo seguro por reinícios anormais: cartão NÃO montado por %lu min (Wi-Fi, MQTT e OTA seguem).",
         static_cast<unsigned long>(CRASH_SAFE_MODE_DURATION_MS / 60000UL));
  } else {
    LOGI("[SD] Iniciando cartão...");
    if (sdInitBoot()) {  // v5.28.1: com novas tentativas (antes falhava em todo boot)
      sdReconcilePendingState("boot");
      sdMigrateLegacyCsvOnce(20000UL);  // CSV antigos da raiz -> /historico (só move)
    }
  }

#if !WIFI_POWER_SAVE
  WiFi.setSleep(false);  // v5.33.0 (FW-WIFI-PS-01): vale para todas as reconexões (o núcleo reaplica)
  LOGI("[NET] Economia de energia do Wi-Fi: desligada (estação na tomada).");
#endif
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  BaseType_t rcDisplay = pdPASS;
#if ENABLE_OLED
  rcDisplay = xTaskCreate(taskDisplay, "Display", 4096, NULL, 1, &g_taskDisplay);
#endif
  // v5.31.0 (FW-MEM-6): handles guardados só para medir a pilha (diagnostics_service, sys.stk)
  BaseType_t rcNet     = xTaskCreate(taskNetworkStorage, "Net",     12288, NULL, 2, &g_taskNet);
  BaseType_t rcSensors = xTaskCreate(taskSensors,        "Sensors", 6144,  NULL, 3, &g_taskSensors);
  BaseType_t rcValve   = xTaskCreate(taskValveControl,   "ValveRT", 6144,  NULL, 4, &g_taskValve);
  BaseType_t rcButtons = xTaskCreate(taskLocalControls,  "Buttons", 6144,  NULL, 3, &g_taskButtons);  // v5.27.0

  configASSERT(rcDisplay == pdPASS);
  configASSERT(rcNet == pdPASS);
  configASSERT(rcSensors == pdPASS);
  configASSERT(rcValve == pdPASS);
  configASSERT(rcButtons == pdPASS);

  wdxInit();  // v5.35.0 (FW-WDX-01): depois das tarefas (os handles identificam quem deu presença)
#if AGROSMART_BENCH_FAULTS
  benchFaultsInit();  // v5.35.0: só no build de bancada
#endif

  LOGM("[BOOT] Todas as tasks iniciadas com sucesso (FW v%s | Partição=%s).",
       FW_VERSION, g_runningPartition);
}

void loop() {
  vTaskDelete(NULL);
}
