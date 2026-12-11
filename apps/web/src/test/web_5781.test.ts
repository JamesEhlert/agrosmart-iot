/**
 * Testes da 5.78.1 (CI-PUB-01): os testes que leem arquivos de fora do web-app (regras do Firestore,
 * suíte das regras, Lambdas) funcionam nos dois layouts, privado e público. Antes disso, 4 testes
 * (WEB-573-13, WEB-574-21/22, WEB-576-02) quebravam o CI do repositório público com ENOENT.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { _primeiroExistente, readFirestoreRules, readLambdaFile, readRulesTests } from './repoFiles';

describe('WEB-5781 CI-PUB-01: arquivos de fora do web-app nos dois layouts', () => {
  it('WEB-5781-01 acha regras, suíte das regras e Lambdas no layout atual', () => {
    expect(readFirestoreRules()).toMatch(/^\/\/ VERSAO:/m);
    expect(readRulesTests()).toMatch(/^\s*(it|test)\(/m);
    expect(readLambdaFile('AgroSmart_V5_SendCommand/sendcommand/demo_view.py').length).toBeGreaterThan(0);
  });

  it('WEB-5781-02 caminho que não existe em nenhum layout FALHA (não pula em silêncio)', () => {
    expect(() => _primeiroExistente(['nao-existe.rules', '../../nao-existe.rules'])).toThrow(/nenhum layout/);
  });

  it('WEB-5781-03 nenhum teste lê esses arquivos por caminho fixo do privado (usa repoFiles)', () => {
    const dir = resolve(__dirname);
    const proibidos = [/'firestore\.rules'\), 'utf8'/, /rules-tests\/tests\/firestore\.rules\.test\.mjs'\)/, /backend\/LambdasFuncs\//];
    const culpados: string[] = [];
    for (const f of readdirSync(dir).filter((n) => /\.test\.tsx?$/.test(n) && n !== 'web_5781.test.ts')) {
      const s = readFileSync(resolve(dir, f), 'utf8');
      if (proibidos.some((re) => re.test(s))) culpados.push(f);
    }
    expect(culpados).toEqual([]);
  });
});
