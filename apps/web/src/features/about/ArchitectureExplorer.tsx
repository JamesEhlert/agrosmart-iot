/**
 * =====================================================================================
 * ARQUIVO: src/features/about/ArchitectureExplorer.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-11T07:10:00Z (UTC)
 * VERSÃO: v5.81.3 (site 620+); v5.81.2 (site 600+); v5.80.1 (site 580+); v5.79.0 (site 560+); v5.78.0 (regras 60/60); v5.76.0 (números de 11/12: site 540+); v5.68.0
 * PROPÓSITO: Explorador interativo da arquitetura (substitui as "4 camadas" estáticas).
 *            Cada peça do sistema é um botão; ao escolher uma, o painel mostra o que ela
 *            faz, a tecnologia, as proteções, uma prova medida, a documentação e com quem
 *            ela conversa (clicável, para seguir o caminho dos dados). Teclado: Tab entre
 *            as peças e setas para andar entre elas. Sem biblioteca, sem dado da estação.
 * =====================================================================================
 */

import { useRef, useState } from 'react';
import type React from 'react';
import { BookOpen, CircleCheck, ShieldCheck } from 'lucide-react';
import { repoDoc } from './engineeringDocs';
import { usePrefersReducedMotion } from './usePrefersReducedMotion';

export type ArchGroup = 'campo' | 'aws' | 'firebase' | 'web';

export interface ArchNode {
  id: string;
  group: ArchGroup;
  title: string;
  /** Uma linha: a tecnologia. */
  tech: string;
  role: string;
  safeguards: string[];
  /** Um fato medido ou provado por teste. */
  proof: string;
  doc: { label: string; path: string };
  /** Peças com quem ela troca dados (ids). */
  talksTo: string[];
}

export const ARCH_GROUPS: ReadonlyArray<{ id: ArchGroup; title: string; where: string }> = [
  { id: 'campo', title: 'No campo', where: 'estação no jardim' },
  { id: 'aws', title: 'AWS', where: 'dispositivos e regras' },
  { id: 'firebase', title: 'Firebase', where: 'pessoas e tempo real' },
  { id: 'web', title: 'Navegador', where: 'você está aqui' },
];

/** Classes literais (o Tailwind e o gerador do tema escuro só enxergam texto inteiro). */
const GROUP_STYLE: Record<ArchGroup, { head: string; idle: string; active: string; dot: string }> = {
  campo: { head: 'text-emerald-800', idle: 'border-emerald-200 bg-emerald-50 text-emerald-900 hover:bg-emerald-100', active: 'border-emerald-600 bg-emerald-600 text-white', dot: 'bg-emerald-600' },
  aws: { head: 'text-orange-800', idle: 'border-orange-200 bg-orange-50 text-orange-900 hover:bg-orange-100', active: 'border-orange-600 bg-orange-600 text-white', dot: 'bg-orange-600' },
  firebase: { head: 'text-amber-800', idle: 'border-amber-200 bg-amber-50 text-amber-900 hover:bg-amber-100', active: 'border-amber-600 bg-amber-600 text-white', dot: 'bg-amber-600' },
  web: { head: 'text-sky-800', idle: 'border-sky-200 bg-sky-50 text-sky-900 hover:bg-sky-100', active: 'border-sky-600 bg-sky-600 text-white', dot: 'bg-sky-600' },
};

export const ARCH_NODES: ReadonlyArray<ArchNode> = [
  {
    id: 'estacao',
    group: 'campo',
    title: 'Estação ESP32',
    tech: 'C++ · FreeRTOS · PlatformIO',
    role: 'Mede 7 grandezas a cada 30 s, controla a válvula e guarda as leituras num cartão SD enquanto a internet estiver fora.',
    safeguards: ['Teto de 15 min por acionamento na própria placa', 'Sem nuvem por 3 min com a válvula aberta: fecha sozinha', 'Recusa comando vencido, repetido ou forjado', 'Só aceita firmware assinado e volta sozinha se o novo falhar'],
    proof: '12,3 h sem internet: 1.528 de 1.528 leituras entregues, nenhuma repetida.',
    doc: { label: 'Hardware e esquema elétrico', path: 'docs/hardware/README.md' },
    talksTo: ['iot'],
  },
  {
    id: 'iot',
    group: 'aws',
    title: 'AWS IoT Core',
    tech: 'MQTT com TLS mútuo',
    role: 'O ponto de encontro da estação com a nuvem. Leva comandos até a placa e traz leituras e confirmações de volta.',
    safeguards: ['Certificado próprio por estação', 'Cada estação só usa os próprios tópicos', 'Auditoria diária de certificados (Device Defender)'],
    proof: 'Comandos forjados, repetidos e acima do limite: 12 de 12 tratados como esperado.',
    doc: { label: 'ADR 0001: TLS mútuo por estação', path: 'docs/adr/0001-mqtt-mutual-tls-per-station.md' },
    talksTo: ['estacao', 'leituras', 'cmd', 'agendador', 'ack', 'presenca'],
  },
  {
    id: 'leituras',
    group: 'aws',
    title: 'Leituras (DynamoDB)',
    tech: 'Regra do IoT · DynamoDB',
    role: 'Cada leitura vai direto da regra do IoT para o banco de séries temporais, sem servidor no meio. O site consulta por estação e período, em páginas com cursor assinado.',
    safeguards: ['Recuperação a qualquer ponto no tempo (PITR) ligada', 'Leitura que falha ao gravar fica guardada 30 dias', 'E-mail se a estação passar 15 min sem mandar leituras'],
    proof: 'Alarme de estação offline testado: e-mail de alarme e de volta ao normal.',
    doc: { label: 'Modelo de dados', path: 'docs/especificacao/modelo-de-dados.md' },
    talksTo: ['iot', 'api'],
  },
  {
    id: 'api',
    group: 'aws',
    title: 'API Gateway + autorizador',
    tech: 'REST · Lambda em Node.js',
    role: 'A porta de entrada do site na AWS. Confere o token de login assinado antes de qualquer função ser chamada.',
    safeguards: ['Token conferido em toda chamada', 'CORS só para o domínio oficial', 'Limite de vazão no estágio'],
    proof: 'Decisão do cache do autorizador registrada e justificada (ADR 0006).',
    doc: { label: 'Contratos da API', path: 'docs/contratos/README.md' },
    talksTo: ['site', 'cmd', 'leituras'],
  },
  {
    id: 'cmd',
    group: 'aws',
    title: 'Função de comandos',
    tech: 'Lambda em Python',
    role: 'Recebe o pedido do site, confere se a pessoa pode agir naquela estação, reserva o número único do comando e o envia pelo MQTT.',
    safeguards: ['Dono da estação conferido no servidor', 'Limites por pessoa (30/min) e por convidado (12/min)', 'Mesmo número de comando nunca aciona duas vezes'],
    proof: 'Dividida em módulos em produção sem mudar nenhum teste de comportamento, com 0 erros depois de cada deploy.',
    doc: { label: 'Estudo de caso 4', path: 'docs/estudos-de-caso.md' },
    talksTo: ['api', 'iot', 'firestore'],
  },
  {
    id: 'ack',
    group: 'aws',
    title: 'Função de confirmações',
    tech: 'Lambda em Python',
    role: 'Recebe a confirmação (ACK) da estação, atualiza o comando e a auditoria e devolve um recibo para a placa poder esquecer.',
    safeguards: ['ACK repetido recebe "duplicado" e não grava de novo', 'Comando desconhecido vira alerta de segurança', 'Campos validados um a um'],
    proof: 'ACK reenviado depois de um reinício reconhecido como duplicado em bancada.',
    doc: { label: 'ADR 0002: comandos idempotentes', path: 'docs/adr/0002-idempotent-commands-with-durable-ack.md' },
    talksTo: ['iot', 'firestore'],
  },
  {
    id: 'agendador',
    group: 'aws',
    title: 'Agendador',
    tech: 'EventBridge Scheduler · Lambda',
    role: 'A cada minuto confere as agendas no horário de cada estação, olha a previsão do tempo e a umidade do solo e envia a rega direto pelo MQTT ou registra por que pulou.',
    safeguards: ['Chuva prevista (≥ 70 % em 3 h) cancela a rega', 'Mesmo minuto nunca dispara duas vezes', 'Comando sem confirmação vira "sem confirmação" em 150 s'],
    proof: 'Agendas testadas de ponta a ponta em três fusos horários.',
    doc: { label: 'Regras de negócio', path: 'docs/especificacao/regras-de-negocio.md' },
    talksTo: ['firestore', 'iot'],
  },
  {
    id: 'presenca',
    group: 'aws',
    title: 'Função de presença',
    tech: 'Lambda em Python',
    role: 'Transforma os eventos de conexão do IoT em "online" e "offline" para o painel.',
    safeguards: ['A estação republica a presença a cada 5 min', 'Disputa de gravação tratada com nova tentativa'],
    proof: '7 testes automáticos, incluindo a disputa de gravação.',
    doc: { label: 'Modos de falha (FM-21)', path: 'docs/operacao/modos-de-falha.md' },
    talksTo: ['iot', 'firestore'],
  },
  {
    id: 'auth',
    group: 'firebase',
    title: 'Login e passes',
    tech: 'Firebase Authentication',
    role: 'Login Google para o titular e passe temporário para convidados, sem conta Google.',
    safeguards: ['Passe de uso único, com validade de 5 a 240 min', 'Revogação a qualquer momento', 'Mesma mensagem para qualquer erro de resgate'],
    proof: 'Convidado isolado: não vê dado do titular nem altera o que é dele (regras testadas).',
    doc: { label: 'Papéis e permissões', path: 'docs/especificacao/papeis-e-permissoes.md' },
    talksTo: ['site', 'firestore'],
  },
  {
    id: 'firestore',
    group: 'firebase',
    title: 'Firestore',
    tech: 'Banco em tempo real',
    role: 'Estado da estação, comandos, agendas e a auditoria. O site recebe as mudanças na hora.',
    safeguards: ['Regras testadas no emulador (titular, convidado, intruso e anônimo)', 'Só o servidor escreve no histórico', 'Alertas de segurança protegidos por 30 dias'],
    proof: '60 de 60 testes das regras a cada mudança.',
    doc: { label: 'Modelo de ameaças', path: 'docs/seguranca/modelo-de-ameacas.md' },
    talksTo: ['site', 'cmd', 'ack', 'agendador', 'presenca', 'auth'],
  },
  {
    id: 'site',
    group: 'web',
    title: 'Este site',
    tech: 'React · TypeScript · Vite',
    role: 'Painel em tempo real, comandos com confirmação, agendas, histórico com CSV e esta apresentação.',
    safeguards: ['Política de conteúdo (CSP) e cabeçalhos de segurança', 'Nenhum segredo no código', 'Segundo caminho de confirmação se a rede bloquear o tempo real'],
    proof: 'Mais de 680 testes automáticos e orçamento de peso conferido a cada versão.',
    doc: { label: 'Arquitetura (arc42)', path: 'docs/arquitetura/README.md' },
    talksTo: ['api', 'firestore', 'auth'],
  },
];

const NODE_BY_ID: Record<string, ArchNode> = Object.fromEntries(ARCH_NODES.map((n) => [n.id, n]));

/** Próximo índice ao andar com as setas (circular). Exportado para teste. */
export function nextArchIndex(i: number, key: string, total: number): number {
  if (key === 'ArrowRight' || key === 'ArrowDown') return (i + 1) % total;
  if (key === 'ArrowLeft' || key === 'ArrowUp') return (i - 1 + total) % total;
  if (key === 'Home') return 0;
  if (key === 'End') return total - 1;
  return i;
}

export function ArchitectureExplorer() {
  const [selected, setSelected] = useState<string>('estacao');
  const buttons = useRef<Record<string, HTMLButtonElement | null>>({});
  const detail = useRef<HTMLDivElement | null>(null);
  const reduced = usePrefersReducedMotion();
  const node = NODE_BY_ID[selected];
  const style = GROUP_STYLE[node.group];

  const choose = (id: string, focus = false) => {
    setSelected(id);
    if (focus) {
      buttons.current[id]?.focus();
      return;
    }
    // Em tela estreita a ficha fica abaixo de todas as peças: rola só o necessário para ela aparecer.
    try {
      if (window.matchMedia('(max-width: 1023px)').matches) {
        requestAnimationFrame(() => detail.current?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'nearest' }));
      }
    } catch {
      /* navegador sem matchMedia: segue sem rolar */
    }
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, id: string) => {
    const i = ARCH_NODES.findIndex((n) => n.id === id);
    const j = nextArchIndex(i, e.key, ARCH_NODES.length);
    if (j !== i) {
      e.preventDefault();
      choose(ARCH_NODES[j].id, true);
    }
  };

  return (
    <div className="space-y-4" data-testid="architecture-explorer">
      <p className="text-xs text-ink-muted leading-relaxed">
        Escolha uma peça para ver o que ela faz, como se protege e a prova. As peças marcadas com um ponto conversam com a escolhida:
        clique nelas para seguir o caminho dos dados.
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {ARCH_GROUPS.map((g) => (
          <div key={g.id} className="rounded-2xl border border-line bg-subtle p-3 space-y-2">
            <div>
              <p className={`text-xs font-extrabold uppercase tracking-wide ${GROUP_STYLE[g.id].head}`}>{g.title}</p>
              <p className="text-[11px] text-ink-muted">{g.where}</p>
            </div>
            <ul className="space-y-1.5">
              {ARCH_NODES.filter((n) => n.group === g.id).map((n) => {
                const active = n.id === selected;
                const linked = !active && node.talksTo.includes(n.id);
                return (
                  <li key={n.id}>
                    <button
                      type="button"
                      ref={(el) => { buttons.current[n.id] = el; }}
                      aria-pressed={active}
                      aria-controls="arch-detail"
                      onClick={() => choose(n.id)}
                      onKeyDown={(e) => onKeyDown(e, n.id)}
                      className={`w-full text-left rounded-xl border px-3 py-2 transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2 ${active ? GROUP_STYLE[n.group].active : GROUP_STYLE[n.group].idle}`}
                    >
                      <span className="flex items-center justify-between gap-2">
                        <span className="text-sm font-extrabold leading-tight">{n.title}</span>
                        {linked && <span className={`w-2 h-2 rounded-full shrink-0 ${GROUP_STYLE[node.group].dot}`} aria-label="conversa com a peça escolhida" />}
                      </span>
                      <span className={`block text-[11px] mt-0.5 ${active ? 'text-white/85' : 'opacity-75'}`}>{n.tech}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>

      <div id="arch-detail" ref={detail} aria-live="polite" className="rounded-2xl border border-line bg-surface p-4 lg:p-5 space-y-3">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h3 className="text-base font-extrabold text-ink">{node.title}</h3>
          <span className={`text-xs font-bold ${style.head}`}>{node.tech}</span>
        </div>
        <p className="text-sm text-ink-soft leading-relaxed">{node.role}</p>
        <div className="grid md:grid-cols-2 gap-3">
          <div>
            <p className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wide text-ink-muted mb-1.5">
              <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" /> Proteções
            </p>
            <ul className="space-y-1">
              {node.safeguards.map((s) => (
                <li key={s} className="flex items-start gap-1.5 text-xs text-ink-soft leading-relaxed">
                  <span className={`mt-1.5 w-1.5 h-1.5 rounded-full shrink-0 ${style.dot}`} />
                  {s}
                </li>
              ))}
            </ul>
          </div>
          <div className="space-y-3">
            <div className="rounded-xl bg-brand-tint/60 border border-brand-soft p-3">
              <p className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wide text-brand-strong">
                <CircleCheck className="w-3.5 h-3.5" aria-hidden="true" /> Provado
              </p>
              <p className="text-xs text-ink-soft mt-1 leading-relaxed">{node.proof}</p>
            </div>
            <a
              href={repoDoc(node.doc.path)}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs font-bold text-brand hover:text-brand-strong underline underline-offset-2"
            >
              <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
              {node.doc.label}
            </a>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <span className="text-xs font-bold text-ink-muted">Conversa com:</span>
          {node.talksTo.map((id) => (
            <button
              key={id}
              type="button"
              onClick={() => choose(id, true)}
              className="px-2.5 py-1 rounded-lg bg-sunken text-xs font-bold text-ink hover:bg-brand-soft/60 transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand"
            >
              {NODE_BY_ID[id].title}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
