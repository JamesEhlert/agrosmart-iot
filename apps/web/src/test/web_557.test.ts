/**
 * Testes da 5.57.0: página Sobre (TCC, resumo, linha do tempo, números que não envelhecem),
 * "pausar/ativar todas" numa gravação única e links do sininho que levam ao cartão certo.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const fsMock = vi.hoisted(() => ({ updates: [] as Array<{ path: string; data: unknown }>, commits: 0, failCommit: null as null | Error }));
vi.mock('firebase/firestore', async (orig) => {
  const actual = await orig<typeof import('firebase/firestore')>();
  return {
    ...actual,
    doc: (_db: unknown, ...parts: string[]) => ({ path: parts.join('/') }),
    // v5.84.0 (SCH-OVERLAP-01): "Ativar todas" relê as agendas antes (lista vazia = sem conflito)
    collection: (_db: unknown, ...parts: string[]) => ({ path: parts.join('/') }),
    getDocs: async () => ({ docs: [] }),
    writeBatch: () => ({
      update: (ref: { path: string }, data: unknown) => { fsMock.updates.push({ path: ref.path, data }); },
      commit: async () => { fsMock.commits += 1; if (fsMock.failCommit) throw fsMock.failCommit; },
    }),
  };
});

import { ROADMAP_FUTURE, ROADMAP_NEXT, ROADMAP_NOW, SITE_TESTS_FLOOR, TCC_URL } from '../pages/AboutProjectPage';
import { AUTHOR_SOCIAL } from '../features/about/AuthorContact';
import { setDeviceSchedulesEnabled, SCHEDULE_BATCH_MAX } from '../features/schedules/api/scheduleRepository';
import { buildNotifications } from '../features/notifications/model/notifications';
import { ANCHOR_FLASH_CLASS, findFirstAnchor, revealAnchor } from '../shared/lib/revealAnchor';

// v5.65.0 (T-20): o patch pode gravar o fonte em CRLF (pasta de trabalho do Windows); compara sempre em LF.
const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');

describe('WEB-557 página Sobre', () => {
  it('WEB-557-01 número de testes mostrado = piso real (nunca acima do total, no máximo 10% abaixo)', () => {
    const dir = resolve(__dirname);
    let total = 0;
    for (const f of readdirSync(dir).filter((n) => n.endsWith('.test.ts') || n.endsWith('.test.tsx'))) {
      total += (readFileSync(resolve(dir, f), 'utf8').match(/^\s*it\(/gm) ?? []).length;
    }
    expect(SITE_TESTS_FLOOR).toBeLessThanOrEqual(total);
    expect(SITE_TESTS_FLOOR).toBeGreaterThanOrEqual(Math.floor(total * 0.9));
  });

  it('WEB-557-02 TCC: endereço estável do acervo (não o link do PDF com token), em https e nova aba', () => {
    expect(TCC_URL).toBe('https://biblioteca.ifsul.edu.br/acervo/69890');
    const about = src('pages/AboutProjectPage.tsx');
    expect(about).not.toContain('downloadArquivo');
    expect(about).toContain('href={TCC_URL}');
    expect(about).toContain('data-testid="tcc-link"');
    const tcc = AUTHOR_SOCIAL.find((l) => l.name.startsWith('TCC'));
    expect(tcc?.url).toBe(TCC_URL);
    // todos os links que abrem nova aba têm noopener noreferrer
    const targets = about.match(/target="_blank"/g) ?? [];
    expect((about.match(/rel="noopener noreferrer"/g) ?? []).length).toBe(targets.length);
  });

  it('WEB-557-03 linha do tempo datada, do TCC (2024) até os marcos de dez/2026', () => {
    const about = semComentarios(src('pages/AboutProjectPage.tsx'));
    expect(about).toMatch(/when: '2024',\s*title: 'TCC em Análise e Desenvolvimento de Sistemas/);
    expect(about).toContain("title: 'Experiência do convidado'");
    expect(about).toContain("title: 'Confirmação que resiste a rede bloqueada'");
    // v5.83.0 (DOC-ABOUT-04): a lista passa pelo ShowMore (fechada mostra os marcos mais recentes)
    expect(about).toContain('milestones[i - 1].when !== m.when');
  });

  it('WEB-557-04 "Próximos passos" sem item repetido e sem item já concluído', () => {
    const about = src('pages/AboutProjectPage.tsx');
    const bloco = about.slice(about.indexOf('const ROADMAP'), about.indexOf('export function AboutProjectPage'));
    // v5.83.0 (DOC-ABOUT-05): as colunas são listas exportadas; "Agora" tem duas versões (bancada e jardim)
    for (const agora of [ROADMAP_NOW.bancada, ROADMAP_NOW.jardim]) {
      const lista = [...agora, ...ROADMAP_NEXT, ...ROADMAP_FUTURE].map((i) => i.toLowerCase());
      expect(lista.length).toBe(11);
      expect(new Set(lista).size).toBe(lista.length);
      // feitos: teste de ponta a ponta do convidado (web 5.81.0); o sensor de vazão não é mais "versão 6"
      expect(lista.filter((i) => i.includes('ponta a ponta') || i.includes('versão 6'))).toEqual([]);
    }
    const itens = [...ROADMAP_NOW.bancada, ...ROADMAP_NEXT, ...ROADMAP_FUTURE].map((i) => i.toLowerCase());
    // v5.68.0: o CI no GitHub e a recuperação automática de falhas já foram feitos (dez/2026)
    expect(itens.filter((i) => i.includes('(ci)') || i.includes('recuperação automática'))).toEqual([]);
    expect(new Set(itens).size).toBe(itens.length);
    expect(bloco).not.toContain('Diagramas e decisões de arquitetura no repositório público');
  });

  it('WEB-557-05 resumo de 30 s e decisão do caminho reserva; nenhum dado interno', () => {
    const about = semComentarios(src('pages/AboutProjectPage.tsx'));
    expect(about).toContain('id="resumo"');
    expect(about).toContain("problem: 'A rede de quem visita pode bloquear as atualizações em tempo real'");
    expect(about).toContain("'Lambda (Python e Node.js)'");
    expect(about).not.toMatch(/arn:|\b\d{12}\b|us-east-2|execute-api|@gmail/);
  });

  it('WEB-557-06 textos antigos do simulador removidos das telas', () => {
    expect(semComentarios(src('pages/SettingsPage.tsx'))).not.toMatch(/Simulador|Gêmeo/);
    expect(semComentarios(src('app/layouts/AppShell.tsx'))).not.toMatch(/Simulador Gêmeo/);
  });
});

describe('WEB-557 pausar/ativar todas numa gravação única', () => {
  beforeEach(() => { fsMock.updates = []; fsMock.commits = 0; fsMock.failCommit = null; });

  it('WEB-557-07 um único commit com todas as rotinas (sem repetir ids)', async () => {
    const n = await setDeviceSchedulesEnabled('D1', ['a', 'b', 'c', 'b'], false);
    expect(n).toBe(3);
    expect(fsMock.commits).toBe(1);
    expect(fsMock.updates.map((u) => u.path)).toEqual(['devices/D1/schedules/a', 'devices/D1/schedules/b', 'devices/D1/schedules/c']);
    expect(fsMock.updates.every((u) => JSON.stringify(u.data) === '{"enabled":false}')).toBe(true);
  });

  it('WEB-557-08 lista vazia não grava; acima do limite recusa antes de gravar', async () => {
    expect(await setDeviceSchedulesEnabled('D1', [], true)).toBe(0);
    const muitos = Array.from({ length: SCHEDULE_BATCH_MAX + 1 }, (_, i) => `s${i}`);
    await expect(setDeviceSchedulesEnabled('D1', muitos, true)).rejects.toThrow(/limite/);
    expect(fsMock.commits).toBe(0);
  });

  it('WEB-557-09 recusa do servidor: erro sobe (a tela diz que nenhuma mudou)', async () => {
    fsMock.failCommit = Object.assign(new Error('Missing or insufficient permissions.'), { code: 'permission-denied' });
    await expect(setDeviceSchedulesEnabled('D1', ['a'], true)).rejects.toMatchObject({ code: 'permission-denied' });
    const lista = semComentarios(src('features/schedules/components/ScheduleList.tsx'));
    expect(lista).toContain('setDeviceSchedulesEnabled(device.id, targets.map((s) => s.id), enabled)');
    expect(lista).not.toMatch(/for \(const s of targets\)/);
    expect(lista).toContain('Nenhuma rotina foi alterada');
  });
});

describe('WEB-557 links do sininho levam ao cartão', () => {
  afterEach(() => { vi.useRealTimers(); });

  it('WEB-557-10 toda notificação com link aponta para uma âncora que existe na página de destino', () => {
    const paginas: Record<string, string> = {
      '/monitor': src('pages/MonitorPage.tsx'),
      '/settings': src('pages/SettingsPage.tsx'),
      '/schedules': src('pages/SchedulesPage.tsx') + src('features/schedules/components/ScheduleList.tsx'),
      '/logs': src('pages/LogsPage.tsx') + src('features/events/components/EventsTimeline.tsx'),
    };
    const modelo = semComentarios(src('features/notifications/model/notifications.ts'));
    const links = [...modelo.matchAll(/link: \{ to: ([^,]+), label: [^}]*?anchors: \[([^\]]*)\]/g)];
    expect(links.length).toBeGreaterThanOrEqual(10);
    expect(modelo).not.toMatch(/link: \{ to: [^}]*label: '[^']*' \}/); // nenhum link sem âncoras
    const fixos = new Set<string>();
    for (const m of links) for (const a of m[2].matchAll(/'([a-z-]+)'/g)) fixos.add(a[1]);
    for (const id of fixos) {
      const existe = Object.values(paginas).some((p) => p.includes(`id="${id}"`));
      expect(existe, id).toBe(true);
    }
    expect(paginas['/schedules']).toContain('id={`agenda-${sched.id}`}');
    expect(paginas['/logs']).toContain('id={`evento-${log.id}`}');
  });

  it('WEB-557-11 o modelo gera âncora da agenda exata, com a lista como reserva', () => {
    const device = { id: 'D1', isOnline: true, settings: { enableWeatherControl: true }, hasUpdateAvailable: false } as never;
    const sem = { id: 'x9', label: 'Sem dias', time: '06:00', days: [], durationMinutes: 2, isEnabled: true } as never;
    const out = buildNotifications({ device, telemetry: null, schedules: [sem], forecast: null, isDemo: false, recentLogs: [], nowMs: Date.now() });
    const n = out.find((o) => o.id === 'state:nodays:x9');
    expect(n?.link?.anchors).toEqual(['agenda-x9', 'lista-agendas']);
  });

  // Documento falso (o vitest do projeto roda em Node, sem DOM).
  const fakeDoc = () => {
    const els = new Map<string, Record<string, unknown>>();
    const add = (id: string) => {
      const cls = new Set<string>(); const attrs = new Map<string, string>();
      const el = {
        id, offsetWidth: 100, focused: false, scrolled: 0,
        classList: { add: (c: string) => cls.add(c), remove: (c: string) => cls.delete(c), contains: (c: string) => cls.has(c) },
        hasAttribute: (k: string) => attrs.has(k), setAttribute: (k: string, v: string) => attrs.set(k, v), getAttribute: (k: string) => attrs.get(k) ?? null,
        focus() { el.focused = true; }, scrollIntoView() { el.scrolled += 1; },
      };
      els.set(id, el);
      return el;
    };
    return { doc: { getElementById: (id: string) => (els.get(id) ?? null) as never }, add };
  };

  it('WEB-557-12 revealAnchor: espera o cartão aparecer, usa a reserva, rola, destaca e foca', async () => {
    vi.useFakeTimers();
    const { doc, add } = fakeDoc();
    const p = revealAnchor(['agenda-nao-existe', 'lista-agendas'], doc);
    await vi.advanceTimersByTimeAsync(300); // página ainda carregando
    const el = add('lista-agendas');
    await vi.advanceTimersByTimeAsync(200);
    expect(await p).toBe('lista-agendas');
    expect(el.scrolled).toBe(1);
    expect(el.classList.contains(ANCHOR_FLASH_CLASS)).toBe(true);
    expect(el.getAttribute('tabindex')).toBe('-1');
    expect(el.focused).toBe(true);
    await vi.advanceTimersByTimeAsync(3000);
    expect(el.classList.contains(ANCHOR_FLASH_CLASS)).toBe(false);
  });

  it('WEB-557-13 a agenda exata tem prioridade; sem nenhuma âncora no prazo resolve null', async () => {
    vi.useFakeTimers();
    const { doc, add } = fakeDoc();
    add('lista-agendas'); add('agenda-x9');
    expect(findFirstAnchor(['agenda-x9', 'lista-agendas'], doc)?.id).toBe('agenda-x9');
    const p = revealAnchor(['nada'], doc);
    await vi.advanceTimersByTimeAsync(5000);
    expect(await p).toBeNull();
  });

  it('WEB-557-14 o sininho navega e revela a âncora; a classe do destaque está no CSS fora do @layer', () => {
    const bell = semComentarios(src('features/notifications/components/NotificationBell.tsx'));
    expect(bell).toContain('navigate(n.link.to);');
    expect(bell).toContain('void revealAnchor(n.link.anchors);');
    const css = src('app/styles/globals.css');
    const i = css.indexOf('.anchor-flash {');
    expect(i).toBeGreaterThan(0);
    expect(css).toContain('@media (prefers-reduced-motion: reduce) {\n  .anchor-flash');
  });

  it('WEB-557-15 versão 5.57.0 ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(5[7-9]|[6-9]\d)\.\d+$/);
  });
});
