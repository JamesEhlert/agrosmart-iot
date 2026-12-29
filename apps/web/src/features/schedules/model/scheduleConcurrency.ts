/**
 * ARQUIVO: src/features/schedules/model/scheduleConcurrency.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.90.0 (WEB-EDIT-CONC-01)
 * PROPÓSITO: Edição da mesma agenda em dois aparelhos. Antes o último a salvar vencia calado: quem
 *            abriu a agenda mais cedo gravava por cima do que o outro aparelho tinha mudado, sem
 *            ver a mudança. Aqui fica a comparação pura entre a agenda como estava quando a janela
 *            abriu e a agenda como está agora no Firestore.
 *
 * Só o que a pessoa vê e edita entra na comparação (nome, horário, dias, duração e ativa/pausada).
 * Não é trava de segurança: quem protege a válvula é o agendador no servidor. É proteção contra
 * perda calada de uma alteração.
 */
import { scheduleDurationSeconds, type ScheduleModel } from './schedule.types';

export type ScheduleDriftField = 'label' | 'time' | 'days' | 'duration' | 'enabled';

const FIELD_LABEL: Record<ScheduleDriftField, string> = {
  label: 'o nome',
  time: 'o horário',
  days: 'os dias',
  duration: 'a duração',
  enabled: 'ativa ou pausada',
};

type Comparable = Pick<ScheduleModel, 'label' | 'time' | 'days' | 'durationMinutes' | 'durationSeconds' | 'isEnabled'>;

const sortedDays = (days: readonly number[]) => [...new Set(days)].sort((a, b) => a - b).join(',');

/** Campos que diferem entre a agenda de quando a janela abriu (`base`) e a de agora (`current`). */
export function scheduleDrift(base: Comparable, current: Comparable): ScheduleDriftField[] {
  const changed: ScheduleDriftField[] = [];
  if (base.label.trim() !== current.label.trim()) changed.push('label');
  if (base.time !== current.time) changed.push('time');
  if (sortedDays(base.days) !== sortedDays(current.days)) changed.push('days');
  if (scheduleDurationSeconds(base) !== scheduleDurationSeconds(current)) changed.push('duration');
  if (base.isEnabled !== current.isEnabled) changed.push('enabled');
  return changed;
}

/** "o horário e os dias", "o nome, o horário e a duração". */
export function formatDriftFields(fields: readonly ScheduleDriftField[]): string {
  const names = fields.map((f) => FIELD_LABEL[f]);
  if (names.length <= 1) return names[0] ?? '';
  return `${names.slice(0, -1).join(', ')} e ${names[names.length - 1]}`;
}

/**
 * Erro do próprio site (não do Firebase): a agenda mudou ou foi excluída em outro aparelho depois
 * que a janela de edição abriu. Nada foi gravado. Quem chama mostra `message` direto.
 */
export class ScheduleChangedElsewhereError extends Error {
  readonly code = 'schedule-changed-elsewhere';
  constructor(
    readonly kind: 'changed' | 'deleted',
    readonly changed: ScheduleDriftField[] = [],
    /** A agenda como está agora (para a pessoa decidir e, se quiser, salvar por cima sabendo). */
    readonly current: ScheduleModel | null = null,
  ) {
    super(
      kind === 'deleted'
        ? 'Esta rotina foi excluída em outro aparelho enquanto você editava. Nada foi gravado. Feche esta janela; para tê-la de volta, crie uma rotina nova.'
        : `Esta rotina foi alterada em outro aparelho enquanto você editava (mudou ${formatDriftFields(changed)}). Nada foi gravado. Feche para ver como ela ficou, ou salve de novo para gravar os seus valores por cima.`,
    );
    this.name = 'ScheduleChangedElsewhereError';
  }
}

export function isScheduleChangedElsewhereError(err: unknown): err is ScheduleChangedElsewhereError {
  return (
    err instanceof ScheduleChangedElsewhereError ||
    (err as { code?: unknown } | null)?.code === 'schedule-changed-elsewhere'
  );
}
