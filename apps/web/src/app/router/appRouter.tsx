/**
 * =====================================================================================
 * ARQUIVO: src/app/router/appRouter.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-24T09:00:00Z (UTC)
 * VERSÃO: v5.43.0 (páginas sob demanda com pré-carga, esqueleto de página e 404)
 * PROPÓSITO: Roteador principal com rotas separadas para Gráficos (`/charts`),
 *            Histórico de Leituras (`/readings`) e Guia & Simulador (`/about`).
 * =====================================================================================
 */

import { Suspense, useEffect } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { Sprout } from 'lucide-react';
import { useAuth } from '../../features/auth/hooks/useAuth';
import { LoginPage } from '../../pages/LoginPage';
// v5.43.0: páginas sob demanda (cada uma num arquivo próprio, pré-carregadas pelo menu)
import {
  AboutProjectPage,
  AppShell,
  ChartsPage,
  DesignSystemPage,
  LogsPage,
  MonitorPage,
  NotFoundPage,
  PublicAboutPage,
  ReadingsHistoryPage,
  SchedulesPage,
  SettingsPage,
} from './lazyPages';
import { FullPageFallback, PageFallback } from './PageFallback';
import { clearReturnTo, peekReturnTo, rememberReturnTo } from './returnTo';

// web 5.88.0 (WEB-DEEPLINK-01): esta página já teve alguém com sessão? Se sim, cair no login é
// saída ou expiração (não link direto) e o destino NÃO é guardado: a próxima conta começa no Monitor.
let hadSessionInThisPage = false;

/** Sem sessão numa página interna: guarda o destino (só caminho interno conhecido) e vai ao login. */
function RememberAndGoToLogin() {
  const location = useLocation();
  if (!hadSessionInThisPage) rememberReturnTo(`${location.pathname}${location.search}${location.hash}`);
  return <Navigate to="/login" replace />;
}

/** Acabou de entrar: volta ao destino guardado, ou ao Monitor. */
function AfterLogin() {
  const target = peekReturnTo() ?? '/monitor';
  useEffect(() => {
    clearReturnTo();
  }, []);
  return <Navigate to={target} replace />;
}

function SplashLoadingScreen() {
  return (
    <div className="min-h-screen min-h-dvh flex flex-col items-center justify-center bg-canvas">
      <div className="p-4 rounded-full bg-brand-soft/50 text-brand mb-4">
        <Sprout className="w-10 h-10" />
      </div>
      <h1 className="text-xl font-bold text-ink">AgroSmart V5</h1>
      <div className="mt-5 w-7 h-7 border-4 border-brand border-t-transparent rounded-full animate-spin" />
    </div>
  );
}

export function AppRouter() {
  const { user, isAuthLoading } = useAuth();

  // v5.43.0: com login confirmado, já baixa o Monitor (primeira tela) em paralelo.
  useEffect(() => {
    if (user) {
      // v5.89.0 (WEB-PERF-03): a moldura da área logada também é baixada só depois do login
      AppShell.preload().catch(() => { /* tenta de novo ao abrir */ });
      MonitorPage.preload().catch(() => { /* tenta de novo ao abrir */ });
    }
  }, [user]);

  if (isAuthLoading) {
    return <SplashLoadingScreen />;
  }

  if (user) hadSessionInThisPage = true;

  return (
    <BrowserRouter>
      {user ? (
        <Routes>
          <Route element={<Suspense fallback={<SplashLoadingScreen />}><AppShell /></Suspense>}>
            <Route path="/" element={<Navigate to="/monitor" replace />} />
            <Route path="/monitor" element={<Suspense fallback={<PageFallback />}><MonitorPage /></Suspense>} />
            <Route path="/charts" element={<Suspense fallback={<PageFallback />}><ChartsPage /></Suspense>} />
            <Route path="/readings" element={<Suspense fallback={<PageFallback />}><ReadingsHistoryPage /></Suspense>} />
            <Route path="/schedules" element={<Suspense fallback={<PageFallback />}><SchedulesPage /></Suspense>} />
            <Route path="/logs" element={<Suspense fallback={<PageFallback />}><LogsPage /></Suspense>} />
            <Route path="/settings" element={<Suspense fallback={<PageFallback />}><SettingsPage /></Suspense>} />
            <Route path="/about" element={<Suspense fallback={<PageFallback />}><AboutProjectPage /></Suspense>} />
            {/* v5.44.0: vitrine do design system */}
            <Route path="/design" element={<Suspense fallback={<PageFallback />}><DesignSystemPage /></Suspense>} />
            <Route path="/sobre" element={<Navigate to="/about" replace />} />
            <Route path="/history" element={<Navigate to="/charts" replace />} />
            <Route path="/login" element={<AfterLogin />} />
            {/* v5.43.0: endereço inexistente mostra uma página 404 em vez de voltar ao Monitor calado */}
            <Route path="*" element={<Suspense fallback={<PageFallback />}><NotFoundPage /></Suspense>} />
          </Route>
        </Routes>
      ) : (
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          {/* v5.41.0: apresentação pública (estática, sem dados da estação) */}
          <Route path="/sobre" element={<Suspense fallback={<FullPageFallback />}><PublicAboutPage /></Suspense>} />
          <Route path="/about" element={<Navigate to="/sobre" replace />} />
          <Route path="*" element={<RememberAndGoToLogin />} />
        </Routes>
      )}
    </BrowserRouter>
  );
}