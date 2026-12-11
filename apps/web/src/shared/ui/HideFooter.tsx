/**
 * ARQUIVO: src/shared/ui/HideFooter.tsx — v5.80.1 (UX-30)
 * Botão "Ocultar" no FIM de uma parte que abriu (detalhes, explicação, etapas). Antes só dava
 * para fechar pelo mesmo link de cima, que no celular fica fora da tela depois de ler tudo
 * (pedido do titular, 11/12/2026). Ao fechar, a tela volta para o botão que abriu e o foco vai
 * para ele, assim ninguém se perde na página.
 */
import type { RefObject } from 'react';
import { ChevronUp } from 'lucide-react';
import { cn } from './cn';

function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export function HideFooter({ label = 'Ocultar detalhes', onHide, returnTo, className, testId }: {
  label?: string;
  onHide: () => void;
  /** Botão que abriu a parte: recebe a rolagem e o foco depois de fechar. */
  returnTo?: RefObject<HTMLElement | null>;
  className?: string;
  testId?: string;
}) {
  return (
    <button
      type="button"
      data-testid={testId ?? 'hide-footer'}
      onClick={() => {
        onHide();
        const el = returnTo?.current;
        if (el) {
          el.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'nearest' });
          try { el.focus({ preventScroll: true }); } catch { /* navegador antigo */ }
        }
      }}
      className={cn(
        'mt-3 w-full inline-flex items-center justify-center gap-1 rounded-xl border border-line px-3 py-2',
        'text-xs font-bold text-ink-soft hover:bg-sunken transition',
        'focus:outline-none focus-visible:ring-2 focus-visible:ring-brand',
        className,
      )}
    >
      <ChevronUp className="w-4 h-4" aria-hidden="true" />
      {label}
    </button>
  );
}
