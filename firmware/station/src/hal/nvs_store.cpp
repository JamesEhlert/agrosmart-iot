/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/hal/nvs_store.cpp
 * RESPONSÁVEL PELA ALTERAÇÃO: Revisão de Segurança (Fase 3 / Parte B — v5.24.0)
 * REVISÃO: 2026-12-19 UTC (v5.35.2 FW-OTA-ACK-ORDER-01: marca de download que sobrou de um OTA terminado não
 *          vira ACK "failed"); 2026-12-08 (v5.31.0: rbRecordReasonOnly, FW-LOG-6)
 * PROPÓSITO: Implementação do armazenamento não-volátil (NVS) e Crash Recovery.
 * CHANGELOG 2026-11-22 (v5.24.0):
 * - Implementa `isOtaVersionBlockedNVS`, `persistOtaBlockedVersionNVS` (`ota_badver`)
 *   e `persistOtaRollbackReasonNVS` (`ota_rbwhy`).
 * - No caminho panic/WDT pós-OTA, aciona rollback com motivo "crash_after_ota" e
 *   evita novo rollback quando o bootloader já reverteu para a versão anterior.
 * CHANGELOG 2026-11-21 (v5.23.1):
 * - Adiciona validação read-back pós-gravação e restauração defensiva em caso de
 *   escrita parcial dentro de `persistRuntimeConfigToNVS`.
 * ===================================================================================
 */
#include "core/reboot_guard.h"
#include "core/ota_guard.h"
#include "hal/nvs_store.h"
#include "core/ack_outbox.h"
#include "core/config_validator.h"
#include "core/valve_controller.h"
#include "hal/rtc_time_service.h"
#include "services/diagnostics_service.h"
#include "services/logger.h"
#include "tasks/rtos_sync.h"
#include <Preferences.h>
#include <esp_system.h>

void triggerEmergencyOtaRollbackAndReboot(const char* failReasonLog);

RuntimeConfig         g_cfg;
std::atomic<uint32_t> g_telemetrySeq{0};

uint32_t g_seqDirty = 0;
uint32_t g_offDirty = 0;

uint32_t g_pendingOffset   = 0;
uint32_t g_pendingSegRead  = 0;
uint32_t g_pendingSegWrite = 0;

RuntimeConfig cfgGet() {
  // FW-CFG-02: antes, 50 ms sem a trava já copiava g_cfg desprotegido (a cópia podia misturar o
  // seco novo com o molhado velho). Quem segura a trava só copia uma struct, então 4 tentativas
  // (200 ms) cobrem qualquer disputa real; a leitura sem trava fica só como último recurso.
  if (!cfgMutex) return g_cfg;  // setup(), antes das tarefas existirem
  for (int attempt = 0; attempt < 4; attempt++) {
    if (lockSem(cfgMutex, 50)) {
      RuntimeConfig c = g_cfg;
      unlockSem(cfgMutex);
      return c;
    }
  }
  return g_cfg;
}

bool cfgSet(const RuntimeConfig& c) {
  if (lockSem(cfgMutex, 100)) {
    g_cfg = c;
    unlockSem(cfgMutex);
    return true;
  }
  return false;
}

bool persistRuntimeConfigToNVS(const RuntimeConfig& c) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) {
    LOGE("[NVS] Falha ao abrir namespace '%s' para persistir config.", NVS_NS);
    return false;
  }

  bool hadPrevInt = p.isKey(K_TELE_INT);
  bool hadPrevDry = p.isKey(K_SOIL_DRY);
  bool hadPrevWet = p.isKey(K_SOIL_WET);
  uint32_t prevInt = hadPrevInt ? p.getUInt(K_TELE_INT, DEFAULT_TELEMETRY_INTERVAL_MS) : 0;
  int prevDry      = hadPrevDry ? p.getInt(K_SOIL_DRY, 3000) : 0;
  int prevWet      = hadPrevWet ? p.getInt(K_SOIL_WET, 1200) : 0;

  size_t w1 = p.putUInt(K_TELE_INT, c.telemetry_interval_ms);
  size_t w2 = p.putInt(K_SOIL_DRY, c.soil_raw_dry);
  size_t w3 = p.putInt(K_SOIL_WET, c.soil_raw_wet);

  // Validação read-back pós-gravação (garante integridade real na Flash NVS)
  uint32_t rbInt = p.getUInt(K_TELE_INT, 0);
  int rbDry      = p.getInt(K_SOIL_DRY, -1);
  int rbWet      = p.getInt(K_SOIL_WET, -1);

  bool ok = (w1 > 0 && w2 > 0 && w3 > 0 &&
             rbInt == c.telemetry_interval_ms &&
             rbDry == c.soil_raw_dry &&
             rbWet == c.soil_raw_wet);

  if (!ok) {
    LOGE("[NVS][READBACK_FAIL] Falha ao confirmar config na Flash (escrito=%lu/%d/%d lido=%lu/%d/%d). Tentando restaurar anterior...",
         static_cast<unsigned long>(c.telemetry_interval_ms), c.soil_raw_dry, c.soil_raw_wet,
         static_cast<unsigned long>(rbInt), rbDry, rbWet);
    if (hadPrevInt) p.putUInt(K_TELE_INT, prevInt);
    if (hadPrevDry) p.putInt(K_SOIL_DRY, prevDry);
    if (hadPrevWet) p.putInt(K_SOIL_WET, prevWet);
  }

  p.end();
  LOGI("[NVS] Configuração persistida e verificada (ok=%d): tele_int=%lu dry=%d wet=%d",
       static_cast<int>(ok),
       static_cast<unsigned long>(c.telemetry_interval_ms), c.soil_raw_dry, c.soil_raw_wet);
  return ok;
}

void persistActiveCommandNVS(const char* cmdId) {
  bool wantSave = (cmdId != nullptr && cmdId[0] != '\0');
  if (!wantSave && !g_hasActiveCmdInNvs) {
    return;
  }

  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (wantSave) {
    p.putString(K_ACTIVE_CMD, cmdId);
    g_hasActiveCmdInNvs = true;
    LOGD("[NVS][VALVE] Active command salvo no NVS: %s", cmdId);
  } else {
    if (p.isKey(K_ACTIVE_CMD)) {
      p.remove(K_ACTIVE_CMD);
    }
    g_hasActiveCmdInNvs = false;
    LOGD("[NVS][VALVE] Active command removido do NVS.");
  }
  p.end();
}

void persistOtaInProgressNVS(const char* cmdId) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (cmdId && cmdId[0] != '\0') {
    p.putString(K_OTA_INPROG, cmdId);
    LOGD("[NVS][OTA] Flag ota_inprog gravada para proteção contra queda de luz (cmd=%s).", cmdId);
  } else if (p.isKey(K_OTA_INPROG)) {
    p.remove(K_OTA_INPROG);
    LOGD("[NVS][OTA] Flag ota_inprog removida do NVS.");
  }
  p.end();
}

void persistPendingOtaVerificationNVS(const char* cmdId, const char* targetVersion) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (p.isKey(K_OTA_RBWHY)) p.remove(K_OTA_RBWHY);
  if (cmdId && cmdId[0] != '\0' && targetVersion && targetVersion[0] != '\0') {
    p.putString(K_OTA_CMD, cmdId);
    p.putString(K_OTA_TARGET, targetVersion);
    p.putUChar(K_OTA_SELFTEST, 1);
    LOGI("[NVS][OTA] Rastreio pós-boot e Self-Test ativados: cmd=%s target_ver=%s", cmdId, targetVersion);
  } else {
    if (p.isKey(K_OTA_CMD)) p.remove(K_OTA_CMD);
    if (p.isKey(K_OTA_TARGET)) p.remove(K_OTA_TARGET);
    if (p.isKey(K_OTA_SELFTEST)) p.remove(K_OTA_SELFTEST);
    LOGD("[NVS][OTA] Rastreio pós-boot e Self-Test limpos do NVS.");
  }
  p.end();
}

bool isOtaVersionBlockedNVS(const char* version) {
  if (!version || version[0] == '\0') return false;
  const char* clean = (version[0] == 'v' || version[0] == 'V') ? (version + 1) : version;
  Preferences p;
  if (!p.begin(NVS_NS, true)) return false;
  String blocked = p.isKey(K_OTA_BADVER) ? p.getString(K_OTA_BADVER, "") : "";
  p.end();
  return (blocked.length() > 0 && blocked.equalsIgnoreCase(clean));
}

void persistOtaBlockedVersionNVS(const char* version) {
  if (!version || version[0] == '\0') return;
  const char* clean = (version[0] == 'v' || version[0] == 'V') ? (version + 1) : version;
  if (clean[0] == '\0') return;
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  p.putString(K_OTA_BADVER, clean);
  p.end();
  LOGW("[NVS][OTA] Versão v%s gravada na lista de bloqueio local (%s).", clean, K_OTA_BADVER);
}

void persistOtaRollbackReasonNVS(const char* reason) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  if (reason && reason[0] != '\0') {
    p.putString(K_OTA_RBWHY, reason);
    LOGW("[NVS][OTA] Motivo de rollback gravado (%s=%s).", K_OTA_RBWHY, reason);
  } else if (p.isKey(K_OTA_RBWHY)) {
    p.remove(K_OTA_RBWHY);
  }
  p.end();
}

void persistSeqIfNeeded(bool force) {
  if (!force && g_seqDirty < SEQ_PERSIST_EVERY) return;
  uint32_t seqVal = g_telemetrySeq.load();
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  p.putUInt(K_SEQ, seqVal);
  p.end();
  g_seqDirty = 0;
  LOGD("[NVS] tele_seq=%lu persistido na Flash (force=%d).",
       static_cast<unsigned long>(seqVal), static_cast<int>(force));
}

void persistOffsetIfNeeded(bool force) {
  static bool saved = false;
  static uint32_t lastOff = 0, lastRead = 0, lastWrite = 0;
  if (!force && g_offDirty < OFF_PERSIST_EVERY) return;
  if (saved && lastOff == g_pendingOffset && lastRead == g_pendingSegRead && lastWrite == g_pendingSegWrite) {
    g_offDirty = 0; return;
  }
  Preferences p;
  if (!p.begin(NVS_NS, false)) { LOGE("[NVS][WAL] open failed"); return; }
  bool ok = p.putUInt(K_PEND_OFF, g_pendingOffset) == sizeof(uint32_t) &&
    p.putUInt(K_PEND_SEG_R, g_pendingSegRead) == sizeof(uint32_t) &&
    p.putUInt(K_PEND_SEG_W, g_pendingSegWrite) == sizeof(uint32_t);
  p.end();
  if (!ok) { LOGE("[NVS][WAL] pointer write failed; dirty state retained"); return; }
  saved = true; lastOff = g_pendingOffset; lastRead = g_pendingSegRead; lastWrite = g_pendingSegWrite;
  g_offDirty = 0;
  LOGD("[NVS] Ponteiros WAL persistidos: segR=%lu segW=%lu off=%lu",
       static_cast<unsigned long>(g_pendingSegRead), static_cast<unsigned long>(g_pendingSegWrite), static_cast<unsigned long>(g_pendingOffset));
}

// ======================================================================================
// v5.29.0 (FW-06): reinício controlado (motivo + horários dos últimos 3 na NVS)
// ======================================================================================
char     g_rbLastWhy[24] = "";
uint32_t g_rbCount24h = 0;

static void rbReadHist(Preferences& p, uint32_t* hist) {
  for (uint32_t i = 0; i < RB_GUARD_MAX_PER_24H; i++) hist[i] = 0;
  // v5.30.0 (FW-LOG-1): isKey antes; sem ele o core imprime "nvs_get_blob len fail: rb_hist NOT_FOUND"
  if (p.isKey(K_RB_HIST) && p.getBytesLength(K_RB_HIST) == sizeof(uint32_t) * RB_GUARD_MAX_PER_24H) {
    p.getBytes(K_RB_HIST, hist, sizeof(uint32_t) * RB_GUARD_MAX_PER_24H);
  }
}

void rbGuardLoad(uint32_t nowEpoch) {
  Preferences p;
  if (!p.begin(NVS_NS, true)) return;
  uint32_t hist[RB_GUARD_MAX_PER_24H];
  rbReadHist(p, hist);
  String why = p.isKey(K_RB_WHY) ? p.getString(K_RB_WHY, "") : String("");
  const bool hasMark = p.isKey(K_RB_WHY_BOOT);
  const uint32_t markBoot = hasMark ? p.getUInt(K_RB_WHY_BOOT, 0) : 0;
  p.end();
  g_rbCount24h = rbguard::countRecent(hist, RB_GUARD_MAX_PER_24H, nowEpoch);
  // v5.33.2 (FW-RBWHY-01): o motivo só vale para o boot seguinte ao registro; antigo não vai para a telemetria.
  const bool thisBoot = rbguard::whyBelongsToThisBoot(hasMark, markBoot, g_bootCount);
  safeCopy(g_rbLastWhy, sizeof(g_rbLastWhy), thisBoot ? why.c_str() : "");
  if (why.length() > 0) {
    LOGI("[REBOOT-GUARD] %s: motivo=%s | nas últimas 24 h: %lu de %lu.",
         thisBoot ? "Este boot veio de um reinício controlado" : "Último reinício controlado (antigo, não é deste boot)",
         why.c_str(), static_cast<unsigned long>(g_rbCount24h), static_cast<unsigned long>(RB_GUARD_MAX_PER_24H));
  }
}

bool rbGuardTryRecord(const char* why, uint32_t nowEpoch, uint32_t maxPer24h) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return false;   // sem NVS: não reinicia (não dá para limitar)
  uint32_t hist[RB_GUARD_MAX_PER_24H];
  rbReadHist(p, hist);
  if (!rbguard::allow(hist, RB_GUARD_MAX_PER_24H, nowEpoch, maxPer24h)) {
    p.end();
    return false;
  }
  rbguard::push(hist, RB_GUARD_MAX_PER_24H, nowEpoch);
  bool ok = p.putBytes(K_RB_HIST, hist, sizeof(hist)) == sizeof(hist);
  p.putString(K_RB_WHY, why ? why : "-");
  p.putUInt(K_RB_WHY_BOOT, p.getUInt(K_BOOT_CNT, 0));  // v5.33.2 (FW-RBWHY-01): vale só no boot seguinte
  p.end();
  return ok;
}

void rbRecordReasonOnly(const char* why) {
  Preferences p;
  if (!p.begin(NVS_NS, false)) return;
  p.putString(K_RB_WHY, why ? why : "-");
  p.putUInt(K_RB_WHY_BOOT, p.getUInt(K_BOOT_CNT, 0));  // v5.33.2 (FW-RBWHY-01): vale só no boot seguinte
  p.end();
}

void loadFromNVSAndCheckCrashRecovery() {
  Preferences p;
  if (!p.begin(NVS_NS, false)) {
    LOGW("[NVS] Falha ao abrir NVS. Usando defaults.");
    return;
  }

  RuntimeConfig c;
  if (!NVS_FORCE_CONFIG_DEFAULTS) {
    c.telemetry_interval_ms = p.getUInt(K_TELE_INT, c.telemetry_interval_ms);
    c.soil_raw_dry = p.getInt(K_SOIL_DRY, c.soil_raw_dry);
    c.soil_raw_wet = p.getInt(K_SOIL_WET, c.soil_raw_wet);
  } else {
    LOGW("[NVS] FORÇANDO DEFAULTS (ignora tele_int/soil_* do NVS)");
  }

  if (!isValidSoilCalibrationAtBoot(c.soil_raw_dry, c.soil_raw_wet)) {
    LOGW("[NVS] Calibração de solo inválida (dry=%d wet=%d). Revertendo defaults.", c.soil_raw_dry, c.soil_raw_wet);
    c.soil_raw_dry = 3000;
    c.soil_raw_wet = 1200;
  }
  if (!isValidTelemetryIntervalMs(c.telemetry_interval_ms)) {
    c.telemetry_interval_ms = DEFAULT_TELEMETRY_INTERVAL_MS;
  }

  uint32_t loadedSeq = p.getUInt(K_SEQ, 0);
  esp_reset_reason_t resetCode = esp_reset_reason();

  if (loadedSeq > 0 && resetCode != ESP_RST_SW) {
    loadedSeq += SEQ_PERSIST_EVERY;
    p.putUInt(K_SEQ, loadedSeq);
    LOGI("[NVS][SEQ-GUARD] Salto preventivo pós-reset (%s): tele_seq avançado em +%lu -> %lu",
         g_resetReason,
         static_cast<unsigned long>(SEQ_PERSIST_EVERY),
         static_cast<unsigned long>(loadedSeq));
  }
  g_telemetrySeq.store(loadedSeq);

  g_pendingOffset   = p.getUInt(K_PEND_OFF, 0);
  g_pendingSegRead  = p.getUInt(K_PEND_SEG_R, 0);
  g_pendingSegWrite = p.getUInt(K_PEND_SEG_W, 0);
  g_bootCount       = p.getUInt(K_BOOT_CNT, 0);

  uint32_t savedLastTs = p.getUInt(K_LAST_TS, 0);
  if (savedLastTs >= EPOCH_MAX_SANE) {
    LOGW("[NVS][TS-GUARD] last_ts corrompido no futuro (%lu) descartado.",
         static_cast<unsigned long>(savedLastTs));
    p.remove(K_LAST_TS);
    savedLastTs = 0;
  }
  g_lastTelemetryTs = savedLastTs;

  // 1. Crash Recovery de Válvula
  String interruptedCmd = p.isKey(K_ACTIVE_CMD) ? p.getString(K_ACTIVE_CMD, "") : "";
  if (interruptedCmd.length() > 0) {
    LOGW("[RECOVERY][VALVE] Marcador de irrigação encontrado após reboot; resultado anterior não confirmado! cmd=%s", interruptedCmd.c_str());
    agroack::Record known{};
    if (!ackGet(interruptedCmd.c_str(), known)) {
      enqueueAck(interruptedCmd.c_str(), "failed", "off", 0, "execution_unknown_after_reset", "legacy_recovery_no_terminal");
    }
    if (ackGet(interruptedCmd.c_str(), known) && known.kind != agroack::Active) {
      p.remove(K_ACTIVE_CMD); g_hasActiveCmdInNvs = false;
    }
  }

  // 2. Crash Recovery de Download OTA
  String interruptedOtaCmd = p.isKey(K_OTA_INPROG) ? p.getString(K_OTA_INPROG, "") : "";
  // v5.35.2 (FW-OTA-ACK-ORDER-01): marca do mesmo comando que já tem verificação pendente = sobra de um OTA
  // que terminou (a energia caiu entre gravar a pendência e apagar a marca). Sem ACK "failed": responde a verificação.
  if (interruptedOtaCmd.length() > 0) {
    String pendingOtaCmd = p.isKey(K_OTA_CMD) ? p.getString(K_OTA_CMD, "") : "";
    const bool selfTestPending = p.isKey(K_OTA_SELFTEST) && p.getUChar(K_OTA_SELFTEST, 0) == 1;
    if (otaguard::inProgressMarkIsLeftover(interruptedOtaCmd.c_str(), pendingOtaCmd.c_str(), selfTestPending)) {
      p.remove(K_OTA_INPROG);
      LOGW("[RECOVERY][OTA] Marca de download em andamento era sobra do OTA que terminou (cmd=%s): "
           "o resultado sai pela verificação da versão.", interruptedOtaCmd.c_str());
      interruptedOtaCmd = "";
    }
  }
  if (interruptedOtaCmd.length() > 0) {
    // v5.33.2 (FW-OTA-DIAG-01): o motivo real vem do esp_reset_reason(); o `reason` do ACK continua
    // `ota_power_loss` (a nuvem e o site já conhecem) e o detalhe diz o que de fato interrompeu.
    otaguard::InterruptKind ik = otaguard::IntUnknown;
    if (resetCode == ESP_RST_POWERON || resetCode == ESP_RST_BROWNOUT) ik = otaguard::IntPower;
    else if (resetCode == ESP_RST_PANIC || resetCode == ESP_RST_TASK_WDT || resetCode == ESP_RST_INT_WDT ||
             resetCode == ESP_RST_WDT) ik = otaguard::IntCrash;
    else if (resetCode == ESP_RST_SW) ik = otaguard::IntSoftware;
    else if (resetCode == ESP_RST_EXT) ik = otaguard::IntExternal;
    LOGW("[RECOVERY][OTA] Download OTA interrompido por %s! Partição '%s' (v%s) preservada intacta. cmd=%s",
         otaguard::interruptText(ik), g_runningPartition, FW_VERSION, interruptedOtaCmd.c_str());
    p.remove(K_OTA_INPROG);
    enqueueAck(interruptedOtaCmd.c_str(), "failed", "ota", 0, "ota_power_loss", otaguard::interruptDetail(ik));
  }

  // 3. Verificação de Self-Test pós-OTA
  uint8_t selfTestFlag = p.isKey(K_OTA_SELFTEST) ? p.getUChar(K_OTA_SELFTEST, 0) : 0;
  if (selfTestFlag == 1) {
    String pendingTarget = p.isKey(K_OTA_TARGET) ? p.getString(K_OTA_TARGET, "") : "";
    if (pendingTarget.length() > 0 && !pendingTarget.equalsIgnoreCase(FW_VERSION)) {
      // O bootloader já reverteu para a partição anterior antes da aprovação (observação de 90s);
      // limpa apenas ota_selftest e preserva ota_cmd/ota_target para o ACK pós-MQTT.
      p.remove(K_OTA_SELFTEST);
      LOGW("[OTA][SELF-TEST] Bootloader já reverteu de v%s para v%s; ACK de rollback será enviado ao conectar.",
           pendingTarget.c_str(), FW_VERSION);
    } else if (resetCode == ESP_RST_PANIC || resetCode == ESP_RST_TASK_WDT ||
               resetCode == ESP_RST_INT_WDT || resetCode == ESP_RST_WDT) {
      p.end();
      triggerEmergencyOtaRollbackAndReboot("crash_after_ota");
      return;
    } else {
      g_appSelfTestPending = true;
      LOGI("[OTA][SELF-TEST] Aguardando verificação de estabilidade local e conexão mTLS AWS IoT...");
    }
  }

  p.end();
  cfgSet(c);
  printConfig();
}
