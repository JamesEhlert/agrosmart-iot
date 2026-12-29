/**
 * =====================================================================================
 * ARQUIVO: src/shared/config/firebase.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-23T11:30:00Z
 * VERSÃO: v5.89.0 (Firestore sai daqui, WEB-PERF-03); v5.59.0 (código do App Check removido); v5.56.1 (avisos do SDK no registro de
 *         diagnóstico); v5.55.0 (App Check desligado); v5.34.0
 * PROPÓSITO: Inicializa e exporta as instâncias Singleton do Firebase Authentication e do
 *            provedor Google OAuth 2.0. O Cloud Firestore fica em `./firestore.ts`.
 * CHANGELOG:
 * - v5.59.0: App Check e reCAPTCHA removidos do site (decisão do titular em 2026-12-01: nada
 *            pode impedir um recrutador de usar o sistema). Os itens v5.33/v5.34 abaixo são
 *            histórico; o código está na tag web-v5.58.0 se um dia for preciso religar.
 * - v5.34.0 (Fase 4.0-A): o App Check so e ligado DEPOIS que o script do reCAPTCHA Enterprise
 *            carrega e fica pronto (limite de 4 s, em segundo plano). Motivo: o SDK do App Check
 *            espera o reCAPTCHA sem tempo limite, e o Auth e o Firestore esperam o App Check; numa
 *            rede ou extensao que bloqueia o reCAPTCHA, o site travaria. Agora, sem reCAPTCHA, o
 *            site segue sem App Check (o servidor esta em modo log). O Firestore aceita o App
 *            Check ligado depois dele (suporte oficial do SDK).
 * - v5.33.0 (Fase 2C.3): inicializa o Firebase App Check (reCAPTCHA Enterprise, invisivel,
 *            renovacao automatica) ANTES de Auth/Firestore, para o Firestore anexar o token.
 *            Desligado em testes (MODE=test) e fora do navegador.
 * - v5.24.3: Inicialização segura evitando duplicação em Hot Module Replacement (HMR).
 * =====================================================================================
 */

import { initializeApp, getApps, getApp } from 'firebase/app';
import { getAuth, GoogleAuthProvider } from 'firebase/auth';
import { startFirebaseSdkLogCapture } from '../lib/sdkLogCapture';
import { EnvConfig } from './env';

/** Instância principal da aplicação Firebase (`agrosmart-v5`). */
export const firebaseApp =
  getApps().length > 0 ? getApp() : initializeApp(EnvConfig.firebase);

/** Instância Singleton do serviço de autenticação Firebase Auth. */
export const firebaseAuth = getAuth(firebaseApp);

// v5.89.0 (WEB-PERF-03): o Firestore mora em `./firestore.ts` e só é baixado depois do login
// (ou adiantado por `firestoreOnDemand.ts`); este arquivo é carregado pela tela de login.

// v5.56.1: avisos/erros do SDK do Firebase vão para o registro de diagnóstico
startFirebaseSdkLogCapture();

/** Provedor configurado para Login Social com conta Google. */
export const googleAuthProvider = new GoogleAuthProvider();
googleAuthProvider.setCustomParameters({
  prompt: 'select_account',
});
