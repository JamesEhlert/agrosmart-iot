/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/services/ota_manager.cpp
 * RESPONSÁVEL PELA ALTERAÇÃO: Revisão de Segurança (Fase 3 / Parte B — v5.24.0)
 * REVISÃO: 2026-12-12 UTC (v5.33.0 FW-OTA-PROB-01: 24 h de experiência depois do OTA aprovado;
 *          FW-OTA-APPROVE-01: verificador reprovado nunca aprova, erro do bootloader segue pendente)
 * REVISÃO ANTERIOR: 2026-12-08 UTC (v5.30.6 FW-MEM-3: OTA em boot limpo)
 * CHANGELOG 2026-12-19 (v5.35.2, FW-OTA-ACK-ORDER-01):
 * - Fim do OTA que deu certo: a pendência de verificação é gravada ANTES de apagar a marca "em andamento"
 *   (queda de energia entre as duas gravações deixava o comando sem ACK final).
 * CHANGELOG 2026-12-16 (v5.34.1, FW-OTA-PRES-01):
 * - Presença "offline" (kind=ota_download) publicada ANTES do disconnect educado que libera a RAM
 *   para o download: o broker descarta o LWT nesse caso e o site mostrava "Online" o OTA inteiro.
 * CHANGELOG 2026-12-14 (v5.34.0, só log; nenhuma regra do OTA mudou):
 * - FW-LOG-RBINTENT-01: os 5 reinícios daqui passam por restartWithIntent()/restartIntentRecord()
 *   (motivo na memória RTC: ota_clean_boot, ota_memory_reboot, ota_success_reboot, probation_crash,
 *   ota_rollback_<motivo>). FW-LOG-MASK-01: sem IP na linha da volta do Wi-Fi. FW-LOG-MARK-01:
 *   9 linhas INF viram marco (LOGM: partição, agendado, início, sucesso, reinício, aprovação,
 *   experiência), que vão para a caixa-preta.
 * CHANGELOG 2026-12-08 (v5.30.6):
 * - FW-MEM-3: por padrão o OTA reinicia a placa antes de baixar (job na NVS, download logo depois
 *   do Wi-Fi e antes do MQTT, com ~200 KB livres em vez de ~80 KB). Mais 1 reinício limpo se a RAM
 *   picotar no meio do download (portão antes de cada retomada). Regras puras em core/ota_clean_boot.h.
 * - Validade real da URL pré-assinada (X-Amz-Date + X-Amz-Expires): o prazo do download respeita a
 *   URL e job com URL vencida é recusado (ota_http_failed / presigned_url_expired).
 * - O pico de RAM do handshake TLS passa a ser atribuído a "ota_handshake" (antes "sensors").
 * - Job vindo do reinício limpo não repete o ACK "started".
 * - FW-LOG-4: "sem receber bytes" vira WRN (a tentativa seguinte retoma).
 * REVISÃO ANTERIOR: 2026-12-08 UTC (v5.30.5 FW-OTA-6: a espera do Wi-Fi não gasta tentativa de download)
 * REVISÃO ANTERIOR: 2026-11-22 UTC
 * PROPÓSITO: Implementação do gerenciador de partições Flash, Self-Test pós-boot,
 *            Rollback de emergência com motivo persistido (`ota_rbwhy`), bloqueio
 *            de versão problemática (`ota_badver`) e download OTA HTTPS S3 com
 *            revalidação ECDSA P-256 + SHA-256 e CA bundle dedicado.
 * CHANGELOG 2026-12-07 (v5.30.2):
 * - FW-MEM-4: a espera do Wi-Fi entre tentativas não desliga mais o rádio toda vez
 *   (`WiFi.disconnect(true)` + `begin` realocava os buffers do Wi-Fi a cada tentativa; em 07/12
 *   o mínimo de RAM caiu 22,6 -> 19,5 -> 16,4 KB ao longo de dois OTAs). Agora espera a
 *   reconexão automática do core, pede nova associação aos 20 s (`WiFi.reconnect()`) e só
 *   reinicia o rádio aos 45 s, no máximo 1 vez por OTA. Cada tentativa loga a memória.
 * CHANGELOG 2026-12-07 (v5.30.1):
 * - FW-OTA-5: depois que o Wi-Fi volta, confere se o DNS já responde (até OTA_DNS_WAIT_MS)
 *   antes de abrir o download. Em 07/12 a tentativa 4 gastou 7 s e um backoff de 30 s com
 *   "DNS Failed" porque o roteador ainda estava subindo. O nome do servidor nunca vai ao log.
 * CHANGELOG 2026-12-06 (v5.28.1):
 * - Memória do OTA medida DEPOIS de liberar a sessão TLS do MQTT (livre >= 70 KB e maior bloco
 *   contíguo >= 20 KB). A 5.28.0 media ANTES (55 KB) e recusou um OTA que teria ~93 KB.
 * - Se mesmo assim faltar memória: grava o job na NVS (K_OTA_BOOTJOB), reinicia e baixa logo
 *   após o Wi-Fi conectar, ANTES do MQTT (memória limpa). Uma vez por comando; o job é apagado
 *   da NVS ao ser lido (sem laço de reboot). A URL pré-assinada vale 10 min.
 * - Antes do reboot de sucesso, a drenagem roda com o MQTT conectado (sem cartão, publica direto).
 * CHANGELOG 2026-11-23 (v5.25.0 (Fase 3B)):
 * - Observação pós-OTA: aprova a partição só após 90s CONTÍNUOS de MQTT e heap OK.
 * - Rollback causado por queda de energia/brownout (`power_loss_rollback`) não bloqueia a versão.
 * - IP rebaixado para DEBUG no log de reconexão.
 * CHANGELOG 2026-11-22 (v5.24.0):
 * - Revalida assinatura ECDSA P-256 sobre SHA-256 e bytes reais antes de `Update.end(true)`.
 * - Usa `OTA_S3_CA_BUNDLE` (Amazon Trust Services) no download S3 (MQTT mantém `AWS_CERT_CA`).
 * - Alerta no boot quando slot ativo tem tamanho < 0x1E0000 (mapa antigo).
 * - Garante válvula OFF antes de todo reboot/rollback, persiste `ota_rbwhy`,
 *   bloqueia versão em `ota_badver` para crash/bootloader rollback (nunca em
 *   `selftest_timeout`) e mantém `reason="ota_rollback"` com detalhe no `error`.
 * CHANGELOG 2026-11-21 (v5.23.1):
 * - Revalida allowlist estrita do bucket S3 antes de abrir a conexão HTTPS.
 * - Desativa redirecionamentos HTTP (`HTTPC_DISABLE_FOLLOW_REDIRECTS`) para bloquear
 *   redirecionamentos para hosts não autorizados durante o download do binário.
 * ===================================================================================
 */
#include "services/ota_manager.h"
#include "config/ota_ca_bundle.h"
#include "config/ota_signing_pubkey.h"
#include "core/ota_approval.h"
#include "core/ack_outbox.h"
#include "services/ota_signature.h"
#include "core/time_math.h"
#include "core/url_parts.h"
#include "core/ota_wifi_policy.h"
#include "core/ota_clean_boot.h"
#include "core/ota_probation.h"
#include "core/ota_guard.h"
#include "hal/rtc_time_service.h"
#include "core/valve_controller.h"
#include "hal/nvs_store.h"
#include "hal/sd_telemetry_wal.h"
#include "services/diagnostics_service.h"
#include "services/wdx_link.h"
#include "services/logger.h"
#include "services/blackbox.h"
#include "services/mqtt_link.h"
#include "tasks/rtos_sync.h"
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <Update.h>
#include <esp_ota_ops.h>
#include <esp_partition.h>
#include <esp_heap_caps.h>
#include <esp_system.h>
#include <esp_task_wdt.h>
#include <mbedtls/sha256.h>
#include "core/sha256_compat.h"  // v5.32.0 (FW-CORE-01): Mbed TLS 2.28 e 3.x

#if __has_include("secrets.h")
  #include "secrets.h"
#else
  #error "secrets.h não encontrado. Garanta que está em firmware/include/secrets.h"
#endif

volatile bool    g_otaInProgress     = false;
volatile bool    g_otaPreparing      = false;  // v5.33.2 (FW-OTA-RACE-01): job retirado da fila, download ainda não começou
volatile uint8_t g_otaProgressPct    = 0;
volatile uint8_t g_otaCurrentAttempt = 1;
OtaJobRequest    g_otaJob{};
static bool      s_otaJobFromBoot = false;  // v5.28.1: job recuperado da NVS neste boot

// v5.33.2 (FW-OTA-PROB-LOG-01): versão gravada na outra partição. nullptr = desconhecida (apaga a chave).
static void otaPrevVerStore(const char* version) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (version && version[0]) p.putString(K_OTA_PREV_VER, version);
  else if (p.isKey(K_OTA_PREV_VER)) p.remove(K_OTA_PREV_VER);
  p.end();
}

static bool isTrustedOtaUrlLocal(const char* url) {
  if (!url || url[0] == '\0') return false;
  if (strstr(url, "..") != nullptr) return false;
  if (strchr(url, '@') != nullptr || strchr(url, ' ') != nullptr ||
      strchr(url, '\r') != nullptr || strchr(url, '\n') != nullptr) {
    return false;
  }
  const size_t regLen = strlen(OTA_ALLOWED_URL_PREFIX_REGIONAL);
  const size_t glbLen = strlen(OTA_ALLOWED_URL_PREFIX_GLOBAL);
  return (strncmp(url, OTA_ALLOWED_URL_PREFIX_REGIONAL, regLen) == 0) ||
         (strncmp(url, OTA_ALLOWED_URL_PREFIX_GLOBAL, glbLen) == 0);
}

void triggerEmergencyOtaRollbackAndReboot(const char* failReasonLog) {
  const char* rbCode = (failReasonLog && failReasonLog[0] != '\0') ? failReasonLog : "selftest_timeout";
  LOGE("====================================================================");
  LOGE("[OTA][EMERGENCY-ROLLBACK] motivo=%s", rbCode);
  LOGE("====================================================================");

  // Segurança física obrigatória: garante relé desenergizado antes de drenar/reiniciar
  valveApplyCommand(false, 0);

  persistOtaRollbackReasonNVS(rbCode);
  {  // v5.34.0 (FW-LOG-RBINTENT-01): vale também para o reinício feito pelo ESP-IDF logo abaixo
    char why[32];
    snprintf(why, sizeof(why), "ota_rollback_%s", rbCode);
    restartIntentRecord(why);
  }
  if (strcmp(rbCode, "crash_after_ota") == 0) {
    Preferences pt;
    if (pt.begin(NVS_NS, true)) {
      String badTarget = pt.isKey(K_OTA_TARGET) ? pt.getString(K_OTA_TARGET, "") : "";
      pt.end();
      if (badTarget.length() > 0) {
        persistOtaBlockedVersionNVS(badTarget.c_str());
      }
    }
  }

  gracefulDrainBeforeOtaReboot("emergency_rollback");
  otaPrevVerStore(FW_VERSION);  // v5.33.2: depois da volta, a outra partição guarda esta versão

  Preferences p;
  if (p.begin(NVS_NS, false)) {
    if (p.isKey(K_OTA_SELFTEST)) p.remove(K_OTA_SELFTEST);
    p.end();
  }

  const esp_partition_t* otherPart = esp_ota_get_next_update_partition(NULL);
  if (otherPart != nullptr) {
    esp_app_desc_t appDesc{};
    esp_err_t descErr = esp_ota_get_partition_description(otherPart, &appDesc);
    if (descErr == ESP_OK) {
      esp_err_t err = esp_ota_set_boot_partition(otherPart);
      LOGE("[OTA][EMERGENCY-ROLLBACK] Revertendo partição de boot para '%s' (FW=%s, err=%d). Reiniciando...",
           otherPart->label, appDesc.version, static_cast<int>(err));
    } else {
      LOGE("[OTA][EMERGENCY-ROLLBACK] Partição secundária '%s' sem imagem válida (err=%d). Reiniciando partição atual...",
           otherPart->label, static_cast<int>(descErr));
    }
  } else {
    esp_ota_mark_app_invalid_rollback_and_reboot();
  }

  delay(300);
  ESP.restart();  // a intenção já foi gravada no começo da função
}

void inspectFlashPartitionsOnBoot() {
  const esp_partition_t* running = esp_ota_get_running_partition();
  const esp_partition_t* bootPart = esp_ota_get_boot_partition();
  const esp_partition_t* nextUpdate = esp_ota_get_next_update_partition(NULL);

  if (running) {
    safeCopy(g_runningPartition, sizeof(g_runningPartition), running->label);
    esp_ota_img_states_t otaState;
    esp_err_t err = esp_ota_get_state_partition(running, &otaState);
    if (err == ESP_OK && otaState == ESP_OTA_IMG_PENDING_VERIFY) {
      g_partitionNeedsVerify = true;
    }
    LOGM("[FLASH][PART] Rodando em '%s' (addr=0x%06lx size=%lu KB) | hw_pending_verify=%d | ota_key_id=%s",
         running->label,
         static_cast<unsigned long>(running->address),
         static_cast<unsigned long>(running->size / 1024UL),
         static_cast<int>(g_partitionNeedsVerify),
         OTA_SIGNING_KEY_ID);
    if (running->size < 0x1E0000UL) {
      LOGW("[FLASH][PART] Mapa de memória antigo detectado: regravar por USB com min_spiffs.csv");
    }
  }
  if (bootPart) {
    LOGD("[FLASH][PART] Boot partition configurada: '%s' (addr=0x%06lx)",
         bootPart->label, static_cast<unsigned long>(bootPart->address));
  }
  if (nextUpdate) {
    LOGD("[FLASH][PART] Próxima partição de destino OTA: '%s' (addr=0x%06lx max_size=%lu KB)",
         nextUpdate->label,
         static_cast<unsigned long>(nextUpdate->address),
         static_cast<unsigned long>(nextUpdate->size / 1024UL));
  }
}

bool approveHardwarePartitionIfStable() {
  if (!g_partitionNeedsVerify) return true;
  // v5.33.2 (FW-WDT-CHK-01): versão com alguma tarefa fora do watchdog não é aprovada: segue pendente e
  // o prazo de 10 min do auto-teste devolve a versão anterior (que tinha o watchdog completo).
  if (g_wdtAddFail.load() > 0) {
    LOGE("[OTA][SELF-TEST] %u tarefa(s) fora do watchdog: a partição '%s' NÃO será aprovada.",
         static_cast<unsigned>(g_wdtAddFail.load()), g_runningPartition);
    return false;
  }
  esp_err_t err = esp_ota_mark_app_valid_cancel_rollback();
  if (err == ESP_OK) {
    LOGM("[OTA][SELF-TEST] Estabilidade local comprovada! Partição '%s' (FW v%s) marcada como válida no Bootloader.",
         g_runningPartition, FW_VERSION);
  } else {
    // v5.33.0 (FW-OTA-APPROVE-01, F02): antes a pendência era apagada mesmo com erro (a placa dizia
    // "aprovada" e o bootloader não). Agora segue pendente: nova janela de MQTT ou o prazo de 10 min.
    LOGE("[OTA][SELF-TEST] Bootloader recusou a aprovação da partição '%s' (err=0x%x): segue pendente.",
         g_runningPartition, static_cast<unsigned>(err));
  }
  g_partitionNeedsVerify = otaapprove::stillPendingAfterMark(g_partitionNeedsVerify, err == ESP_OK);
  return !g_partitionNeedsVerify;
}

// ---------------------------------------------------------------------------------
// v5.33.0 (FW-OTA-PROB-01): período de experiência de 24 h depois da aprovação
// ---------------------------------------------------------------------------------
static bool     s_probActive        = false;
static uint32_t s_probApprovedEpoch = 0;
static uint32_t s_probLastTickMs    = 0;

static void otaProbationClearKeys(Preferences& p) {
  if (p.isKey(K_OTA_PROB_VER)) p.remove(K_OTA_PROB_VER);
  if (p.isKey(K_OTA_PROB_CMD)) p.remove(K_OTA_PROB_CMD);
  if (p.isKey(K_OTA_PROB_T))   p.remove(K_OTA_PROB_T);
  if (p.isKey(K_OTA_PROB_N))   p.remove(K_OTA_PROB_N);
}

static otaprob::ResetKind otaProbResetKind(esp_reset_reason_t rr) {
  if (rr == ESP_RST_PANIC || rr == ESP_RST_INT_WDT || rr == ESP_RST_TASK_WDT || rr == ESP_RST_WDT) {
    return otaprob::ResetCrash;
  }
  if (rr == ESP_RST_POWERON || rr == ESP_RST_BROWNOUT) return otaprob::ResetPower;
  return otaprob::ResetNormal;
}

static void otaProbationStart(const char* otaCmd) {
  uint32_t nowEp = g_timeSynced ? epochNow() : 0;
  if (!isValidEpoch(nowEp)) nowEp = 0;
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  p.putString(K_OTA_PROB_VER, FW_VERSION);
  p.putString(K_OTA_PROB_CMD, (otaCmd && otaCmd[0]) ? otaCmd : "");
  p.putUInt(K_OTA_PROB_T, nowEp);
  p.putUChar(K_OTA_PROB_N, 0);
  p.end();
  s_probActive = true;
  s_probApprovedEpoch = nowEp;
  LOGM("[OTA][PROBATION] v%s em experiência por %lu h: %u travamentos nesse período = volta para a versão anterior.",
       FW_VERSION, static_cast<unsigned long>(OTA_PROBATION_PERIOD_S / 3600UL),
       static_cast<unsigned>(OTA_PROBATION_CRASH_LIMIT));
}

void otaProbationOnBoot() {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (!p.isKey(K_OTA_PROB_VER)) { p.end(); return; }
  String ver = p.getString(K_OTA_PROB_VER, "");
  otaprob::State st;
  st.active = true;
  st.crashes = p.getUChar(K_OTA_PROB_N, 0);
  const esp_reset_reason_t rr = esp_reset_reason();
  const otaprob::Action act = otaprob::onBoot(st, ver.equalsIgnoreCase(FW_VERSION), otaProbResetKind(rr),
                                              OTA_PROBATION_CRASH_LIMIT);
  if (!st.active) {  // outra versão foi instalada depois da aprovação: o período não vale mais
    otaProbationClearKeys(p);
    p.end();
    return;
  }
  s_probActive = true;
  s_probApprovedEpoch = p.getUInt(K_OTA_PROB_T, 0);
  if (act == otaprob::None) {
    p.end();
    LOGI("[OTA][PROBATION] v%s em experiência (travamentos desde a aprovação: %u de %u).",
         FW_VERSION, static_cast<unsigned>(st.crashes), static_cast<unsigned>(OTA_PROBATION_CRASH_LIMIT));
    return;
  }
  p.putUChar(K_OTA_PROB_N, st.crashes);
  if (act == otaprob::Count) {
    p.end();
    LOGW("[OTA][PROBATION] Travamento %u de %u nas 24 h de experiência da v%s.",
         static_cast<unsigned>(st.crashes), static_cast<unsigned>(OTA_PROBATION_CRASH_LIMIT), FW_VERSION);
    return;
  }

  // Rollback: a outra partição precisa ter uma imagem válida, de outra versão, não marcada como ruim.
  String cmd = p.getString(K_OTA_PROB_CMD, "");
  const esp_partition_t* other = esp_ota_get_next_update_partition(NULL);
  esp_app_desc_t desc{};
  const bool valid = (other != nullptr) && (esp_ota_get_partition_description(other, &desc) == ESP_OK);
  bool markedBad = false;
  esp_ota_img_states_t otherState;
  if (valid && esp_ota_get_state_partition(other, &otherState) == ESP_OK) {
    markedBad = (otherState == ESP_OTA_IMG_INVALID || otherState == ESP_OTA_IMG_ABORTED);
  }
  // v5.33.2 (FW-OTA-PROB-LOG-01): a versão da outra partição vem da NVS (o desc.version é o texto do ESP-IDF).
  const String prevVer = p.isKey(K_OTA_PREV_VER) ? p.getString(K_OTA_PREV_VER, "") : String("");
  const otaprob::RollbackCheck rbc = otaprob::rollbackCheck(valid, markedBad, prevVer.c_str(), FW_VERSION);
  const char* prevShown = otaprob::looksLikeVersion(prevVer.c_str()) ? prevVer.c_str() : "?";
  if (!otaprob::rollbackAllowed(rbc)) {
    otaProbationClearKeys(p);  // sem volta possível: não tenta de novo a cada boot
    p.end();
    s_probActive = false;
    LOGE("[OTA][PROBATION] v%s travou %u vezes, mas não dá para voltar (%s); fica nesta "
         "(o modo seguro continua protegendo a válvula).", FW_VERSION, static_cast<unsigned>(st.crashes),
         rbc == otaprob::RbNoValidApp ? "a outra partição não tem imagem válida" :
         rbc == otaprob::RbMarkedBad ? "a outra partição está marcada como ruim" :
         "a outra partição tem esta mesma versão");
    return;
  }
  // Recibo para a nuvem: a versão anterior (inclusive a 5.32.2) manda `ota_rollback` ao conectar,
  // porque encontra o OTA pendente com outra versão-alvo (confirmOtaSelfTestAfterMqttConnected).
  if (cmd.length() > 0) {
    p.putString(K_OTA_CMD, cmd.c_str());
    p.putString(K_OTA_TARGET, FW_VERSION);
  }
  p.putString(K_OTA_RBWHY, "probation_crash");
  p.putString(K_OTA_PREV_VER, FW_VERSION);  // v5.33.2: depois da volta, a outra partição guarda esta versão
  otaProbationClearKeys(p);
  p.end();
  rbRecordReasonOnly("probation_crash");  // v5.33.2 (FW-RBWHY-01): sys.rb_why do boot seguinte
  persistOtaBlockedVersionNVS(FW_VERSION);
  valveApplyCommand(false, 0);  // a válvula já nasce fechada; reforço antes de trocar de versão
  const esp_err_t err = esp_ota_set_boot_partition(other);
  LOGE("====================================================================");
  LOGE("[OTA][PROBATION] v%s travou %u vezes nas 24 h de experiência: voltando para v%s ('%s', err=%d)%s.",
       FW_VERSION, static_cast<unsigned>(st.crashes), prevShown, other->label, static_cast<int>(err),
       rbc == otaprob::RbOkUnknownVersion ? " (versão anterior não registrada: OTA feito por firmware < 5.33.2)" : "");
  LOGE("====================================================================");
  if (err != ESP_OK) return;  // não deu para trocar: segue nesta versão (modo seguro ativo)
  delay(300);
  restartWithIntent("probation_crash");  // v5.34.0 (FW-LOG-RBINTENT-01)
}

void otaProbationTick(uint32_t nowMs) {
  if (!s_probActive) return;
  if (s_probLastTickMs != 0 && !elapsedAtLeast(nowMs, s_probLastTickMs, OTA_PROBATION_TICK_MS)) return;
  s_probLastTickMs = nowMs ? nowMs : 1;
  const uint32_t nowEp = g_timeSynced ? epochNow() : 0;
  if (!otaprob::finished(s_probApprovedEpoch, nowEp, isValidEpoch(nowEp), uptimeMs64(), OTA_PROBATION_PERIOD_S)) {
    return;
  }
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  otaProbationClearKeys(p);
  p.end();
  s_probActive = false;
  LOGM("[OTA][PROBATION] v%s passou pelas %lu h de experiência: versão definitiva.", FW_VERSION,
       static_cast<unsigned long>(OTA_PROBATION_PERIOD_S / 3600UL));
}

void confirmOtaSelfTestAfterMqttConnected() {
  if (!approveHardwarePartitionIfStable()) return;  // v5.33.0 (F02): marca da NVS e ACK esperam a aprovação real

  if (g_appSelfTestPending) {
    g_appSelfTestPending = false;
    LOGI("[OTA][SELF-TEST] Conectividade mTLS AWS IoT comprovada na v%s (%s)! Self-Test concluído.",
         FW_VERSION, g_runningPartition);
  }

  Preferences p;
  if (!p.begin(NVS_NS, false)) return;

  if (p.isKey(K_OTA_SELFTEST)) {
    p.remove(K_OTA_SELFTEST);
  }

  String otaCmd    = p.isKey(K_OTA_CMD) ? p.getString(K_OTA_CMD, "") : "";
  String otaTarget = p.isKey(K_OTA_TARGET) ? p.getString(K_OTA_TARGET, "") : "";
  String otaRbWhy  = p.isKey(K_OTA_RBWHY) ? p.getString(K_OTA_RBWHY, "") : "";
  if (p.isKey(K_OTA_RBWHY)) {
    p.remove(K_OTA_RBWHY);
  }

  if (otaCmd.length() > 0) {
    p.remove(K_OTA_CMD);
    p.remove(K_OTA_TARGET);
    p.end();

    if (otaTarget.equalsIgnoreCase(FW_VERSION)) {
      LOGM("[OTA][VERIFY] Boot pós-OTA confirmado na versão alvo v%s (cmd=%s)!",
           FW_VERSION, otaCmd.c_str());
      otaProbationStart(otaCmd.c_str());  // v5.33.0 (FW-OTA-PROB-01)
    } else {
      esp_reset_reason_t rr = esp_reset_reason();
      bool powerCaused = (rr == ESP_RST_POWERON || rr == ESP_RST_BROWNOUT);
      const char* detailWhy = (otaRbWhy.length() > 0) ? otaRbWhy.c_str()
                            : (powerCaused ? "power_loss_rollback" : "bootloader_rollback");
      LOGE("[OTA][ROLLBACK] Detectado Auto-Rollback! Esperado v%s, placa iniciou na v%s (cmd=%s why=%s).",
           otaTarget.c_str(), FW_VERSION, otaCmd.c_str(), detailWhy);
      if (otaTarget.length() > 0 &&
          (strcmp(detailWhy, "crash_after_ota") == 0 ||
           strcmp(detailWhy, "bootloader_rollback") == 0)) {
        persistOtaBlockedVersionNVS(otaTarget.c_str());
      }
      // Mantém reason="ota_rollback" (exigido pelo AckToFirestore para reabrir comando terminal)
      // e envia o detalhe específico no campo error.
      enqueueAck(otaCmd.c_str(), "failed", "ota", 0, "ota_rollback", detailWhy);
    }
  } else {
    p.end();
  }
}

// ---------------------------------------------------------------------------------
// Observação pós-OTA (v5.25.0 (Fase 3B))
// ---------------------------------------------------------------------------------
static bool     s_otaObsActive   = false;
static uint32_t s_otaObsStartMs  = 0;
static bool     s_otaObsMqttSeen = false;
static bool     s_otaObsHeapWarned = false;

bool otaSelfTestMqttSeen() {
  return s_otaObsMqttSeen;
}

void otaOnMqttConnected() {
  if (!g_partitionNeedsVerify && !g_appSelfTestPending) {
    confirmOtaSelfTestAfterMqttConnected();
    return;
  }
  s_otaObsMqttSeen = true;
  if (!s_otaObsActive) {
    s_otaObsActive = true;
    s_otaObsStartMs = msNow();
    LOGI("[OTA][OBSERVE] MQTT ok na v%s. Observando %lus continuos antes de aprovar a particao '%s'...",
         FW_VERSION, static_cast<unsigned long>(OTA_OBSERVATION_STABLE_MS / 1000UL), g_runningPartition);
  }
}

void otaObservationTick(bool mqttConnectedNow) {
  if (!s_otaObsActive) return;
  if (!mqttConnectedNow) {
    s_otaObsActive = false;
    LOGW("[OTA][OBSERVE] MQTT caiu durante a observacao; contagem reinicia na proxima conexao.");
    return;
  }
  if (otaSignatureSelfTestFailed()) {
    // v5.33.0 (FW-OTA-APPROVE-01, F01): versão com o verificador do OTA quebrado nunca é aprovada
    // (aprovada, recusaria todo OTA seguinte). O prazo absoluto de 10 min devolve a versão anterior.
    s_otaObsActive = false;
    LOGE("[OTA][OBSERVE] Verificador do OTA reprovado neste boot: v%s NAO sera aprovada; a volta vem no prazo de 10 min.",
         FW_VERSION);
    return;
  }
  if (!elapsedAtLeast(msNow(), s_otaObsStartMs, OTA_OBSERVATION_STABLE_MS)) return;
  uint32_t freeHeap = esp_get_free_heap_size();
  if (freeHeap < OTA_OBSERVATION_MIN_HEAP_BYTES) {
    if (!s_otaObsHeapWarned) {
      s_otaObsHeapWarned = true;
      LOGW("[OTA][OBSERVE] Heap baixo (%lu B < %lu B); aprovacao adiada.",
           static_cast<unsigned long>(freeHeap),
           static_cast<unsigned long>(OTA_OBSERVATION_MIN_HEAP_BYTES));
    }
    return;  // o prazo absoluto de 10 min continua valendo
  }
  s_otaObsActive = false;
  LOGM("[OTA][OBSERVE] %lus continuos de MQTT (heap=%lu B). Aprovando particao.",
       static_cast<unsigned long>(OTA_OBSERVATION_STABLE_MS / 1000UL),
       static_cast<unsigned long>(freeHeap));
  confirmOtaSelfTestAfterMqttConnected();
  if (g_partitionNeedsVerify) {
    // v5.33.0 (F02): o bootloader recusou; tenta de novo depois de outra janela contínua de MQTT
    // (o prazo absoluto de 10 min continua valendo).
    s_otaObsActive = true;
    s_otaObsStartMs = msNow();
    return;
  }
  // v5.25.1 (Fase 3B): avisa a nuvem imediatamente que a particao foi aprovada
  // (presenca com ota_pending_verify=false), sem esperar o heartbeat de 5 min.
  publishPresenceOnline("heartbeat");
}

// ===================================================================================
// v5.28.1: JOB OTA QUE SOBREVIVE A UM REBOOT (download com memória limpa)
// ===================================================================================
static bool persistOtaBootJob(const OtaJobRequest& job) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return false;
  size_t n = p.putBytes(K_OTA_BOOTJOB, &job, sizeof(job));
  p.end();
  return n == sizeof(job);
}

void otaLoadBootJobIfAny() {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (!p.isKey(K_OTA_BOOTJOB)) { p.end(); return; }
  OtaJobRequest job{};
  size_t n = p.getBytesLength(K_OTA_BOOTJOB) == sizeof(job) ? p.getBytes(K_OTA_BOOTJOB, &job, sizeof(job)) : 0;
  p.remove(K_OTA_BOOTJOB);  // uma chance só: se este boot falhar, não entra em laço
  p.end();
  if (n != sizeof(job)) {
    LOGW("[OTA][BOOTJOB] Job OTA na NVS com tamanho inesperado; descartado.");
    return;
  }
  job.commandId[sizeof(job.commandId) - 1] = '\0';
  job.targetVersion[sizeof(job.targetVersion) - 1] = '\0';
  job.expectedSha256[sizeof(job.expectedSha256) - 1] = '\0';
  job.otaUrl[sizeof(job.otaUrl) - 1] = '\0';
  job.signatureB64[sizeof(job.signatureB64) - 1] = '\0';
  job.sigAlg[sizeof(job.sigAlg) - 1] = '\0';
  if (!lockSem(otaMutex, 100)) return;
  g_otaJob = job;
  g_otaJob.pending = true;
  s_otaJobFromBoot = true;
  unlockSem(otaMutex);
  LOGI("[OTA][BOOTJOB] Job OTA retomado após reboot de memória: cmd=%s alvo=v%s (download antes do MQTT).",
       g_otaJob.commandId, g_otaJob.targetVersion);
}

bool otaBootJobHoldsMqtt() {
  return s_otaJobFromBoot && g_otaJob.pending && msNow() < OTA_BOOTJOB_HOLD_MQTT_MS;
}

bool scheduleOtaJob(const char* cmdId, const char* version, const char* sha256,
                    const char* url, uint32_t fileSize,
                    const char* sigB64, const char* sigAlg) {
  if (!lockSem(otaMutex, 100)) return false;
  if (g_otaJob.pending || g_otaInProgress) {
    unlockSem(otaMutex);
    return false;
  }

  safeCopy(g_otaJob.commandId, sizeof(g_otaJob.commandId), cmdId);
  safeCopy(g_otaJob.targetVersion, sizeof(g_otaJob.targetVersion), version);
  safeCopy(g_otaJob.expectedSha256, sizeof(g_otaJob.expectedSha256), sha256);
  safeCopy(g_otaJob.otaUrl, sizeof(g_otaJob.otaUrl), url);
  safeCopy(g_otaJob.signatureB64, sizeof(g_otaJob.signatureB64), sigB64);
  safeCopy(g_otaJob.sigAlg, sizeof(g_otaJob.sigAlg), sigAlg);
  g_otaJob.expectedSize = fileSize;
  g_otaJob.cleanBoots = 0;  // v5.30.6: reinícios limpos usados por este job
  g_otaJob.pending = true;

  unlockSem(otaMutex);
  LOGM("[OTA][SCHED] Job OTA agendado: cmd=%s target=v%s expectedSize=%lu B sha256=%.12s sig_len=%u",
       cmdId, version, static_cast<unsigned long>(fileSize), sha256,
       static_cast<unsigned>(sigB64 ? strlen(sigB64) : 0));
  return true;
}

// v5.30.2 (FW-MEM-4): reinício completo do rádio no máximo 1 vez por job de OTA.
static bool s_otaRadioRestartUsed = false;

bool waitWifiForOtaRetry(uint32_t maxWaitMs) {
  if (WiFi.status() == WL_CONNECTED) return true;
  LOGW("[OTA][NET-RECOVERY] Wi-Fi desconectado! Aguardando a reconexão por até %lus (rádio ligado)...",
       static_cast<unsigned long>(maxWaitMs / 1000UL));
  // v5.30.2: o core (autoReconnect, padrão) já tenta de novo a cada desconexão. Desligar e
  // religar o rádio a cada tentativa realocava os buffers do Wi-Fi e fragmentava a RAM.
  bool lightDone = false;
  uint32_t start = msNow();
  while (!timeReached(msNow(), start + maxWaitMs)) {
#ifdef ESP32
    wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
    if (WiFi.status() == WL_CONNECTED) {
      LOGD("[OTA][NET-RECOVERY] Wi-Fi restabelecido em %lu ms! RSSI=%d dBm",  // v5.34.0 (FW-LOG-MASK-01): sem IP
           static_cast<unsigned long>(msNow() - start), WiFi.RSSI());
      return true;
    }
    uint32_t el = msNow() - start;
    switch (otawifi::next(el, lightDone, s_otaRadioRestartUsed, OTA_WIFI_LIGHT_RECONNECT_MS,
                          OTA_WIFI_FULL_RESTART_MS)) {
      case otawifi::Reassociate:
        lightDone = true;
        LOGD("[OTA][NET-RECOVERY] Pedindo nova associação ao roteador (sem desligar o rádio)...");
        WiFi.reconnect();
        break;
      case otawifi::RestartRadio:
        s_otaRadioRestartUsed = true;
        lightDone = true;
        LOGW("[OTA][NET-RECOVERY] Sem Wi-Fi há %lus: reiniciando o rádio (1 vez por OTA)...",
             static_cast<unsigned long>(el / 1000UL));
        WiFi.disconnect(true);
        WiFi.mode(WIFI_STA);
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
        break;
      case otawifi::Wait:
      default:
        break;
    }
    vTaskDelay(pdMS_TO_TICKS(250));
  }
  return (WiFi.status() == WL_CONNECTED);
}

// v5.30.1 (FW-OTA-5): DNS pronto antes de gastar uma tentativa. Devolve false só se o tempo
// acabar sem resposta (o download é tentado assim mesmo, como antes).
static bool waitDnsForOta(const char* url, uint32_t maxWaitMs) {
  char host[128];
  if (!urlparts::host(url, host, sizeof(host))) return true;  // URL fora do padrão: o HTTP decide
  uint32_t start = msNow();
  uint32_t tries = 0;
  for (;;) {
#ifdef ESP32
    wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
    IPAddress ip;
    tries++;
    if (WiFi.hostByName(host, ip) == 1) {
      if (tries > 1) {
        LOGI("[OTA][DNS] DNS respondeu na consulta %lu (%lu ms).", static_cast<unsigned long>(tries),
             static_cast<unsigned long>(msNow() - start));
      }
      return true;
    }
    if (WiFi.status() != WL_CONNECTED) return false;
    if (timeReached(msNow(), start + maxWaitMs)) {
      LOGW("[OTA][DNS] DNS sem resposta por %lu s (%lu consultas); tentando o download assim mesmo.",
           static_cast<unsigned long>((msNow() - start) / 1000UL), static_cast<unsigned long>(tries));
      return false;
    }
    if (tries == 1) LOGW("[OTA][DNS] DNS ainda sem resposta (roteador ligando?); aguardando até %lu s...",
                         static_cast<unsigned long>(maxWaitMs / 1000UL));
    uint32_t t0 = msNow();
    while (!timeReached(msNow(), t0 + OTA_DNS_RETRY_MS)) {
#ifdef ESP32
      wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
      vTaskDelay(pdMS_TO_TICKS(100));
    }
  }
}

void executePendingOtaJobIfAny() {
  // v5.28.1: job do boot espera o Wi-Fi conectar (a task Net cuida disso) por até 90 s.
  if (s_otaJobFromBoot && g_otaJob.pending && WiFi.status() != WL_CONNECTED &&
      msNow() < OTA_BOOTJOB_HOLD_MQTT_MS) {
    return;
  }
  if (!lockSem(otaMutex, 20)) return;
  if (!g_otaJob.pending) {
    unlockSem(otaMutex);
    return;
  }
  // v5.33.2 (FW-OTA-RACE-01): a marca liga ANTES de o job sair da fila e só desliga quando esta função
  // termina (qualquer return). Assim botão, agenda e emergência nunca veem "nada em andamento" no meio.
  otaguard::FlagGuard preparingGuard(g_otaPreparing);
  OtaJobRequest jobCopy = g_otaJob;  // v5.28.1: para regravar na NVS se precisar reiniciar
  const bool jobFromBoot = s_otaJobFromBoot;

  char cmdId[48];
  char targetVer[24];
  char expectedSha256[65];
  char localSigB64[104];
  char localSigAlg[24];
  static char localOtaUrl[1600];
  uint32_t expectedSize = g_otaJob.expectedSize;

  safeCopy(cmdId, sizeof(cmdId), g_otaJob.commandId);
  safeCopy(targetVer, sizeof(targetVer), g_otaJob.targetVersion);
  safeCopy(expectedSha256, sizeof(expectedSha256), g_otaJob.expectedSha256);
  safeCopy(localSigB64, sizeof(localSigB64), g_otaJob.signatureB64);
  safeCopy(localSigAlg, sizeof(localSigAlg), g_otaJob.sigAlg);
  safeCopy(localOtaUrl, sizeof(localOtaUrl), g_otaJob.otaUrl);
  g_otaJob.pending = false;
  unlockSem(otaMutex);

  LOGI("====================================================================");
  LOGM("[OTA][START] Iniciando procedimento OTA: cmd=%s | atual=v%s (%s) -> alvo=v%s",
       cmdId, FW_VERSION, g_runningPartition, targetVer);
  LOGI("====================================================================");

  if (!isTrustedOtaUrlLocal(localOtaUrl)) {
    LOGE("[OTA][SECURITY] URL OTA rejeitada na execução: host não pertence ao bucket S3 oficial!");
    publishOrQueueAck(cmdId, "failed", "ota", 0, "invalid_payload", "ota_url_untrusted_host");
    return;
  }

  // v5.30.6 (FW-MEM-3): validade REAL da URL pré-assinada (X-Amz-Date + X-Amz-Expires). Com o
  // reinício limpo, o prazo do download passa a respeitar a URL (e não só os 480 s fixos), e um
  // job velho (URL vencida) é recusado na hora em vez de insistir em HTTP 403.
  const uint32_t urlExpiry = otaclean::urlExpiryEpoch(localOtaUrl);
  auto urlLeftNow = [&]() -> int32_t {
    uint32_t nowEp = epochNow();
    return otaclean::secondsLeft(urlExpiry, nowEp, isValidEpoch(nowEp));
  };
  {
    int32_t left = urlLeftNow();
    if (left == otaclean::kUnknownLeft) {
      LOGW("[OTA][URL] Validade da URL desconhecida (%s); vale o prazo fixo de %lu s.",
           urlExpiry ? "relógio ainda sem hora válida" : "URL sem data",
           static_cast<unsigned long>(OTA_RESUME_BUDGET_MS / 1000UL));
    } else if (otaclean::budgetMs(OTA_RESUME_BUDGET_MS, left, OTA_URL_EXPIRY_MARGIN_S) == 0) {
      LOGE("[OTA][URL] A URL do OTA expirou (restam %ld s, margem %ld s): peça o OTA de novo pelo site.",
           static_cast<long>(left), static_cast<long>(OTA_URL_EXPIRY_MARGIN_S));
      s_otaJobFromBoot = false;
      publishOrQueueAck(cmdId, "failed", "ota", 0, "ota_http_failed", "presigned_url_expired");
      return;
    } else {
      LOGI("[OTA][URL] A URL do OTA vale por mais %ld s.", static_cast<long>(left));
    }
  }

  bool valveCurrentlyOn = false;
  uint32_t dummyOff = 0;
  valveReadStateAtomic(valveCurrentlyOn, dummyOff);
  if (valveCurrentlyOn) {
    LOGE("[OTA][ABORT] Válvula aberta detectada antes do download! Abortando OTA por segurança física.");
    publishOrQueueAck(cmdId, "failed", "ota", 0, "ota_valve_busy", "valve_open_during_ota");
    return;
  }

  const esp_partition_t* nextPart = esp_ota_get_next_update_partition(NULL);
  if (!nextPart) {
    LOGE("[OTA][ABORT] Nenhuma partição OTA secundária encontrada na tabela de partições!");
    publishOrQueueAck(cmdId, "failed", "ota", 0, "ota_flash_error", "no_ota_partition");
    return;
  }
  if (expectedSize > 0 && expectedSize > nextPart->size) {
    LOGE("[OTA][ABORT] Binário (%lu B) excede o tamanho da partição '%s' (%lu B)!",
         static_cast<unsigned long>(expectedSize), nextPart->label, static_cast<unsigned long>(nextPart->size));
    publishOrQueueAck(cmdId, "failed", "ota", 0, "ota_flash_error", "firmware_exceeds_partition");
    return;
  }

  // v5.28.1: sem cartão, as amostras do download não teriam onde ficar antes do reboot.
  if (!g_sdOk) {
    LOGW("[OTA][SD] Cartão indisponível: tentando remontar antes do download...");
    if (sdInit()) sdReconcilePendingState("reinit");
  }

  // v5.28.1: medir aqui é só registro. A decisão vem DEPOIS de liberar o TLS do MQTT.
  uint32_t heapBefore = esp_get_free_heap_size();
  LOGI("[OTA][MEM] Antes de liberar o MQTT: livre=%lu B | maior bloco=%lu B | mínimo histórico=%lu B",
       static_cast<unsigned long>(heapBefore),
       static_cast<unsigned long>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT)),
       static_cast<unsigned long>(esp_get_minimum_free_heap_size()));

  if (!jobFromBoot) {
    publishOrQueueAck(cmdId, "started", "ota", 0, nullptr, nullptr);
    flushAckQueueTick();
    for (int i = 0; i < 5; i++) {
      if (client.connected()) client.loop();
      vTaskDelay(pdMS_TO_TICKS(40));
    }
  } else {
    // v5.30.6: o ACK "started" saiu antes do reinício limpo; não repete (evita 2 "iniciado" no histórico).
    LOGI("[OTA][CLEAN-BOOT] Job retomado depois do reinício limpo (%u de %u reinício(s) usados).",
         static_cast<unsigned>(jobCopy.cleanBoots), static_cast<unsigned>(OTA_CLEAN_BOOT_MAX));
  }

  // v5.34.1 (FW-OTA-PRES-01): o disconnect() abaixo é "educado" (pacote DISCONNECT), e aí o broker
  // DESCARTA o LWT: sem isto a presença retida ficava "online" durante todo o download (até 12 min +
  // reinícios) e, se o OTA falhasse sem internet, continuava "online" (TB-46 de 16/12: LIGAR aceito
  // às 04:37:47Z com a estação fora). Mesma sessão (session_seq) da birth: a nuvem aceita como o
  // encerramento dela. Depois: sucesso = "ota_reboot" + birth da versão nova; falha = birth normal
  // quando o MQTT volta. Vale também para o job do reinício limpo se o MQTT chegou a conectar.
  if (g_mqttConnected && client.connected()) {
    publishPresenceOffline("ota_download");
    for (int i = 0; i < 3; i++) {
      client.loop();
      vTaskDelay(pdMS_TO_TICKS(40));
    }
  }
  LOGD("[OTA][NET] Liberando conexão TLS do MQTT para alocar buffer TLS de download S3...");
  client.disconnect();
  net.stop();
  g_mqttConnected = false;
  vTaskDelay(pdMS_TO_TICKS(100));

  uint32_t heapForHttps = esp_get_free_heap_size();
  uint32_t blockForHttps = heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);
  LOGI("[OTA][MEM] Heap livre após liberar MQTT TLS: %lu bytes (+%ld B liberados) | maior bloco=%lu B",
       static_cast<unsigned long>(heapForHttps),
       static_cast<long>(heapForHttps) - static_cast<long>(heapBefore),
       static_cast<unsigned long>(blockForHttps));

  // v5.30.6 (FW-MEM-3): OTA em BOOT LIMPO por padrão. O heap do ESP32 não se desfragmenta; o único
  // "reset" de RAM é reiniciar. Medido em 08/12: 83,7 KB livres aqui contra ~201 KB logo após o boot;
  // o handshake TLS com o S3 consome ~65 KB no pico. Sem cartão o reinício só acontece se faltar RAM
  // (as leituras da RAM não teriam onde ficar). Limite de reinícios por job e tempo mínimo de URL.
  const bool lowMem = heapForHttps < OTA_MIN_FREE_HEAP_AFTER_RELEASE_BYTES || blockForHttps < OTA_MIN_LARGEST_BLOCK_BYTES;
  otaclean::StartInput sin{};
  sin.fromBoot = jobFromBoot;
  sin.alwaysClean = OTA_CLEAN_BOOT_ALWAYS;
  sin.sdOk = g_sdOk;
  sin.lowMem = lowMem;
  sin.pendingVerify = g_partitionNeedsVerify || g_appSelfTestPending;  // reiniciar agora = rollback
  sin.cleanBoots = jobCopy.cleanBoots;
  sin.maxCleanBoots = OTA_CLEAN_BOOT_MAX;
  sin.urlLeftS = urlLeftNow();
  sin.minLeftS = OTA_CLEAN_BOOT_MIN_URL_LEFT_S;
  otaclean::StartAction startAction = otaclean::decideStart(sin);
  if (startAction == otaclean::StartAction::CleanReboot) {
    jobCopy.cleanBoots++;
    if (persistOtaBootJob(jobCopy)) {
      if (lowMem) {
        LOGW("[OTA][MEM] Memória insuficiente (livre=%lu < %lu ou bloco=%lu < %lu). Reiniciando para baixar com memória limpa...",
             static_cast<unsigned long>(heapForHttps), static_cast<unsigned long>(OTA_MIN_FREE_HEAP_AFTER_RELEASE_BYTES),
             static_cast<unsigned long>(blockForHttps), static_cast<unsigned long>(OTA_MIN_LARGEST_BLOCK_BYTES));
      } else {
        LOGI("[OTA][CLEAN-BOOT] Reiniciando para baixar com a memória limpa (padrão desde a 5.30.6): agora livre=%lu B, maior bloco=%lu B.",
             static_cast<unsigned long>(heapForHttps), static_cast<unsigned long>(blockForHttps));
      }
      valveApplyCommand(false, 0);
      gracefulDrainBeforeOtaReboot(lowMem ? "ota_memory_reboot" : "ota_clean_boot");
      delay(300);
      restartWithIntent(lowMem ? "ota_memory_reboot" : "ota_clean_boot");  // v5.34.0 (FW-LOG-RBINTENT-01)
      return;
    }
    jobCopy.cleanBoots--;
    LOGW("[OTA][CLEAN-BOOT] Não consegui gravar o job na NVS; %s",
         lowMem ? "sem RAM suficiente o download não pode seguir." : "baixando sem reiniciar.");
  } else if (!jobFromBoot && OTA_CLEAN_BOOT_ALWAYS && !lowMem) {
    LOGW("[OTA][CLEAN-BOOT] Baixando sem reiniciar (%s): livre=%lu B, maior bloco=%lu B.",
         (g_partitionNeedsVerify || g_appSelfTestPending) ? "firmware atual ainda em observação" :
         !g_sdOk ? "cartão indisponível" :
         (jobCopy.cleanBoots >= OTA_CLEAN_BOOT_MAX ? "limite de reinícios do job" : "pouco tempo de URL"),
         static_cast<unsigned long>(heapForHttps), static_cast<unsigned long>(blockForHttps));
  }
  if (lowMem) {
    LOGE("[OTA][ABORT] Memória insuficiente mesmo após liberar o MQTT%s (livre=%lu B, bloco=%lu B).",
         jobFromBoot ? " e com memória limpa" : "",
         static_cast<unsigned long>(heapForHttps), static_cast<unsigned long>(blockForHttps));
    s_otaJobFromBoot = false;
    publishOrQueueAck(cmdId, "failed", "ota", 0, "ota_low_heap", "insufficient_ram");
    return;
  }
  s_otaJobFromBoot = false;

  persistOtaInProgressNVS(cmdId);
  g_otaInProgress = true;
  g_otaProgressPct = 0;

  const char* finalFailReason = "ota_http_failed";
  char finalFailError[48] = "download_failed";
  bool otaSuccess = false;
  uint32_t tGlobalOtaStart = msNow();

  // v5.29.0 (FW-OTA-4): download RETOMÁVEL. Em 07/12 o roteador caiu com 92% baixado; as
  // tentativas seguintes vieram em 4 s e 6 s, recomeçando do zero, e o OTA falhou. Agora a
  // partição (Update) e o SHA-256 são abertos UMA vez; se a conexão cair, a próxima tentativa
  // espera a rede (até o prazo da URL pré-assinada) e pede só o que falta ("Range: bytes=N-").
  // O hash incremental continua valendo porque os bytes chegam em ordem. Se o servidor ignorar
  // o Range (200) ou o Content-Range não bater, recomeça do zero (nunca grava fora de ordem).
  // v5.30.6: prazo = o menor entre 480 s e o que a URL pré-assinada ainda vale (menos a margem).
  uint32_t budgetMsNow = otaclean::budgetMs(OTA_RESUME_BUDGET_MS, urlLeftNow(), OTA_URL_EXPIRY_MARGIN_S);
  if (budgetMsNow == 0) budgetMsNow = 1000UL;  // venceu durante a preparação: o laço termina com ota_deadline
  LOGI("[OTA][URL] Prazo do download: %lu s.", static_cast<unsigned long>(budgetMsNow / 1000UL));
  const uint32_t deadlineMs = tGlobalOtaStart + budgetMsNow;
  s_otaRadioRestartUsed = false;  // v5.30.2 (FW-MEM-4): vale por job de OTA
  mbedtls_sha256_context shaCtx;
  mbedtls_sha256_init(&shaCtx);
  bool updateOpen = false;
  bool shaOpen = false;
  size_t totalWritten = 0;
  size_t totalTarget = expectedSize;
  static uint8_t chunkBuf[OTA_CHUNK_SIZE];
  int lastLoggedDecile = -1;
  bool nonRetryable = false;
  uint32_t attempt = 0;

  auto restartFromZero = [&](const char* why) {
    if (updateOpen) { Update.abort(); updateOpen = false; }
    if (shaOpen) { mbedtls_sha256_free(&shaCtx); mbedtls_sha256_init(&shaCtx); shaOpen = false; }
    if (totalWritten > 0) {
      LOGW("[OTA][RESUME] Recomeçando do zero (%s); %lu B descartados.", why, static_cast<unsigned long>(totalWritten));
    }
    totalWritten = 0;
    lastLoggedDecile = -1;
    g_otaProgressPct = 0;
  };

  while (!otaSuccess && !nonRetryable && attempt < OTA_RESUME_MAX_TRIES && !timeReached(msNow(), deadlineMs)) {
    attempt++;
#ifdef ESP32
    wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
    g_otaCurrentAttempt = static_cast<uint8_t>(attempt > 255 ? 255 : attempt);

    if (attempt > 1) {
      uint32_t backoffMs = 4000UL << ((attempt - 2) > 3 ? 3 : (attempt - 2));   // 4, 8, 16, 30 s
      if (backoffMs > OTA_RESUME_BACKOFF_MAX_MS) backoffMs = OTA_RESUME_BACKOFF_MAX_MS;
      LOGW("[OTA][RETRY] Tentativa %lu em %lu ms (recebidos %lu de %lu B; prazo em %lu s)...",
           static_cast<unsigned long>(attempt), static_cast<unsigned long>(backoffMs),
           static_cast<unsigned long>(totalWritten), static_cast<unsigned long>(totalTarget),
           static_cast<unsigned long>((deadlineMs - msNow()) / 1000UL));
      uint32_t t0 = msNow();
      while (!timeReached(msNow(), t0 + backoffMs)) {
#ifdef ESP32
        wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
        vTaskDelay(pdMS_TO_TICKS(250));
      }
      if (timeReached(msNow(), deadlineMs)) break;
    }

    uint32_t remaining = deadlineMs - msNow();
    if (!waitWifiForOtaRetry(remaining < OTA_WIFI_WAIT_RESUME_MS ? remaining : OTA_WIFI_WAIT_RESUME_MS)) {
      safeCopy(finalFailError, sizeof(finalFailError), "wifi_lost_during_ota");
      finalFailReason = "ota_http_failed";
      // v5.30.5 (FW-OTA-6): esperar o Wi-Fi não é tentativa de download (em 08/12 a "Tentativa 2"
      // nunca abriu HTTP e a próxima já foi a 3). O número volta; o limite real é o prazo do OTA.
      LOGW("[OTA][NET-RECOVERY] Wi-Fi não voltou nesta espera: a tentativa %lu não foi gasta (prazo em %lu s).",
           static_cast<unsigned long>(attempt),
           static_cast<unsigned long>(timeReached(msNow(), deadlineMs) ? 0UL : (deadlineMs - msNow()) / 1000UL));
      attempt--;
      continue;
    }

    {  // v5.30.1 (FW-OTA-5)
      uint32_t left = timeReached(msNow(), deadlineMs) ? 0 : (deadlineMs - msNow());
      waitDnsForOta(localOtaUrl, left < OTA_DNS_WAIT_MS ? left : OTA_DNS_WAIT_MS);
    }

    // v5.33.2 (FW-OTA-BUDGET-01): sem tempo para handshake + pedido, não abre conexão nova.
    if (!otaguard::canStartAttempt(msNow(), deadlineMs, tGlobalOtaStart, OTA_MIN_ATTEMPT_LEFT_MS)) {
      LOGW("[OTA][BUDGET] Faltam %lu s para o prazo do OTA: não abro conexão nova (handshake e pedido não cabem).",
           static_cast<unsigned long>(otaguard::leftMs(msNow(), deadlineMs, tGlobalOtaStart) / 1000UL));
      finalFailReason = "ota_http_failed";
      safeCopy(finalFailError, sizeof(finalFailError), "ota_deadline");
      break;
    }

    valveReadStateAtomic(valveCurrentlyOn, dummyOff);
    if (valveCurrentlyOn) {
      LOGE("[OTA][INTERLOCK] Válvula acionada entre tentativas do OTA! Abortando.");
      finalFailReason = "ota_valve_busy";
      safeCopy(finalFailError, sizeof(finalFailError), "valve_opened_mid_ota");
      nonRetryable = true;
      break;
    }

    // v5.30.6 (FW-MEM-3): portão de RAM antes de cada RETOMADA. Cada sessão TLS que cai picota a RAM
    // (08/12: maior bloco 43 KB -> 36,9 KB). Abaixo dos limites, se ainda houver reinício limpo e tempo
    // de URL, grava o job, reinicia e baixa do zero (~1 min) em vez de arriscar o handshake.
    if (attempt > 1) {
      uint32_t fh = esp_get_free_heap_size();
      uint32_t bk = heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);
      if (fh < OTA_MIN_FREE_HEAP_AFTER_RELEASE_BYTES || bk < OTA_MIN_LARGEST_BLOCK_BYTES) {
        if (otaclean::retryNeedsReboot(true, g_partitionNeedsVerify || g_appSelfTestPending,
                                       jobCopy.cleanBoots, OTA_CLEAN_BOOT_MAX, urlLeftNow(),
                                       OTA_CLEAN_BOOT_MIN_URL_LEFT_S)) {
          jobCopy.cleanBoots++;
          if (persistOtaBootJob(jobCopy)) {
            LOGW("[OTA][MEM] Tentativa %lu: RAM picotada (livre=%lu B, maior bloco=%lu B). Reiniciando para baixar do zero "
                 "com a memória limpa (%lu B serão baixados de novo).",
                 static_cast<unsigned long>(attempt), static_cast<unsigned long>(fh), static_cast<unsigned long>(bk),
                 static_cast<unsigned long>(totalWritten));
            if (updateOpen) { Update.abort(); updateOpen = false; }
            if (shaOpen) { mbedtls_sha256_free(&shaCtx); shaOpen = false; }
            persistOtaInProgressNVS(nullptr);
            g_otaInProgress = false;
            valveApplyCommand(false, 0);
            gracefulDrainBeforeOtaReboot("ota_memory_reboot");
            delay(300);
            restartWithIntent("ota_memory_reboot");  // v5.34.0 (FW-LOG-RBINTENT-01)
            return;
          }
          jobCopy.cleanBoots--;
          LOGW("[OTA][MEM] Tentativa %lu: RAM baixa e não consegui gravar o job na NVS; tentando assim mesmo.",
               static_cast<unsigned long>(attempt));
        } else {
          LOGW("[OTA][MEM] Tentativa %lu: RAM abaixo do ideal (livre=%lu B, maior bloco=%lu B) e sem reinício limpo "
               "disponível; tentando assim mesmo.",
               static_cast<unsigned long>(attempt), static_cast<unsigned long>(fh), static_cast<unsigned long>(bk));
        }
      }
    }

    WiFiClientSecure otaTlsClient;
    otaTlsClient.setCACert(OTA_S3_CA_BUNDLE);
    otaTlsClient.setHandshakeTimeout(30);

    HTTPClient http;
    http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
    http.setTimeout(OTA_HTTP_TIMEOUT_MS);
    http.setReuse(false);
    const char* wantedHeaders[] = {"Content-Range"};
    http.collectHeaders(wantedHeaders, 1);

    LOGI("[OTA][HTTP] Tentativa %lu: abrindo conexão HTTPS direta com Amazon S3 (url_len=%u chars, a partir do byte %lu)...",
         static_cast<unsigned long>(attempt), static_cast<unsigned>(strlen(localOtaUrl)),
         static_cast<unsigned long>(totalWritten));
    // v5.30.2 (FW-MEM-4): memória no início de cada tentativa (prova de que não cai mais)
    LOGI("[OTA][MEM] Tentativa %lu: livre=%lu B | maior bloco=%lu B | mínimo desde o boot=%lu B",
         static_cast<unsigned long>(attempt), static_cast<unsigned long>(esp_get_free_heap_size()),
         static_cast<unsigned long>(heap_caps_get_largest_free_block(MALLOC_CAP_8BIT)),
         static_cast<unsigned long>(esp_get_minimum_free_heap_size()));

    uint32_t tHttpStart = msNow();
    if (!http.begin(otaTlsClient, localOtaUrl)) {
      LOGE("[OTA][HTTP] Falha ao inicializar HTTPClient.begin() na tentativa %lu!", static_cast<unsigned long>(attempt));
      http.end();
      otaTlsClient.stop();
      safeCopy(finalFailError, sizeof(finalFailError), "http_begin_failed");
      finalFailReason = "ota_http_failed";
      continue;
    }
    if (totalWritten > 0) {
      char rangeHdr[40];
      snprintf(rangeHdr, sizeof(rangeHdr), "bytes=%lu-", static_cast<unsigned long>(totalWritten));
      http.addHeader("Range", rangeHdr);
    }

    const uint32_t minBeforeGet = static_cast<uint32_t>(esp_get_minimum_free_heap_size());
    int httpCode = http.GET();
    LOGI("[OTA][HTTP] Resposta GET HTTP=%d em %lu ms (heap=%lu B)",
         httpCode, static_cast<unsigned long>(msNow() - tHttpStart),
         static_cast<unsigned long>(esp_get_free_heap_size()));
    {  // v5.30.6 (FW-MEM-3): atribui o pico ao handshake (antes aparecia como "ponto=sensors")
      const uint32_t minAfterGet = static_cast<uint32_t>(esp_get_minimum_free_heap_size());
      if (minAfterGet < minBeforeGet) {
        LOGI("[OTA][MEM] Tentativa %lu: o handshake TLS levou o mínimo de RAM de %lu B para %lu B.",
             static_cast<unsigned long>(attempt), static_cast<unsigned long>(minBeforeGet),
             static_cast<unsigned long>(minAfterGet));
      }
      heapMinWatchTick("ota_handshake");
    }

    bool resumed = false;
    if (httpCode == 206 && totalWritten > 0) {
      String cr = http.header("Content-Range");
      unsigned long a = 0, b = 0, t = 0;
      bool okRange = sscanf(cr.c_str(), "bytes %lu-%lu/%lu", &a, &b, &t) == 3 &&
                     a == static_cast<unsigned long>(totalWritten) &&
                     (expectedSize == 0 || t == static_cast<unsigned long>(expectedSize));
      if (!okRange) {
        LOGE("[OTA][RESUME] Content-Range inesperado ('%s') para o byte %lu.", cr.c_str(),
             static_cast<unsigned long>(totalWritten));
        http.end();
        otaTlsClient.stop();
        restartFromZero("content_range_divergente");
        safeCopy(finalFailError, sizeof(finalFailError), "content_range_mismatch");
        finalFailReason = "ota_http_failed";
        continue;
      }
      resumed = true;
      LOGI("[OTA][RESUME] Retomando do byte %lu (faltam %lu B).", a,
           static_cast<unsigned long>(t > a ? t - a : 0));
    } else if (httpCode == HTTP_CODE_OK) {
      if (totalWritten > 0) restartFromZero("servidor_ignorou_range");
    } else {
      snprintf(finalFailError, sizeof(finalFailError), "http_status_%d", httpCode);
      LOGE("[OTA][HTTP] Download recusado/falhou: %s", finalFailError);
      http.end();
      otaTlsClient.stop();
      finalFailReason = "ota_http_failed";
      if (httpCode == 416) { restartFromZero("range_invalido"); continue; }
      // 403 = URL vencida/negada, 404 = objeto ausente, 3xx = redirecionamento: não adianta repetir.
      if (httpCode == 403 || httpCode == 404 || (httpCode >= 300 && httpCode < 400)) { nonRetryable = true; break; }
      continue;
    }

    int contentLength = http.getSize();   // 200: arquivo inteiro; 206: o que falta
    LOGI("[OTA][HTTP] Content-Length: %d bytes (esperado no total=%lu bytes)",
         contentLength, static_cast<unsigned long>(expectedSize));

    if (!resumed) {
      size_t fullSize = (expectedSize > 0) ? expectedSize
                        : ((contentLength > 0) ? static_cast<size_t>(contentLength) : 0);
      if (fullSize > 0 && fullSize > nextPart->size) {
        LOGE("[OTA][FLASH] Tamanho (%lu B) maior que a partição '%s' (%lu B)!",
             static_cast<unsigned long>(fullSize), nextPart->label, static_cast<unsigned long>(nextPart->size));
        safeCopy(finalFailError, sizeof(finalFailError), "content_exceeds_partition");
        finalFailReason = "ota_flash_error";
        http.end();
        otaTlsClient.stop();
        nonRetryable = true;
        break;
      }
      if (!Update.begin(fullSize > 0 ? fullSize : UPDATE_SIZE_UNKNOWN, U_FLASH)) {
        LOGE("[OTA][FLASH] Update.begin() falhou! err=%u (%s)",
             static_cast<unsigned>(Update.getError()), Update.errorString());
        safeCopy(finalFailError, sizeof(finalFailError), Update.errorString());
        finalFailReason = "ota_flash_error";
        http.end();
        otaTlsClient.stop();
        nonRetryable = true;
        break;
      }
      updateOpen = true;
      otaPrevVerStore(nullptr);  // v5.33.2: a outra partição foi apagada; a versão anterior deixa de existir
      shacompat::starts(&shaCtx);
      shaOpen = true;
      totalTarget = fullSize;
      LOGI("[OTA][STREAM] Gravando em blocos de %u bytes na partição Flash secundária ('%s')...",
           static_cast<unsigned>(OTA_CHUNK_SIZE), nextPart->label);
    }

    WiFiClient* stream = http.getStreamPtr();
    uint32_t dlStartMs = msNow();
    uint32_t lastByteMs = dlStartMs;
    size_t gotThisResponse = 0;

    while (http.connected() && (contentLength > 0 || contentLength == -1)) {
#ifdef ESP32
      wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
      if (timeReached(msNow(), dlStartMs + OTA_MAX_ATTEMPT_TIME_MS)) {
        LOGE("[OTA][STREAM] Tempo máximo da tentativa %lu (%lu ms) excedido; a próxima retoma deste ponto.",
             static_cast<unsigned long>(attempt), static_cast<unsigned long>(OTA_MAX_ATTEMPT_TIME_MS));
        finalFailReason = "ota_http_failed";
        safeCopy(finalFailError, sizeof(finalFailError), "ota_attempt_timeout");
        break;
      }
      // v5.33.2 (FW-OTA-BUDGET-01): o prazo vale também para o download em curso (com folga), para o
      // MQTT não ficar parado além do que a fila de RAM das leituras aguenta.
      if (otaguard::streamOverBudget(msNow(), deadlineMs, tGlobalOtaStart, OTA_STREAM_GRACE_MS)) {
        LOGE("[OTA][BUDGET] Prazo do OTA + folga de %lu s esgotado no meio do download (%lu de %lu B); encerrando.",
             static_cast<unsigned long>(OTA_STREAM_GRACE_MS / 1000UL), static_cast<unsigned long>(totalWritten),
             static_cast<unsigned long>(totalTarget));
        finalFailReason = "ota_http_failed";
        safeCopy(finalFailError, sizeof(finalFailError), "ota_deadline");
        nonRetryable = true;
        break;
      }

      valveReadStateAtomic(valveCurrentlyOn, dummyOff);
      if (valveCurrentlyOn) {
        LOGE("[OTA][INTERLOCK] Válvula acionada durante o download OTA! Abortando imediatamente.");
        nonRetryable = true;
        finalFailReason = "ota_valve_busy";
        safeCopy(finalFailError, sizeof(finalFailError), "valve_opened_mid_ota");
        break;
      }

      size_t avail = stream->available();
      if (avail > 0) {
        size_t toRead = (avail > OTA_CHUNK_SIZE) ? OTA_CHUNK_SIZE : avail;
        int bytesRead = stream->readBytes(chunkBuf, toRead);
        if (bytesRead > 0) {
          lastByteMs = msNow();
          if (expectedSize > 0 && totalWritten + static_cast<size_t>(bytesRead) > expectedSize) {
            LOGE("[OTA][STREAM] Servidor enviou mais bytes que o esperado (%lu B)!", static_cast<unsigned long>(expectedSize));
            nonRetryable = true;
            finalFailReason = "ota_http_failed";
            safeCopy(finalFailError, sizeof(finalFailError), "download_oversize");
            break;
          }
          shacompat::update(&shaCtx, chunkBuf, static_cast<size_t>(bytesRead));
          size_t written = Update.write(chunkBuf, static_cast<size_t>(bytesRead));
          if (written != static_cast<size_t>(bytesRead)) {
            LOGE("[OTA][FLASH] Falha de escrita na Flash! lido=%d escrito=%u err=%s",
                 bytesRead, static_cast<unsigned>(written), Update.errorString());
            nonRetryable = true;
            finalFailReason = "ota_flash_error";
            safeCopy(finalFailError, sizeof(finalFailError), "flash_write_short");
            break;
          }
          totalWritten += written;
          gotThisResponse += written;
          if (contentLength > 0) contentLength -= bytesRead;

          if (totalTarget > 0) {
            uint8_t pct = static_cast<uint8_t>((totalWritten * 100ULL) / totalTarget);
            if (pct > 100) pct = 100;
            g_otaProgressPct = pct;
            int decile = pct / 10;
            if (decile != lastLoggedDecile) {
              lastLoggedDecile = decile;
              uint32_t elapsedDlMs = msNow() - dlStartMs;
              float speedKbps = (elapsedDlMs > 0)
                ? (static_cast<float>(gotThisResponse) / 1024.0f) / (static_cast<float>(elapsedDlMs) / 1000.0f)
                : 0.0f;
              LOGI("[OTA][PROGRESS][T%lu] %3u%% (%lu / %lu bytes) | vel=%.1f KB/s | heap=%lu B",
                   static_cast<unsigned long>(attempt), static_cast<unsigned>(pct),
                   static_cast<unsigned long>(totalWritten), static_cast<unsigned long>(totalTarget),
                   speedKbps, static_cast<unsigned long>(esp_get_free_heap_size()));
            }
          }
        }
      } else {
        if (contentLength == 0) break;
        if (timeReached(msNow(), lastByteMs + OTA_HTTP_TIMEOUT_MS)) {
          // v5.30.6 (FW-LOG-4): aviso, não erro: a próxima tentativa retoma. Erro de verdade = FINAL-FAIL.
          LOGW("[OTA][STREAM] %lu ms sem receber bytes na tentativa %lu (total=%lu B); a próxima retoma deste ponto.",
               static_cast<unsigned long>(OTA_HTTP_TIMEOUT_MS), static_cast<unsigned long>(attempt),
               static_cast<unsigned long>(totalWritten));
          finalFailReason = "ota_http_failed";
          safeCopy(finalFailError, sizeof(finalFailError), "stream_read_timeout");
          break;
        }
        vTaskDelay(pdMS_TO_TICKS(5));
      }
    }

    http.end();
    otaTlsClient.stop();
    if (nonRetryable) break;

    bool complete = (expectedSize > 0) ? (totalWritten == expectedSize) : (contentLength == 0 && totalWritten > 0);
    if (!complete) {
      LOGW("[OTA][ATTEMPT-FAIL] Conexão terminou em %lu de %lu B na tentativa %lu: a próxima retoma deste ponto.",
           static_cast<unsigned long>(totalWritten), static_cast<unsigned long>(totalTarget),
           static_cast<unsigned long>(attempt));
      finalFailReason = "ota_http_failed";
      safeCopy(finalFailError, sizeof(finalFailError), "incomplete_download_size");
      continue;
    }

    uint8_t shaResultBytes[32] = {0};
    if (shacompat::finish(&shaCtx, shaResultBytes) != 0) {
      memset(shaResultBytes, 0, sizeof(shaResultBytes));  // fail-closed: não confere com o manifesto
    }
    mbedtls_sha256_free(&shaCtx);
    shaOpen = false;

    char computedSha256[65] = {0};
    bytesToHexLower(shaResultBytes, 32, computedSha256, sizeof(computedSha256));
    LOGI("[OTA][HASH] SHA-256 Esperado : %.12s...", expectedSha256);
    LOGI("[OTA][HASH] SHA-256 Calculado: %.12s...", computedSha256);

    if (strcasecmp(computedSha256, expectedSha256) != 0) {
      LOGE("[OTA][SECURITY] ALERTA CRÍTICO: Hash SHA-256 divergente! Imagem descartada.");
      finalFailReason = "ota_hash_mismatch";
      safeCopy(finalFailError, sizeof(finalFailError), "sha256_verification_failed");
      nonRetryable = true;
      break;
    }

    // Defesa em profundidade: revalida assinatura ECDSA P-256 com o SHA-256 e
    // o total de bytes realmente gravados na Flash antes de finalizar a partição.
    const char* postSigReason = nullptr;
    if (!otaVerifyManifestSignature(targetVer, computedSha256, static_cast<uint32_t>(totalWritten),
                                    localSigB64, localSigAlg, &postSigReason)) {
      LOGE("[OTA][SECURITY] Revalidação ECDSA P-256 pós-download falhou! Imagem descartada.");
      finalFailReason = "ota_signature_invalid";
      safeCopy(finalFailError, sizeof(finalFailError), "post_download_sig_failed");
      nonRetryable = true;
      break;
    }

    if (!Update.end(true)) {
      LOGE("[OTA][FLASH] Update.end(true) falhou! err=%u (%s)",
           static_cast<unsigned>(Update.getError()), Update.errorString());
      finalFailReason = "ota_flash_error";
      safeCopy(finalFailError, sizeof(finalFailError), Update.errorString());
      updateOpen = false;
      nonRetryable = true;
      break;
    }
    updateOpen = false;

    otaSuccess = true;
    LOGI("====================================================================");
    LOGM("[OTA][SUCCESS] Firmware v%s (%lu bytes) gravado e verificado em %lu ms (tentativa %lu)!",
         targetVer, static_cast<unsigned long>(totalWritten),
         static_cast<unsigned long>(msNow() - tGlobalOtaStart), static_cast<unsigned long>(attempt));
    LOGI("====================================================================");
  }

  if (!otaSuccess) {
    if (updateOpen) Update.abort();
    if (shaOpen) mbedtls_sha256_free(&shaCtx);
    if (timeReached(msNow(), deadlineMs) && strcmp(finalFailError, "download_failed") == 0) {
      safeCopy(finalFailError, sizeof(finalFailError), "ota_deadline");
    }
    LOGW("[OTA][RESUME] Encerrado após %lu tentativa(s) e %lu s (%lu de %lu B recebidos).",
         static_cast<unsigned long>(attempt), static_cast<unsigned long>((msNow() - tGlobalOtaStart) / 1000UL),
         static_cast<unsigned long>(totalWritten), static_cast<unsigned long>(totalTarget));
  }

  if (!otaSuccess) {
    persistOtaInProgressNVS(nullptr);
    s_otaJobFromBoot = false;
    g_otaInProgress = false;
    LOGE("[OTA][FINAL-FAIL] Procedimento OTA encerrado com falha: reason=%s error=%s",
         finalFailReason, finalFailError);
    enqueueAck(cmdId, "failed", "ota", 0, finalFailReason, finalFailError);
    return;
  }

  otaPrevVerStore(FW_VERSION);  // v5.33.2 (FW-OTA-PROB-LOG-01): esta versão fica na outra partição
  // v5.35.2 (FW-OTA-ACK-ORDER-01): a pendência de verificação é gravada ANTES de apagar a marca "em andamento".
  // Queda de energia entre as duas gravações deixa as duas na NVS, e o boot trata a marca como sobra
  // (otaguard::inProgressMarkIsLeftover): o comando do OTA não fica mais sem resposta final.
  persistPendingOtaVerificationNVS(cmdId, targetVer);
  persistOtaInProgressNVS(nullptr);
  s_otaJobFromBoot = false;
  enqueueAck(cmdId, "done", "ota", 0, "ota_rebooting", nullptr);

  valveApplyCommand(false, 0);
  bool drained = false;  // v5.28.1: drena com o MQTT conectado (sem cartão, publica direto)
  if (waitWifiForOtaRetry(10000UL)) {
    LOGD("[OTA][NET] Reconectando ao AWS IoT Core para despachar ACK 'done' e presença antes do reboot...");
    net.stop();
    net.setCACert(AWS_CERT_CA);
    net.setCertificate(AWS_CERT_CRT);
    net.setPrivateKey(AWS_CERT_PRIVATE);
    net.setHandshakeTimeout(15);

    uint32_t nextSess = ++g_mqttSessionSeq;
    char willPayload[320];
    uint32_t willLen = 0;
    if (!buildPresenceJson("offline", "lwt", nextSess, willPayload, sizeof(willPayload), willLen)) {
      safeCopy(willPayload, sizeof(willPayload), "offline");
    }

    if (client.connect(THINGNAME, g_topicPresence, PRESENCE_QOS, PRESENCE_RETAIN, willPayload)) {
      g_mqttConnected = true;
      flushAckQueueTick();
      publishPresenceOtaRebooting();
      gracefulDrainBeforeOtaReboot("ota_success_reboot");
      drained = true;
      for (int i = 0; i < 10; i++) {
        client.loop();
        vTaskDelay(pdMS_TO_TICKS(50));
      }
      client.disconnect();
      net.stop();
    }
  }

  if (!drained) gracefulDrainBeforeOtaReboot("ota_success_reboot");

  LOGM("[OTA][REBOOT] Reiniciando microcontrolador ESP32 para carregar a nova partição...");
  delay(400);
  restartWithIntent("ota_success_reboot");  // v5.34.0 (FW-LOG-RBINTENT-01)
}
