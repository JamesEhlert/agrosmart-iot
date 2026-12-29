/**
 * ARQUIVO: src/shared/config/firestore.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.89.0 (WEB-PERF-03)
 * PROPÓSITO: Instância única do Cloud Firestore. Saiu de `firebase.ts` para que o login e a página
 *            Sobre pública NÃO baixem a biblioteca do Firestore (≈ 80 KB comprimidos): quem ainda
 *            não entrou não lê nada do banco. Só código da área logada importa este arquivo
 *            direto; o que roda antes do login usa `loadFirestore()` de `firestoreOnDemand.ts`.
 */
import { getFirestore } from 'firebase/firestore';
import { firebaseApp } from './firebase';

/** Instância Singleton do banco de dados em tempo real Cloud Firestore. */
export const firestoreDb = getFirestore(firebaseApp);
