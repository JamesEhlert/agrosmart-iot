/**
 * web 5.83.0 — revisão de UX pedida pelo titular (17/12/2026).
 *
 * UX-31  menu lateral recolhível no computador (botão, tecla "[", escolha lembrada no navegador)
 * UX-32  sino: novas x lidas visíveis, dispensar um aviso, limpar tudo, trazer de volta
 * UX-33  página Sobre: os três infográficos avisam que são clicáveis
 * UX-34  topo mais limpo ("Nova Estação" só no seletor) e menu com os mesmos nomes dos títulos
 * DOC-ABOUT-04/05  Sobre mais curta ("Ver tudo") e com o conteúdo de dezembro
 * PERF-01  registro de diagnóstico e janela "Nova Estação" carregam só quando abertos
 *
 * Segurança: nada disto cria rota, regra ou dado no servidor. As duas chaves novas/alteradas do
 * localStorage guardam só uma palavra e identificadores de avisos (WEB-583-12).
 * Ponta a ponta: `e2e/demo-convidado.e2e.ts` (UX-31, UX-32 e UX-33).
 */
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  SIDEBAR_AUTO_EXPAND_MIN_PX,
  SIDEBAR_STORAGE_KEY,
  isSidebarToggleKey,
  loadSidebarPref,
  parseSidebarPref,
  resolveSidebarCollapsed,
  saveSidebarPref,
} from '../shared/lib/sidebarState';
import {
  READ_CAP,
  dismissIds,
  groupNotifications,
  loadReadState,
  pruneRead,
  readStateSize,
  restoreIds,
  saveReadState,
  storageKey,
  unreadCount,
  type AppNotification,
} from '../features/notifications/model/notifications';
import { plural } from '../features/notifications/components/NotificationBell';
import { visibleSlice } from '../features/about/ShowMore';
import { ROADMAP_NOW, STATION_IN_GARDEN, STATION_PLACE_TEXT } from '../pages/AboutProjectPage';
import { SHORTCUT_HELP } from '../shared/command/commands';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');
const semComentarios = (s: string) => s.replace(/\{?\/\*[\s\S]*?\*\/\}?/g, '').replace(/^\s*\/\/.*$/gm, '');

function memoria(inicial: Record<string, string> = {}) {
  const dados = new Map(Object.entries(inicial));
  return {
    getItem: (k: string) => dados.get(k) ?? null,
    setItem: (k: string, v: string) => void dados.set(k, v),
    dados,
  };
}
const quebrado = {
  getItem: () => { throw new Error('bloqueado'); },
  setItem: () => { throw new Error('bloqueado'); },
};

const aviso = (id: string, severity: AppNotification['severity'] = 'warning'): AppNotification => ({
  id, severity, kind: id.startsWith('log:') ? 'event' : 'state', title: id, body: '', at: null,
});
const LISTA = [aviso('state:offline', 'critical'), aviso('state:hw:a'), aviso('log:h1'), aviso('log:h2', 'success')];

describe('web 5.83.0 — menu lateral recolhível (UX-31)', () => {
  it('WEB-583-01 a escolha da pessoa manda; sem escolha, decide a largura (1280 px)', () => {
    expect(SIDEBAR_AUTO_EXPAND_MIN_PX).toBe(1280);
    expect(resolveSidebarCollapsed(null, 1024)).toBe(true);
    expect(resolveSidebarCollapsed(null, 1279)).toBe(true);
    expect(resolveSidebarCollapsed(null, 1280)).toBe(false);
    expect(resolveSidebarCollapsed(null, 1920)).toBe(false);
    expect(resolveSidebarCollapsed('expanded', 1024)).toBe(false);
    expect(resolveSidebarCollapsed('collapsed', 1920)).toBe(true);
  });

  it('WEB-583-02 só aceita as duas palavras conhecidas; valor estranho no navegador é ignorado', () => {
    expect(parseSidebarPref('collapsed')).toBe('collapsed');
    expect(parseSidebarPref('expanded')).toBe('expanded');
    for (const lixo of [null, undefined, '', 'true', '1', '<script>', '{"a":1}']) expect(parseSidebarPref(lixo)).toBeNull();
    const m = memoria({ [SIDEBAR_STORAGE_KEY]: 'qualquer coisa' });
    expect(loadSidebarPref(m)).toBeNull();
    saveSidebarPref('collapsed', m);
    expect(m.dados.get('agrosmart.sidebar')).toBe('collapsed');
    expect(loadSidebarPref(m)).toBe('collapsed');
  });

  it('WEB-583-03 navegador sem armazenamento (modo restrito) não quebra a tela', () => {
    expect(loadSidebarPref(quebrado)).toBeNull();
    expect(loadSidebarPref(null)).toBeNull();
    expect(() => saveSidebarPref('expanded', quebrado)).not.toThrow();
    expect(() => saveSidebarPref('expanded', null)).not.toThrow();
  });

  it('WEB-583-04 atalho "[" sozinho; com Ctrl, Alt ou ⌘ não é o atalho', () => {
    const tecla = (key: string, extra: Partial<Record<'ctrlKey' | 'metaKey' | 'altKey', boolean>> = {}) =>
      ({ key, ctrlKey: false, metaKey: false, altKey: false, ...extra });
    expect(isSidebarToggleKey(tecla('['))).toBe(true);
    expect(isSidebarToggleKey(tecla(']'))).toBe(false);
    expect(isSidebarToggleKey(tecla('[', { ctrlKey: true }))).toBe(false);
    expect(isSidebarToggleKey(tecla('[', { metaKey: true }))).toBe(false);
    expect(isSidebarToggleKey(tecla('[', { altKey: true }))).toBe(false);
    expect(SHORTCUT_HELP.some((s) => s.keys.join('') === '[' && /menu lateral/.test(s.label))).toBe(true);
  });

  it('WEB-583-05 a moldura: botão acessível, atalho ignorado ao digitar e com janela aberta, nomes iguais aos títulos', () => {
    const shell = src('app/layouts/AppShell.tsx');
    expect(shell).toContain('data-testid="sidebar-toggle"');
    expect(shell).toContain('aria-keyshortcuts="["');
    expect(shell).toContain('aria-expanded={!navCollapsed}');
    expect(shell).toContain('aria-controls="menu-lateral"');
    expect(shell).toContain('id="menu-lateral"');
    expect(shell).toMatch(/data-collapsed=\{navCollapsed \? 'true' : 'false'\}/);
    // o atalho não pode roubar a tecla de quem está escrevendo num campo
    expect(shell).toContain('if (!isSidebarToggleKey(e) || isTypingTarget(e.target)) return;');
    expect(shell).toMatch(/isSidebarToggleKey\(e\)[\s\S]{0,300}dialog\[open\]/);
    // recolhido, cada link continua com nome para o leitor de tela
    expect(shell).toMatch(/aria-label=\{showOtaBadge \? `\$\{item\.label\} \(atualização de firmware disponível\)` : item\.label\}/);
    for (const nome of ['Gráficos analíticos', 'Histórico de leituras', 'Logs & auditoria', 'Sobre o projeto']) {
      expect(shell).toContain(`'${nome}'`);
    }
    // UX-34: "Nova Estação" saiu da barra do topo; continua no seletor e na tela sem estação
    const topo = semComentarios(shell.slice(shell.indexOf('<header'), shell.indexOf('</header>')));
    expect(topo).not.toContain('Nova Estação');
    expect(src('features/devices/components/DeviceSelectorModal.tsx')).toContain('Vincular Nova Estação');
    expect(shell).toContain('Vincular Estação Agora');
  });
});

describe('web 5.83.0 — sino com novas, lidas e dispensadas (UX-32)', () => {
  it('WEB-583-06 grupos mantêm a ordem da lista; dispensar também marca como lido', () => {
    const vazio = groupNotifications(LISTA, { ids: [] });
    expect(vazio.fresh.map((n) => n.id)).toEqual(LISTA.map((n) => n.id));
    expect(vazio.seen).toEqual([]);
    expect(vazio.dismissed).toEqual([]);

    const estado = dismissIds({ ids: ['state:hw:a'] }, ['log:h1']);
    expect(estado).toEqual({ ids: ['state:hw:a', 'log:h1'], dismissed: ['log:h1'] });
    const g = groupNotifications(LISTA, estado);
    expect(g.fresh.map((n) => n.id)).toEqual(['state:offline', 'log:h2']);
    expect(g.seen.map((n) => n.id)).toEqual(['state:hw:a']);
    expect(g.dismissed.map((n) => n.id)).toEqual(['log:h1']);
  });

  it('WEB-583-07 o número do sino ignora lidas, dispensadas e avisos de sucesso', () => {
    expect(unreadCount(LISTA, { ids: [] })).toBe(3);
    expect(unreadCount(LISTA, { ids: ['state:offline'] })).toBe(2);
    expect(unreadCount(LISTA, { ids: [], dismissed: ['state:offline', 'state:hw:a'] })).toBe(1);
    expect(unreadCount(LISTA, dismissIds({ ids: [] }, LISTA.map((n) => n.id)))).toBe(0);
  });

  it('WEB-583-08 trazer de volta: o aviso reaparece como lido (não soma de novo no sino)', () => {
    const tudo = dismissIds({ ids: [] }, ['state:offline', 'log:h1']);
    const um = restoreIds(tudo, ['log:h1']);
    expect(um).toEqual({ ids: ['state:offline', 'log:h1'], dismissed: ['state:offline'] });
    const nenhum = restoreIds(um, ['state:offline']);
    expect(nenhum).toEqual({ ids: ['state:offline', 'log:h1'] });
    expect('dismissed' in nenhum).toBe(false);
    expect(groupNotifications(LISTA, nenhum).seen.map((n) => n.id)).toEqual(['state:offline', 'log:h1']);
    expect(dismissIds(tudo, ['log:h1']).dismissed).toEqual(['state:offline', 'log:h1']);
  });

  it('WEB-583-09 problema que some e volta reaparece como novo (limpeza das marcas)', () => {
    const estado = dismissIds({ ids: ['state:hw:a'] }, ['state:offline']);
    expect(readStateSize(estado)).toBe(3);
    const semOffline = LISTA.filter((n) => n.id !== 'state:offline');
    const limpo = pruneRead(estado, semOffline);
    expect(limpo).toEqual({ ids: ['state:hw:a'] });
    expect(readStateSize(limpo)).toBe(1);
    expect(groupNotifications(LISTA, limpo).fresh.map((n) => n.id)).toContain('state:offline');
  });

  it('WEB-583-10 lê o que a 5.82 gravou ({ ids }) e grava no formato antigo quando nada foi dispensado', () => {
    const chave = storageKey('estacao-exemplo-01');
    const m = memoria({ [chave]: JSON.stringify({ ids: ['a', 'b'] }) });
    expect(loadReadState('estacao-exemplo-01', m)).toEqual({ ids: ['a', 'b'] });
    saveReadState('estacao-exemplo-01', { ids: ['a'] }, m);
    expect(m.dados.get(chave)).toBe('{"ids":["a"]}');
    saveReadState('estacao-exemplo-01', { ids: ['a'], dismissed: [] }, m);
    expect(m.dados.get(chave)).toBe('{"ids":["a"]}');
    saveReadState('estacao-exemplo-01', dismissIds({ ids: ['a'] }, ['b']), m);
    expect(JSON.parse(m.dados.get(chave) as string)).toEqual({ ids: ['a', 'b'], dismissed: ['b'] });
    expect(loadReadState('estacao-exemplo-01', m)).toEqual({ ids: ['a', 'b'], dismissed: ['b'] });
  });

  it('WEB-583-11 conteúdo estranho no navegador vira lista vazia; tamanho limitado', () => {
    const chave = storageKey('e1');
    for (const lixo of ['não é json', '[]', '"x"', '{"ids":"a"}', '{"ids":[1,{},null],"dismissed":{"a":1}}', 'null']) {
      expect(loadReadState('e1', memoria({ [chave]: lixo }))).toEqual({ ids: [] });
    }
    expect(loadReadState('e1', memoria({ [chave]: '{"ids":["a",2],"dismissed":["b",null]}' }))).toEqual({ ids: ['a'], dismissed: ['b'] });
    expect(loadReadState('e1', quebrado)).toEqual({ ids: [] });
    expect(() => saveReadState('e1', { ids: ['a'] }, quebrado)).not.toThrow();
    const muitos = Array.from({ length: READ_CAP + 50 }, (_, i) => `n${i}`);
    const m = memoria();
    saveReadState('e1', { ids: muitos, dismissed: muitos }, m);
    const gravado = JSON.parse(m.dados.get(chave) as string) as { ids: string[]; dismissed: string[] };
    expect(gravado.ids).toHaveLength(READ_CAP);
    expect(gravado.dismissed).toHaveLength(READ_CAP);
    expect(gravado.dismissed[gravado.dismissed.length - 1]).toBe(`n${READ_CAP + 49}`);
  });

  it('WEB-583-12 segurança: o sino não fala com o servidor e não monta HTML com texto de aviso', () => {
    const fontes = [
      'features/notifications/components/NotificationBell.tsx',
      'features/notifications/hooks/useNotifications.ts',
    ].map(src).join('\n');
    const modelo = src('features/notifications/model/notifications.ts');
    for (const proibido of ['dangerouslySetInnerHTML', 'innerHTML', 'fetch(', 'setDoc', 'updateDoc', 'deleteDoc', 'addDoc', 'apiClient']) {
      expect(fontes, proibido).not.toContain(proibido);
      expect(modelo, proibido).not.toContain(proibido);
    }
    // a única gravação é a chave por estação, neste navegador
    expect(modelo.match(/setItem\(/g) ?? []).toHaveLength(1);
    expect(storageKey('e1')).toBe('agrosmart.notif.read.e1');
  });

  it('WEB-583-13 o painel tem as ações pedidas e avisa o que aconteceu (leitor de tela incluído)', () => {
    const sino = src('features/notifications/components/NotificationBell.tsx');
    for (const id of [
      'notification-mark-all', 'notification-clear-all', 'notification-dismiss', 'notification-restore',
      'notification-toggle-dismissed', 'notification-fresh', 'notification-seen', 'notification-dismissed',
      'notification-feedback', 'notification-summary',
    ]) expect(sino, id).toContain(`data-testid="${id}"`);
    expect(sino).toMatch(/role="status" aria-live="polite" data-testid="notification-feedback"/);
    expect(sino).toContain('Marcar todas como lidas');
    expect(sino).toContain('Limpar tudo');
    // clicar continua levando ao lugar do problema (v5.57.0) e marca como lido
    expect(sino).toMatch(/revealAnchor/);
    expect(sino).toContain('Logs &amp; auditoria');
    expect(plural(1, 'aviso', 'avisos')).toBe('1 aviso');
    expect(plural(3, 'aviso', 'avisos')).toBe('3 avisos');
  });
});

describe('web 5.83.0 — página Sobre (UX-33, DOC-ABOUT-04, DOC-ABOUT-05)', () => {
  it('WEB-583-14 os três infográficos avisam que são clicáveis e o aviso some depois do 1º toque', () => {
    const hint = src('features/about/InteractiveHint.tsx');
    expect(hint).toContain('motion-safe:animate-bounce');
    expect(hint).toMatch(/data-done=/);
    for (const [arquivo, id] of [
      ['features/about/ArchitectureExplorer.tsx', 'arch-hint'],
      ['features/about/FlowLanesDiagram.tsx', 'flow-hint'],
      ['features/about/FailureScenarios.tsx', 'failure-hint'],
    ] as const) {
      const fonte = src(arquivo);
      expect(fonte, arquivo).toMatch(new RegExp(`<InteractiveHint done=\\{touched\\} testId="${id}">`));
      expect(fonte, arquivo).toMatch(/setTouched\(true\)/);
    }
    // no diagrama, o aviso vem ANTES do desenho (antes ficava no rodapé, depois de rolar tudo)
    const fluxo = src('features/about/FlowLanesDiagram.tsx');
    expect(fluxo.indexOf('<InteractiveHint')).toBeGreaterThan(0);
    expect(fluxo.indexOf('<InteractiveHint')).toBeLessThan(fluxo.indexOf('<svg'));
    // as três seções levam o selo "Interativo" no título
    const about = src('pages/AboutProjectPage.tsx');
    expect(about.match(/<Section[^>]*\binteractive\b/g) ?? []).toHaveLength(3);
  });

  it('WEB-583-15 "Ver tudo": mostra o começo (ou o fim, na linha do tempo) e tudo quando aberto', () => {
    const itens = [1, 2, 3, 4, 5, 6];
    expect(visibleSlice(itens, 2, false)).toEqual([1, 2]);
    expect(visibleSlice(itens, 2, false, 'end')).toEqual([5, 6]);
    expect(visibleSlice(itens, 2, true)).toEqual(itens);
    expect(visibleSlice(itens, 6, false)).toEqual(itens);
    expect(visibleSlice(itens, 10, false, 'end')).toEqual(itens);
    expect(visibleSlice([], 3, false)).toEqual([]);
    const about = src('pages/AboutProjectPage.tsx');
    for (const id of ['about-flows', 'about-decisions', 'about-timeline', 'about-security', 'about-robustness']) {
      expect(about, id).toContain(`testId="${id}"`);
    }
    const mais = src('features/about/ShowMore.tsx');
    expect(mais).toContain('aria-expanded={expanded}');
    expect(mais).toContain('Ocultar');
  });

  it('WEB-583-16 número de decisões registradas = arquivos de ADR que existem', () => {
    const candidatos = ['../public-docs/docs/adr', '../../docs/adr'].map((r) => resolve(__dirname, '..', '..', r));
    const pasta = candidatos.find((c) => existsSync(c));
    expect(pasta, `pasta de ADRs não encontrada: ${candidatos.join(' | ')}`).toBeTruthy();
    const adrs = readdirSync(pasta as string).filter((n) => /^\d{4}-.*\.md$/.test(n));
    expect(adrs.length).toBe(17); // 5.89.0: ADR 0018 (Docker verifica, não roda o sistema); 5.86.0: ADR 0017
    expect(src('features/about/engineeringDocs.ts')).toContain('Dezessete decisões registradas');
    expect(src('pages/AboutProjectPage.tsx')).toContain(`${adrs.length} decisões registradas`);
  });

  it('WEB-583-17 textos que dependem do jardim trocam por uma chave só, e nunca prometem o que não aconteceu', () => {
    expect(typeof STATION_IN_GARDEN).toBe('boolean');
    expect(STATION_PLACE_TEXT.bancada).toMatch(/bancada/i);
    expect(STATION_PLACE_TEXT.jardim).toMatch(/jardim/i);
    expect(ROADMAP_NOW.bancada.join(' ')).toMatch(/jardim/i);
    expect(ROADMAP_NOW.bancada).not.toEqual(ROADMAP_NOW.jardim);
    const about = src('pages/AboutProjectPage.tsx');
    expect(about).toContain('STATION_IN_GARDEN ? STATION_PLACE_TEXT.jardim : STATION_PLACE_TEXT.bancada');
    expect(about).toContain('STATION_IN_GARDEN ? ROADMAP_NOW.jardim : ROADMAP_NOW.bancada');
    // o intervalo das leituras é dito nos dois cenários (30 s na bancada, 15 min no jardim)
    expect(about).toContain('a cada 30 s na bancada e a cada 15 min no jardim');
  });
});

describe('web 5.83.0 — leveza e versão (PERF-01)', () => {
  it('WEB-583-18 registro de diagnóstico e janela "Nova Estação" só carregam quando abertos', () => {
    const diag = src('app/layouts/DiagnosticsLauncher.tsx');
    expect(diag).toMatch(/lazy\(\s*\(\)\s*=>\s*import\([^)]*DiagnosticsPanel/);
    expect(semComentarios(diag)).not.toMatch(/^import \{[^}]*DiagnosticsPanel[^}]*\} from/m);
    const shell = src('app/layouts/AppShell.tsx');
    expect(shell).toMatch(/lazy\(\s*\(\)\s*=>\s*import\([^)]*LinkDeviceModal/);
    expect(semComentarios(shell)).not.toMatch(/^import \{[^}]*LinkDeviceModal[^}]*\} from/m);
    expect(shell).toMatch(/!isDemoUser && isLinkModalOpen/);
  });

  it('WEB-583-19 versão do site é 5.83.0 ou mais nova', () => {
    const pkg = JSON.parse(readFileSync(resolve(__dirname, '..', '..', 'package.json'), 'utf8')) as { version: string };
    const [maior, menor] = pkg.version.split('.').map(Number);
    expect(maior * 1000 + menor).toBeGreaterThanOrEqual(5083);
  });
});
