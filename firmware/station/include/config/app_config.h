#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/config/app_config.h
 * RESPONSÁVEL PELA ALTERAÇÃO: Revisão de Segurança (Fase 3 / Parte B — v5.24.0)
 * REVISÃO: 2026-11-22 UTC
 * PROPÓSITO: Flags de compilação, constantes simbólicas operacionais, tempos de
 *            segurança, limites de sanidade ADC, parâmetros WAL/OTA e chaves NVS.
 * CHANGELOG 2026-12-21 (v5.35.3, FW-AHT-ZERO-01):
 * - Fallback FW_VERSION "5.35.3". AHT_CRC_CHECK (confere o CRC-8 do 7º byte do AHT20; 0 só para um AHT10,
 *   que não manda CRC) e AHT_CRC_REREADS (releituras do mesmo resultado quando o CRC não confere).
 * CHANGELOG 2026-12-19 (v5.35.2, FW-MQTT-STUCK-01 / FW-TLS-FRAG-01):
 * - Fallback FW_VERSION "5.35.2". TLS_MEM_* (reinício controlado rápido quando o handshake TLS do MQTT
 *   falha por falta de memória) e TLS_MEM_RB_MAX_PER_24H, com static_assert das relações.
 * - FW-SD-REMOUNT-FRAG-01: SD_APPEND_RETRY_MAX e pausas (gravação teimosa antes de remontar o cartão),
 *   SD_REMOUNT_FRAG_* e SD_FRAG_RB_MAX_PER_24H (reinício "sd_frag" quando a remontagem fragmenta a RAM).
 * - FW-CRASH-SLOW-01: CRASH_SLOW_ALERT_LEVEL, CRASH_SLOW_MAX_LEVEL, CRASH_SLOW_LEAK_MS e as chaves NVS
 *   K_CRASH_SLOW / K_CRASH_SLOW_V (conta de longo prazo dos reinícios anormais; só avisa, não bloqueia).
 * CHANGELOG 2026-12-17 (v5.35.1, revisão de robustez):
 * - Fallback FW_VERSION "5.35.1". VALVE_GUARD_PIN_MISMATCH_TICKS (FW-VALVE-PINCHK-01) e CRASH_STREAK_CLEAR_MS
 *   3 -> 10 min, com static_assert da relação com o watchdog (FW-CRASH-WINDOW-01).
 * CHANGELOG 2026-12-16 (v5.35.0, FW-WDX-01: supervisor externo ESP32-C3):
 * - Fallback FW_VERSION "5.35.0". WDX_ENABLED (padrão 1: sinal de vida no D4 e leitura do C3 no D13),
 *   K_WDX_N (sys.wdx_n na NVS) e AGROSMART_BENCH_FAULTS (padrão 0; 1 só no build de bancada gravado pela USB
 *   por tools/ota/gravar_build_bancada_c3.ps1: travamentos induzidos pelo monitor serial, nunca no jardim).
 * CHANGELOG 2026-12-16 (v5.34.1, achados do TB-45/TB-46):
 * - Fallback FW_VERSION "5.34.1". MQTT_KEEPALIVE_S 60 -> 30 s (FW-KEEPALIVE-01; TEL_CONFIRM_MS 135 -> 75 s).
 *   Junto: FW-OTA-PRES-01 (presença offline antes do download do OTA), FW-LOG-FLUSH-01, FW-LOG-ENRESET-01
 *   e FW-BUILD-GCC15-01 (formatos que o GCC 15 prova que cabem).
 * CHANGELOG 2026-12-14 (v5.34.0, caixa-preta e logs FW-LOG-*):
 * - Fallback FW_VERSION "5.34.0". LOG_LEVEL com níveis separados (FW-LOG-LVL-01: 0=ERR, 1=+WRN,
 *   2=+INF e marcos (jardim, padrão), 3=+DBG (bancada)). BB_* (FW-BLACKBOX-01): caixa-preta no cartão
 *   (/bb/AAAAMMDD.txt, 7 dias, 1 MB/dia, 8 MB no total). NET_RSSI_SAMPLE_MS (FW-LOG-NET-01).
 * CHANGELOG 2026-12-14 (v5.33.3, FW-OTA-BUDGET-02):
 * - Fallback FW_VERSION "5.33.3". OTA_RESUME_BUDGET_MS 480 s -> 720 s: no TB-42 (13/12, 5 quedas do roteador)
 *   o download levou 445,6 s de 480 s. Com a SendCommand 5.46.1 o link vale 900 s; a estação usa o menor
 *   entre 720 s e a validade do link menos 20 s. 720 + 60 s de folga + reinício limpo < 15 min do site.
 * CHANGELOG 2026-12-13 (v5.33.2, travas do OTA para o jardim):
 * - Fallback FW_VERSION "5.33.2". K_OTA_PREV_VER (FW-OTA-PROB-LOG-01), K_RB_WHY_BOOT (FW-RBWHY-01),
 *   OTA_MIN_ATTEMPT_LEFT_MS e OTA_STREAM_GRACE_MS (FW-OTA-BUDGET-01), OFFLINE_IRRIG_LOST_MARK_MIN_MS
 *   (FW-OFFLINE-SCHED-03).
 * CHANGELOG 2026-12-10 (v5.32.2, SOIL-SAT-01):
 * - Fallback FW_VERSION "5.32.2". SOIL_CONFIRM_REREADS e SOIL_CONFIRM_GAP_MS: releitura de confirmação
 *   do sensor de solo no mesmo pacote antes de marcar falha (a falha real continua imediata).
 *   FW-SD-RAM-01: SD_MAX_OPEN_FILES (3 vagas de arquivo no cartão em vez de 5: ~8 KB de RAM).
 *   FW-RTC-01: RTC_REPROBE_EVERY_MS (relógio ausente na partida é procurado a cada 60 s).
 * CHANGELOG 2026-12-10 (v5.32.1, FW-CORE-01):
 * - Fallback FW_VERSION "5.32.1": volta ao núcleo 2.0.17 (o 3.3.12 ficou sem RAM na bancada).
 * CHANGELOG 2026-12-10 (v5.32.0, FW-CORE-01):
 * - Fallback FW_VERSION "5.32.0" (núcleo Arduino ESP32 3.3.x). MQTT_TLS_MIN_LARGEST_BLOCK_BYTES
 *   (FW-TLS-MEM-01): o handshake MQTT só começa com o mesmo bloco livre que o OTA exige.
 * CHANGELOG 2026-12-08 (v5.31.0):
 * - Fallback FW_VERSION "5.31.0". SENS-01 (barômetro BMP280 da plaquinha AHT20+BMP280):
 *   BMP_WAIT_TIMEOUT_MS. SENS-02 (falha por canal): AHT_HUM_FROZEN_HOLD_MS, AHT_HUM_SAT_HOLD_MS,
 *   AHT_HUM_SAT_PCT, AHT_HUM_MIN_TEMP_SPAN_C, AHT_BMP_DRIFT_MAX_C, AHT_BMP_DRIFT_HOLD_MS.
 *   BAT-01 (bateria de reserva, desligada por padrão): ENABLE_BATTERY_MONITOR,
 *   BATTERY_DIVIDER_RATIO, BATTERY_PRESENT_MIN_V, BATTERY_EMPTY_V, BATTERY_FULL_V, BATTERY_LOW_V,
 *   BATTERY_LOW_HYST_V. FW-LOG-5: NET_DNS_PROBE_GRACE_MS.
 * CHANGELOG 2026-12-08 (v5.30.6):
 * - Fallback FW_VERSION "5.30.6". FW-MEM-3 (OTA em boot limpo): OTA_CLEAN_BOOT_ALWAYS,
 *   OTA_CLEAN_BOOT_MAX, OTA_CLEAN_BOOT_MIN_URL_LEFT_S, OTA_URL_EXPIRY_MARGIN_S.
 *   FW-TEL-2: CONFIG_TELEMETRY_MIN_GAP_MS (no máximo 1 coleta por configuração a cada 15 s).
 * CHANGELOG 2026-12-08 (v5.30.5):
 * - Fallback FW_VERSION "5.30.5". FW-LOG-3: NET_LOG_BURST, NET_LOG_SUMMARY_EVERY_MS,
 *   NET_SUPERVISOR_LOG_FAST_WINDOW_MS, NET_SUPERVISOR_LOG_SLOW_EVERY_MS (log de quedas longas
 *   resumido; a recuperação continua igual). FW-OTA-6 sem constantes novas.
 * CHANGELOG 2026-12-08 (v5.30.4):
 * - Fallback FW_VERSION "5.30.4". FW-BTN-2 (proteção do botão do display): DISP_TAP_MIN_INTERVAL_MS,
 *   DISP_TAP_WINDOW_MAX, DISP_TAP_WINDOW_MS, DISP_TAP_PAUSE_MS, DISP_BURST_QUIET_MS, DISP_BURST_MAX_MS.
 *   Saem DISP_EVT_PENDING_MAX e DISP_EVT_PENDING_MAX_AGE_MS (o registro do display não é mais
 *   descartado: espera a vaga).
 * CHANGELOG 2026-12-07 (v5.30.3):
 * - Fallback FW_VERSION "5.30.3" (FW-ACK-6 e FW-ACK-7, sem constantes novas).
 * CHANGELOG 2026-12-07 (v5.30.2):
 * - Fallback FW_VERSION "5.30.2". FW-SCHEMA-1: TELEMETRY_SCHEMA_VERSION 3 também no
 *   platformio.ini (o -D vence o #ifndef daqui; test_host/config/verificar_flags.py confere).
 * - FW-MEM-4: OTA_WIFI_LIGHT_RECONNECT_MS, OTA_WIFI_FULL_RESTART_MS (rádio reiniciado no
 *   máximo 1 vez por OTA, em vez de a cada tentativa).
 * CHANGELOG 2026-12-07 (v5.30.1) - achados da bancada da 5.30.0:
 * - Fallback FW_VERSION "5.30.1"; TELEMETRY_SCHEMA_VERSION 3 (contadores de erro só quando > 0).
 * - FW-ACK-5: DISP_EVT_PENDING_MAX, DISP_EVT_PENDING_MAX_AGE_MS, DISP_EVT_RETRY_MS.
 * - FW-OTA-5: OTA_DNS_WAIT_MS, OTA_DNS_RETRY_MS (DNS pronto antes de gastar a tentativa).
 * - FW-LOG-2: NET_SUPERVISOR_FIRST_LOG_MS (aviso de "sem MQTT" só depois de 30 s).
 * CHANGELOG 2026-12-07 (v5.30.0):
 * - Fallback FW_VERSION "5.30.0".
 * - SD-5: QUEUE_MAX_BYTES (16 MB) vira o teto SEM medida do cartão; com medida, a fila cresce até
 *   QUEUE_MAX_BYTES_HARD (64 MB) mantendo QUEUE_FREE_RESERVE_BYTES (8 MB) livres.
 * - SD-2/SD-6: HIST_RETENTION_DAYS (180), HIST_MIN_FREE_PCT (20), SD_HK_*, SD_SPACE_REFRESH_MS.
 * - FW-07: AHT_FROZEN_HOLD_MS (6 h com temperatura e umidade idênticas = sensor travado).
 * CHANGELOG 2026-12-07 (v5.29.1):
 * - Fallback FW_VERSION "5.29.1".
 * - FW-02: I2C_HEALTH_*, I2C_RECOVER_* (recuperação do barramento I2C sem reiniciar a placa).
 * - FW-I2C-2: AHT_WAIT_TIMEOUT_MS (leitura do AHT com prazo; a biblioteca esperava para sempre).
 * - FW-I2C-3: OLED_ON_SETTLE_MS (bomba de carga do OLED estabiliza com o barramento reservado).
 * - FW-04: CRASH_LOOP_* e chave NVS K_CRASH_STREAK (3 travamentos seguidos -> modo seguro 30 min).
 * - FW-MEM-3: HEAP_MIN_LOG_STEP_BYTES (log de cada novo mínimo histórico de RAM).
 * CHANGELOG 2026-12-07 (v5.29.0):
 * - Fallback FW_VERSION "5.29.0".
 * - FW-OTA-4: OTA_RESUME_* (download retomável com Range, esperando a rede até o prazo da URL).
 * - FW-SD-10: SD_APPEND_RETRY_DELAY_MS (3a tentativa de gravação antes de remontar o cartão).
 * - FW-MEM-1/FW-06/FW-03: MEM_GUARD_*, NET_MQTT_STUCK_REBOOT_MS, RB_GUARD_MAX_PER_24H,
 *   K_RB_WHY/K_RB_HIST (reinício controlado com motivo salvo e limite de 3 por 24 h).
 * CHANGELOG 2026-12-07 (v5.28.2):
 * - Fallback FW_VERSION "5.28.2".
 * - FW-TEL-1: TEL_CONFIRM_MS / TEL_INFLIGHT_MARKS (confirmação adiada da telemetria: a linha
 *   só sai do cartão depois de a sessão MQTT continuar viva por 2 x keepalive + folga).
 * CHANGELOG 2026-12-06 (v5.28.1):
 * - Fallback FW_VERSION "5.28.1".
 * - OTA: OTA_MIN_FREE_HEAP_BYTES (55 KB medido ANTES de liberar o MQTT) foi substituído por
 *   OTA_MIN_FREE_HEAP_AFTER_RELEASE_BYTES + OTA_MIN_LARGEST_BLOCK_BYTES, medidos DEPOIS de liberar
 *   a sessão TLS do MQTT; se ainda faltar memória, o job vai para a NVS (K_OTA_BOOTJOB) e a placa
 *   reinicia para baixar com a memória limpa (uma vez por comando).
 * - SD: SD_BOOT_MOUNT_ATTEMPTS / SD_BOOT_RETRY_BASE_MS (montagem no boot com novas tentativas),
 *   SD_REINIT_COOLDOWN_EARLY_MS / SD_EARLY_WINDOW_MS (auto-recuperação rápida nos 2 primeiros
 *   minutos), SD_WAL_VERIFY_RING (cópias em RAM das últimas linhas da fila para regravar perdas).
 * CHANGELOG 2026-12-06 (v5.28.0):
 * - Fallback FW_VERSION "5.28.0". Organização do cartão SD: histórico em /historico/AAAA/MM/
 *   (regras em core/sd_layout.h); fila /queue e chaves NVS inalteradas.
 * CHANGELOG 2026-11-24 (v5.27.0):
 * - Fallback FW_VERSION "5.27.0".
 * - BTN_* / DISPLAY_* / VALVE_CMD_SECTION_WAIT_MS: botões físicos e energia do display.
 * CHANGELOG 2026-11-24 (v5.26.0 (Fase 4.0-E)):
 * - Fallback FW_VERSION "5.26.0".
 * - FLOOD_* / VALVE_MIN_OFF_TO_ON_MS: balde anti-rajada de LIGAR (substitui CMD_RATE_*).
 * - ACK_*: outbox v2 (reenvio, adiamento do LIGAR interrompido, abandono, melhor esforço).
 * CHANGELOG 2026-11-23 (v5.25.2 (Fase 3C)):
 * - Fallback FW_VERSION "5.25.2"; device_id obrigatorio; sys.cmd_rejected; presenca sem IP.
 * CHANGELOG 2026-11-23 (v5.25.1 (Fase 3B, ajustes)):
 * - Fallback FW_VERSION "5.25.1".
 * CHANGELOG 2026-11-23 (v5.25.0 (Fase 3B)):
 * - VALVE_ACTIVE_LOW / ENABLE_VALVE_STATUS_LED (válvula no GPIO26, LED no GPIO2).
 * - VALVE_GUARD_* (guarda independente por esp_timer + heartbeat da task).
 * - POWER_SAFE_MODE_* e chave NVS K_BO_STREAK ("bo_streak").
 * - OTA_OBSERVATION_* substitui OTA_LOCAL_HEALTH_APPROVE_MS (aprovação em 15s).
 * CHANGELOG 2026-11-22 (v5.24.0):
 * - Atualiza fallback FW_VERSION para "5.24.0".
 * - Adiciona OTA_SELF_TEST_ABSOLUTE_DEADLINE_MS = 600000UL (10 min com ou sem Wi-Fi).
 * - Adiciona chaves NVS K_OTA_RBWHY ("ota_rbwhy") e K_OTA_BADVER ("ota_badver").
 * CHANGELOG 2026-11-21 (v5.23.2):
 * - Separa o supervisor de conectividade em 3 camadas:
 *   * VALVE_OFFLINE_FAILSAFE_MS    = 180s (fecha válvula aberta sem reiniciar placa)
 *   * NET_WIFI_SOFT_RESET_EVERY_MS = 300s (reciclagem suave do rádio Wi-Fi/TLS)
 *   * NET_SUPERVISOR_MAX_OFFLINE_MS = 6h  (reboot de último recurso, eliminando
 *                                          ciclos de 480 reboots/dia offline)
 * - Atualiza fallback FW_VERSION para "5.23.2".
 * ===================================================================================
 */
#include <stdint.h>
#include <stddef.h>

// ===================================================================================
// BUILD FLAGS / DEFAULTS
// ===================================================================================
#ifndef FW_VERSION
  #define FW_VERSION "5.35.3"
#endif

// Polaridade do driver da válvula (v5.25.0 (Fase 3B)).
// 1 = módulo relé "low level trigger" (IN em LOW energiza a bobina) — padrão.
// 0 = driver ativo em HIGH (ex.: MOSFET/transistor NPN direto).
#ifndef VALVE_ACTIVE_LOW
  #define VALVE_ACTIVE_LOW 1
#endif

// LED de status no GPIO2 (LED azul da DevKit): aceso = válvula ABERTA.
#ifndef ENABLE_VALVE_STATUS_LED
  #define ENABLE_VALVE_STATUS_LED 1
#endif

#ifndef DEFAULT_TELEMETRY_INTERVAL_MS
  #define DEFAULT_TELEMETRY_INTERVAL_MS 30000UL
#endif

#ifndef ENABLE_OLED
  #define ENABLE_OLED 1
#endif

// v5.34.0 (FW-LOG-LVL-01): 0=ERR | 1=+WRN | 2=+INF e marcos (jardim) | 3=+DBG (bancada).
// A caixa-preta grava ERR, WRN e marcos sempre, qualquer que seja o nível.
#ifndef LOG_LEVEL
  #define LOG_LEVEL 2
#endif

#ifndef NVS_FORCE_CONFIG_DEFAULTS
  #define NVS_FORCE_CONFIG_DEFAULTS 0
#endif

// v5.31.0 (BAT-01): bateria de reserva. 0 = não lê (sys.battery_present=false, como sempre foi).
// Para ligar: -D ENABLE_BATTERY_MONITOR=1 no platformio.ini e conferir as constantes da bateria
// mais abaixo (razão do divisor e tensões da química usada). Pino: PIN_BATTERY (board_pins.h).
#ifndef ENABLE_BATTERY_MONITOR
  #define ENABLE_BATTERY_MONITOR 0
#endif

// v5.33.0 (FW-WIFI-PS-01): 0 = economia de energia do Wi-Fi desligada (estação na tomada, sinal fraco
// no jardim: o rádio não perde os avisos do roteador e o LIGAR chega sem o atraso do cochilo).
// 1 = como era até a 5.32.2 (padrão do núcleo, WIFI_PS_MIN_MODEM). Rever com a bateria (FW-PWR-MAINS-01).
#ifndef WIFI_POWER_SAVE
  #define WIFI_POWER_SAVE 0
#endif

// v5.33.0 (TB-32/TB-33): SÓ para build de teste da bancada. > 0 = a placa trava de propósito (pânico)
// depois de N segundos ligada, para provar o período de experiência e o modo de sobrevivência.
// Nunca usar num firmware do jardim (o boot avisa em vermelho quando está ligado).
#ifndef FIELD_TEST_CRASH_AFTER_S
  #define FIELD_TEST_CRASH_AFTER_S 0
#endif

// v5.35.0 (FW-WDX-01): supervisor externo ESP32-C3. 1 = a estação troca o D4 a cada 10 s (só com as 5 tarefas
// vivas) e informa o C3 em sys.wdx. 0 = D4 parado em 0 V (o C3 nunca arma) e sys.wdx = "off": é o jeito de
// desligar o supervisor por software (OTA). O jeito físico é abrir a ponte J1 (docs/hardware/supervisor-externo-c3.md).
#ifndef WDX_ENABLED
  #define WDX_ENABLED 1
#endif

// v5.35.0 (FW-WDX-01, testes do C3): SÓ no build de bancada (tools/ota/gravar_build_bancada_c3.ps1 liga a flag e a
// versão 5.34.90 no PC do titular, grava pela USB e desfaz; nunca no platformio.ini). 1 = comandos "c3 ..." no
// monitor serial que simulam travamentos (mudo, tarefa presa, os dois núcleos parados, aviso de sono). Nenhum
// comando pela internet. O binário leva a marca AGROSMART_BUILD_DE_BANCADA_NAO_PUBLICAR e o
// tools/ota/release.ps1 recusa assinar um binário com ela.
#ifndef AGROSMART_BENCH_FAULTS
  #define AGROSMART_BENCH_FAULTS 0
#endif

#ifndef TELEMETRY_SCHEMA_VERSION
  #define TELEMETRY_SCHEMA_VERSION 3  // v5.30.1: 3 = contadores de erro omitidos quando zero (ausente = 0)
#endif

#ifndef AGROSMART_TOPIC_PREFIX
  #define AGROSMART_TOPIC_PREFIX "agrosmart/v5"
#endif

// Allowlist estrita dos endpoints HTTPS oficiais do bucket privado S3 OTA
#ifndef OTA_ALLOWED_URL_PREFIX_REGIONAL
  #define OTA_ALLOWED_URL_PREFIX_REGIONAL "https://agrosmart-v5-ota-firmware-000000000000.s3.us-east-2.amazonaws.com/firmware/"
#endif

#ifndef OTA_ALLOWED_URL_PREFIX_GLOBAL
  #define OTA_ALLOWED_URL_PREFIX_GLOBAL "https://agrosmart-v5-ota-firmware-000000000000.s3.amazonaws.com/firmware/"
#endif

// ===================================================================================
// CONSTANTES DE TEMPO, FUSO E SANIDADE DE RELÓGIO
// ===================================================================================
static constexpr long     BRT_OFFSET_SEC          = -10800L;      // UTC-3 (Brasília)
static constexpr uint32_t EPOCH_2020_01_01        = 1577836800UL; // 2020-01-01 00:00:00 UTC
static constexpr uint32_t EPOCH_MAX_SANE          = 2145916800UL; // 2038-01-01 00:00:00 UTC
static constexpr uint32_t FALLBACK_EPOCH_BASE     = 1700000000UL;

// ===================================================================================
// FAIL-SAFE, AMOSTRAGEM RÁPIDA DE CHUVA E SEGURANÇA FÍSICA DA VÁLVULA
// ===================================================================================
static constexpr uint32_t MAX_VALVE_DURATION_S          = 900UL;  // 15 min máximo absoluto por comando e contínuo
static constexpr uint32_t VALVE_DEBUG_EVERY_MS          = 5000UL;
static constexpr uint32_t VALVE_RAIN_SAMPLE_EVERY_MS    = 200UL;  // Amostra chuva a cada 200ms quando a válvula está aberta
static constexpr uint8_t  VALVE_RAIN_DEBOUNCE_SAMPLES   = 3;      // 3 leituras consecutivas (600ms) confirmam chuva real
static constexpr uint32_t POST_VALVE_TELEMETRY_DELAY_MS = 2000UL; // Aguarda 2s após acionar válvula para ler sensores/SD sem atrasar o ACK
// v5.30.6 (FW-TEL-2): mudanças de configuração (display, botões, intervalo) pedem no máximo 1 coleta a
// cada 15 s; as do meio viram uma coleta adiada. Em 08/12, 14 trocas do display = 14 coletas em 90 s.
static constexpr uint32_t CONFIG_TELEMETRY_MIN_GAP_MS   = 15000UL;

// Guarda independente da válvula (esp_timer) — não depende da taskValveControl nem do WDT de 120s
static constexpr uint32_t VALVE_GUARD_PERIOD_MS          = 500UL;  // Verificação a cada 500ms
static constexpr uint32_t VALVE_GUARD_GRACE_MS           = 5000UL; // Tolerância além do prazo antes de a guarda agir
static constexpr uint32_t VALVE_GUARD_HEARTBEAT_STALE_MS = 3000UL; // Task da válvula sem heartbeat por 3s = travada
static constexpr uint8_t  VALVE_GUARD_TRIP_DEADLINE      = 1;
static constexpr uint8_t  VALVE_GUARD_TRIP_STALL         = 2;
// v5.35.1 (FW-VALVE-PINCHK-01): voltas seguidas da guarda (500 ms cada) com o estado FECHADO e o pino lido
// no nível ABERTO antes de a guarda reafirmar o nível fechado. 2 voltas = nunca age numa troca em andamento.
static constexpr uint8_t  VALVE_GUARD_PIN_MISMATCH_TICKS = 2;

// Modo seguro de energia (brownout em série costuma indicar fonte fraca ou queda ao energizar o relé)
static constexpr uint8_t  POWER_SAFE_MODE_BROWNOUT_THRESHOLD = 3;                 // 3 brownouts seguidos ativam o modo seguro
static constexpr uint32_t POWER_SAFE_MODE_DURATION_MS        = 30UL * 60UL * 1000UL; // ON bloqueado por 30 min
static constexpr uint32_t POWER_BROWNOUT_STREAK_CLEAR_MS     = 60UL * 60UL * 1000UL; // 60 min estável zera a série
// v5.29.1 (FW-04): travamento (panic) ou watchdog 3 vezes seguidas, cada boot com menos de
// 3 min de uso -> modo seguro por 30 min: LIGAR recusado (remoto e botão), válvula fechada;
// Wi-Fi, MQTT, telemetria e OTA continuam (diagnóstico e correção remota).
static constexpr uint8_t  CRASH_LOOP_THRESHOLD        = 3;
// v5.35.1 (FW-CRASH-WINDOW-01): 3 min -> 10 min. O watchdog das tarefas leva 120 s para reiniciar uma
// tarefa travada; com 3 min, qualquer travamento que começasse depois de 1 min de uso só reiniciava a
// placa DEPOIS de a série ser zerada, e um laço de reinícios assim nunca ligava o modo seguro
// (nem o modo de sobrevivência sem cartão). A relação com o watchdog é conferida no fim do arquivo.
static constexpr uint32_t CRASH_STREAK_CLEAR_MS       = 10UL * 60UL * 1000UL;  // 10 min de uso zera a série
static constexpr uint32_t CRASH_SAFE_MODE_DURATION_MS = 30UL * 60UL * 1000UL;  // 30 min
// v5.35.2 (FW-CRASH-SLOW-01): travamento "lento" (regra em core/health_rules.h, crashslow). Cada reinício
// anormal soma 1 ao nível guardado na NVS; cada 12 h de uso seguido sem travar tira 1. Com nível 5 ou mais a
// telemetria leva health=alert e sys.crash_slow. Só avisa: NÃO bloqueia LIGAR (a estação que trava de vez em
// quando ainda rega entre um travamento e outro; quem bloqueia é a série rápida acima).
static constexpr uint8_t  CRASH_SLOW_ALERT_LEVEL = 5;
static constexpr uint8_t  CRASH_SLOW_MAX_LEVEL   = 8;                           // teto: o alerta some em até 48 h estáveis
static constexpr uint32_t CRASH_SLOW_LEAK_MS     = 12UL * 60UL * 60UL * 1000UL;  // 12 h de uso sem travar tira 1

// ===================================================================================
// RATE LIMITING E CACHE DE IDEMPOTÊNCIA DE COMANDOS MQTT
// ===================================================================================
static constexpr size_t   RECENT_CMD_CACHE_SIZE   = 12;      // Cache circular de idempotência em RAM

// v5.26.0 (Fase 4.0-E): anti-rajada de LIGAR. DESLIGAR nunca é limitado.
static constexpr uint32_t FLOOD_ON_BURST          = 6;        // até 6 LIGAR seguidos...
static constexpr uint32_t FLOOD_ON_REFILL_MS      = 30000UL;  // ...depois 1 a cada 30 s
static constexpr uint32_t VALVE_MIN_OFF_TO_ON_MS  = 2000UL;   // 2 s entre fechar e religar (relé/golpe de aríete)

// v5.26.0 (Fase 4.0-E): outbox de ACK durável v2.
static constexpr uint32_t ACK_RETRY_BASE_MS       = 10000UL;  // reenvio de terminal sem recibo: 10 s...
static constexpr uint32_t ACK_RETRY_JITTER_MS     = 3000UL;   // ...+ até 3 s aleatórios
static constexpr uint32_t ACK_SIBLING_DEFER_MS    = 800UL;    // LIGAR interrompido sai 0,8 s depois do DESLIGAR
static constexpr uint16_t ACK_ABANDON_AFTER_SENDS = 720;      // ~2 h publicando sem recibo -> libera a vaga
static constexpr unsigned ACK_BESTEFFORT_SLOTS    = 4;        // ACK sem vaga durável (RAM)
static constexpr uint8_t  ACK_BESTEFFORT_ATTEMPTS = 3;
static constexpr uint32_t ACK_HEALTH_TICK_MS      = 60000UL;  // autocura do outbox + estatística da NVS

// ===================================================================================
// SUPERVISOR AUTÔNOMO DE CONECTIVIDADE (3 CAMADAS PARA AUTONOMIA DE CAMPO)
// ===================================================================================
static constexpr uint32_t WIFI_ASSOC_GRACE_MS           = 10000UL;               // Aguarda 10s para WPA2 + DHCP antes de reiniciar WiFi.begin()
static constexpr uint32_t VALVE_OFFLINE_FAILSAFE_MS     = 180000UL;              // 3 min sem MQTT fecha válvula aberta (sem reiniciar MCU)
static constexpr uint32_t NET_WIFI_SOFT_RESET_EVERY_MS  = 300000UL;              // 5 min sem MQTT recicla apenas o rádio Wi-Fi/TLS (sem reboot)
static constexpr uint32_t NET_SUPERVISOR_MAX_OFFLINE_MS = 6UL * 3600UL * 1000UL; // 6h sem MQTT força reboot limpo como último recurso
static constexpr uint32_t NET_SUPERVISOR_FIRST_LOG_MS   = 30000UL;               // v5.30.1 (FW-LOG-2): nada de "sem MQTT há 0s" no boot
static constexpr uint32_t NET_SUPERVISOR_LOG_EVERY_MS   = 30000UL;               // Loga diagnóstico do supervisor a cada 30s quando desconectado
// v5.30.5 (FW-LOG-3): quedas longas. 30 s nos 2 primeiros minutos, depois 5 min; os 3 primeiros
// reinícios do rádio/esperas de DNS de uma queda saem um a um, depois 1 resumo a cada 5 min.
static constexpr uint32_t NET_SUPERVISOR_LOG_FAST_WINDOW_MS = 120000UL;
static constexpr uint32_t NET_SUPERVISOR_LOG_SLOW_EVERY_MS  = 300000UL;
static constexpr uint32_t NET_LOG_BURST                     = 3;
static constexpr uint32_t NET_LOG_SUMMARY_EVERY_MS          = 300000UL;
// v5.34.0 (FW-LOG-NET-01): RSSI guardado a cada 10 s com o Wi-Fi conectado (vai na linha da queda)
static constexpr uint32_t NET_RSSI_SAMPLE_MS                = 10000UL;
static constexpr uint32_t PRESENCE_HEARTBEAT_EVERY_MS   = 300000UL;              // Reenvia presença online a cada 5 min (cura perda de Birth)
static constexpr uint8_t  PRESENCE_QOS                  = 1;
static constexpr bool     PRESENCE_RETAIN               = true;
// v5.33.0 (CMD-OFF-LOST-01): false = sessão MQTT persistente (o broker reentrega o DESLIGAR perdido na queda).
static constexpr bool     MQTT_CLEAN_SESSION            = false;

// ===================================================================================
// LIMITES DE SANIDADE DOS SENSORES ANALÓGICOS (ADC 12-bit: 0..4095) E CONFIGURAÇÃO
// ===================================================================================
static constexpr uint32_t MIN_TELEMETRY_INTERVAL_MS = 10000UL;
static constexpr uint32_t MAX_TELEMETRY_INTERVAL_MS = 3600000UL;
static constexpr int      SOIL_RAW_MIN_VALID        = 100;
static constexpr int      SOIL_RAW_MAX_VALID        = 4080;
static constexpr int      SOIL_CALIB_MIN_DELTA      = 100;     // Margem mínima entre seco e molhado
// SOIL-DIAG-01: leitura fora da faixa só vira falha se as releituras confirmarem (no mesmo pacote).
static constexpr int      SOIL_CONFIRM_REREADS      = 3;
static constexpr uint32_t SOIL_CONFIRM_GAP_MS       = 50UL;
static constexpr int      ADC_MAX_12BIT             = 4095;
static constexpr int      RAIN_RAW_WET_LIMIT        = 1500;
static constexpr int      RAIN_THRESHOLD_PCT        = 50;
static constexpr float    ADC_VREF_VOLTS            = 3.3f;
static constexpr float    UV_SENSOR_GAIN            = 0.1f;
static constexpr float    UV_MIN_NOISE_FLOOR        = 0.2f;

// ===================================================================================
// BARRAMENTO I2C, DISPLAY OLED E SINCRONISMO NTP
// ===================================================================================
static constexpr uint32_t OLED_SWITCH_MS      = 2000UL;
static constexpr uint32_t I2C_MUTEX_WAIT_MS   = 200UL;
// v5.29.1 (FW-02): saúde do barramento. Sondagem = só o endereço de cada aparelho do boot.
// v5.32.2 (FW-RTC-01): relógio DS3231 que não respondeu na partida é procurado de novo.
static constexpr uint32_t RTC_REPROBE_EVERY_MS      = 60000UL;
static constexpr uint32_t I2C_HEALTH_CHECK_EVERY_MS = 2000UL;    // no máximo 1 sondagem a cada 2 s
static constexpr uint16_t I2C_RECOVER_AFTER_FAILS   = 5;         // 5 sondagens seguidas sem resposta...
static constexpr uint32_t I2C_RECOVER_STUCK_MS      = 30000UL;   // ...ou falhando há 30 s
static constexpr uint32_t I2C_RECOVER_MIN_GAP_MS    = 60000UL;   // se não resolveu: 1 min, 2, 4...
static constexpr uint32_t I2C_RECOVER_MAX_GAP_MS    = 600000UL;  // ...até 10 min entre tentativas
// v5.29.1 (FW-I2C-2): o AHT mede em ~80 ms; prazo para "ocupado" sair (antes: sem prazo).
static constexpr uint32_t AHT_WAIT_TIMEOUT_MS       = 250UL;
// v5.35.3 (FW-AHT-ZERO-01): o AHT20 manda um 7º byte com CRC-8 da medida (core/aht_frame.h). Sem conferir,
// um bit trocado no fio virava 149,8 °C no gráfico. 0 = não confere (só para um AHT10, que não tem CRC).
#ifndef AHT_CRC_CHECK
#define AHT_CRC_CHECK 1
#endif
// Releituras do MESMO resultado (sem medir de novo, ~1 ms cada) quando o CRC não confere: ruído passageiro no fio.
static constexpr uint8_t  AHT_CRC_REREADS           = 1;
// v5.30.0 (FW-07): temperatura E umidade idênticas por 6 h = sensor de ar provavelmente travado
static constexpr uint32_t AHT_FROZEN_HOLD_MS        = 6UL * 3600UL * 1000UL;
// v5.31.0 (SENS-02): falha por canal (core/health_rules.h, sensorwatch::updateHum/updateDrift)
static constexpr uint32_t AHT_HUM_FROZEN_HOLD_MS    = 6UL * 3600UL * 1000UL;   // umidade parada 6 h...
static constexpr float    AHT_HUM_MIN_TEMP_SPAN_C   = 1.0f;                     // ...com a temperatura variando >= 1 °C
static constexpr float    AHT_HUM_SAT_PCT           = 99.5f;                    // umidade de saturação (neblina/orvalho)
static constexpr uint32_t AHT_HUM_SAT_HOLD_MS       = 24UL * 3600UL * 1000UL;  // saturada só acusa depois de 24 h
static constexpr float    AHT_BMP_DRIFT_MAX_C       = 3.0f;                     // AHT20 x BMP280 (mesma plaquinha)
static constexpr uint32_t AHT_BMP_DRIFT_HOLD_MS     = 30UL * 60UL * 1000UL;
static constexpr uint32_t BMP_WAIT_TIMEOUT_MS       = 60UL;   // medida forçada x1 leva ~6,4 ms (folha de dados)

// v5.31.0 (BAT-01): bateria de reserva (só com ENABLE_BATTERY_MONITOR=1). Padrão: Li-ion 1S
// (3,0..4,2 V) com divisor 100 k / 100 k. Chumbo-ácido 12 V, por exemplo: razão ~5,7 (47 k / 10 k),
// vazia 11,8 V, cheia 12,7 V. O pino NUNCA pode passar de ~3,1 V (atenuação de 11 dB do ADC).
#ifndef BATTERY_DIVIDER_RATIO
  #define BATTERY_DIVIDER_RATIO 2.0f
#endif
#ifndef BATTERY_PRESENT_MIN_V
  #define BATTERY_PRESENT_MIN_V 2.5f
#endif
#ifndef BATTERY_EMPTY_V
  #define BATTERY_EMPTY_V 3.30f
#endif
#ifndef BATTERY_FULL_V
  #define BATTERY_FULL_V 4.20f
#endif
#ifndef BATTERY_LOW_V
  #define BATTERY_LOW_V 3.50f
#endif
static constexpr float BATTERY_LOW_HYST_V = 0.10f;
static constexpr float BATTERY_SMOOTH_ALPHA = 0.3f;
// v5.29.1 (FW-I2C-3): o datasheet do SSD1306 pede 100 ms depois de ligar o painel (bomba de
// carga). Visto em 06/12: Error 263 (timeout) 6x ao ligar o display pelo botão.
static constexpr uint32_t OLED_ON_SETTLE_MS         = 100UL;

// v5.27.0: botões físicos (GPIO27 display, GPIO25 irrigação; ligam ao GND, pull-up interno)
static constexpr uint32_t BTN_POLL_MS                  = 20UL;      // ciclo da task dos botões
static constexpr uint32_t BTN_DEBOUNCE_MS              = 30UL;      // anti-repique
static constexpr uint32_t BTN_IRRIG_HOLD_MS            = 1000UL;    // segurar 1 s para LIGAR
static constexpr uint32_t BTN_STUCK_MS                 = 10000UL;   // >10 s apertado = travado
static constexpr uint32_t BTN_REARM_MS                 = 1000UL;    // travado volta após 1 s solto
static constexpr uint32_t BTN_IRRIG_DEFAULT_MIN        = 5UL;       // duração padrão (1..15 min)
static constexpr uint32_t DISPLAY_TAP_ON_MS            = 5UL * 60UL * 1000UL;  // toque acende 5 min
// v5.33.0 (FW-OFFLINE-SCHED-01): rega de emergência sem internet (escolha do titular, 12/12).
// Duração = a do botão (`btn_irrig_min`). Regras completas em core/offline_irrigation.h.
#ifndef OFFLINE_IRRIG_OFFLINE_S
  #define OFFLINE_IRRIG_OFFLINE_S (24UL * 3600UL)            // 24 h sem a nuvem (build de teste pode encurtar)
#endif
static constexpr uint32_t OFFLINE_IRRIG_SPACING_S      = 24UL * 3600UL;          // no máximo 1 por dia
static constexpr uint32_t OFFLINE_IRRIG_BOOT_MIN_MS    = 5UL * 60UL * 1000UL;    // sem MQTT há >= 5 min neste boot
static constexpr uint32_t OFFLINE_IRRIG_BOOT_MAX_MS    = 5UL * 3600UL * 1000UL;  // ... e <= 5 h (antes do reinício das 6 h)
static constexpr int      OFFLINE_IRRIG_SOIL_MAX_PCT   = 35;                     // rega só abaixo desta umidade
static constexpr uint32_t OFFLINE_IRRIG_SOIL_MAX_AGE_S = 600UL;                  // leitura do solo com no máximo 10 min
static constexpr uint32_t OFFLINE_IRRIG_TICK_MS        = 60000UL;                // confere a cada 1 min
static constexpr uint32_t OFFLINE_IRRIG_RETRY_MS       = 30UL * 60UL * 1000UL;   // recusada pelas travas: tenta de novo em 30 min
static constexpr uint32_t OFFLINE_IRRIG_CLOUD_MARK_MS  = 3600UL * 1000UL;        // grava "falei com a nuvem" a cada 1 h
static constexpr uint32_t OFFLINE_IRRIG_LOST_MARK_MIN_MS = 10UL * 60UL * 1000UL; // v5.33.2 (FW-OFFLINE-SCHED-03): marca também na queda, no máx. 1 a cada 10 min
static constexpr uint32_t DISPLAY_BOOT_SHOW_MS         = 60UL * 1000UL;        // boot aceso 60 s
static constexpr uint32_t VALVE_CMD_SECTION_WAIT_MS    = 500UL;     // seção crítica LIGAR/DESLIGAR
static constexpr uint32_t DISP_EVT_RETRY_MS            = 250UL;     // nova tentativa de gravar o registro do display
static constexpr unsigned LOCAL_DISPLAY_EVENT_MIN_FREE = 4;         // registro do display só com folga no outbox (espera a vaga)
// v5.30.4 (FW-BTN-2): proteção do botão do display (core/display_tap_policy.h)
static constexpr uint32_t DISP_TAP_MIN_INTERVAL_MS     = 400UL;     // troca aceita no máximo a cada 0,4 s
static constexpr unsigned DISP_TAP_WINDOW_MAX          = 10;        // mais de 10 trocas ...
static constexpr uint32_t DISP_TAP_WINDOW_MS           = 60000UL;   // ... em 60 s ...
static constexpr uint32_t DISP_TAP_PAUSE_MS            = 30000UL;   // ... = botão em pausa por 30 s
static constexpr uint32_t DISP_BURST_QUIET_MS          = 3000UL;    // 1 registro na nuvem 3 s depois do último aperto
static constexpr uint32_t DISP_BURST_MAX_MS            = 30000UL;   // ... ou 30 s depois do primeiro
static constexpr const char* NTP_SERVER       = "pool.ntp.org";
// v5.33.0 (FW-NTP-02): servidores de reserva (sem hora válida o LIGAR remoto é recusado)
static constexpr const char* NTP_SERVER_2     = "time.google.com";
static constexpr const char* NTP_SERVER_3     = "a.st1.ntp.br";
static constexpr uint32_t NTP_RESYNC_EVERY_MS = 6UL * 3600UL * 1000UL; // Ressincroniza RTC via NTP a cada 6 horas

// ===================================================================================
// FILA WRITE-AHEAD LOG (WAL) SEGMENTADA NO MICROSD E WEAR-LEVELING NVS
// ===================================================================================
static constexpr const char* PENDING_FILENAME          = "/pending_telemetry.ndjson";
static constexpr const char* PENDING_TMP_FILENAME      = "/pending_telemetry.tmp";
static constexpr const char* PENDING_BAK_FILENAME      = "/pending_telemetry.bak";
static constexpr const char* QUEUE_DIR                 = "/queue";
static constexpr uint32_t QUEUE_SEGMENT_MAX_BYTES      = 256UL * 1024UL;         // 256 KB por segmento
static constexpr uint32_t QUEUE_MAX_BYTES              = 16UL * 1024UL * 1024UL; // teto SEM medida do cartão (v5.30.0)
// v5.30.0 (SD-5): com o espaço medido, a fila cresce até 64 MB (~16 dias sem internet a 1,36 KB/30 s)
// deixando sempre 8 MB livres. Antes: 16 MB fixos = ~4 dias, depois disso as leituras novas se perdiam.
static constexpr uint64_t QUEUE_MAX_BYTES_HARD         = 64ULL * 1024ULL * 1024ULL;
static constexpr uint64_t QUEUE_FREE_RESERVE_BYTES     = 8ULL * 1024ULL * 1024ULL;
// v5.30.0 (SD-2/SD-6): histórico CSV (/historico) com prazo e espaço do cartão na telemetria
static constexpr uint32_t HIST_RETENTION_DAYS          = 180;
static constexpr uint32_t HIST_MIN_FREE_PCT            = 20;
static constexpr uint32_t SD_HK_FIRST_DELAY_MS         = 120000UL;   // 1ª limpeza 2 min depois do boot
static constexpr uint32_t SD_HK_PERIOD_MS              = 21600000UL; // depois, a cada 6 h
static constexpr uint32_t SD_HK_CONTINUE_MS            = 15000UL;    // rodada incompleta: continua em 15 s
static constexpr uint32_t SD_HK_BUSY_RETRY_MS          = 60000UL;    // válvula aberta/OTA/sem hora: 1 min
static constexpr uint32_t SD_HK_MAX_DELETES_PER_PASS   = 40;         // dias apagados por rodada (no máximo)
static constexpr uint32_t SD_SPACE_REFRESH_MS          = 600000UL;   // mede o espaço a cada 10 min
// v5.34.0 (FW-BLACKBOX-01): caixa-preta no cartão (só avisos, erros e marcos; um arquivo por dia UTC).
// O normal esperado é 10-60 KB/dia; os tetos só existem para um dia muito ruim não encher o cartão.
static constexpr uint32_t BB_KEEP_DAYS                 = 7;          // apaga os dias mais velhos que isso
static constexpr uint32_t BB_DAY_CAP_BYTES             = 1048576UL;  // 1 MB por dia (passou: para e conta bb_cap)
static constexpr uint64_t BB_TOTAL_CAP_BYTES           = 8ULL * 1024ULL * 1024ULL;  // 8 MB na pasta /bb
static constexpr uint32_t BB_NODATE_CAP_BYTES          = 65536UL;    // /bb/sem_hora.txt (linhas sem hora)
static constexpr uint32_t BB_FLUSH_EVERY_MS            = 5000UL;     // grava em lote a cada 5 s...
static constexpr uint32_t BB_FLUSH_MAX_BYTES_PER_TICK  = 1536UL;     // ...no máximo isto por volta do laço
static constexpr uint32_t BB_HK_EVERY_MS               = 21600000UL; // limpeza da pasta a cada 6 h (e na troca de dia)
static constexpr uint32_t BB_MIN_FREE_HEAP             = 16384UL;    // RAM baixa: não grava (FW-SD-RAM-02)
static constexpr uint32_t BB_WRITE_FAIL_BACKOFF_MS     = 60000UL;    // gravação falhou: espera 1 min
static constexpr size_t   PENDING_LINE_MAX             = 1500;
static constexpr uint32_t SD_REINIT_COOLDOWN_MS        = 30000UL;
// v5.28.1: o cartão falhava SEMPRE na 1a montagem do boot (f_mount (3)) e só voltava 30 s depois.
static constexpr uint32_t SD_BOOT_MOUNT_ATTEMPTS       = 4;       // tentativas no boot (cada uma: 4 MHz e 1 MHz)
static constexpr uint32_t SD_BOOT_RETRY_BASE_MS        = 250UL;   // espera 250, 500, 1000 ms entre elas
static constexpr uint32_t SD_REINIT_COOLDOWN_EARLY_MS  = 5000UL;  // auto-recuperação a cada 5 s logo após o boot
static constexpr uint32_t SD_EARLY_WINDOW_MS           = 120000UL;// ...durante os 2 primeiros minutos
static constexpr uint32_t SD_WAL_VERIFY_RING           = 3;       // últimas linhas da fila mantidas em RAM
// v5.29.0 (FW-SD-10): a remontagem do cartão custa RAM (07/12: mínimo histórico caiu de 26,7 KB
// para 15,4 KB numa remontagem com o MQTT ativo). Antes de remontar, uma 3a tentativa depois de
// uma pausa curta (a queda de tensão que perde a gravação dura milissegundos).
static constexpr uint32_t SD_APPEND_RETRY_DELAY_MS     = 60UL;
// v5.35.2 (FW-SD-REMOUNT-FRAG-01): mais 2 regravações, com pausas maiores, antes de remontar o cartão. A
// remontagem não cura a falha (a gravação seguinte falha de novo e passa na 2ª ou 3ª) e custa ~18 KB de
// memória contígua. Pior caso: ~1,1 s a mais na tarefa de rede, só quando o cartão está falhando.
static constexpr uint32_t SD_APPEND_RETRY_MAX          = 4UL;     // regravações além da gravação original (era 2)
static constexpr uint32_t SD_APPEND_RETRY_DELAY2_MS    = 250UL;
static constexpr uint32_t SD_APPEND_RETRY_DELAY3_MS    = 750UL;
// Remontagem que derrubou o maior bloco livre: reinício controlado "sd_frag" (válvula fechada, sem OTA) na
// hora, em vez de esperar a próxima queda do Wi-Fi mostrar o problema. Só se nenhum outro reinício
// controlado aconteceu em 24 h (1 das 3 vagas). Números da caixa-preta: saudável com MQTT 30.708 a 38.900 B;
// depois da remontagem 18.420 a 20.468 B; sem MQTT o handshake falhou com 32.756 B e passou com 45.044 B.
static constexpr uint32_t SD_REMOUNT_FRAG_MIN_DROP      = 8192UL;
static constexpr uint32_t SD_REMOUNT_FRAG_FLOOR_ONLINE  = 32768UL;
static constexpr uint32_t SD_REMOUNT_FRAG_FLOOR_OFFLINE = 49152UL;
static constexpr uint32_t SD_FRAG_RETRY_MS              = 900000UL;  // pedido recusado: tenta de novo em 15 min
static constexpr uint32_t SD_SPI_FREQ_PRIMARY          = 4000000UL;
static constexpr uint32_t SD_SPI_FREQ_FALLBACK         = 1000000UL;
// v5.32.2 (FW-SD-RAM-01): arquivos abertos ao mesmo tempo no cartão. O padrão do núcleo é 5, e cada
// vaga reserva ~4,1 KB de RAM na montagem (buffer de setor de 4.096 B), usada ou não. A estação abre
// 1 arquivo por vez, sempre com o sdMutex (pasta não ocupa vaga); 3 deixa 2 de folga e devolve
// ~8 KB. O teste do cartão no PC (sd_wal) roda com este limite e confere o pico.
static constexpr uint8_t  SD_MAX_OPEN_FILES            = 3;
static constexpr uint32_t RECONCILE_EVERY_APPENDS      = 50UL;
static constexpr uint32_t PENDING_FLUSH_EVERY_MS_DEFAULT  = 15000UL;
static constexpr uint32_t PENDING_FLUSH_MAX_ITEMS_DEFAULT = 30UL;
static constexpr uint32_t PENDING_FLUSH_MAX_MS_DEFAULT    = 8000UL;
// v5.28.2 (FW-TEL-1): QoS 0 não confirma entrega. Uma linha enviada só sai do cartão depois que
// a MESMA sessão MQTT continua viva por esse tempo (o PubSubClient derruba uma conexão morta em no
// máximo 2 x keepalive por falta de PINGRESP). Queda antes disso = reenvio.
// v5.34.1 (FW-KEEPALIVE-01): keepalive 60 -> 30 s. Com o roteador caindo a estação não se despede e
// a AWS só marca offline (LWT) depois de 1,5 x keepalive: 90 s -> 45 s (o titular mediu ~80 s até o
// site bloquear o LIGAR em 16/12). 30 s é o mínimo da AWS e o PINGREQ/PINGRESP a cada 30 s ou mais
// não é cobrado (IoT Core, pricing "additional details"); abaixo disso passa a contar. NÃO baixar.
// TEL_CONFIRM_MS acompanha: 2 x 30 + 15 = 75 s (a fila de RAM de 12 leituras cobre 6 min).
static constexpr uint32_t MQTT_KEEPALIVE_S             = 30UL;
static constexpr uint32_t TEL_CONFIRM_MS               = (2UL * MQTT_KEEPALIVE_S + 15UL) * 1000UL;  // 75 s
static constexpr uint32_t TEL_INFLIGHT_MARKS           = 16UL;    // rodadas de envio aguardando confirmação
// v5.33.0 (FW-TEL-RAM-01): leituras enviadas DIRETO (cartão fora ou falhando) ficam na RAM até a
// mesma confirmação (TEL_CONFIRM_MS de sessão viva); queda antes disso = voltam para a fila de RAM.
// 12 vagas x ~110 B (~1,3 KB): com 1 leitura a cada 30 s cobre 6 min (> 135 s da janela), com folga
// para as leituras extras depois de cada liga/desliga da válvula.
static constexpr size_t   TEL_LIVE_RING_LEN            = 12;
// v5.29.0 (FW-MEM-1 / FW-06 / FW-03): reinício controlado, só com a válvula fechada e sem OTA,
// no máximo RB_GUARD_MAX_PER_24H vezes em 24 h (depois disso vale só a regra antiga de 6 h).
static constexpr uint32_t MEM_GUARD_BLOCK_MIN          = 16384UL;    // maior bloco livre mínimo
static constexpr uint32_t MEM_GUARD_HOLD_MS            = 300000UL;   // ...abaixo disso por 5 min
static constexpr uint32_t MEM_GUARD_CHECK_EVERY_MS     = 10000UL;
static constexpr uint32_t NET_MQTT_STUCK_REBOOT_MS     = 1800000UL;  // Wi-Fi bom e MQTT caído por 30 min
static constexpr uint32_t RB_GUARD_MAX_PER_24H         = 3;
static constexpr uint32_t SD_FRAG_RB_MAX_PER_24H       = 1;  // v5.35.2 (FW-SD-REMOUNT-FRAG-01): só se for o 1º do dia
// v5.35.2 (FW-MQTT-STUCK-01 / FW-TLS-FRAG-01): em 18/12 a memória ficou fragmentada depois de uma
// remontagem do cartão e 90 handshakes TLS seguidos falharam com -32512 (sem memória) até a regra de
// 30 min acima. Só reinício desfragmenta: 3 falhas seguidas por memória durando 1 min pedem o reinício
// controlado "tls_mem" (válvula fechada, sem OTA). Ele usa no máximo 2 das 3 vagas de 24 h: sobra uma
// para as regras lentas (mqtt_stuck, mem_frag). Regra pura e testes: core/tls_mem_guard.h.
static constexpr uint16_t TLS_MEM_STREAK_MIN           = 3;
static constexpr uint32_t TLS_MEM_HOLD_MS              = 60000UL;
static constexpr uint32_t TLS_MEM_MAX_GAP_MS           = 300000UL;   // pausa maior entre 2 falhas = série nova
static constexpr uint32_t TLS_MEM_RB_MAX_PER_24H       = RB_GUARD_MAX_PER_24H - 1;
static_assert(TLS_MEM_STREAK_MIN >= 3 && TLS_MEM_HOLD_MS >= 60000UL,
              "FW-MQTT-STUCK-01: um pico passageiro de memoria nao pode reiniciar a estacao");
static_assert(TLS_MEM_HOLD_MS * 10UL <= NET_MQTT_STUCK_REBOOT_MS,
              "FW-MQTT-STUCK-01: a regra rapida tem de agir bem antes da regra de 30 min");
static_assert(TLS_MEM_RB_MAX_PER_24H >= 1 && TLS_MEM_RB_MAX_PER_24H < RB_GUARD_MAX_PER_24H,
              "FW-MQTT-STUCK-01: tls_mem nao pode gastar todas as vagas de reinicio controlado");
// v5.31.0 (FW-LOG-5): logo que o Wi-Fi conecta o DNS ainda não responde; o supervisor só testa
// "a internet voltou?" depois deste tempo (antes escrevia "internet fora" 2 ms antes de conectar).
static constexpr uint32_t NET_DNS_PROBE_GRACE_MS       = 15000UL;
// v5.29.1 (FW-MEM-3): log (e sys.heap_min_up) a cada novo mínimo histórico de RAM >= 1 KB abaixo.
static constexpr uint32_t HEAP_MIN_LOG_STEP_BYTES      = 1024UL;

static constexpr uint32_t SEQ_PERSIST_EVERY = 10;
static constexpr uint32_t OFF_PERSIST_EVERY = 20;
static constexpr uint32_t TS_PERSIST_EVERY  = 20;

// ===================================================================================
// MQTT E LIMITES DE PAYLOAD POR TIPO DE COMANDO
// ===================================================================================
static constexpr uint16_t MQTT_PORT               = 8883;
static constexpr uint16_t MQTT_BUFFER_SIZE        = 4096; // 4 KB para suportar Pre-Signed URLs S3 STS no comando OTA
static constexpr size_t   MAX_STD_CMD_PAYLOAD_LEN = 512;  // Limite estrito de 512B para comandos on/off/config e ack_receipt
static constexpr size_t   MAX_OTA_CMD_PAYLOAD_LEN = 2500; // Limite para comandos OTA com URL pré-assinada do S3

// ===================================================================================
// ATUALIZAÇÃO REMOTA DE FIRMWARE (OTA OVER-THE-AIR RESILIENTE)
// ===================================================================================
// v5.28.1: a memória é medida DEPOIS de liberar a sessão TLS do MQTT (~42 KB). Medida antes
// (5.28.0: 55 KB), recusava OTAs que teriam ~93 KB livres para o download.
static constexpr uint32_t OTA_MIN_FREE_HEAP_AFTER_RELEASE_BYTES = 70000UL; // download consome ~60 KB (medido: 121 KB -> 60 KB)
static constexpr uint32_t OTA_MIN_LARGEST_BLOCK_BYTES = 20000UL;  // buffer de entrada TLS (~16,7 KB) precisa ser contíguo
// v5.32.0 (FW-TLS-MEM-01): mesmo piso antes do handshake TLS do MQTT (CVE-2025-27810).
static constexpr uint32_t MQTT_TLS_MIN_LARGEST_BLOCK_BYTES = OTA_MIN_LARGEST_BLOCK_BYTES;
static constexpr uint32_t OTA_BOOTJOB_HOLD_MQTT_MS    = 90000UL;  // job do boot: MQTT espera o download por até 90 s
static constexpr size_t   OTA_CHUNK_SIZE              = 1024;     // Tamanho do bloco de leitura/escrita em streaming (1 KB)
static constexpr uint32_t OTA_HTTP_TIMEOUT_MS         = 20000UL;  // Timeout de leitura de socket HTTP (20s)
static constexpr uint32_t OTA_MAX_ATTEMPTS            = 3;        // (até v5.28.2) substituído por OTA_RESUME_MAX_TRIES na v5.29.0
static constexpr uint32_t OTA_WIFI_WAIT_MS            = 20000UL;  // Tempo máximo esperando Wi-Fi voltar entre tentativas OTA
static constexpr uint32_t OTA_MAX_ATTEMPT_TIME_MS     = 180000UL; // Tempo máximo permitido por tentativa de download (3 min)
// v5.29.0 (FW-OTA-4): download retomável, retomando do byte onde parou. Espera entre tentativas:
// 4, 8, 16 e depois 30 s. v5.33.3 (FW-OTA-BUDGET-02): prazo de 8 -> 12 min (TB-42: 5 quedas
// consumiram 445,6 s de 480 s); o link da SendCommand 5.46.1 vale 900 s. Com a SendCommand antiga
// (600 s) o prazo fica em ~570 s, pela validade do link. Teste de contrato:
// backend/tests/caracterizacao/test_ota_url_ttl_v5461.py (prazo cabe no link e no aviso do site).
static constexpr uint32_t OTA_RESUME_BUDGET_MS        = 720000UL;
static constexpr uint32_t OTA_MIN_ATTEMPT_LEFT_MS     = 20000UL;   // v5.33.2 (FW-OTA-BUDGET-01): menos que isto até o prazo = não abre conexão nova
static constexpr uint32_t OTA_STREAM_GRACE_MS         = 60000UL;   // v5.33.2 (FW-OTA-BUDGET-01): download em curso pode passar do prazo no máx. isto (MQTT parado; sem cartão, a fila de RAM tem 12 leituras)
static constexpr uint32_t OTA_RESUME_MAX_TRIES        = 10;
static constexpr uint32_t OTA_RESUME_BACKOFF_MAX_MS   = 30000UL;
static constexpr uint32_t OTA_DNS_WAIT_MS             = 20000UL;  // v5.30.1 (FW-OTA-5): espera o DNS responder depois do Wi-Fi
static constexpr uint32_t OTA_DNS_RETRY_MS            = 1000UL;
static constexpr uint32_t OTA_WIFI_LIGHT_RECONNECT_MS = 20000UL;  // v5.30.2 (FW-MEM-4): pede nova associação (sem desligar o rádio)
static constexpr uint32_t OTA_WIFI_FULL_RESTART_MS    = 45000UL;  // reinício completo do rádio: no máximo 1 vez por OTA
static constexpr uint32_t OTA_WIFI_WAIT_RESUME_MS     = 60000UL;  // espera do Wi-Fi por tentativa
// v5.30.6 (FW-MEM-3): OTA em BOOT LIMPO. Medido em 08/12: handshake TLS com o S3 consome ~65 KB no
// pico; com a estação rodando sobravam 80 KB (mínimo 13,9 KB); logo após o boot há ~200 KB. Por
// padrão o job vai para a NVS e a placa reinicia antes de baixar. Mais 1 reinício é permitido se a
// RAM picotar no meio do download e a URL ainda valer >= OTA_CLEAN_BOOT_MIN_URL_LEFT_S (baixar do
// zero leva ~60-110 s). false = comportamento da 5.30.5 (reinicia só se faltar RAM).
static constexpr bool     OTA_CLEAN_BOOT_ALWAYS         = true;
static constexpr uint8_t  OTA_CLEAN_BOOT_MAX            = 2;      // reinícios limpos por job de OTA
static constexpr int32_t  OTA_CLEAN_BOOT_MIN_URL_LEFT_S = 150;    // URL precisa valer isso para reiniciar
static constexpr int32_t  OTA_URL_EXPIRY_MARGIN_S       = 20;     // folga antes de a URL vencer
static constexpr uint32_t OTA_SELF_TEST_DEADLINE_MS          = 90000UL;  // Prazo máximo (90s com Wi-Fi ativo) para conectar ao MQTT
static constexpr uint32_t OTA_SELF_TEST_ABSOLUTE_DEADLINE_MS = 600000UL; // Prazo absoluto (10 min desde o boot, com ou sem Wi-Fi)
static constexpr uint32_t OTA_OBSERVATION_STABLE_MS      = 90000UL; // 90s CONTÍNUOS de MQTT antes de aprovar a partição (reinicia se cair)
static constexpr uint32_t OTA_OBSERVATION_MIN_HEAP_BYTES = 25000UL; // Heap livre mínimo exigido ao final da observação
static constexpr uint32_t OTA_PROBATION_PERIOD_S         = 24UL * 3600UL; // v5.33.0 (FW-OTA-PROB-01): 24 h de experiência
static constexpr uint8_t  OTA_PROBATION_CRASH_LIMIT      = 3;       // travamentos nesse período = volta à versão anterior
static constexpr uint32_t OTA_PROBATION_TICK_MS          = 60000UL; // confere o fim do período a cada 1 min

// ===================================================================================
// WATCHDOG, POLLING DE SENSORES E DIMENSIONAMENTO DE FILAS FREERTOS
// ===================================================================================
static constexpr uint32_t WDT_TIMEOUT_SEC     = 120UL;
// v5.35.1 (FW-CRASH-WINDOW-01): a série de reinícios anormais só pode ser zerada bem depois do tempo que
// o watchdog leva para agir; senão um travamento "lento" escapa da contagem.
static_assert(CRASH_STREAK_CLEAR_MS >= 4UL * WDT_TIMEOUT_SEC * 1000UL,
              "CRASH_STREAK_CLEAR_MS precisa ser pelo menos 4x o watchdog das tarefas");
// v5.35.2 (FW-CRASH-SLOW-01): a conta lenta precisa enxergar o que a rápida deixa passar.
static_assert(CRASH_SLOW_ALERT_LEVEL > CRASH_LOOP_THRESHOLD && CRASH_SLOW_MAX_LEVEL >= CRASH_SLOW_ALERT_LEVEL,
              "CRASH_SLOW: o alerta lento fica acima da serie rapida e abaixo do teto");
static_assert(CRASH_SLOW_LEAK_MS >= 6UL * CRASH_STREAK_CLEAR_MS,
              "CRASH_SLOW_LEAK_MS precisa ser bem maior que a janela da serie rapida");
// v5.35.2 (FW-SD-REMOUNT-FRAG-01)
static_assert(SD_FRAG_RB_MAX_PER_24H >= 1 && SD_FRAG_RB_MAX_PER_24H < RB_GUARD_MAX_PER_24H,
              "sd_frag nao pode gastar todas as vagas de reinicio controlado");
static_assert(SD_APPEND_RETRY_DELAY_MS + SD_APPEND_RETRY_DELAY2_MS +
              (SD_APPEND_RETRY_MAX - 3UL) * SD_APPEND_RETRY_DELAY3_MS <= 2000UL && SD_APPEND_RETRY_MAX >= 3UL,
              "as regravacoes do cartao nao podem segurar a tarefa de rede por mais de 2 s");
static_assert(SD_REMOUNT_FRAG_FLOOR_ONLINE > MEM_GUARD_BLOCK_MIN &&
              SD_REMOUNT_FRAG_FLOOR_OFFLINE > SD_REMOUNT_FRAG_FLOOR_ONLINE,
              "pisos do sd_frag: acima do mem_frag, e maior sem o TLS alocado");
static constexpr uint32_t SENSOR_WAKE_POLL_MS = 250UL;  // Verifica gatilho imediato a cada 250ms durante o sleep
static constexpr uint32_t SENSOR_WDT_FEED_MS  = 5000UL; // Alimenta o Watchdog a cada 5s durante períodos longos (10m/30m)
static constexpr size_t   SENSOR_QUEUE_LEN    = 20;
static constexpr size_t   ACK_QUEUE_LEN       = 32;

// ===================================================================================
// CHAVES NVS (NON-VOLATILE STORAGE)
// ===================================================================================
static constexpr const char* NVS_NS         = "agrosmart";
static constexpr const char* K_TELE_INT     = "tele_int";
static constexpr const char* K_SOIL_DRY     = "soil_dry";
static constexpr const char* K_SOIL_WET     = "soil_wet";
static constexpr const char* K_SEQ          = "tele_seq";
static constexpr const char* K_PEND_OFF     = "pend_off";
static constexpr const char* K_PEND_SEG_R   = "pend_seg_r";
static constexpr const char* K_PEND_SEG_W   = "pend_seg_w";
static constexpr const char* K_BOOT_CNT     = "boot_cnt";
static constexpr const char* K_LAST_TS      = "last_ts";
static constexpr const char* K_ACTIVE_CMD   = "active_cmd";
static constexpr const char* K_OTA_CMD      = "ota_cmd";
static constexpr const char* K_OTA_TARGET   = "ota_target";
static constexpr const char* K_OTA_INPROG   = "ota_inprog";
static constexpr const char* K_OTA_SELFTEST = "ota_selftest";
static constexpr const char* K_OTA_RBWHY    = "ota_rbwhy";
static constexpr const char* K_OTA_BADVER   = "ota_badver";
static constexpr const char* K_OTA_BOOTJOB  = "ota_bootjob";  // v5.28.1: job OTA para rodar logo após o reboot
static constexpr const char* K_RB_WHY       = "rb_why";       // v5.29.0: motivo do último reinício controlado
static constexpr const char* K_RB_HIST      = "rb_hist";      // v5.29.0: horários (epoch) dos últimos reinícios controlados
static constexpr const char* K_BO_STREAK    = "bo_streak";
static constexpr const char* K_CRASH_STREAK = "crash_streak";  // v5.29.1 (FW-04)
static constexpr const char* K_CRASH_SLOW   = "crash_slow";    // v5.35.2 (FW-CRASH-SLOW-01): nível do travamento lento
static constexpr const char* K_CRASH_SLOW_V = "crash_slow_v";  // v5.35.2: versão do firmware que contou o nível
// v5.33.0 (FW-OTA-PROB-01): período de experiência depois do OTA aprovado
static constexpr const char* K_OTA_PROB_VER = "ota_prob_ver";  // versão em experiência
static constexpr const char* K_OTA_PROB_CMD = "ota_prob_cmd";  // command_id do OTA (para o recibo da volta)
static constexpr const char* K_OTA_PROB_T   = "ota_prob_t";    // epoch da aprovação (0 = sem hora)
static constexpr const char* K_OTA_PROB_N   = "ota_prob_n";    // travamentos contados
// v5.33.2 (FW-OTA-PROB-LOG-01): versão que rodava quando o último OTA terminou (= conteúdo da outra partição)
static constexpr const char* K_OTA_PREV_VER = "ota_prev_ver";
// v5.33.2 (FW-RBWHY-01): contador de boots persistido quando o rb_why foi gravado (vale só no boot seguinte)
static constexpr const char* K_RB_WHY_BOOT  = "rb_why_boot";
// v5.35.0 (FW-WDX-01): quantas vezes, desde sempre, a estação viu o C3 anunciar que a reiniciou (sys.wdx_n)
static constexpr const char* K_WDX_N        = "wdx_n";
// v5.35.0: só o build de bancada (c3 mudo sempre): quantos boots seguidos ainda nascem sem sinal de vida
static constexpr const char* K_BENCH_MUTE   = "bench_mute";
