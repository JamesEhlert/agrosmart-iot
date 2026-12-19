/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/src/core/valve_controller.cpp
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-17 UTC (v5.35.1: FW-VALVE-ORDER-01, FW-VALVE-PINCHK-01, FW-VALVE-GUARD-PURE-01)
 * PROPÓSITO: Implementação do controle físico da válvula solenoide e fail-safe GPIO.
 * v5.35.1: (1) o estado e o prazo são publicados ANTES de energizar o pino; (2) a decisão da guarda
 *   independente passou para core/valve_guard.h (pura, testada no PC) e ganhou a recusa de prazo
 *   absurdo; (3) a guarda lê o pino de volta e reafirma o nível fechado se o estado diz "fechada".
 * ===================================================================================
 */
#include "core/valve_controller.h"
#include "config/board_pins.h"
#include "config/app_config.h"
#include "core/time_math.h"
#include "core/valve_guard.h"
#include "hal/rtc_time_service.h"
#include "hal/sensor_drivers.h"
#include "services/logger.h"
#include <esp_timer.h>

volatile bool     g_valveState               = false;
volatile uint32_t g_valveOffTimeMs           = 0;
uint32_t          g_valveContinuousOnStartMs = 0;
uint32_t          g_valveLastDebugMs         = 0;
char              g_lastCommandId[48]        = {0};
char              g_activeCommandId[48]      = {0};
bool              g_hasActiveCmdInNvs        = false;

// v5.25.0 (Fase 3B): guarda independente
std::atomic<uint32_t> g_valveTaskHeartbeatMs{0};
std::atomic<uint32_t> g_valveGuardCapDeadlineMs{0};
std::atomic<uint8_t>  g_valveGuardTripReason{0};
std::atomic<uint32_t> g_valveGuardTrips{0};
std::atomic<uint32_t> g_valvePinFixes{0};       // v5.35.1 (FW-VALVE-PINCHK-01): pino reafirmado fechado pela guarda
std::atomic<bool>     g_valvePinReadbackOk{false};  // v5.35.1: autoteste da leitura de volta do pino no boot
std::atomic<uint32_t> g_valveLastClosedMs{0};  // v5.26.0 (Fase 4.0-E)
std::atomic<uint32_t> g_activeStartEpoch{0};   // v5.33.0 (FW-OFF-STALE-01)
static esp_timer_handle_t s_valveGuardTimer = nullptr;

void valveSetOffLocked() {
  bool wasOpen = false;
  uint32_t dummyOff = 0;
  valveReadStateAtomic(wasOpen, dummyOff);

  valvePinWrite(false);
  valveWriteStateAtomic(false, 0);
  g_valveGuardCapDeadlineMs.store(0);
  if (wasOpen) { uint32_t t = msNow(); g_valveLastClosedMs.store(t ? t : 1); }
  if (wasOpen) {  // v5.34.0 (FW-LOG-MARK-01): marco do OFF com o tempo real aberta (só se estava aberta)
    const uint32_t openMs = g_valveContinuousOnStartMs ? static_cast<uint32_t>(msNow() - g_valveContinuousOnStartMs) : 0;
    LOGM("[VALVULA] OFF | aberta por %lu.%lu s | cmd=%s", static_cast<unsigned long>(openMs / 1000UL),
         static_cast<unsigned long>((openMs % 1000UL) / 100UL), g_activeCommandId[0] ? g_activeCommandId : "-");
  }
  g_valveContinuousOnStartMs = 0;
  g_valveLastDebugMs = 0;
  // Keep active recovery evidence until terminal ACK is durably committed.

  if (wasOpen) {
    requestDeferredTelemetryAfterValve("valve_off");
  }
}

void valveSetOnForLocked(uint32_t durationS, const char* cmdId) {
  if (durationS == 0) {
    valveSetOffLocked();
    return;
  }

  bool wasOpen = false;
  uint32_t dummyOff = 0;
  valveReadStateAtomic(wasOpen, dummyOff);

  uint32_t now = msNow();
  if (!wasOpen || g_valveContinuousOnStartMs == 0) {
    g_valveContinuousOnStartMs = now;
  }
  // Teto contínuo e estado (com o prazo) publicados para a guarda ANTES de energizar o pino.
  // v5.35.1 (FW-VALVE-ORDER-01): antes o pino era energizado primeiro e o estado vinha depois; nesse
  // intervalo a guarda independente via "fechada" e não vigiava. Agora, do primeiro instante com o relé
  // ligado, o prazo já está valendo para a guarda.
  g_valveGuardCapDeadlineMs.store(g_valveContinuousOnStartMs + (MAX_VALVE_DURATION_S * 1000UL));
  valveWriteStateAtomic(true, now + durationS * 1000UL);
  valvePinWrite(true);
  g_valveLastDebugMs = now;
  if (cmdId && cmdId[0] != '\0') {
    safeCopy(g_activeCommandId, sizeof(g_activeCommandId), cmdId);
    // v5.33.0 (FW-OFF-STALE-01): quando esta rega começou (para recusar um DESLIGAR reentregue
    // que foi emitido antes dela). Sem hora válida fica 0 e o DESLIGAR sempre fecha.
    const uint32_t startEp = epochNow();
    g_activeStartEpoch.store(isValidEpoch(startEp) ? startEp : 0);
    // Durable reservation already committed before activation.
  }
  LOGM("[VALVULA] ON por %lus (cmd=%s)", static_cast<unsigned long>(durationS), cmdId ? cmdId : "-");
  requestDeferredTelemetryAfterValve("valve_on");
}

void valveApplyCommand(bool turnOn, int32_t durationS, const char* cmdId) {
  if (lockSem(valveMutex, 50)) {
    if (!turnOn) {
      LOGI("[VALVULA] OFF imediato.");
      valveSetOffLocked();
    } else {
      uint32_t safeS = clampValveDurationS(durationS);
      valveSetOnForLocked(safeS, cmdId);
    }
    unlockSem(valveMutex);
  } else {
    LOGE("[FAIL-SAFE] Mutex da válvula ocupado. Forçando OFF físico (GPIO) de forma atômica.");
    valvePinWrite(false);
    valveWriteStateAtomic(false, 0);
    { uint32_t t = msNow(); g_valveLastClosedMs.store(t ? t : 1); }
    g_valveGuardCapDeadlineMs.store(0);
    requestDeferredTelemetryAfterValve("valve_failsafe_off");
  }
}

// ---------------------------------------------------------------------------------
// Guarda independente (v5.25.0 (Fase 3B)) — roda na task do esp_timer, sem mutex e sem log.
// Só age com a válvula ABERTA; nunca abre nada.
// ---------------------------------------------------------------------------------
static valveguard::PinWatch s_valveGuardPinWatch;

static void valveGuardCallback(void* /*arg*/) {
  valveguard::Input in;
  valveReadStateAtomic(in.stateOpen, in.offAtMs);
  // Heartbeat lido ANTES do relógio para a subtração nunca ficar negativa.
  in.heartbeatMs = g_valveTaskHeartbeatMs.load();
  in.capMs = g_valveGuardCapDeadlineMs.load();
  in.nowMs = msNow();
  // v5.35.1 (FW-VALVE-PINCHK-01): nível REAL do pino (a saída do ESP32 também é entrada). Só vale se o
  // autoteste do boot leu "fechado" com o pino fechado; senão a conferência fica desligada.
  in.pinCheckEnabled = g_valvePinReadbackOk.load();
  in.pinReadsOpen = in.pinCheckEnabled && (digitalRead(PIN_VALVE) == VALVE_LEVEL_OPEN);

  valveguard::Limits lim;
  lim.graceMs = VALVE_GUARD_GRACE_MS;
  lim.staleMs = VALVE_GUARD_HEARTBEAT_STALE_MS;
  lim.maxAheadMs = MAX_VALVE_DURATION_S * 1000UL;
  lim.pinTicks = VALVE_GUARD_PIN_MISMATCH_TICKS;

  const valveguard::Action act = valveguard::decide(in, s_valveGuardPinWatch, lim);
  if (act == valveguard::None) return;

  if (act == valveguard::FixPin) {
    // Estado diz FECHADA e o pino está no nível de ABERTA há 2 voltas: reafirma o nível fechado.
    // Não mexe em comando nem em ACK (nenhuma rega estava registrada); a tarefa da válvula só registra.
    valvePinWrite(false);
    g_valvePinFixes++;
    return;
  }

  valvePinWrite(false);
  valveWriteStateAtomic(false, 0);
  g_valveGuardCapDeadlineMs.store(0);
  g_valveLastClosedMs.store(in.nowMs ? in.nowMs : 1);
  g_valveGuardTrips++;
  g_valveGuardTripReason.store(static_cast<uint8_t>(act));  // a taskValveControl envia o ACK
}

void valveGuardInit() {
  if (s_valveGuardTimer != nullptr) return;
  g_valveTaskHeartbeatMs.store(msNow());
  // v5.35.1 (FW-VALVE-PINCHK-01): autoteste da leitura de volta. Aqui o pino acabou de ser gravado no
  // nível FECHADO (valvePinInitSafe); se a leitura não devolver esse nível, a conferência do pino fica
  // desligada neste boot (nunca gera alarme falso nem fecha nada por engano).
  {
    const bool readsClosed = (digitalRead(PIN_VALVE) == VALVE_LEVEL_CLOSED);
    g_valvePinReadbackOk.store(readsClosed);
    if (readsClosed) {
      LOGI("[VALVULA][GUARD] Leitura de volta do pino da valvula ok: conferencia estado x pino ativa.");
    } else {
      LOGW("[VALVULA][GUARD] Leitura de volta do pino nao devolveu o nivel fechado: conferencia estado x pino desligada neste boot.");
    }
  }
  esp_timer_create_args_t args{};
  args.callback = &valveGuardCallback;
  args.arg = nullptr;
  args.dispatch_method = ESP_TIMER_TASK;
  args.name = "valve_guard";
  esp_err_t err = esp_timer_create(&args, &s_valveGuardTimer);
  if (err == ESP_OK) {
    err = esp_timer_start_periodic(s_valveGuardTimer, VALVE_GUARD_PERIOD_MS * 1000ULL);
  }
  if (err == ESP_OK) {
    LOGI("[VALVULA][GUARD] Guarda independente ativa (periodo=%lums, tolerancia=%lums, stall=%lums).",
         static_cast<unsigned long>(VALVE_GUARD_PERIOD_MS),
         static_cast<unsigned long>(VALVE_GUARD_GRACE_MS),
         static_cast<unsigned long>(VALVE_GUARD_HEARTBEAT_STALE_MS));
  } else {
    LOGE("[VALVULA][GUARD] Falha ao criar guarda independente (err=%d)!", static_cast<int>(err));
  }
}
