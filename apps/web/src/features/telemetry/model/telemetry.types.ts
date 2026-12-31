/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/telemetry.types.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-07T21:30:00Z (UTC)
 * VERSÃO: v5.87.0 (WEB-NULL-ZERO-01: sensores `number | null`); v5.62.0
 * PROPÓSITO: Contratos TypeScript do pacote de Telemetria (Schema V2) gerado pelo
 *            ESP32 (v5.22.3) e retornado pela Lambda `AgroSmart_V5_GetTelemetry`.
 * CHANGELOG:
 * - v5.67.0: (SENS-01/02) `pressureHpa` (BMP280, firmware 5.31.0+) e `bmpErrors`; opcionais para não
 *            quebrar leituras antigas nem os testes que montam o modelo à mão.
 * - v5.64.0: `StationProtections.ackOutboxFree` (vagas reaproveitáveis do outbox, firmware 5.30.3+).
 * - v5.62.0: (SD-3a, WEB-51) Tipos `StationStorage` (cartão de memória, firmware 5.30.0+) e `StationRecovery`
 *            (modo seguro, I²C, sensor travado, firmware 5.29.1+).
 * - v5.25.0: [Roadmap 4.5] Adicionados campos opcionais `batteryVoltage` e `batteryPct`
 *            para suportar futura bateria de backup com divisor de tensão no ESP32 sem
 *            quebrar o contrato atual.
 * - v5.24.3: Paridade total com `telemetry_model.dart` + campos NVS.
 * =====================================================================================
 */

/** v5.86.0 (DATA-01): quantas leituras o ponto resume e os extremos reais de cada sensor no intervalo. */
export interface TelemetryAgg {
  n: number;
  /** Mínima por campo da API (`soil_moisture`, `air_temp`…). */
  min: Record<string, number>;
  /** Máxima por campo da API. */
  max: Record<string, number>;
}

/** v5.86.0 (DATA-01): como o servidor montou os pontos de uma consulta com `agg=auto`. */
export interface TelemetryAggMeta {
  /** `rollup` = resumos de 15 min; `raw` = leitura bruta (período curto). */
  mode: 'rollup' | 'raw';
  /** Tamanho do intervalo de cada ponto, em segundos (0 = leituras sem agrupar). */
  bucketS: number;
}

export interface TelemetryModel {
  // 1. Grandezas dos 6 Sensores Ambientais e de Solo (Bloco 'sensors')
  // web 5.87.0 (WEB-NULL-ZERO-01): `null` = a leitura veio SEM este campo (ou com valor impossível).
  // Ausência nunca vira 0: a tela mostra "Sem leitura" e o gráfico deixa um buraco.
  airTemp: number | null;
  airHumidity: number | null;
  soilMoisture: number | null;
  soilRaw: number | null;
  /** v5.69.0 (WEB-SOIL-01): tipo da falha informado pela estação ('high' | 'low'); null se o firmware não envia. */
  soilFaultKind?: 'high' | 'low' | null;
  /** v5.69.0: tensão no pino do sensor de solo em mV (só diagnóstico); null se o firmware não envia. */
  soilMv?: number | null;
  uvIndex: number | null;
  lightLevel: number | null;
  rainRaw: number | null;
  rainPct: number | null;
  rainDetected: boolean;
  /** web 5.87.0 (WEB-NULL-ZERO-01): `soil_moisture` veio fora de 0..100 % (antes era cortado para 0 ou 100). */
  soilOutOfRange?: boolean;
  /** v5.67.0 (SENS-01): pressão na estação em hPa (BMP280); null sem barômetro ou leitura inválida. */
  pressureHpa?: number | null;
  /** v5.67.0: falhas de leitura do BMP280 desde o boot (0 quando a versão não envia). */
  bmpErrors?: number;
  timestamp: Date;
  /**
   * v5.86.0 (DATA-01): presente quando o ponto RESUME um intervalo (GetTelemetry 5.31.0+ com `agg=auto`).
   * Nesse caso `timestamp` é o início do intervalo e os valores dos sensores são médias.
   */
  agg?: TelemetryAgg | null;

  // 2. Métricas de Observabilidade e Saúde FreeRTOS (Bloco 'sys' - Schema V2)
  fw: string | null;
  part: string | null;
  rssi: number | null;
  uptimeSeconds: number | null;
  freeHeap: number | null;
  bootCount: number | null;
  bootId: string | null;
  /** v5.69.0: contador de sessões MQTT desde o boot (`sys.session_seq`), para cruzar com a serial. */
  sessionSeq?: number | null;
  resetReason: string | null;
  tsSource: string | null;
  pendingBytes: number | null;
  wifiDisconnects: number | null;
  mqttReconnects: number | null;

  // Parâmetros de calibração NVS reportados pela placa (FW v5.22.3+)
  teleIntMs: number | null;
  soilDry: number | null;
  soilWet: number | null;

  // Bateria de reserva (firmware 5.36.0+); a tela usa o bloco `power`
  batteryVoltage: number | null;
  batteryPct: number | null;

  // 3. Flags de Integridade de Hardware e Detecção de Falhas Físicas
  healthStatus: string | null;
  sdOk: boolean;
  /** web 5.81.2: cartão desligado de propósito pelo modo seguro por travamentos (fw 5.33.0+). */
  sdPausedBySafeMode?: boolean;
  rtcOk: boolean;
  ahtOk: boolean;
  soilFault: boolean;
  sdErrors: number;
  corruptLines: number;
  rainInterlocks: number;

  // 4. Diagnósticos Derivados para a Interface (UI)
  hasHardwareFault: boolean;
  hardwareAlerts: string[];
  /** AGRO_E1: proteções do firmware 5.26.0+ (null quando a versão não envia). */
  protections: StationProtections | null;
  /** v5.41.0: display e botões do firmware 5.27.0+ (null quando a versão não envia). */
  localControls: StationLocalControls | null;
  /** v5.62.0 (SD-3a): cartão de memória do firmware 5.30.0+ (null quando a versão não envia). */
  storage: StationStorage | null;
  /** v5.62.0 (WEB-51): modo seguro e autorrecuperação do firmware 5.29.1+. */
  recovery: StationRecovery;
  /** v5.91.0 (WEB-BAT-01): tomada e bateria do firmware 5.36.0+ (ausente ou null quando a versão não envia). */
  power?: StationPower | null;
  /** v5.91.0 (WEB-WDX-01): supervisor externo do firmware 5.35.0+ (ausente ou null quando não envia). */
  supervisor?: StationSupervisor | null;
}

/** v5.91.0 (WEB-BAT-01): energia da estação (`sys.pwr_*`, `sys.mains_v`, `sys.battery_*`, firmware 5.36.0+). */
export interface StationPower {
  /** A estação já viu tomada e bateria juntas por 60 s e passou a vigiar a energia. */
  armed: boolean;
  /** De onde vem a energia agora; só com `armed` (null também para um valor que o site não conhece). */
  source: 'mains' | 'battery' | null;
  /** O sensor da tomada e a bateria se contradizem: LIGAR recusado. */
  senseFault: boolean;
  /** Tensão medida na fonte da estação, em volts (pode ser cortada da leitura: null). */
  mainsV: number | null;
  /** Tensão da bateria de reserva, em volts; null sem leitura válida. */
  batteryV: number | null;
  /** Carga estimada pela tensão (0 a 100). */
  batteryPct: number | null;
  batteryLow: boolean;
}

/** Como a estação enxerga o supervisor externo ESP32-C3 (`sys.wdx`). */
export type SupervisorState = 'ok' | 'absent' | 'irregular' | 'reset';

/** v5.91.0 (WEB-WDX-01): supervisor externo (firmware 5.35.0+). */
export interface StationSupervisor {
  state: SupervisorState;
  /** Reinícios da estação feitos por ele, contados na memória da estação (`sys.wdx_n`; ausente = 0). */
  resets: number;
}

/**
 * v5.62.0 (SD-3a): uso do cartão de memória da estação (firmware 5.30.0+).
 * Contadores de erro ausentes valem 0 (telemetria schema 3, firmware 5.30.1+).
 */
export interface StationStorage {
  /** MB livres no cartão (medido a cada 10 min). */
  freeMb: number | null;
  /** Percentual usado (0–100). */
  usedPct: number | null;
  /** Dias de histórico CSV guardados no cartão. */
  histDays: number | null;
  /** Dias antigos apagados pela limpeza automática desde o boot. */
  histDeleted: number;
  /** Bytes da fila ainda não enviados. */
  pendingBytes: number | null;
  /** Linhas enviadas aguardando confirmação (sessão viva por 135 s). */
  unconfirmedLines: number | null;
  /** Conferências de gravação que falharam (a linha é regravada da RAM). */
  verifyFails: number;
  /** Linhas regravadas a partir da RAM. */
  repairs: number;
  /** Trechos perdidos sem cópia em RAM. */
  lost: number;
  /** Erros de gravação desde o boot. */
  writeErrors: number;
  /** v5.69.0: segundos desde o último erro de gravação (`sys.sd_err_ago`, firmware 5.32.2+). */
  writeErrorAgoS?: number | null;
  /** Leituras recusadas por fila cheia (ficam na RAM). */
  queueFull: number;
}

/** v5.62.0 (WEB-51): estado de autoproteção da estação. */
export interface StationRecovery {
  /** Modo seguro ativo: energia instável, reinícios anormais em série ou os dois. */
  safeMode: 'power' | 'crash' | 'power+crash' | null;
  /** Reinícios anormais seguidos (pânico/watchdog com menos de 3 min de uso). */
  crashStreak: number;
  /** Falhas de leitura no barramento I²C desde o boot. */
  i2cErrors: number;
  /** Recuperações automáticas do barramento I²C desde o boot. */
  i2cRecoveries: number;
  /** Temperatura e umidade idênticas por 6 h (sensor possivelmente travado). */
  ahtFrozen: boolean;
  /** Campos de diagnóstico cortados para a linha caber no cartão. */
  telemetryTrimmed: number;
  /**
   * v5.90.0 (WEB-CRASH-SLOW-01): nível do "travamento lento" (firmware 5.35.2+, `sys.crash_slow`).
   * Cada reinício anormal soma 1, cada 12 h de uso sem travar tira 1; a estação avisa a partir de 5
   * (teto 8). Ausente = 0. Só avisa: não bloqueia a válvula.
   */
  crashSlow: number;
}

/** v5.41.0: estado do display e dos botões físicos (`sys.disp*`, `sys.btn_*`, firmware 5.27.0+). */
export interface StationLocalControls {
  /** Display aceso agora. */
  displayOn: boolean;
  /** Padrão gravado na placa: true = sempre ligado; false = apagado (acende pelo botão). */
  displayDefaultOn: boolean;
  /** Segundos até apagar (0 = sem prazo). */
  displayLeftS: number;
  /** Duração da irrigação pelo botão físico (minutos). */
  btnIrrigMin: number | null;
  /** Bits de botão travado: 1 = display, 2 = irrigação. */
  btnFault: number;
  /** v5.65.0 (FW-BTN-2, firmware 5.30.4+): apertos do display ignorados pela proteção, desde o boot (ausente = 0). */
  displayTapIgnored: number;
  /** v5.65.0 (FW-BTN-2, firmware 5.30.4+): pausas anti-abuso do botão do display, desde o boot (ausente = 0). */
  displayPauses: number;
}

/** Envelope completo retornado pelo endpoint `GET /telemetry` da AWS. */
/** AGRO_E1: contadores de proteção publicados em `sys` pelo firmware 5.26.0+. */
export interface StationProtections {
  ackOutboxUsed: number | null;
  /** v5.64.0: vagas realmente livres (vazias + entregues), firmware 5.30.3+; null nas antigas. */
  ackOutboxFree: number | null;
  ackOutboxPending: number | null;
  ackOutboxFault: boolean;
  floodRejects: number;
  cmdRejected: number;
  ackWriteFail: number;
  ackAbandoned: number;
  ackRepaired: number;
  nvsFree: number | null;
}

export interface TelemetryHistoryResponse {
  items: TelemetryModel[];
  count: number;
  rawScannedCount: number;
  downsampled: boolean;
  truncatedBy1Mb: boolean;
  partialWindow: boolean;
  coveredStartTs: number | null;
  coveredEndTs: number | null;
  nextToken: string | null;
  /** v5.86.0 (DATA-01): null quando o servidor respondeu pelo caminho antigo (sem resumos). */
  agg?: TelemetryAggMeta | null;
}