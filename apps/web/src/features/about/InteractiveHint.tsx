/**
 * ARQUIVO: src/features/about/InteractiveHint.tsx — v5.83.0 (UX-33)
 * Aviso bem visível de que um diagrama da página Sobre é clicável. Antes era uma frase
 * cinza pequena (e, nos fluxos, ficava depois do diagrama): quem viu a página achou que era
 * uma imagem parada (relato de 17/12/2026).
 *  - A mãozinha balança até o primeiro toque (`done`); com "reduzir movimento" ela fica parada.
 *  - O texto diz o que fazer E o que acontece ("toque numa peça: a explicação muda").
 */
import type { ReactNode } from 'react';
import { MousePointerClick } from 'lucide-react';

export function InteractiveHint({ children, done = false, testId = 'interactive-hint' }: {
  children: ReactNode;
  /** A pessoa já tocou em alguma peça: o aviso continua, mas para de chamar atenção. */
  done?: boolean;
  testId?: string;
}) {
  return (
    <p
      data-testid={testId}
      data-done={done ? 'true' : 'false'}
      className={`flex items-center gap-2.5 rounded-xl border px-3 py-2 text-sm leading-snug transition-colors ${
        done ? 'border-line bg-subtle text-ink-muted' : 'border-brand bg-brand-tint text-brand-strong font-bold'
      }`}
    >
      <span
        aria-hidden="true"
        className={`shrink-0 inline-flex items-center justify-center w-7 h-7 rounded-full ${
          done ? 'bg-sunken text-ink-muted' : 'bg-brand text-white motion-safe:animate-bounce'
        }`}
      >
        <MousePointerClick className="w-4 h-4" />
      </span>
      <span>{children}</span>
    </p>
  );
}

/** Selo curto ao lado do título da seção. */
export function InteractiveBadge() {
  return (
    <span
      data-testid="interactive-badge"
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-brand text-white text-[11px] font-extrabold uppercase tracking-wide"
    >
      <MousePointerClick className="w-3 h-3" aria-hidden="true" />
      Interativo
    </span>
  );
}
