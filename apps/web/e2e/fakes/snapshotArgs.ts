/**
 * web 5.81.3 (E2E-FAKE-SNAP-01): formas de chamada do `onSnapshot`, num arquivo sem `window` para o
 * vitest testar o próprio falso (`src/test/web_5813.test.ts`). Usado por `firebase-firestore.ts`.
 */
type SnapNext = (snap: unknown) => void;
type SnapError = (e: unknown) => void;

/**
 * As formas de `onSnapshot` do Firebase 11 (depois do `ref`):
 *   (next, error?) · ({ next, error }) · (opções, next, error?) · (opções, { next, error }).
 * Devolve `null` quando nenhuma forma bate (o chamador registra o erro do falso).
 */
export function parseSnapshotArgs(a: unknown, b?: unknown, c?: unknown): { next: SnapNext; error?: SnapError } | null {
  const isFn = (v: unknown): v is (...x: unknown[]) => void => typeof v === 'function';
  const observer = (v: unknown) =>
    v && typeof v === 'object' && isFn((v as { next?: unknown }).next)
      ? { next: (v as { next: SnapNext }).next, error: (v as { error?: SnapError }).error }
      : null;
  if (isFn(a)) return { next: a, error: isFn(b) ? b : undefined };
  const asObserver = observer(a);
  if (asObserver) return asObserver;
  // `a` são as opções (`{ includeMetadataChanges }` ou `{ source }`).
  if (isFn(b)) return { next: b, error: isFn(c) ? c : undefined };
  return observer(b);
}
