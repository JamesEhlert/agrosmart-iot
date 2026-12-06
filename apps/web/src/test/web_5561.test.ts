/**
 * Testes da 5.56.1: registro de diagnóstico também para o convidado e sensores do canal em
 * tempo real (caso de 03/12: comandos chegavam pela AWS, mas a tela do convidado não
 * recebia nenhuma atualização do Firestore).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => ({
  logs: [] as Array<{ level: string; name: string; data: Record<string, unknown> }>,
  onLogCb: null as null | ((p: { level: string; message: string; type: string; args: unknown[] }) => void),
  syncCb: null as null | (() => void),
  unsubs: 0,
}));

vi.mock('../shared/lib/diagnostics', async (orig) => {
  const actual = await orig<typeof import('../shared/lib/diagnostics')>();
  return { ...actual, logWebDiagnostic: (level: string, name: string, data: Record<string, unknown>) => { h.logs.push({ level, name, data }); } };
});
vi.mock('firebase/app', async (orig) => {
  const actual = await orig<typeof import('firebase/app')>();
  return { ...actual, onLog: (cb: typeof h.onLogCb) => { h.onLogCb = cb; } };
});
vi.mock('firebase/firestore', async (orig) => {
  const actual = await orig<typeof import('firebase/firestore')>();
  return { ...actual, onSnapshotsInSync: (_db: unknown, cb: () => void) => { h.syncCb = cb; return () => { h.unsubs += 1; }; } };
});

import { sdkLogKey, startFirebaseSdkLogCapture, startRealtimeProbe, SYNC_SILENCE_WARN_MS } from '../shared/lib/realtimeProbe';
import { diagnosticsAvailable } from '../app/layouts/DiagnosticsLauncher';
import { environmentExtras } from '../shared/lib/diagnostics';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');

describe('WEB-5561 registro de diagnóstico para o convidado', () => {
  it('WEB-5561-01 disponível para titular e convidado, sem ?diag=1', () => {
    expect(diagnosticsAvailable(false)).toBe(true);
    expect(diagnosticsAvailable(true)).toBe(true);
    const l = src('app/layouts/DiagnosticsLauncher.tsx');
    expect(l).not.toContain('if (isDemoUser && !diagByUrl) return null;');
  });

  it('WEB-5561-02 o cabeçalho do registro traz rede, armazenamento e modo do app (sem dados pessoais)', () => {
    const e = environmentExtras();
    for (const k of ['net_type', 'cookies_enabled', 'storage_local_ok', 'storage_session_ok', 'indexeddb_present', 'display_standalone']) {
      expect(e).toHaveProperty(k);
    }
    expect(JSON.stringify(e)).not.toMatch(/@|uid|token/i);
  });
});

describe('WEB-5561 sensores do canal em tempo real', () => {
  beforeEach(() => { vi.useFakeTimers(); h.logs.length = 0; h.syncCb = null; });
  afterEach(() => { vi.useRealTimers(); });

  it('WEB-5561-03 avisos do SDK do Firebase entram no registro, sem rajada', () => {
    let t = 1_000_000;
    startFirebaseSdkLogCapture(() => t);
    const msg = { level: 'warn', type: '@firebase/firestore', args: [], message: 'Firestore (11.3.1): Could not reach Cloud Firestore backend. Connection failed 1 times.' };
    h.onLogCb!(msg);
    h.onLogCb!({ ...msg, message: msg.message.replace('1 times', '2 times') });
    t += 31_000;
    h.onLogCb!({ ...msg, message: msg.message.replace('1 times', '3 times') });
    const sdk = h.logs.filter((l) => l.name === 'firebase.sdk_log');
    expect(sdk).toHaveLength(2);
    expect(sdk[0].level).toBe('WARN');
    expect(sdk[1].data.suppressed_since_last).toBe(1);
    expect(sdkLogKey(msg)).toBe(sdkLogKey({ ...msg, message: msg.message.replace('1 times', '9 times') }));
  });

  it('WEB-5561-04 canal mudo: aviso firestore.sync.silent depois de 20 s sem nenhuma sincronia', async () => {
    const stop = startRealtimeProbe({} as never);
    await vi.advanceTimersByTimeAsync(SYNC_SILENCE_WARN_MS);
    expect(h.logs.some((l) => l.name === 'firestore.sync.silent' && l.level === 'WARN')).toBe(true);
    stop();
  });

  it('WEB-5561-05 canal vivo: registra a primeira sincronia e não avisa', async () => {
    let t = 0;
    const stop = startRealtimeProbe({} as never, () => t);
    t = 850;
    h.syncCb!();
    await vi.advanceTimersByTimeAsync(SYNC_SILENCE_WARN_MS);
    expect(h.logs.find((l) => l.name === 'firestore.sync.first')?.data.elapsed_ms).toBe(850);
    expect(h.logs.some((l) => l.name === 'firestore.sync.silent')).toBe(false);
    stop();
    expect(h.unsubs).toBeGreaterThan(0);
  });

  it('WEB-5561-06 ligados no lugar certo (SDK no início; sondagem com o usuário logado)', () => {
    expect(src('shared/config/firebase.ts')).toContain('startFirebaseSdkLogCapture();');
    expect(src('app/layouts/AppShell.tsx')).toContain('useEffect(() => startRealtimeProbe(firestoreDb), []);');
  });

  it('WEB-5561-07 versão 5.56.1 ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(5[6-9]|[6-9]\d)\.\d+$/);
  });
});
