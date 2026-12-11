/**
 * Testes da 5.76.0: página Sobre com o conteúdo de 11/12/2026 e números que não envelhecem
 * (regras do banco contadas na suíte real; testes do site iguais ao piso mostrado).
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { SITE_TESTS_FLOOR } from '../pages/AboutProjectPage';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8').replace(/\r\n/g, '\n');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
const about = src('pages/AboutProjectPage.tsx');
const explorer = src('features/about/ArchitectureExplorer.tsx');

describe('WEB-576 página Sobre (conteúdo de 11/12/2026)', () => {
  it('WEB-576-01 linha do tempo com os marcos de dez/2026 (OTA sem cabo, solo, telas, testes com 1 comando)', () => {
    for (const t of ['Firmware atualizado só pela internet', 'Sensor de solo que explica a falha', 'Telas mais simples', 'Testes com um comando']) {
      expect(about).toContain(`when: 'dez/2026', title: '${t}'`);
    }
  });

  it('WEB-576-02 número de testes das regras = testes reais da suíte do emulador (Sobre e explorador)', () => {
    const rules = readFileSync(resolve(__dirname, '../../rules-tests/tests/firestore.rules.test.mjs'), 'utf8');
    const total = (rules.match(/^\s*(it|test)\(/gm) ?? []).length;
    expect(total).toBeGreaterThan(0);
    expect(about).toContain(`{ value: '${total}', label: 'testes das regras do banco'`);
    expect(explorer).toContain(`'${total} de ${total} testes das regras a cada mudança.'`);
  });

  it('WEB-576-03 explorador da arquitetura usa o mesmo piso de testes do site', () => {
    expect(explorer).toContain(`Mais de ${SITE_TESTS_FLOOR} testes automáticos`);
  });

  it('WEB-576-04 provas: 10 números em 2 linhas de 5, com a retomada do OTA e o comando único', () => {
    const bloco = about.slice(about.indexOf('const TEST_STATS'), about.indexOf('const MILESTONES'));
    expect((bloco.match(/^\s*\{ value: /gm) ?? []).length).toBe(10);
    expect(bloco).toContain("value: '9/9', label: 'retomadas do download no OTA'");
    expect(bloco).toContain("value: '1 comando'");
    expect(about).toContain('grid grid-cols-2 lg:grid-cols-5 gap-3">\n          {TEST_STATS');
  });

  it('WEB-576-05 decisões em grade cheia (múltiplo de 3) com OTA, memória e erros', () => {
    const bloco = about.slice(about.indexOf('const DECISIONS'), about.indexOf('const SENSORS'));
    const n = (bloco.match(/problem: '/g) ?? []).length;
    expect(n % 3).toBe(0);
    expect(bloco).toContain('Download que continua de onde parou');
    expect(bloco).toContain('Um tradutor único de erros');
  });

  it('WEB-576-06 página pública sem dado pessoal: sem e-mail, telefone ou coordenadas', () => {
    for (const s of [about, explorer, src('features/about/AuthorContact.tsx'), src('pages/PublicAboutPage.tsx')]) {
      const code = semComentarios(s);
      expect(code).not.toMatch(/[\w.+-]+@[\w-]+\.[a-z]{2,}/i);
      expect(code).not.toMatch(/\(?\d{2}\)?\s?9?\d{4}-\d{4}/);
      expect(code).not.toMatch(/-\d{1,2}\.\d{3,}/);
      expect(code).not.toMatch(/mailto:|tel:/);
    }
  });

  it('WEB-576-07 próximos passos sem item já feito e com o que vem agora', () => {
    const bloco = about.slice(about.indexOf('const ROADMAP'), about.indexOf('export function AboutProjectPage'));
    expect(bloco).toContain('Calibração do sensor de solo na terra do jardim');
    expect(bloco).toContain('tempo de rega em segundos');
    expect(bloco).not.toMatch(/Repositório reproduzível|CI no GitHub/);
  });
});
