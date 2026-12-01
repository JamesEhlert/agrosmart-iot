/**
 * ARQUIVO: src/shared/ui/UpdateBanner.tsx — v5.53.0 (posição fixa vem do bloco de faixas do AppShell); v5.52.0
 * Faixa "Nova versão disponível". Verifica `/version.json` 10 s depois de abrir, a cada
 * 15 min com a aba visível, ao voltar para a aba e quando a internet volta (no máximo uma
 * vez por minuto). Nunca recarrega sozinho: "Atualizar agora" recarrega; "Depois" esconde
 * o aviso desta publicação até a aba ser fechada.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { APP_BUILD_UTC, APP_VERSION } from '../config/appInfo';
import { logWebDiagnostic } from '../lib/diagnostics';
import {
  CHECK_INTERVAL_MS,
  FIRST_CHECK_DELAY_MS,
  fetchRemoteBuild,
  isDifferentBuild,
  shouldCheck,
  type RemoteBuild,
} from '../lib/appUpdate';

const DISMISS_KEY = 'agrosmart.updateDismissedBuild';

function readDismissed(): string | null {
  try { return sessionStorage.getItem(DISMISS_KEY); } catch { return null; }
}

export function useAppUpdate(): { remote: RemoteBuild | null; dismiss: () => void } {
  const [remote, setRemote] = useState<RemoteBuild | null>(null);
  const [dismissed, setDismissed] = useState<string | null>(readDismissed);
  const lastCheck = useRef<number | null>(null);
  const reported = useRef<string | null>(null);

  const check = useCallback(async (force = false) => {
    const now = Date.now();
    if (!shouldCheck(now, lastCheck.current, force)) return;
    lastCheck.current = now;
    const r = await fetchRemoteBuild();
    if (!isDifferentBuild({ version: APP_VERSION, buildUtc: APP_BUILD_UTC }, r) || !r) return;
    setRemote(r);
    if (reported.current !== r.build_utc) {
      reported.current = r.build_utc;
      logWebDiagnostic('INFO', 'app.update_available', { remote_version: r.version, remote_build_utc: r.build_utc });
    }
  }, []);

  useEffect(() => {
    const first = window.setTimeout(() => { void check(true); }, FIRST_CHECK_DELAY_MS);
    const periodic = window.setInterval(() => {
      if (document.visibilityState === 'visible') void check();
    }, CHECK_INTERVAL_MS);
    const onVisible = () => { if (document.visibilityState === 'visible') void check(); };
    const onOnline = () => { void check(); };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('online', onOnline);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(periodic);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('online', onOnline);
    };
  }, [check]);

  const dismiss = useCallback(() => {
    if (!remote) return;
    try { sessionStorage.setItem(DISMISS_KEY, remote.build_utc); } catch { /* sem sessionStorage: esconde só agora */ }
    setDismissed(remote.build_utc);
  }, [remote]);

  return { remote: remote && remote.build_utc !== dismissed ? remote : null, dismiss };
}

export function UpdateBanner() {
  const { remote, dismiss } = useAppUpdate();
  if (!remote) return null;
  return (
    <div role="status" aria-live="polite" data-testid="update-banner"
      className="bg-sky-50 border-b border-sky-300 text-sky-900 px-4 lg:px-8 py-2 text-xs sm:text-sm font-semibold flex flex-wrap items-center gap-x-3 gap-y-1">
      <RefreshCw className="w-4 h-4 shrink-0" aria-hidden="true" />
      <span className="flex-1 min-w-[12rem]">
        Nova versão do site disponível (v{remote.version}). Atualize para usar a versão mais recente.
      </span>
      <button type="button" onClick={() => window.location.reload()}
        className="rounded-lg bg-sky-700 hover:bg-sky-800 text-white px-3 py-1 font-bold focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400">
        Atualizar agora
      </button>
      <button type="button" onClick={dismiss}
        className="rounded-lg px-2 py-1 font-bold text-sky-800 hover:bg-sky-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400">
        Depois
      </button>
    </div>
  );
}
