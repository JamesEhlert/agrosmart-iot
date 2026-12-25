// @vitest-environment jsdom
/**
 * web 5.88.0: acabamento da auditoria do front de 21/12/2026 (pacote B).
 *
 *  - WEB-TZ-MIX-01      horário da linha da válvula no fuso da estação;
 *  - WEB-CSV-01         TAB e retorno de carro no começo de uma célula;
 *  - WEB-SESSION-CLEAN-01 o que a aba guarda não passa de uma conta para a outra;
 *  - WEB-DIAG-COST-01   registro de diagnóstico gravado em lote;
 *  - WEB-DEEPLINK-01    destino do link direto guardado através do login (só caminho interno);
 *  - WEB-FOCUS-RET-01   foco devolvido ao fechar uma janela.
 *
 * Tudo aqui exercita a função de verdade (nenhum teste lê código-fonte como texto).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const fb = vi.hoisted(() => ({ signOut: vi.fn(async () => undefined) }));
vi.mock('firebase/auth', () => ({
  GoogleAuthProvider: class {},
  signInWithPopup: vi.fn(),
  signInWithCustomToken: vi.fn(),
  signInWithRedirect: vi.fn(),
  getRedirectResult: vi.fn(),
  signOut: fb.signOut,
  browserSessionPersistence: {},
  setPersistence: vi.fn(),
}));
vi.mock('firebase/firestore', () => ({
  doc: vi.fn(),
  getDoc: vi.fn(),
  getDocFromServer: vi.fn(),
  serverTimestamp: vi.fn(),
  setDoc: vi.fn(),
}));
vi.mock('../shared/config/firebase', () => ({ firebaseAuth: {}, firestoreDb: {}, googleProvider: {} }));

import { escapeCsvCell, formatClockWithDeviceTimezone } from '../shared/lib/formatters';
import {
  VALVE_LATE_ACK_PREFIX,
  VALVE_UNCONFIRMED_PREFIX,
  adoptSessionOwner,
  ownerFingerprint,
  purgeSessionKeys,
} from '../shared/lib/sessionScopedStorage';
import {
  forgetValveCommandStatusOfPreviousOwner,
  getValveCommandStatus,
  readUncertainty,
  storeUncertainty,
} from '../features/irrigation/model/valveCommandStatus';
import {
  PERSIST_DELAY_MS,
  PERSIST_MAX_RECORDS,
  buildDiagnosticsJsonl,
  clearWebDiagnostics,
  flushWebDiagnostics,
  getWebDiagnosticsCount,
  logWebDiagnostic,
} from '../shared/lib/diagnostics';
import {
  RETURN_TO_KEY,
  RETURN_TO_TTL_MS,
  clearReturnTo,
  peekReturnTo,
  rememberReturnTo,
  sanitizeReturnTo,
} from '../app/router/returnTo';
import { restoreFocusAfterDialog } from '../shared/ui/Dialog';
import { resolveValveStatusLine } from '../features/irrigation/components/valveControlView';
import { logoutUser } from '../features/auth/api/authService';

const DIAG_KEY = 'agrosmart_web_diag_jsonl_v2';
const storedDiagLines = () => (sessionStorage.getItem(DIAG_KEY) ?? '').split('\n').filter(Boolean);

beforeEach(() => {
  sessionStorage.clear();
  fb.signOut.mockClear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
});

describe('WEB-TZ-MIX-01 horário no fuso da estação', () => {
  const MEIA_NOITE_UTC = Date.UTC(2026, 11, 24, 0, 5, 9);

  it('WEB-588-20 formata no fuso pedido, não no do navegador', () => {
    expect(formatClockWithDeviceTimezone(MEIA_NOITE_UTC, -3)).toBe('21:05:09');
    expect(formatClockWithDeviceTimezone(MEIA_NOITE_UTC, 0)).toBe('00:05:09');
    expect(formatClockWithDeviceTimezone(MEIA_NOITE_UTC, 5.5)).toBe('05:35:09');
  });

  it('WEB-588-21 fuso ausente ou inválido cai no padrão das estações (UTC-3); hora inválida não quebra', () => {
    expect(formatClockWithDeviceTimezone(MEIA_NOITE_UTC, Number.NaN)).toBe('21:05:09');
    expect(formatClockWithDeviceTimezone(MEIA_NOITE_UTC, undefined)).toBe('21:05:09');
    expect(formatClockWithDeviceTimezone(Number.NaN, -3)).toBe('--:--:--');
  });

  it('WEB-588-22 a linha "Regando até" usa o formatador recebido (o cartão passa o fuso da estação)', () => {
    const linha = resolveValveStatusLine({
      isBusy: false,
      isOnline: true,
      otaActive: false,
      confirmationUncertain: false,
      feedback: null,
      lastConfirmation: null,
      isValveOpen: true,
      valveEndsAtMs: MEIA_NOITE_UTC,
      formatTime: (ms) => formatClockWithDeviceTimezone(ms, -4),
    });
    expect(linha.text).toBe('Regando até 20:05:09.');
  });
});

describe('WEB-CSV-01 célula que começa com TAB ou retorno de carro', () => {
  it('WEB-588-23 fórmula escondida atrás de TAB, CR ou espaço sai neutralizada', () => {
    for (const prefixo of ['\t', '\r', '\r\n', ' ', '\t \r']) {
      expect(escapeCsvCell(`${prefixo}=HYPERLINK("http://exemplo.invalid")`)).toMatch(/^"'=HYPERLINK/);
      expect(escapeCsvCell(`${prefixo}@SUM(A1)`)).toBe("'@SUM(A1)");
    }
  });

  it('WEB-588-24 texto comum e número negativo continuam iguais', () => {
    expect(escapeCsvCell('Rega da manhã')).toBe('Rega da manhã');
    expect(escapeCsvCell('-12.5')).toBe('-12.5');
    expect(escapeCsvCell(-3)).toBe('-3');
    expect(escapeCsvCell('a\tb')).toBe('a\tb');
  });
});

describe('WEB-SESSION-CLEAN-01 a aba não passa dados de uma conta para a outra', () => {
  it('WEB-588-25 purgeSessionKeys apaga só as chaves dos prefixos pedidos', () => {
    sessionStorage.setItem(`${VALVE_UNCONFIRMED_PREFIX}estacao-1`, '1');
    sessionStorage.setItem(`${VALVE_LATE_ACK_PREFIX}estacao-1`, '{}');
    sessionStorage.setItem('agrosmart_v5_outra_coisa', 'fica');
    expect(purgeSessionKeys([VALVE_LATE_ACK_PREFIX])).toBe(1);
    expect(sessionStorage.getItem(`${VALVE_UNCONFIRMED_PREFIX}estacao-1`)).toBe('1');
    expect(sessionStorage.getItem('agrosmart_v5_outra_coisa')).toBe('fica');
    expect(purgeSessionKeys([VALVE_UNCONFIRMED_PREFIX, VALVE_LATE_ACK_PREFIX])).toBe(1);
    expect(sessionStorage.length).toBe(1);
  });

  it('WEB-588-26 adoptSessionOwner: primeira conta, a mesma conta e outra conta', () => {
    expect(adoptSessionOwner('uid-titular', null)).toBe('first');
    expect(adoptSessionOwner('uid-titular', null)).toBe('same');
    expect(adoptSessionOwner('uid-convidado', 'sessao-1')).toBe('changed');
    expect(adoptSessionOwner('uid-convidado', 'sessao-1')).toBe('same');
    // outro passe do convidado é outra sessão
    expect(adoptSessionOwner('uid-convidado', 'sessao-2')).toBe('changed');
  });

  it('WEB-588-27 o que fica guardado é uma impressão digital, não o UID', () => {
    adoptSessionOwner('uid-muito-particular-123', null);
    const guardado = JSON.stringify(Object.fromEntries(Object.entries(sessionStorage)));
    expect(guardado).not.toContain('uid-muito-particular-123');
    expect(ownerFingerprint('a', null)).toMatch(/^[0-9a-f]{8}$/);
    expect(ownerFingerprint('a', null)).not.toBe(ownerFingerprint('b', null));
    expect(ownerFingerprint('a', 's1')).not.toBe(ownerFingerprint('a', 's2'));
  });

  it('WEB-588-28 outra conta na aba: a marca "sem confirmação" da anterior some da memória e da aba', () => {
    storeUncertainty('estacao-1', true);
    sessionStorage.setItem(`${VALVE_LATE_ACK_PREFIX}estacao-1`, '{"owner":"uid-titular|"}');
    expect(readUncertainty('estacao-1')).toBe(true);
    forgetValveCommandStatusOfPreviousOwner();
    expect(readUncertainty('estacao-1')).toBe(false);
    expect(getValveCommandStatus('estacao-1').uncertain).toBe(false);
    expect(sessionStorage.getItem(`${VALVE_LATE_ACK_PREFIX}estacao-1`)).toBeNull();
  });

  it('WEB-588-29 "Encerrar sessão" apaga o registro de diagnóstico e as escutas; a marca de segurança fica para a mesma conta', async () => {
    logWebDiagnostic('INFO', 'teste.evento_do_titular', { device_id: 'estacao-1' });
    flushWebDiagnostics();
    storeUncertainty('estacao-1', true);
    sessionStorage.setItem(`${VALVE_LATE_ACK_PREFIX}estacao-1`, '{"owner":"uid-titular|"}');
    expect(sessionStorage.getItem(DIAG_KEY)).toContain('teste.evento_do_titular');

    await logoutUser();

    expect(fb.signOut).toHaveBeenCalledTimes(1);
    expect(sessionStorage.getItem(DIAG_KEY) ?? '').not.toContain('teste.evento_do_titular');
    expect(buildDiagnosticsJsonl()).not.toContain('teste.evento_do_titular');
    expect(sessionStorage.getItem(`${VALVE_LATE_ACK_PREFIX}estacao-1`)).toBeNull();
    expect(readUncertainty('estacao-1')).toBe(true);
    storeUncertainty('estacao-1', false);
  });
});

describe('WEB-DIAG-COST-01 registro de diagnóstico gravado em lote', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    clearWebDiagnostics();
  });

  it('WEB-588-30 cem eventos seguidos viram UMA gravação, depois do intervalo', () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem');
    for (let i = 0; i < 100; i += 1) logWebDiagnostic('INFO', 'teste.lote', { i });
    const gravacoesDoRegistro = () => setItem.mock.calls.filter(([k]) => k === DIAG_KEY).length;
    expect(gravacoesDoRegistro()).toBe(0);
    vi.advanceTimersByTime(PERSIST_DELAY_MS + 1);
    expect(gravacoesDoRegistro()).toBe(1);
    expect(storedDiagLines().filter((l) => l.includes('teste.lote'))).toHaveLength(100);
    setItem.mockRestore();
  });

  it('WEB-588-31 só os últimos registros vão para a aba; a exportação continua com todos', () => {
    const total = PERSIST_MAX_RECORDS + 150;
    for (let i = 0; i < total; i += 1) logWebDiagnostic('DEBUG', 'teste.muitos', { i });
    flushWebDiagnostics();
    expect(storedDiagLines()).toHaveLength(PERSIST_MAX_RECORDS);
    expect(storedDiagLines()[PERSIST_MAX_RECORDS - 1]).toContain(`"i":${total - 1}`);
    expect(getWebDiagnosticsCount()).toBeGreaterThanOrEqual(total);
    expect(buildDiagnosticsJsonl()).toContain('"i":0');
  });

  it('WEB-588-32 erro grava na hora (é o que importa se a página cair logo depois)', () => {
    logWebDiagnostic('ERROR', 'teste.erro_grave', {});
    expect(sessionStorage.getItem(DIAG_KEY)).toContain('teste.erro_grave');
  });

  it('WEB-588-33 fora do desenvolvimento o evento não é copiado para o console', () => {
    const log = vi.spyOn(console, 'log').mockImplementation(() => undefined);
    vi.stubEnv('DEV', false);
    logWebDiagnostic('INFO', 'teste.sem_console', {});
    expect(log).not.toHaveBeenCalled();
    vi.stubEnv('DEV', true);
    logWebDiagnostic('INFO', 'teste.com_console', {});
    expect(log).toHaveBeenCalledTimes(1);
    log.mockRestore();
  });
});

describe('WEB-DEEPLINK-01 destino guardado através do login', () => {
  it('WEB-588-34 aceita só caminho interno conhecido, com consulta e âncora', () => {
    expect(sanitizeReturnTo('/charts')).toBe('/charts');
    expect(sanitizeReturnTo('/settings?tab=irrigacao#valvula')).toBe('/settings?tab=irrigacao#valvula');
    expect(sanitizeReturnTo('/monitor')).toBeNull(); // destino padrão: não precisa guardar
    expect(sanitizeReturnTo('/pagina-que-nao-existe')).toBeNull();
    expect(sanitizeReturnTo('/chartsX')).toBeNull();
  });

  it('WEB-588-35 recusa redirecionamento para fora (endereço completo, //, barra invertida, controle)', () => {
    for (const ruim of [
      'https://exemplo.invalid/charts',
      '//exemplo.invalid/charts',
      '/\\exemplo.invalid',
      '/charts\\..\\x',
      'javascript:alert(1)',
      '/charts\n/x',
      '/charts x',
      '',
      `/charts?${'a'.repeat(300)}`,
    ]) {
      expect(sanitizeReturnTo(ruim), ruim).toBeNull();
    }
    expect(sanitizeReturnTo(null)).toBeNull();
    expect(sanitizeReturnTo(42)).toBeNull();
  });

  it('WEB-588-36 guarda, devolve dentro do prazo e esquece depois dele', () => {
    const t0 = 1_000_000;
    expect(rememberReturnTo('/logs?dia=hoje', t0)).toBe(true);
    expect(peekReturnTo(t0 + 60_000)).toBe('/logs?dia=hoje');
    expect(peekReturnTo(t0 + RETURN_TO_TTL_MS + 1)).toBeNull();
    clearReturnTo();
    expect(peekReturnTo(t0 + 1)).toBeNull();
  });

  it('WEB-588-37 destino recusado apaga o anterior; valor adulterado na aba é conferido de novo', () => {
    rememberReturnTo('/charts', 5_000);
    expect(rememberReturnTo('https://exemplo.invalid', 5_001)).toBe(false);
    expect(peekReturnTo(5_002)).toBeNull();
    sessionStorage.setItem(RETURN_TO_KEY, JSON.stringify({ to: '//exemplo.invalid', at: 5_000 }));
    expect(peekReturnTo(5_001)).toBeNull();
    sessionStorage.setItem(RETURN_TO_KEY, 'isto não é JSON');
    expect(peekReturnTo(5_001)).toBeNull();
  });
});

describe('WEB-FOCUS-RET-01 foco ao fechar uma janela', () => {
  afterEach(() => {
    document.body.innerHTML = '';
  });

  it('WEB-588-38 volta para quem abriu, se ainda existe', () => {
    document.body.innerHTML = '<main tabindex="-1"><button id="abre">Novo agendamento</button></main>';
    const botao = document.getElementById('abre');
    expect(restoreFocusAfterDialog(botao)).toBe('opener');
    expect(document.activeElement).toBe(botao);
  });

  it('WEB-588-39 quem abriu sumiu (linha excluída): vai para o conteúdo principal, não para o corpo da página', () => {
    document.body.innerHTML = '<main><p>Agendamentos</p></main>';
    const sumiu = document.createElement('button');
    expect(restoreFocusAfterDialog(sumiu)).toBe('main');
    expect(document.activeElement?.tagName).toBe('MAIN');
  });

  it('WEB-588-40 sem ninguém para devolver e sem região principal, não quebra', () => {
    expect(restoreFocusAfterDialog(null)).toBe('none');
    expect(restoreFocusAfterDialog(document.body)).toBe('none');
  });
});
