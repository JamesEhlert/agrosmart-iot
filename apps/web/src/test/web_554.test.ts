/**
 * Testes da 5.54.0: primeira impressão do convidado (apresentação no celular, campo do
 * código amigável, tela de despedida) e atalho do tour até o controle da válvula.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { formatInviteCode, inviteCodeHint, inviteCodeStatus, INVITE_CODE_REGEX } from '../features/guest/model/inviteCode';
import { classifyFarewell, farewellCopy, FAREWELL_NOTICE_KEY, GUEST_LEFT_NOTICE } from '../features/guest/model/guestFarewell';
import { GUEST_TOUR_STEPS, VALVE_CONTROL_ANCHOR } from '../features/guest/model/guestSession';
import { AUTHOR_SOCIAL } from '../features/about/AuthorContact';

const src = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8');
const semComentarios = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\{\/\*[\s\S]*?\*\/\}/g, '').replace(/^\s*\/\/.*$/gm, '');

describe('WEB-554 campo do código do passe', () => {
  it('WEB-554-01 aceita minúsculas, espaços, sem hífen e só a parte final', () => {
    expect(formatInviteCode('agro abcd 2345')).toBe('AGRO-ABCD-2345');
    expect(formatInviteCode('AGROABCD2345')).toBe('AGRO-ABCD-2345');
    expect(formatInviteCode('abcd2345')).toBe('AGRO-ABCD-2345');
    expect(formatInviteCode(' AGRO-ABCD-2345 ')).toBe('AGRO-ABCD-2345');
    expect(formatInviteCode('AGRO-ABCD-23456789')).toBe('AGRO-ABCD-2345');
  });

  it('WEB-554-02 digitando caractere a caractere (e apagando) o formato acompanha', () => {
    const seq = ['A', 'AG', 'AGR', 'AGRO', 'AGROA', 'AGRO-AB', 'AGRO-ABCD', 'AGRO-ABCDE', 'AGRO-ABCD-E2'];
    expect(seq.map(formatInviteCode)).toEqual(['A', 'AG', 'AGR', 'AGRO', 'AGRO-A', 'AGRO-AB', 'AGRO-ABCD', 'AGRO-ABCD-E', 'AGRO-ABCD-E2']);
    expect(formatInviteCode('AGRO-ABCD-')).toBe('AGRO-ABCD');
    expect(formatInviteCode('AGRO-')).toBe('AGRO');
    expect(formatInviteCode('')).toBe('');
  });

  it('WEB-554-03 acha o código dentro da mensagem colada (mesmo com "AgroSmart" no texto)', () => {
    expect(formatInviteCode('Seu passe AgroSmart: AGRO-ABCD-2345 (vale 1 h)')).toBe('AGRO-ABCD-2345');
    expect(formatInviteCode('Código: agro-xy7k-mn3p. Equipe AgroSmart')).toBe('AGRO-XY7K-MN3P');
  });

  it('WEB-554-04 avisos: vazio, faltando, caractere que o código não usa e completo', () => {
    expect(inviteCodeStatus('')).toEqual({ state: 'empty', missing: 8 });
    expect(inviteCodeStatus('AGRO-ABCD-23')).toEqual({ state: 'partial', missing: 2 });
    expect(inviteCodeStatus('AGRO-ABC0')).toMatchObject({ state: 'invalid' });
    expect(inviteCodeStatus('AGRO-ABCD-2345')).toEqual({ state: 'complete', missing: 0 });
    expect(inviteCodeHint({ state: 'partial', missing: 1 })).toBe('Falta 1 caractere.');
    expect(inviteCodeHint({ state: 'invalid', missing: 4 })).toContain('0, 1, I nem O');
    expect(inviteCodeHint({ state: 'complete', missing: 0 })).toBe('Formato correto. É só entrar.');
  });

  it('WEB-554-05 mesmo formato que o authService envia ao servidor', () => {
    const auth = src('features/auth/api/authService.ts');
    expect(auth).toContain(String.raw`const DEMO_PASS_REGEX = /^AGRO-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}$/;`);
    expect(INVITE_CODE_REGEX.source).toBe('^AGRO-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}$');
  });

  it('WEB-554-06 o campo formata ao digitar, não corta a colagem e mantém a acessibilidade', () => {
    const login = semComentarios(src('pages/LoginPage.tsx'));
    expect(login).toContain('onChange={(e) => setInviteToken(formatInviteCode(e.target.value))}');
    expect(login).not.toContain('maxLength={14}');
    for (const a of ['id="login-invite"', 'aria-describedby="login-invite-hint"', 'aria-live="polite"', 'autoCapitalize="characters"']) expect(login).toContain(a);
  });
});

describe('WEB-554 despedida do convidado', () => {
  it('WEB-554-07 o motivo sai do texto gravado (textos atuais do AppProviders travados aqui)', () => {
    const prov = src('app/providers/AppProviders.tsx');
    const textos = ['O tempo do seu acesso de Usuário Teste expirou.', 'Sua sessão de Usuário Teste foi encerrada ou substituída por um novo código gerado pelo administrador.', 'Sua sessão de Usuário Teste expirou ou foi encerrada pelo administrador.'];
    for (const t of textos) expect(prov).toContain(t);
    expect(textos.map(classifyFarewell)).toEqual(['expired', 'replaced', 'ended']);
    expect(classifyFarewell(GUEST_LEFT_NOTICE)).toBe('left');
    expect(classifyFarewell('qualquer outro texto')).toBe('ended');
  });

  it('WEB-554-08 cada motivo tem título e texto; nada de erro vermelho', () => {
    for (const r of ['expired', 'replaced', 'ended', 'left'] as const) {
      const c = farewellCopy(r);
      expect(c.title.length).toBeGreaterThan(10);
      expect(c.text.length).toBeGreaterThan(20);
    }
    const login = semComentarios(src('pages/LoginPage.tsx'));
    expect(login).toContain('setFarewell(classifyFarewell(expiredNotice));');
    expect(login).not.toContain('setErrorMsg(expiredNotice)');
    expect(login).toContain('data-testid="guest-farewell"');
  });

  it('WEB-554-09 a despedida leva à Sobre e aos mesmos links públicos da Sobre', () => {
    const login = semComentarios(src('pages/LoginPage.tsx'));
    expect(login).toContain("AUTHOR_SOCIAL.filter((l) => l.name === 'LinkedIn' || l.name === 'Código do projeto')");
    expect(login).toContain('<Link to="/sobre"');
    const nomes = AUTHOR_SOCIAL.map((l) => l.name);
    expect(nomes).toContain('LinkedIn');
    expect(nomes).toContain('Código do projeto');
    for (const l of AUTHOR_SOCIAL) expect(l.url).toMatch(/^https:\/\//);
    expect(login).toContain('rel="noopener noreferrer"');
  });

  it('WEB-554-10 sair por conta própria grava a despedida antes do logout, e o aviso não é sobrescrito', () => {
    const shell = semComentarios(src('app/layouts/AppShell.tsx'));
    const i = shell.indexOf('sessionStorage.setItem(FAREWELL_NOTICE_KEY, GUEST_LEFT_NOTICE)');
    expect(i).toBeGreaterThan(0);
    expect(shell.indexOf('logoutUser().catch(() => undefined);', i)).toBeGreaterThan(i);
    expect(FAREWELL_NOTICE_KEY).toBe('agrosmart_v5_demo_expired_notice');
    const prov = semComentarios(src('app/providers/AppProviders.tsx'));
    expect(prov.match(/if \(!sessionStorage\.getItem\('agrosmart_v5_demo_expired_notice'\)\) sessionStorage\.setItem\(/g)?.length).toBe(2);
  });
});

describe('WEB-554 login no celular e atalho do tour', () => {
  it('WEB-554-11 no celular aparece a apresentação curta (a coluna grande some)', () => {
    const login = src('pages/LoginPage.tsx');
    expect(login).toContain('className="lg:hidden mb-4 rounded-2xl');
    expect(login).toContain('data-testid="login-mobile-intro"');
    expect(login).toContain('Recebeu um passe de convidado? Entrar com o código');
  });

  it('WEB-554-12 passo 2 do tour tem atalho até o controle da válvula, que existe no Monitor', () => {
    const passo = GUEST_TOUR_STEPS.find((s) => s.id === 'irrigar');
    expect(passo?.shortcut).toEqual({ label: 'Ir para o controle da válvula', route: '/monitor', anchor: VALVE_CONTROL_ANCHOR });
    expect(src('pages/MonitorPage.tsx')).toContain(`id="${VALVE_CONTROL_ANCHOR}"`);
    expect(GUEST_TOUR_STEPS.filter((s) => s.shortcut).length).toBe(1);
  });

  it('WEB-554-13 versão 5.54.0 ou posterior da série 5.5x', () => {
    expect(JSON.parse(readFileSync(resolve(__dirname, '../../package.json'), 'utf8')).version).toMatch(/^5\.(5[4-9]|[6-9]\d)\.\d+$/);
  });
});
