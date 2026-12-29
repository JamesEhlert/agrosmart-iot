/**
 * =====================================================================================
 * ARQUIVO: src/app/router/lazyPages.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-11-26T00:00:00Z (UTC)
 * VERSÃO: v5.43.0 (páginas sob demanda)
 * PROPÓSITO: Cada página vira um arquivo separado, baixado só quando é aberta.
 *            `preloadRoute('/logs')` adianta o download quando o mouse passa, o dedo
 *            toca ou o teclado foca o item do menu, então a troca de tela continua
 *            instantânea. Falha de rede ao pré-carregar é ignorada (a página tenta de
 *            novo ao abrir).
 * =====================================================================================
 */
import React from 'react';
import { reloadOnceIfStale, shouldReloadForChunkError } from '../../shared/lib/lazyModule';

type PageModule = { default: React.ComponentType };
export type PreloadablePage = React.LazyExoticComponent<React.ComponentType> & { preload: () => Promise<PageModule> };

// v5.89.0: a regra da recarga única mora em shared/lib/lazyModule (usada também pelo Firestore sob demanda)
export { shouldReloadForChunkError };

function lazyPage(load: () => Promise<PageModule>): PreloadablePage {
  let pending: Promise<PageModule> | null = null;
  const once = () => {
    if (!pending) pending = load().catch((err) => { pending = null; throw err; });
    return pending;
  };
  const Comp = React.lazy(() => once().catch((err) => { reloadOnceIfStale(err); throw err; })) as PreloadablePage;
  Comp.preload = once;
  return Comp;
}

// v5.89.0 (WEB-PERF-03): a moldura da área logada (menu, sino, seletor de estação) também vem sob demanda
export const AppShell = lazyPage(() => import('../layouts/AppShell').then((m) => ({ default: m.AppShell })));
export const MonitorPage = lazyPage(() => import('../../pages/MonitorPage').then((m) => ({ default: m.MonitorPage })));
export const ChartsPage = lazyPage(() => import('../../pages/ChartsPage').then((m) => ({ default: m.ChartsPage })));
export const ReadingsHistoryPage = lazyPage(() => import('../../pages/ReadingsHistoryPage').then((m) => ({ default: m.ReadingsHistoryPage })));
export const SchedulesPage = lazyPage(() => import('../../pages/SchedulesPage').then((m) => ({ default: m.SchedulesPage })));
export const LogsPage = lazyPage(() => import('../../pages/LogsPage').then((m) => ({ default: m.LogsPage })));
export const SettingsPage = lazyPage(() => import('../../pages/SettingsPage').then((m) => ({ default: m.SettingsPage })));
export const AboutProjectPage = lazyPage(() => import('../../pages/AboutProjectPage').then((m) => ({ default: m.AboutProjectPage })));
export const PublicAboutPage = lazyPage(() => import('../../pages/PublicAboutPage').then((m) => ({ default: m.PublicAboutPage })));
export const DesignSystemPage = lazyPage(() => import('../../pages/DesignSystemPage').then((m) => ({ default: m.DesignSystemPage })));
export const NotFoundPage = lazyPage(() => import('../../pages/NotFoundPage').then((m) => ({ default: m.NotFoundPage })));

export const ROUTE_PAGES: Record<string, PreloadablePage> = {
  '/monitor': MonitorPage,
  '/charts': ChartsPage,
  '/readings': ReadingsHistoryPage,
  '/schedules': SchedulesPage,
  '/logs': LogsPage,
  '/settings': SettingsPage,
  '/about': AboutProjectPage,
  '/sobre': PublicAboutPage,
  '/design': DesignSystemPage,
};

export function preloadRoute(path: string): void {
  const page = ROUTE_PAGES[path];
  if (page) page.preload().catch(() => { /* tenta de novo ao abrir */ });
}

/** Props para itens de menu: pré-carrega no mouse, no toque e no foco do teclado. */
export function preloadHandlers(path: string) {
  const go = () => preloadRoute(path);
  return { onMouseEnter: go, onFocus: go, onTouchStart: go };
}
