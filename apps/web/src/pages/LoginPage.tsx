/**
 * =====================================================================================
 * ARQUIVO: src/pages/LoginPage.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca (Fase 1C — Operador Somente Google)
 * DATA DE ATUALIZAÇÃO: 2026-11-22T19:03:00Z (UTC)
 * VERSÃO: v5.54.0 (convidado: apresentação no celular, campo do código amigável e tela de
 *          despedida no lugar do erro vermelho); v5.41.0 (link "Conheça o projeto")
 * PROPÓSITO: Página Executiva de Autenticação com 3 Modos:
 *            1. Operador (Login exclusivo via Google OAuth 2.0 validado no servidor);
 *            2. Usuário Teste (Validação Zero-Credential `AGRO-XXXX-XXXX` via rota
 *               dedicada `POST /demo/claim` + emissão de Custom Token JWT de Uso Único);
 *            3. Simulador de Onboarding Comercial (Demonstração de cadastro sem gravar
 *               contas avulsas no banco de dados de produção).
 * CHANGELOG:
 * - v5.31.0:
 *   * Remove formulário de e-mail/senha, botão "Esqueci minha senha" e constantes de
 *     e-mails reservados na aba de Operador, mantendo apenas "Entrar com Google".
 *   * Mantém inalteradas as abas `demo_token` e `signup_sim`.
 * - v5.27.1: Lê `?device=` da URL para suportar convites multi-estação (BUG-12).
 * =====================================================================================
 */

import React, { useEffect, useRef, useState } from 'react';
import { initialLoginTab, loginTabOrder, rememberOperatorLogin } from '../shared/config/loginDefaults';
import { warmUpFirestoreWhenIdle } from '../shared/config/firestoreOnDemand';
import {
  Sprout,
  Mail,
  User as UserIcon,
  Loader2,
  AlertCircle,
  CheckCircle2,
  Cpu,
  Cloud,
  ShieldCheck,
  Activity,
  KeyRound,
  Info,
  BookOpen,
  ArrowRight,
  ExternalLink,
  HeartHandshake,
} from 'lucide-react';
import {
  claimDemoPassAndLogin,
  loginWithGoogle,
  logoutUser,
  translateFirebaseAuthError,
} from '../features/auth/api/authService';
import { Link } from 'react-router-dom';
import { APP_VERSION_LABEL } from '../shared/config/appInfo';
import { pageTitle } from '../app/router/routeMeta';
import { formatInviteCode, inviteCodeHint, inviteCodeStatus } from '../features/guest/model/inviteCode';
import { classifyFarewell, farewellCopy, FAREWELL_NOTICE_KEY, type FarewellReason } from '../features/guest/model/guestFarewell';
import { TOUR_LIMITS } from '../features/guest/model/guestSession';
import { AUTHOR_SOCIAL } from '../features/about/AuthorContact';

/** v5.54.0: links da tela de despedida do convidado (os mesmos da página Sobre). */
const FAREWELL_LINKS = AUTHOR_SOCIAL.filter((l) => l.name === 'LinkedIn' || l.name === 'Código do projeto');

const DEFAULT_STATION_ID = 'ESP32-AgroSmart-Station-V5';

type AuthTabMode = 'operator' | 'demo_token' | 'signup_sim';

function resolveTargetDeviceIdFromUrl(): { deviceId: string; hasUrlParam: boolean } {
  if (typeof window === 'undefined') {
    return { deviceId: DEFAULT_STATION_ID, hasUrlParam: false };
  }
  try {
    const params = new URLSearchParams(window.location.search);
    const fromQuery = params.get('device')?.trim();
    if (fromQuery && /^[A-Za-z0-9:_-]{1,80}$/.test(fromQuery)) {
      return { deviceId: fromQuery, hasUrlParam: true };
    }
  } catch {
    // Ignora falha de URLSearchParams
  }
  return { deviceId: DEFAULT_STATION_ID, hasUrlParam: false };
}

export function LoginPage() {
  const initialTarget = resolveTargetDeviceIdFromUrl();
  // web 5.89.0 (WEB-LOGIN-GUEST-01): o login abre em "Convidado" (é o que o visitante usa) e a aba
  // dele vem primeiro; o titular que já entrou neste navegador cai na aba dele.
  const [mode, setMode] = useState<AuthTabMode>(() => initialLoginTab(initialTarget.hasUrlParam));

  // Estado do Passe Temporário de Uso Único (AGRO-XXXX-XXXX) para Usuário Teste
  const [inviteToken, setInviteToken] = useState('');
  const inviteInputRef = useRef<HTMLInputElement>(null);
  // v5.54.0: motivo do fim da sessão de convidado (tempo, passe novo, revogação ou saída)
  const [farewell, setFarewell] = useState<FarewellReason | null>(null);
  const [targetDeviceId] = useState<string>(initialTarget.deviceId);

  // Estado do Simulador de Onboarding Comercial (Não grava no banco)
  const [simName, setSimName] = useState('');
  const [simEmail, setSimEmail] = useState('');
  const [simSerial, setSimSerial] = useState('ESP32-AgroSmart-Station-V5');
  const [simCompleted, setSimCompleted] = useState(false);

  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);

  // v5.47.0: título da aba ("Entrar · AgroSmart Precision IoT")
  // v5.89.0 (WEB-PERF-03): o Firestore não vem com esta tela; é adiantado depois da primeira
  // pintura, com o navegador ocioso, para o clique em "entrar" não esperar o download.
  useEffect(() => warmUpFirestoreWhenIdle(), []);

  useEffect(() => {
    document.title = pageTitle('/login');
  }, []);

  useEffect(() => {
    try {
      const expiredNotice = sessionStorage.getItem(FAREWELL_NOTICE_KEY);
      if (expiredNotice) {
        sessionStorage.removeItem(FAREWELL_NOTICE_KEY);
        setMode('demo_token');
        // v5.54.0: despedida amigável (antes: erro vermelho com o texto do aviso)
        setFarewell(classifyFarewell(expiredNotice));
      }
    } catch {
      // Ignora caso sessionStorage esteja bloqueado
    }
  }, []);

  const handleDemoTokenLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setInfoMsg(null);
    setFarewell(null);

    const cleanToken = inviteToken.trim().toUpperCase();
    if (!cleanToken) {
      setErrorMsg(
        'Digite o Código Temporário de Uso Único (ex.: AGRO-XXXX-XXXX) fornecido pelo administrador.',
      );
      return;
    }

    setIsLoading(true);
    try {
      await claimDemoPassAndLogin(cleanToken, targetDeviceId);
    } catch (err) {
      await logoutUser().catch(() => undefined);
      setErrorMsg(translateFirebaseAuthError(err));
    } finally {
      setIsLoading(false);
    }
  };

  const handleSimulatedSignup = (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setInfoMsg(null);

    if (!simName.trim() || !simEmail.trim() || !simSerial.trim()) {
      setErrorMsg('Preencha os campos acima para testar a simulação de onboarding.');
      return;
    }
    setSimCompleted(true);
  };

  const handleGoogleLogin = async () => {
    setErrorMsg(null);
    setInfoMsg(null);
    setIsLoading(true);
    try {
      await loginWithGoogle();
      rememberOperatorLogin();
    } catch (err) {
      setErrorMsg(translateFirebaseAuthError(err));
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen min-h-dvh flex flex-col lg:flex-row bg-canvas pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)]">
      {/* COLUNA ESQUERDA (HERO EXECUTIVO PARA DESKTOP) */}
      {/* web 5.88.0 (WEB-A11Y-05): regiões e título para leitor de tela. A apresentação é uma região
          complementar; o formulário é o conteúdo principal e leva o título de nível 1, que aparece em
          qualquer largura (antes o único h1 ficava nesta coluna, escondida no celular). */}
      <aside aria-label="Apresentação do projeto" className="hidden lg:flex lg:w-7/12 bg-gradient-to-br from-[#0D3314] via-brand-strong to-brand text-white p-12 xl:p-16 flex-col justify-between relative overflow-hidden">
        <div className="relative z-10">
          <div className="inline-flex items-center gap-3 px-4 py-2 rounded-2xl bg-white/10 border border-white/20 backdrop-blur-sm">
            <Sprout className="w-6 h-6 text-[#00E676]" />
            <span className="font-extrabold text-sm tracking-wide">
              AGROSMART PRECISION IOT V5
            </span>
          </div>

          <h2 className="text-4xl xl:text-5xl font-extrabold tracking-tight leading-tight mt-8">
            Irrigação automática, controlada de qualquer lugar.
          </h2>
          <p className="text-base text-emerald-100/90 mt-4 max-w-xl leading-relaxed">
            Uma estação de verdade, com ESP32, ligada à AWS e ao Firebase. Pelo site você vê os sensores,
            rega na hora e agenda as regas; a previsão de chuva evita regar à toa.
          </p>

          <div className="grid grid-cols-2 gap-4 mt-10 max-w-2xl">
            <div className="p-4 rounded-2xl bg-black/20 border border-white/15 backdrop-blur-sm">
              <div className="flex items-center gap-2.5 text-[#00E676] font-bold text-sm mb-1">
                <Cpu className="w-4 h-4" />
                <span>Funciona mesmo sem internet</span>
              </div>
              <p className="text-xs text-emerald-100/90 leading-relaxed">
                Sem conexão, a estação guarda as leituras no cartão de memória e envia tudo quando volta. Se chover, fecha a válvula na hora.
              </p>
              {/* v5.80.0 (UX-25): o termo técnico fica pequeno, para quem quiser */}
              <p className="mt-1.5 text-[11px] font-mono text-emerald-100/60">ESP32 · FreeRTOS · fila no microSD · OTA com volta automática</p>
            </div>

            <div className="p-4 rounded-2xl bg-black/20 border border-white/15 backdrop-blur-sm">
              <div className="flex items-center gap-2.5 text-[#00E676] font-bold text-sm mb-1">
                <Cloud className="w-4 h-4" />
                <span>Nuvem segura</span>
              </div>
              <p className="text-xs text-emerald-100/90 leading-relaxed">
                Cada estação tem um certificado próprio, e só firmware assinado entra na placa.
              </p>
              {/* v5.80.0 (UX-25): o termo técnico fica pequeno, para quem quiser */}
              <p className="mt-1.5 text-[11px] font-mono text-emerald-100/60">AWS IoT Core (mTLS) · Lambda · DynamoDB · S3</p>
            </div>

            <div className="p-4 rounded-2xl bg-black/20 border border-white/15 backdrop-blur-sm">
              <div className="flex items-center gap-2.5 text-[#00E676] font-bold text-sm mb-1">
                <ShieldCheck className="w-4 h-4" />
                <span>Um pedido, uma rega</span>
              </div>
              <p className="text-xs text-emerald-100/90 leading-relaxed">
                Repetir um comando nunca abre a válvula duas vezes, e cada acesso é conferido no servidor.
              </p>
              {/* v5.80.0 (UX-25): o termo técnico fica pequeno, para quem quiser */}
              <p className="mt-1.5 text-[11px] font-mono text-emerald-100/60">comandos idempotentes · transações no Firestore · JWT RS256</p>
            </div>

            <div className="p-4 rounded-2xl bg-black/20 border border-white/15 backdrop-blur-sm">
              <div className="flex items-center gap-2.5 text-[#00E676] font-bold text-sm mb-1">
                <Activity className="w-4 h-4" />
                <span>Gráficos e previsão de chuva</span>
              </div>
              <p className="text-xs text-emerald-100/90 leading-relaxed">
                Histórico de cada sensor e agenda pulada quando a previsão indica chuva.
              </p>
              {/* v5.80.0 (UX-25): o termo técnico fica pequeno, para quem quiser */}
              <p className="mt-1.5 text-[11px] font-mono text-emerald-100/60">ECharts · Open-Meteo · séries reduzidas no servidor</p>
            </div>
          </div>
        </div>

        <div className="relative z-10 pt-8 border-t border-white/15 flex items-center justify-between text-xs text-emerald-100/80">
          <span>Projeto de James Rafael Ehlert Reinard</span>
          <span className="font-mono font-bold text-white">Web {APP_VERSION_LABEL}</span>
        </div>
      </aside>

      {/* COLUNA DIREITA (FORMULÁRIO DE AUTENTICAÇÃO) */}
      <main className="flex-1 flex items-center justify-center p-6 sm:p-10">
        <div className="max-w-md w-full">
          <div className="text-center lg:text-left mb-6">
            <div className="lg:hidden inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-brand to-brand-strong text-white mb-3 shadow-md">
              <Sprout className="w-9 h-9" />
            </div>
            <h1 className="text-2xl font-extrabold text-ink">
              {mode === 'operator'
                ? 'Entrar'
                : mode === 'demo_token'
                  ? 'Entrar como convidado'
                  : 'Como seria o cadastro de um cliente'}
            </h1>
            <p className="text-xs font-medium text-ink-muted mt-1">
              {mode === 'demo_token'
                ? 'Sem conta e sem senha: use o código do passe que você recebeu.'
                : mode === 'operator'
                  ? 'O titular entra com a conta Google. Convidado entra com o código do passe.'
                  : 'Uma simulação: nada é gravado.'}
            </p>
          </div>

          {/* v5.54.0 (MOB-11): no celular a coluna de apresentação some; esta faixa curta explica o que é */}
          <div className="lg:hidden mb-4 rounded-2xl bg-gradient-to-br from-[#0D3314] via-brand-strong to-brand text-white px-4 py-3.5" data-testid="login-mobile-intro">
            <p className="text-sm font-extrabold leading-snug">Irrigação inteligente de ponta a ponta</p>
            <p className="text-xs text-emerald-100/90 mt-1 leading-relaxed">
              Uma estação real com ESP32, ligada à AWS e ao Firebase. Com um passe de convidado, você controla a irrigação por alguns minutos.
            </p>
          </div>

          {/* v5.41.0: apresentação pública do projeto, sem login */}
          <Link
            to="/sobre"
            data-testid="login-about-link"
            className="group mb-5 flex items-center gap-3 rounded-2xl border border-brand-soft bg-gradient-to-r from-[#F1F8E9] to-white px-4 py-3 hover:border-brand hover:shadow-sm transition"
          >
            <span className="p-2 rounded-xl bg-brand text-white shrink-0">
              <BookOpen className="w-4 h-4" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-extrabold text-ink">Conheça o projeto</span>
              <span className="block text-xs text-ink-muted">Arquitetura, segurança, diagramas e contato. Sem precisar entrar.</span>
            </span>
            <ArrowRight className="w-4 h-4 text-brand shrink-0 transition group-hover:translate-x-0.5" />
          </Link>

          <div className="bg-surface rounded-3xl border border-line p-6 sm:p-8 shadow-xl">
            {/* v5.80.0 (UX-25): 2 abas (Titular | Convidado); o cadastro simulado virou link no fim do cartão */}
            <div className="grid grid-cols-2 rounded-xl bg-sunken p-1 mb-6 gap-1">
              {(() => {
                const operatorTab = (
              <button
                key="operator"
                data-testid="login-tab-operator"
                type="button"
                onClick={() => {
                  setMode('operator');
                  setErrorMsg(null);
                  setInfoMsg(null);
                }}
                className={`py-2 text-xs font-extrabold rounded-lg transition ${
                  mode === 'operator'
                    ? 'bg-surface text-brand shadow-sm'
                    : 'text-ink-muted hover:text-ink'
                }`}
              >
                Titular
              </button>
                );
                const guestTab = (
              <button
                key="demo_token"
                data-testid="login-tab-guest"
                type="button"
                onClick={() => {
                  setMode('demo_token');
                  setErrorMsg(null);
                  setInfoMsg(null);
                }}
                className={`py-2 text-xs font-extrabold rounded-lg transition ${
                  mode === 'demo_token'
                    ? 'bg-surface text-brand shadow-sm'
                    : 'text-ink-muted hover:text-ink'
                }`}
              >
                Convidado
              </button>
                );
                return loginTabOrder().map((tab) => (tab === 'operator' ? operatorTab : guestTab));
              })()}
            </div>

            {errorMsg && (
              <div role="alert" className="mb-5 p-3.5 rounded-xl bg-red-50 border border-red-200 flex items-start gap-2.5 text-xs font-semibold text-danger">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{errorMsg}</span>
              </div>
            )}

            {infoMsg && (
              <div role="status" className="mb-5 p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start gap-2.5 text-xs font-semibold text-brand">
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{infoMsg}</span>
              </div>
            )}

            {/* ================================================================= */}
            {/* MODO 1: LOGIN DO OPERADOR TITULAR (SOMENTE GOOGLE OAUTH 2.0)      */}
            {/* ================================================================= */}
            {mode === 'operator' && (
              <div className="space-y-5">
                <div className="p-3.5 rounded-2xl bg-sunken/70 border border-line text-xs text-ink-muted leading-relaxed">
                  Só o titular da estação entra aqui, com a conta <strong className="text-ink">Google</strong>.
                  A permissão é conferida no servidor, não só na tela.
                </div>

                <button
                  type="button"
                  disabled={isLoading}
                  onClick={handleGoogleLogin}
                  className="w-full py-3.5 px-4 rounded-xl border border-line bg-surface hover:bg-sunken/70 text-ink font-extrabold text-sm shadow-sm transition flex items-center justify-center gap-2.5 disabled:opacity-50"
                >
                  {isLoading ? (
                    <Loader2 className="w-4 h-4 animate-spin text-brand" />
                  ) : (
                    <svg className="w-4 h-4" viewBox="0 0 24 24">
                      <path
                        fill="#4285F4"
                        d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
                      />
                      <path
                        fill="#34A853"
                        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
                      />
                      <path
                        fill="#FBBC05"
                        d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
                      />
                      <path
                        fill="#EA4335"
                        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
                      />
                    </svg>
                  )}
                  <span>Entrar com Google</span>
                </button>

                <div className="pt-1 text-center">
                  <button
                    type="button"
                    onClick={() => {
                      setMode('demo_token');
                      setErrorMsg(null);
                      setInfoMsg(null);
                    }}
                    className="text-xs font-bold text-info hover:underline py-1 -my-1"
                  >
                    Recebeu um passe de convidado? Entrar com o código
                  </button>
                </div>
              </div>
            )}

            {/* ================================================================= */}
            {/* MODO 2: ACESSO ZERO-CREDENTIAL DE USUÁRIO TESTE (SHA-256 + JWT)   */}
            {/* ================================================================= */}
            {mode === 'demo_token' && (
              <form onSubmit={handleDemoTokenLogin} className="space-y-4">
                {farewell && (
                  <div role="status" data-testid="guest-farewell" data-reason={farewell}
                    className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200 text-xs text-ink space-y-2.5">
                    <div className="flex items-center gap-2 text-sm font-extrabold text-brand-strong">
                      <HeartHandshake className="w-5 h-5 shrink-0 text-brand" aria-hidden="true" />
                      <span>{farewellCopy(farewell).title}</span>
                    </div>
                    <p className="leading-relaxed">{farewellCopy(farewell).text}</p>
                    <p className="leading-relaxed text-ink-muted">
                      Quer ver como a estação, a nuvem e a segurança funcionam por dentro, ou conversar sobre o projeto?
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <Link to="/sobre" className="inline-flex items-center gap-1.5 rounded-lg bg-brand text-white px-3 py-1.5 font-extrabold hover:bg-brand-strong">
                        <BookOpen className="w-3.5 h-3.5" aria-hidden="true" /> Conheça o projeto
                      </Link>
                      {FAREWELL_LINKS.map((l) => (
                        <a key={l.name} href={l.url} target="_blank" rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 font-extrabold text-ink hover:border-brand">
                          {l.name} <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                        </a>
                      ))}
                    </div>
                    <button type="button" onClick={() => { setFarewell(null); inviteInputRef.current?.focus(); }}
                      className="text-xs font-bold text-info hover:underline py-1 -my-1">
                      Tenho outro código
                    </button>
                  </div>
                )}

                <div className="p-3.5 rounded-2xl bg-emerald-50 border border-emerald-200 text-xs text-ink space-y-2" data-testid="login-guest-intro">
                  <div className="font-extrabold text-brand-strong flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 shrink-0" aria-hidden="true" />
                    <span>Com o passe de convidado você pode:</span>
                  </div>
                  <ul className="space-y-1 leading-relaxed list-disc pl-5 marker:text-brand">
                    <li>ver as leituras da estação ao vivo;</li>
                    <li>ligar a válvula por até {TOUR_LIMITS.manualMinutes} min de cada vez;</li>
                    <li>criar até {TOUR_LIMITS.schedulesPerSession} rotinas de irrigação.</li>
                  </ul>
                  <p className="text-ink-muted leading-relaxed">
                    O passe é de uso único, validado no servidor, e termina sozinho. Estação: <code>{targetDeviceId}</code>.
                  </p>
                </div>

                <div>
                  <label htmlFor="login-invite" className="block text-xs font-bold text-ink mb-1.5">
                    Código do passe de convidado
                  </label>
                  <div className="relative">
                    <KeyRound className="w-4 h-4 text-brand absolute left-3.5 top-3" />
                    <input
                      id="login-invite"
                      ref={inviteInputRef}
                      type="text"
                      autoComplete="off"
                      autoCapitalize="characters"
                      autoCorrect="off"
                      spellCheck={false}
                      enterKeyHint="go"
                      aria-describedby="login-invite-hint"
                      aria-invalid={mode === 'demo_token' && !!errorMsg ? true : undefined}
                      value={inviteToken}
                      onChange={(e) => setInviteToken(formatInviteCode(e.target.value))}
                      placeholder="AGRO-XXXX-XXXX"
                      className="w-full pl-10 pr-4 py-2.5 rounded-xl border-2 border-brand/40 font-mono font-extrabold text-base uppercase tracking-widest text-brand-strong focus:outline-none focus:border-brand"
                    />
                  </div>
                  <p id="login-invite-hint" aria-live="polite" data-state={inviteCodeStatus(inviteToken).state}
                    className={`mt-1.5 text-xs ${inviteCodeStatus(inviteToken).state === 'complete' ? 'text-brand font-semibold' : inviteCodeStatus(inviteToken).state === 'invalid' ? 'text-danger font-semibold' : 'text-ink-muted'}`}>
                    {inviteCodeHint(inviteCodeStatus(inviteToken))}
                  </p>
                </div>

                <button
                  type="submit"
                  disabled={isLoading}
                  className="w-full py-3 rounded-xl bg-gradient-to-r from-brand to-brand-strong hover:opacity-95 text-white font-extrabold text-sm shadow-md transition flex items-center justify-center gap-2 disabled:opacity-50"
                >
                  {isLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                  <span>Validar código e entrar</span>
                </button>
              </form>
            )}

            {/* ================================================================= */}
            {/* MODO 3: SIMULADOR DE ONBOARDING COMERCIAL (SEM GRAVAR NO BANCO)   */}
            {/* ================================================================= */}
            {mode === 'signup_sim' && (
              <div className="space-y-4">
                <div className="p-3.5 rounded-2xl bg-amber-50 border border-amber-200 text-xs text-ink space-y-1">
                  <div className="font-extrabold text-warning flex items-center gap-1.5">
                    <Info className="w-4 h-4 shrink-0" />
                    <span>Simulação: nada é gravado</span>
                  </div>
                  <p className="leading-relaxed text-ink-muted">
                    Como este ambiente controla um protótipo físico real em bancada/jardim, o
                    cadastro público está em <strong>modo simulação</strong> para demonstrar o
                    fluxo comercial de ativação de uma estação IoT.
                  </p>
                </div>

                {simCompleted ? (
                  <div className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200 space-y-3 text-xs">
                    <div className="flex items-center gap-2 text-sm font-extrabold text-brand-strong">
                      <CheckCircle2 className="w-5 h-5 text-brand" />
                      <span>Simulação concluída</span>
                    </div>
                    <p className="text-ink leading-relaxed">
                      Em produção comercial, o produtor <strong>{simName}</strong> ({simEmail})
                      teria sua conta provisionada com estas 3 etapas automáticas:
                    </p>
                    <ol className="list-decimal list-inside space-y-1 text-ink-muted font-medium">
                      <li>
                        Cria o perfil do cliente, com o papel de cliente;
                      </li>
                      <li>
                        Liga a estação <code>{simSerial}</code> à conta pelo código de pareamento
                        gravado na fábrica;
                      </li>
                      <li>
                        Cada cliente só vê e comanda as próprias estações.
                      </li>
                    </ol>
                    <button
                      type="button"
                      onClick={() => setMode('demo_token')}
                      className="w-full py-2.5 rounded-xl bg-brand text-white font-extrabold text-xs"
                    >
                      Entrar como convidado
                    </button>
                  </div>
                ) : (
                  <form onSubmit={handleSimulatedSignup} className="space-y-3.5">
                    <div>
                      <label htmlFor="sim-name" className="block text-xs font-bold text-ink mb-1">
                        Nome do produtor ou da fazenda (simulado)
                      </label>
                      <div className="relative">
                        <UserIcon className="w-4 h-4 text-ink-muted absolute left-3.5 top-3" />
                        <input
                          id="sim-name"
                          type="text"
                          autoComplete="organization"
                          value={simName}
                          onChange={(e) => setSimName(e.target.value)}
                          placeholder="Ex: Fazenda Santa Clara"
                          className="w-full pl-10 pr-4 py-2 rounded-xl border border-line text-sm"
                        />
                      </div>
                    </div>

                    <div>
                      <label htmlFor="sim-email" className="block text-xs font-bold text-ink mb-1">
                        E-mail (simulado)
                      </label>
                      <div className="relative">
                        <Mail className="w-4 h-4 text-ink-muted absolute left-3.5 top-3" />
                        <input
                          id="sim-email"
                          type="email"
                          autoComplete="email"
                          inputMode="email"
                          value={simEmail}
                          onChange={(e) => setSimEmail(e.target.value)}
                          placeholder="contato@fazenda.com.br"
                          className="w-full pl-10 pr-4 py-2 rounded-xl border border-line text-sm"
                        />
                      </div>
                    </div>

                    <div>
                      <label htmlFor="sim-serial" className="block text-xs font-bold text-ink mb-1">
                        Número de série da estação
                      </label>
                      <div className="relative">
                        <Cpu className="w-4 h-4 text-ink-muted absolute left-3.5 top-3" />
                        <input
                          id="sim-serial"
                          type="text"
                          autoComplete="off"
                          autoCapitalize="characters"
                          spellCheck={false}
                          value={simSerial}
                          onChange={(e) => setSimSerial(e.target.value)}
                          className="w-full pl-10 pr-4 py-2 rounded-xl border border-line text-sm font-mono"
                        />
                      </div>
                    </div>

                    <button
                      type="submit"
                      className="w-full py-3 rounded-xl bg-info hover:bg-blue-800 text-white font-extrabold text-xs shadow-md transition"
                    >
                      Simular ativação de novo cliente
                    </button>
                  </form>
                )}
              </div>
            )}
          </div>

          {/* v5.80.0 (UX-25): o cadastro simulado saiu das abas ("Novo Cliente" confundia) */}
          <p className="mt-4 text-center text-xs text-ink-muted">
            {mode === 'signup_sim' ? (
              <button
                type="button"
                data-testid="login-back"
                onClick={() => { setMode('operator'); setErrorMsg(null); setInfoMsg(null); }}
                className="font-bold text-brand hover:text-brand-strong py-1.5 -my-1.5"
              >
                Voltar para entrar
              </button>
            ) : (
              <>
                Ainda não tem estação?{' '}
                <button
                  type="button"
                  data-testid="login-signup-sim"
                  onClick={() => { setMode('signup_sim'); setSimCompleted(false); setErrorMsg(null); setInfoMsg(null); }}
                  className="font-bold text-brand hover:text-brand-strong py-1.5 -my-1.5"
                >
                  Veja como seria o cadastro
                </button>
              </>
            )}
          </p>
        </div>
      </main>
    </div>
  );
}
