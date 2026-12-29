// @vitest-environment jsdom
/**
 * Web v5.90.0 — WEB-DRAFT-01 (resto): sair de uma página com alteração não salva pergunta antes.
 *
 * A regra do clique é pura (`internalNavigationTarget`) e o gancho (`useLeaveGuard`) é montado num
 * navegador de mentira com um roteador de verdade em memória: o teste clica em links e confere
 * para onde a página foi.
 */
import { act, createElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { Link, MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { internalNavigationTarget, useLeaveGuard, type LinkClickLike } from '../shared/lib/leaveGuard';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const HERE = 'https://site.exemplo.test/settings?aba=local';

function click(href: string | null, patch: Partial<LinkClickLike> = {}): LinkClickLike {
  return {
    defaultPrevented: false, button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false,
    anchor: href === null ? null : { href, target: '', hasDownload: false },
    ...patch,
  };
}

describe('WEB-DRAFT-01: qual clique troca de página dentro do site', () => {
  it('link interno devolve o destino com busca e âncora', () => {
    expect(internalNavigationTarget(click('https://site.exemplo.test/monitor'), HERE)).toBe('/monitor');
    expect(internalNavigationTarget(click('/logs?tipo=rega#fim'), HERE)).toBe('/logs?tipo=rega#fim');
  });

  it('a mesma página com outra busca também conta (a aba vem na busca)', () => {
    expect(internalNavigationTarget(click('/settings?aba=rega'), HERE)).toBe('/settings?aba=rega');
  });

  it.each([
    ['clique fora de link', click(null)],
    ['clique já tratado por outro código', click('/monitor', { defaultPrevented: true })],
    ['botão do meio', click('/monitor', { button: 1 })],
    ['Ctrl + clique (abre outra aba)', click('/monitor', { ctrlKey: true })],
    ['Cmd + clique', click('/monitor', { metaKey: true })],
    ['Shift + clique (abre outra janela)', click('/monitor', { shiftKey: true })],
    ['Alt + clique', click('/monitor', { altKey: true })],
    ['link que abre em outra aba', click('/sobre', { anchor: { href: '/sobre', target: '_blank', hasDownload: false } })],
    ['download', click('/arquivo.csv', { anchor: { href: '/arquivo.csv', target: '', hasDownload: true } })],
    ['link externo', click('https://github.com/exemplo')],
    ['âncora na mesma página ("Pular para o conteúdo")', click(`${HERE}#conteudo`)],
    ['endereço que não dá para ler', click('http://[')],
  ])('não intercepta: %s', (_nome, c) => {
    expect(internalNavigationTarget(c, HERE)).toBeNull();
  });
});

describe('WEB-DRAFT-01: o gancho montado com um roteador de verdade', () => {
  let host: HTMLDivElement;
  let root: Root;
  let dirty = false;
  let answer: boolean | Promise<boolean> = false;
  const ask = vi.fn(() => Promise.resolve(answer));
  const hasUnsaved = () => dirty;
  let path = '';

  function Page() {
    useLeaveGuard(hasUnsaved, ask);
    path = useLocation().pathname;
    return createElement(
      'div',
      null,
      createElement(Link, { to: '/monitor', id: 'interno' }, createElement('span', { id: 'miolo' }, 'Monitor')),
      createElement('a', { href: 'https://github.com/exemplo', id: 'externo' }, 'GitHub'),
    );
  }

  function mount(): void {
    act(() => {
      root.render(
        createElement(
          MemoryRouter,
          { initialEntries: ['/settings'] },
          createElement(Routes, null, createElement(Route, { path: '*', element: createElement(Page) })),
        ),
      );
    });
  }

  async function clickOn(id: string): Promise<MouseEvent> {
    const event = new MouseEvent('click', { bubbles: true, cancelable: true, button: 0 });
    await act(async () => {
      document.getElementById(id)?.dispatchEvent(event);
      await Promise.resolve();
      await Promise.resolve();
    });
    return event;
  }

  beforeEach(() => {
    host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
    dirty = false;
    answer = false;
    ask.mockClear();
    path = '';
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
  });

  it('sem alteração pendente o link funciona como sempre e ninguém pergunta', async () => {
    mount();
    await clickOn('interno');
    expect(ask).not.toHaveBeenCalled();
    expect(path).toBe('/monitor');
  });

  it('com alteração pendente e "Continuar editando", a página fica onde está', async () => {
    mount();
    dirty = true;
    answer = false;
    await clickOn('miolo'); // clique num elemento de dentro do link
    expect(ask).toHaveBeenCalledTimes(1);
    expect(path).toBe('/settings');
  });

  it('com alteração pendente e "Descartar e sair", vai para o destino do link', async () => {
    mount();
    dirty = true;
    answer = true;
    await clickOn('interno');
    expect(ask).toHaveBeenCalledTimes(1);
    expect(path).toBe('/monitor');
  });

  it('cliques repetidos enquanto a pergunta está aberta não abrem outra pergunta', async () => {
    mount();
    dirty = true;
    let release: (v: boolean) => void = () => undefined;
    answer = new Promise<boolean>((resolve) => { release = resolve; });
    await clickOn('interno');
    await clickOn('interno');
    await clickOn('interno');
    expect(ask).toHaveBeenCalledTimes(1);
    expect(path).toBe('/settings');
    await act(async () => { release(true); await Promise.resolve(); await Promise.resolve(); });
    expect(path).toBe('/monitor');
  });

  it('link externo não é segurado pelo site (quem avisa é o próprio navegador ao descarregar a página)', async () => {
    mount();
    dirty = true;
    const event = await clickOn('externo');
    expect(ask).not.toHaveBeenCalled();
    expect(event.defaultPrevented).toBe(false);
  });

  it('fechar ou recarregar a aba: o aviso do navegador só é pedido com alteração pendente', () => {
    mount();
    const quiet = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(quiet);
    expect(quiet.defaultPrevented).toBe(false);
    dirty = true;
    const loud = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(loud);
    expect(loud.defaultPrevented).toBe(true);
  });

  it('ao sair da página o gancho solta as escutas (não segura cliques de outras telas)', async () => {
    mount();
    dirty = true;
    act(() => root.unmount());
    root = createRoot(host);
    const stray = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(stray);
    expect(stray.defaultPrevented).toBe(false);
  });
});
