/**
 * ARQUIVO: src/app/ConfigErrorScreen.tsx
 * PROJETO: AgroSmart Precision IoT V5 — Web
 * VERSÃO: v5.90.0 (WEB-ENV-01)
 * PROPÓSITO: Tela mostrada no lugar do site quando a configuração pública (API e Firebase) está
 *            ausente ou inválida. Diz QUAIS variáveis conferir e como resolver; nunca mostra valores.
 *            No site publicado os valores vêm embutidos no build, então esta tela só aparece para
 *            quem roda uma cópia própria sem configurar.
 */
import { Settings2 } from 'lucide-react';
import { describeEnvProblem, type EnvProblem } from '../shared/config/envCheck';

export function ConfigErrorScreen({ problems }: { problems: EnvProblem[] }) {
  return (
    <main className="min-h-screen min-h-dvh flex items-center justify-center bg-canvas p-6">
      <div className="max-w-lg w-full bg-surface rounded-2xl border border-line p-6 shadow-lg" role="alert">
        <div className="inline-flex p-3 rounded-full bg-amber-50 text-amber-700 mb-3">
          <Settings2 className="w-8 h-8" aria-hidden="true" />
        </div>
        <h1 className="text-lg font-bold text-ink">Configuração do site incompleta</h1>
        <p className="text-sm text-ink-muted mt-2 leading-relaxed">
          Esta cópia do site não sabe com qual nuvem falar, então nada foi carregado e nenhum pedido saiu
          do navegador. Confira estas variáveis:
        </p>
        <ul className="mt-3 space-y-1.5" data-testid="config-problems">
          {problems.map((p) => (
            <li key={p.variable} className="text-sm text-ink">
              <code className="font-mono text-xs bg-sunken px-1.5 py-0.5 rounded">{p.variable}</code>{' '}
              <span className="text-ink-muted">{describeEnvProblem(p.kind)}</span>
            </li>
          ))}
        </ul>
        <p className="text-sm text-ink-muted mt-4 leading-relaxed">
          Como resolver: crie o arquivo <code className="font-mono text-xs">.env</code> na pasta do site com as
          variáveis listadas no README e reinicie o servidor. Para ver o site funcionando sem nuvem nenhuma, com
          dados de exemplo, rode <code className="font-mono text-xs">npx playwright test --headed</code>.
        </p>
        <p className="text-xs text-ink-muted mt-3">
          Nenhuma variável <code className="font-mono">VITE_</code> pode guardar senha, chave privada ou token: tudo
          que começa com esse prefixo vai para o navegador de quem abre o site.
        </p>
      </div>
    </main>
  );
}
