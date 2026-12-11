/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/tasks/task_network_storage.cpp
 * RESPONSÁVEL PELA ALTERAÇÃO: Revisão de Segurança (Fase 3 / Parte B — v5.24.0)
 * REVISÃO: 2026-12-08 UTC (v5.30.5 FW-LOG-3: DNS do endpoint conferido antes do MQTT; log de quedas
 *          longas resumido — reinícios do rádio e "sem MQTT" — com core/log_gate.h)
 * REVISÃO ANTERIOR: 2026-12-06 UTC (v5.28.0)
 * PROPÓSITO: Implementação da taskNetworkStorage (dona exclusiva do PubSubClient e
 *            orquestradora de rede, persistência WAL no SD e ciclo OTA).
 * CHANGELOG 2026-12-08 (v5.31.0):
 * - FW-LOG-6: o reinício da regra de 6 h sem nuvem grava o motivo "net_offline_6h" (sys.rb_why);
 *   em 08/12 os 2 reinícios dessa regra chegaram sem motivo. Não ocupa vaga do limite de 24 h.
 * - FW-LOG-5: a sonda de DNS do supervisor espera NET_DNS_PROBE_GRACE_MS depois do Wi-Fi conectar.
 * CHANGELOG 2026-12-07 (v5.30.1):
 * - FW-LOG-2: o aviso "[NET][SUPERVISOR] Sem sessão MQTT" só depois de 30 s sem sessão.
 * CHANGELOG 2026-12-07 (v5.30.0):
 * - SD-2/SD-6: sdHousekeepingRun() no laço (espaço do cartão a cada 10 min; limpeza do histórico
 *   a cada 6 h, só com a válvula fechada e sem OTA).
 * CHANGELOG 2026-12-07 (v5.29.1):
 * - FW-MEM-3: heapMinWatchTick() no laço (logo depois de sdTryReinit) e logo depois de
 *   conectar o MQTT (pico do handshake TLS): cada novo mínimo de RAM vai para o log com o ponto.
 * CHANGELOG 2026-12-06 (v5.28.1):
 * - Amostra só sai da fila de RAM quando há onde guardá-la (cartão montado ou MQTT conectado);
 *   se a gravação falhar e não der para enviar, volta para a frente da fila em vez de descartar
 *   (em 2026-12-06 a seq 240522 foi descartada no boot: cartão ainda fora e MQTT desconectado).
 * - Job OTA retomado após reboot de memória: o MQTT espera o download (otaBootJobHoldsMqtt).
 * CHANGELOG 2026-12-06 (v5.28.0):
 * - Linha do CSV via sdCsvAppendRow() (histórico em /historico/AAAA/MM/). Falha no CSV não
 *   chama mais sdMarkErrorAndTriggerReinit(): antes, um CSV que não abria derrubava a fila.
 * CHANGELOG 2026-11-22 (v5.24.0):
 * - Adiciona prazo absoluto de Self-Test OTA (OTA_SELF_TEST_ABSOLUTE_DEADLINE_MS = 10 min
 *   desde o boot, com ou sem Wi-Fi), acionando rollback com motivo "selftest_timeout".
 * CHANGELOG 2026-11-21 (v5.23.2):
 * - Supervisor de conectividade em 3 camadas:
 *   1) 180s sem MQTT: fecha válvula aberta por segurança física SEM reiniciar placa;
 *   2) A cada 5 min sem MQTT: reciclagem suave do rádio Wi-Fi (WIFI_OFF -> WIFI_STA)
 *      e socket TLS sem reiniciar o ESP32 nem desgastar a NVS;
 *   3) 6h sem MQTT: reboot limpo com drain para o SD apenas como último recurso.
 * ===================================================================================
 */
#include "tasks/task_network_storage.h"
#include "config/app_config.h"
#include "config/system_types.h"
#include "core/ack_outbox.h"
#include "core/command_parser.h"
#include "core/log_gate.h"
#include "core/time_math.h"
#include "core/valve_controller.h"
#include "hal/nvs_store.h"
#include "hal/rtc_time_service.h"
#include "hal/sd_telemetry_wal.h"
#include "services/diagnostics_service.h"
#include "services/logger.h"
#include "services/mqtt_link.h"
#include "services/ota_manager.h"
#include "tasks/rtos_sync.h"
#include <SD.h>
#include <WiFi.h>
#include <esp_heap_caps.h>
#include <esp_system.h>
#include <esp_task_wdt.h>

#if __has_include("secrets.h")
  #include "secrets.h"
#else
  #error "secrets.h não encontrado. Garanta que está em firmware/include/secrets.h"
#endif

// v5.29.0 (FW-MEM-1 / FW-06 / FW-03): reinício controlado. Só com a válvula fechada e sem OTA,
// no máximo RB_GUARD_MAX_PER_24H vezes em 24 h; o motivo fica na NVS (sys.rb_why). Antes de
// reiniciar, drena a RAM para o cartão (o que estava aguardando confirmação é reenviado no boot).
static bool controlledRebootIfAllowed(const char* why) {
  bool valveOn = false;
  uint32_t offAt = 0;
  valveReadStateAtomic(valveOn, offAt);
  if (valveOn || g_otaInProgress) {
    LOGW("[REBOOT-GUARD] %s: reinício adiado (válvula aberta ou OTA em andamento).", why);
    return false;
  }
  uint32_t nowEpoch = getSystemTime().unixtime();
  if (!rbGuardTryRecord(why, nowEpoch, RB_GUARD_MAX_PER_24H)) {
    LOGW("[REBOOT-GUARD] %s: limite de %lu reinícios controlados em 24 h atingido; não reinicia agora.",
         why, static_cast<unsigned long>(RB_GUARD_MAX_PER_24H));
    return false;
  }
  LOGE("====================================================================");
  LOGE("[REBOOT-GUARD] Reinício controlado: motivo=%s | livre=%lu B | maior bloco=%lu B | mínimo=%lu B",
       why, static_cast<unsigned long>(esp_get_free_heap_size()),
       static_cast<unsigned long>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT)),
       static_cast<unsigned long>(esp_get_minimum_free_heap_size()));
  LOGE("====================================================================");
  gracefulDrainBeforeOtaReboot(why);
  delay(300);
  ESP.restart();
  return true;
}

static void closeValveIfActiveByNetSupervisor() {
  bool isOn = false;
  uint32_t dummyOff = 0;
  valveReadStateAtomic(isOn, dummyOff);

  char interrupted[48] = {0};
  bool hadCmd = false;
  if (lockSem(valveMutex, 50)) {
    hadCmd = (g_activeCommandId[0] != '\0');
    if (isOn || hadCmd) {
      safeCopy(interrupted, sizeof(interrupted), g_activeCommandId);
      g_activeCommandId[0] = '\0';
      valveSetOffLocked();
    }
    unlockSem(valveMutex);
  } else if (isOn) {
    valveApplyCommand(false, 0);
  }

  if (isOn || hadCmd) {
    LOGE("[NET][SUPERVISOR] Válvula fechada por proteção offline (>%lus sem MQTT, cmd=%s) — sem reboot da placa.",
         static_cast<unsigned long>(VALVE_OFFLINE_FAILSAFE_MS / 1000UL),
         interrupted[0] ? interrupted : "-");
    if (interrupted[0]) {
      enqueueAck(interrupted, "failed", "off", 0, "network_supervisor_stop", "mqtt_offline_limit");
    }
  }
}

void taskNetworkStorage(void* pvParameters) {
  (void)pvParameters;
#ifdef ESP32
  esp_task_wdt_add(NULL);
#endif

  net.setCACert(AWS_CERT_CA);
  net.setCertificate(AWS_CERT_CRT);
  net.setPrivateKey(AWS_CERT_PRIVATE);
  net.setHandshakeTimeout(20);

  client.setServer(AWS_IOT_ENDPOINT, MQTT_PORT);
  client.setCallback(mqttCallback);
  client.setBufferSize(MQTT_BUFFER_SIZE);
  client.setKeepAlive(static_cast<uint16_t>(MQTT_KEEPALIVE_S));  // v5.28.2: mesma base de TEL_CONFIRM_MS
  client.setSocketTimeout(10);

  BackoffState wifiB, mqttB;
  uint32_t lastWifiBeginMs = msNow();
  uint32_t netDisconnectedSinceMs = msNow();
  uint32_t lastMqttStuckCheckMs = 0;   // v5.29.0 (FW-03)
  uint32_t memLowSinceMs = 0;          // v5.29.0 (FW-MEM-1)
  uint32_t lastMemCheckMs = 0;
  uint32_t lastSoftWifiResetMs = netDisconnectedSinceMs;
  bool     valveOfflineFailsafeApplied = false;
  uint32_t lastSupervisorLogMs = 0;
  loggate::Gate radioGate;  // v5.30.5 (FW-LOG-3): reinícios do rádio numa queda
  loggate::Gate dnsGate;    // v5.30.5 (FW-LOG-3): DNS do endpoint sem resposta antes do MQTT
  loggate::Gate tlsMemGate; // v5.32.0 (FW-TLS-MEM-01): memória curta antes do handshake TLS
  uint32_t lastPresenceHeartbeatMs = 0;
  bool     birthConfirmed = false;

  uint32_t lastNtpRequestMs = 0;
  uint32_t lastNtpCheckMs = 0;
  uint32_t lastNtpSyncSuccessMs = 0;
  bool ntpSyncInFlight = false;

  TelemetryData received{};

  for (;;) {
#ifdef ESP32
    esp_task_wdt_reset();
#endif

    uint32_t nowLoopMs = msNow();

    // 1. v5.25.0 (Fase 3B): aprova a partição só após 90s CONTÍNUOS de MQTT (sem aprovação local de 15s)
    otaObservationTick(g_mqttConnected && client.connected());
    powerStabilityTick(nowLoopMs);
    ackHealthTick(nowLoopMs);  // v5.26.0 (Fase 4.0-E): autocura do outbox + estatística da NVS (a cada 60 s)

    // 2. Watchdog de Self-Test de Rede Pós-OTA (90s com Wi-Fi ativo OU 10 min absolutos desde o boot)
    if (g_appSelfTestPending) {
      bool wifiDeadlineHit = (!otaSelfTestMqttSeen() && g_wifiConnected && g_wifiConnectedSinceMs != 0 &&
                              timeReached(nowLoopMs, g_wifiConnectedSinceMs + OTA_SELF_TEST_DEADLINE_MS));
      bool absoluteDeadlineHit = timeReached(nowLoopMs, OTA_SELF_TEST_ABSOLUTE_DEADLINE_MS);
      if (wifiDeadlineHit || absoluteDeadlineHit) {
        LOGE("[OTA][SELF-TEST] Prazo de Self-Test expirou sem conexão AWS IoT Core (wifi_90s=%d abs_10m=%d).",
             static_cast<int>(wifiDeadlineHit), static_cast<int>(absoluteDeadlineHit));
        triggerEmergencyOtaRollbackAndReboot("selftest_timeout");
      }
    }

    // 3. Supervisor Autônomo de Conectividade em 3 Camadas (Campo / Longa Autonomia)
    if (g_mqttConnected && client.connected()) {
      netDisconnectedSinceMs = 0;
      lastSoftWifiResetMs = 0;
      valveOfflineFailsafeApplied = false;
    } else if (!g_otaInProgress) {
      if (netDisconnectedSinceMs == 0) {
        netDisconnectedSinceMs = nowLoopMs;
        lastSoftWifiResetMs = nowLoopMs;
        valveOfflineFailsafeApplied = false;
      } else {
        uint32_t offlineElapsedMs = nowLoopMs - netDisconnectedSinceMs;
        // v5.30.1 (FW-LOG-2): o 1º aviso só depois de NET_SUPERVISOR_FIRST_LOG_MS (o boot
        // e o OTA reconectam em poucos segundos; "sem sessão há 0s" era ruído).
        // v5.30.5 (FW-LOG-3): a cada 30 s nos 2 primeiros minutos, depois a cada 5 min.
        const uint32_t supEveryMs = loggate::supervisorEveryMs(offlineElapsedMs, NET_SUPERVISOR_LOG_EVERY_MS,
                                                               NET_SUPERVISOR_LOG_FAST_WINDOW_MS,
                                                               NET_SUPERVISOR_LOG_SLOW_EVERY_MS);
        if (offlineElapsedMs >= NET_SUPERVISOR_FIRST_LOG_MS &&
            (lastSupervisorLogMs == 0 || timeReached(nowLoopMs, lastSupervisorLogMs + supEveryMs))) {
          lastSupervisorLogMs = nowLoopMs;
          LOGW("[NET][SUPERVISOR] Sem sessão MQTT há %lus (softReset=%lus | rebootFinal=%lus) | wifiStatus=%d freeHeap=%lu B maxBlock=%lu B",
               static_cast<unsigned long>(offlineElapsedMs / 1000UL),
               static_cast<unsigned long>(NET_WIFI_SOFT_RESET_EVERY_MS / 1000UL),
               static_cast<unsigned long>(NET_SUPERVISOR_MAX_OFFLINE_MS / 1000UL),
               static_cast<int>(WiFi.status()),
               static_cast<unsigned long>(esp_get_free_heap_size()),
               static_cast<unsigned long>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT)));
        }

        // Camada 1 (180s): Fecha válvula aberta imediatamente por segurança, SEM reiniciar a placa
        if (!valveOfflineFailsafeApplied &&
            timeReached(nowLoopMs, netDisconnectedSinceMs + VALVE_OFFLINE_FAILSAFE_MS)) {
          closeValveIfActiveByNetSupervisor();
          valveOfflineFailsafeApplied = true;
        }

        // Camada 2 (5 min): Reciclagem suave apenas do rádio Wi-Fi e socket TLS (zero desgaste NVS)
        if (lastSoftWifiResetMs != 0 &&
            timeReached(nowLoopMs, lastSoftWifiResetMs + NET_WIFI_SOFT_RESET_EVERY_MS)) {
          lastSoftWifiResetMs = nowLoopMs;
          LOGW("[NET][SUPERVISOR] Reciclagem suave do rádio Wi-Fi/TLS (offline=%lus, sem reboot do MCU)...",
               static_cast<unsigned long>(offlineElapsedMs / 1000UL));
          client.disconnect();
          net.stop();
          WiFi.disconnect(true);
          WiFi.mode(WIFI_OFF);
          vTaskDelay(pdMS_TO_TICKS(200));
          WiFi.mode(WIFI_STA);
          WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
          g_wifiConnected = false;
          g_mqttConnected = false;
          birthConfirmed = false;
          g_wifiConnectedSinceMs = 0;
          lastWifiBeginMs = msNow();
          backoffReset(wifiB);
          backoffReset(mqttB);
        }

        // Camada 2b (30 min, v5.29.0 FW-03): Wi-Fi conectado e a internet responde (DNS do
        // endpoint resolve), mas a sessão MQTT não volta: reinício controlado. Se o DNS falha,
        // é a internet que caiu: reiniciar não ajuda, segue a regra de 6 h.
        // v5.31.0 (FW-LOG-5): só depois de NET_DNS_PROBE_GRACE_MS de Wi-Fi conectado (antes o DNS
        // ainda não responde e o log dizia "internet fora" 2 ms antes de "Wi-Fi conectado").
        if (WiFi.status() == WL_CONNECTED &&
            g_wifiConnectedSinceMs != 0 && timeReached(nowLoopMs, g_wifiConnectedSinceMs + NET_DNS_PROBE_GRACE_MS) &&
            timeReached(nowLoopMs, netDisconnectedSinceMs + NET_MQTT_STUCK_REBOOT_MS) &&
            (lastMqttStuckCheckMs == 0 || timeReached(nowLoopMs, lastMqttStuckCheckMs + NET_WIFI_SOFT_RESET_EVERY_MS))) {
          lastMqttStuckCheckMs = nowLoopMs;
          IPAddress probeIp;
          if (WiFi.hostByName(AWS_IOT_ENDPOINT, probeIp) == 1) {
            LOGE("[NET][SUPERVISOR] Wi-Fi e DNS ok, mas sem MQTT há %lus: reinício controlado (FW-03).",
                 static_cast<unsigned long>(offlineElapsedMs / 1000UL));
            closeValveIfActiveByNetSupervisor();
            controlledRebootIfAllowed("mqtt_stuck");
          } else {
            LOGW("[NET][SUPERVISOR] Sem MQTT há %lus e o DNS não responde: internet fora; aguardando (regra de 6 h).",
                 static_cast<unsigned long>(offlineElapsedMs / 1000UL));
          }
        }

        // Camada 3 (6h): Reboot limpo como último recurso para recuperação profunda
        if (timeReached(nowLoopMs, netDisconnectedSinceMs + NET_SUPERVISOR_MAX_OFFLINE_MS)) {
          LOGE("====================================================================");
          LOGE("[NET][SUPERVISOR] Estação sem conectividade MQTT por >%lus! Executando Auto-Recovery (último recurso)...",
               static_cast<unsigned long>(NET_SUPERVISOR_MAX_OFFLINE_MS / 1000UL));
          LOGE("====================================================================");
          closeValveIfActiveByNetSupervisor();
          rbRecordReasonOnly("net_offline_6h");  // v5.31.0 (FW-LOG-6): o motivo aparece em sys.rb_why
          gracefulDrainBeforeOtaReboot("net_supervisor_auto_reboot");
          delay(300);
          ESP.restart();
        }
      }
    }

    // 4. Máquina de Reconexão Wi-Fi Respeitando a Janela de Associação WPA2/DHCP (10s)
    if (WiFi.status() != WL_CONNECTED) {
      if (g_wifiConnected) {
        LOGW("[NET] Wi-Fi desconectou (status=%d).", static_cast<int>(WiFi.status()));
        g_wifiDisconnects++;
        client.disconnect();
        net.stop();
      }
      g_wifiConnected = false;
      g_mqttConnected = false;
      birthConfirmed = false;
      g_wifiConnectedSinceMs = 0;

      bool graceElapsed = timeReached(msNow(), lastWifiBeginMs + WIFI_ASSOC_GRACE_MS);
      if (graceElapsed && backoffCanTry(wifiB)) {
        WiFi.disconnect(true);
        vTaskDelay(pdMS_TO_TICKS(100));
        WiFi.mode(WIFI_STA);
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
        lastWifiBeginMs = msNow();
        uint32_t waitMs = backoffOnFailQuiet(wifiB, 5000, 30000);
        // v5.30.5 (FW-LOG-3): a recuperação é a mesma; o log de uma queda longa é resumido.
        uint32_t omitted = 0;
        if (loggate::hit(radioGate, lastWifiBeginMs, NET_LOG_BURST, NET_LOG_SUMMARY_EVERY_MS, omitted)) {
          if (omitted == 0) {
            LOGW("[NET] Reiniciando rádio Wi-Fi STA (SSID=%.3s***) | reinício %lu desta queda | próxima tentativa em %lu ms",
                 WIFI_SSID, static_cast<unsigned long>(radioGate.total), static_cast<unsigned long>(waitMs));
          } else {
            LOGW("[NET] Wi-Fi ainda fora: %lu reinícios do rádio nesta queda (%lu sem linha desde o último aviso) | próxima tentativa em %lu ms",
                 static_cast<unsigned long>(radioGate.total), static_cast<unsigned long>(omitted),
                 static_cast<unsigned long>(waitMs));
          }
        }
      }
    } else {
      if (!g_wifiConnected) {
        backoffReset(wifiB);
        g_wifiConnected = true;
        g_wifiConnectedSinceMs = msNow();
        uint32_t radioRestarts = loggate::reset(radioGate);  // v5.30.5 (FW-LOG-3)
        if (radioRestarts > 0) {
          LOGI("[NET] Wi-Fi conectado! RSSI=%d dBm (depois de %lu reinício(s) do rádio)", WiFi.RSSI(),
               static_cast<unsigned long>(radioRestarts));
        } else {
          LOGI("[NET] Wi-Fi conectado! RSSI=%d dBm", WiFi.RSSI());
        }
        LOGD("[NET] IP local=%s", WiFi.localIP().toString().c_str());
        requestAsyncNTP();
        lastNtpRequestMs = msNow();
        ntpSyncInFlight = true;
      }

      if (ntpSyncInFlight && timeReached(msNow(), lastNtpCheckMs + 2000)) {
        lastNtpCheckMs = msNow();
        if (checkAsyncNTP()) {
          ntpSyncInFlight = false;
          lastNtpSyncSuccessMs = msNow();
        }
      }

      if (ntpSyncInFlight && timeReached(msNow(), lastNtpRequestMs + 60000)) {
        requestAsyncNTP();
        lastNtpRequestMs = msNow();
      } else if (!ntpSyncInFlight && timeReached(msNow(), lastNtpSyncSuccessMs + NTP_RESYNC_EVERY_MS)) {
        requestAsyncNTP();
        lastNtpRequestMs = msNow();
        ntpSyncInFlight = true;
      }
    }

    sdTryReinit();

    // v5.30.0 (SD-2/SD-6): espaço do cartão e limpeza do histórico (sdHousekeepingDue é barato)
    if (sdHousekeepingDue()) {
      bool hkValveOn = false;
      uint32_t hkOff = 0;
      valveReadStateAtomic(hkValveOn, hkOff);
      sdHousekeepingRun(epochNow(), !hkValveOn && !g_otaInProgress);
    }

    // v5.29.0 (FW-MEM-1): memória fragmentada. Maior bloco livre abaixo de 16 KB por 5 min
    // seguidos = reinício controlado (o TLS precisa de blocos contíguos; abaixo disso a próxima
    // reconexão ou OTA pode falhar). Se não puder reiniciar agora, tenta de novo em 5 min.
    if (timeReached(msNow(), lastMemCheckMs + MEM_GUARD_CHECK_EVERY_MS)) {
      lastMemCheckMs = msNow();
      heapMinWatchTick("net_loop");  // v5.29.1 (FW-MEM-3); logo depois de sdTryReinit
      uint32_t blk = heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);
      if (blk >= MEM_GUARD_BLOCK_MIN) {
        if (memLowSinceMs != 0) LOGI("[MEM-GUARD] Maior bloco livre voltou a %lu B.", static_cast<unsigned long>(blk));
        memLowSinceMs = 0;
      } else if (memLowSinceMs == 0) {
        memLowSinceMs = msNow();
        LOGW("[MEM-GUARD] Maior bloco livre %lu B < %lu B: observando por %lus...",
             static_cast<unsigned long>(blk), static_cast<unsigned long>(MEM_GUARD_BLOCK_MIN),
             static_cast<unsigned long>(MEM_GUARD_HOLD_MS / 1000UL));
      } else if (timeReached(msNow(), memLowSinceMs + MEM_GUARD_HOLD_MS)) {
        if (!controlledRebootIfAllowed("mem_frag")) memLowSinceMs = msNow();
      }
    }

    // 5. Máquina de Conexão mTLS MQTT com Limpeza de Socket e Heartbeat de Presença
    // v5.28.1: com job OTA retomado do boot, o download vem antes do MQTT (memória limpa).
    if (g_wifiConnected && !otaBootJobHoldsMqtt()) {
      if (!client.connected()) {
        g_mqttConnected = false;
        birthConfirmed = false;
        // v5.30.5 (FW-LOG-3): roteador que acabou de ligar já entrega IP mas ainda não responde
        // DNS (08/12 01:21:59Z: "MQTT connect falhou: state=-2" e conexão 1,8 s depois). Confere o
        // DNS do endpoint ANTES de abrir a sessão: sem resposta, espera sem gastar session_seq nem
        // montar o TLS, com aviso (não erro). O core do ESP32 ainda imprime a própria linha
        // "[E][WiFiGeneric] DNS Failed"; essa não dá para silenciar.
        bool dnsReady = true;
        if (backoffCanTry(mqttB)) {
          IPAddress awsIp;
          if (WiFi.hostByName(AWS_IOT_ENDPOINT, awsIp) != 1) {
            dnsReady = false;
            uint32_t waitMs = backoffOnFailQuiet(mqttB, 2000, 25000);
            uint32_t omitted = 0;
            if (loggate::hit(dnsGate, msNow(), NET_LOG_BURST, NET_LOG_SUMMARY_EVERY_MS, omitted)) {
              LOGW("[AWS] DNS do endpoint ainda sem resposta (Wi-Fi conectado há %lus; roteador ligando?): MQTT espera %lu ms (consulta %lu%s).",
                   static_cast<unsigned long>((msNow() - g_wifiConnectedSinceMs) / 1000UL),
                   static_cast<unsigned long>(waitMs), static_cast<unsigned long>(dnsGate.total),
                   omitted ? ", avisos resumidos" : "");
            }
          } else if (dnsGate.total > 0) {
            LOGI("[AWS] DNS do endpoint respondeu depois de %lu consulta(s) sem resposta.",
                 static_cast<unsigned long>(loggate::reset(dnsGate)));
          }
        }
        // v5.32.0 (FW-TLS-MEM-01, CVE-2025-27810): falha de alocação NO MEIO do handshake TLS é o
        // caminho dessa falha do Mbed TLS. Depois de liberar a sessão velha, só tenta se o maior bloco
        // livre comportar o TLS (o mesmo piso do OTA). Se faltar, espera pelo backoff de sempre;
        // memória curta por muito tempo cai nas regras que já existem (mem_frag e MQTT parado 30 min).
        if (dnsReady && backoffCanTry(mqttB)) {
          client.disconnect();
          net.stop();
          uint32_t blkTls = heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);
          if (blkTls < MQTT_TLS_MIN_LARGEST_BLOCK_BYTES) {
            uint32_t waitMs = backoffOnFailQuiet(mqttB, 2000, 25000);
            uint32_t omitted = 0;
            if (loggate::hit(tlsMemGate, msNow(), NET_LOG_BURST, NET_LOG_SUMMARY_EVERY_MS, omitted)) {
              LOGW("[AWS] Maior bloco livre %lu B < %lu B: handshake TLS adiado %lu ms (vez %lu%s).",
                   static_cast<unsigned long>(blkTls),
                   static_cast<unsigned long>(MQTT_TLS_MIN_LARGEST_BLOCK_BYTES),
                   static_cast<unsigned long>(waitMs), static_cast<unsigned long>(tlsMemGate.total),
                   omitted ? ", avisos resumidos" : "");
            }
          } else if (tlsMemGate.total > 0) {
            LOGI("[AWS] Memória para o TLS voltou (%lu B) depois de %lu adiamento(s).",
                 static_cast<unsigned long>(blkTls), static_cast<unsigned long>(loggate::reset(tlsMemGate)));
          }
        }
        if (dnsReady && backoffCanTry(mqttB)) {
          g_mqttReconnects++;
          uint32_t nextSess = ++g_mqttSessionSeq;

          client.disconnect();
          net.stop();
          net.setCACert(AWS_CERT_CA);
          net.setCertificate(AWS_CERT_CRT);
          net.setPrivateKey(AWS_CERT_PRIVATE);
          net.setHandshakeTimeout(20);

          char willPayload[320];
          uint32_t willLen = 0;
          if (!buildPresenceJson("offline", "lwt", nextSess, willPayload, sizeof(willPayload), willLen)) {
            safeCopy(willPayload, sizeof(willPayload), "offline");
          }

          LOGI("[AWS] Tentando handshake mTLS + MQTT connect (session_seq=%lu | heap=%lu B | maxBlock=%lu B)...",
               static_cast<unsigned long>(nextSess),
               static_cast<unsigned long>(esp_get_free_heap_size()),
               static_cast<unsigned long>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT)));

          bool ok = client.connect(THINGNAME, g_topicPresence, PRESENCE_QOS, PRESENCE_RETAIN, willPayload);
          if (ok) {
            bool subCmdOk = client.subscribe(g_topicCommand, 1);
            bool subRecOk = subCmdOk ? client.subscribe(g_topicAckReceipt, 1) : false;
            if (!subCmdOk || !subRecOk) {
              LOGE("[AWS] Falha ao assinar tópicos (cmd_ok=%d receipt_ok=%d)! Reiniciando sessão MQTT...",
                   static_cast<int>(subCmdOk), static_cast<int>(subRecOk));
              client.disconnect();
              net.stop();
              backoffOnFail(mqttB, 2000, 20000);
            } else {
              backoffReset(mqttB);
              g_mqttConnected = true;
              netDisconnectedSinceMs = 0;
              lastSoftWifiResetMs = 0;
              valveOfflineFailsafeApplied = false;
              LOGI("[AWS] MQTT conectado e inscrito em %s e %s! (session_seq=%lu | buffer=%u B | heap=%lu B)",
                   g_topicCommand,
                   g_topicAckReceipt,
                   static_cast<unsigned long>(nextSess),
                   static_cast<unsigned>(client.getBufferSize()),
                   static_cast<unsigned long>(esp_get_free_heap_size()));

              heapMinWatchTick("mqtt_connect");  // v5.29.1 (FW-MEM-3): pico do handshake TLS
              otaOnMqttConnected();
              birthConfirmed = publishPresenceOnline("birth");
              lastPresenceHeartbeatMs = msNow();
              flushAckQueueTick();
            }
          } else {
            LOGE("[AWS] MQTT connect falhou: state=%d(%s)", client.state(), mqttStateName(client.state()));
            logTlsLastError();
            net.stop();
            backoffOnFail(mqttB, 2000, 25000);
          }
        }
      } else {
        g_mqttConnected = true;
        client.loop();
        flushAckQueueTick();

        if (!birthConfirmed || timeReached(msNow(), lastPresenceHeartbeatMs + PRESENCE_HEARTBEAT_EVERY_MS)) {
          birthConfirmed = publishPresenceOnline(birthConfirmed ? "heartbeat" : "birth");
          lastPresenceHeartbeatMs = msNow();
        }
      }
    }

    executePendingOtaJobIfAny();

    pendingFlushTick(false);

    // Timeout curto de 5ms na fila de sensores para manter o loop MQTT ultra-responsivo.
    // v5.28.1: sem cartão E sem MQTT a amostra espera na fila de RAM (SENSOR_QUEUE_LEN) em vez
    // de ser descartada; a task de sensores só descarta a mais antiga se a fila lotar.
    bool canStoreOrSend = g_sdOk || (g_mqttConnected && client.connected());
    if (canStoreOrSend && xQueueReceive(sensorQueue, &received, pdMS_TO_TICKS(5)) == pdPASS) {
      uint32_t payloadLen = 0;
      bool jsonOk = buildTelemetryJson(received, g_netSharedJsonBuf, sizeof(g_netSharedJsonBuf), payloadLen);

      bool queuedOk = false;
      if (g_sdOk && jsonOk) {
        queuedOk = sdAppendPendingLine(g_netSharedJsonBuf, payloadLen);
      }

      if (g_mqttConnected && client.connected()) {
        client.loop();
        flushAckQueueTick();
      }

      bool sentCloud = false;
      if (jsonOk && g_mqttConnected) {
        if (queuedOk) {
          sentCloud = pendingFlushTick(true);
        } else {
          sentCloud = mqttPublish(g_topicTelemetry, reinterpret_cast<const uint8_t*>(g_netSharedJsonBuf), payloadLen, false);
        }
      }

      if (!sentCloud && !queuedOk) {
        // v5.28.1: devolve para a frente da fila (tenta de novo quando o cartão voltar)
        if (jsonOk && xQueueSendToFront(sensorQueue, &received, 0) == pdPASS) {
          LOGW("[NET] seq=%lu sem cartão e sem MQTT agora: aguardando na fila de RAM.",
               static_cast<unsigned long>(received.seq));
          vTaskDelay(pdMS_TO_TICKS(250));  // não insiste em laço apertado
          continue;
        }
        g_telemetryDropped++;
      }

      // v5.28.0: histórico CSV em /historico/AAAA/MM/. A falha do CSV só conta em
      // sys.csv_err; não marca mais o cartão como defeituoso (a fila de envio continua).
      if (g_sdOk) {
        sdCsvAppendRow(received, sentCloud ? "SENT" : (queuedOk ? "QUEUED" : "DROP"));
      }
    }
    vTaskDelay(pdMS_TO_TICKS(5));
  }
}
