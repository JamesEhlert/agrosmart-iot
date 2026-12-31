/**
 * =====================================================================================
 * ARQUIVO: src/features/telemetry/model/stationPower.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.91.0 (WEB-BAT-01, WEB-WDX-01)
 * PROPÓSITO: Regras puras (testadas) dos blocos "Energia" e "Supervisor externo" do card Saúde da
 *            estação, do aviso no topo do Monitor, do sininho e da linha de status da válvula.
 *            Só leitura da telemetria: quem recusa o LIGAR sem tomada é a estação (firmware 5.36.0+).
 *
 *   Energia (`sys.pwr_*`, `sys.mains_v`, `sys.battery_*`): o firmware 5.36.0 nasce "desarmado" e só
 *   começa a olhar a tomada depois de ver tomada e bateria juntas por 60 s. Desarmado, os pinos podem
 *   estar soltos: os números viram só leitura de montagem, nunca aviso.
 *
 *   Supervisor (`sys.wdx`, `sys.wdx_n`, firmware 5.35.0+): o ESP32-C3 que vigia a estação. Placa sem
 *   ele manda "absent" para sempre, por isso "não detectado" sozinho não é aviso; passa a ser quando a
 *   própria estação já contou um reinício feito por ele (prova de que ele existia).
 * =====================================================================================
 */

import type { HealthTone } from './stationStorage';
import type { StationPower, StationSupervisor, SupervisorState, TelemetryModel } from './telemetry.types';

/** Espelha o firmware 5.36.0 (`pwr::Config::cellSleepMv`): abaixo disso, na bateria, a estação dorme. */
export const BATTERY_SLEEP_V = 3.45;

/** Tom dos blocos: os três do card mais o neutro ("sem o que avaliar"). */
export type PowerTone = HealthTone | 'neutral';

export interface PowerSummary {
  tone: PowerTone;
  /** Texto curto do quadro do resumo ("Na tomada", "Na bateria"). */
  title: string;
  /** Complemento do quadro. */
  detail: string;
  /** Frase para "precisa de atenção", sininho e topo; null quando não há o que avisar. */
  alert: string | null;
  items: string[];
}

/** "4,05 V" (vírgula decimal; ausente = null). */
export function formatVolts(v: number | null): string | null {
  return v === null || !Number.isFinite(v) ? null : `${v.toFixed(2).replace('.', ',')} V`;
}

function batteryText(p: StationPower, withPct: boolean): string | null {
  const volts = formatVolts(p.batteryV);
  if (!volts) return null;
  // A porcentagem sai da tensão, e carregando a tensão sobe: na tomada ela enganaria.
  return withPct && p.batteryPct !== null ? `cerca de ${p.batteryPct}% (${volts})` : volts;
}

/**
 * A última leitura diz que a estação vai recusar LIGAR? `null` = não (ou a estação não monitora a
 * energia). A leitura pode ser velha: serve para avisar, nunca para travar o botão.
 */
export function valvePowerBlock(p: StationPower | null | undefined): 'battery' | 'sensor' | null {
  if (!p?.armed) return null;
  if (p.senseFault) return 'sensor';
  return p.source === 'battery' ? 'battery' : null;
}

/** Bloco "Energia"; null quando o firmware não manda (até a 5.35.x) ou o convidado ainda não recebe. */
export function describePower(p: StationPower | null | undefined): PowerSummary | null {
  if (!p) return null;
  if (!p.armed) {
    return {
      tone: 'neutral',
      title: 'Ainda não monitorada',
      detail: 'liga sozinha com tomada e bateria presentes',
      alert: null,
      items: [
        'A estação começa a vigiar a energia sozinha, depois de ver a tomada e a bateria juntas por 1 minuto. Até lá ela funciona como antes.',
      ],
    };
  }
  if (p.senseFault) {
    return {
      tone: 'alert',
      title: 'Sensor da tomada com defeito',
      detail: 'por segurança, a válvula não abre',
      alert:
        'O sensor da tomada diz que falta energia, mas a bateria mostra o contrário. Por segurança a estação recusa ligar a válvula: confira os fios do sensor da tomada.',
      items: [
        'Ligar fica recusado até o sensor voltar a concordar com a bateria; desligar continua liberado.',
        ...(batteryText(p, false) ? [`Bateria de reserva: ${batteryText(p, false)}`] : []),
      ],
    };
  }
  if (p.source === 'battery') {
    const batt = batteryText(p, true);
    return {
      tone: p.batteryLow ? 'alert' : 'warn',
      title: 'Na bateria',
      detail: batt ?? 'sem leitura da bateria',
      alert: p.batteryLow
        ? 'Estação na bateria, e a bateria está fraca: ela deve dormir em breve e volta sozinha quando a tomada voltar. A válvula não abre até lá.'
        : 'Estação na bateria, sem tomada: as leituras continuam, mas a válvula não abre até a energia voltar. Se há luz no local, confira a fonte da estação.',
      items: [
        ...(batt ? [`Bateria: ${batt}`] : []),
        'A válvula não abre sem a tomada; desligar continua liberado.',
        `Com a bateria abaixo de ${formatVolts(BATTERY_SLEEP_V)} a estação guarda tudo e dorme até a tomada voltar.`,
      ],
    };
  }
  if (p.source !== 'mains') {
    // Valor que o site não conhece (firmware futuro): mostra que há monitoramento, sem inventar estado.
    return { tone: 'neutral', title: 'Sem informação', detail: 'a estação não disse de onde vem a energia', alert: null, items: [] };
  }
  const volts = batteryText(p, false);
  if (!volts) {
    return {
      tone: 'warn',
      title: 'Na tomada',
      detail: 'bateria de reserva sem leitura',
      alert: 'Bateria de reserva sem leitura: se a energia cair, a estação apaga. Confira a bateria e os fios dela.',
      items: ['Bateria de reserva: sem leitura.'],
    };
  }
  return {
    tone: p.batteryLow ? 'warn' : 'ok',
    title: 'Na tomada',
    detail: p.batteryLow ? `bateria de reserva fraca (${volts})` : `bateria de reserva pronta (${volts})`,
    alert: p.batteryLow
      ? 'Bateria de reserva fraca com a estação na tomada: depois de uma falta de luz isso é normal enquanto ela carrega. Se continuar por horas, confira o carregador.'
      : null,
    items: [`Bateria de reserva: ${volts}${p.batteryLow ? ', fraca' : ''}`],
  };
}

export interface SupervisorSummary {
  tone: PowerTone;
  title: string;
  alert: string | null;
  items: string[];
}

const SUPERVISOR_STATES: ReadonlySet<string> = new Set(['ok', 'absent', 'irregular', 'reset']);

/** Lê `sys.wdx`; "off" (firmware sem o supervisor) e valor desconhecido viram null. */
export function parseSupervisorState(v: unknown): SupervisorState | null {
  const s = typeof v === 'string' ? v.trim().toLowerCase() : '';
  return SUPERVISOR_STATES.has(s) ? (s as SupervisorState) : null;
}

/** Bloco "Supervisor externo"; null quando o firmware não manda ou o recurso está desligado. */
export function describeSupervisor(s: StationSupervisor | null | undefined): SupervisorSummary | null {
  if (!s) return null;
  const count =
    s.resets > 0
      ? [`Já reiniciou a estação ${s.resets} ${s.resets === 1 ? 'vez' : 'vezes'} por travamento, desde a instalação.`]
      : [];
  switch (s.state) {
    case 'ok':
      return { tone: 'ok', title: 'Vigiando a estação', alert: null, items: s.resets > 0 ? count : ['Nenhum reinício feito por ele até agora.'] };
    case 'reset':
      return {
        tone: 'warn',
        title: 'Acabou de reiniciar a estação',
        alert: 'O supervisor externo reiniciou a estação há poucos minutos porque ela travou. Ela já voltou a funcionar.',
        items: count,
      };
    case 'irregular':
      return {
        tone: 'warn',
        title: 'Sinal irregular',
        alert: 'O supervisor externo está com sinal irregular: confira os fios entre ele e a estação.',
        items: count,
      };
    case 'absent':
      return s.resets > 0
        ? {
            tone: 'warn',
            title: 'Parou de responder',
            alert: 'O supervisor externo parou de responder: a estação segue funcionando, mas sem essa proteção contra travamentos.',
            items: count,
          }
        : { tone: 'neutral', title: 'Não detectado', alert: null, items: ['A estação funciona normalmente sem ele.'] };
  }
}

/**
 * Estação offline logo depois de uma leitura "na bateria": o silêncio tem explicação provável.
 * Texto cauteloso: a última leitura é o que se sabe, não o que aconteceu depois.
 */
export function offlinePowerHint(telemetry: Pick<TelemetryModel, 'power'> | null | undefined): string | null {
  const p = telemetry?.power;
  if (!p?.armed || p.senseFault || p.source !== 'battery') return null;
  return p.batteryLow
    ? 'Na última leitura ela estava sem tomada e com a bateria fraca: deve estar dormindo e volta sozinha quando a energia voltar.'
    : 'Na última leitura ela estava na bateria, sem tomada: pode ser falta de luz no local, que também derruba a internet.';
}
