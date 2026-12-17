/**
 * Testes da 5.68.0: página Sobre interativa (explorador da arquitetura, "E se…?" e documentação
 * técnica). Conferem que os dados mostrados não se contradizem, que cada link de documentação
 * aponta para um arquivo que existe no repositório e que os números batem com a especificação.
 */
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { ARCH_GROUPS, ARCH_NODES, nextArchIndex } from '../features/about/ArchitectureExplorer';
import { FAILURE_SCENARIOS } from '../features/about/FailureScenarios';
import { ENGINEERING_DOCS, REPO_URL, repoDoc } from '../features/about/engineeringDocs';

const lf = (p: string) => readFileSync(p, 'utf8').replace(/\r\n/g, '\n');
const src = (p: string) => lf(resolve(__dirname, '..', p));
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');

/** Raiz da documentação pública: no privado é `public-docs/`; no repositório público, a própria raiz. */
function docRoot(): string | null {
  // privado: web-app/src/test → raiz/public-docs; público: apps/web/src/test → raiz
  for (const cand of [resolve(__dirname, '../../../public-docs'), resolve(__dirname, '../../../..')])
    if (existsSync(resolve(cand, 'docs/arquitetura/README.md'))) return cand;
  return null;
}
const ROOT = docRoot();

describe('WEB-568 página Sobre interativa', () => {
  it('WEB-568-01 explorador: ids únicos, todo grupo tem peça e toda ligação aponta para uma peça que existe', () => {
    const ids = ARCH_NODES.map((n) => n.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const g of ARCH_GROUPS) expect(ARCH_NODES.some((n) => n.group === g.id)).toBe(true);
    for (const n of ARCH_NODES) {
      expect(n.talksTo.length).toBeGreaterThan(0);
      for (const t of n.talksTo) {
        expect(ids).toContain(t);
        expect(t).not.toBe(n.id);
      }
    }
  });

  it('WEB-568-02 explorador: as ligações são de mão dupla (se A conversa com B, B mostra A)', () => {
    const by = Object.fromEntries(ARCH_NODES.map((n) => [n.id, n]));
    for (const n of ARCH_NODES) for (const t of n.talksTo) expect(by[t].talksTo, `${t} deveria listar ${n.id}`).toContain(n.id);
  });

  it('WEB-568-03 explorador: cada peça tem papel, ao menos 2 proteções, uma prova e documentação', () => {
    for (const n of ARCH_NODES) {
      expect(n.role.length).toBeGreaterThan(40);
      expect(n.safeguards.length).toBeGreaterThanOrEqual(2);
      expect(n.proof.length).toBeGreaterThan(15);
      expect(n.doc.path).toMatch(/^docs\/.+\.(md|svg)$/);
    }
  });

  it('WEB-568-04 explorador: setas andam em círculo; Home e End vão às pontas; outras teclas não mexem', () => {
    expect(nextArchIndex(0, 'ArrowRight', 11)).toBe(1);
    expect(nextArchIndex(10, 'ArrowDown', 11)).toBe(0);
    expect(nextArchIndex(0, 'ArrowLeft', 11)).toBe(10);
    expect(nextArchIndex(4, 'ArrowUp', 11)).toBe(3);
    expect(nextArchIndex(4, 'Home', 11)).toBe(0);
    expect(nextArchIndex(4, 'End', 11)).toBe(10);
    expect(nextArchIndex(4, 'a', 11)).toBe(4);
  });

  it('WEB-568-05 todo link de documentação aponta para um arquivo que existe no repositório', () => {
    expect(ROOT, 'documentação pública não encontrada ao lado do site').not.toBeNull();
    const paths = [
      ...ENGINEERING_DOCS.map((d) => d.path),
      ...ARCH_NODES.map((n) => n.doc.path),
      ...FAILURE_SCENARIOS.map((s) => s.evidence.path),
      'docs/hardware/esquema-eletrico.svg',
    ];
    for (const p of paths) expect(existsSync(resolve(ROOT as string, p)), p).toBe(true);
    expect(repoDoc('docs/x.md')).toBe(`${REPO_URL}/blob/main/docs/x.md`);
    expect(REPO_URL).toBe('https://github.com/JamesEhlert/agrosmart-iot');
  });

  it('WEB-568-06 "E se…?": ids únicos, ao menos 3 passos por cenário, atores válidos e um resultado', () => {
    const ids = FAILURE_SCENARIOS.map((s) => s.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(FAILURE_SCENARIOS.length).toBeGreaterThanOrEqual(5);
    for (const s of FAILURE_SCENARIOS) {
      expect(s.steps.length).toBeGreaterThanOrEqual(3);
      for (const st of s.steps) expect(['estacao', 'nuvem', 'site', 'pessoa']).toContain(st.actor);
      expect(s.outcome.length).toBeGreaterThan(20);
    }
  });

  it('WEB-568-07 "E se…?": os números batem com as regras de negócio do repositório', () => {
    expect(ROOT).not.toBeNull();
    const rn = lf(resolve(ROOT as string, 'docs/especificacao/regras-de-negocio.md'));
    const txt = (id: string) => FAILURE_SCENARIOS.find((s) => s.id === id)!.steps.map((s) => s.text).join(' ');
    // RN-041: sem nuvem por 3 min com a válvula aberta → fecha
    expect(rn).toMatch(/RN-041 \| \*\*Sem nuvem por 3 min/);
    expect(txt('internet')).toContain('3 minutos');
    // RN-031: previsão ≥ 70 % nas próximas 3 h; RN-030: sensor de chuva a cada 200 ms, 3 leituras
    expect(rn).toMatch(/RN-031[^\n]*≥ 70 % nas próximas 3 h/);
    expect(rn).toMatch(/RN-030[^\n]*a cada 200 ms[^\n]*3 leituras seguidas/);
    expect(txt('chuva')).toContain('70 %');
    expect(txt('chuva')).toContain('200 ms');
    // RN-007 e RN-052: convidado 12/min por sessão e 5 min por acionamento
    expect(rn).toMatch(/RN-007[^\n]*convidado 12\/min/);
    expect(rn).toMatch(/RN-052[^\n]*5 min por acionamento/);
    expect(txt('abuso')).toContain('12 pedidos por minuto');
    expect(txt('abuso')).toContain('5 minutos por acionamento');
  });

  it('WEB-568-08 a página mostra 7 grandezas (com a pressão) e não sobra "6 medições"', () => {
    const about = semComentarios(src('pages/AboutProjectPage.tsx'));
    expect(about).toContain('mede 7 grandezas');
    // v5.83.0 (DOC-ABOUT-05): o intervalo depende do lugar (30 s na bancada, 15 min no jardim)
    expect(about).toContain('faz as 7 medições e envia à nuvem');
    expect(about).not.toMatch(/6 (grandezas|medições)/);
    expect(src('features/about/ArchitectureExplorer.tsx')).toContain('Mede 7 grandezas');
    expect(about).toContain('solo, ar, pressão, luz');
  });

  it('WEB-568-09 cada atalho do menu da página leva a uma seção que existe', () => {
    const about = src('pages/AboutProjectPage.tsx');
    const bloco = about.slice(about.indexOf('const SECTIONS'), about.indexOf('] as const;'));
    const ids = [...bloco.matchAll(/\{ id: '([^']+)'/g)].map((m) => m[1]);
    expect(ids).toEqual(expect.arrayContaining(['arquitetura', 'falhas', 'docs', 'testes']));
    for (const id of ids) expect(about, id).toMatch(new RegExp(`id="${id}"`));
  });

  it('WEB-568-10 componentes novos continuam estáticos e sem dado interno', () => {
    for (const p of ['features/about/ArchitectureExplorer.tsx', 'features/about/FailureScenarios.tsx', 'features/about/engineeringDocs.ts']) {
      const s = src(p);
      const imports = s.split('\n').filter((l) => /^import |^\} from /.test(l)).join('\n');
      expect(imports).not.toMatch(/firebase|\/api\/|\/hooks\/|react-query|telemetry|devices/i);
      expect(s).not.toMatch(/useQuery|awsAuthenticatedFetch|useAuth\(|onSnapshot|getDocs/);
      expect(semComentarios(s)).not.toMatch(/arn:|\b\d{12}\b|us-east-2|execute-api|@gmail|App Check/);
    }
  });

  it('WEB-568-11 todo link que abre nova aba nas peças novas tem noopener noreferrer e usa https', () => {
    for (const p of ['features/about/ArchitectureExplorer.tsx', 'features/about/FailureScenarios.tsx', 'pages/AboutProjectPage.tsx']) {
      const s = src(p);
      expect((s.match(/rel="noopener noreferrer"/g) ?? []).length, p).toBe((s.match(/target="_blank"/g) ?? []).length);
      expect(s).not.toMatch(/http:\/\//);
    }
  });

  it('WEB-568-12 linha do tempo com os marcos de dez/2026 (pressão, CI, documentação, operação)', () => {
    const about = semComentarios(src('pages/AboutProjectPage.tsx'));
    for (const t of ['Sensor de pressão e aviso de chuva provável', 'Repositório reproduzível com CI', 'Documentação de engenharia', 'Operação: alertas e versões assinadas'])
      expect(about).toContain(`title: '${t}'`);
  });

  it('WEB-568-13 versão 5.68.0 ou mais nova', () => {
    // 5.69.0: a versão segue subindo; o que este teste prende é que ela nunca volta para antes da 5.68.0
    const [maj, min] = String(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).split('.').map(Number);
    expect(maj > 5 || (maj === 5 && min >= 68)).toBe(true);
  });
});
