/**
 * =====================================================================================
 * ARQUIVO: src/pages/AboutProjectPage.tsx
 * PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5 — Web)
 * AUTOR: James Rafael Ehlert Reinard
 * DATA DE ATUALIZAÇÃO: 2026-12-17T18:00:00Z (UTC)
 * VERSÃO: v5.83.0 (diagramas com cara de clicável, listas longas com "Ver tudo", conteúdo de 17/12/2026);
 *         v5.76.0 (conteúdo de 11/12/2026: firmware 5.32.2 por OTA, telas mais simples, erros claros);
 *         v5.68.0 (arquitetura interativa, "E se…?", documentação técnica, conteúdo de dez/2026);
 *         v5.57.0 (TCC, resumo em 30 s, linha do tempo datada, números atualizados);
 *         v5.55.0 (sem App Check, desligado por decisão do titular); v5.41.0
 * PROPÓSITO: Página "Sobre o Projeto" (F1.4): o que é o AgroSmart, como funciona,
 *            arquitetura em 4 camadas, fluxos principais, segurança, robustez, hardware,
 *            dados e tecnologias. Pensada para titular, convidados e recrutadores.
 *            Não publica identificadores internos (contas, ARNs, e-mails, UIDs, IPs,
 *            regras completas, limiares de alarme, nomes de chaves).
 * CHANGELOG:
 * - v5.83.0 (UX-33, DOC-ABOUT-04, DOC-ABOUT-05): selo "Interativo" nos três diagramas clicáveis; fluxos, segurança,
 *   robustez, decisões e linha do tempo mostram o essencial com "Ver tudo / Ocultar" (a página tinha ~28 telas de
 *   altura no celular); conteúdo conferido em 17/12/2026 (firmware de campo com experiência de 24 h e rega de
 *   emergência, caixa-preta, consumo de água estimado, supervisor externo, 15 ADRs, nuvem 400+ testes; intervalo das
 *   leituras e aviso de estação calada sem número que envelhece). `STATION_IN_GARDEN` troca, numa linha, os textos
 *   que dependem de a estação já estar no jardim.
 * - v5.76.0: linha do tempo, decisões, provas, segurança, robustez e próximos passos com o que
 *   mudou até 11/12/2026 (firmware 5.32.2 instalado só por OTA, com retomada do download;
 *   sensor de solo que explica a falha; telas mais simples; erros sem detalhe interno; testes com
 *   um comando). Números conferidos nos CHANGELOGs (regras 56, nuvem 280+). Nenhum dado pessoal.
 * - v5.68.0: explorador interativo da arquitetura no lugar das 4 camadas estáticas; simulador
 *   "E se…?" com as falhas da FMEA; seção "Documentação técnica" com os documentos do repositório;
 *   "Provas e testes" com os números de dez/2026; 7 grandezas (pressão); linha do tempo de dez/2026;
 *   próximos passos sem itens já feitos (CI, recuperação de falhas); robustez, segurança, hardware,
 *   dados e tecnologias atualizados.
 * - v5.57.0: link para o TCC (página do acervo da biblioteca do IFSul, endereço estável);
 *   seção "Em 30 segundos"; linha do tempo com datas e marcos de nov–dez/2026; decisão de
 *   engenharia do caminho reserva da confirmação; número de testes conferido por teste
 *   automático (não envelhece); "Próximos passos" sem item repetido; Lambda em Python e Node.js.
 * - v5.41.0: página também pública (`/sobre`, sem login); defesa em camadas (diagrama),
 *   decisões de engenharia, fluxo do botão físico da estação e autor/contato. Nada removido.
 * - v5.40.0 (WEB-16): diagrama animado dos fluxos (raias, SVG leve e clicável), linha do
 *   tempo de um comando com tempos medidos, modelo de dados em diagrama, linha do tempo do
 *   projeto, "Como foi testado" e próximos passos em Agora / Próximo / Futuro.
 * - v5.39.0 (F1.4): substitui o antigo "Guia & Simulador" (o simulador foi removido).
 * =====================================================================================
 */

import { ReactNode } from 'react';
import {
  Sprout,
  Cpu,
  ArrowRight,
  ShieldCheck,
  Zap,
  Database,
  CalendarClock,
  Download,
  UserCheck,
  Hand,
  Activity,
  HardDrive,
  Droplets,
  Thermometer,
  Sun,
  CloudRain,
  Sparkles,
  Lock,
  RefreshCw,
  CheckCircle2,
  Layers,
  Map as MapIcon,
  Timer,
  FlaskConical,
  History,
  Rocket,
  Telescope,
  Hourglass,
  Lightbulb,
  Contact,
  MousePointerClick,
  Github,
  GraduationCap,
  Gauge,
  BookOpen,
  Siren,
  Compass,
} from 'lucide-react';
import { AgroColors } from '../shared/theme/agroColors';
import { FlowLanesDiagram } from '../features/about/FlowLanesDiagram';
import { CommandTimeline } from '../features/about/CommandTimeline';
import { DefenseLayersDiagram } from '../features/about/DefenseLayersDiagram';
import { AuthorContact } from '../features/about/AuthorContact';
import { ArchitectureExplorer } from '../features/about/ArchitectureExplorer';
import { FailureScenarios } from '../features/about/FailureScenarios';
import { ENGINEERING_DOCS, REPO_URL, repoDoc } from '../features/about/engineeringDocs';
import { InteractiveBadge } from '../features/about/InteractiveHint';
import { ShowMore } from '../features/about/ShowMore';

/** v5.57.0: TCC (2024) — página do acervo da biblioteca do IFSul (endereço estável; o link
 *  direto do PDF é um token longo que pode mudar se o sistema da biblioteca for atualizado). */
export const TCC_URL = 'https://biblioteca.ifsul.edu.br/acervo/69890';
export const TCC_TITLE = 'Modelagem e prototipagem de um sistema de irrigação inteligente baseado em internet das coisas (IoT) e computação em nuvem';

/**
 * v5.57.0: piso do número de testes automáticos do site mostrado em "Como foi testado".
 * O teste WEB-557 falha se ele passar do total real ou ficar mais de 10% abaixo — assim o
 * número não envelhece em silêncio (a página dizia 270 com 367 testes).
 */
/**
 * v5.83.0 (DOC-ABOUT-05): a estação já está instalada no jardim? Enquanto for `false`, a página
 * diz "em bancada" e lista a instalação em "Agora". Depois da instalação, trocar para `true`
 * (uma linha) muda os textos de hardware, a coluna "Agora" e acrescenta o marco na linha do tempo.
 */
export const STATION_IN_GARDEN = false;

export const SITE_TESTS_FLOOR = 900;  // v5.91.0: 1059 testes; v5.90.0: 1039 testes; v5.89.0: 923 testes; v5.87.0: 838 testes; v5.86.0: 788 testes; v5.85.0: 766 testes; v5.84.0: 749 testes; v5.83.0: 713 testes; v5.82.1: 694 testes (piso honesto, até 10% abaixo); v5.81.3: 670

const SECTIONS = [
  { id: 'visao', label: 'Visão geral' },
  { id: 'resumo', label: 'Em 30 segundos' },
  { id: 'como', label: 'Como funciona' },
  { id: 'arquitetura', label: 'Arquitetura' },
  { id: 'diagrama', label: 'Fluxos animados' },
  { id: 'comando', label: 'Um comando' },
  { id: 'fluxos', label: 'Fluxos' },
  { id: 'seguranca', label: 'Segurança' },
  { id: 'falhas', label: 'E se…?' },
  { id: 'robustez', label: 'Robustez' },
  { id: 'hardware', label: 'Hardware' },
  { id: 'dados', label: 'Dados' },
  { id: 'decisoes', label: 'Decisões de engenharia' },
  { id: 'testes', label: 'Provas e testes' },
  { id: 'docs', label: 'Documentação técnica' },
  { id: 'historia', label: 'Linha do tempo' },
  { id: 'stack', label: 'Tecnologias' },
  { id: 'roadmap', label: 'Próximos passos' },
  { id: 'contato', label: 'Contato' },
] as const;

function Section({ id, title, icon, interactive = false, children }: { id: string; title: string; icon: ReactNode; interactive?: boolean; children: ReactNode }) {
  return (
    <section id={id} className="scroll-mt-28 bg-surface rounded-2xl border border-line p-5 lg:p-6 shadow-sm space-y-4">
      <h2 className="flex flex-wrap items-center gap-2.5 text-base font-extrabold text-ink">
        <span className="p-2 rounded-xl bg-brand-soft/60 text-brand-strong">{icon}</span>
        {title}
        {/* v5.83.0 (UX-33): quem bate o olho no título já sabe que a seção é de clicar */}
        {interactive && <InteractiveBadge />}
      </h2>
      {children}
    </section>
  );
}

function Pill({ children }: { children: ReactNode }) {
  return <span className="inline-flex px-2.5 py-1 rounded-lg bg-sunken text-xs font-bold text-ink">{children}</span>;
}

function Bullet({ children }: { children: ReactNode }) {
  return (
    <li className="flex items-start gap-2 text-sm text-ink-soft leading-relaxed">
      <CheckCircle2 className="w-4 h-4 text-brand shrink-0 mt-0.5" />
      <span>{children}</span>
    </li>
  );
}

/** v5.57.0: o essencial para quem tem pouco tempo (recrutador): fatos, sem jargão. */
const SUMMARY: ReadonlyArray<{ title: string; text: string }> = [
  { title: 'Hardware de verdade', text: 'Uma estação ESP32 mede 7 grandezas e abre uma válvula real; do clique à confirmação na tela leva cerca de 1,3 s.' },
  { title: 'Segurança em camadas', text: 'O servidor confere a posse da estação em toda chamada, o firmware é assinado e o convidado fica isolado e com prazo.' },
  { title: 'Feito para falhar bem', text: 'Sem internet, nada se perde; a válvula fecha sozinha no prazo; comandos repetidos não regam duas vezes.' },
  { title: 'Engenharia rastreável', text: `Mais de ${SITE_TESTS_FLOOR} testes no site e 10 verificações automáticas no GitHub a cada mudança; cada versão publicada com notas e assinatura.` },
];

const FLOWS: ReadonlyArray<{ title: string; icon: ReactNode; steps: string[]; note: string }> = [
  {
    title: 'Ligar a irrigação pelo site',
    icon: <Hand className="w-4 h-4" />,
    steps: [
      'Clique no botão',
      'API confere login e posse da estação',
      'Comando com número único (command_id)',
      'MQTT até a estação',
      'Válvula abre e a estação confirma (ACK)',
      'Tela confirma em tempo real',
    ],
    note: 'Cerca de 1,2 a 1,5 s do clique à confirmação na tela. Repetir o mesmo command_id não abre a válvula duas vezes (idempotência). Se a rede de quem visita bloquear o tempo real, o site confirma pela leitura da própria estação, por outro caminho.',
  },
  {
    title: 'Botão físico na estação',
    icon: <MousePointerClick className="w-4 h-4" />,
    steps: [
      'Segurar o botão por 1 s',
      'Mesmas proteções do site',
      'Evento com número único na memória da placa',
      'MQTT até a nuvem',
      'Nuvem registra e devolve um recibo',
      'Placa libera a vaga',
    ],
    note: 'Sem internet, o evento espera na memória e chega uma única vez quando a conexão volta. Pela internet ninguém consegue forjar um aperto: a placa recusa esse tipo de número vindo de fora.',
  },
  {
    title: 'Telemetria',
    icon: <Activity className="w-4 h-4" />,
    steps: ['Leitura dos sensores', 'Fila no cartão SD', 'MQTT', 'Regra do IoT Core', 'DynamoDB', 'Gráficos e histórico'],
    note: 'Se a internet cair, as leituras ficam no cartão SD e são reenviadas na volta, sem perder nem duplicar (testado com o roteador desligado).',
  },
  {
    title: 'Agendamentos',
    icon: <CalendarClock className="w-4 h-4" />,
    steps: ['Verificação a cada minuto', 'Confere a agenda no horário da estação', 'Confere chuva e umidade do solo', 'Envia o comando ou registra o motivo de pular'],
    note: 'Cada execução tem um identificador derivado da agenda e do horário: disparos duplicados no mesmo minuto não regam duas vezes.',
  },
  {
    title: 'Atualização de firmware (OTA)',
    icon: <Download className="w-4 h-4" />,
    steps: ['Versão assinada no computador do titular', 'Publicação na nuvem', 'Estação confere a assinatura antes de baixar', 'Confere de novo antes de gravar', 'Observa 90 s antes de aprovar'],
    note: 'A assinatura é conferida em 5 pontos. Se a rede cair no meio, o download continua de onde parou. Se a versão nova falhar, a placa volta sozinha para a anterior (rollback); depois de aprovada, ela ainda fica 24 h em experiência.',
  },
  {
    title: 'Acesso de convidado (Demo)',
    icon: <UserCheck className="w-4 h-4" />,
    steps: ['Titular gera um passe com validade', 'Convidado entra sem conta Google', 'Sessão isolada e limitada', 'Expira ou é revogada a qualquer momento'],
    note: 'O convidado pode ligar a válvula por pouco tempo e criar até 5 agendas na sessão; não vê dados pessoais e não altera o que é do titular.',
  },
];

const DECISIONS: ReadonlyArray<{ problem: string; decision: string; why: string }> = [
  {
    problem: 'Rede instável pode entregar o mesmo comando duas vezes',
    decision: 'Cada comando tem um número único (command_id) e a placa lembra dos últimos',
    why: 'Repetir o pedido não abre a válvula de novo (idempotência). Vale para o site, as agendas e os botões.',
  },
  {
    problem: 'A segurança da válvula não pode depender da internet',
    decision: 'Tempo máximo e estado seguro decididos na própria placa',
    why: 'Se a nuvem ou o Wi-Fi caírem com a válvula aberta, ela fecha sozinha no prazo. Ao religar, começa fechada.',
  },
  {
    problem: 'Leituras e confirmações não podem se perder num reinício',
    decision: 'Fila no cartão SD e confirmações gravadas na memória permanente',
    why: 'A placa só apaga o que a nuvem confirmou ter recebido. Reenvio sem duplicar.',
  },
  {
    problem: 'Dados ao vivo e séries longas têm perfis diferentes',
    decision: 'Firestore para estado e auditoria; DynamoDB para as leituras',
    why: 'Tempo real com regras de acesso no site, e consultas por período baratas para milhares de leituras.',
  },
  {
    problem: 'Atualizar a placa pela internet abre uma porta de ataque',
    decision: 'Firmware assinado digitalmente, com a chave guardada fora da nuvem',
    why: 'A placa recusa qualquer versão sem a assinatura do autor e volta à anterior se a nova falhar.',
  },
  {
    problem: 'Recrutadores precisam testar sem riscos',
    decision: 'Passe de convidado com sessão isolada, validade e limites',
    why: 'O convidado aciona a válvula de verdade, mas não vê dados pessoais nem altera o que é do titular.',
  },
  {
    problem: 'O projeto precisa caber no nível gratuito da nuvem',
    decision: 'Consultas leves por padrão: páginas de 50 itens e períodos curtos',
    why: 'O site abre com 1 a 6 horas de dados; períodos longos só quando pedidos, com limite por consulta.',
  },
  {
    problem: 'A rede de quem visita pode bloquear as atualizações em tempo real',
    decision: 'Um segundo caminho de confirmação, direto da estação pela API da AWS',
    why: 'Caso real: num teste, um convidado ligava a válvula e a tela não confirmava. Os registros mostraram que a estação e a nuvem respondiam em menos de 1 s; o bloqueio estava no navegador. Agora, se o tempo real falhar, a tela confirma pela leitura da estação e avisa o motivo.',
  },
  {
    problem: 'A estação no jardim só vai ser atualizada pela internet, e o Wi-Fi de lá pode ser fraco',
    decision: 'Download que continua de onde parou e recusa de versão antiga',
    why: 'Teste real: o roteador foi desligado e religado durante a atualização. Foram 9 tentativas, e em cada uma a placa continuou do ponto em que estava, conferiu a assinatura e aprovou a versão em 90 s. Uma versão antiga e um arquivo com assinatura trocada foram recusados.',
  },
  {
    problem: 'Uma biblioteca mais nova pesou demais na memória da placa',
    decision: 'Medir antes de trocar e ficar na versão estável por enquanto',
    why: 'Com a versão nova, sobravam só cerca de 18 KB de RAM com a conexão segura aberta, e a placa reiniciava por proteção. Voltando à versão estável, sobram cerca de 52 KB. A versão nova continua compilando no CI para uma segunda etapa.',
  },
  {
    problem: 'Mensagens de erro podem mostrar detalhes internos na tela',
    decision: 'Um tradutor único de erros para tudo que aparece ao usuário',
    why: 'Toda falha passa por uma função que devolve uma frase clara em português; um teste automático impede que alguém volte a mostrar a mensagem bruta.',
  },
  {
    problem: 'Uma versão nova pode travar só depois de horas ligada',
    decision: 'Período de experiência de 24 h depois de cada atualização',
    why: 'Se a versão nova travar 3 vezes nesse período, a estação fecha a válvula, volta sozinha para a anterior e avisa o motivo. Queda de energia não conta como travamento.',
  },
  {
    problem: 'Sem internet por dias, as agendas da nuvem não chegam e o jardim seca',
    decision: 'Rega de emergência decidida na própria estação',
    why: 'Depois de 24 h sem a nuvem, com o solo seco de verdade, sem chuva e com o relógio certo, a estação rega uma vez por dia, com as mesmas travas do botão. O registro chega quando a internet volta.',
  },
  {
    problem: 'Um travamento total do chip não é visto pelos vigias de dentro dele',
    decision: 'Um segundo microcontrolador, sem rádio, vigiando de fora',
    why: 'A estação manda um sinal de vida a cada 10 s; se ele parar, o supervisor a reinicia, e reiniciar sempre fecha a válvula. Ele não tem rede nem fio até o relé: não pode ser atacado nem abrir a água.',
  },
  {
    problem: 'Código feito com apoio de IA pode esconder falhas',
    decision: 'Revisão de segurança em camadas, testes automáticos e mudanças pequenas',
    why: 'Cada versão passa por testes, conferência de segredos e backup antes de ir ao ar, com caminho de volta.',
  },
];

const SECURITY_POINTS: ReadonlyArray<string> = [
  'Toda chamada à API exige login, e o servidor confere se o usuário é dono da estação (nada depende só da tela).',
  'Regras do banco de dados cobertas por testes automáticos no emulador (titular, convidado, intruso e anônimo).',
  'A estação tem um certificado só dela e não consegue publicar comandos: comando forjado vira alerta de segurança.',
  'Convidados com passe temporário, expiração, revogação, limites de uso e sessão isolada.',
  'Segredos guardados criptografados na nuvem; nada sensível no código, nos registros ou no navegador.',
  'Firmware assinado: uma versão adulterada é recusada pela placa antes de ser gravada.',
  'Origem do site restrita (CORS), cabeçalhos de segurança e política de conteúdo (CSP) no Hosting.',
  'Verificação de segredos antes de cada commit e dependências sem vulnerabilidades conhecidas.',
  'Alertas de segurança protegidos contra exclusão por 30 dias; ninguém edita a auditoria.',
  'Exportação CSV protegida contra “CSV injection” (fórmulas maliciosas no Excel).',
  'O endereço IP de quem resgata um passe só é guardado como impressão com chave secreta (LGPD).',
  'Código público gerado por um exportador que barra segredos; cada versão publicada com proveniência assinada.',
  'Erros na tela sempre em português e sem detalhe interno (nome de serviço, de tabela ou mensagem bruta), também para o convidado.',
  'Proteções da API “falham fechadas”: uma configuração errada mantém a checagem de posse ligada e nunca libera qualquer site (CORS).',
];

const ROBUSTNESS_POINTS: ReadonlyArray<string> = [
  'Válvula com tempo máximo de abertura na própria placa: mesmo sem internet, ela fecha sozinha.',
  'Ao religar após queda de energia, a válvula começa fechada (estado seguro).',
  'Confirmações (ACK) gravadas na memória da placa até a nuvem receber: nada se perde num reinício.',
  'Proteção contra comandos repetidos ou em rajada, com prioridade para o “desligar”.',
  'Comando antigo que chega depois da queda de rede é descartado, sem abrir a válvula.',
  'Watchdog, observação de 90 s após atualização e volta automática para a versão anterior.',
  'Sem internet, as leituras esperam no cartão SD: em 12,3 h fora do ar chegaram 1.528 de 1.528, sem repetir.',
  'Atualização em “boot limpo”: a placa reinicia antes de baixar, para ter memória contínua de sobra.',
  'Se a rede cair no meio da atualização, o download continua de onde parou (testado com o roteador caindo: 9 retomadas).',
  'Sensor de solo que explica a falha: “fora do solo” é diferente de “cabo solto”, e as agendas esperam até resolver.',
  'Sensores vigiados por canal: umidade travada ou termômetros discordando viram aviso.',
  'Estação parou de mandar leituras: e-mail de alerta, e outro quando ela volta.',
  'Versão nova em experiência por 24 h: se travar 3 vezes, a estação volta sozinha para a anterior.',
  'Sem a nuvem por 24 h e com o solo seco: uma rega de emergência por dia, decidida na própria estação.',
  'Caixa-preta no cartão: avisos e erros sobrevivem a um travamento e ficam guardados por 7 dias.',
  'Supervisor externo: um segundo chip, sem rádio, reinicia a estação se ela parar de dar sinal de vida.',
];

const SENSORS: ReadonlyArray<{ icon: ReactNode; name: string; text: string }> = [
  { icon: <Thermometer className="w-4 h-4 text-[#FB8C00]" />, name: 'Temperatura e umidade do ar', text: 'sensor digital AHT20 (I²C)' },
  { icon: <Gauge className="w-4 h-4" style={{ color: AgroColors.sensorPressure }} />, name: 'Pressão do ar', text: 'barômetro BMP280; a queda em 3 h, cruzada com a previsão, avisa chuva provável' },
  { icon: <Sprout className="w-4 h-4 text-[#6D4C41]" />, name: 'Umidade do solo', text: 'sensor capacitivo calibrado (seco/encharcado)' },
  { icon: <Sun className="w-4 h-4 text-amber-600" />, name: 'Luminosidade', text: 'luz relativa de 0 a 100%' },
  { icon: <Sparkles className="w-4 h-4 text-[#8E24AA]" />, name: 'Índice UV', text: 'escala da OMS' },
  { icon: <CloudRain className="w-4 h-4 text-info" />, name: 'Chuva', text: 'placa resistiva; bloqueia a rega quando molhada' },
  { icon: <Droplets className="w-4 h-4 text-[#1E88E5]" />, name: 'Válvula solenoide', text: 'acionada por relé; estado seguro = fechada' },
];

const STACK: ReadonlyArray<{ group: string; items: string[] }> = [
  { group: 'Firmware', items: ['ESP32', 'ESP32-C3 (supervisor)', 'C++ / Arduino', 'FreeRTOS', 'PlatformIO', 'MQTT + TLS mútuo', 'NVS', 'microSD'] },
  { group: 'Nuvem', items: ['AWS IoT Core', 'API Gateway', 'Lambda (Python e Node.js)', 'DynamoDB', 'S3', 'EventBridge Scheduler', 'SSM Parameter Store', 'CloudWatch', 'CloudTrail'] },
  { group: 'Firebase', items: ['Authentication', 'Cloud Firestore', 'Hosting'] },
  { group: 'Web', items: ['React 18', 'TypeScript', 'Vite', 'Tailwind CSS', 'TanStack Query', 'Apache ECharts', 'Zod'] },
  { group: 'Qualidade', items: ['GitHub Actions', 'Vitest', 'Playwright', 'pytest', 'testes do firmware no PC', 'AddressSanitizer', 'gitleaks', 'CodeQL', 'OpenSSF Scorecard', 'Sigstore'] },
];

const TEST_STATS: ReadonlyArray<{ value: string; label: string; text: string }> = [
  { value: '1.528/1.528', label: 'leituras em 12,3 h sem internet', text: 'Roteador desligado por meio dia, com 2 reinícios no meio: nada perdido, nada repetido.' },
  { value: `${SITE_TESTS_FLOOR}+`, label: 'testes automáticos do site', text: 'Regras de tela, confirmação da válvula, agendas, CSV e proteções, a cada versão.' },
  { value: '400+', label: 'testes das funções da nuvem', text: 'Unidade, caracterização e regras de negócio: o comportamento conferido antes e depois de cada refatoração.' },
  { value: '67', label: 'testes das regras do banco', text: 'Titular, convidado, intruso e anônimo, no emulador do Firestore.' },
  { value: '10', label: 'verificações a cada mudança', text: 'No GitHub: site, firmware (inclusive com detectores de erro de memória), nuvem, regras, segredos e documentação.' },
  { value: '3/3', label: 'ataques ao OTA recusados', text: 'Firmware adulterado, assinatura errada e versão antiga: a placa recusa.' },
  { value: '9/9', label: 'retomadas do download no OTA', text: 'Roteador desligado e religado durante a atualização: nas 9 tentativas, a placa continuou de onde parou.' },
  { value: '1 comando', label: 'para rodar todos os testes', text: 'Com Docker, qualquer pessoa roda as 7 suítes do projeto em cerca de 3 min, como no CI.' },
  { value: '0', label: 'alertas de vulnerabilidade', text: 'Dependências vigiadas pelo GitHub; cada alerta analisado e corrigido no mesmo dia.' },
  { value: '1,2–1,5 s', label: 'do clique à confirmação', text: 'Medido do navegador até a tela, passando pela estação e pela nuvem.' },
];

const MILESTONES: ReadonlyArray<{ when: string; title: string; text: string; link?: { href: string; label: string } }> = [
  {
    when: '2024',
    title: 'TCC em Análise e Desenvolvimento de Sistemas (IFSul)',
    text: 'Origem do projeto: protótipo com ESP32, sensores de umidade e válvula, agendamentos e um site em PHP/Laravel. Orientação de Vinícius Alves Hax.',
    link: { href: TCC_URL, label: 'Ler o TCC na biblioteca do IFSul' },
  },
  { when: '2026', title: 'V5: arquitetura em nuvem', text: 'AWS IoT Core, funções Lambda, DynamoDB e Firebase; site refeito em React e TypeScript.' },
  { when: 'nov/2026', title: 'Revisão de segurança em camadas', text: 'Posse da estação conferida no servidor, regras do banco testadas, limite de pedidos, segredos protegidos e acesso de convidado isolado.' },
  { when: 'nov/2026', title: 'Firmware assinado', text: 'Atualização pela internet (OTA) com assinatura digital conferida em 5 pontos e volta automática se falhar.' },
  { when: 'nov/2026', title: 'Estação resiliente', text: 'Fila no cartão SD, confirmações duráveis, proteção contra rajadas e testes de queda de rede e de energia.' },
  { when: 'nov/2026', title: 'Site profissional', text: 'Auditoria com filtros e exclusão segura, agendamentos inteligentes, histórico com CSV, explicações e diagramas.' },
  { when: 'nov/2026', title: 'Controles na estação', text: 'Botões físicos de irrigação e display, com eventos rastreáveis confirmados pela nuvem, e página pública de apresentação.' },
  { when: 'nov/2026', title: 'Tema escuro e notificações', text: 'Tema claro, escuro ou automático e central de avisos: estação offline, sensores, chuva prevista, regas puladas, firmware novo e falhas.' },
  { when: 'nov/2026', title: 'Site rápido, acessível e no celular', text: 'Design system com tema claro e escuro, páginas sob demanda com orçamento de peso, janelas acessíveis, atalhos de teclado e versão para celular.' },
  { when: 'nov/2026', title: 'Código público com publicação segura', text: 'Repositório no GitHub gerado por um exportador que barra segredos e dados pessoais, com as decisões de arquitetura documentadas.' },
  { when: 'nov/2026', title: 'Agendas no horário de cada estação', text: 'Fuso por estação, busca de cidade e previsão de chuva com um só salvar, testados de ponta a ponta em três fusos.' },
  { when: 'dez/2026', title: 'Experiência do convidado', text: 'Faixa com o tempo restante, tour de 3 passos, código fácil de digitar e tela de despedida.' },
  { when: 'dez/2026', title: 'Confirmação que resiste a rede bloqueada', text: 'Incidente real investigado com os registros da nuvem e do navegador; a tela ganhou um segundo caminho de confirmação.' },
  { when: 'dez/2026', title: 'Sensor de pressão e aviso de chuva provável', text: 'AHT20 e BMP280: a queda da pressão em 3 h, cruzada com a previsão, avisa chuva; dois termômetros revelam sensor travado.' },
  { when: 'dez/2026', title: 'Repositório reproduzível com CI', text: 'Qualquer pessoa clona e roda os testes; 10 verificações automáticas no GitHub e nota de segurança do OpenSSF Scorecard.' },
  { when: 'dez/2026', title: 'Documentação de engenharia', text: 'Arquitetura arc42, modelo de ameaças, análise de modos de falha, 17 decisões registradas e esquema elétrico conferido contra o firmware.' },
  { when: 'dez/2026', title: 'Refatoração em produção com prova', text: 'A função de comandos virou módulos sem mudar nenhum teste de comportamento, com versão imutável e volta automática no deploy.' },
  { when: 'dez/2026', title: 'Operação: alertas e versões assinadas', text: 'E-mail quando a estação para de mandar leituras e quando volta; alarme também para falhas que terminariam como “sucesso”; cada versão publicada com notas e proveniência assinada.' },
  { when: 'dez/2026', title: 'Testes com um comando', text: 'Uma imagem Docker com as mesmas versões do CI roda todas as suítes (firmware, nuvem, regras e site) numa máquina qualquer.' },
  { when: 'dez/2026', title: 'Sensor de solo que explica a falha', text: 'A tela diferencia “fora do solo” de “sem sinal” e ganhou a calibração assistida: “usar a leitura atual como seco ou molhado”.' },
  { when: 'dez/2026', title: 'Firmware atualizado só pela internet', text: 'A versão 5.32.2 foi instalada como será no jardim, sem cabo e com o roteador caindo no meio: 9 retomadas do download, assinatura conferida e versão antiga recusada.' },
  { when: 'dez/2026', title: 'Telas mais simples', text: 'Pergunta antes de regar com o solo já úmido, gráfico rápido de 24 h ao tocar num sensor, tempo de rega em segundos com atalhos, previsão do local da estação e erros em português claro.' },
  { when: 'dez/2026', title: 'Teste de ponta a ponta do convidado', text: 'Um navegador de verdade entra como convidado, liga a válvula e confere a confirmação, no computador e no celular, a cada mudança.' },
  { when: 'dez/2026', title: 'Firmware de campo', text: 'Cada versão nova fica 24 h em experiência e a estação volta sozinha à anterior se travar; sem a nuvem por 24 h e com o solo seco, ela rega sozinha uma vez por dia.' },
  { when: 'dez/2026', title: 'Litros por rega, sem sensor de vazão', text: 'A vazão é medida uma vez; cada rega registra os litros estimados pelo tempo que a válvula ficou aberta.' },
  { when: 'dez/2026', title: 'Auditorias externas conferidas', text: 'Pareceres de outras IAs sobre o site, a nuvem, o CI e o repositório público foram conferidos ponto a ponto contra o código; o que procedia virou correção com teste.' },
  { when: 'dez/2026', title: 'Caixa-preta e agendas mais firmes', text: 'Avisos e erros ficam gravados no cartão e sobrevivem a um travamento; o agendador ganhou meta padrão igual à da tela e limite de agendas conferido no servidor.' },
  { when: 'dez/2026', title: 'Supervisor externo', text: 'Um segundo microcontrolador, sem rádio, vigia a estação de fora e a reinicia se ela travar de um jeito que os vigias internos não enxergam.' },
  { when: 'dez/2026', title: 'Telas que explicam o que dá para fazer', text: 'Menu lateral que recolhe para dar espaço aos gráficos, avisos que dá para marcar, dispensar e seguir até o problema, e diagramas desta página com cara de clicáveis.' },
  ...(STATION_IN_GARDEN
    ? [{ when: 'dez/2026', title: 'Estação no jardim', text: 'Instalada no jardim, atualizada só pela internet e enviando leituras a cada 15 min.' }]
    : []),
];

/** Coluna "Agora" dos próximos passos: muda quando a estação vai para o jardim (`STATION_IN_GARDEN`). */
export const ROADMAP_NOW: Record<'bancada' | 'jardim', readonly string[]> = {
  bancada: ['Instalação da estação no jardim', 'Calibração do sensor de solo na terra do jardim', 'Fotos e vídeo da estação montada', 'Estudo com dados reais: pressão do ar e chuva'],
  jardim: ['Acompanhar as primeiras semanas da estação no jardim', 'Calibração do sensor de solo na terra do jardim', 'Fotos e vídeo da estação montada', 'Estudo com dados reais: pressão do ar e chuva'],
};
export const ROADMAP_NEXT: readonly string[] = ['Botão da estação com o tempo de rega em segundos, igual ao site', 'Litros de água por rega na tela', 'Gráficos de meses e anos com resumos por hora e por dia', 'Instalar o site como aplicativo no celular (PWA)'];
export const ROADMAP_FUTURE: readonly string[] = ['Sensor de vazão para confirmar que a água saiu', 'Engenharia de dados em camadas (bronze, prata e ouro) e painéis de BI', 'Indicadores de água economizada e regas evitadas'];

const ROADMAP: ReadonlyArray<{ title: string; icon: ReactNode; tone: string; items: readonly string[] }> = [
  {
    title: 'Agora',
    icon: <Hourglass className="w-4 h-4 text-brand" />,
    tone: 'border-[#A5D6A7] bg-brand-tint/50',
    items: STATION_IN_GARDEN ? ROADMAP_NOW.jardim : ROADMAP_NOW.bancada,
  },
  {
    title: 'Próximo',
    icon: <Rocket className="w-4 h-4 text-info" />,
    tone: 'border-info-soft bg-info-tint/50',
    items: ROADMAP_NEXT,
  },
  {
    title: 'Futuro',
    icon: <Telescope className="w-4 h-4 text-[#7B1FA2]" />,
    tone: 'border-[#E1BEE7] bg-[#F3E5F5]/50',
    items: ROADMAP_FUTURE,
  },
];

/** Onde a estação está hoje (parágrafo de Hardware). */
export const STATION_PLACE_TEXT: Record<'bancada' | 'jardim', string> = {
  bancada: 'Hoje a estação está em bancada; a instalação no jardim é um dos próximos passos.',
  jardim: 'A estação está instalada no jardim e é atualizada só pela internet.',
};

export function AboutProjectPage() {
  return (
    <div className="space-y-5">
      {/* Capa */}
      <div id="visao" className="scroll-mt-28 rounded-2xl overflow-hidden shadow-sm border border-[#1B5E20]/20">
        <div className="bg-gradient-to-br from-brand-strong via-brand to-[#388E3C] text-white p-6 lg:p-8 space-y-4">
          <div className="flex items-center gap-3">
            <span className="p-3 rounded-2xl bg-white/15 border border-white/20">
              <Sprout className="w-7 h-7" />
            </span>
            <div>
              <h1 className="text-xl lg:text-2xl font-extrabold">AgroSmart Precision IoT</h1>
              <p className="text-sm text-white/85">Irrigação inteligente de ponta a ponta: do sensor no jardim à tela do celular.</p>
            </div>
          </div>
          <p className="text-sm text-white/90 max-w-3xl leading-relaxed">
            Uma estação com ESP32 mede o solo, o ar, a luz, o UV e a chuva, e controla uma válvula de irrigação. A nuvem guarda as
            leituras, executa os agendamentos levando o clima em conta e envia comandos com confirmação. Este site permite
            acompanhar tudo em tempo real, irrigar com um clique e auditar cada ação.
          </p>
          <div className="flex flex-wrap gap-2">
            {['Começou como TCC em Análise e Desenvolvimento de Sistemas (IFSul, 2024)', 'Versão 5 com revisão completa de segurança', 'Acesso de demonstração para convidados'].map((t) => (
              <span key={t} className="px-3 py-1 rounded-full bg-white/15 border border-white/20 text-xs font-bold">
                {t}
              </span>
            ))}
          </div>
          <div className="flex flex-wrap gap-2.5">
          <a
            href="https://github.com/JamesEhlert/agrosmart-iot"
            target="_blank"
            rel="noopener noreferrer"
            data-testid="repo-link"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white text-brand-strong text-sm font-extrabold shadow-sm hover:bg-white/90 transition focus:outline-none focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-brand"
          >
            <Github className="w-4 h-4" aria-hidden="true" />
            Ver o código no GitHub
          </a>
          <a
            href={TCC_URL}
            target="_blank"
            rel="noopener noreferrer"
            data-testid="tcc-link"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl border border-white/40 bg-white/10 text-white text-sm font-extrabold hover:bg-white/20 transition focus:outline-none focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-brand"
          >
            <GraduationCap className="w-4 h-4" aria-hidden="true" />
            Ler o TCC (origem do projeto)
          </a>
          </div>
        </div>
        {/* v5.83.0: a borda direita esmaece para mostrar que a lista de seções continua (rola para o lado) */}
        <nav className="bg-surface px-4 py-3 flex gap-2 overflow-x-auto scroll-x-contained [mask-image:linear-gradient(to_right,black_88%,transparent)]" aria-label="Seções da página">
          {SECTIONS.map((s) => (
            <a
              key={s.id}
              href={`#${s.id}`}
              className="shrink-0 px-3 py-1.5 rounded-xl bg-sunken text-xs font-bold text-ink-muted hover:text-brand-strong hover:bg-brand-soft/50 transition"
            >
              {s.label}
            </a>
          ))}
        </nav>
      </div>

      <Section id="resumo" title="Em 30 segundos" icon={<Gauge className="w-4 h-4" />}>
        <ul className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3" data-testid="about-summary">
          {SUMMARY.map((h) => (
            <li key={h.title} className="rounded-xl bg-subtle border border-line p-4">
              <p className="text-sm font-extrabold text-ink">{h.title}</p>
              <p className="text-xs text-ink-muted mt-1 leading-relaxed">{h.text}</p>
            </li>
          ))}
        </ul>
      </Section>

      <Section id="como" title="Como funciona em 1 minuto" icon={<Zap className="w-4 h-4" />}>
        <ol className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {[
            ['Mede', 'A estação faz as 7 medições e envia à nuvem por um canal criptografado, a cada 30 s na bancada e a cada 15 min no jardim.'],
            ['Decide', 'Na hora de uma agenda, a nuvem confere chuva, previsão e umidade do solo antes de regar.'],
            ['Age', 'A válvula abre por um tempo definido, com limite de segurança na própria placa.'],
            ['Confirma', 'A estação confirma cada ação; o site mostra o resultado e guarda tudo na auditoria.'],
          ].map(([t, d], i) => (
            <li key={t} className="rounded-xl bg-subtle border border-line p-4">
              <span className="inline-flex w-7 h-7 rounded-full bg-brand text-white text-xs font-extrabold items-center justify-center">{i + 1}</span>
              <p className="mt-2 text-sm font-extrabold text-ink">{t}</p>
              <p className="text-xs text-ink-muted mt-1 leading-relaxed">{d}</p>
            </li>
          ))}
        </ol>
      </Section>

      <Section id="arquitetura" title="Arquitetura" interactive icon={<Compass className="w-4 h-4" />}>
        <ArchitectureExplorer />
        <p className="text-xs text-ink-muted leading-relaxed">
          A estação só conversa com a AWS (MQTT com certificado próprio). O site usa o Firebase para login e dados em tempo real, e chama a
          API da AWS para comandos e leituras. Cada função na nuvem tem permissões mínimas, só para o que precisa fazer.
        </p>
      </Section>

      <Section id="diagrama" title="Fluxos de dados (animado)" interactive icon={<Activity className="w-4 h-4" />}>
        <p className="text-xs text-ink-muted leading-relaxed">
          Cada linha é um caminho que os dados percorrem. Os pontos coloridos mostram o sentido: leituras subindo da estação, comandos descendo
          do site e confirmações voltando.
        </p>
        <FlowLanesDiagram />
      </Section>

      <Section id="comando" title="Um comando, passo a passo" icon={<Timer className="w-4 h-4" />}>
        <CommandTimeline />
      </Section>

      <Section id="fluxos" title="Fluxos em detalhe" icon={<RefreshCw className="w-4 h-4" />}>
        <ShowMore items={FLOWS} initial={2} moreLabel={`Ver os ${FLOWS.length} fluxos`} testId="about-flows">
          {(flows) => (
        <div className="space-y-4">
          {flows.map((f) => (
            <div key={f.title} className="rounded-xl border border-line p-4 space-y-3">
              <p className="flex items-center gap-2 text-sm font-extrabold text-ink">
                <span className="p-1.5 rounded-lg bg-brand-soft/60 text-brand-strong">{f.icon}</span>
                {f.title}
              </p>
              <div className="flex flex-wrap items-center gap-1.5">
                {f.steps.map((s, i) => (
                  <span key={s} className="inline-flex items-center gap-1.5">
                    <span className="px-2.5 py-1 rounded-lg bg-[#F1F8E9] border border-[#C5E1A5] text-xs font-bold text-[#33691E]">{s}</span>
                    {i < f.steps.length - 1 && <ArrowRight className="w-3.5 h-3.5 text-[#78909C]" aria-hidden="true" />}
                  </span>
                ))}
              </div>
              <p className="text-xs text-ink-muted leading-relaxed">{f.note}</p>
            </div>
          ))}
        </div>
          )}
        </ShowMore>
      </Section>

      <Section id="seguranca" title="Segurança por design" icon={<ShieldCheck className="w-4 h-4" />}>
        <p className="text-xs text-ink-muted leading-relaxed">
          Defesa em camadas: o caminho de um comando, do navegador até a válvula, e o que cada camada confere no caminho.
        </p>
        <DefenseLayersDiagram />
        <p className="text-sm font-extrabold text-ink pt-2">Em resumo</p>
        <ShowMore items={SECURITY_POINTS} initial={4} moreLabel={`Ver as ${SECURITY_POINTS.length} proteções`} testId="about-security">
          {(points) => (
        <ul className="grid md:grid-cols-2 gap-x-6 gap-y-2">
          {points.map((t) => <Bullet key={t}>{t}</Bullet>)}
        </ul>
          )}
        </ShowMore>
      </Section>

      <Section id="falhas" title="E se…? Falhas e como o sistema reage" interactive icon={<Siren className="w-4 h-4" />}>
        <p className="text-xs text-ink-muted leading-relaxed">
          Veja, passo a passo, o que cada parte faz sozinha e em que estado tudo termina. Os cenários vêm da análise de modos de falha
          do projeto; cada um aponta a prova.
        </p>
        <FailureScenarios />
      </Section>

      <Section id="robustez" title="Robustez da estação" icon={<HardDrive className="w-4 h-4" />}>
        <ShowMore items={ROBUSTNESS_POINTS} initial={6} moreLabel={`Ver as ${ROBUSTNESS_POINTS.length} proteções da estação`} testId="about-robustness">
          {(points) => (
        <ul className="grid md:grid-cols-2 gap-x-6 gap-y-2">
          {points.map((t) => <Bullet key={t}>{t}</Bullet>)}
        </ul>
          )}
        </ShowMore>
      </Section>

      <Section id="hardware" title="Hardware" icon={<Cpu className="w-4 h-4" />}>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {SENSORS.map((s) => (
            <div key={s.name} className="flex items-start gap-2.5 rounded-xl bg-subtle border border-line p-3">
              <span className="mt-0.5">{s.icon}</span>
              <div>
                <p className="text-sm font-bold text-ink">{s.name}</p>
                <p className="text-xs text-ink-muted">{s.text}</p>
              </div>
            </div>
          ))}
        </div>
        <p className="text-xs text-ink-muted leading-relaxed">
          Também: display OLED, relógio com bateria, cartão microSD para a fila offline, dois botões físicos, LED de estado e um
          supervisor externo (ESP32-C3, sem rádio) que vigia a estação de fora. O projeto elétrico separa a alimentação do relé da
          placa e inclui proteção para a válvula de 220 V (dispositivo DR, fusível e varistor).{' '}
          {STATION_IN_GARDEN ? STATION_PLACE_TEXT.jardim : STATION_PLACE_TEXT.bancada}
        </p>
        <a
          href={repoDoc('docs/hardware/esquema-eletrico.svg')}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1.5 text-xs font-bold text-brand hover:text-brand-strong underline underline-offset-2"
        >
          <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
          Ver o esquema elétrico (conferido automaticamente contra a pinagem do firmware)
        </a>
      </Section>

      <Section id="dados" title="Onde os dados ficam" icon={<Database className="w-4 h-4" />}>
        <div className="grid md:grid-cols-2 gap-4">
          <div className="rounded-xl border border-[#FFE0B2] bg-[#FFF8E1]/40 p-4">
            <p className="text-sm font-extrabold text-ink">Cloud Firestore · tempo real</p>
            <p className="text-xs text-ink-muted mb-3">O que o site mostra ao vivo e a auditoria.</p>
            <div className="font-mono text-[12px] leading-6 text-ink-soft">
              <div><strong>estações</strong> / {'{estação}'}</div>
              <div className="pl-5 border-l-2 border-[#FFCC80] ml-2">
                <div>configurações · estado da válvula · presença · firmware</div>
                <div><strong>comandos</strong> — cada pedido e o seu ACK</div>
                <div><strong>histórico</strong> — auditoria e alertas</div>
                <div><strong>agendas</strong> — rotinas semanais</div>
              </div>
            </div>
          </div>
          <div className="rounded-xl border border-[#C5CAE9] bg-[#E8EAF6]/40 p-4">
            <p className="text-sm font-extrabold text-ink">DynamoDB · série temporal</p>
            <p className="text-xs text-ink-muted mb-3">Uma linha por leitura enviada pela estação.</p>
            <div className="grid grid-cols-[auto,1fr] gap-x-3 gap-y-1.5 text-[12px]">
              <span className="px-2 py-0.5 rounded-md bg-[#3949AB] text-white font-bold text-[11px] h-fit">CHAVE</span>
              <span className="text-ink-soft"><strong>estação</strong> + <strong>data/hora</strong> (consulta por período é rápida)</span>
              <span className="px-2 py-0.5 rounded-md bg-[#5C6BC0] text-white font-bold text-[11px] h-fit">DADOS</span>
              <span className="text-ink-soft">solo, ar, pressão, luz, UV, chuva, válvula, sinal Wi-Fi, memória, firmware</span>
              <span className="px-2 py-0.5 rounded-md bg-[#9FA8DA] text-[#1A237E] font-bold text-[11px] h-fit">PRÓXIMO</span>
              <span className="text-ink-soft">resumos por hora e por dia para gráficos de meses e anos</span>
            </div>
          </div>
        </div>
      </Section>

      <Section id="decisoes" title="Decisões de engenharia" icon={<Lightbulb className="w-4 h-4" />}>
        <p className="text-xs text-ink-muted leading-relaxed">Problemas reais do projeto, a decisão tomada e o porquê.</p>
        <ShowMore items={DECISIONS} initial={3} moreLabel={`Ver as ${DECISIONS.length} decisões`} testId="about-decisions">
          {(decisions) => (
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-3">
          {decisions.map((d) => (
            <div key={d.problem} className="rounded-xl border border-line bg-subtle p-4">
              <p className="text-xs font-bold uppercase tracking-wide text-ink-muted">Problema</p>
              <p className="text-sm font-bold text-ink leading-snug">{d.problem}</p>
              <p className="mt-2 text-xs font-bold uppercase tracking-wide text-brand">Decisão</p>
              <p className="text-sm text-brand-strong font-semibold leading-snug">{d.decision}</p>
              <p className="mt-2 text-xs text-ink-muted leading-relaxed">{d.why}</p>
            </div>
          ))}
        </div>
          )}
        </ShowMore>
      </Section>

      <Section id="testes" title="Provas e testes" icon={<FlaskConical className="w-4 h-4" />}>
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          {TEST_STATS.map((s) => (
            <div key={s.label} className="rounded-xl bg-subtle border border-line p-3.5">
              <p className="text-xl font-extrabold text-brand-strong">{s.value}</p>
              <p className="text-xs font-bold text-ink mt-0.5">{s.label}</p>
              <p className="text-xs text-ink-muted mt-1 leading-snug">{s.text}</p>
            </div>
          ))}
        </div>
      </Section>

      <Section id="docs" title="Documentação técnica" icon={<BookOpen className="w-4 h-4" />}>
        <p className="text-xs text-ink-muted leading-relaxed">
          Para quem quer ir fundo: a documentação de engenharia mora no repositório público, versionada junto com o código e conferida
          pelo CI.
        </p>
        <ul className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3" data-testid="engineering-docs">
          {ENGINEERING_DOCS.map((d) => (
            <li key={d.path}>
              <a
                href={repoDoc(d.path)}
                target="_blank"
                rel="noopener noreferrer"
                className="block h-full rounded-xl border border-line bg-subtle p-4 hover:border-brand hover:bg-brand-tint/40 transition focus:outline-none focus-visible:ring-2 focus-visible:ring-brand"
              >
                <span className="flex items-center gap-1.5 text-sm font-extrabold text-ink">
                  <BookOpen className="w-4 h-4 text-brand shrink-0" aria-hidden="true" />
                  {d.title}
                </span>
                <span className="block text-xs text-ink-muted mt-1 leading-relaxed">{d.text}</span>
              </a>
            </li>
          ))}
        </ul>
        <a
          href={`${REPO_URL}/releases`}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1.5 text-xs font-bold text-brand hover:text-brand-strong underline underline-offset-2"
        >
          <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
          Todas as versões, com notas e proveniência assinada
        </a>
      </Section>

      <Section id="historia" title="Linha do tempo do projeto" icon={<History className="w-4 h-4" />}>
        <p className="text-xs text-ink-muted leading-relaxed">
          Do TCC de 2024 até hoje. Fechada, a lista mostra os marcos mais recentes.
        </p>
        <ShowMore items={MILESTONES} initial={6} from="end" moreLabel={`Ver a história completa (${MILESTONES.length} marcos, desde 2024)`} testId="about-timeline">
          {(milestones) => (
        <ol className="relative border-l-2 border-brand-soft ml-2 space-y-4">
          {milestones.map((m, i) => (
            <li key={m.title} className="pl-5 relative">
              <span className="absolute -left-[9px] top-1 w-4 h-4 rounded-full bg-brand border-2 border-white shadow" />
              {/* a data aparece só quando muda (evita "nov/2026" repetido em sequência) */}
              {(i === 0 || milestones[i - 1].when !== m.when) && (
                <p className="text-[11px] font-extrabold uppercase tracking-wide text-brand">{m.when}</p>
              )}
              <p className="text-sm font-extrabold text-ink">{m.title}</p>
              <p className="text-xs text-ink-muted leading-relaxed">{m.text}</p>
              {m.link && (
                <a
                  href={m.link.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="mt-1 inline-flex items-center gap-1.5 text-xs font-bold text-brand hover:text-brand-strong underline underline-offset-2"
                >
                  <GraduationCap className="w-3.5 h-3.5" aria-hidden="true" />
                  {m.link.label}
                </a>
              )}
            </li>
          ))}
        </ol>
          )}
        </ShowMore>
      </Section>

      <Section id="stack" title="Tecnologias" icon={<Layers className="w-4 h-4" />}>
        <div className="space-y-3">
          {STACK.map((g) => (
            <div key={g.group} className="flex flex-col sm:flex-row sm:items-center gap-2">
              <span className="w-24 shrink-0 text-xs font-extrabold text-ink-muted uppercase tracking-wide">{g.group}</span>
              <div className="flex flex-wrap gap-1.5">
                {g.items.map((i) => (
                  <Pill key={i}>{i}</Pill>
                ))}
              </div>
            </div>
          ))}
        </div>
      </Section>

      <Section id="roadmap" title="Próximos passos" icon={<MapIcon className="w-4 h-4" />}>
        <div className="grid md:grid-cols-3 gap-3">
          {ROADMAP.map((col) => (
            <div key={col.title} className={`rounded-xl border p-4 ${col.tone}`}>
              <p className="flex items-center gap-2 text-sm font-extrabold text-ink">
                {col.icon}
                {col.title}
              </p>
              <ul className="mt-2 space-y-1.5">
                {col.items.map((i) => (
                  <li key={i} className="text-xs text-ink-soft leading-relaxed flex gap-1.5">
                    <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-brand shrink-0" />
                    {i}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="flex items-center gap-2 pt-2 text-xs text-ink-muted">
          <Lock className="w-3.5 h-3.5" />
          <span>
            Projeto e engenharia: <strong className="text-ink">James Rafael Ehlert Reinard</strong>.
          </span>
        </div>
      </Section>

      <Section id="contato" title="Autor e contato" icon={<Contact className="w-4 h-4" />}>
        <AuthorContact />
      </Section>
    </div>
  );
}
