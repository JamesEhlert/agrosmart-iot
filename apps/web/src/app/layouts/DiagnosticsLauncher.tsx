/**
 * =====================================================================================
 * ARQUIVO: src/app/layouts/DiagnosticsLauncher.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-24T20:30:00Z (UTC)
 * VERSÃO: v5.38.0
 * PROPÓSITO: Botão discreto no cabeçalho que abre o "Registro de diagnóstico" num painel
 *            lateral (F1.1). v5.56.1: também para o CONVIDADO, sem precisar de `?diag=1`
 *            (o teste de 03/12 mostrou que só o navegador de quem usa revela certas falhas).
 *            O registro não tem segredos: UID só com prefixo, sem tokens nem e-mail.
 *            A captura de eventos continua sempre ligada na memória.
 * =====================================================================================
 */

import { lazy, Suspense, useEffect, useState } from 'react';
import { Activity, X } from 'lucide-react';

// v5.83.0 (PERF-01): o painel só é baixado quando alguém abre o diagnóstico (sai da primeira tela)
const DiagnosticsPanel = lazy(() => import('./DiagnosticsPanel').then((m) => ({ default: m.DiagnosticsPanel })));
import { DiagnosticsSummary, subscribeWebDiagnostics } from '../../shared/lib/diagnostics';

const DIAG_FLAG_KEY = 'agrosmart.diag';

/** `?diag=1` liga o painel nesta aba (vale até fechar a aba); `?diag=0` desliga. */
export function diagnosticsRequested(): boolean {
  try {
    const flag = new URLSearchParams(window.location.search).get('diag');
    if (flag === '1') window.sessionStorage.setItem(DIAG_FLAG_KEY, '1');
    if (flag === '0') window.sessionStorage.removeItem(DIAG_FLAG_KEY);
    return window.sessionStorage.getItem(DIAG_FLAG_KEY) === '1';
  } catch {
    return false;
  }
}

/** v5.47.0: abre o painel de qualquer lugar (ex.: folha "Mais" do celular). */
export const OPEN_DIAGNOSTICS_EVENT = 'agrosmart:diagnostics';
export function openDiagnostics(): void {
  window.dispatchEvent(new Event(OPEN_DIAGNOSTICS_EVENT));
}
/** O painel existe para esta conta? v5.56.1: sempre (titular e convidado). */
export function diagnosticsAvailable(_isDemoUser: boolean): boolean {
  return true;
}

export function DiagnosticsLauncher({ isDemoUser, buttonClassName = '' }: { isDemoUser: boolean; buttonClassName?: string }) {
  const [diagByUrl] = useState<boolean>(() => diagnosticsRequested());
  const [open, setOpen] = useState(false);
  const [summary, setSummary] = useState<DiagnosticsSummary | null>(null);

  useEffect(() => subscribeWebDiagnostics(setSummary), []);
  useEffect(() => {
    const onOpen = () => setOpen(true);
    window.addEventListener(OPEN_DIAGNOSTICS_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_DIAGNOSTICS_EVENT, onOpen);
  }, []);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  void diagByUrl; // v5.56.1: ?diag=1 continua aceito, mas não é mais necessário
  void isDemoUser;

  const errors = summary?.counts?.ERROR ?? 0;
  const warns = summary?.counts?.WARN ?? 0;

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        title="Registro de diagnóstico (testes de ponta a ponta)"
        className={`relative inline-flex items-center gap-1.5 p-2 sm:px-3 sm:py-1.5 rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-white text-xs font-bold transition ${buttonClassName}`}
      >
        <Activity className="w-4 h-4" aria-hidden="true" />
        {/* v5.89.0 (WEB-A11Y-03): o nome do botão vem do que se vê ("Diagnóstico 2"); abaixo de 1280 px a
            palavra fica só para o leitor de tela, e o número ganha "erros"/"avisos" escondido. */}
        <span className="sr-only xl:not-sr-only">Diagnóstico</span>
        {(errors > 0 || warns > 0) && (
          <span
            className={`absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full text-[11px] font-extrabold flex items-center justify-center ${
              errors > 0 ? 'bg-[#FF5252] text-white' : 'bg-amber-400 text-[#1C252C]'
            }`}
          >
            {errors > 0 ? errors : warns}
            <span className="sr-only"> {errors > 0 ? (errors === 1 ? 'erro' : 'erros') : warns === 1 ? 'aviso' : 'avisos'}</span>
          </span>
        )}
      </button>

      {open && (
        <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Registro de diagnóstico">
          <button type="button" aria-label="Fechar" className="absolute inset-0 bg-black/40 cursor-default" onClick={() => setOpen(false)} />
          <div className="relative w-full max-w-xl h-full bg-canvas shadow-2xl p-4 overflow-y-auto space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-extrabold text-ink">Ferramentas do titular</p>
                <p className="text-xs text-ink-muted">Registro JSONL em UTC para os testes de ponta a ponta. Não aparece para convidados.</p>
              </div>
              <button type="button" onClick={() => setOpen(false)} aria-label="Fechar painel" className="p-2 rounded-lg hover:bg-surface text-ink-muted">
                <X className="w-4 h-4" />
              </button>
            </div>
            <Suspense fallback={<p className="text-xs text-ink-muted" role="status">Abrindo o registro…</p>}>
              <DiagnosticsPanel />
            </Suspense>
          </div>
        </div>
      )}
    </>
  );
}
