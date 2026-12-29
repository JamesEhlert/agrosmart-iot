/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/tasks/task_network_storage.cpp
 * RESPONSÁVEL PELA ALTERAÇÃO: Revisão de Segurança (Fase 3 / Parte B — v5.24.0)
 * REVISÃO: 2026-12-08 UTC (v5.30.5 FW-LOG-3: DNS do endpoint conferido antes do MQTT; log de quedas
 *          longas resumido — reinícios do rádio e "sem MQTT" — com core/log_gate.h)
 * REVISÃO ANTERIOR: 2026-12-06 UTC (v5.28.0)
 * CHANGELOG 2026-12-14 (v5.34.0, só log e caixa-preta; nenhuma regra de rede mudou):
 * - FW-LOG-NET-01: motivo da queda do Wi-Fi (evento do rádio: código + nome), RSSI antes da queda,
 *   canal e quanto ficou conectado; linha NO INSTANTE em que a sessão MQTT cai (estado, session_seq,
 *   duração); "fora por X" quando o Wi-Fi e o MQTT voltam.
 * - FW-LOG-MASK-01: sem IP local e SSID como "***". FW-LOG-RBINTENT-01: reinícios por restartWithIntent().
 * - FW-BLACKBOX-01: bbFlushTick() grava a caixa-preta em lote (esta tarefa é a dona do cartão).
 * PROPÓSITO: Implementação da taskNetworkStorage (dona exclusiva do PubSubClient e
 *            orquestradora de rede, persistência WAL no SD e ciclo OTA).
 * CHANGELOG 2026-12-12 (v5.33.0):
 * - FW-TEL-RAM-01: leitura enviada direto (cartão fora/falhando) fica na guarda de RAM (core/tel_live_ring.h)
 *   até 135 s de sessão viva; queda ou sessão nova = volta para a fila de RAM (log [NET][TEL-RAM]).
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
#include "core/health_rules.h"
#include "core/log_format.h"
#include "core/log_gate.h"
#include "core/ota_approval.h"
#include "core/tel_live_ring.h"
#include "core/time_math.h"
#include "core/tls_mem_guard.h"
#include "core/valve_controller.h"
#include "core/wifi_reason.h"
#include "hal/nvs_store.h"
#include "hal/rtc_time_service.h"
#include "hal/sd_telemetry_wal.h"
#include "services/blackbox.h"
#include "services/diagnostics_service.h"
#include "services/wdx_link.h"
#include "services/local_controls.h"
#include "services/logger.h"
#include "services/mqtt_link.h"
#include "services/ota_manager.h"
#include "tasks/rtos_sync.h"
#include <SD.h>
#include <WiFi.h>
#include <esp_heap_caps.h>
#include <esp_system.h>
#include <esp_task_wdt.h>
#include <atomic>

#if __has_include("secrets.h")
  #include "secrets.h"
#else
  #error "secrets.h não encontrado. Garanta que está em firmware/include/secrets.h"
#endif

// v5.29.0 (FW-MEM-1 / FW-06 / FW-03): reinício controlado. Só com a válvula fechada e sem OTA,
// no máximo RB_GUARD_MAX_PER_24H vezes em 24 h; o motivo fica na NVS (sys.rb_why). Antes de
// reiniciar, drena a RAM para o cartão (o que estava aguardando confirmação é reenviado no boot).
// v5.35.2: `maxPer24h` menor que o limite geral deixa vagas para as outras regras (ver TLS_MEM_RB_MAX_PER_24H).
static bool controlledRebootIfAllowed(const char* why, uint32_t maxPer24h = RB_GUARD_MAX_PER_24H) {
  bool valveOn = false;
  uint32_t offAt = 0;
  valveReadStateAtomic(valveOn, offAt);
  if (valveOn || g_otaInProgress) {
    LOGW("[REBOOT-GUARD] %s: reinício adiado (válvula aberta ou OTA em andamento).", why);
    return false;
  }
  uint32_t nowEpoch = getSystemTime().unixtime();
  if (!rbGuardTryRecord(why, nowEpoch, maxPer24h)) {
    LOGW("[REBOOT-GUARD] %s: limite de %lu reinícios controlados em 24 h atingido; não reinicia agora.",
         why, static_cast<unsigned long>(maxPer24h));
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
  restartWithIntent(why);  // v5.34.0 (FW-LOG-RBINTENT-01)
  return true;
}

// v5.35.2 (FW-MQTT-STUCK-01 / FW-TLS-FRAG-01): uma tentativa de conexão MQTT falhou. Se a causa foi
// falta de memória no handshake TLS (ou a pré-checagem do maior bloco nem deixou tentar) várias vezes
// seguidas, só um reinício desfragmenta: pede o reinício controlado "tls_mem" em ~1 a 2 min, em vez de
// esperar a regra de 30 min (mqtt_stuck). Não fecha a válvula: com rega em andamento o reinício é
// adiado (a rega segue pelo prazo local e a regra de 180 s sem rede continua valendo) e o pedido volta
// depois. Outra causa (rede, tempo esgotado, credencial) zera a série.
static void tlsMemGuardOnConnectFailure(tlsmem::State& st, bool memFailure, int tlsErr) {
  static constexpr tlsmem::Config kCfg{TLS_MEM_STREAK_MIN, TLS_MEM_HOLD_MS, TLS_MEM_MAX_GAP_MS};
  const uint32_t now = msNow();
  if (tlsmem::onFailure(st, memFailure, now, kCfg) != tlsmem::Action::Reboot) return;
  LOGE("[TLS][MEM] %u falhas seguidas do handshake por falta de memória em %lus (erro=%d | livre=%lu B | maior bloco=%lu B): só reinício desfragmenta (FW-MQTT-STUCK-01).",
       static_cast<unsigned>(st.streak), static_cast<unsigned long>((now - st.firstMs) / 1000UL), tlsErr,
       static_cast<unsigned long>(esp_get_free_heap_size()),
       static_cast<unsigned long>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT)));
  if (!controlledRebootIfAllowed("tls_mem", TLS_MEM_RB_MAX_PER_24H)) tlsmem::onRebootRefused(st, now);
}

// v5.34.0 (FW-LOG-NET-01): motivo que o rádio informa a cada queda/tentativa que falha. O núcleo
// chama isto na tarefa de eventos do Wi-Fi: só guarda o número (o log é feito pela tarefa de rede).
static std::atomic<uint32_t> s_wifiLastReason{0};
static void onWifiDisconnectedEvent(WiFiEvent_t event, WiFiEventInfo_t info) {
  (void)event;
  s_wifiLastReason.store(static_cast<uint32_t>(info.wifi_sta_disconnected.reason));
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

// v5.33.0 (FW-TEL-RAM-01): leituras enviadas direto (cartão fora/falhando) aguardando a confirmação.
// Só a task de rede mexe aqui (sem mutex).
static telring::LiveRing<TelemetryData, TEL_LIVE_RING_LEN> s_liveUnconf;

// Devolve para a FRENTE da fila de RAM, a mais antiga na frente: serão gravadas no cartão (se ele
// voltou) ou enviadas de novo. Reenvio é idempotente na nuvem (mesmo device_id + timestamp).
static void liveUnconfRequeue(const char* why) {
  const size_t n = s_liveUnconf.size();
  if (n == 0) return;
  uint32_t back = 0, lost = 0;
  for (size_t i = n; i-- > 0;) {
    if (xQueueSendToFront(sensorQueue, &s_liveUnconf.at(i), 0) == pdPASS) back++;
    else { lost++; g_telemetryDropped++; }
  }
  s_liveUnconf.clear();
  LOGW("[NET][TEL-RAM] %lu leitura(s) enviada(s) direto sem confirmacao voltam para a fila de RAM (%s)%s",
       static_cast<unsigned long>(back), why, lost ? " | fila de RAM cheia: algumas descartadas" : "");
  if (lost) LOGE("[NET][TEL-RAM] %lu leitura(s) perdida(s): fila de RAM cheia.", static_cast<unsigned long>(lost));
}

// Chamada a cada volta do laço: confirma as que passaram da janela ou devolve se a sessão caiu/trocou.
static void liveUnconfTick() {
  if (s_liveUnconf.size() == 0) return;
  const bool live = g_mqttConnected && client.connected();
  const uint32_t sess = g_mqttSessionSeq.load();
  if (!live) { liveUnconfRequeue("mqtt_caiu"); return; }
  if (s_liveUnconf.hasOtherSession(sess)) { liveUnconfRequeue("nova_sessao_mqtt"); return; }
  s_liveUnconf.confirm(msNow(), sess, g_telConfirmMs);
}

void taskNetworkStorage(void* pvParameters) {
  (void)pvParameters;
#ifdef ESP32
  wdtAddCurrentTask("net");  // v5.33.2 (FW-WDT-CHK-01): retorno conferido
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
  WiFi.onEvent(onWifiDisconnectedEvent, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);  // v5.34.0 (FW-LOG-NET-01)

  BackoffState wifiB, mqttB;
  // v5.34.0 (FW-LOG-NET-01): estado só para o log da rede
  uint32_t wifiDownSinceMs = 0;   // 0 = não estava fora (ou ainda não conectou nenhuma vez)
  uint32_t mqttUpSinceMs = 0;     // 0 = sem sessão
  uint32_t mqttDownSinceMs = 0;
  uint32_t mqttDrops = 0;
  int      lastRssi = 0;
  long     wifiChannel = 0;
  uint32_t lastRssiSampleMs = 0;
  uint32_t lastWifiBeginMs = msNow();
  uint32_t netDisconnectedSinceMs = msNow();
  uint32_t lastMqttStuckCheckMs = 0;   // v5.29.0 (FW-03)
  uint32_t memLowSinceMs = 0;          // v5.29.0 (FW-MEM-1)
  bool     sdFragPending = false;      // v5.35.2 (FW-SD-REMOUNT-FRAG-01): remontagem do cartão fragmentou a RAM
  uint32_t sdFragSinceMs = 0;
  uint32_t sdFragWaitMs = 0;           // 0 = pede o reinício na próxima conferência; depois, SD_FRAG_RETRY_MS
  uint32_t sdBlkWhileMounted = 0;      // maior bloco livre na última vez em que o cartão ainda estava montado
  uint32_t sdBlkMeasuredMs = 0;        // a medida percorre a heap: no máximo 1 por segundo
  uint32_t lastMemCheckMs = 0;
  uint32_t lastSoftWifiResetMs = netDisconnectedSinceMs;
  bool     valveOfflineFailsafeApplied = false;
  uint32_t lastSupervisorLogMs = 0;
  loggate::Gate radioGate;  // v5.30.5 (FW-LOG-3): reinícios do rádio numa queda
  loggate::Gate dnsGate;    // v5.30.5 (FW-LOG-3): DNS do endpoint sem resposta antes do MQTT
  loggate::Gate tlsMemGate; // v5.32.0 (FW-TLS-MEM-01): memória curta antes do handshake TLS
  tlsmem::State tlsMemSt;   // v5.35.2 (FW-MQTT-STUCK-01): série de falhas do TLS por falta de memória
  uint32_t lastPresenceHeartbeatMs = 0;
  bool     birthConfirmed = false;

  uint32_t lastNtpRequestMs = 0;
  uint32_t lastNtpCheckMs = 0;
  uint32_t lastNtpSyncSuccessMs = 0;
  bool ntpSyncInFlight = false;

  TelemetryData received{};

  for (;;) {
#ifdef ESP32
    wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif

    uint32_t nowLoopMs = msNow();

    // v5.34.0 (FW-LOG-NET-01): linha no instante em que a sessão MQTT acaba (antes a 1a pista vinha
    // 30 s depois, no aviso do supervisor).
    if (mqttUpSinceMs != 0 && !(g_mqttConnected && client.connected())) {
      const int st = client.state();
      char dur[16];
      logfmt::formatDuration(dur, sizeof(dur), static_cast<uint32_t>(nowLoopMs - mqttUpSinceMs) / 1000UL);
      mqttDrops++;
      const unsigned long seq = static_cast<unsigned long>(g_mqttSessionSeq.load());
      if (WiFi.status() != WL_CONNECTED) {
        LOGW("[AWS] Sessão MQTT caiu junto com o Wi-Fi | session_seq=%lu | durou %s | quedas do MQTT desde o boot=%lu",
             seq, dur, static_cast<unsigned long>(mqttDrops));
      } else if (st == -1) {  // MQTT_DISCONNECTED: a própria estação fechou (OTA, troca de sessão)
        LOGM("[AWS] Sessão MQTT encerrada pela estação (OTA ou nova sessão) | session_seq=%lu | durou %s", seq, dur);
      } else {
        LOGW("[AWS] Sessão MQTT caiu: state=%d (%s) | session_seq=%lu | durou %s | Wi-Fi ok rssi=%d dBm | quedas do MQTT desde o boot=%lu",
             st, mqttStateName(st), seq, dur, lastRssi, static_cast<unsigned long>(mqttDrops));
      }
      mqttUpSinceMs = 0;
      mqttDownSinceMs = nowLoopMs != 0 ? nowLoopMs : 1;
    }

    // 1. v5.25.0 (Fase 3B): aprova a partição só após 90s CONTÍNUOS de MQTT (sem aprovação local de 15s)
    otaObservationTick(g_mqttConnected && client.connected());
    powerStabilityTick(nowLoopMs);
    ackHealthTick(nowLoopMs);  // v5.26.0 (Fase 4.0-E): autocura do outbox + estatística da NVS (a cada 60 s)
    otaProbationTick(nowLoopMs);  // v5.33.0 (FW-OTA-PROB-01): fim das 24 h de experiência
    wdxNetTick(nowLoopMs);  // v5.35.0 (FW-WDX-01): sys.wdx_n na NVS e log do estado do supervisor C3
#if FIELD_TEST_CRASH_AFTER_S > 0
    // v5.33.0 (TB-32/TB-33): build de TESTE. Trava de propósito para provar a volta automática.
    // Só depois de a partição ser aprovada pelo OTA: antes disso quem age é o rollback do bootloader.
    if (!g_partitionNeedsVerify && !g_appSelfTestPending &&
        uptimeMs64() >= static_cast<uint64_t>(FIELD_TEST_CRASH_AFTER_S) * 1000ULL) {
      LOGE("[TESTE] FIELD_TEST_CRASH_AFTER_S=%lu: travando de propósito (build de bancada).",
           static_cast<unsigned long>(FIELD_TEST_CRASH_AFTER_S));
      delay(200);
      abort();
    }
#endif

    // 2. Watchdog de Self-Test de Rede Pós-OTA (90s com Wi-Fi ativo OU 10 min absolutos desde o boot)
    // v5.33.0 (FW-OTA-APPROVE-01, F03): vale também com só a partição pendente no bootloader (energia caiu
    // entre ativar a versão nova e gravar a marca na NVS); antes, nesse caso, não havia prazo nenhum.
    if (otaapprove::deadlineApplies(g_partitionNeedsVerify, g_appSelfTestPending)) {
      bool wifiDeadlineHit = (!otaSelfTestMqttSeen() && g_wifiConnected && g_wifiConnectedSinceMs != 0 &&
                              elapsedAtLeast(nowLoopMs, g_wifiConnectedSinceMs, OTA_SELF_TEST_DEADLINE_MS));
      bool absoluteDeadlineHit = uptimeMs64() >= OTA_SELF_TEST_ABSOLUTE_DEADLINE_MS;  // FW-WRAP-01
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
      offlineIrrigationNoteCloud(nowLoopMs);  // v5.33.0 (FW-OFFLINE-SCHED-01): "falei com a nuvem" na NVS
    } else if (!g_otaInProgress) {
      if (netDisconnectedSinceMs == 0) {
        netDisconnectedSinceMs = nowLoopMs;
        lastSoftWifiResetMs = nowLoopMs;
        valveOfflineFailsafeApplied = false;
        offlineIrrigationNoteCloudLost(nowLoopMs);  // v5.33.2 (FW-OFFLINE-SCHED-03)
      } else {
        uint32_t offlineElapsedMs = nowLoopMs - netDisconnectedSinceMs;
        // v5.30.1 (FW-LOG-2): o 1º aviso só depois de NET_SUPERVISOR_FIRST_LOG_MS (o boot
        // e o OTA reconectam em poucos segundos; "sem sessão há 0s" era ruído).
        // v5.30.5 (FW-LOG-3): a cada 30 s nos 2 primeiros minutos, depois a cada 5 min.
        const uint32_t supEveryMs = loggate::supervisorEveryMs(offlineElapsedMs, NET_SUPERVISOR_LOG_EVERY_MS,
                                                               NET_SUPERVISOR_LOG_FAST_WINDOW_MS,
                                                               NET_SUPERVISOR_LOG_SLOW_EVERY_MS);
        if (offlineElapsedMs >= NET_SUPERVISOR_FIRST_LOG_MS &&
            (lastSupervisorLogMs == 0 || elapsedAtLeast(nowLoopMs, lastSupervisorLogMs, supEveryMs))) {
          lastSupervisorLogMs = nowLoopMs;
          const uint32_t lastWhy = s_wifiLastReason.load();  // v5.34.0 (FW-LOG-NET-01)
          LOGW("[NET][SUPERVISOR] Sem sessão MQTT há %lus (softReset=%lus | rebootFinal=%lus) | wifiStatus=%d último motivo Wi-Fi=%lu (%s) | freeHeap=%lu B maxBlock=%lu B",
               static_cast<unsigned long>(offlineElapsedMs / 1000UL),
               static_cast<unsigned long>(NET_WIFI_SOFT_RESET_EVERY_MS / 1000UL),
               static_cast<unsigned long>(NET_SUPERVISOR_MAX_OFFLINE_MS / 1000UL),
               static_cast<int>(WiFi.status()), static_cast<unsigned long>(lastWhy),
               wifireason::name(static_cast<uint16_t>(lastWhy)),
               static_cast<unsigned long>(esp_get_free_heap_size()),
               static_cast<unsigned long>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT)));
        }

        // Camada 1 (180s): Fecha válvula aberta imediatamente por segurança, SEM reiniciar a placa
        if (!valveOfflineFailsafeApplied &&
            elapsedAtLeast(nowLoopMs, netDisconnectedSinceMs, VALVE_OFFLINE_FAILSAFE_MS)) {
          closeValveIfActiveByNetSupervisor();
          valveOfflineFailsafeApplied = true;
        }

        // v5.33.0 (FW-OFFLINE-SCHED-01): rega de emergência depois de 24 h sem a nuvem (só depois
        // da Camada 1, para a proteção dos 180 s não fechar a própria rega).
        if (valveOfflineFailsafeApplied) offlineIrrigationTick(nowLoopMs, offlineElapsedMs);

        // Camada 2 (5 min): Reciclagem suave apenas do rádio Wi-Fi e socket TLS (zero desgaste NVS)
        if (lastSoftWifiResetMs != 0 &&
            elapsedAtLeast(nowLoopMs, lastSoftWifiResetMs, NET_WIFI_SOFT_RESET_EVERY_MS)) {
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
            g_wifiConnectedSinceMs != 0 && elapsedAtLeast(nowLoopMs, g_wifiConnectedSinceMs, NET_DNS_PROBE_GRACE_MS) &&
            elapsedAtLeast(nowLoopMs, netDisconnectedSinceMs, NET_MQTT_STUCK_REBOOT_MS) &&
            (lastMqttStuckCheckMs == 0 || elapsedAtLeast(nowLoopMs, lastMqttStuckCheckMs, NET_WIFI_SOFT_RESET_EVERY_MS))) {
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
        if (elapsedAtLeast(nowLoopMs, netDisconnectedSinceMs, NET_SUPERVISOR_MAX_OFFLINE_MS)) {
          LOGE("====================================================================");
          LOGE("[NET][SUPERVISOR] Estação sem conectividade MQTT por >%lus! Executando Auto-Recovery (último recurso)...",
               static_cast<unsigned long>(NET_SUPERVISOR_MAX_OFFLINE_MS / 1000UL));
          LOGE("====================================================================");
          closeValveIfActiveByNetSupervisor();
          rbRecordReasonOnly("net_offline_6h");  // v5.31.0 (FW-LOG-6): o motivo aparece em sys.rb_why
          gracefulDrainBeforeOtaReboot("net_supervisor_auto_reboot");
          delay(300);
          restartWithIntent("net_offline_6h");  // v5.34.0 (FW-LOG-RBINTENT-01)
        }
      }
    }

    // 4. Máquina de Reconexão Wi-Fi Respeitando a Janela de Associação WPA2/DHCP (10s)
    if (WiFi.status() != WL_CONNECTED) {
      if (g_wifiConnected) {
        // v5.34.0 (FW-LOG-NET-01): o evento do rádio pode chegar alguns ms depois do status
        uint32_t why = s_wifiLastReason.load();
        for (int i = 0; i < 5 && why == 0; i++) {
          vTaskDelay(pdMS_TO_TICKS(10));
          why = s_wifiLastReason.load();
        }
        char upFor[16];
        logfmt::formatDuration(upFor, sizeof(upFor),
                               g_wifiConnectedSinceMs ? static_cast<uint32_t>(msNow() - g_wifiConnectedSinceMs) / 1000UL : 0);
        LOGW("[NET] Wi-Fi caiu: motivo=%lu (%s: %s) | status=%d | rssi_antes=%d dBm | canal=%ld | conectado por %s | quedas desde o boot=%lu",
             static_cast<unsigned long>(why), wifireason::name(static_cast<uint16_t>(why)),
             wifireason::hint(static_cast<uint16_t>(why)), static_cast<int>(WiFi.status()), lastRssi, wifiChannel, upFor,
             static_cast<unsigned long>(g_wifiDisconnects.load() + 1U));
        wifiDownSinceMs = msNow() != 0 ? msNow() : 1;
        g_wifiDisconnects++;
        client.disconnect();
        net.stop();
      }
      g_wifiConnected = false;
      g_mqttConnected = false;
      birthConfirmed = false;
      g_wifiConnectedSinceMs = 0;

      bool graceElapsed = elapsedAtLeast(msNow(), lastWifiBeginMs, WIFI_ASSOC_GRACE_MS);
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
          // v5.34.0: SSID não aparece nem em parte (FW-LOG-MASK-01); último motivo do rádio (FW-LOG-NET-01)
          const uint32_t lastWhy = s_wifiLastReason.load();
          if (omitted == 0) {
            LOGW("[NET] Reiniciando rádio Wi-Fi STA (SSID=***) | reinício %lu desta queda | último motivo=%lu (%s) | próxima tentativa em %lu ms",
                 static_cast<unsigned long>(radioGate.total), static_cast<unsigned long>(lastWhy),
                 wifireason::name(static_cast<uint16_t>(lastWhy)), static_cast<unsigned long>(waitMs));
          } else {
            LOGW("[NET] Wi-Fi ainda fora: %lu reinícios do rádio nesta queda (%lu sem linha desde o último aviso) | último motivo=%lu (%s) | próxima tentativa em %lu ms",
                 static_cast<unsigned long>(radioGate.total), static_cast<unsigned long>(omitted),
                 static_cast<unsigned long>(lastWhy), wifireason::name(static_cast<uint16_t>(lastWhy)),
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
        // v5.34.0 (FW-LOG-NET-01): marco com RSSI, canal e, depois de uma queda, quanto ficou fora
        lastRssi = WiFi.RSSI();
        wifiChannel = static_cast<long>(WiFi.channel());
        lastRssiSampleMs = msNow();
        const uint32_t lastWhy = s_wifiLastReason.exchange(0);
        char extra[112] = "";
        if (wifiDownSinceMs != 0) {
          char outFor[16];
          logfmt::formatDuration(outFor, sizeof(outFor), static_cast<uint32_t>(msNow() - wifiDownSinceMs) / 1000UL);
          snprintf(extra, sizeof(extra), " | fora por %s | %lu reinício(s) do rádio | último motivo=%lu (%s)", outFor,
                   static_cast<unsigned long>(radioRestarts), static_cast<unsigned long>(lastWhy),
                   wifireason::name(static_cast<uint16_t>(lastWhy)));
        } else if (radioRestarts > 0) {
          snprintf(extra, sizeof(extra), " | depois de %lu reinício(s) do rádio", static_cast<unsigned long>(radioRestarts));
        }
        wifiDownSinceMs = 0;
        LOGM("[NET] Wi-Fi conectado! RSSI=%d dBm canal=%ld%s", lastRssi, wifiChannel, extra);
        LOGD("[NET] DHCP ok (o endereço local não é impresso: FW-LOG-MASK-01).");
        requestAsyncNTP();
        lastNtpRequestMs = msNow();
        ntpSyncInFlight = true;
      }

      if (elapsedAtLeast(msNow(), lastRssiSampleMs, NET_RSSI_SAMPLE_MS)) {  // v5.34.0 (FW-LOG-NET-01)
        lastRssi = WiFi.RSSI();
        lastRssiSampleMs = msNow();
      }

      if (ntpSyncInFlight && elapsedAtLeast(msNow(), lastNtpCheckMs, 2000)) {
        lastNtpCheckMs = msNow();
        if (checkAsyncNTP()) {
          ntpSyncInFlight = false;
          lastNtpSyncSuccessMs = msNow();
        }
      }

      if (ntpSyncInFlight && elapsedAtLeast(msNow(), lastNtpRequestMs, 60000)) {
        requestAsyncNTP();
        lastNtpRequestMs = msNow();
      } else if (!ntpSyncInFlight && elapsedAtLeast(msNow(), lastNtpSyncSuccessMs, NTP_RESYNC_EVERY_MS)) {
        requestAsyncNTP();
        lastNtpRequestMs = msNow();
        ntpSyncInFlight = true;
      }
    }

    // v5.35.2 (FW-SD-REMOUNT-FRAG-01): mede o maior bloco livre antes e depois de uma REmontagem do cartão.
    // A linha vai para a caixa-preta (é a medida que faltava para o FW-TLS-FRAG-01). Se a remontagem derrubou
    // o maior bloco abaixo do que o TLS precisa, só reinício devolve: pede o reinício controlado "sd_frag".
    {
      const bool sdDownBefore = !g_sdOk;
      const bool sdMountedBefore = sdIsMounted();
      // Com erro mas ainda montado: é a medida "antes" (vale também se o cartão for tirado e só voltar depois).
      if (sdDownBefore && sdMountedBefore &&
          (sdBlkWhileMounted == 0 || elapsedAtLeast(msNow(), sdBlkMeasuredMs, 1000UL))) {
        sdBlkWhileMounted = static_cast<uint32_t>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT));
        sdBlkMeasuredMs = msNow();
      }
      sdTryReinit();
      if (sdDownBefore && g_sdOk) {
        const uint32_t blkBefore = sdBlkWhileMounted;  // 0 = nunca esteve montado neste boot
        sdBlkWhileMounted = 0;
        const uint32_t blkAfter = static_cast<uint32_t>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT));
        const bool mqttUp = g_mqttConnected && client.connected();
        LOGM("[SD][REMOUNT] Cartão %s: maior bloco livre %lu -> %lu B | livre=%lu B | mqtt=%d",
             blkBefore != 0 ? "remontado" : "montado", static_cast<unsigned long>(blkBefore),
             static_cast<unsigned long>(blkAfter), static_cast<unsigned long>(esp_get_free_heap_size()),
             static_cast<int>(mqttUp));
        if (sdremount::fragmented(blkBefore, blkAfter, SD_REMOUNT_FRAG_MIN_DROP,
                                  sdremount::floorBytes(mqttUp, SD_REMOUNT_FRAG_FLOOR_ONLINE,
                                                        SD_REMOUNT_FRAG_FLOOR_OFFLINE))) {
          LOGW("[SD][REMOUNT] A remontagem fragmentou a memória (-%lu B no maior bloco): pedindo reinício controlado sd_frag.",
               static_cast<unsigned long>(blkBefore - blkAfter));
          sdFragPending = true;
          sdFragSinceMs = msNow();
          sdFragWaitMs = 0;
        }
      }
    }

    // v5.30.0 (SD-2/SD-6): espaço do cartão e limpeza do histórico (sdHousekeepingDue é barato)
    if (sdHousekeepingDue()) {
      bool hkValveOn = false;
      uint32_t hkOff = 0;
      valveReadStateAtomic(hkValveOn, hkOff);
      sdHousekeepingRun(epochNow(), !hkValveOn && !g_otaInProgress);
    }

    // v5.34.0 (FW-BLACKBOX-01): caixa-preta em lote (barato quando não há o que gravar)
    {
      bool bbValveOn = false;
      uint32_t bbOff = 0;
      valveReadStateAtomic(bbValveOn, bbOff);
      bbFlushTick(!g_otaInProgress, !bbValveOn && !g_otaInProgress);
    }

    // v5.29.0 (FW-MEM-1): memória fragmentada. Maior bloco livre abaixo de 16 KB por 5 min
    // seguidos = reinício controlado (o TLS precisa de blocos contíguos; abaixo disso a próxima
    // reconexão ou OTA pode falhar). Se não puder reiniciar agora, tenta de novo em 5 min.
    if (elapsedAtLeast(msNow(), lastMemCheckMs, MEM_GUARD_CHECK_EVERY_MS)) {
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
      } else if (elapsedAtLeast(msNow(), memLowSinceMs, MEM_GUARD_HOLD_MS)) {
        if (!controlledRebootIfAllowed("mem_frag")) memLowSinceMs = msNow();
      }
      // v5.35.2 (FW-SD-REMOUNT-FRAG-01): pedido pendente depois de uma remontagem que fragmentou. Válvula
      // aberta, OTA ou outro reinício controlado nas últimas 24 h adiam; se a memória voltar, o pedido cai.
      if (sdFragPending && elapsedAtLeast(msNow(), sdFragSinceMs, sdFragWaitMs)) {
        const uint32_t floorNow = sdremount::floorBytes(g_mqttConnected && client.connected(),
                                                        SD_REMOUNT_FRAG_FLOOR_ONLINE, SD_REMOUNT_FRAG_FLOOR_OFFLINE);
        if (blk >= floorNow) {
          sdFragPending = false;
          LOGI("[SD][REMOUNT] Maior bloco livre voltou a %lu B: pedido de reinício sd_frag cancelado.",
               static_cast<unsigned long>(blk));
        } else if (!controlledRebootIfAllowed("sd_frag", SD_FRAG_RB_MAX_PER_24H)) {
          sdFragSinceMs = msNow();
          sdFragWaitMs = SD_FRAG_RETRY_MS;
        }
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
            tlsMemGuardOnConnectFailure(tlsMemSt, true, 0);  // v5.35.2: adiamento por memória também conta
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

          // v5.33.0 (CMD-OFF-LOST-01): sessão PERSISTENTE (cleanSession=false). Com sessão limpa, o
          // broker apagava o que a estação não confirmou durante uma queda curta: em 12/12 um DESLIGAR
          // publicado com o roteador fora se perdeu e a válvula seguiu aberta. Persistente, o AWS IoT
          // reentrega o QoS 1 pendente na reconexão (até o fim da sessão, 1 h por padrão). LIGAR velho
          // reentregue já é recusado (TTL, "anterior ao último OFF", command_id repetido) e DESLIGAR
          // velho não fecha rega mais nova (FW-OFF-STALE-01). Usuário/senha nulos: o mTLS autentica.
          bool ok = client.connect(THINGNAME, nullptr, nullptr, g_topicPresence, PRESENCE_QOS, PRESENCE_RETAIN,
                                   willPayload, MQTT_CLEAN_SESSION);
          if (ok) {
            bool subCmdOk = client.subscribe(g_topicCommand, 1);
            bool subRecOk = subCmdOk ? client.subscribe(g_topicAckReceipt, 1) : false;
            if (!subCmdOk || !subRecOk) {
              LOGE("[AWS] Falha ao assinar tópicos (cmd_ok=%d receipt_ok=%d)! Reiniciando sessão MQTT...",
                   static_cast<int>(subCmdOk), static_cast<int>(subRecOk));
              client.disconnect();
              net.stop();
              backoffOnFail(mqttB, 2000, 20000);
              tlsmem::onConnected(tlsMemSt);  // v5.35.2: o handshake passou; a falha foi na assinatura dos tópicos
            } else {
              backoffReset(mqttB);
              tlsmem::onConnected(tlsMemSt);  // v5.35.2 (FW-MQTT-STUCK-01)
              g_mqttConnected = true;
              netDisconnectedSinceMs = 0;
              lastSoftWifiResetMs = 0;
              valveOfflineFailsafeApplied = false;
              // v5.34.0 (FW-LOG-NET-01 / MARK-01): marco, com "fora por" depois de uma queda
              char outFor[16] = "-";
              if (mqttDownSinceMs != 0) {
                logfmt::formatDuration(outFor, sizeof(outFor), static_cast<uint32_t>(msNow() - mqttDownSinceMs) / 1000UL);
              }
              LOGM("[AWS] MQTT conectado e inscrito em %s e %s! (session_seq=%lu | sessao_persistente=%d | buffer=%u B | heap=%lu B | fora por %s)",
                   g_topicCommand,
                   g_topicAckReceipt,
                   static_cast<unsigned long>(nextSess),
                   MQTT_CLEAN_SESSION ? 0 : 1,
                   static_cast<unsigned>(client.getBufferSize()),
                   static_cast<unsigned long>(esp_get_free_heap_size()), outFor);
              mqttUpSinceMs = msNow() != 0 ? msNow() : 1;
              mqttDownSinceMs = 0;

              heapMinWatchTick("mqtt_connect");  // v5.29.1 (FW-MEM-3): pico do handshake TLS
              otaOnMqttConnected();
              birthConfirmed = publishPresenceOnline("birth");
              lastPresenceHeartbeatMs = msNow();
              flushAckQueueTick();
            }
          } else {
            LOGE("[AWS] MQTT connect falhou: state=%d(%s)", client.state(), mqttStateName(client.state()));
            logTlsLastError();
            const int tlsErr = tlsLastErrorCode();  // v5.35.2: ler antes do net.stop()
            net.stop();
            backoffOnFail(mqttB, 2000, 25000);
            tlsMemGuardOnConnectFailure(tlsMemSt, tlsmem::isAllocFailure(tlsErr), tlsErr);
          }
        }
      } else {
        g_mqttConnected = true;
        client.loop();
        flushAckQueueTick();

        if (!birthConfirmed || elapsedAtLeast(msNow(), lastPresenceHeartbeatMs, PRESENCE_HEARTBEAT_EVERY_MS)) {
          birthConfirmed = publishPresenceOnline(birthConfirmed ? "heartbeat" : "birth");
          lastPresenceHeartbeatMs = msNow();
        }
      }
    }

    executePendingOtaJobIfAny();

    pendingFlushTick(false);
    liveUnconfTick();  // v5.33.0 (FW-TEL-RAM-01)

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
          if (sentCloud) {
            // v5.33.0 (FW-TEL-RAM-01): "publish OK" em QoS 0 só quer dizer que entrou no socket. Sem cópia
            // no cartão, a leitura fica na RAM até a sessão provar que estava viva (12/12: 2 perdidas).
            TelemetryData old{};
            if (s_liveUnconf.push(received, msNow(), g_mqttSessionSeq.load(), &old)) {
              LOGW("[NET][TEL-RAM] guarda cheia: seq=%lu sai sem esperar a confirmacao.",
                   static_cast<unsigned long>(old.seq));
            }
          }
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
