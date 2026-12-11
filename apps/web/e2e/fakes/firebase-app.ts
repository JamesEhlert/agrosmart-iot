/**
 * TA-06 (web 5.81.0): `firebase/app` de mentira para o teste de ponta a ponta.
 * Só é usado pelo `e2e/vite.e2e.config.ts` (alias). O build de produção nunca o enxerga
 * (guarda WEB-581-02).
 */
export class FirebaseError extends Error {
  code: string;
  constructor(code: string, message: string) {
    super(message);
    this.code = code;
    this.name = 'FirebaseError';
  }
}

type FakeApp = { name: string; options: unknown };
const apps: FakeApp[] = [];

export function initializeApp(options: unknown): FakeApp {
  const app = { name: '[DEFAULT]', options };
  apps.push(app);
  return app;
}
export function getApps(): FakeApp[] {
  return apps;
}
export function getApp(): FakeApp | undefined {
  return apps[0];
}
export function onLog(): void {}
