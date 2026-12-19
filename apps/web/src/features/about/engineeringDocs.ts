/**
 * =====================================================================================
 * ARQUIVO: src/features/about/engineeringDocs.ts
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-09T23:00:00Z (UTC)
 * VERSÃO: v5.68.0
 * PROPÓSITO: Endereços da documentação de engenharia no repositório público, usados pela
 *            página Sobre (explorador da arquitetura, "E se…?" e "Documentação técnica").
 *            Um teste confere que cada caminho existe no repositório: link quebrado reprova.
 * =====================================================================================
 */

export const REPO_URL = 'https://github.com/JamesEhlert/agrosmart-iot';

/** Caminho de um arquivo do repositório público → endereço no GitHub (sempre a `main`). */
export function repoDoc(path: string): string {
  return `${REPO_URL}/blob/main/${path}`;
}

export interface EngineeringDoc {
  title: string;
  text: string;
  /** Caminho no repositório público (o teste confere que existe). */
  path: string;
}

/** v5.68.0: a documentação técnica do repositório, na ordem de leitura sugerida. */
export const ENGINEERING_DOCS: ReadonlyArray<EngineeringDoc> = [
  { title: 'Estudos de caso', text: 'Oito problemas reais: contexto, decisão, resultado medido e a prova.', path: 'docs/estudos-de-caso.md' },
  { title: 'Arquitetura (arc42 e C4)', text: 'Contexto, contêineres, componentes, cenários de qualidade, riscos e dívida técnica.', path: 'docs/arquitetura/README.md' },
  { title: 'Modelo de ameaças', text: 'Fluxo de dados com fronteiras de confiança e cada ameaça (STRIDE) ligada à defesa e ao teste.', path: 'docs/seguranca/modelo-de-ameacas.md' },
  { title: 'Modos de falha e runbooks', text: '27 falhas analisadas (FMEA), a reação automática de cada uma e o que fazer quando acontecem.', path: 'docs/operacao/modos-de-falha.md' },
  { title: 'Esquema elétrico', text: 'Todas as ligações da estação, conferidas automaticamente contra a pinagem do firmware.', path: 'docs/hardware/esquema-eletrico.svg' },
  { title: 'Regras de negócio', text: 'Cada regra numerada, com o lugar no código e o teste que a prova (ou a lacuna).', path: 'docs/especificacao/regras-de-negocio.md' },
  { title: 'Contratos da API e do MQTT', text: 'OpenAPI e AsyncAPI conferidos contra o código a cada mudança.', path: 'docs/contratos/README.md' },
  { title: 'Decisões de arquitetura (ADRs)', text: 'Dezesseis decisões registradas: contexto, alternativas e consequências.', path: 'docs/adr/README.md' },
  { title: 'Privacidade (LGPD)', text: 'Que dado pessoal existe, para quê, onde fica, por quanto tempo e como apagar.', path: 'docs/seguranca/privacidade-lgpd.md' },
];
