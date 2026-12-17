/**
 * ARQUIVO: src/shared/lib/sidebarState.ts — v5.83.0 (UX-31)
 * Menu lateral recolhível do computador. Regras puras (testadas) + um hook pequeno.
 *  - A pessoa escolhe (botão no topo ou tecla "["): a escolha vale em todas as telas e fica
 *    guardada só neste navegador (uma palavra no localStorage; nada vai ao servidor).
 *  - Sem escolha guardada: telas de 1024 a 1279 px (notebook pequeno) começam com a faixa de
 *    ícones, porque ali o menu aberto ocupa 28 % da largura; de 1280 px para cima começa aberto.
 *  - O menu NÃO recolhe sozinho ao trocar de tela (menu que muda de lugar sem pedido desorienta).
 */
import { useCallback, useEffect, useState } from 'react';

export const SIDEBAR_STORAGE_KEY = 'agrosmart.sidebar';
/** A partir desta largura o menu começa aberto quando não há escolha guardada. */
export const SIDEBAR_AUTO_EXPAND_MIN_PX = 1280;
/** Evento para outras partes da tela (paleta de comandos, atalho) pedirem a troca. */
export const SIDEBAR_TOGGLE_EVENT = 'agrosmart:sidebar-toggle';

export type SidebarPref = 'collapsed' | 'expanded';

export function parseSidebarPref(raw: string | null | undefined): SidebarPref | null {
  return raw === 'collapsed' || raw === 'expanded' ? raw : null;
}

export function loadSidebarPref(storage: Pick<Storage, 'getItem'> | null): SidebarPref | null {
  try {
    return parseSidebarPref(storage?.getItem(SIDEBAR_STORAGE_KEY));
  } catch {
    return null;
  }
}

export function saveSidebarPref(pref: SidebarPref, storage: Pick<Storage, 'setItem'> | null): void {
  try {
    storage?.setItem(SIDEBAR_STORAGE_KEY, pref);
  } catch {
    /* sem armazenamento: vale só nesta aba */
  }
}

/** A escolha da pessoa manda; sem escolha, decide a largura da tela. */
export function resolveSidebarCollapsed(pref: SidebarPref | null, viewportWidth: number): boolean {
  if (pref) return pref === 'collapsed';
  return viewportWidth < SIDEBAR_AUTO_EXPAND_MIN_PX;
}

/** Tecla "[" sozinha (sem Ctrl/Alt/⌘) alterna o menu, como em outros painéis. */
export function isSidebarToggleKey(e: Pick<KeyboardEvent, 'key' | 'ctrlKey' | 'metaKey' | 'altKey'>): boolean {
  return e.key === '[' && !e.ctrlKey && !e.metaKey && !e.altKey;
}

export function requestSidebarToggle(): void {
  window.dispatchEvent(new CustomEvent(SIDEBAR_TOGGLE_EVENT));
}

function safeStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function viewportWidth(): number {
  return typeof window === 'undefined' ? SIDEBAR_AUTO_EXPAND_MIN_PX : window.innerWidth;
}

export function useSidebarCollapsed(): { collapsed: boolean; toggle: () => void } {
  const [pref, setPref] = useState<SidebarPref | null>(() => loadSidebarPref(safeStorage()));
  const [width, setWidth] = useState<number>(viewportWidth);

  // Só importa cruzar a fronteira dos 1280 px: um ouvinte de media query, sem "resize" a cada pixel.
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return undefined;
    const mq = window.matchMedia(`(min-width: ${SIDEBAR_AUTO_EXPAND_MIN_PX}px)`);
    const onChange = () => setWidth(viewportWidth());
    mq.addEventListener?.('change', onChange);
    return () => mq.removeEventListener?.('change', onChange);
  }, []);

  const collapsed = resolveSidebarCollapsed(pref, width);

  const toggle = useCallback(() => {
    setPref((prev) => {
      const next: SidebarPref = resolveSidebarCollapsed(prev, viewportWidth()) ? 'expanded' : 'collapsed';
      saveSidebarPref(next, safeStorage());
      return next;
    });
  }, []);

  useEffect(() => {
    window.addEventListener(SIDEBAR_TOGGLE_EVENT, toggle);
    return () => window.removeEventListener(SIDEBAR_TOGGLE_EVENT, toggle);
  }, [toggle]);

  return { collapsed, toggle };
}
