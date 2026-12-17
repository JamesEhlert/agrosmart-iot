/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/services/local_controls.cpp
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-12 UTC (v5.33.0 FW-OFFLINE-SCHED-01: rega de emergência sem internet, pelas
 *          mesmas travas do botão; decisão em core/offline_irrigation.h)
 * REVISÃO ANTERIOR: 2026-12-08 UTC (v5.30.4 FW-BTN-2 + FW-ACK-8: proteção do botão do display — troca no
 *          máximo a cada 0,4 s; mais de 10 trocas em 60 s = pausa de 30 s; UM registro na nuvem por
 *          rajada (3 s sem apertos ou 30 s), que espera a vaga do outbox em vez de ser descartado)
 * REVISÃO ANTERIOR: 2026-12-07 UTC (v5.30.3 FW-ACK-6: evento do display não é mais descartado como "velho"
 *          no mesmo instante em que entra na fila; v5.30.1 FW-ACK-5: evento do display com o outbox OCUPADO espera numa
 *          fila em RAM em vez de ser descartado como "0 vagas"; btn_fault só quando > 0)
 *          (v5.29.1: botão de irrigação respeita o modo seguro por
 *          reinícios anormais, como já respeitava o de energia)
 * REVISÃO ANTERIOR: 2026-11-24 UTC (v5.27.0)
 * PROPÓSITO: Botões físicos (display GPIO27, irrigação GPIO25), energia do display e
 *            eventos locais rastreáveis (`loc-...`) no outbox durável de ACK.
 *            A lógica de tempo (anti-repique, segurar, travado) e o modelo do display
 *            ficam em core/local_input.h, com testes nativos.
 * ===================================================================================
 */
#include "services/local_controls.h"
#include "config/app_config.h"
#include "config/board_pins.h"
#include "core/ack_outbox.h"
#include "core/local_input.h"
#include "core/offline_irrigation.h"
#include "core/display_tap_policy.h"
#include "core/telemetry_json.h"
#include "core/time_math.h"
#include "core/valve_controller.h"
#include "hal/rtc_time_service.h"
#include "hal/sensor_drivers.h"
#include "services/diagnostics_service.h"
#include "services/wdx_link.h"
#include "services/logger.h"
#include "services/ota_manager.h"
#include "tasks/rtos_sync.h"
#include <Preferences.h>
#include <esp_task_wdt.h>
#include <atomic>

static const char* LOCAL_NVS_NS = "agrolocal";
static const char* K_DISP_DEF   = "disp_def";
static const char* K_BTN_MIN    = "btn_min";
static const char* K_CLOUD_EP   = "cloud_last_ep";  // v5.33.0 (FW-OFFLINE-SCHED-01): última conversa com a nuvem
static const char* K_EMG_EP     = "emg_last_ep";    // v5.33.0: última rega de emergência

static SemaphoreHandle_t s_cmdSection = nullptr;
static portMUX_TYPE      s_dispMux = portMUX_INITIALIZER_UNLOCKED;
static agrodisp::Model   s_disp;
static std::atomic<bool>     s_dispWake{false};
static std::atomic<uint8_t>  s_btnMin{static_cast<uint8_t>(BTN_IRRIG_DEFAULT_MIN)};
static std::atomic<uint8_t>  s_btnFault{0};      // bit0 = display travado, bit1 = irrigação travado
static std::atomic<uint32_t> s_localSeq{0};
// v5.30.4 (FW-BTN-2): proteção do botão do display. Só a task dos botões mexe nos 4 primeiros.
static disptap::Limiter s_tapLimiter(disptap::LimiterConfig{DISP_TAP_MIN_INTERVAL_MS, DISP_TAP_WINDOW_MAX,
                                                            DISP_TAP_WINDOW_MS, DISP_TAP_PAUSE_MS});
static disptap::Burst   s_dispBurst;
static uint32_t s_dispBurstLastTryMs = 0;
static bool     s_dispBurstWaitLogged = false;
static uint32_t s_pauseIgnoredAtStart = 0;
static std::atomic<uint32_t> s_tapIgnored{0};   // apertos ignorados (intervalo ou pausa), desde o boot
static std::atomic<uint32_t> s_tapPauses{0};    // pausas anti-abuso, desde o boot
static const disptap::BurstConfig kDispBurst{DISP_BURST_QUIET_MS, DISP_BURST_MAX_MS};

static agrobtn::Button s_btnDisplay(agrobtn::Config{BTN_DEBOUNCE_MS, 0, BTN_STUCK_MS, BTN_REARM_MS});
static agrobtn::Button s_btnIrrig(agrobtn::Config{BTN_DEBOUNCE_MS, BTN_IRRIG_HOLD_MS, BTN_STUCK_MS, BTN_REARM_MS});

// Só a task dos botões mexe nestes dois.
static bool s_irrigPressConsumed = false;        // este aperto já DESLIGOU: não liga ao segurar
static char s_irrigOnByThisPress[48] = {0};      // LIGAR feito pelo aperto que ainda está em curso

// ---------------------------------------------------------------------------------
// Seção crítica de comandos da válvula
// ---------------------------------------------------------------------------------
ValveCommandSection::ValveCommandSection() : held_(false) {
  if (s_cmdSection != nullptr) {
    held_ = (xSemaphoreTake(s_cmdSection, pdMS_TO_TICKS(VALVE_CMD_SECTION_WAIT_MS)) == pdTRUE);
    if (!held_) LOGW("[LOCAL][SECTION] Secao de comando ocupada por >%lu ms; seguindo sem ela",
                     static_cast<unsigned long>(VALVE_CMD_SECTION_WAIT_MS));
  }
}
ValveCommandSection::~ValveCommandSection() {
  if (held_ && s_cmdSection != nullptr) xSemaphoreGive(s_cmdSection);
}

// ---------------------------------------------------------------------------------
// Auxiliares
// ---------------------------------------------------------------------------------
static void nextLocalId(char* out, size_t sz, const char* kind) {
  uint32_t seq = s_localSeq.fetch_add(1) + 1;
  if (!agrolocal::makeEventId(out, sz, g_bootId, seq, kind)) out[0] = '\0';
}

static bool activeCommandIs(const char* id) {
  if (!id || !id[0]) return false;
  bool same = false;
  if (lockSem(valveMutex, 50)) {
    same = (strcmp(g_activeCommandId, id) == 0);
    unlockSem(valveMutex);
  }
  return same;
}

static void storeRainSample(int raw, int pct, bool detected) {
  if (lockSem(dataMutex, 10)) {
    g_latestData.rain_raw = raw;
    g_latestData.rain_pct = pct;
    g_latestData.rain_detected = detected;
    unlockSem(dataMutex);
  }
}

// ---------------------------------------------------------------------------------
// Irrigação pelo botão
// ---------------------------------------------------------------------------------
// Desliga a válvula (qualquer origem). `why` vai no ACK do comando interrompido e no
// evento local de desligar.
static void localValveOff(const char* why) {
  ValveCommandSection section;
  char id[48];
  nextLocalId(id, sizeof(id), "off");
  char interruptedId[48] = {0};
  if (lockSem(valveMutex, 50)) {
    if (g_activeCommandId[0] != '\0') safeCopy(interruptedId, sizeof(interruptedId), g_activeCommandId);
    g_activeCommandId[0] = '\0';
    unlockSem(valveMutex);
  }
  valveApplyCommand(false, 0);  // nunca bloqueado: fecha mesmo sem o mutex (fail-safe)
  LOGM("[LOCAL][IRRIG] Botao: valvula DESLIGADA (evt=%s motivo=%s interrompido=%s)",
       id[0] ? id : "-", why, interruptedId[0] ? interruptedId : "-");
  if (interruptedId[0] != '\0') enqueueAck(interruptedId, "done", "off", 0, why, nullptr);
  if (id[0] != '\0') enqueueAck(id, "done", "off", 0, why, nullptr, interruptedId[0] ? interruptedId : nullptr);
  // Igual ao DESLIGAR remoto: o evento de desligar chega primeiro ao Firestore.
  if (interruptedId[0] != '\0') ackDeferFirstSend(interruptedId, ACK_SIBLING_DEFER_MS);
}

// LIGAR pelo botão: as MESMAS proteções do LIGAR remoto, na mesma ordem.
static void localValveOn() {
  ValveCommandSection section;
  char id[48];
  nextLocalId(id, sizeof(id), "on");
  if (id[0] == '\0') return;
  const int32_t duration = static_cast<int32_t>(s_btnMin.load()) * 60;

  bool open = false;
  uint32_t offAt = 0;
  valveReadStateAtomic(open, offAt);
  if (open) {
    LOGW("[LOCAL][IRRIG] Valvula ja aberta por outra origem; aperto ignorado.");
    return;
  }
  if (otaBusyNow()) {
    LOGW("[LOCAL][IRRIG] LIGAR recusado: atualizacao OTA em andamento.");
    enqueueAck(id, "failed", "on", duration, "ota_in_progress", "ota_busy");
    return;
  }
  if (powerSafeModeActive()) {
    LOGW("[LOCAL][IRRIG] LIGAR recusado: modo seguro de energia.");
    enqueueAck(id, "failed", "on", duration, "power_unstable", "brownout_safe_mode");
    return;
  }
  if (crashSafeModeActive()) {  // v5.29.1 (FW-04)
    LOGW("[LOCAL][IRRIG] LIGAR recusado: modo seguro por reinícios anormais.");
    enqueueAck(id, "failed", "on", duration, "station_unstable", "crash_loop_safe_mode");
    return;
  }
  if (g_valveGuardTripReason.load() != 0) {
    LOGW("[LOCAL][IRRIG] LIGAR recusado: guarda independente com ACK pendente.");
    enqueueAck(id, "failed", "on", duration, "valve_guard_pending", "valve_busy");
    return;
  }
  int rainRaw = 4095, rainPct = 0;
  bool raining = sampleRainSensorNow(rainRaw, rainPct);
  storeRainSample(rainRaw, rainPct, raining);
  if (raining) {
    g_rainInterlocks++;
    LOGW("[LOCAL][IRRIG] LIGAR recusado: sensor de chuva ativo (%d%%).", rainPct);
    enqueueAck(id, "failed", "on", duration, "rain_interlock", "raining_now");
    return;
  }
  agroflood::Decision flood = ackFloodCheck(msNow());
  if (flood.verdict != agroflood::Allowed) {
    g_floodRejects++;
    const char* why = (flood.verdict == agroflood::ValveCooldown) ? "valve_cooldown" : "rate_limited";
    char wait[24];
    snprintf(wait, sizeof(wait), "retry_after_s=%lu", static_cast<unsigned long>((flood.retryAfterMs + 999UL) / 1000UL));
    LOGW("[LOCAL][IRRIG] LIGAR recusado (%s); liberado em %lu ms", why, static_cast<unsigned long>(flood.retryAfterMs));
    enqueueAck(id, "failed", "on", duration, why, wait);
    return;
  }
  // Relógio válido: validade curta para o livro de idempotência. Sem relógio (offline
  // desde o boot) o botão funciona igual: o número local nunca se repete.
  uint32_t nowEp = g_timeSynced ? epochNow() : 0;
  uint64_t expiresAt = isValidEpoch(nowEp) ? static_cast<uint64_t>(nowEp) + static_cast<uint64_t>(duration) + 60ULL : 0ULL;
  if (!ackReserveOn(id, clampValveDurationS(duration), expiresAt)) {
    const char* why = ackOutboxDegraded() ? "ack_storage_unavailable" : "ack_outbox_busy";
    LOGW("[LOCAL][IRRIG] LIGAR recusado: sem vaga duravel (%s).", why);
    enqueueAck(id, "failed", "on", duration, why, "durable_reservation_failed");
    return;
  }
  if (sampleRainSensorNow(rainRaw, rainPct)) {
    storeRainSample(rainRaw, rainPct, true);
    g_rainInterlocks++;
    enqueueAck(id, "failed", "on", duration, "rain_interlock", "raining_before_activation");
    return;
  }
  valveApplyCommand(true, duration, id);
  bool nowOn = false;
  valveReadStateAtomic(nowOn, offAt);
  if (nowOn) {
    ackFloodConsume(msNow());
    safeCopy(s_irrigOnByThisPress, sizeof(s_irrigOnByThisPress), id);
    enqueueAck(id, "started", "on", duration, nullptr, nullptr);
    LOGM("[LOCAL][IRRIG] Botao: valvula LIGADA por %ld s (evt=%s)", static_cast<long>(duration), id);
  } else {
    enqueueAck(id, "failed", "on", duration, "valve_not_on", "valve_failed_to_start");
  }
}

// ---------------------------------------------------------------------------------
// v5.33.0 (FW-OFFLINE-SCHED-01): rega de emergência sem internet
// ---------------------------------------------------------------------------------
static uint32_t s_cloudMarkMs    = 0;   // 0 = gravar na próxima volta conectada (reconexão)
static uint32_t s_emgTickMs      = 0;
static uint32_t s_emgRetryAtMs   = 0;   // recusada pelas travas: próxima tentativa
static bool     s_emgRetryArmed  = false;
static uint8_t  s_emgLastVerdict = 0xFF;
static uint32_t s_emgLastLogMs   = 0;

static bool readNvsEpoch(const char* key, uint32_t& out) {
  out = 0;
  Preferences p;
  if (!p.begin(LOCAL_NVS_NS, true)) return false;
  bool has = p.isKey(key);
  if (has) out = p.getUInt(key, 0);
  p.end();
  return has && out != 0;
}

static void writeNvsEpoch(const char* key, uint32_t ep) {
  Preferences p;
  if (!p.begin(LOCAL_NVS_NS, false)) return;
  p.putUInt(key, ep);
  p.end();
}

static bool s_cloudSeenSinceLoss = false;  // v5.33.2: só grava "perdi a nuvem" se ela foi vista desde a última queda

void offlineIrrigationNoteCloud(uint32_t nowMs) {
  s_cloudSeenSinceLoss = true;
  if (s_cloudMarkMs != 0 && !elapsedAtLeast(nowMs, s_cloudMarkMs, OFFLINE_IRRIG_CLOUD_MARK_MS)) return;
  const uint32_t ep = epochNow();
  if (!g_timeSynced || !isValidEpoch(ep)) return;  // sem hora: tenta na próxima volta
  s_cloudMarkMs = nowMs;
  writeNvsEpoch(K_CLOUD_EP, ep);
  s_emgLastVerdict = 0xFF;  // a próxima queda volta a registrar o motivo
}

// v5.33.2 (FW-OFFLINE-SCHED-03): ao PERDER a nuvem grava a marca na hora (a última gravação podia ter
// até 1 h). Assim as 24 h contam da última conexão real. No máximo 1 escrita a cada 10 min (Wi-Fi
// instável não gasta a flash).
static uint32_t s_lostMarkMs = 0;
void offlineIrrigationNoteCloudLost(uint32_t nowMs) {
  // Boot sem internet também passa aqui: sem conexão vista neste boot, a marca da NVS continua valendo
  // (senão um reinício offline, como o de 6 h, zeraria a contagem das 24 h).
  if (!s_cloudSeenSinceLoss) return;
  if (s_lostMarkMs != 0 && !elapsedAtLeast(nowMs, s_lostMarkMs, OFFLINE_IRRIG_LOST_MARK_MIN_MS)) return;
  const uint32_t ep = epochNow();
  if (!g_timeSynced || !isValidEpoch(ep)) return;  // sem hora: fica a marca anterior (no máx. 1 h antes)
  s_lostMarkMs = nowMs;
  s_cloudSeenSinceLoss = false;
  writeNvsEpoch(K_CLOUD_EP, ep);
  LOGM("[OFFLINE-IRRIG] Nuvem perdida: marca \"última conexão\" gravada agora (as 24 h contam daqui).");
}

// LIGAR da rega de emergência: as MESMAS travas do botão, mas recusa sem ACK (é a estação que
// decidiu sozinha; um recibo de falha por minuto só lotaria o outbox). Devolve true se ligou.
static bool emergencyValveOn() {
  ValveCommandSection section;
  bool open = false;
  uint32_t offAt = 0;
  valveReadStateAtomic(open, offAt);
  const char* why = nullptr;
  if (open) why = "valvula_aberta";
  else if (otaBusyNow()) why = "ota";
  else if (powerSafeModeActive()) why = "modo_seguro_energia";
  else if (crashSafeModeActive()) why = "modo_seguro_travamentos";
  else if (g_valveGuardTripReason.load() != 0) why = "guarda_pendente";
  int rainRaw = 4095, rainPct = 0;
  if (!why) {
    bool raining = sampleRainSensorNow(rainRaw, rainPct);
    storeRainSample(rainRaw, rainPct, raining);
    if (raining) { g_rainInterlocks++; why = "chuva"; }
  }
  if (!why && ackFloodCheck(msNow()).verdict != agroflood::Allowed) why = "anti_rajada";
  if (why) {
    LOGW("[OFFLINE-IRRIG] Rega de emergência adiada: %s (nova tentativa em %lu min).", why,
         static_cast<unsigned long>(OFFLINE_IRRIG_RETRY_MS / 60000UL));
    return false;
  }
  char id[48];
  nextLocalId(id, sizeof(id), "on");
  if (id[0] == '\0') return false;
  const int32_t duration = static_cast<int32_t>(s_btnMin.load()) * 60;
  const uint32_t nowEp = epochNow();
  const uint64_t expiresAt = isValidEpoch(nowEp) ? static_cast<uint64_t>(nowEp) + static_cast<uint64_t>(duration) + 60ULL : 0ULL;
  if (!ackReserveOn(id, clampValveDurationS(duration), expiresAt)) {
    LOGW("[OFFLINE-IRRIG] Rega de emergência adiada: sem vaga durável no outbox (%s).",
         ackOutboxDegraded() ? "ack_storage_unavailable" : "ack_outbox_busy");
    return false;
  }
  if (sampleRainSensorNow(rainRaw, rainPct)) {
    storeRainSample(rainRaw, rainPct, true);
    g_rainInterlocks++;
    enqueueAck(id, "failed", "on", duration, "rain_interlock", "raining_before_activation");
    return false;
  }
  valveApplyCommand(true, duration, id);
  bool nowOn = false;
  valveReadStateAtomic(nowOn, offAt);
  if (!nowOn) {
    enqueueAck(id, "failed", "on", duration, "valve_not_on", "valve_failed_to_start");
    return false;
  }
  ackFloodConsume(msNow());
  enqueueAck(id, "started", "on", duration, "offline_emergency", nullptr);
  LOGW("[OFFLINE-IRRIG] Rega de EMERGÊNCIA: válvula LIGADA por %ld s (sem a nuvem há mais de %lu h; evt=%s).",
       static_cast<long>(duration), static_cast<unsigned long>(OFFLINE_IRRIG_OFFLINE_S / 3600UL), id);
  return true;
}

void offlineIrrigationTick(uint32_t nowMs, uint32_t bootOfflineMs) {
  s_cloudMarkMs = 0;  // ao reconectar, grava a marca da nuvem na hora
  if (s_emgTickMs != 0 && !elapsedAtLeast(nowMs, s_emgTickMs, OFFLINE_IRRIG_TICK_MS)) return;
  s_emgTickMs = nowMs;
  if (s_emgRetryArmed && !timeReached(nowMs, s_emgRetryAtMs)) return;
  s_emgRetryArmed = false;

  offirr::Inputs in{};
  in.nowEp = epochNow();
  in.epochValid = g_timeSynced && isValidEpoch(in.nowEp);
  in.haveLastCloud = readNvsEpoch(K_CLOUD_EP, in.lastCloudEp);
  in.haveLastEmg = readNvsEpoch(K_EMG_EP, in.lastEmgEp);
  in.bootOfflineMs = bootOfflineMs;
  bool open = false;
  uint32_t offAt = 0;
  valveReadStateAtomic(open, offAt);
  in.valveOpen = open;
  in.safeMode = powerSafeModeActive() || crashSafeModeActive();
  in.soilPct = -1;
  if (lockSem(dataMutex, 50)) {
    in.soilFault = g_latestData.soil_fault;
    in.soilPct = g_latestData.soil_moisture;
    in.soilEp = g_latestData.timestamp;
    in.raining = g_latestData.rain_detected;
    unlockSem(dataMutex);
  } else {
    return;
  }
  const offirr::Params prm{OFFLINE_IRRIG_OFFLINE_S, OFFLINE_IRRIG_BOOT_MIN_MS, OFFLINE_IRRIG_BOOT_MAX_MS,
                           OFFLINE_IRRIG_SPACING_S, OFFLINE_IRRIG_SOIL_MAX_PCT, OFFLINE_IRRIG_SOIL_MAX_AGE_S};
  const offirr::Verdict v = offirr::decide(in, prm);
  // Uma linha quando o motivo muda (e no máximo a cada 1 h se continuar igual), só depois da janela de 5 min.
  if (bootOfflineMs >= OFFLINE_IRRIG_BOOT_MIN_MS &&
      (static_cast<uint8_t>(v) != s_emgLastVerdict || elapsedAtLeast(nowMs, s_emgLastLogMs, 3600UL * 1000UL))) {
    s_emgLastVerdict = static_cast<uint8_t>(v);
    s_emgLastLogMs = nowMs;
    const long semNuvemH = (in.haveLastCloud && in.epochValid && in.nowEp >= in.lastCloudEp)
                               ? static_cast<long>((in.nowEp - in.lastCloudEp) / 3600UL) : -1L;
    LOGM("[OFFLINE-IRRIG] Rega de emergência: %s (sem a nuvem há %ld h; solo=%d%% falha=%d; meta < %d%%).",
         offirr::verdictName(v), semNuvemH, in.soilPct, static_cast<int>(in.soilFault), OFFLINE_IRRIG_SOIL_MAX_PCT);
  }
  if (v != offirr::Fire) return;
  if (emergencyValveOn()) {
    writeNvsEpoch(K_EMG_EP, in.nowEp);
  } else {
    s_emgRetryAtMs = nowMs + OFFLINE_IRRIG_RETRY_MS;
    s_emgRetryArmed = true;
  }
}

// ---------------------------------------------------------------------------------
// Display pelo botão
// ---------------------------------------------------------------------------------
static void enqueueDisplayEvent(bool on, int32_t durationS, const agroack::BurstMeta& meta) {
  char id[48];
  nextLocalId(id, sizeof(id), "disp");
  if (id[0] == '\0') return;
  enqueueDisplayBurstAck(id, "done", durationS, on ? "display_on" : "display_off", meta);
}

// v5.30.4 (FW-BTN-2 + FW-ACK-8): grava UM registro por rajada, quando ela fecha (3 s sem apertos ou
// 30 s desde o primeiro). O display é conveniência: o registro só entra com folga no outbox (as
// vagas ficam para LIGAR/DESLIGAR da válvula), mas agora ESPERA a vaga em vez de ser descartado.
// Enquanto espera, apertos novos somam no mesmo registro (estado final, trocas e ignorados).
static void flushDisplayBurst() {
  if (!s_dispBurst.open()) return;
  const uint32_t now = msNow();  // relógio próprio (FW-ACK-6): o `now` do laço é anterior ao aperto
  if (!s_dispBurst.ready(now, kDispBurst)) return;
  if (static_cast<uint32_t>(now - s_dispBurstLastTryMs) < DISP_EVT_RETRY_MS) return;
  s_dispBurstLastTryMs = now;
  if (!lockSem(durableAckMutex, 10)) return;  // outbox ocupado: tenta na próxima volta
  unsigned freeSlots = g_durableAcks.freeSlots();
  unlockSem(durableAckMutex);
  if (freeSlots < LOCAL_DISPLAY_EVENT_MIN_FREE) {
    if (!s_dispBurstWaitLogged) {
      s_dispBurstWaitLogged = true;
      LOGW("[LOCAL][DISPLAY] Registro do botao aguardando vaga no outbox (vagas livres=%u, minimo=%u); nao sera descartado.",
           freeSlots, static_cast<unsigned>(LOCAL_DISPLAY_EVENT_MIN_FREE));
    }
    return;
  }
  agroack::BurstMeta meta;
  meta.toggles = s_dispBurst.toggles();
  meta.spanS = s_dispBurst.spanS();
  meta.ignored = s_dispBurst.ignoredPresses();
  const uint32_t ageS = s_dispBurst.ageS(now);
  const uint32_t nowEp = epochNow();
  meta.lastTapEpoch = disptap::lastTapEpoch(nowEp, g_timeSynced && isValidEpoch(nowEp), ageS);
  const bool on = s_dispBurst.finalOn();
  const int32_t durationS = s_dispBurst.finalDurationS();
  s_dispBurst.clear();
  LOGI("[LOCAL][DISPLAY] Registro do botao: display %s (%u troca(s) em %u s, %u aperto(s) ignorado(s), ultimo ha %lu s%s).",
       on ? "ligado" : "desligado", static_cast<unsigned>(meta.toggles), static_cast<unsigned>(meta.spanS),
       static_cast<unsigned>(meta.ignored), static_cast<unsigned long>(ageS),
       s_dispBurstWaitLogged ? ", esperou vaga" : "");
  s_dispBurstWaitLogged = false;
  enqueueDisplayEvent(on, durationS, meta);
}

static void handleDisplayPress() {
  const uint32_t now = msNow();
  const disptap::Verdict v = s_tapLimiter.onPress(now);
  if (disptap::ignored(v)) {
    s_tapIgnored++;
    s_dispBurst.addIgnored();
    if (v == disptap::PauseStarted) {
      s_tapPauses++;
      s_pauseIgnoredAtStart = s_tapIgnored.load();
      LOGW("[LOCAL][DISPLAY] Botao do display em pausa por %lus: mais de %u trocas em %lus (protecao contra abuso). Display mantido como esta.",
           static_cast<unsigned long>(DISP_TAP_PAUSE_MS / 1000UL), static_cast<unsigned>(DISP_TAP_WINDOW_MAX),
           static_cast<unsigned long>(DISP_TAP_WINDOW_MS / 1000UL));
    } else {
      LOGD("[LOCAL][DISPLAY] Aperto ignorado (%s).", v == disptap::IgnorePaused ? "pausa" : "intervalo < 0,4 s");
    }
    return;
  }
  portENTER_CRITICAL(&s_dispMux);
  agrodisp::TapResult r = s_disp.tap(now, DISPLAY_TAP_ON_MS);
  bool defOn = s_disp.defaultOn();
  portEXIT_CRITICAL(&s_dispMux);
  s_dispWake.store(true);
  bool on = (r == agrodisp::TurnedOn);
  int32_t durationS = (on && !defOn) ? static_cast<int32_t>(DISPLAY_TAP_ON_MS / 1000UL) : 0;
  LOGI("[LOCAL][DISPLAY] Botao: display %s", on ? (defOn ? "ligado (padrao)" : "ligado por 5 min") : "desligado");
  s_dispBurst.addToggle(now, on, durationS);
}

// ---------------------------------------------------------------------------------
// API pública
// ---------------------------------------------------------------------------------
void localControlsInit() {
  if (s_cmdSection == nullptr) s_cmdSection = xSemaphoreCreateMutex();
  pinMode(PIN_BTN_DISPLAY, INPUT_PULLUP);
  pinMode(PIN_BTN_IRRIGATION, INPUT_PULLUP);

  bool defOn = true;  // sem chave na NVS: comportamento das versões anteriores (sempre aceso)
  uint8_t btnMin = static_cast<uint8_t>(BTN_IRRIG_DEFAULT_MIN);
  Preferences p;
  if (p.begin(LOCAL_NVS_NS, false)) {
    if (p.isKey(K_DISP_DEF)) defOn = (p.getUChar(K_DISP_DEF, 1) != 0);
    if (p.isKey(K_BTN_MIN)) {
      uint8_t v = p.getUChar(K_BTN_MIN, btnMin);
      if (agrolocal::validBtnMinutes(v)) btnMin = v;
    }
    p.end();
  } else {
    LOGW("[LOCAL] NVS 'agrolocal' indisponivel; usando padroes.");
  }
  s_btnMin.store(btnMin);

  delay(5);  // pull-up interno estabiliza antes da primeira leitura
  uint32_t now = msNow();
  portENTER_CRITICAL(&s_dispMux);
  s_disp.begin(defOn, now, DISPLAY_BOOT_SHOW_MS);
  portEXIT_CRITICAL(&s_dispMux);
  bool dispAtBoot = (digitalRead(PIN_BTN_DISPLAY) == LOW);
  bool irrigAtBoot = (digitalRead(PIN_BTN_IRRIGATION) == LOW);
  s_btnDisplay.begin(dispAtBoot, now);
  s_btnIrrig.begin(irrigAtBoot, now);
  LOGI("[LOCAL] Botoes prontos (display=GPIO%d, irrigacao=GPIO%d). Display padrao=%s, irrigacao pelo botao=%u min.",
       static_cast<int>(PIN_BTN_DISPLAY), static_cast<int>(PIN_BTN_IRRIGATION),
       defOn ? "ligado" : "desligado", static_cast<unsigned>(btnMin));
  if (dispAtBoot || irrigAtBoot) {
    LOGW("[LOCAL] Botao apertado no boot (display=%d, irrigacao=%d): ignorado ate soltar.",
         int(dispAtBoot), int(irrigAtBoot));
  }
}

bool localDisplayShouldBeOn() {
  uint32_t now = msNow();
  portENTER_CRITICAL(&s_dispMux);
  bool on = s_disp.isOn(now);
  portEXIT_CRITICAL(&s_dispMux);
  return on;
}

bool localDisplayTakeWake() {
  return s_dispWake.exchange(false);
}

void taskLocalControls(void* pvParameters) {
  (void)pvParameters;
#ifdef ESP32
  wdtAddCurrentTask("btn");  // v5.33.2 (FW-WDT-CHK-01): retorno conferido
#endif
  bool lastDispOn = localDisplayShouldBeOn();
  uint32_t lastDispCheckMs = msNow();
  for (;;) {
#ifdef ESP32
    wdtFeedAndCheckIn();  // v5.35.0 (FW-WDX-01): watchdog + presença no sinal de vida
#endif
    uint32_t now = msNow();

    if (s_tapLimiter.tick(now)) {  // v5.30.4 (FW-BTN-2): fim da pausa anti-abuso
      LOGI("[LOCAL][DISPLAY] Pausa do botao do display encerrada (%lu aperto(s) ignorado(s) durante a pausa).",
           static_cast<unsigned long>(s_tapIgnored.load() - s_pauseIgnoredAtStart));
    }

    switch (s_btnDisplay.update(digitalRead(PIN_BTN_DISPLAY) == LOW, now)) {
      case agrobtn::PressEdge:
        handleDisplayPress();
        break;
      case agrobtn::StuckDetected:
        s_btnFault.fetch_or(0x01);
        LOGE("[LOCAL][DISPLAY] Botao do display apertado por >%lus: considerado travado e ignorado ate soltar.",
             static_cast<unsigned long>(BTN_STUCK_MS / 1000UL));
        requestImmediateTelemetry("button_fault");
        break;
      case agrobtn::StuckCleared:
        s_btnFault.fetch_and(static_cast<uint8_t>(~0x01));
        LOGI("[LOCAL][DISPLAY] Botao do display voltou ao normal.");
        requestImmediateTelemetry("button_fault_cleared");
        break;
      default:
        break;
    }

    switch (s_btnIrrig.update(digitalRead(PIN_BTN_IRRIGATION) == LOW, now)) {
      case agrobtn::PressEdge: {
        bool open = false;
        uint32_t offAt = 0;
        valveReadStateAtomic(open, offAt);
        s_irrigPressConsumed = open;
        s_irrigOnByThisPress[0] = '\0';
        if (open) localValveOff("local_button_stop");  // qualquer toque desliga
        break;
      }
      case agrobtn::HoldReached:
        if (!s_irrigPressConsumed) localValveOn();
        break;
      case agrobtn::StuckDetected:
        s_btnFault.fetch_or(0x02);
        LOGE("[LOCAL][IRRIG] Botao de irrigacao apertado por >%lus: considerado travado e ignorado ate soltar.",
             static_cast<unsigned long>(BTN_STUCK_MS / 1000UL));
        // Se foi ESTE aperto (travado) que ligou a válvula, ela é desligada.
        if (activeCommandIs(s_irrigOnByThisPress)) localValveOff("button_stuck");
        s_irrigOnByThisPress[0] = '\0';
        requestImmediateTelemetry("button_fault");
        break;
      case agrobtn::StuckCleared:
        s_btnFault.fetch_and(static_cast<uint8_t>(~0x02));
        LOGI("[LOCAL][IRRIG] Botao de irrigacao voltou ao normal.");
        requestImmediateTelemetry("button_fault_cleared");
        break;
      case agrobtn::Released:
        s_irrigOnByThisPress[0] = '\0';
        break;
      default:
        break;
    }

    flushDisplayBurst();  // v5.30.4 (FW-BTN-2): um registro por rajada; espera a vaga

    // Fim de um "ligar por X min": acorda a taskDisplay para apagar na hora.
    if (static_cast<uint32_t>(now - lastDispCheckMs) >= 500UL) {
      lastDispCheckMs = now;
      bool on = localDisplayShouldBeOn();
      if (on != lastDispOn) {
        lastDispOn = on;
        s_dispWake.store(true);
      }
    }
    vTaskDelay(pdMS_TO_TICKS(BTN_POLL_MS));
  }
}

bool localConfigPresent(JsonDocument& doc) {
  return (doc.containsKey("display_mode") && !doc["display_mode"].isNull()) ||
         (doc.containsKey("btn_irrig_min") && !doc["btn_irrig_min"].isNull());
}

bool localControlsApplyConfig(JsonDocument& doc, const char** reasonOut, const char** errorOut) {
  *reasonOut = "invalid_config";
  *errorOut = nullptr;
  bool hasMode = doc.containsKey("display_mode") && !doc["display_mode"].isNull();
  bool hasBtn = doc.containsKey("btn_irrig_min") && !doc["btn_irrig_min"].isNull();
  bool hasMinutes = doc.containsKey("display_minutes") && !doc["display_minutes"].isNull();

  // 1) Valida TUDO antes de mudar qualquer coisa.
  agrolocal::DisplayMode mode = agrolocal::ModeInvalid;
  long minutes = 0;
  if (hasMode) {
    if (!doc["display_mode"].is<const char*>()) { *errorOut = "invalid_display_mode"; return false; }
    mode = agrolocal::parseDisplayMode(doc["display_mode"].as<const char*>());
    if (mode == agrolocal::ModeInvalid) { *errorOut = "invalid_display_mode"; return false; }
    if (mode == agrolocal::ModeOn) {
      if (!hasMinutes || !doc["display_minutes"].is<int>()) { *errorOut = "display_minutes_required"; return false; }
      minutes = doc["display_minutes"].as<int>();
      if (!agrolocal::validDisplayMinutes(minutes)) { *errorOut = "display_minutes_out_of_range"; return false; }
    } else if (hasMinutes) {
      *errorOut = "display_minutes_only_with_on";
      return false;
    }
  } else if (hasMinutes) {
    *errorOut = "display_minutes_without_mode";
    return false;
  }
  long btn = 0;
  if (hasBtn) {
    if (!doc["btn_irrig_min"].is<int>()) { *errorOut = "btn_irrig_min_invalid"; return false; }
    btn = doc["btn_irrig_min"].as<int>();
    if (!agrolocal::validBtnMinutes(btn)) { *errorOut = "btn_irrig_min_out_of_range"; return false; }
  }
  if (!hasMode && !hasBtn) { *errorOut = "empty_local_config"; return false; }

  // 2) Persiste o que é permanente (gravação conferida por leitura).
  bool persistDefault = (mode == agrolocal::ModeDefaultOn || mode == agrolocal::ModeDefaultOff);
  if (hasBtn || persistDefault) {
    bool ok = false;
    Preferences p;
    if (p.begin(LOCAL_NVS_NS, false)) {
      ok = true;
      if (hasBtn) {
        uint8_t v = static_cast<uint8_t>(btn);
        ok = (p.putUChar(K_BTN_MIN, v) == 1) && (p.getUChar(K_BTN_MIN, 0) == v);
      }
      if (ok && persistDefault) {
        uint8_t v = (mode == agrolocal::ModeDefaultOn) ? 1 : 0;
        ok = (p.putUChar(K_DISP_DEF, v) == 1) && (p.getUChar(K_DISP_DEF, 9) == v);
      }
      p.end();
    }
    if (!ok) {
      *reasonOut = "nvs_write_error";
      *errorOut = "failed_to_persist_config";
      return false;
    }
  }

  // 3) Aplica na RAM.
  if (hasBtn) s_btnMin.store(static_cast<uint8_t>(btn));
  if (hasMode) {
    uint32_t now = msNow();
    portENTER_CRITICAL(&s_dispMux);
    switch (mode) {
      case agrolocal::ModeOn: s_disp.setOnFor(now, static_cast<uint32_t>(minutes) * 60000UL); break;
      case agrolocal::ModeOff: s_disp.turnOff(); break;
      case agrolocal::ModeDefaultOn: s_disp.setDefault(true); break;
      case agrolocal::ModeDefaultOff: s_disp.setDefault(false); break;
      default: break;
    }
    portEXIT_CRITICAL(&s_dispMux);
    s_dispWake.store(true);
  }
  *reasonOut = (hasMode && hasBtn) ? "local_config_updated" : (hasMode ? "display_updated" : "buttons_updated");
  LOGM("[LOCAL][CONFIG] %s (display_mode=%s minutos=%ld btn_irrig_min=%ld)", *reasonOut,
       hasMode ? doc["display_mode"].as<const char*>() : "-", minutes, hasBtn ? btn : -1L);
  return true;
}

void localControlsFillSys(JsonObject sys) {
  uint32_t now = msNow();
  portENTER_CRITICAL(&s_dispMux);
  bool on = s_disp.isOn(now);
  bool def = s_disp.defaultOn();
  uint32_t left = s_disp.leftS(now);
  portEXIT_CRITICAL(&s_dispMux);
  sys["disp"] = on ? 1 : 0;
  sys["disp_def"] = def ? 1 : 0;
  sys["disp_left_s"] = left;
  sys["btn_min"] = static_cast<unsigned>(s_btnMin.load());
  teljson::setCounter(sys, "btn_fault", static_cast<unsigned>(s_btnFault.load()));  // v5.30.1: só quando > 0
  // v5.30.4 (FW-BTN-2): proteção do botão do display, desde o boot (só quando > 0).
  teljson::setCounter(sys, "disp_tap_ign", s_tapIgnored.load());
  teljson::setCounter(sys, "disp_pause", s_tapPauses.load());
}
