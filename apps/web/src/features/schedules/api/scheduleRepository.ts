/**
 * =====================================================================================
 * ARQUIVO: src/features/schedules/api/scheduleRepository.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca (Fase 1C — Decisao Demo So Por Claim)
 * DATA DE ATUALIZAÇÃO: 2026-12-17T20:00:00Z (UTC)
 * VERSÃO: v5.84.0 (agendas sem sobreposição, SCH-OVERLAP-01); v5.57.0 (pausar/ativar todas num lote único); v5.31.0 (Decisao Demo Exclusiva por Claim is_demo + 5 Vagas Transacionais)
 * PROPÓSITO: Repositório CRUD em tempo real para a subcoleção `devices/{deviceId}/schedules`
 *            no Cloud Firestore, compatível com `firestore.rules` v5.30.0+:
 *            - Titular: criação via `addDoc` (limite 100), duração até 15 min e CRUD total;
 *            - Demo: criação via `runTransaction` nas vagas `demo-<sid>-0..4`, duração
 *              até 5 min e edição/pausa/exclusão restritas às agendas da sessão atual.
 * CHANGELOG:
 * - v5.90.0 (WEB-EDIT-CONC-01): a edição confere, numa transação, se a agenda ainda é a mesma de
 *   quando a janela abriu (`base`). Se outro aparelho mudou ou excluiu, nada é gravado e sai um
 *   `ScheduleChangedElsewhereError`. Sem `base` (chamada antiga) grava como antes.
 * - v5.84.0 (SCH-OVERLAP-01): criar, editar, ativar e "Ativar todas" RELEEM as agendas da estação
 *   no Firestore (não confiam na lista da tela, que pode estar velha em outra aba) e recusam com
 *   `ScheduleConflictError` quando a agenda ATIVA ficaria sobreposta ou a menos de 5 min de outra
 *   ativa (regra pura em `model/scheduleOverlap.ts`). Agenda pausada salva mesmo com conflito.
 *   As regras do Firestore não conseguem comparar agendas entre si (não consultam a coleção):
 *   a proteção da válvula no servidor continua sendo o agendador (`valve_busy`), e a validação
 *   no servidor das gravações está no backlog (SCH-OVERLAP-SRV-01).
 * - v5.38.0 (SCH-01): limite do titular 100 → 20 agendas (`OWNER_MAX_SCHEDULES`), contando só
 *   as agendas do titular (as de sessões Demo têm 5 vagas próprias nas regras). Reforço no
 *   servidor planejado na Scheduler_Logic (backlog SCH-01).
 * - v5.31.0:
 *   * Remove import de `isAuthorizedOperatorEmail` e o fallback baseado em e-mail em
 *     `resolveCallerDemoContext()`. O caminho Demo é decidido exclusivamente pela claim
 *     `is_demo === true`; quem não possui a claim segue o caminho do titular (protegido
 *     pelas Security Rules do servidor).
 * - v5.30.0:
 *   * `createDeviceSchedule` da Demo usa `runTransaction` nas 5 vagas `demo-<sid>-0..4`,
 *     valida duração <= 5 min e libera exclusão apenas para agendas da própria sessão.
 * =====================================================================================
 */

import {
  addDoc,
  collection,
  deleteDoc,
  deleteField,
  doc,
  type DocumentData,
  type DocumentReference,
  getDocs,
  getDoc,
  onSnapshot,
  runTransaction,
  Unsubscribe,
  type UpdateData,
  updateDoc,
  writeBatch,
} from 'firebase/firestore';
import { firebaseAuth } from '../../../shared/config/firebase';
import { firestoreDb } from '../../../shared/config/firestore';
import { ScheduleChangedElsewhereError, scheduleDrift } from '../model/scheduleConcurrency';
import {
  parseScheduleFromFirestore,
  toFirestoreSchedulePayload,
  validateScheduleInputDuration,
} from '../model/schedule.schema';
import {
  buildDemoScheduleSlotIds,
  DEMO_MAX_SCHEDULES_PER_SESSION,
  OWNER_MAX_SCHEDULES,
  ScheduleFormInput,
  ScheduleModel,
} from '../model/schedule.types';
import {
  ScheduleConflictError,
  checkScheduleSave,
  findBulkEnableClashes,
  formatBulkClashMessage,
  formatClashMessage,
} from '../model/scheduleOverlap';

/** Limite de agendamentos do titular por estação (v5.38.0: 20). */
export const MAX_SCHEDULES_PER_DEVICE = OWNER_MAX_SCHEDULES;

/**
 * Resolve o contexto de sessão Demo exclusivamente a partir da claim assinada
 * `is_demo === true` no ID token Firebase. Sem essa claim, segue o caminho do titular
 * (as Security Rules do Firestore garantem a autorização no servidor).
 */
async function resolveCallerDemoContext(): Promise<{
  isDemo: boolean;
  demoSid: string | null;
}> {
  const currentUser = firebaseAuth.currentUser;
  if (!currentUser) {
    throw new Error('Usuário não autenticado.');
  }
  try {
    const tokenRes = await currentUser.getIdTokenResult();
    const claims = tokenRes.claims ?? {};
    if (claims.is_demo === true) {
      const sid = typeof claims.demo_sid === 'string' ? claims.demo_sid.trim() : '';
      return { isDemo: true, demoSid: sid || null };
    }
  } catch {
    // Sem claim confirmada: segue caminho do titular; regras do Firestore decidem no servidor
  }
  return { isDemo: false, demoSid: null };
}

function isOwnedByCurrentDemoSession(
  data: Record<string, unknown> | null | undefined,
  demoSid: string | null,
): boolean {
  return Boolean(
    demoSid &&
      data?.created_by_demo === true &&
      typeof data?.demo_session_id === 'string' &&
      data.demo_session_id === demoSid,
  );
}

/** v5.84.0: agendas da estação como estão AGORA no Firestore (titular e convidado podem ler a lista). */
async function readStationSchedules(deviceId: string): Promise<ScheduleModel[]> {
  const snap = await getDocs(collection(firestoreDb, 'devices', deviceId, 'schedules'));
  return snap.docs.map((d) => parseScheduleFromFirestore(d.data() as Record<string, unknown>, d.id));
}

/**
 * v5.84.0 (SCH-OVERLAP-01): recusa gravar uma agenda ATIVA que conflita com outra ativa. A
 * candidata é montada do MESMO payload que vai para o Firestore (mesma leitura de dias e duração).
 */
function assertNoScheduleClash(
  payload: Record<string, unknown>,
  scheduleId: string,
  current: readonly ScheduleModel[],
  isDemo: boolean,
): void {
  const candidate = parseScheduleFromFirestore(payload, scheduleId);
  const check = checkScheduleSave(candidate, current);
  if (!check.ok) {
    throw new ScheduleConflictError(formatClashMessage(check.clashes, isDemo), check.clashes, check.suggestion);
  }
}

/**
 * Escuta em tempo real a lista de agendamentos da estação, ordenando por horário (`HH:mm`).
 */
export function subscribeToDeviceSchedules(
  deviceId: string,
  onData: (schedules: ScheduleModel[]) => void,
  onError?: (err: Error) => void,
): Unsubscribe {
  const colRef = collection(firestoreDb, 'devices', deviceId, 'schedules');

  return onSnapshot(
    colRef,
    (snapshot) => {
      const list = snapshot.docs
        .map((docSnap) => parseScheduleFromFirestore(docSnap.data(), docSnap.id))
        .sort((a, b) => a.time.localeCompare(b.time));
      onData(list);
    },
    (err) => {
      if (onError) onError(err);
    },
  );
}

/**
 * Cria um novo agendamento no Firestore:
 * - Titular: valida limite de 100 rotinas e grava com `addDoc`;
 * - Demo: valida duração <= 5 min e usa `runTransaction` para ocupar a primeira vaga
 *   livre entre `demo-<sid>-0..4` (compatível com `firestore.rules` v5.30.0+).
 */
export async function createDeviceSchedule(
  deviceId: string,
  input: ScheduleFormInput,
): Promise<string> {
  const { isDemo, demoSid } = await resolveCallerDemoContext();

  validateScheduleInputDuration(input, isDemo);

  if (isDemo) {
    if (!demoSid) {
      throw new Error(
        'Sessão de Usuário Teste sem identificador válido. Refaça o login com um código ativo.',
      );
    }

    const payload = toFirestoreSchedulePayload({
      ...input,
      createdByDemo: true,
      demoSessionId: demoSid,
    });
    // v5.84.0: o convidado conta contra TODAS as agendas ativas da estação (nunca derruba a do jardim)
    assertNoScheduleClash(payload, '', await readStationSchedules(deviceId), true);

    const slotIds = buildDemoScheduleSlotIds(demoSid);
    const slotRefs = slotIds.map((slotId) =>
      doc(firestoreDb, 'devices', deviceId, 'schedules', slotId),
    );

    return runTransaction(firestoreDb, async (tx) => {
      // Lê todas as 5 vagas estritamente ANTES de qualquer escrita na transação
      const snapshots = await Promise.all(slotRefs.map((ref) => tx.get(ref)));
      const freeIndex = snapshots.findIndex((snap) => !snap.exists());

      if (freeIndex === -1) {
        throw new Error(
          `Modo Usuário Teste: limite de ${DEMO_MAX_SCHEDULES_PER_SESSION} agendamentos por sessão atingido. Exclua um dos seus agendamentos para criar outro.`,
        );
      }

      tx.set(slotRefs[freeIndex], payload);
      return slotIds[freeIndex];
    });
  }

  const colRef = collection(firestoreDb, 'devices', deviceId, 'schedules');

  // Conta só as agendas do titular (poucos documentos: no máximo ~25 leituras).
  const existing = await getDocs(colRef);
  const ownerCount = existing.docs.filter((d) => d.data()?.created_by_demo !== true).length;
  if (ownerCount >= MAX_SCHEDULES_PER_DEVICE) {
    throw new Error(
      `Limite de ${MAX_SCHEDULES_PER_DEVICE} agendamentos atingido nesta estação. Exclua ou reaproveite uma rotina para criar outra.`,
    );
  }

  const payload = toFirestoreSchedulePayload({
    ...input,
    createdByDemo: input.createdByDemo,
    demoSessionId: input.demoSessionId,
  });
  assertNoScheduleClash(
    payload,
    '',
    existing.docs.map((d) => parseScheduleFromFirestore(d.data() as Record<string, unknown>, d.id)),
    false,
  );
  const docRef = await addDoc(colRef, payload);
  return docRef.id;
}

/**
 * Atualiza um agendamento existente respeitando as chaves da regra `firestore.rules` (v5.30.0+).
 * No Modo Usuário Teste, permite editar apenas rotinas criadas pela própria sessão atual
 * e com duração máxima de 5 minutos.
 */
export async function updateDeviceSchedule(
  deviceId: string,
  scheduleId: string,
  input: ScheduleFormInput,
  /** v5.90.0 (WEB-EDIT-CONC-01): a agenda como estava quando a janela de edição abriu. */
  base?: ScheduleModel,
): Promise<void> {
  if (!scheduleId.trim()) {
    throw new Error('Identificador do agendamento inválido.');
  }
  const docRef = doc(firestoreDb, 'devices', deviceId, 'schedules', scheduleId);
  const { isDemo, demoSid } = await resolveCallerDemoContext();

  validateScheduleInputDuration(input, isDemo);

  if (isDemo) {
    if (!demoSid) {
      throw new Error('Sessão de Usuário Teste inválida para edição.');
    }
    const snap = await getDoc(docRef);
    const data = snap.exists() ? (snap.data() as Record<string, unknown>) : null;
    if (!isOwnedByCurrentDemoSession(data, demoSid)) {
      throw new Error(
        'Modo Usuário Teste: Apenas agendamentos criados nesta sessão atual podem ser editados. Crie um novo agendamento para testar!',
      );
    }

    const payload = toFirestoreSchedulePayload({
      ...input,
      createdByDemo: true,
      demoSessionId: demoSid,
    });
    assertNoScheduleClash(payload, scheduleId, await readStationSchedules(deviceId), true);
    await writeScheduleUpdate(docRef, scheduleId, { ...payload, ...dropStaleSeconds(payload) }, base);
    return;
  }

  const payload = toFirestoreSchedulePayload({
    ...input,
    createdByDemo: false,
    demoSessionId: null,
  });
  assertNoScheduleClash(payload, scheduleId, await readStationSchedules(deviceId), false);
  await writeScheduleUpdate(
    docRef,
    scheduleId,
    { ...payload, ...dropStaleSeconds(payload), created_by_demo: false, demo_session_id: '' },
    base,
  );
}

/**
 * v5.90.0 (WEB-EDIT-CONC-01): grava a edição. Com `base`, lê o documento DENTRO de uma transação e
 * só grava se ele ainda for igual ao que a pessoa abriu; o Firestore repete a função se o documento
 * mudar no meio, então a comparação sempre vale para o que será sobrescrito. Sem `base`, grava direto.
 */
async function writeScheduleUpdate(
  docRef: DocumentReference,
  scheduleId: string,
  data: UpdateData<DocumentData>,
  base: ScheduleModel | undefined,
): Promise<void> {
  if (!base) {
    await updateDoc(docRef, data);
    return;
  }
  await runTransaction(firestoreDb, async (tx) => {
    const snap = await tx.get(docRef);
    if (!snap.exists()) throw new ScheduleChangedElsewhereError('deleted');
    const current = parseScheduleFromFirestore(snap.data() as Record<string, unknown>, scheduleId);
    const changed = scheduleDrift(base, current);
    if (changed.length > 0) throw new ScheduleChangedElsewhereError('changed', changed, current);
    tx.update(docRef, data);
  });
}

/**
 * v5.78.0: uma edição só em minutos (chamada antiga) apaga o `duration_s` que já estava no
 * documento; senão o `updateDoc` manteria segundos velhos e a regra v5.36.0 recusaria o par.
 */
function dropStaleSeconds(payload: { duration_s?: number }): Record<string, ReturnType<typeof deleteField>> {
  return payload.duration_s === undefined ? { duration_s: deleteField() } : {};
}

/**
 * Alterna rapidamente o status Ativo/Pausado (`enabled`) de um agendamento.
 * No Modo Usuário Teste, permite alternar apenas agendamentos da própria sessão atual.
 */
export async function toggleDeviceScheduleEnabled(
  deviceId: string,
  scheduleId: string,
  enabled: boolean,
): Promise<void> {
  const docRef = doc(firestoreDb, 'devices', deviceId, 'schedules', scheduleId);
  const { isDemo, demoSid } = await resolveCallerDemoContext();

  if (isDemo) {
    const snap = await getDoc(docRef);
    const data = snap.exists() ? (snap.data() as Record<string, unknown>) : null;
    if (!isOwnedByCurrentDemoSession(data, demoSid)) {
      throw new Error(
        'Modo Usuário Teste: Apenas agendamentos criados nesta sessão atual podem ser ativados ou pausados.',
      );
    }
  }

  // v5.84.0 (SCH-OVERLAP-01): pausar nunca cria conflito; ativar confere antes.
  if (enabled) await assertCanEnable(deviceId, scheduleId, isDemo);
  await updateDoc(docRef, { enabled: Boolean(enabled) });
}

/** v5.84.0: ativar uma agenda pausada só se ela não conflitar com as ativas. */
async function assertCanEnable(deviceId: string, scheduleId: string, isDemo: boolean): Promise<void> {
  const current = await readStationSchedules(deviceId);
  const sched = current.find((s) => s.id === scheduleId);
  if (!sched) return; // não existe mais: a gravação falha sozinha ("not-found")
  const check = checkScheduleSave({ ...sched, isEnabled: true }, current);
  if (!check.ok) {
    throw new ScheduleConflictError(
      `Não dá para ativar “${sched.label}”. ${formatClashMessage(check.clashes, isDemo)}`,
      check.clashes,
      check.suggestion,
    );
  }
}

/** v5.57.0: limite de operações por lote do Firestore (500), com folga. */
export const SCHEDULE_BATCH_MAX = 450;

/**
 * v5.57.0 — "Pausar todas" / "Ativar todas" numa gravação única (writeBatch): ou todas mudam,
 * ou nenhuma. Antes eram N gravações em sequência (no teste de 03/12 o convidado viu "12
 * pausadas e 1 ativa" por ~30 s). Sem leitura prévia: quem decide a permissão de cada
 * documento são as Security Rules no servidor (a tela já filtra só o que o usuário pode
 * editar; se uma única regra recusar, o lote inteiro é recusado).
 */
export async function setDeviceSchedulesEnabled(
  deviceId: string,
  scheduleIds: readonly string[],
  enabled: boolean,
): Promise<number> {
  const ids = [...new Set(scheduleIds)].filter(Boolean);
  if (ids.length === 0) return 0;
  if (ids.length > SCHEDULE_BATCH_MAX) {
    throw new Error(`Muitas rotinas de uma vez (${ids.length}); o limite é ${SCHEDULE_BATCH_MAX}.`);
  }
  if (enabled) {
    // v5.84.0 (SCH-OVERLAP-01): tudo ou nada; se alguma ficaria em conflito, nenhuma é ativada.
    const pairs = findBulkEnableClashes(await readStationSchedules(deviceId), ids);
    if (pairs.length > 0) throw new ScheduleConflictError(formatBulkClashMessage(pairs), [], null, pairs);
  }
  const batch = writeBatch(firestoreDb);
  for (const id of ids) {
    batch.update(doc(firestoreDb, 'devices', deviceId, 'schedules', id), { enabled: Boolean(enabled) });
  }
  await batch.commit();
  return ids.length;
}

/**
 * Remove permanentemente um agendamento da subcoleção `schedules`:
 * - Titular: pode excluir qualquer agendamento da estação;
 * - Demo: pode excluir apenas agendamentos criados pela própria sessão ativa (Rules v5.30.0+).
 */
export async function deleteDeviceSchedule(
  deviceId: string,
  scheduleId: string,
): Promise<void> {
  if (!scheduleId.trim()) {
    throw new Error('Identificador do agendamento inválido.');
  }
  const docRef = doc(firestoreDb, 'devices', deviceId, 'schedules', scheduleId);
  const { isDemo, demoSid } = await resolveCallerDemoContext();

  if (isDemo) {
    if (!demoSid) {
      throw new Error('Sessão de Usuário Teste inválida para exclusão.');
    }
    const snap = await getDoc(docRef);
    const data = snap.exists() ? (snap.data() as Record<string, unknown>) : null;
    if (!isOwnedByCurrentDemoSession(data, demoSid)) {
      throw new Error(
        'Modo Usuário Teste: Apenas agendamentos criados nesta sessão atual podem ser excluídos.',
      );
    }
    await deleteDoc(docRef);
    return;
  }

  await deleteDoc(docRef);
}
