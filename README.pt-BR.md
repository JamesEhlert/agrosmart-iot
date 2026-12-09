# AgroSmart V5 — Irrigação de Precisão com IoT

[![Web app](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/web.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/web.yml)
[![Firmware](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firmware.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firmware.yml)
[![Cloud functions](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/lambdas.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/lambdas.yml)
[![Firestore rules](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firestore-rules.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firestore-rules.yml)
[![Secret scan](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/security.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/security.yml)
[![Docs](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/docs.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/docs.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/JamesEhlert/agrosmart-iot/badge)](https://scorecard.dev/viewer/?uri=github.com/JamesEhlert/agrosmart-iot)

**Sistema de irrigação inteligente de ponta a ponta**: estação ESP32 em campo, back-end serverless na AWS IoT, Firebase e painel web em React, construído com foco em segurança e testado do microcontrolador ao navegador.

**Página do projeto:** https://agrosmart-v5.web.app/sobre · 🇺🇸 [Read in English](README.md)

> Projeto acadêmico e de portfólio (nasceu no meu TCC de Análise e Desenvolvimento de Sistemas). Sem relação com a empresa Agrosmart.

## Para quem vai avaliar: 3 minutos
1. **Veja funcionando:** abra a [página do projeto](https://agrosmart-v5.web.app/sobre). Um passe de convidado permite operar a estação real (temporário e revogável).
2. **Rode os testes você mesmo:** cada parte do sistema tem uma suíte de testes de um comando só — veja [Rodar na sua máquina](#rodar-na-sua-máquina). Os selos acima rodam os mesmos comandos a cada versão.
3. **Entenda as decisões:** [arquitetura completa (arc42, com diagramas C4)](docs/arquitetura/README.md) ([resumo em inglês](docs/architecture.md)), [modelo de segurança](docs/security.md) ([modelo de ameaças](docs/seguranca/modelo-de-ameacas.md) completo e [inventário LGPD](docs/seguranca/privacidade-lgpd.md)), [estratégia de testes](docs/testing.md) e os [registros de decisão](docs/adr/) (em inglês). Tudo está no [mapa da documentação](docs/README.md).
4. **Veja as regras e os contratos:** a [especificação do sistema](docs/especificacao/) — regras de negócio, papéis e permissões, modelo de dados e glossário, cada regra ligada ao código e ao teste que a prova — e os [contratos da API](docs/contratos/) (OpenAPI + AsyncAPI), conferidos contra o código no CI.
5. **Veja como é montado e operado:** [hardware](docs/hardware/README.md) (peças, pinagem, ligações, testes de bancada), [solução de problemas](docs/solucao-de-problemas.md), [modos de falha (FMEA) e runbooks](docs/operacao/README.md), [política de versões](docs/versionamento.md) e [como o projeto é desenvolvido](CONTRIBUTING.md).

## O que faz
- Mede temperatura e umidade do ar (AHT20), **pressão atmosférica** (BMP280), umidade do solo, luz, UV e chuva em tempo real.
- Mostra a **tendência da pressão em 3 horas** e avisa **"chuva provável"** quando a queda medida na estação concorda com a previsão por hora.
- Liga e desliga a válvula pelo site, por agendas semanais ou pelos botões físicos da estação.
- Pula a rega agendada quando há chuva prevista (Open-Meteo) ou o sensor de chuva está molhado.
- Registra tudo: cada comando é confirmado pela própria estação (ACK) e auditado.
- Recrutadores podem operar a estação real com um passe de convidado temporário e revogável.

## Destaques de engenharia
- **Comandos idempotentes:** cada comando tem um `command_id` único; repetir o mesmo número nunca abre a válvula duas vezes.
- **Resiliência:** as leituras ficam numa fila no cartão microSD durante quedas de rede e são reenviadas em ordem. Uma queda de 12 horas foi auditada pelo número de sequência: **1.528 de 1.528 leituras entregues, nenhuma perdida ou repetida**.
- **Segurança física:** tempo máximo de válvula aberta e estado desligado seguro em reinício, queda de energia ou de conexão.
- **OTA assinado** (ECDSA P-256), conferido antes de baixar e antes de gravar, com volta automática; o download acontece logo depois de um reinício limpo, para o TLS ter memória contínua suficiente numa placa sem PSRAM.
- **Controle de acesso no servidor** em todas as rotas, limites por usuário e por estação, 51 testes das regras do Firestore no emulador, passe de convidado com validade e revogação.
- **Saúde dos sensores:** detecta umidade parada enquanto a temperatura varia e os dois termômetros independentes (AHT20 e BMP280) discordando.
- **Site:** React + TypeScript, páginas sob demanda com orçamento de peso, tema escuro, acessibilidade, atalhos, versão para celular e cerca de 450 testes automáticos.

## Rodar na sua máquina
Todos os comandos rodam a partir da raiz do repositório. Não precisa de conta na nuvem, de placa nem de segredo.

| Parte | Precisa de | Comando | O que confere |
|---|---|---|---|
| Site | Node.js 22 | `cd apps/web && npm ci && npm test && npm run build` | Testes, tipos, build de produção e orçamento de peso |
| Lógica do firmware | g++ (C++17), Python 3, git | veja abaixo | 7 suítes no PC (com Arduino, FreeRTOS, I²C e SD falsos), protótipos, flags e linker |
| Build do firmware | [PlatformIO Core](https://platformio.org/install/cli) | `cd firmware/station && cp include/secrets.example.h include/secrets.h && pio run` | Imagem completa do ESP32 com segredos de exemplo |
| Funções na nuvem | Python 3.11+, Node.js 20+ | `python -m unittest discover -s cloud/aws/tests -p "test_*.py"` + `pip install -r cloud/aws/tests/requirements-dev.txt && python -m pytest cloud/aws/tests/caracterizacao` | Lambdas com Firestore, IoT e DynamoDB falsos |
| Regras do Firestore | Node.js 22, Java 21 | `bash cloud/firebase/rules-tests/run_testes.sh` | 51 testes no emulador local (projeto de demonstração) |

Testes da lógica do firmware (só precisam dos cabeçalhos do ArduinoJson, na mesma versão do firmware):
```bash
git clone --depth 1 --branch v6.21.5 https://github.com/bblanchon/ArduinoJson.git /tmp/ArduinoJson
ARDUINOJSON_SRC=/tmp/ArduinoJson/src bash firmware/station/test_host/rodar_todos.sh
```
No Windows, rode os comandos `bash` no WSL ou no Git Bash (o PlatformIO e o site funcionam direto no Windows).

A arquitetura, os resultados medidos, a estrutura do repositório e as lições aprendidas estão no [README em inglês](README.md).

## Como usei IA
Assistentes de IA geraram boa parte do código. Eu defini requisitos e arquitetura, revisei cada mudança, testei no hardware e na nuvem reais, auditei a segurança e tomei as decisões. Este repositório é publicado por um exportador automático que barra segredos e dados pessoais antes de qualquer arquivo sair do meu repositório privado.

## Autor
**James Rafael Ehlert Reinard** — [LinkedIn](https://www.linkedin.com/in/james-ehlert-reinard/) · [GitHub](https://github.com/JamesEhlert)

Copyright © 2026 James Rafael Ehlert Reinard. Todos os direitos reservados. Veja [LICENSE](LICENSE).
