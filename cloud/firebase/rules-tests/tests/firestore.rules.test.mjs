// =====================================================================================
// ARQUIVO: tests/firestore.rules.test.mjs
// PROJETO: AgroSmart Precision IoT V5 — testes das Security Rules do Firestore
// DATA: 2026-11-23 (UTC) — Fase 3D | 2026-11-24: R40–R50 (exclusao de logs, regras v5.32.0) | 2026-12-11: R57–R60 (agenda em segundos, regras v5.36.0) | 2026-12-17: R61 (limite conhecido das agendas sobrepostas, web 5.84.0) | 2026-12-17: R62–R67 (agua: water_daily, regras v5.37.0)
// COMO RODAR: firebase emulators:exec --only firestore "node --test tests/"
//             (a variavel RULES_FILE escolhe o arquivo de regras; padrao: firestore.rules)
// Nenhum dado real e usado: projeto "demo-agrosmart-rules", so no emulador local.
// =====================================================================================
import { test, before, after } from 'node:test';
import { readFileSync } from 'node:fs';
import { initializeTestEnvironment, assertFails, assertSucceeds } from '@firebase/rules-unit-testing';
import { doc, getDoc, getDocs, setDoc, updateDoc, deleteDoc, collection, writeBatch, Timestamp } from 'firebase/firestore';

const RULES = process.env.RULES_FILE || 'firestore.rules';
const DEV = 'DEV1';
const OWNER_UID = 'ownerUid0001';
// E-mail do titular lido do proprio arquivo de regras (nao fica repetido no teste).
const OWNER_EMAIL = (readFileSync(RULES, 'utf8').match(/email\.lower\(\) == '([^']+)'/) || [])[1];
// repo 1.0.2: a regra compara email.lower() com este valor; se ele tiver maiusculas, nenhum token
// do titular passa e os testes positivos falham sem explicar o motivo. Falha cedo e com a causa.
if (!OWNER_EMAIL || OWNER_EMAIL !== OWNER_EMAIL.toLowerCase()) {
  throw new Error(`e-mail do titular nas regras ausente ou com maiusculas (${OWNER_EMAIL ? 'valor com maiusculas' : 'nao encontrado'}): a comparacao usa .lower()`);
}
const DEMO_UID = 'demoUid0001';
const SID = 'sess-abcdef-123';
const now = Math.floor(Date.now() / 1000);
let env;

const owner = () => env.authenticatedContext(OWNER_UID, { email: OWNER_EMAIL, email_verified: true }).firestore();
const ownerUnverified = () => env.authenticatedContext(OWNER_UID, { email: OWNER_EMAIL, email_verified: false }).firestore();
const intruder = () => env.authenticatedContext('evilUid0001', { email: 'evil@example.com', email_verified: true }).firestore();
const demo = (sid = SID) => env.authenticatedContext(DEMO_UID, { is_demo: true, demo_sid: sid, demo_device_id: DEV }).firestore();
const anon = () => env.unauthenticatedContext().firestore();
const p = (rest = '') => `devices/${DEV}${rest}`;

const sched = (extra = {}) => ({ label: 'Teste', time: '06:00', days: [1, 3], duration_minutes: 5, enabled: true, ...extra });
const demoSched = (extra = {}) => sched({ created_by_demo: true, demo_session_id: SID, ...extra });

before(async () => {
  env = await initializeTestEnvironment({
    projectId: 'demo-agrosmart-rules',
    firestore: { rules: readFileSync(RULES, 'utf8') },
  });
  await env.withSecurityRulesDisabled(async (ctx) => {
    const db = ctx.firestore();
    await setDoc(doc(db, p()), { device_id: DEV, owner_uid: OWNER_UID, settings: { device_name: 'Estacao', manual_valve_duration: 5 }, state: { valve_open: false } });
    await setDoc(doc(db, p('/private/demo_auth')), { pass_claimed: true, expires_epoch: now + 3600, session_id: SID });
    await setDoc(doc(db, p('/demo_view/current')), { connection_state: 'online' });
    await setDoc(doc(db, p('/commands/app-demo-on')), { requested_action: 'on', requested_by: { user_id: DEMO_UID, kind: 'demo' } });
    await setDoc(doc(db, p('/commands/app-owner-on')), { requested_action: 'on', requested_by: { user_id: OWNER_UID, kind: 'owner' } });
    await setDoc(doc(db, p('/commands/ota-1')), { requested_action: 'ota', requested_by: { user_id: DEMO_UID }, ota: { s3_key: 'x' } });
    await setDoc(doc(db, p('/commands/t3c041703')), { origin: 'unregistered', unregistered: true, status: 'done' });
    await setDoc(doc(db, p('/history/h1')), { type: 'command_execution', message: 'ok' });
    // v5.32.0: registros para os testes de exclusao
    const daysAgo = (d) => Timestamp.fromMillis(Date.now() - d * 86400000);
    for (const id of ['del-1', 'del-2', 'del-3', 'del-demo', 'del-intr', 'del-anon', 'del-upd']) {
      await setDoc(doc(db, p(`/history/${id}`)), { type: 'command_execution', source: 'manual', message: 'x', timestamp: daysAgo(1) });
    }
    for (let i = 0; i < 60; i += 1) {
      await setDoc(doc(db, p(`/history/lote-${i}`)), { type: 'command_execution', source: 'manual', message: 'x', timestamp: daysAgo(40) });
    }
    await setDoc(doc(db, p('/history/sec-novo')), { type: 'security_alert', source: 'unregistered', event_code: 'CMD_UNREGISTERED', message: 'alerta', timestamp: daysAgo(2) });
    await setDoc(doc(db, p('/history/sec-unreg-novo')), { type: 'command_execution', source: 'unregistered', message: 'alerta', timestamp: daysAgo(5) });
    await setDoc(doc(db, p('/history/sec-sem-data')), { type: 'security_alert', message: 'alerta sem data' });
    await setDoc(doc(db, p('/history/sec-velho')), { type: 'security_alert', source: 'unregistered', message: 'alerta antigo', timestamp: daysAgo(40) });
    await setDoc(doc(db, p('/history/lote-sec')), { type: 'security_alert', message: 'alerta no lote', timestamp: daysAgo(3) });
    await setDoc(doc(db, p('/schedules/owner-s1')), sched());
    await setDoc(doc(db, `users/${DEMO_UID}`), { uid: DEMO_UID });
    await setDoc(doc(db, 'outra_colecao/x'), { a: 1 });
    // v5.37.0 (WEB-WATER-01): total diario de agua e uma calibracao com nota (como a nuvem grava)
    await setDoc(doc(db, p('/water_daily/2026-12-17')), { schema: 1, irrigations: 2, open_seconds: 120, liters_est_total: 12, avoided_l: { soil_wet: 6 }, avoided_count: 1 });
    await setDoc(doc(db, p('/flow_calibrations/cal-20261212T0152Z')), { flow_lpm: 6, method: 'provisorio', notes: 'nota do titular' });
  });
});

after(async () => { if (env) await env.cleanup(); });

// ---------- Documento da estacao ----------
test('R01 anonimo nao le a estacao', () => assertFails(getDoc(doc(anon(), p()))));
test('R02 titular le a estacao', () => assertSucceeds(getDoc(doc(owner(), p()))));
test('R03 titular com e-mail NAO verificado nao le', () => assertFails(getDoc(doc(ownerUnverified(), p()))));
test('R04 outro usuario logado nao le', () => assertFails(getDoc(doc(intruder(), p()))));
test('R05 Demo nao le o documento mestre (so a projecao)', () => assertFails(getDoc(doc(demo(), p()))));
test('R06 titular altera settings dentro da faixa', () => assertSucceeds(updateDoc(doc(owner(), p()), { 'settings.manual_valve_duration': 10 })));
test('R07 titular NAO grava settings fora da faixa (99 min)', () => assertFails(updateDoc(doc(owner(), p()), { 'settings.manual_valve_duration': 99 })));
test('R08 titular NAO altera o estado da valvula pelo cliente', () => assertFails(updateDoc(doc(owner(), p()), { 'state.valve_open': true })));
test('R09 titular NAO troca o owner_uid', () => assertFails(updateDoc(doc(owner(), p()), { owner_uid: 'outro' })));
test('R10 ninguem apaga a estacao pelo cliente', () => assertFails(deleteDoc(doc(owner(), p()))));

// ---------- Backend-only e projecao Demo ----------
test('R11 titular NAO le private/demo_auth', () => assertFails(getDoc(doc(owner(), p('/private/demo_auth')))));
test('R12 Demo NAO le private/demo_auth', () => assertFails(getDoc(doc(demo(), p('/private/demo_auth')))));
test('R13 Demo ativa le demo_view/current', () => assertSucceeds(getDoc(doc(demo(), p('/demo_view/current')))));
test('R14 Demo com sessao errada NAO le demo_view', () => assertFails(getDoc(doc(demo('sess-ERRADA-999'), p('/demo_view/current')))));
test('R15 ninguem escreve demo_view pelo cliente', () => assertFails(setDoc(doc(owner(), p('/demo_view/current')), { x: 1 })));

// ---------- Comandos ----------
test('R16 Demo le o PROPRIO comando on/off', () => assertSucceeds(getDoc(doc(demo(), p('/commands/app-demo-on')))));
test('R17 [NOVO v5.31] Demo NAO le comando do titular', () => assertFails(getDoc(doc(demo(), p('/commands/app-owner-on')))));
test('R18 Demo NAO le comando OTA', () => assertFails(getDoc(doc(demo(), p('/commands/ota-1')))));
test('R19 [NOVO v5.31] Demo NAO le comando sem requested_action (nao registrado)', () => assertFails(getDoc(doc(demo(), p('/commands/t3c041703')))));
test('R20 Demo NAO lista comandos', () => assertFails(getDocs(collection(demo(), p('/commands')))));
test('R21 titular lista comandos', () => assertSucceeds(getDocs(collection(owner(), p('/commands')))));
test('R22 ninguem cria comando pelo cliente (so a Lambda)', () => assertFails(setDoc(doc(owner(), p('/commands/fake')), { requested_action: 'on' })));

// ---------- Historico ----------
test('R23 titular le o historico', () => assertSucceeds(getDoc(doc(owner(), p('/history/h1')))));
test('R24 Demo ativa le o historico', () => assertSucceeds(getDoc(doc(demo(), p('/history/h1')))));
test('R25 outro usuario NAO le o historico', () => assertFails(getDoc(doc(intruder(), p('/history/h1')))));
test('R26 ninguem grava historico pelo cliente', () => assertFails(setDoc(doc(owner(), p('/history/fake')), { message: 'forjado' })));

// ---------- Agendas ----------
test('R27 Demo cria agenda no slot da propria sessao (5 min)', () => assertSucceeds(setDoc(doc(demo(), p(`/schedules/demo-${SID}-0`)), demoSched())));
test('R28 Demo NAO cria agenda de 6 min', () => assertFails(setDoc(doc(demo(), p(`/schedules/demo-${SID}-1`)), demoSched({ duration_minutes: 6 }))));
test('R29 Demo NAO cria agenda fora dos 5 slots', () => assertFails(setDoc(doc(demo(), p('/schedules/qualquer-id')), demoSched())));
test('R30 Demo NAO cria agenda sem marcar a sessao', () => assertFails(setDoc(doc(demo(), p(`/schedules/demo-${SID}-2`)), sched())));
test('R31 Demo NAO altera agenda do titular', () => assertFails(updateDoc(doc(demo(), p('/schedules/owner-s1')), { enabled: false })));
test('R32 titular cria agenda de 15 min', () => assertSucceeds(setDoc(doc(owner(), p('/schedules/owner-s2')), sched({ duration_minutes: 15 }))));
test('R33 titular NAO cria agenda de 16 min', () => assertFails(setDoc(doc(owner(), p('/schedules/owner-s3')), sched({ duration_minutes: 16 }))));
test('R34 outro usuario NAO le agendas', () => assertFails(getDoc(doc(intruder(), p('/schedules/owner-s1')))));

// ---------- Usuarios e padrao ----------
test('R35 titular cria o proprio perfil como customer', () => assertSucceeds(setDoc(doc(owner(), `users/${OWNER_UID}`), { uid: OWNER_UID, role: 'customer' })));
test('R36 titular NAO se promove a admin', () => assertFails(setDoc(doc(owner(), `users/${OWNER_UID}`), { uid: OWNER_UID, role: 'admin' })));
test('R37 Demo le o proprio perfil', () => assertSucceeds(getDoc(doc(demo(), `users/${DEMO_UID}`))));
test('R38 Demo NAO escreve o proprio perfil', () => assertFails(setDoc(doc(demo(), `users/${DEMO_UID}`), { uid: DEMO_UID, role: 'customer' })));
test('R39 colecao nao prevista: negado por padrao', () => assertFails(getDoc(doc(owner(), 'outra_colecao/x'))));

// ---------- v5.32.0: exclusao de logs do historico ----------
test('R40 [NOVO v5.32] titular EXCLUI um log comum', () => assertSucceeds(deleteDoc(doc(owner(), p('/history/del-1')))));
test('R41 [NOVO v5.32] Demo NAO exclui log', () => assertFails(deleteDoc(doc(demo(), p('/history/del-demo')))));
test('R42 [NOVO v5.32] outro usuario NAO exclui log', () => assertFails(deleteDoc(doc(intruder(), p('/history/del-intr')))));
test('R43 [NOVO v5.32] anonimo NAO exclui log', () => assertFails(deleteDoc(doc(anon(), p('/history/del-anon')))));
test('R44 [NOVO v5.32] titular continua SEM editar log', () => assertFails(updateDoc(doc(owner(), p('/history/del-upd')), { message: 'forjado' })));
test('R45 [NOVO v5.32] alerta de seguranca de 2 dias e PROTEGIDO', () => assertFails(deleteDoc(doc(owner(), p('/history/sec-novo')))));
test('R46 [NOVO v5.32] comando nao registrado de 5 dias e PROTEGIDO', () => assertFails(deleteDoc(doc(owner(), p('/history/sec-unreg-novo')))));
test('R47 [NOVO v5.32] alerta sem data e PROTEGIDO', () => assertFails(deleteDoc(doc(owner(), p('/history/sec-sem-data')))));
test('R48 [NOVO v5.32] alerta com mais de 30 dias pode ser excluido', () => assertSucceeds(deleteDoc(doc(owner(), p('/history/sec-velho')))));
// O lote e os documentos precisam usar a MESMA instancia do Firestore (uma conexao so).
test('R49 [NOVO v5.32] titular exclui 60 logs num lote so (limite de leituras das regras)', () => {
  const db = owner();
  const b = writeBatch(db);
  for (let i = 0; i < 60; i += 1) b.delete(doc(db, p(`/history/lote-${i}`)));
  return assertSucceeds(b.commit());
});
test('R50 [NOVO v5.32] lote com alerta recente e recusado inteiro', () => {
  const db = owner();
  const b = writeBatch(db);
  b.delete(doc(db, p('/history/del-2')));
  b.delete(doc(db, p('/history/lote-sec')));
  return assertFails(b.commit());
});
test('R51 [NOVO v5.32] ninguem exclui comando pelo cliente', () => assertFails(deleteDoc(doc(owner(), p('/commands/app-owner-on')))));

// ---------- web 5.73.0 (UX-06): tempo padrao da rega manual em segundos ----------
test('R52 [NOVO web 5.73] titular grava o tempo padrao em segundos (45 s) junto com os minutos', () =>
  assertSucceeds(updateDoc(doc(owner(), p()), { 'settings.manual_valve_duration_s': 45, 'settings.manual_valve_duration': 1 })));
test('R53 [NOVO web 5.73] segundos fora da faixa 10..900 ou nao inteiros sao recusados', async () => {
  await assertFails(updateDoc(doc(owner(), p()), { 'settings.manual_valve_duration_s': 9 }));
  await assertFails(updateDoc(doc(owner(), p()), { 'settings.manual_valve_duration_s': 901 }));
  await assertFails(updateDoc(doc(owner(), p()), { 'settings.manual_valve_duration_s': 12.5 }));
  await assertFails(updateDoc(doc(owner(), p()), { 'settings.manual_valve_duration_s': '45' }));
});
test('R54 [NOVO web 5.73] Demo e intruso NAO gravam o tempo padrao', async () => {
  await assertFails(updateDoc(doc(demo(), p()), { 'settings.manual_valve_duration_s': 30 }));
  await assertFails(updateDoc(doc(intruder(), p()), { 'settings.manual_valve_duration_s': 30 }));
});

// ---------- web 5.73.0 (UX-10): nome do local da estacao (previsao do tempo) ----------
test('R55 [NOVO web 5.73] titular grava o nome do local (texto ate 60) e pode limpar', async () => {
  await assertSucceeds(updateDoc(doc(owner(), p()), { 'settings.location_label': 'Cidade Exemplo, RS' }));
  await assertSucceeds(updateDoc(doc(owner(), p()), { 'settings.location_label': '' }));
  await assertFails(updateDoc(doc(owner(), p()), { 'settings.location_label': 'x'.repeat(61) }));
  await assertFails(updateDoc(doc(owner(), p()), { 'settings.location_label': 42 }));
});
test('R56 [NOVO web 5.73] Demo e intruso NAO gravam o nome do local', async () => {
  await assertFails(updateDoc(doc(demo(), p()), { 'settings.location_label': 'Outro lugar' }));
  await assertFails(updateDoc(doc(intruder(), p()), { 'settings.location_label': 'Outro lugar' }));
});

// ---------- web 5.78.0 / regras v5.36.0 (SCH-DUR-S-01): duracao da agenda em segundos ----------
test('R57 [NOVO regras 5.36] titular cria agenda de 30 s (minutos = 1, arredondado para cima) e de 15 min', async () => {
  await assertSucceeds(setDoc(doc(owner(), p('/schedules/owner-s30')), sched({ duration_s: 30, duration_minutes: 1 })));
  await assertSucceeds(setDoc(doc(owner(), p('/schedules/owner-s90')), sched({ duration_s: 90, duration_minutes: 2 })));
  await assertSucceeds(setDoc(doc(owner(), p('/schedules/owner-s900')), sched({ duration_s: 900, duration_minutes: 15 })));
});
test('R58 [NOVO regras 5.36] segundos fora de 10..900, nao inteiros ou com minutos incoerentes sao recusados', async () => {
  await assertFails(setDoc(doc(owner(), p('/schedules/owner-sx1')), sched({ duration_s: 9, duration_minutes: 1 })));
  await assertFails(setDoc(doc(owner(), p('/schedules/owner-sx2')), sched({ duration_s: 901, duration_minutes: 15 })));
  await assertFails(setDoc(doc(owner(), p('/schedules/owner-sx3')), sched({ duration_s: 12.5, duration_minutes: 1 })));
  await assertFails(setDoc(doc(owner(), p('/schedules/owner-sx4')), sched({ duration_s: '30', duration_minutes: 1 })));
  // 90 s com 1 min: o agendador antigo regaria MENOS que o pedido; recusado
  await assertFails(setDoc(doc(owner(), p('/schedules/owner-sx5')), sched({ duration_s: 90, duration_minutes: 1 })));
  await assertFails(setDoc(doc(owner(), p('/schedules/owner-sx6')), sched({ duration_s: 30, duration_minutes: 5 })));
});
test('R59 [NOVO regras 5.36] convidado cria agenda de 45 s e de 300 s, mas nao de 330 s', async () => {
  await assertSucceeds(setDoc(doc(demo(), p(`/schedules/demo-${SID}-3`)), demoSched({ duration_s: 45, duration_minutes: 1 })));
  await assertSucceeds(setDoc(doc(demo(), p(`/schedules/demo-${SID}-4`)), demoSched({ duration_s: 300, duration_minutes: 5 })));
  await assertFails(setDoc(doc(demo(), p(`/schedules/demo-${SID}-1`)), demoSched({ duration_s: 330, duration_minutes: 6 })));
});
test('R60 [NOVO regras 5.36] agenda antiga so em minutos continua valida (criar e editar)', async () => {
  await assertSucceeds(setDoc(doc(owner(), p('/schedules/owner-old')), sched({ duration_minutes: 7 })));
  await assertSucceeds(updateDoc(doc(owner(), p('/schedules/owner-old')), { enabled: false }));
  // editar uma agenda em segundos mudando so os minutos deixa o par incoerente: recusado
  await assertFails(updateDoc(doc(owner(), p('/schedules/owner-s30')), { duration_minutes: 3 }));
  await assertSucceeds(updateDoc(doc(owner(), p('/schedules/owner-s30')), { duration_s: 150, duration_minutes: 3 }));
});

// ---------- web 5.84.0 (SCH-OVERLAP-01): agendas sobrepostas ----------
// LIMITE CONHECIDO (documentado de proposito): as regras validam cada agenda SOZINHA. Elas nao
// conseguem comparar uma agenda com as outras da colecao (nao ha consulta nem laco nas regras;
// so leitura de documentos pelo nome, ate 10/20 por gravacao). Quem impede o conflito e o site
// (relendo a lista antes de gravar) e, na hora da rega, o agendador (pula a 2a com valve_busy).
// Validacao no servidor das gravacoes: SCH-OVERLAP-SRV-01 (backlog). Se esse item mudar as regras,
// este teste passa a falhar e deve virar assertFails.
test('R61 [NOVO web 5.84] limite conhecido: regras aceitam duas agendas cruzadas; convidado nao pausa a do titular', async () => {
  await assertSucceeds(setDoc(doc(owner(), p('/schedules/owner-ov1')), sched({ time: '06:00', days: [2], duration_s: 600, duration_minutes: 10 })));
  await assertSucceeds(setDoc(doc(owner(), p('/schedules/owner-ov2')), sched({ time: '06:05', days: [2], duration_s: 60, duration_minutes: 1 })));
  // o convidado nao consegue "resolver" o conflito mexendo na agenda do titular
  await assertFails(updateDoc(doc(demo(), p('/schedules/owner-ov1')), { enabled: false }));
  await assertFails(deleteDoc(doc(demo(), p('/schedules/owner-ov1'))));
});

// ---------- web 5.85.0 (WEB-WATER-01 / RULES-WATER-01): agua ----------
test('R62 [NOVO regras 5.37] titular le o total diario de agua (documento e lista)', async () => {
  await assertSucceeds(getDoc(doc(owner(), p('/water_daily/2026-12-17'))));
  await assertSucceeds(getDocs(collection(owner(), p('/water_daily'))));
});
test('R63 [NOVO regras 5.37] convidado com sessao ativa le o total diario; sessao errada nao', async () => {
  await assertSucceeds(getDoc(doc(demo(), p('/water_daily/2026-12-17'))));
  await assertSucceeds(getDocs(collection(demo(), p('/water_daily'))));
  await assertFails(getDoc(doc(demo('sess-ERRADA-999'), p('/water_daily/2026-12-17'))));
});
test('R64 [NOVO regras 5.37] intruso e anonimo nao leem o total diario', async () => {
  await assertFails(getDoc(doc(intruder(), p('/water_daily/2026-12-17'))));
  await assertFails(getDocs(collection(anon(), p('/water_daily'))));
});
test('R65 [NOVO regras 5.37] ninguem grava o total diario pelo cliente (nem o titular)', async () => {
  await assertFails(setDoc(doc(owner(), p('/water_daily/2026-12-18')), { liters_est_total: 1 }));
  await assertFails(updateDoc(doc(owner(), p('/water_daily/2026-12-17')), { liters_est_total: 0 }));
  await assertFails(deleteDoc(doc(owner(), p('/water_daily/2026-12-17'))));
  await assertFails(setDoc(doc(demo(), p('/water_daily/2026-12-18')), { liters_est_total: 1 }));
});
test('R66 [NOVO regras 5.37] calibracoes da vazao (com notas) negadas a todos pelo cliente', async () => {
  await assertFails(getDoc(doc(owner(), p('/flow_calibrations/cal-20261212T0152Z'))));
  await assertFails(getDoc(doc(demo(), p('/flow_calibrations/cal-20261212T0152Z'))));
  await assertFails(setDoc(doc(owner(), p('/flow_calibrations/cal-20261217T2300Z')), { flow_lpm: 99 }));
});
test('R67 [NOVO regras 5.37] titular nao grava water_config no documento da estacao', async () => {
  await assertFails(updateDoc(doc(owner(), p()), { water_config: { flow_lpm: 60, calibration_id: 'cal-20261217T2300Z' } }));
});
