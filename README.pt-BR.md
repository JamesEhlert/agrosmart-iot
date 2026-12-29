# AgroSmart V5 — Irrigação de Precisão com IoT

[![Web app](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/web.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/web.yml)
[![Firmware](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firmware.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firmware.yml)
[![Cloud functions](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/lambdas.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/lambdas.yml)
[![Firestore rules](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firestore-rules.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firestore-rules.yml)
[![Secret scan](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/security.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/security.yml)
[![Docs](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/docs.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/docs.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/JamesEhlert/agrosmart-iot/badge)](https://scorecard.dev/viewer/?uri=github.com/JamesEhlert/agrosmart-iot)
[![Última release](https://img.shields.io/github/v/release/JamesEhlert/agrosmart-iot?display_name=tag&label=release)](https://github.com/JamesEhlert/agrosmart-iot/releases)

**Sistema de irrigação inteligente de ponta a ponta**: estação ESP32 em campo, back-end serverless na AWS IoT, Firebase e painel web em React, construído com foco em segurança e testado do microcontrolador ao navegador.

**Página do projeto:** https://agrosmart-v5.web.app/sobre · 🇺🇸 [Read in English](README.md)

> Projeto acadêmico e de portfólio (nasceu no meu TCC de Análise e Desenvolvimento de Sistemas). Sem relação com a empresa Agrosmart.

## Em 60 segundos
Um sistema de irrigação **funcionando**, não uma maquete: estação ESP32 com sensores reais comandando um relé de
verdade (um LED faz o papel da válvula solenoide de 220 V até a instalação definitiva no jardim), AWS IoT com
funções serverless, Firebase e painel em React. Você pode operar a estação real com um passe de convidado temporário. Foi construído como software de produção: cada afirmação abaixo aponta para um
teste, uma medição ou uma decisão registrada.

![Animação: o caminho de um comando, do clique até a válvula e de volta como confirmação](docs/images/command-flow.pt.gif)

| O que está provado | Resultado | Prova |
|---|---|---|
| Nenhuma leitura perdida em 12,3 h sem internet (ensaio de bancada) | **1.528 de 1.528** leituras entregues depois da volta, 0 repetidas, conferidas pelo número de sequência | [Estudo de caso 2](docs/estudos-de-caso.md#2-40-horas-sem-internet-e-as-duas-leituras-que-faltaram) |
| Comando repetido executa uma vez só (testado no servidor, na estação e na bancada) | confirmações repetidas reconhecidas, 0 aberturas a mais | [ADR 0002](docs/adr/0002-idempotent-commands-with-durable-ack.md) |
| Clique → válvula → confirmação da estação | ≈ **1,2 s** (bancada, 08/12/2026; percentis do uso real planejados) | [Cenário de qualidade Q-05](docs/arquitetura/README.md) |
| Atualização de firmware adulterada é recusada | assinada (ECDSA P-256); no teste de segurança, **3 de 3** imagens adulteradas recusadas; volta automática | [ADR 0004](docs/adr/0004-signed-ota-without-secure-boot.md) |
| Função de 4.100 linhas dividida em produção com segurança | 0 testes de comportamento alterados, 0 erros depois de cada deploy | [Estudo de caso 4](docs/estudos-de-caso.md#4-dividir-4100-linhas-em-produção-provando-que-nada-mudou) |
| Alguém fica sabendo quando a estação some | e-mail cerca de 25 min depois da última leitura (medido em 11/12/2026), e outro quando ela volta | [Modos de falha, FM-09](docs/operacao/modos-de-falha.md) |

**Escolha o seu caminho**
- **1 minuto:** o [pôster de 1 página](docs/poster/poster.pt.pdf), as telas abaixo ([todas as telas](docs/telas.md), no computador e no celular), ou a [página do projeto](https://agrosmart-v5.web.app/sobre): mapa interativo da arquitetura e
  um simulador "E se…?" das falhas, sem login.
- **10 minutos:** os nove [estudos de caso](docs/estudos-de-caso.md) (problema → decisão → resultado medido
  → prova) e os [diagramas da arquitetura](docs/arquitetura/README.md).
- **30 minutos:** [rode os testes você mesmo](#rodar-na-sua-máquina) e leia o
  [modelo de ameaças](docs/seguranca/modelo-de-ameacas.md) e a [análise de falhas](docs/operacao/modos-de-falha.md).
- **Cada versão:** [Releases](https://github.com/JamesEhlert/agrosmart-iot/releases), com notas, o arquivo-fonte
  e a proveniência assinada.

## Telas
Geradas a partir do código do site por um navegador automático com **dados fictícios** (estação, local e titular de
exemplo; nenhum acesso à produção), então sempre batem com a versão atual. **Todas as telas**, no computador e no
celular, estão na [galeria de telas](docs/telas.md).

| Painel (computador) | Auditoria de um comando (computador) |
|---|---|
| ![Painel em tempo real com sensores, clima, controle da irrigação, água e saúde da estação](docs/images/telas/computador/10-monitor.png) | ![Auditoria de um comando de irrigação: linha do tempo do pedido até a confirmação da estação, com os litros estimados](docs/images/telas/computador/41-auditoria.png) |

| Painel no celular | Rega confirmada pela estação (celular) |
|---|---|
| <img src="docs/images/telas/celular/10-monitor.png" alt="Painel no celular com sensores em duas colunas e navegação inferior" width="300"> | <img src="docs/images/telas/celular/12-monitor-regando.png" alt="Card da irrigação no celular com a confirmação da estação e o botão de parar" width="300"> |

## Para quem vai avaliar: onde olhar
1. **Rode os testes você mesmo:** cada parte do sistema tem uma suíte de testes de um comando só — veja [Rodar na sua máquina](#rodar-na-sua-máquina). Os selos acima rodam os mesmos comandos a cada versão.
2. **Entenda as decisões:** [estudos de caso](docs/estudos-de-caso.md), [arquitetura completa (arc42, com diagramas C4)](docs/arquitetura/README.md) ([resumo em inglês](docs/architecture.md)), [modelo de segurança](docs/security.md) ([modelo de ameaças](docs/seguranca/modelo-de-ameacas.md) completo e [inventário LGPD](docs/seguranca/privacidade-lgpd.md)), [estratégia de testes](docs/testing.md) e os [registros de decisão](docs/adr/) (em inglês). Tudo está no [mapa da documentação](docs/README.md).
3. **Veja as regras e os contratos:** a [especificação do sistema](docs/especificacao/) — regras de negócio, papéis e permissões, modelo de dados e glossário, cada regra ligada ao código e ao teste que a prova — e os [contratos da API](docs/contratos/) (OpenAPI + AsyncAPI), conferidos contra o código no CI.
4. **Veja como é montado e operado:** [hardware](docs/hardware/README.md) (peças, pinagem, [esquema elétrico](docs/hardware/esquema-eletrico.svg) conferido contra o firmware, testes de bancada), [solução de problemas](docs/solucao-de-problemas.md), [modos de falha (FMEA) e runbooks](docs/operacao/README.md), [política de versões](docs/versionamento.md) e [como o projeto é desenvolvido](CONTRIBUTING.md).

## O que faz
- Mede temperatura e umidade do ar (AHT20), **pressão atmosférica** (BMP280), umidade do solo, luz, UV e chuva em tempo real.
- Mostra a **tendência da pressão em 3 horas** e avisa **"chuva provável"** quando a queda medida na estação concorda com a previsão por hora.
- Liga e desliga a válvula pelo site, por agendas semanais ou pelos botões físicos da estação.
- Pula a rega agendada quando há chuva prevista (Open-Meteo) ou o sensor de chuva está molhado.
- Registra tudo: cada comando é confirmado pela própria estação (ACK) e auditado.
- Estima a água gasta em cada rega (vazão calibrada × tempo de válvula aberta medido pela estação) e mostra por rega e por dia.
- Mostra gráficos de qualquer período, das últimas 6 horas a um ano inteiro, a partir de resumos de 15 minutos calculados na nuvem.
- Recrutadores podem operar a estação real com um passe de convidado temporário e revogável.

## Tecnologias
| Camada | Tecnologias |
|---|---|
| Estação | ESP32 (C++17, núcleo Arduino, tarefas FreeRTOS), PlatformIO, MQTT com TLS mútuo, fila no microSD, NVS, OTA assinado (ECDSA P-256), supervisor externo ESP32-C3 |
| Nuvem (AWS, `us-east-2`) | IoT Core (regras, política por estação), Lambda (Python, autorizador em Node.js), API Gateway, DynamoDB (+ Streams), S3, alarmes do CloudWatch, e-mail pelo SNS |
| Firebase | Authentication (Google e token próprio para o convidado), Firestore com regras de segurança, Hosting |
| Site | React 18, TypeScript, Vite, TanStack Query, Zod, ECharts, Tailwind CSS |
| Qualidade | Vitest, Playwright (ponta a ponta e [prints gerados](docs/telas.md)), unittest/pytest com dublês e testes de caracterização, emulador do Firestore, testes do firmware no PC (g++) com AddressSanitizer/UBSan e injeção de falhas, contratos OpenAPI/AsyncAPI conferidos no CI |
| Entrega e segurança | GitHub Actions (ações fixadas por SHA), gitleaks, OpenSSF Scorecard, SBOM, proveniência assinada, Dependabot, imagem Docker de testes, exportador do público por lista de permissões |

## Destaques de engenharia
- **Comandos idempotentes:** cada comando tem um `command_id` único, conferido no servidor e na estação, e um LIGAR vence em 45 s; repetir o pedido não abre a válvula duas vezes.
- **Resiliência:** as leituras ficam numa fila no cartão microSD durante quedas de rede e são reenviadas em ordem. Uma queda real de 40,7 horas, com dois cortes de energia, foi auditada pelo número de sequência: **as 4.862 leituras gravadas chegaram, nenhuma repetida**. A mesma conferência achou 2 leituras que um reinício programado descartou antes de gravar ([caso 2](docs/estudos-de-caso.md)).
- **Segurança física:** tempo máximo de válvula aberta e estado desligado seguro em reinício, queda de energia ou de conexão.
- **OTA assinado** (ECDSA P-256), conferido antes de baixar e antes de gravar, com volta automática; o download acontece logo depois de um reinício limpo, para o TLS ter memória contínua suficiente numa placa sem PSRAM.
- **Controle de acesso no servidor** em todas as rotas, limites por usuário e por estação, 67 testes das regras do Firestore no emulador, passe de convidado com validade e revogação.
- **Saúde dos sensores:** detecta umidade parada enquanto a temperatura varia e os dois termômetros independentes (AHT20 e BMP280) discordando.
- **Dados em série temporal:** a leitura bruta nunca é apagada; uma função acionada pelo *stream* do banco mantém resumos de 15 minutos (quantidade, média, mínima e máxima) que podem ser recalculados quantas vezes for preciso. O gráfico de 1 ano lê cerca de 365 itens em vez de cerca de 1 milhão e ainda mostra os picos reais ([ADR 0017](docs/adr/0017-fifteen-minute-rollups-for-long-charts.md)).
- **Site:** React + TypeScript, páginas sob demanda com orçamento de peso, tema escuro, acessibilidade, atalhos, versão para celular, 1039 testes automáticos (site 5.90.0) e testes de ponta a ponta num navegador de verdade, com guardas de 320 px e de acessibilidade (axe).

## Rodar na sua máquina
Todos os comandos rodam a partir da raiz do repositório. Não precisa de conta na nuvem, de placa nem de segredo.

**Tudo com um comando (Docker):** a imagem de testes tem as mesmas versões do CI (Node.js 22, Python 3.11,
Java 21, g++, PlatformIO com a toolchain do ESP32) e roda todas as suítes abaixo, menos a do navegador.
Com [dev containers](https://containers.dev/), "Reopen in Container" abre o mesmo ambiente no editor.
```bash
docker compose run --rm testes          # tudo (a 1ª vez baixa as ferramentas: alguns minutos)
docker compose run --rm testes rapido   # tudo menos compilar o firmware e os sanitizadores
```
No fim aparece uma tabela-resumo, e o código de saída só é 0 se todas as suítes passarem. Sem Docker, rode
cada parte separadamente:

| Parte | Precisa de | Comando | O que confere |
|---|---|---|---|
| Site | Node.js 22 | `cd apps/web && npm ci && npm test && npm run build` | Testes, tipos, build de produção e orçamento de peso |
| Site, ponta a ponta | Node.js 22 | `cd apps/web && npx playwright install chromium && npm run test:e2e` | A demo do convidado num navegador de verdade (computador e celular), com Firebase e API de mentira; sem estação nem nuvem ([detalhes, em inglês](docs/testing.md#end-to-end-tests-of-the-guest-demo-playwright)) |
| Lógica do firmware | g++ (C++17), Python 3, git | veja abaixo | Mais de 20 programas de teste no PC (com Arduino, FreeRTOS, I²C e SD falsos): válvula, comandos, ACK durável, fila do cartão com queda de energia, supervisor de saúde, assinatura do OTA; mais protótipos, flags e linker |
| Build do firmware | [PlatformIO Core](https://platformio.org/install/cli) | `cd firmware/station && cp include/secrets.example.h include/secrets.h && pio run` | Imagem completa do ESP32 com segredos de exemplo |
| Funções na nuvem | Python 3.11+, Node.js 20+ | `python -m unittest discover -s cloud/aws/tests -p "test_*.py"` + `pip install --require-hashes -r cloud/aws/tests/requirements-dev.txt && python -m pytest cloud/aws/tests/caracterizacao` | Lambdas com Firestore, IoT e DynamoDB falsos |
| Regras do Firestore | Node.js 22, Java 21 | `bash cloud/firebase/rules-tests/run_testes.sh` | 67 testes no emulador local (projeto de demonstração) |

Testes da lógica do firmware (só precisam dos cabeçalhos do ArduinoJson, na mesma versão do firmware):
```bash
git clone --depth 1 --branch v6.21.5 https://github.com/bblanchon/ArduinoJson.git /tmp/ArduinoJson
ARDUINOJSON_SRC=/tmp/ArduinoJson/src bash firmware/station/test_host/rodar_todos.sh
```
No Windows, rode os comandos `bash` no WSL ou no Git Bash (o PlatformIO e o site funcionam direto no Windows).

O diagrama da arquitetura, todos os resultados medidos, a estrutura do repositório e a tabela de lições aprendidas estão no [README em inglês](README.md); a versão completa e em português de cada assunto está no [mapa da documentação](docs/README.md).

## Próximos passos
- **Feito em dezembro:** resumos de 15 minutos no ar (gráficos de mês e ano leves, [ADR 0017](docs/adr/0017-fifteen-minute-rollups-for-long-charts.md)), água gasta por rega no painel (estimada pela vazão calibrada) e prints de todas as telas gerados a partir do código ([galeria](docs/telas.md)).
- **Agora:** instalação no jardim, depois a bateria de reserva (com modo economia) e o supervisor externo ESP32-C3.
- **Próximo:** mais alertas por e-mail (o de estação fora do ar já funciona) e um sensor de vazão de verdade, para medir os litros em vez de estimar.
- **Futuro (V6):** mais autonomia local e uma plataforma de dados de verdade: arquivos bronze imutáveis, camada prata validada, camada ouro dimensional, painéis de BI e ciência de dados (anomalia, previsão da umidade do solo, recomendação de rega que só sugere). O plano em fases, com o que cada fase precisa provar, está em [plataforma de dados: hoje e plano da V6](docs/arquitetura/plataforma-de-dados.md).

## Como usei IA
Assistentes de IA geraram boa parte do código. Eu defini requisitos e arquitetura, revisei cada mudança, testei no hardware e na nuvem reais, auditei a segurança e tomei as decisões. Este repositório é publicado por um exportador automático que barra segredos e dados pessoais antes de qualquer arquivo sair do meu repositório privado.

## Autor
**James Rafael Ehlert Reinard** — [LinkedIn](https://www.linkedin.com/in/james-ehlert-reinard/) · [GitHub](https://github.com/JamesEhlert)

Copyright © 2026 James Rafael Ehlert Reinard. Todos os direitos reservados. Veja [LICENSE](LICENSE).
