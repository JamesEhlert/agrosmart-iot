/**
 * ARQUIVO: src/shared/config/firestoreKit.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.89.0 (WEB-PERF-03)
 * PROPÓSITO: O pouco do Firestore que a sessão usa logo depois do login (conferir o titular,
 *            criar `users/{uid}` e escutar esse documento). NUNCA importar este arquivo direto de
 *            código que roda antes do login: use `loadFirestore()`.
 */
export { firestoreDb } from './firestore';
export { doc, getDoc, getDocFromServer, onSnapshot, serverTimestamp, setDoc } from 'firebase/firestore';
