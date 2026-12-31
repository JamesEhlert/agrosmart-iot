/**
 * =====================================================================================
 * ARQUIVO: src/features/monitor/model/stationNow.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.91.0 (WEB-BAT-01: na bateria o topo diz que a válvula não abre); v5.87.0 (WEB-NULL-ZERO-01 + WEB-NOW-SENSOR-01 + WEB-TS-FUTURE-01 + WEB-ERR-STATUS-01, auditoria do
 *         front de 21/12: sensor sem leitura, relógio da estação adiantado e falha ao buscar as leituras têm
 *         frase própria; o topo nunca diz "Tudo certo" nesses casos); v5.82.1 (WEB-STALE-FOCUS-01: sem conseguir conferir as leituras, o topo diz isso e não
 *         culpa a estação); v5.81.3 (WEB-NOW-UNCERT-01: com o comando a caminho ou sem confirmação, o topo diz isso
 *         e nunca "Tudo certo"/"Fechada"); v5.53.0 (porcentagem sem espaço, como o resto do Monitor); v5.52.0 (frase do solo
 *         coerente com "nenhuma rotina ativa")
 * PROPÓSITO: Regras puras do cartão "Agora na estação" (Monitor): responde "está tudo
 *            bem?" com um nível (ok / atenção / problema), uma frase e quatro resumos
 *            (válvula, solo, próxima rega e horário da estação).
 *            As frases seguem as regras REAIS do agendador (Scheduler_Logic v5.29.0):
 *            a rega agendada é pulada com falha no sensor de solo, chuva detectada ou
 *            solo já na meta; com a previsão ativa, também com ≥ 70 % de chuva em 3 h.
 * =====================================================================================
 */
import type { TelemetryFreshnessInfo } from '../../../shared/lib/formatters';

export type NowLevel = 'ok' | 'attention' | 'problem';

export interface StationNowInput {
  isOnline: boolean;
  freshness: TelemetryFreshnessInfo['status'];
  hasTelemetry: boolean;
  soilMoisture: number | null;
  soilFault: boolean;
  rainDetected: boolean;
  targetMoisture: number;
  valveOpen: boolean;
  valvePending: boolean;
  valveEndsAt: Date | null;
  otaInProgress: boolean;
  enableWeatherControl: boolean;
  /** Próxima rega já calculada no fuso da estação (null = nenhuma rotina ativa). */
  nextRun: { whenText: string; relText: string; label: string | null } | null;
  nowMs: number;
  tzOffset: number;
  /**
   * web 5.81.3 (WEB-NOW-UNCERT-01): o que o card da irrigação sabe do último comando
   * (`valveCommandStatus.ts`). Sem o campo, como antes.
   */
  command?: { busyAction: 'on' | 'off' | null; uncertain: boolean };
  /**
   * web 5.82.1 (WEB-STALE-FOCUS-01): o site não consegue perguntar as leituras à nuvem (a consulta
   * falhou e a cópia local passou do prazo de uma rodada). Aí a idade da leitura não prova nada
   * sobre a estação. Sem o campo, como antes.
   */
  telemetryCheckFailed?: boolean;
  /**
   * web 5.87.0 (WEB-ERR-STATUS-01): por que a busca das leituras falhou, quando o site sabe
   * (`telemetryFetchError.ts`). Vale também na primeira carga, sem nenhuma leitura na tela.
   */
  telemetryError?: { headline: string; detail: string } | null;
  /** web 5.87.0 (WEB-NULL-ZERO-01): a estação tem sensor de solo e a última leitura veio sem o valor. */
  soilMissing?: boolean;
  /** web 5.87.0 (WEB-NOW-SENSOR-01): sensor do ar em falha ou sem valor na última leitura. */
  airSensorFault?: boolean;
  /** web 5.87.0 (WEB-TS-FUTURE-01): a última leitura veio com horário à frente do relógio deste aparelho. */
  clockAhead?: boolean;
  /** v5.91.0 (WEB-BAT-01): a última leitura diz que a estação recusa LIGAR por energia (`valvePowerBlock`). */
  powerBlock?: 'battery' | 'sensor' | null;
  /** v5.91.0: explicação provável para o "offline" quando a última leitura era na bateria. */
  offlineHint?: string | null;
}

export interface NowTile {
  title: string;
  detail: string;
  /** web 5.81.3: texto curto para o chip do celular (quando o título não cabe). */
  chip?: string;
}

export interface StationNowView {
  level: NowLevel;
  headline: string;
  detail: string;
  valve: NowTile;
  soil: NowTile & { belowTarget: boolean | null };
  next: NowTile;
  clock: { time: string; tz: string };
}

/** "UTC−3" com o sinal de menos tipográfico (mesmo padrão do cartão de localização). */
export function formatTz(offset: number): string {
  return offset >= 0 ? `UTC+${offset}` : `UTC−${Math.abs(offset)}`;
}

/** Hora "HH:MM" de um instante no fuso fixo da estação. */
export function stationHHMM(ms: number, tzOffset: number): string {
  const d = new Date(ms + (Number.isFinite(tzOffset) ? tzOffset : -3) * 3_600_000);
  return `${String(d.getUTCHours()).padStart(2, '0')}:${String(d.getUTCMinutes()).padStart(2, '0')}`;
}

export function assessStationNow(i: StationNowInput): StationNowView {
  const fim = i.valveEndsAt && Number.isFinite(i.valveEndsAt.getTime())
    ? stationHHMM(i.valveEndsAt.getTime(), i.tzOffset)
    : null;

  // ---- válvula
  // web 5.81.3 (WEB-NOW-UNCERT-01): o comando em curso ou sem resposta vence o último estado lido.
  const busy = i.command?.busyAction ?? null;
  const uncertain = Boolean(i.command?.uncertain) && !busy;
  const lastKnown = i.valveOpen ? 'aberta' : 'fechada';
  const valve: NowTile = busy
    ? { title: busy === 'on' ? 'Iniciando' : 'Parando', detail: 'aguardando a estação confirmar', chip: 'Enviando' }
    : uncertain
      ? { title: 'Não confirmado', detail: `a válvula pode estar aberta (último dado: ${lastKnown})`, chip: 'Incerta' }
      : i.valveOpen
    ? { title: 'Regando', detail: fim ? `termina às ${fim}` : 'em andamento' }
    : i.valvePending
      ? { title: 'Iniciando', detail: 'aguardando a estação confirmar' }
      : { title: 'Fechada', detail: 'nenhuma rega em andamento' };

  // ---- solo
  let soil: StationNowView['soil'];
  // web 5.87.0 (WEB-NULL-ZERO-01): a falha informada pela estação vem antes de "sem leitura" (o valor
  // do solo agora pode ser `null` com telemetria presente).
  if (i.hasTelemetry && i.soilFault) {
    soil = { title: 'Falha no sensor', detail: 'regas agendadas são puladas', belowTarget: null };
  } else if (!i.hasTelemetry || i.soilMoisture === null || !Number.isFinite(i.soilMoisture)) {
    soil = { title: 'Sem leitura', detail: `meta ${Math.round(i.targetMoisture)}%`, belowTarget: null };
  } else {
    const below = i.soilMoisture < i.targetMoisture;
    const meta = Math.round(i.targetMoisture);
    // v5.52.0: sem rotina ativa não há "próxima rega" para prometer (antes o cartão dizia
    // "a próxima rega irriga" ao lado de "Próxima rega: Nenhuma").
    soil = {
      title: `${Math.round(i.soilMoisture)}%`,
      detail: !i.nextRun
        ? below
          ? `abaixo da meta de ${meta}%; nenhuma rotina ativa para irrigar`
          : `na meta de ${meta}%`
        : below
          ? `abaixo da meta de ${meta}%: a próxima rega irriga`
          : `na meta de ${meta}%: a próxima rega é pulada`,
      belowTarget: below,
    };
  }

  // ---- próxima rega
  const next: NowTile = i.nextRun
    ? {
        title: i.nextRun.whenText,
        detail: [i.nextRun.relText, i.nextRun.label, i.enableWeatherControl ? 'pode ser cancelada por chuva prevista' : null]
          .filter(Boolean)
          .join(' · '),
      }
    : { title: 'Nenhuma', detail: 'nenhuma rotina ativa' };

  const clock = { time: stationHHMM(i.nowMs, i.tzOffset), tz: formatTz(i.tzOffset) };

  // ---- nível geral: o problema mais grave vence
  const out = (level: NowLevel, headline: string, detail: string): StationNowView => ({
    level, headline, detail, valve, soil, next, clock,
  });
  if (!i.isOnline) {
    return out(
      'problem',
      'Estação offline',
      uncertain || busy
        ? 'Sem conexão com a nuvem, e o último comando não foi confirmado: a válvula pode estar aberta. Confira no local.'
        : `Sem conexão com a nuvem: as regas agendadas não chegam até ela.${i.offlineHint ? ` ${i.offlineHint}` : ''}`,
    );
  }
  if (uncertain) {
    return out(
      'attention',
      'Estado da válvula não confirmado',
      'A estação não respondeu ao último comando e a válvula pode estar aberta. Use "Enviar parada de segurança" no card Irrigação.',
    );
  }
  if (busy) {
    return out(
      'attention',
      'Aguardando a estação',
      busy === 'on'
        ? 'Pedido de rega enviado; ainda sem a confirmação da estação.'
        : 'Pedido de parada enviado; ainda sem a confirmação da estação.',
    );
  }
  // web 5.87.0 (WEB-ERR-STATUS-01): o site sabe por que não conseguiu as leituras (sessão vencida, sem
  // permissão, limite de consultas, nuvem fora). Antes, na primeira carga, o topo dizia "Leitura
  // atrasada: a estação está online, mas a última leitura demorou", culpando a estação.
  if (i.telemetryError && (i.telemetryCheckFailed || !i.hasTelemetry)) {
    return out('attention', i.telemetryError.headline, i.telemetryError.detail);
  }
  if (i.telemetryCheckFailed) {
    return out(
      'attention',
      'Não deu para conferir as leituras',
      'O site não conseguiu falar com a nuvem agora. Confira a internet deste aparelho; mostrando o último estado conferido.',
    );
  }
  if (i.freshness === 'stale') {
    return out('problem', 'Sem leituras recentes', 'A última leitura é antiga. Confira a energia e o Wi-Fi da estação.');
  }
  // web 5.87.0 (WEB-TS-FUTURE-01): leitura "do futuro" não prova que a estação está mandando agora.
  if (i.hasTelemetry && i.clockAhead) {
    return out(
      'attention',
      'Relógio da estação adiantado',
      'A última leitura veio com horário à frente do relógio deste aparelho. Enquanto isso o site não sabe dizer se as leituras estão em dia; confira a data e a hora dos dois.',
    );
  }
  if (i.otaInProgress) {
    return out('attention', 'Atualização em andamento', 'A estação está instalando um firmware novo; as regas voltam ao terminar.');
  }
  // v5.91.0 (WEB-BAT-01): vem antes dos sensores porque barra toda rega, manual e agendada.
  if (i.hasTelemetry && i.powerBlock === 'battery') {
    return out('attention', 'Estação na bateria', 'Sem tomada, a válvula não abre: as regas ficam paradas até a energia voltar. As leituras continuam.');
  }
  if (i.hasTelemetry && i.powerBlock === 'sensor') {
    return out('attention', 'Sensor da tomada com defeito', 'Por segurança, a estação recusa ligar a válvula. Veja os detalhes em Saúde da estação.');
  }
  if (i.hasTelemetry && i.soilFault) {
    return out('attention', 'Sensor de solo com falha', 'Por segurança, as regas agendadas são puladas até o sensor voltar.');
  }
  // web 5.87.0 (WEB-NULL-ZERO-01): a leitura chegou sem a umidade do solo (antes aparecia "0 %").
  if (i.hasTelemetry && i.soilMissing) {
    return out('attention', 'Solo sem leitura', 'A última leitura chegou sem a umidade do solo. Confira o sensor de solo.');
  }
  if (i.hasTelemetry && i.rainDetected) {
    return out('attention', 'Chuva detectada', 'As regas agendadas são puladas enquanto o sensor indicar chuva.');
  }
  if (i.freshness === 'delayed' || i.freshness === 'unknown' || !i.hasTelemetry) {
    return out('attention', 'Leitura atrasada', 'A estação está online, mas a última leitura demorou mais que o normal.');
  }
  if (i.valveOpen) {
    return out('ok', 'Regando agora', fim ? `A rega termina às ${fim} (horário da estação).` : 'Rega em andamento.');
  }
  // web 5.87.0 (WEB-NOW-SENSOR-01): com o sensor do ar em falha o topo dizia "Tudo certo... nenhum alerta".
  if (i.hasTelemetry && i.airSensorFault) {
    return out('attention', 'Sensor do ar sem leitura', 'Temperatura e umidade do ar ficam fora dos gráficos até o sensor voltar. As regas não dependem dele.');
  }
  return out('ok', 'Tudo certo', 'Estação online, leituras em dia e nenhum alerta.');
}
