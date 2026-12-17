/**
 * =====================================================================================
 * ARQUIVO: src/features/about/FailureScenarios.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-09T23:00:00Z (UTC)
 * VERSÃO: v5.68.0
 * PROPÓSITO: "E se…?": escolha uma falha e veja, passo a passo, como o sistema reage e em
 *            que estado termina. Cada cenário repete a análise de modos de falha (FMEA) e as
 *            regras de negócio do repositório e aponta a prova. Os passos aparecem um a um
 *            (parados com "reduzir movimento"); "Ver de novo" repete a sequência.
 * =====================================================================================
 */

import { useState } from 'react';
import { ArrowDown, BookOpen, RotateCcw, ShieldCheck } from 'lucide-react';
import { repoDoc } from './engineeringDocs';
import { usePrefersReducedMotion } from './usePrefersReducedMotion';
import { InteractiveHint } from './InteractiveHint';

export type ScenarioActor = 'estacao' | 'nuvem' | 'site' | 'pessoa';

export interface FailureScenario {
  id: string;
  title: string;
  /** O que acontece, em uma frase. */
  trigger: string;
  steps: ReadonlyArray<{ actor: ScenarioActor; text: string }>;
  outcome: string;
  evidence: { label: string; path: string };
}

const ACTOR: Record<ScenarioActor, { label: string; cls: string }> = {
  estacao: { label: 'Estação', cls: 'bg-emerald-50 text-emerald-800 border-emerald-200' },
  nuvem: { label: 'Nuvem', cls: 'bg-orange-50 text-orange-800 border-orange-200' },
  site: { label: 'Site', cls: 'bg-sky-50 text-sky-800 border-sky-200' },
  pessoa: { label: 'Pessoa', cls: 'bg-violet-50 text-violet-800 border-violet-200' },
};

export const FAILURE_SCENARIOS: ReadonlyArray<FailureScenario> = [
  {
    id: 'internet',
    title: 'A internet cai com a válvula aberta',
    trigger: 'O roteador desliga no meio de uma irrigação.',
    steps: [
      { actor: 'estacao', text: 'Perde a nuvem, mas o prazo da irrigação é contado pela própria placa.' },
      { actor: 'estacao', text: 'Passados 3 minutos sem nuvem com a válvula aberta, fecha sozinha.' },
      { actor: 'estacao', text: 'As leituras continuam e esperam numa fila no cartão SD.' },
      { actor: 'nuvem', text: 'Depois de 15 minutos sem nenhuma leitura, manda um e-mail de alerta.' },
      { actor: 'estacao', text: 'A internet volta: reenvia a fila em ordem, sem repetir nada.' },
      { actor: 'nuvem', text: 'Chega o segundo e-mail: a estação voltou ao normal.' },
    ],
    outcome: 'Válvula fechada, nenhuma leitura perdida e o dono avisado.',
    evidence: { label: 'Estudo de caso 2 · 12,3 h offline, 1.528 de 1.528', path: 'docs/estudos-de-caso.md' },
  },
  {
    id: 'energia',
    title: 'Falta energia',
    trigger: 'A luz cai e volta, ou a fonte oscila várias vezes.',
    steps: [
      { actor: 'estacao', text: 'Ao religar, a válvula começa fechada: o pino do relé fica solto durante o reinício e o contato usado é o normalmente aberto.' },
      { actor: 'estacao', text: 'As confirmações que estavam a caminho foram gravadas na memória permanente e são reenviadas.' },
      { actor: 'estacao', text: 'O relógio com bateria mantém a hora; a fila do cartão continua de onde parou.' },
      { actor: 'estacao', text: 'Várias quedas seguidas ligam o modo seguro: LIGAR fica bloqueado por 30 minutos.' },
    ],
    outcome: 'Nunca liga sozinha no boot, e nada do que estava pendente se perde.',
    evidence: { label: 'Modos de falha · FM-01 e FM-02', path: 'docs/operacao/modos-de-falha.md' },
  },
  {
    id: 'repetido',
    title: 'O mesmo comando chega duas vezes',
    trigger: 'A rede repete a mensagem, ou alguém clica duas vezes.',
    steps: [
      { actor: 'site', text: 'O clique gerou um número único de comando (command_id).' },
      { actor: 'nuvem', text: 'O servidor reserva esse número: a segunda chamada recebe a mesma resposta, sem novo envio.' },
      { actor: 'estacao', text: 'Se a cópia chegar mesmo assim, a placa reconhece o número e não age de novo.' },
      { actor: 'nuvem', text: 'Uma confirmação repetida recebe "duplicado" e não grava outra linha no histórico.' },
    ],
    outcome: 'Uma ação na válvula, um registro no histórico.',
    evidence: { label: 'ADR 0002 · comandos idempotentes', path: 'docs/adr/0002-idempotent-commands-with-durable-ack.md' },
  },
  {
    id: 'chuva',
    title: 'Começa a chover',
    trigger: 'Chuva prevista, ou chuva de verdade durante uma irrigação.',
    steps: [
      { actor: 'nuvem', text: 'Antes de uma agenda, o agendador consulta a previsão: 70 % ou mais nas próximas 3 h cancela a rega.' },
      { actor: 'nuvem', text: 'O motivo fica no histórico ("chuva prevista"), para ninguém achar que falhou.' },
      { actor: 'estacao', text: 'Com a válvula aberta, a placa lê o sensor de chuva a cada 200 ms.' },
      { actor: 'estacao', text: 'Chuva confirmada em 3 leituras seguidas fecha a válvula na hora e informa o motivo.' },
    ],
    outcome: 'A água da chuva não é desperdiçada, e o porquê fica registrado.',
    evidence: { label: 'Regras de negócio · RN-030 e RN-031', path: 'docs/especificacao/regras-de-negocio.md' },
  },
  {
    id: 'firmware',
    title: 'Alguém tenta instalar um firmware adulterado',
    trigger: 'Uma imagem alterada ou sem a assinatura do autor.',
    steps: [
      { actor: 'nuvem', text: 'O servidor confere a assinatura antes de oferecer a atualização.' },
      { actor: 'estacao', text: 'A placa confere tamanho, resumo SHA-256 e assinatura ECDSA de novo, antes de trocar de partição.' },
      { actor: 'estacao', text: 'Se uma versão legítima falhar ao subir, a placa volta sozinha para a anterior.' },
    ],
    outcome: 'Firmware adulterado recusado: 3 de 3 tentativas barradas nos testes.',
    evidence: { label: 'ADR 0004 · OTA assinado', path: 'docs/adr/0004-signed-ota-without-secure-boot.md' },
  },
  {
    id: 'abuso',
    title: 'Um convidado tenta abusar',
    trigger: 'Cliques sem parar, ou tentar mexer no que é do dono.',
    steps: [
      { actor: 'pessoa', text: 'O convidado entra com um passe de uso único e prazo definido pelo dono.' },
      { actor: 'nuvem', text: 'No máximo 12 pedidos por minuto e 5 minutos por acionamento; acima disso, a resposta diz quanto esperar.' },
      { actor: 'nuvem', text: 'As regras do banco impedem ver dados pessoais ou alterar as agendas do dono.' },
      { actor: 'pessoa', text: 'O dono pode revogar o passe a qualquer momento; ao expirar, as agendas do convidado param.' },
    ],
    outcome: 'O convidado testa a válvula de verdade, sem risco para a estação nem para os dados.',
    evidence: { label: 'Modelo de ameaças', path: 'docs/seguranca/modelo-de-ameacas.md' },
  },
];

export function FailureScenarios() {
  const reduced = usePrefersReducedMotion();
  const [id, setId] = useState(FAILURE_SCENARIOS[0].id);
  // muda a cada escolha: o React recria a lista e a animação recomeça
  const [run, setRun] = useState(0);
  const sc = FAILURE_SCENARIOS.find((s) => s.id === id) ?? FAILURE_SCENARIOS[0];

  // v5.83.0 (UX-33): aviso de "escolha uma falha" que para de chamar atenção depois do 1º toque
  const [touched, setTouched] = useState(false);
  const pick = (next: string) => {
    setId(next);
    setRun((r) => r + 1);
    setTouched(true);
  };

  return (
    <div className="space-y-4" data-testid="failure-scenarios">
      <style>{`@keyframes agro-step-in { from { opacity: 0; transform: translateY(6px) } to { opacity: 1; transform: none } }`}</style>
      <InteractiveHint done={touched} testId="failure-hint">
        Toque numa falha para ver, passo a passo, o que o sistema faz sozinho.
      </InteractiveHint>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Escolha uma falha">
        {FAILURE_SCENARIOS.map((s) => (
          <button
            key={s.id}
            type="button"
            aria-pressed={s.id === id}
            aria-controls="failure-detail"
            onClick={() => pick(s.id)}
            className={`px-3 py-2 rounded-xl border text-xs font-bold cursor-pointer transition motion-safe:hover:-translate-y-0.5 hover:shadow-md focus:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2 ${
              s.id === id ? 'bg-brand border-brand text-white' : 'bg-surface border-line text-ink hover:bg-brand-tint'
            }`}
          >
            {s.title}
          </button>
        ))}
      </div>

      <div id="failure-detail" aria-live="polite" className="rounded-2xl border border-line bg-subtle p-4 lg:p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="text-base font-extrabold text-ink">E se… {sc.title.charAt(0).toLowerCase() + sc.title.slice(1)}?</h3>
            <p className="text-xs text-ink-muted mt-0.5">{sc.trigger}</p>
          </div>
          {!reduced && (
            <button
              type="button"
              onClick={() => setRun((r) => r + 1)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-surface border border-line text-xs font-bold text-ink-muted hover:text-brand-strong transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand"
            >
              <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" /> Ver de novo
            </button>
          )}
        </div>

        <ol key={`${sc.id}-${run}`} className="space-y-1.5" aria-label="O que o sistema faz, passo a passo">
          {sc.steps.map((st, i) => (
            <li
              key={st.text}
              style={reduced ? undefined : { animation: `agro-step-in 380ms ease-out ${i * 450}ms both` }}
            >
              <div className="flex items-start gap-2.5 rounded-xl bg-surface border border-line p-2.5">
                <span className={`shrink-0 px-2 py-0.5 rounded-md border text-[11px] font-extrabold ${ACTOR[st.actor].cls}`}>{ACTOR[st.actor].label}</span>
                <span className="text-xs text-ink-soft leading-relaxed">{st.text}</span>
              </div>
              {i < sc.steps.length - 1 && <ArrowDown className="w-3.5 h-3.5 text-ink-muted mx-auto mt-1.5" aria-hidden="true" />}
            </li>
          ))}
        </ol>

        <div
          key={`out-${sc.id}-${run}`}
          style={reduced ? undefined : { animation: `agro-step-in 380ms ease-out ${sc.steps.length * 450}ms both` }}
          className="rounded-xl bg-brand-tint border border-brand-soft p-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2"
        >
          <p className="flex items-start gap-2 text-sm font-extrabold text-brand-strong">
            <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
            {sc.outcome}
          </p>
          <a
            href={repoDoc(sc.evidence.path)}
            target="_blank"
            rel="noopener noreferrer"
            className="shrink-0 inline-flex items-center gap-1.5 text-xs font-bold text-brand hover:text-brand-strong underline underline-offset-2"
          >
            <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
            {sc.evidence.label}
          </a>
        </div>
      </div>
    </div>
  );
}
