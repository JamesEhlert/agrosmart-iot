/**
 * =====================================================================================
 * ARQUIVO: src/features/schedules/model/scheduleOverlap.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * DATA DE CRIAÇÃO: 2026-12-17T20:00:00Z (UTC)
 * VERSÃO: v5.84.0 (SCH-OVERLAP-01)
 * PROPÓSITO: Regra pura que impede duas agendas ATIVAS da mesma estação de regarem ao mesmo
 *            tempo ou "coladas". Sem Firebase aqui, para ser testável.
 *
 * Por que existe: o agendador (Scheduler_Logic) já protege a válvula: se ela está aberta ou
 * reservada, a segunda agenda é PULADA (`skip_code = valve_busy`). Ou seja, duas agendas que se
 * cruzam não alagam nada, mas uma rega some em silêncio. E não basta "não sobrepor": 06:00 por
 * 10 min e outra às 06:10 também perde a segunda, porque o agendador roda uma vez por minuto
 * (pode disparar até ~1 min depois), o comando leva alguns segundos e o fechamento só conta
 * quando a estação confirma. Por isso existe o intervalo mínimo.
 *
 * Regra (a mesma que o servidor vai usar no SCH-OVERLAP-RUN-01):
 *   - escopo: a estação (hoje = 1 válvula);
 *   - só agendas ativas (`isEnabled`);
 *   - janela de cada rega = [início, início + duração + intervalo mínimo);
 *   - duas agendas conflitam se as janelas se cruzam em algum dia da semana, contando a
 *     virada da meia-noite e de domingo para segunda (semana circular);
 *   - a agenda que está sendo editada não conflita com ela mesma (mesmo `id`).
 * Exemplos (intervalo de 5 min): 06:00 por 10 min → a próxima pode começar às 06:15;
 * 06:00 por 30 s → a próxima pode começar às 06:06 (o horário é de minuto em minuto).
 * Dias: 1 = segunda … 7 = domingo (mesma convenção da Scheduler_Logic).
 * =====================================================================================
 */

import { ScheduleModel, WEEKDAYS_LIST, scheduleDurationSeconds } from './schedule.types';

/** Intervalo mínimo entre o FIM de uma rega e o COMEÇO da próxima (segundos). */
export const SCHEDULE_MIN_GAP_S = 300;
export const SCHEDULE_MIN_GAP_MIN = SCHEDULE_MIN_GAP_S / 60;

const DAY_S = 24 * 3600;
const WEEK_S = 7 * DAY_S;

/** O mínimo que a regra precisa saber de uma agenda (o formulário ainda não tem `id` ao criar). */
export type OverlapSchedule = Pick<ScheduleModel, 'time' | 'days' | 'durationMinutes' | 'isEnabled'> &
  Partial<Pick<ScheduleModel, 'id' | 'label' | 'durationSeconds' | 'createdByDemo'>>;

export interface ScheduleClash {
  otherId: string;
  otherLabel: string;
  otherTime: string;
  otherDurationSeconds: number;
  otherByDemo: boolean;
  /** Dias da agenda VERIFICADA em que a rega dela conflita com a outra (1..7, em ordem). */
  days: number[];
}

function minuteOf(hhmm: string): number | null {
  const m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec((hhmm ?? '').trim());
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}

function validDays(days: readonly number[]): number[] {
  return [...new Set(days)].filter((d) => Number.isInteger(d) && d >= 1 && d <= 7).sort((a, b) => a - b);
}

/** Duração usada na regra (nunca menor que 1 s, para uma agenda corrompida não "sumir"). */
function durationOf(s: OverlapSchedule): number {
  return Math.max(1, scheduleDurationSeconds(s));
}

/** Segundos desde segunda 00:00 (horário local da estação). */
function weekStart(day: number, minute: number): number {
  return ((day - 1) * 1440 + minute) * 60;
}

/**
 * As duas regas (início em segundos da semana + duração) conflitam? Semana circular:
 * compara as distâncias "A até B" e "B até A" dando a volta na semana.
 */
export function windowsClash(aStart: number, aDur: number, bStart: number, bDur: number, gapS = SCHEDULE_MIN_GAP_S): boolean {
  const aToB = (((bStart - aStart) % WEEK_S) + WEEK_S) % WEEK_S;
  const bToA = (((aStart - bStart) % WEEK_S) + WEEK_S) % WEEK_S;
  return aToB < aDur + gapS || bToA < bDur + gapS;
}

function sameId(a: OverlapSchedule, b: OverlapSchedule): boolean {
  return Boolean(a.id && b.id && a.id === b.id);
}

/**
 * Conflitos da agenda `candidate` (como ficaria ao salvar) com as `others` ATIVAS.
 * A candidata é sempre tratada como ativa (para o formulário poder mostrar o conflito antes de
 * ativar); quem decide se bloqueia é `checkScheduleSave`.
 */
export function findScheduleClashes(
  candidate: OverlapSchedule,
  others: readonly OverlapSchedule[],
  gapS = SCHEDULE_MIN_GAP_S,
): ScheduleClash[] {
  const cMin = minuteOf(candidate.time);
  const cDays = validDays(candidate.days);
  if (cMin === null || cDays.length === 0) return [];
  const cDur = durationOf(candidate);
  const out: ScheduleClash[] = [];
  for (const o of others) {
    if (!o.isEnabled || sameId(candidate, o)) continue;
    const oMin = minuteOf(o.time);
    const oDays = validDays(o.days);
    if (oMin === null || oDays.length === 0) continue;
    const oDur = durationOf(o);
    const hit = cDays.filter((cd) => oDays.some((od) => windowsClash(weekStart(cd, cMin), cDur, weekStart(od, oMin), oDur, gapS)));
    if (hit.length > 0) {
      out.push({
        otherId: o.id ?? '',
        otherLabel: (o.label ?? '').trim() || 'outra rotina',
        otherTime: o.time,
        otherDurationSeconds: oDur,
        otherByDemo: Boolean(o.createdByDemo),
        days: hit,
      });
    }
  }
  return out;
}

/** Dia (1..7) → nomes das agendas que conflitam naquele dia (para marcar os botões do formulário). */
export function clashesByDay(clashes: readonly ScheduleClash[]): Map<number, string[]> {
  const out = new Map<number, string[]>();
  for (const c of clashes) {
    for (const d of c.days) {
      const list = out.get(d) ?? [];
      list.push(c.otherLabel);
      out.set(d, list);
    }
  }
  return out;
}

function hhmm(minute: number): string {
  return `${String(Math.floor(minute / 60)).padStart(2, '0')}:${String(minute % 60).padStart(2, '0')}`;
}

/**
 * Próximo horário livre (mesmos dias e duração), procurando do horário escolhido para frente,
 * de minuto em minuto, até dar a volta no dia. `null` se nenhum horário serve (dia lotado).
 * O próprio horário conta: se ele já está livre, volta ele mesmo.
 */
export function suggestFreeTime(
  candidate: OverlapSchedule,
  others: readonly OverlapSchedule[],
  gapS = SCHEDULE_MIN_GAP_S,
): string | null {
  const start = minuteOf(candidate.time);
  if (start === null || validDays(candidate.days).length === 0) return null;
  for (let step = 0; step < 1440; step += 1) {
    const time = hhmm((start + step) % 1440);
    if (findScheduleClashes({ ...candidate, time, isEnabled: true }, others, gapS).length === 0) return time;
  }
  return null;
}

export type SaveCheck =
  | { ok: true; clashes: ScheduleClash[] }
  | { ok: false; clashes: ScheduleClash[]; suggestion: string | null };

/**
 * Pode salvar? Agenda PAUSADA sempre pode (vem com os conflitos, para o aviso "para ativar, mude
 * o horário"); agenda ATIVA só sem conflito. `others` pode conter a própria agenda (edição): ela é
 * ignorada pelo `id`.
 */
export function checkScheduleSave(
  candidate: OverlapSchedule,
  others: readonly OverlapSchedule[],
  gapS = SCHEDULE_MIN_GAP_S,
): SaveCheck {
  const clashes = findScheduleClashes(candidate, others, gapS);
  if (!candidate.isEnabled || clashes.length === 0) return { ok: true, clashes };
  return { ok: false, clashes, suggestion: suggestFreeTime(candidate, others, gapS) };
}

export interface BulkClash {
  a: { id: string; label: string };
  b: { id: string; label: string };
}

/**
 * "Ativar todas" (ou ativar uma pelo card): conflitos que existiriam DEPOIS de ativar `targetIds`,
 * envolvendo pelo menos uma delas. Conflitos antigos entre agendas que já estavam ativas não
 * bloqueiam a ativação de outras (não foi ela que os criou). Cada par aparece uma vez.
 */
export function findBulkEnableClashes(
  all: readonly ScheduleModel[],
  targetIds: readonly string[],
  gapS = SCHEDULE_MIN_GAP_S,
): BulkClash[] {
  const targets = new Set(targetIds);
  const after = all.map((s) => (targets.has(s.id) ? { ...s, isEnabled: true } : s));
  const seen = new Set<string>();
  const out: BulkClash[] = [];
  for (const s of after) {
    if (!targets.has(s.id)) continue;
    for (const c of findScheduleClashes(s, after, gapS)) {
      const pair = [s.id, c.otherId].sort().join('|');
      if (seen.has(pair)) continue;
      seen.add(pair);
      out.push({ a: { id: s.id, label: s.label }, b: { id: c.otherId, label: c.otherLabel } });
    }
  }
  return out;
}

function dayShort(d: number): string {
  return (WEEKDAYS_LIST.find((w) => w.day === d)?.short ?? String(d)).toLowerCase();
}

/** "seg, qua" ou "todos os dias". */
export function formatClashDays(days: readonly number[]): string {
  const v = validDays(days);
  return v.length === 7 ? 'todos os dias' : v.map(dayShort).join(', ');
}

/**
 * Quem é o dono da outra agenda, do ponto de vista de quem está salvando: o convidado vê
 * "(do administrador)" nas agendas do titular; o titular vê "(Usuário Teste)" nas de convidado.
 */
function ownerTag(c: ScheduleClash, viewerIsDemo: boolean): string {
  if (viewerIsDemo) return c.otherByDemo ? '' : ' (do administrador)';
  return c.otherByDemo ? ' (Usuário Teste)' : '';
}

/** Frase para a tela. Os nomes vêm entre aspas; o React escapa o texto (nada de HTML). */
export function formatClashMessage(clashes: readonly ScheduleClash[], viewerIsDemo = false, gapS = SCHEDULE_MIN_GAP_S): string {
  if (clashes.length === 0) return '';
  const shown = clashes.slice(0, 3).map((c) => `“${c.otherLabel}”${ownerTag(c, viewerIsDemo)} às ${c.otherTime} (${formatClashDays(c.days)})`);
  const more = clashes.length > 3 ? ` e mais ${clashes.length - 3}` : '';
  return `Conflita com ${shown.join('; ')}${more}. Uma rega precisa terminar pelo menos ${Math.round(gapS / 60)} min antes da outra começar, senão o agendador pula a segunda.`;
}

/** Frase do "Ativar todas" / ativar pelo card. */
export function formatBulkClashMessage(pairs: readonly BulkClash[], gapS = SCHEDULE_MIN_GAP_S): string {
  if (pairs.length === 0) return '';
  const shown = pairs.slice(0, 3).map((p) => `“${p.a.label}” e “${p.b.label}”`);
  const more = pairs.length > 3 ? ` e mais ${pairs.length - 3}` : '';
  return `Nenhuma rotina foi ativada: ${shown.join('; ')}${more} ficariam em conflito (sobrepostas ou com menos de ${Math.round(gapS / 60)} min entre uma e outra). Mude o horário de uma delas antes de ativar.`;
}

/**
 * Erro de validação do próprio site (não do Firebase). Quem chama mostra `message` direto (o
 * `userFacingError` cortaria mensagens longas ou com nomes que parecem técnicos).
 */
export class ScheduleConflictError extends Error {
  readonly code = 'schedule-conflict';
  constructor(
    message: string,
    readonly clashes: ScheduleClash[] = [],
    readonly suggestion: string | null = null,
    readonly pairs: BulkClash[] = [],
  ) {
    super(message);
    this.name = 'ScheduleConflictError';
  }
}

export function isScheduleConflictError(err: unknown): err is ScheduleConflictError {
  return err instanceof ScheduleConflictError || (err as { code?: unknown } | null)?.code === 'schedule-conflict';
}
