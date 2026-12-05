/**
 * =====================================================================================
 * ARQUIVO: src/shared/lib/revealAnchor.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * VERSÃO: v5.57.0
 * PROPÓSITO: Leva a tela até um cartão (âncora) e o destaca por alguns segundos.
 *            Usado pelos links do sininho: antes eles só trocavam de página, e quem já
 *            estava na página não via nada acontecer (relato do teste de 03/12).
 *            - Espera a página (carregada sob demanda) desenhar o elemento (até ~3 s).
 *            - Tenta as âncoras em ordem (ex.: a agenda exata; senão, a lista de agendas).
 *            - Respeita "reduzir movimento" (rola sem animação).
 *            - Move o foco para o cartão (leitores de tela anunciam onde a pessoa chegou).
 * =====================================================================================
 */

/** Classe CSS do destaque temporário (definida em globals.css). */
export const ANCHOR_FLASH_CLASS = 'anchor-flash';
export const ANCHOR_FLASH_MS = 2400;
export const ANCHOR_WAIT_TRIES = 20;
export const ANCHOR_WAIT_DELAY_MS = 150;

function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** Primeiro elemento existente entre os ids, na ordem dada. */
export function findFirstAnchor(ids: readonly string[], doc: Pick<Document, 'getElementById'> = document): HTMLElement | null {
  for (const id of ids) {
    if (!id) continue;
    const el = doc.getElementById(id);
    if (el) return el;
  }
  return null;
}

/**
 * Rola até a primeira âncora que existir e a destaca. Resolve com o id encontrado, ou
 * `null` se nenhuma aparecer dentro do prazo (a página continua normal, sem erro).
 */
export function revealAnchor(ids: readonly string[], doc: Pick<Document, 'getElementById'> = document): Promise<string | null> {
  return new Promise((resolve) => {
    let tries = ANCHOR_WAIT_TRIES;
    const attempt = () => {
      const el = findFirstAnchor(ids, doc);
      if (el) {
        el.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' });
        if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1');
        try { el.focus({ preventScroll: true }); } catch { /* navegador antigo */ }
        el.classList.remove(ANCHOR_FLASH_CLASS);
        // força o navegador a reiniciar a animação se o mesmo cartão for destacado de novo
        void el.offsetWidth;
        el.classList.add(ANCHOR_FLASH_CLASS);
        globalThis.setTimeout(() => el.classList.remove(ANCHOR_FLASH_CLASS), ANCHOR_FLASH_MS);
        resolve(el.id);
        return;
      }
      if (tries <= 0) { resolve(null); return; }
      tries -= 1;
      globalThis.setTimeout(attempt, ANCHOR_WAIT_DELAY_MS);
    };
    attempt();
  });
}
