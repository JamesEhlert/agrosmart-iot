# Documentação do AgroSmart V5

Mapa de toda a documentação, organizado pelo que você quer fazer. A organização segue o modelo
**Diátaxis**:
- **guias** resolvem uma tarefa;
- **referência** dá fatos exatos para consultar;
- **explicação** conta o porquê.

## Comece por aqui

| Você quer… | Leia |
|---|---|
| Entender o projeto em 5 minutos | [README](../README.pt-BR.md) ([English](../README.md)) |
| Ver problemas reais e como foram resolvidos | [Estudos de caso](estudos-de-caso.md) (9 casos, cada um com a prova) |
| Mostrar o sistema em 1 página (entrevista, LinkedIn, impressão A4) | Pôster em português ([PDF](poster/poster.pt.pdf), [imagem](poster/poster.pt.png)) e em inglês ([PDF](poster/poster.en.pdf), [imagem](poster/poster.en.png)) |
| Ver todas as telas do site, no computador e no celular | [Galeria de telas](telas.md) (geradas a partir do código, com dados fictícios) |
| Entender o desenho do sistema | [Arquitetura (arc42)](arquitetura/README.md) |
| Saber por que uma decisão foi tomada | [Decisões de arquitetura (ADRs)](adr/README.md) |
| Rodar os testes na sua máquina | Seção "Run it on your machine" do [README](../README.md) e a [estratégia de testes](testing.md) |
| Contribuir | [CONTRIBUTING](../CONTRIBUTING.md) |

## Explicação: como e por quê

| Documento | Conteúdo |
|---|---|
| [Arquitetura (arc42)](arquitetura/README.md) | Metas, restrições, contexto e contêineres (C4), fluxos, implantação, conceitos transversais, cenários de qualidade, riscos e dívida técnica |
| [Função de comandos](arquitetura/funcao-de-comandos.md) | Como a Lambda principal foi dividida em módulos, o caminho de um LIGAR, os testes e o que falta |
| [Architecture (English summary)](architecture.md) | Os três fluxos principais, em inglês |
| [ADRs](adr/README.md) | 17 decisões, com contexto e consequências |
| [Plataforma de dados: hoje e plano da V6](arquitetura/plataforma-de-dados.md) | Como os gráficos de meses e anos ficaram leves (resumos de 15 min), o que projetos parecidos fazem e o plano em fases de bronze/prata/ouro, BI e ciência de dados |
| [Segurança: visão geral](security.md) | Controles, cadeia de suprimentos, Scorecard (inglês) |
| [Modelo de ameaças](seguranca/modelo-de-ameacas.md) | Ativos, fronteiras de confiança, 43 ameaças STRIDE, riscos aceitos e pendências |
| [Privacidade e LGPD](seguranca/privacidade-lgpd.md) | Registro das operações de tratamento, bases legais, retenção |
| [Modos de falha (FMEA)](operacao/modos-de-falha.md) | 27 falhas, reação automática, detecção e onde investir |
| [Estudos de caso](estudos-de-caso.md) | 9 problemas reais: contexto, decisão, resultado medido e evidência |

## Referência: fatos exatos

| Documento | Conteúdo |
|---|---|
| [Regras de negócio](especificacao/regras-de-negocio.md) | Cada regra (RN-xxx) com o código que a garante e o teste que a prova |
| [Papéis e permissões](especificacao/papeis-e-permissoes.md) | Titular, convidado e anônimo: quem faz o quê e onde é conferido |
| [Máquinas de estado e relógios](especificacao/maquinas-de-estado.md) | O comando, a válvula e a atualização de firmware em diagramas; todos os prazos do sistema numa linha do tempo, conferidos contra o código |
| [Modelo de dados](especificacao/modelo-de-dados.md) | Coleções, tabelas, campos, ciclo de vida, retenção |
| [Glossário](especificacao/glossario.md) | Termos do projeto |
| [Contratos (OpenAPI e AsyncAPI)](contratos/) | API REST e mensagens MQTT, conferidos contra o código no CI |
| [Hardware](hardware/README.md) | Lista de materiais, pinagem, [esquema elétrico](hardware/esquema-eletrico.svg) gerado e conferido contra o firmware, alimentação, testes de bancada |
| [Energia e bateria de reserva](hardware/energia-e-reserva.md) | Projeto da alimentação no jardim: troca automática para a bateria, trava da válvula por fiação, contas de corrente e tensão, [diagrama](hardware/energia-reserva.svg) gerado, testes de bancada e modos de falha |
| [Política de versões](versionamento.md) | Versão no ar de cada componente, tags, releases, SemVer adaptado |
| [Estratégia de testes](testing.md) | O que cada suíte cobre e como rodar (inglês) |

## Guias: resolver uma situação

| Documento | Para quem |
|---|---|
| [Solução de problemas](solucao-de-problemas.md) | Quem usa o site: parte do sintoma que a pessoa vê |
| [Runbooks de operação](operacao/README.md) | Quem opera: alarme recebido, estação offline, OTA que voltou, sensor, cartão SD, previsão do tempo fora, 429, troca de certificado, desfazer deploy, reprocessar mensagens, chave do OTA, troca da placa no campo, conta invadida, restaurar do zero, estouro do orçamento, estação violada, resumos da telemetria (17 runbooks) |

## Convenções
- **Idioma:**
  - **português** para a especificação, a operação, a segurança e a arquitetura;
  - **inglês** para o README em inglês, os ADRs, a política de segurança e alguns resumos.

  Cada documento existe em uma língua só, para não haver duas versões que se contradizem.
- **Docs as code:** a documentação muda no mesmo Pull Request que o código. Os links e os contratos são
  conferidos no CI, assim como a sintaxe dos diagramas, a pinagem do esquema elétrico e as notas de cada release ([ADR 0008](adr/0008-docs-as-code-with-verified-contracts.md)).
- **Diagramas:** em Mermaid, que o GitHub desenha na página.
- **Horários:** sempre em UTC.
