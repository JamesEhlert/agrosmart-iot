/**
 * ARQUIVO: src/shared/lib/leaveGuard.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.90.0 (WEB-DRAFT-01, resto)
 * PROPÓSITO: Perguntar antes de sair de uma página com alteração não salva. Cobre:
 *            - clique em qualquer link interno (menu lateral, barra de baixo, links da página);
 *            - fechar ou recarregar a aba (aviso do próprio navegador).
 *            Não cobre o botão "voltar" do navegador (o roteador usado não permite barrar) nem
 *            redirecionamentos do próprio site, como sessão expirada, que NÃO devem ser barrados.
 *            Nada é salvo sozinho: a pergunta só evita a perda calada do que foi digitado.
 */
import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';

/** O mínimo de um clique que a regra precisa (facilita o teste sem navegador). */
export interface LinkClickLike {
  defaultPrevented: boolean;
  button: number;
  metaKey: boolean;
  ctrlKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
  /** O `<a>` clicado (ou o mais próximo acima do alvo), se houver. */
  anchor: { href: string; target: string; hasDownload: boolean } | null;
}

/**
 * Se o clique vai trocar de página DENTRO do site, devolve o destino (caminho + busca + âncora).
 * Devolve null para tudo que não deve ser interceptado: clique com Ctrl/Shift/botão do meio (abre
 * outra aba, a página atual continua aberta), link externo, download, link que abre em outra aba
 * e âncora na mesma página (ex.: "Pular para o conteúdo").
 */
export function internalNavigationTarget(click: LinkClickLike, currentHref: string): string | null {
  if (click.defaultPrevented || click.button !== 0) return null;
  if (click.metaKey || click.ctrlKey || click.shiftKey || click.altKey) return null;
  const a = click.anchor;
  if (!a || a.hasDownload) return null;
  if (a.target && a.target !== '_self') return null;
  let dest: URL;
  let here: URL;
  try {
    here = new URL(currentHref);
    dest = new URL(a.href, here);
  } catch {
    return null;
  }
  if (dest.origin !== here.origin) return null;
  if (dest.pathname === here.pathname && dest.search === here.search) return null;
  return `${dest.pathname}${dest.search}${dest.hash}`;
}

/**
 * Enquanto `hasUnsaved()` for verdadeiro: link interno pergunta antes (`ask`), e fechar ou recarregar
 * a aba mostra o aviso do navegador. `ask` resolve `true` para sair e descartar.
 */
export function useLeaveGuard(hasUnsaved: () => boolean, ask: () => Promise<boolean>): void {
  const navigate = useNavigate();
  useEffect(() => {
    let asking = false;
    const onClick = (event: MouseEvent) => {
      if (!hasUnsaved()) return;
      const el = event.target instanceof Element ? event.target.closest('a[href]') : null;
      const target = internalNavigationTarget(
        {
          defaultPrevented: event.defaultPrevented,
          button: event.button,
          metaKey: event.metaKey,
          ctrlKey: event.ctrlKey,
          shiftKey: event.shiftKey,
          altKey: event.altKey,
          anchor:
            el instanceof HTMLAnchorElement
              ? { href: el.href, target: el.target, hasDownload: el.hasAttribute('download') }
              : null,
        },
        window.location.href,
      );
      if (target === null) return;
      // segura o clique antes do roteador; só navega depois da resposta
      event.preventDefault();
      event.stopPropagation();
      if (asking) return;
      asking = true;
      void ask()
        .then((leave) => {
          if (leave) navigate(target);
        })
        .finally(() => {
          asking = false;
        });
    };
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!hasUnsaved()) return;
      event.preventDefault();
      // navegadores antigos só mostram o aviso com returnValue preenchido
      event.returnValue = '';
    };
    document.addEventListener('click', onClick, true);
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => {
      document.removeEventListener('click', onClick, true);
      window.removeEventListener('beforeunload', onBeforeUnload);
    };
  }, [hasUnsaved, ask, navigate]);
}
