/**
 * =====================================================================================
 * ARQUIVO: src/features/guest/model/guestSession.ts
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.54.0 (atalho do passo 2 até o controle da válvula); v5.53.0
 * PROPÓSITO: Regras puras da experiência do convidado (passe temporário):
 *            1. quanto tempo resta do passe e a que horas ele termina (no relógio de
 *               QUEM está usando, não no da estação: o recrutador pode estar em outro fuso);
 *            2. o conteúdo do tour de 3 passos.
 * SEGURANÇA: só exibe o que a sessão já recebe em `demo_view/current`
 *            (`demo_expires_epoch`). Quem encerra a sessão continua sendo o servidor
 *            (regras do Firestore) e a guarda de `AppProviders` — aqui é só informação.
 * =====================================================================================
 */

/** A partir daqui a faixa muda para "termina em X min" (cor de atenção). */
export const ENDING_SOON_SEC = 10 * 60;

export type GuestSessionLevel = 'ok' | 'ending' | 'expired' | 'unknown';

export interface GuestSessionView {
  level: GuestSessionLevel;
  /** "14:32" no relógio do navegador; null se não houver validade. */
  endsAt: string | null;
  /** "1 h 12 min", "8 min", "menos de 1 min"; null se expirado/desconhecido. */
  remaining: string | null;
}

/** Tempo restante arredondado PARA BAIXO (nunca promete mais tempo do que há). */
export function formatRemaining(sec: number): string {
  if (!Number.isFinite(sec) || sec < 60) return 'menos de 1 min';
  const totalMin = Math.floor(sec / 60);
  const h = Math.floor(totalMin / 60);
  const m = totalMin % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

/** "HH:MM" de um instante no relógio do navegador (ou no fuso IANA informado, para teste). */
export function formatLocalClock(ms: number, timeZone?: string): string {
  return new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone }).format(new Date(ms));
}

export function describeGuestSession(expiresEpoch: number | null | undefined, nowMs: number, timeZone?: string): GuestSessionView {
  if (!expiresEpoch || !Number.isFinite(expiresEpoch) || expiresEpoch <= 0) {
    return { level: 'unknown', endsAt: null, remaining: null };
  }
  const endsAt = formatLocalClock(expiresEpoch * 1000, timeZone);
  const left = expiresEpoch - Math.floor(nowMs / 1000);
  if (left <= 0) return { level: 'expired', endsAt, remaining: null };
  return { level: left <= ENDING_SOON_SEC ? 'ending' : 'ok', endsAt, remaining: formatRemaining(left) };
}

/** Texto da faixa do topo para cada situação. */
export function guestSessionText(v: GuestSessionView): string {
  switch (v.level) {
    case 'ok':
      return `Acesso de convidado até ${v.endsAt} · tempo restante: ${v.remaining}`;
    case 'ending':
      return `Seu acesso de convidado termina em ${v.remaining} (às ${v.endsAt}).`;
    case 'expired':
      return 'Seu acesso de convidado terminou. Encerrando a sessão…';
    default:
      return 'Acesso de convidado (temporário).';
  }
}

// ------------------------------------------------------------------ tour de 3 passos

/**
 * Limites mostrados no tour. São os MESMOS das telas (o teste WEB-553 compara com
 * `DEMO_MAX_MANUAL_MINUTES` e `DEMO_MAX_SCHEDULES_PER_SESSION`); ficam copiados aqui para o
 * tour não puxar o código das páginas para o pacote inicial do site.
 */
export const TOUR_LIMITS = { manualMinutes: 5, schedulesPerSession: 5, scheduleMinutes: 5 } as const;

export interface GuestTourStep {
  id: 'real' | 'irrigar' | 'auditoria';
  title: string;
  paragraphs: string[];
  route: '/monitor' | '/schedules' | '/logs';
  routeLabel: string;
  /** v5.54.0: atalho extra que leva a um ponto exato de uma tela (rola até a âncora). */
  shortcut?: { label: string; route: '/monitor'; anchor: string };
}

/** Âncora do cartão de controle da válvula no Monitor. */
export const VALVE_CONTROL_ANCHOR = 'controle-irrigacao';

export const GUEST_TOUR_STEPS: readonly GuestTourStep[] = [
  {
    id: 'real',
    title: 'Uma estação de verdade',
    paragraphs: [
      'Tudo o que aparece aqui vem de um ESP32 físico, ligado à nuvem por MQTT com certificado próprio (mTLS). Não é simulação.',
      'No topo do Monitoramento, o cartão "Agora na estação" resume em uma linha se está tudo bem: válvula, solo, próxima rega e o horário da estação.',
    ],
    route: '/monitor',
    routeLabel: 'Abrir o Monitoramento',
  },
  {
    id: 'irrigar',
    title: 'Você pode irrigar',
    paragraphs: [
      `Em "Controle de irrigação", ligue a válvula por até ${TOUR_LIMITS.manualMinutes} min de cada vez. A estação confirma cada comando e ela mesma desliga a válvula ao fim do tempo.`,
      `Em Agendamentos, crie até ${TOUR_LIMITS.schedulesPerSession} rotinas nesta sessão (até ${TOUR_LIMITS.scheduleMinutes} min cada), no horário local da estação.`,
    ],
    route: '/schedules',
    routeLabel: 'Abrir os Agendamentos',
    shortcut: { label: 'Ir para o controle da válvula', route: '/monitor', anchor: VALVE_CONTROL_ANCHOR },
  },
  {
    id: 'auditoria',
    title: 'Tudo fica registrado',
    paragraphs: [
      'Em Logs & Auditoria, cada comando aparece com o identificador, o horário da estação e a confirmação de que foi executado.',
      'Seu acesso é isolado: você não vê dados pessoais e não altera o que é do titular. Ele termina sozinho no horário mostrado no topo da tela.',
    ],
    route: '/logs',
    routeLabel: 'Abrir Logs & Auditoria',
  },
];

/** Marca "tour já visto" por sessão de passe (um passe novo mostra o tour de novo). */
export function tourSeenMark(demoSessionId: string | null | undefined): string | null {
  const sid = (demoSessionId ?? '').trim();
  return sid ? `v1:${sid.slice(0, 12)}` : null;
}
