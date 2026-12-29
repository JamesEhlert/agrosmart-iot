/**
 * ARQUIVO: src/shared/lib/perfDiagnostics.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.89.0 (WEB-PERF-03)
 * PROPÓSITO: Medir, no aparelho de quem usa, quando a primeira tela apareceu e quanto código veio,
 *            e gravar UMA linha no registro de diagnóstico (`perf.first_screen`). A auditoria de
 *            21/12 apontou que o desempenho só era medido em laboratório; com isto o registro que o
 *            titular já baixa mostra, por exemplo, em quantos milissegundos o login apareceu no
 *            celular dele e quantos KB de código vieram. Completa o `perf.page_load` (Fase 4.0-B), que
 *            já grava os tempos de rede e de carga da navegação.
 *
 * Sem serviço externo e sem biblioteca: usa só o que o navegador já mede (Performance API). Nada
 * sai do aparelho. Grava apenas o caminho da página (sem `?parâmetros`), tempos e tamanhos.
 */
import { logWebDiagnostic } from './diagnostics';

export interface ResourceLike {
  name: string;
  initiatorType?: string;
  transferSize?: number;
  decodedBodySize?: number;
}
export interface FirstScreenInput {
  pathname: string;
  fcpMs: number | null;
  lcpMs: number | null;
  cls: number | null;
  resources: ResourceLike[];
  origin: string;
}

const ms = (v: number | null | undefined): number | null =>
  typeof v === 'number' && Number.isFinite(v) && v > 0 ? Math.round(v) : null;
const kb = (bytes: number): number => Math.round((bytes / 1024) * 10) / 10;

/** Só o caminho, no máximo 80 caracteres: nunca `?device=...`, `#...` nem endereço de fora. */
export function safePath(pathname: string): string {
  const clean = (pathname || '/').split(/[?#]/)[0];
  return clean.startsWith('/') ? clean.slice(0, 80) : '/';
}

/** Monta o resumo a partir das medidas do navegador (função pura: é ela que os testes exercitam). */
export function summarizeFirstScreen(input: FirstScreenInput): Record<string, unknown> {
  const scripts = input.resources.filter((r) => {
    if (!r.name.startsWith(`${input.origin}/`)) return false;
    return /\.js(\?|$)/.test(r.name);
  });
  const transferred = scripts.reduce((s, r) => s + (r.transferSize ?? 0), 0);
  const decoded = scripts.reduce((s, r) => s + (r.decodedBodySize ?? 0), 0);
  return {
    path: safePath(input.pathname),
    fcp_ms: ms(input.fcpMs),
    lcp_ms: ms(input.lcpMs),
    cls: input.cls === null ? null : Math.round(input.cls * 1000) / 1000,
    js_files: scripts.length,
    js_from_cache: scripts.filter((r) => (r.transferSize ?? 0) === 0 && (r.decodedBodySize ?? 0) > 0).length,
    js_kb_network: kb(transferred),
    js_kb_decoded: kb(decoded),
  };
}

export const FIRST_SCREEN_LOG_DELAY_MS = 8_000;

let started = false;
/**
 * Liga a medição (uma vez por página). A linha é gravada 8 s depois da abertura ou quando a aba
 * vai para segundo plano, o que vier primeiro. Navegador sem a API: não grava nada e não quebra.
 */
export function startPerfDiagnostics(): void {
  if (started) return;
  started = true;
  try {
    if (typeof window === 'undefined' || typeof performance === 'undefined' || typeof performance.getEntriesByType !== 'function') return;
    let lcpMs: number | null = null;
    let cls: number | null = null;
    const observers: PerformanceObserver[] = [];
    const observe = (type: string, onEntry: (e: PerformanceEntry) => void) => {
      try {
        const po = new PerformanceObserver((list) => list.getEntries().forEach(onEntry));
        po.observe({ type, buffered: true } as PerformanceObserverInit);
        observers.push(po);
      } catch {
        /* tipo não suportado neste navegador (ex.: Safari antigo): o campo fica nulo */
      }
    };
    observe('largest-contentful-paint', (e) => { lcpMs = e.startTime; });
    observe('layout-shift', (e) => {
      const shift = e as PerformanceEntry & { value?: number; hadRecentInput?: boolean };
      if (!shift.hadRecentInput && typeof shift.value === 'number') cls = (cls ?? 0) + shift.value;
    });

    let done = false;
    const report = () => {
      if (done) return;
      done = true;
      globalThis.clearTimeout(timer);
      document.removeEventListener('visibilitychange', onHidden);
      observers.forEach((po) => po.disconnect());
      try {
        const fcp = performance.getEntriesByType('paint').find((p) => p.name === 'first-contentful-paint');
        logWebDiagnostic('INFO', 'perf.first_screen', summarizeFirstScreen({
          pathname: window.location.pathname,
          fcpMs: fcp ? fcp.startTime : null,
          lcpMs,
          cls,
          resources: performance.getEntriesByType('resource') as unknown as ResourceLike[],
          origin: window.location.origin,
        }));
      } catch {
        /* medir nunca pode atrapalhar o uso */
      }
    };
    const onHidden = () => { if (document.visibilityState === 'hidden') report(); };
    const timer = globalThis.setTimeout(report, FIRST_SCREEN_LOG_DELAY_MS);
    document.addEventListener('visibilitychange', onHidden);
  } catch {
    /* sem medição: segue normalmente */
  }
}
