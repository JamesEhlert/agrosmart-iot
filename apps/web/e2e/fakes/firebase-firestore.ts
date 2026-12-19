/**
 * TA-06 (web 5.81.0): `firebase/firestore` de mentira para o teste de ponta a ponta.
 *
 * Banco em memória (`window.__E2E__.store`, caminho → documento), com ouvintes em tempo real:
 * quando o teste chama `window.__E2E__.write(caminho, dados)` (ex.: a confirmação da estação em
 * `devices/{id}/commands/{command_id}`), todo `onSnapshot` daquele documento ou coleção recebe a
 * foto nova, como no Firestore de verdade. Datas no formato `{ "__ts": "<ISO>" }` viram `Timestamp`.
 * Gravações do site (`setDoc`, `updateDoc`, `addDoc`...) ficam em `window.__E2E__.writes`.
 *
 * web 5.81.3 (E2E-FAKE-SNAP-01, auditoria externa F03): `onSnapshot` aceita as mesmas formas do
 * Firebase de verdade, inclusive `onSnapshot(ref, { includeMetadataChanges }, next, error)`, que é a
 * usada pela confirmação do comando (`commandApi.ts`). Antes o falso lia as opções como `{ next }`,
 * o ouvinte nunca recebia nada e o erro sumia no console: o teste passava pela consulta de reserva.
 * Agora todo erro do falso fica em `window.__E2E__.fakeErrors` (o teste exige lista vazia) e cada
 * leitura direta ao "servidor" (`getDocFromServer`) é contada em `window.__E2E__.serverReads`.
 */
import { parseSnapshotArgs } from './snapshotArgs';

type Data = Record<string, unknown>;
type Path = string[];
type Constraint = { t: string; f?: string; op?: string; v?: unknown; dir?: string; n?: number; d?: { id: string } };
type DocRef = { __doc: true; path: Path; id: string };
type ColRef = { __col: true; path: Path; id: string; constraints: Constraint[] };
type Listener = { ref: DocRef | ColRef; next: (snap: unknown) => void };
type E2EState = {
  store?: Record<string, unknown>;
  writes?: Array<{ op: string; path: string; data?: unknown }>;
  deny?: string[];
  write?: (path: string, data: Data, merge?: boolean) => void;
  /** web 5.81.3: erros dentro do falso (antes engolidos pelo console). */
  fakeErrors?: string[];
  /** web 5.81.3: leituras diretas ao "servidor" por caminho (getDocFromServer). */
  serverReads?: Record<string, number>;
};

function fakeError(where: string, e: unknown) {
  const msg = `${where}: ${e instanceof Error ? e.message : String(e)}`;
  (state().fakeErrors ||= []).push(msg);
  console.error('[e2e-fake]', msg);
}

const state = (): E2EState => ((window as unknown as { __E2E__?: E2EState }).__E2E__ ||= {});
const store = () => (state().store ||= {});
const listeners = new Set<Listener>();
const key = (p: Path) => p.join('/');

export class Timestamp {
  seconds: number;
  nanoseconds: number;
  constructor(seconds: number, nanoseconds = 0) {
    this.seconds = seconds;
    this.nanoseconds = nanoseconds;
  }
  static fromDate(d: Date) {
    return new Timestamp(Math.floor(d.getTime() / 1000), (d.getTime() % 1000) * 1e6);
  }
  static fromMillis(ms: number) {
    return Timestamp.fromDate(new Date(ms));
  }
  static now() {
    return Timestamp.fromDate(new Date());
  }
  toDate() {
    return new Date(this.seconds * 1000 + this.nanoseconds / 1e6);
  }
  toMillis() {
    return this.toDate().getTime();
  }
}

function revive(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(revive);
  if (v && typeof v === 'object' && !(v instanceof Timestamp)) {
    const o = v as Data;
    if (typeof o.__ts === 'string') return Timestamp.fromDate(new Date(o.__ts));
    const out: Data = {};
    for (const k of Object.keys(o)) out[k] = revive(o[k]);
    return out;
  }
  return v;
}

function snapDoc(path: Path) {
  const raw = store()[key(path)];
  const data = raw === undefined ? undefined : (revive(raw) as Data);
  const id = path[path.length - 1];
  return {
    id,
    ref: { __doc: true, path, id },
    exists: () => data !== undefined,
    data: () => data,
    get: (f: string) => data?.[f],
    metadata: { fromCache: false, hasPendingWrites: false },
  };
}

const val = (x: unknown) => (x && typeof (x as Timestamp).toMillis === 'function' ? (x as Timestamp).toMillis() : x);

function runQuery(q: ColRef) {
  const prefix = key(q.path) + '/';
  let docs = Object.keys(store())
    .filter((k) => k.startsWith(prefix) && !k.slice(prefix.length).includes('/'))
    .map((k) => snapDoc(k.split('/')));
  let lim: number | null = null;
  let after: { id: string } | null = null;
  for (const c of q.constraints || []) {
    if (c.t === 'where') {
      docs = docs.filter((d) => {
        const a = (c.f === '__name__' ? d.id : val(d.data()?.[c.f as string])) as number;
        const b = val(c.v) as number;
        switch (c.op) {
          case '>=': return a >= b;
          case '<': return a < b;
          case '<=': return a <= b;
          case '>': return a > b;
          case '==': return a === b;
          case 'in': return Array.isArray(c.v) && (c.v as unknown[]).includes(a);
          default: return true;
        }
      });
    }
    if (c.t === 'orderBy') {
      docs.sort((x, y) => {
        const a = val(x.data()?.[c.f as string]) as number;
        const b = val(y.data()?.[c.f as string]) as number;
        return (a < b ? -1 : a > b ? 1 : 0) * (c.dir === 'desc' ? -1 : 1);
      });
    }
    if (c.t === 'limit') lim = c.n ?? null;
    if (c.t === 'startAfter') after = c.d ?? null;
  }
  if (after) {
    const id = after.id;
    const i = docs.findIndex((d) => d.id === id);
    docs = docs.slice(i + 1);
  }
  if (lim != null) docs = docs.slice(0, lim);
  return {
    docs,
    size: docs.length,
    empty: docs.length === 0,
    forEach: (fn: (d: unknown) => void) => docs.forEach(fn),
    metadata: { fromCache: false, hasPendingWrites: false },
    docChanges: () => [],
  };
}

const denied = (path: Path) => (state().deny || []).some((p) => key(path).startsWith(p));
const permErr = () => Object.assign(new Error('Missing or insufficient permissions.'), { code: 'permission-denied' });

function emit(l: Listener) {
  setTimeout(() => {
    try {
      if ('__doc' in l.ref) l.next(snapDoc(l.ref.path));
      else l.next(runQuery(l.ref));
    } catch (e) {
      fakeError(`ouvinte de ${key(l.ref.path)}`, e);
    }
  }, 5);
}

/** Grava como se fosse o servidor e avisa os ouvintes do documento e da coleção dele. */
function serverWrite(path: string, data: Data, merge = false) {
  const s = store();
  s[path] = merge && s[path] ? { ...(s[path] as Data), ...data } : data;
  const parent = path.split('/').slice(0, -1).join('/');
  for (const l of listeners) {
    const k = key(l.ref.path);
    if (k === path || k === parent) emit(l);
  }
}
state().write = serverWrite;

function recordWrite(op: string, path: Path, data?: unknown) {
  (state().writes ||= []).push({ op, path: key(path), data });
}

export function getFirestore() {
  return { type: 'firestore' };
}
export function doc(base: unknown, ...segs: string[]): DocRef {
  const b = base as ColRef | undefined;
  const path = b && b.__col ? [...b.path, ...segs] : segs;
  return { __doc: true, path, id: path[path.length - 1] };
}
export function collection(base: unknown, ...segs: string[]): ColRef {
  const b = base as DocRef | undefined;
  const path = b && b.__doc ? [...b.path, ...segs] : segs;
  return { __col: true, path, id: path[path.length - 1], constraints: [] };
}
export function query(col: ColRef, ...cs: Constraint[]): ColRef {
  return { ...col, constraints: [...(col.constraints || []), ...cs] };
}
export const where = (f: string, op: string, v: unknown): Constraint => ({ t: 'where', f, op, v });
/** web 5.85.0: filtro pelo ID do documento (o `water_daily` é consultado por intervalo de dias). */
export const documentId = () => '__name__';
export const orderBy = (f: string, dir = 'asc'): Constraint => ({ t: 'orderBy', f, dir });
export const limit = (n: number): Constraint => ({ t: 'limit', n });
export const startAfter = (d: { id: string }): Constraint => ({ t: 'startAfter', d });

export async function getDoc(ref: DocRef) {
  if (denied(ref.path)) throw permErr();
  return snapDoc(ref.path);
}
export async function getDocFromServer(ref: DocRef) {
  const reads = (state().serverReads ||= {});
  reads[key(ref.path)] = (reads[key(ref.path)] || 0) + 1;
  return getDoc(ref);
}
export async function getDocs(q: ColRef) {
  return runQuery(q);
}
export async function getCountFromServer(q: ColRef) {
  const r = runQuery({ ...q, constraints: (q.constraints || []).filter((c) => c.t === 'where') });
  return { data: () => ({ count: r.size }) };
}
export function onSnapshot(ref: DocRef | ColRef, a: unknown, b?: unknown, c?: unknown) {
  const parsed = parseSnapshotArgs(a, b, c);
  if (!parsed) {
    fakeError(`onSnapshot(${key(ref.path)})`, new Error('forma de chamada desconhecida'));
    return () => {};
  }
  const { next, error: err } = parsed;
  if ('__doc' in ref && denied(ref.path)) {
    setTimeout(() => err?.(permErr()), 5);
    return () => {};
  }
  const l: Listener = { ref, next };
  listeners.add(l);
  emit(l);
  return () => listeners.delete(l);
}
export function onSnapshotsInSync() {
  return () => {};
}
export async function setDoc(ref: DocRef, data: Data, opts?: { merge?: boolean }) {
  recordWrite('set', ref.path, data);
  serverWrite(key(ref.path), data, !!opts?.merge);
}
export async function updateDoc(ref: DocRef, data: Data) {
  recordWrite('update', ref.path, data);
  serverWrite(key(ref.path), data, true);
}
export async function deleteDoc(ref: DocRef) {
  recordWrite('delete', ref.path);
  delete store()[key(ref.path)];
}
export async function addDoc(col: ColRef, data: Data) {
  const id = `novo-${Object.keys(store()).length}`;
  const path = [...col.path, id];
  recordWrite('add', path, data);
  serverWrite(key(path), data);
  return { id, path };
}
export function writeBatch() {
  const ops: Array<() => void> = [];
  return {
    set: (r: DocRef, d: Data) => ops.push(() => void setDoc(r, d)),
    update: (r: DocRef, d: Data) => ops.push(() => void updateDoc(r, d)),
    delete: (r: DocRef) => ops.push(() => void deleteDoc(r)),
    commit: async () => ops.forEach((op) => op()),
  };
}
export async function runTransaction(_db: unknown, fn: (tx: unknown) => Promise<unknown>) {
  return fn({
    get: getDoc,
    set: (r: DocRef, d: Data) => void setDoc(r, d),
    update: (r: DocRef, d: Data) => void updateDoc(r, d),
    delete: (r: DocRef) => void deleteDoc(r),
  });
}
export const serverTimestamp = () => Timestamp.now();
export const arrayUnion = (...v: unknown[]) => v;
export const arrayRemove = (...v: unknown[]) => v;
export const increment = (n: number) => n;
export const deleteField = () => undefined;
