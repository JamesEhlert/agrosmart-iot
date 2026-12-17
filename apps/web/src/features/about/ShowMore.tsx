/**
 * ARQUIVO: src/features/about/ShowMore.tsx — v5.83.0 (DOC-ABOUT-04)
 * Listas longas da página Sobre (linha do tempo, decisões, fluxos…) mostram o essencial e um
 * botão "Ver tudo". A página tinha cerca de 28 telas de altura no celular. Como em todo o site
 * (UX-30), o que abre tem "Ocultar", que devolve a rolagem ao começo da lista.
 */
import { useRef, useState, type ReactNode } from 'react';
import { ChevronDown, ChevronUp } from 'lucide-react';

/** Quais itens aparecem com a lista fechada: os primeiros ou os últimos (linha do tempo: os mais recentes). */
export function visibleSlice<T>(items: readonly T[], initial: number, expanded: boolean, from: 'start' | 'end' = 'start'): T[] {
  if (expanded || items.length <= initial) return [...items];
  return from === 'end' ? items.slice(items.length - initial) : items.slice(0, initial);
}

function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export function ShowMore<T>({ items, initial, from = 'start', moreLabel, children, testId }: {
  items: readonly T[];
  initial: number;
  from?: 'start' | 'end';
  /** Ex.: "Ver as 12 decisões". */
  moreLabel: string;
  children: (visible: T[], expanded: boolean) => ReactNode;
  testId?: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const top = useRef<HTMLDivElement>(null);
  const hasMore = items.length > initial;
  const toggle = () => {
    setExpanded((v) => {
      // Ao ocultar, a lista encolhe: leva a tela de volta ao começo dela para a pessoa não se perder.
      if (v) top.current?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'nearest' });
      return !v;
    });
  };
  return (
    <div ref={top} className="scroll-mt-28" data-testid={testId} data-expanded={expanded ? 'true' : 'false'}>
      {children(visibleSlice(items, initial, expanded, from), expanded)}
      {hasMore && (
        <button
          type="button"
          onClick={toggle}
          aria-expanded={expanded}
          data-testid={testId ? `${testId}-toggle` : 'show-more-toggle'}
          className="mt-3 w-full inline-flex items-center justify-center gap-1 rounded-xl border border-line px-3 py-2 text-xs font-bold text-ink-soft hover:bg-sunken transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand"
        >
          {expanded ? <ChevronUp className="w-4 h-4" aria-hidden="true" /> : <ChevronDown className="w-4 h-4" aria-hidden="true" />}
          {expanded ? 'Ocultar' : moreLabel}
        </button>
      )}
    </div>
  );
}
