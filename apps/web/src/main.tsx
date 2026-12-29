import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
// v5.44.0: paleta central (tokens) antes do Tailwind
import './app/styles/tokens.css';
import './app/styles/globals.css';
// v5.42.0: camada do tema escuro (gerada; precisa vir depois do Tailwind).
import './app/styles/theme-dark.css';
import App from './app/App';
import { EnvConfig } from './shared/config/env';
import { checkEnvConfig } from './shared/config/envCheck';
import { installGlobalDiagnostics, logWebDiagnostic } from './shared/lib/diagnostics';
import { startPerfDiagnostics } from './shared/lib/perfDiagnostics';

// Fase 4.0-B: erros globais, rede, visibilidade e tempos de carregamento no registro.
installGlobalDiagnostics();
// v5.89.0 (WEB-PERF-03): uma linha `perf.first_screen` (primeira pintura e código baixado), sem serviço externo
startPerfDiagnostics();

const rootElement = document.getElementById('root');
if (!rootElement) throw new Error('index.html sem o elemento #root');

// v5.90.0 (WEB-ENV-01): configuração ausente ou inválida vira uma tela que diz o que conferir, no
// lugar de um login que falha sem explicar. No registro vão só os nomes das variáveis, nunca os valores.
const envProblems = checkEnvConfig(EnvConfig, import.meta.env.DEV);
const root = createRoot(rootElement);
if (envProblems.length > 0) {
  logWebDiagnostic('ERROR', 'config.invalid', {
    variables: envProblems.map((p) => `${p.variable}:${p.kind}`).join(','),
  });
  // a tela de configuração só é baixada quando precisa (não pesa na primeira tela do site publicado)
  void import('./app/ConfigErrorScreen').then(({ ConfigErrorScreen }) => {
    root.render(
      <StrictMode>
        <ConfigErrorScreen problems={envProblems} />
      </StrictMode>,
    );
  });
} else {
  root.render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}
