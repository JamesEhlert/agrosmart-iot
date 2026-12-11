/**
 * Lê arquivos de fora do web-app nos dois layouts do projeto (5.78.1).
 *
 * Privado:  web-app/firestore.rules, web-app/rules-tests/, backend/LambdasFuncs/
 * Público:  cloud/firebase/firestore.rules, cloud/firebase/rules-tests/, cloud/aws/lambdas/,
 *           .github/workflows/web.yml (no privado: public-docs/.github/workflows/web.yml)
 *           (o site fica em apps/web/; ver tools/publish/publish-allowlist.txt, linhas MAP)
 *
 * Tenta o caminho do privado e depois o do público. Se nenhum existir, FALHA com a lista
 * do que foi procurado (nunca pula o teste em silêncio).
 */
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';

/** Raiz do web-app (privado: web-app/; público: apps/web/). */
const WEB_ROOT = resolve(__dirname, '..', '..');

const CANDIDATOS = {
  firestoreRules: ['firestore.rules', '../../cloud/firebase/firestore.rules'],
  rulesTests: ['rules-tests/tests/firestore.rules.test.mjs', '../../cloud/firebase/rules-tests/tests/firestore.rules.test.mjs'],
  lambdas: ['../backend/LambdasFuncs', '../../cloud/aws/lambdas'],
  // 5.81.0 (TA-06): workflow do site do público (no privado fica em public-docs/, exportado para a raiz)
  webWorkflow: ['../public-docs/.github/workflows/web.yml', '../../.github/workflows/web.yml'],
} as const;

function primeiroExistente(relativos: readonly string[]): string {
  const caminhos = relativos.map((r) => resolve(WEB_ROOT, r));
  const achado = caminhos.find((c) => existsSync(c));
  if (!achado) throw new Error(`arquivo não encontrado em nenhum layout: ${relativos.join(' | ')}`);
  return achado;
}

const ler = (caminho: string) => readFileSync(caminho, 'utf8').replace(/\r\n/g, '\n');

export const readFirestoreRules = () => ler(primeiroExistente(CANDIDATOS.firestoreRules));
export const readRulesTests = () => ler(primeiroExistente(CANDIDATOS.rulesTests));
export const readPublicWebWorkflow = () => ler(primeiroExistente(CANDIDATOS.webWorkflow));
/** `rel` é relativo à pasta das Lambdas, ex.: 'AgroSmart_V5_SendCommand/sendcommand/demo_view.py'. */
export const readLambdaFile = (rel: string) => ler(resolve(primeiroExistente(CANDIDATOS.lambdas), rel));
/** Só para o teste da própria função (WEB-5781). */
export const _candidatos = CANDIDATOS;
export const _primeiroExistente = primeiroExistente;
