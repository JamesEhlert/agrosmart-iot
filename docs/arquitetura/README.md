# Arquitetura do AgroSmart V5 (arc42)

**Versão:** 1.0 · **Data:** 2026-12-09 · **Revisões:** 15/12/2026 e 25/12/2026 (função de resumos na tabela de
contêineres, OTA com experiência de 24 h, validade do LIGAR, contagens de testes, decisões e dívida técnica conferidas
de novo). A estrutura (seções 3 a 8) vale para as versões atuais; os números de versão ficam num lugar só, a
[política de versões](../versionamento.md), e o histórico no [CHANGELOG](../../CHANGELOG.md).

Este documento segue o modelo **arc42**: 12 seções que respondem, em ordem, o que o sistema precisa
alcançar, com quais limites, como está dividido, como as partes conversam e o que ainda é risco. Os
diagramas seguem a ideia do **C4**: o mesmo sistema visto de longe (contexto), por dentro (contêineres)
e, onde vale a pena, por dentro de um contêiner (componentes). Estão em Mermaid, que o GitHub desenha na
própria página.

Este é o documento de arquitetura em português e o mais completo. O [resumo em inglês](../architecture.md)
traz os três fluxos principais para quem lê em inglês.

## Sumário
1. [Introdução e metas](#1-introdução-e-metas)
2. [Restrições](#2-restrições)
3. [Contexto e escopo (C4 nível 1)](#3-contexto-e-escopo-c4-nível-1)
4. [Estratégia de solução](#4-estratégia-de-solução)
5. [Visão de blocos (C4 níveis 2 e 3)](#5-visão-de-blocos-c4-níveis-2-e-3)
6. [Visão de execução](#6-visão-de-execução)
7. [Visão de implantação](#7-visão-de-implantação)
8. [Conceitos transversais](#8-conceitos-transversais)
9. [Decisões de arquitetura](#9-decisões-de-arquitetura)
10. [Requisitos de qualidade](#10-requisitos-de-qualidade)
11. [Riscos e dívida técnica](#11-riscos-e-dívida-técnica)
12. [Glossário](#12-glossário)

---

## 1. Introdução e metas

O AgroSmart controla a irrigação de um canteiro a partir de uma estação ESP32 no campo, com um painel web
para o dono da estação (**titular**) e um acesso temporário e limitado para visitantes (**convidado**).
A especificação completa do comportamento está nas [regras de negócio](../especificacao/regras-de-negocio.md).

**O que o sistema faz:**
- mede ar, solo, luz, UV e chuva, e guarda o histórico;
- liga e desliga a válvula por comando remoto, por botão físico ou por agendas semanais;
- pula agendas quando o solo já está úmido, quando chove ou quando a previsão indica chuva;
- atualiza o próprio firmware pela internet, com assinatura;
- registra tudo o que aconteceu, com quem pediu e o que a estação confirmou.

**Metas de qualidade, em ordem de prioridade** (detalhadas como cenários na [seção 10](#10-requisitos-de-qualidade)):

| # | Meta | Por quê |
|---|---|---|
| 1 | **Segurança física** | A estação controla água de verdade. Nenhuma falha de rede, nuvem ou software pode deixar a válvula aberta sem limite. |
| 2 | **Segurança da informação** | O site é público e recebe visitantes. Um convidado não pode ir além do que o passe dá, e ninguém pode controlar a estação de outra pessoa. |
| 3 | **Confiabilidade dos dados** | Uma queda de internet não pode apagar leituras nem duplicar comandos. |
| 4 | **Rastreabilidade** | Cada ação tem identificadores que permitem seguir o caso de ponta a ponta. |
| 5 | **Custo zero** | Tudo no nível gratuito de AWS e Google; um abuso não pode virar fatura. |

**Partes interessadas:**

| Quem | O que espera da arquitetura |
|---|---|
| Titular (autor, operador) | Controle confiável, histórico claro, procedimentos seguros para mudar produção |
| Convidado (recrutador, avaliador) | Experimentar o sistema real sem ver dados pessoais e sem poder causar dano |
| Quem avalia o código | Entender rápido o desenho, as decisões e as provas de que funciona |

## 2. Restrições

| Restrição | Tipo | Consequência no desenho |
|---|---|---|
| **Nível gratuito** de AWS e Firebase; orçamento mensal de US$ 1 com aviso | Custo | Sem WAF, GuardDuty, NAT ou banco gerenciado pago; limites por rota e por pessoa no lugar ([P-03](../seguranca/modelo-de-ameacas.md#6-riscos-aceitos-e-pendências)) |
| **Um autor**, com ajuda de assistentes de IA | Organização | Tudo entra por Pull Request revisado; scripts de produção com DIAGNOSTICO, CONFIRMO e desfazer ([ADR 0007](../adr/0007-pull-requests-and-three-restore-layers.md)) |
| **ESP32 sem PSRAM**, ~320 KB de RAM | Hardware | Fila em cartão SD, memória vigiada, OTA com reinício limpo antes do download |
| **Sem Secure Boot** nem criptografia da flash | Hardware / custo | Assinatura do OTA verificada em software; acesso físico fica fora do modelo ([ADR 0004](../adr/0004-signed-ota-without-secure-boot.md)) |
| **Um só ambiente de produção** (sem *staging*) | Custo / porte | Ensaios em AWS simulada, testes de caracterização, deploy com versão imutável e volta automática |
| **V5 ativa** (decisão de 10/12/2026, revendo o congelamento de 27/11): continua evoluindo até e depois da instalação no jardim; a V6 (arquitetura nova) só começa depois | Escopo | Cada mudança entra em versão pequena, com teste e caminho de volta; ideias que pedem arquitetura nova ficam registradas para a V6 |
| **LGPD** | Legal | Mínimo de dados pessoais, IP só como pseudônimo, retenção de 30 dias nos logs ([privacidade](../seguranca/privacidade-lgpd.md)) |
| Identificadores técnicos **não são renomeados** (`agrosmart-v5`, `AgroSmart_V5_*`, tópicos MQTT) | Operação | O nome do projeto aparece em recursos de nuvem e não muda entre versões |

## 3. Contexto e escopo (C4 nível 1)

```mermaid
flowchart TB
  T(["Titular<br/>(dono da estação)"])
  C(["Convidado<br/>(passe temporário)"])
  A(["Anônimo da internet"])
  subgraph SIS["AgroSmart V5"]
    direction LR
    WEB["Painel web"]
    NUVEM["Serviços em nuvem<br/>(AWS + Firebase)"]
    EST["Estação de campo<br/>(ESP32 + válvula + sensores)"]
  end
  OM["Open-Meteo<br/>(previsão do tempo)"]
  GH["GitHub<br/>(código, CI, repositório público)"]
  G["Google<br/>(login da conta)"]

  T -- "controla, agenda, atualiza firmware" --> WEB
  C -- "resgata o passe, vê e liga com limites" --> WEB
  A -- "abre o site, tenta resgatar passe" --> WEB
  WEB <--> NUVEM
  NUVEM <-- "MQTT com TLS mútuo" --> EST
  NUVEM -- "previsão para as agendas" --> OM
  T -- "entra com" --> G
  GH -. "publica o site e o código" .-> SIS
```

**Fora do escopo:** mais de uma estação por titular em produção (o modelo de dados já aceita várias),
aplicativo de celular (o Flutter está pausado), irrigação por setores, medição de vazão.

**Interfaces externas e contratos:**

| Interface | Protocolo | Contrato |
|---|---|---|
| Site ↔ API | HTTPS + token do Firebase | [OpenAPI](../contratos/openapi.yaml), conferido contra o código no CI |
| Nuvem ↔ estação | MQTT 3.1.1 sobre TLS mútuo | [AsyncAPI](../contratos/asyncapi.yaml), conferido contra o código no CI |
| Site ↔ Firestore | SDK do Firebase + regras | [Papéis e permissões](../especificacao/papeis-e-permissoes.md), 67 testes no emulador (R01–R67) |
| Agendador → Open-Meteo | HTTPS, sem chave | Só leitura da previsão; falha não bloqueia a agenda (RN-032) |

## 4. Estratégia de solução

| Problema | Decisão | Onde |
|---|---|---|
| Duas naturezas de tráfego: aparelho e pessoas | **AWS para a estação** (IoT Core, Lambdas, DynamoDB) e **Firebase para pessoas** (login, estado em tempo real, histórico, site) | [ADR 0003](../adr/0003-aws-for-devices-firebase-for-people.md) |
| A segurança física não pode depender da internet | **A estação decide sozinha o estado seguro**: começa fechada, fecha sem nuvem, tem teto de tempo e guarda independente | [ADR 0010](../adr/0010-local-fail-safe-valve.md) |
| Rede repete mensagens; cliques se repetem | **Comandos idempotentes** (`command_id`) e **confirmação durável** com recibo | [ADR 0002](../adr/0002-idempotent-commands-with-durable-ack.md) |
| Identidade do aparelho | **Um certificado X.509 por estação**, política limitada aos próprios tópicos | [ADR 0001](../adr/0001-mqtt-mutual-tls-per-station.md) |
| Firmware remoto sem Secure Boot | **Imagem assinada (ECDSA P-256)**, conferida no servidor e na estação, com volta automática | [ADR 0004](../adr/0004-signed-ota-without-secure-boot.md) |
| Leituras durante quedas de internet | **Fila no cartão SD** (grava antes de enviar), sequência sem buracos | [Seção 6.2](#62-telemetria-que-sobrevive-a-uma-queda-de-internet) |
| Código público sem vazar segredos | **Repositório público gerado** por um exportador com lista permitida e varredura | [ADR 0005](../adr/0005-public-repo-generated-by-exporter.md) |
| Documentação que envelhece | **Documentação como código**, com contratos e links conferidos no CI | [ADR 0008](../adr/0008-docs-as-code-with-verified-contracts.md) |
| Um arquivo de 4.100 linhas controlando um equipamento | **Raiz de composição**: módulos sem estado recebem configuração por parâmetro | [ADR 0009](../adr/0009-composition-root-for-the-command-function.md) |

## 5. Visão de blocos (C4 níveis 2 e 3)

### 5.1 Contêineres (C4 nível 2)

```mermaid
flowchart LR
  U(["Titular / convidado"])
  subgraph FB["Google Firebase (agrosmart-v5)"]
    HOST["Hosting<br/>site React + TypeScript"]
    AUTH["Firebase Auth<br/>Google e token personalizado"]
    FS[("Firestore<br/>estação, comandos, histórico,<br/>agendas, presença, passes")]
  end
  subgraph AWS["AWS (us-east-2)"]
    GW["API Gateway REST<br/>/command · /telemetry · /demo/*"]
    AZ["Autorizador<br/>Node.js"]
    CMD["SendCommand<br/>Python 3.11"]
    TEL["GetTelemetry"]
    SCH["Scheduler_Logic<br/>a cada minuto"]
    ACK["AckToFirestore"]
    PRE["PresenceToFirestore"]
    IOT["IoT Core<br/>broker MQTT + regras"]
    ROL["TelemetryRollup<br/>resumos de 15 min"]
    DDB[("DynamoDB<br/>leituras · resumos · limites")]
    S3[("S3<br/>firmware assinado")]
    SSM[("Parameter Store<br/>credenciais e chaves")]
  end
  E["Estação ESP32"]
  OM["Open-Meteo"]

  U --> HOST
  U --> AUTH
  U -- "leitura em tempo real (regras)" --> FS
  U -- "HTTPS + token" --> GW
  GW --> AZ
  GW --> CMD
  GW --> TEL
  CMD --> FS
  CMD -- "publica comando" --> IOT
  CMD -- "link de 15 min" --> S3
  TEL --> DDB
  TEL --> FS
  SCH --> FS
  SCH -- "publica comando" --> IOT
  SCH --> OM
  IOT -- "leituras" --> DDB
  DDB -- "stream: chaves gravadas" --> ROL
  ROL -- "resumo do dia" --> DDB
  IOT -- "confirmações" --> ACK
  IOT -- "presença" --> PRE
  ACK --> FS
  ACK -- "recibo" --> IOT
  PRE --> FS
  IOT <-- "MQTT TLS mútuo" --> E
  E -- "baixa firmware" --> S3
  CMD & TEL & SCH & ACK & PRE -. "lê no início" .-> SSM
```

| Contêiner | Responsabilidade | Código |
|---|---|---|
| Site | Painel do titular, entrada do convidado, gráficos, agendas, OTA | [`apps/web/`](../../apps/web/) |
| Regras do Firestore | Quem lê e escreve o quê, conferido no servidor do Google | [`firestore.rules`](../../cloud/firebase/firestore.rules) |
| Autorizador | Confere o token do Firebase antes de qualquer função ([ADR 0006](../adr/0006-api-authorizer-cache-300s.md)) | [`AgroSmart_Firebase_Authorizer`](../../cloud/aws/lambdas/AgroSmart_Firebase_Authorizer/) |
| SendCommand | Posse da estação, limites, passes do convidado, reserva atômica do comando, OTA | [`AgroSmart_V5_SendCommand`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/) |
| GetTelemetry | Leituras com posse conferida e limite por pessoa: as últimas direto da tabela bruta; períodos longos pelos resumos de 15 min, com no máximo 400 pontos por gráfico (RN-056, RN-083) | [`AgroSmart_V5_GetTelemetry`](../../cloud/aws/lambdas/AgroSmart_V5_GetTelemetry/) |
| Scheduler_Logic | Agendas, previsão, umidade-meta, comandos sem confirmação | [`AgroSmart_Scheduler_Logic`](../../cloud/aws/lambdas/AgroSmart_Scheduler_Logic/) |
| AckToFirestore | Aplica a confirmação da estação e devolve o recibo | [`AgroSmart_V5_AckToFirestore`](../../cloud/aws/lambdas/AgroSmart_V5_AckToFirestore/) |
| PresenceToFirestore | Online/offline da estação | [`AgroSmart_V5_PresenceToFirestore`](../../cloud/aws/lambdas/AgroSmart_V5_PresenceToFirestore/) |
| TelemetryRollup | Lê o *stream* da tabela de leituras e refaz, a partir da leitura bruta, os resumos de 15 min de cada dia (contagem, média, mínimo e máximo); a leitura bruta nunca é apagada ([ADR 0017](../adr/0017-fifteen-minute-rollups-for-long-charts.md)) | [`AgroSmart_V5_TelemetryRollup`](../../cloud/aws/lambdas/AgroSmart_V5_TelemetryRollup/) |
| Estação | Sensores, válvula, fila no SD, OTA, botões, display | [`firmware/station/`](../../firmware/station/) |

### 5.2 Dentro da estação (C4 nível 3)

O firmware roda sobre FreeRTOS, com uma tarefa por responsabilidade e uma guarda que não depende de
nenhuma delas.

```mermaid
flowchart TB
  subgraph FW["Firmware da estação"]
    VAL["ValveRT<br/>(prioridade alta)<br/>válvula, prazos, chuva"]
    GUARD["Guarda independente<br/>(timer de hardware, 500 ms)"]
    SEN["Sensors<br/>leitura e plausibilidade"]
    NET["Net<br/>Wi-Fi, MQTT, fila, OTA"]
    DSP["Display"]
    BTN["Buttons"]
    WDT["Watchdog<br/>(120 s por tarefa)"]
  end
  SD[("Cartão SD<br/>fila + histórico")]
  NVS[("NVS<br/>ACK pendente, ajustes,<br/>histórico de boots")]
  REL["Relé → válvula"]

  NET -- "comando validado" --> VAL
  BTN --> VAL
  VAL --> REL
  GUARD -. "fecha se a ValveRT parar<br/>ou o prazo passar" .-> REL
  SEN -- "leituras" --> NET
  SEN -- "chuva" --> VAL
  NET <--> SD
  NET <--> NVS
  VAL -- "ACK" --> NET
  WDT -. "reinicia a placa" .-> FW
```

### 5.3 Dentro da SendCommand (C4 nível 3)

Detalhe completo (módulos, rotas, caminho de um LIGAR, testes e o que falta): [função de comandos](funcao-de-comandos.md).

A função mais crítica da nuvem foi dividida sem virar várias Lambdas
([ADR 0009](../adr/0009-composition-root-for-the-command-function.md)). O arquivo principal lê o
ambiente, cria os clientes e liga as peças; os módulos de `sendcommand/` não guardam estado e recebem
tudo por parâmetro.

```mermaid
flowchart LR
  H["lambda_handler<br/>(arquivo principal)"]
  subgraph RAIZ["Arquivo principal = raiz de composição"]
    CFG["configuração<br/>(ambiente)"]
    CLI["clientes<br/>AWS · Firestore · chave do IP"]
    INV["invólucros<br/>(injetam configuração)"]
    RES["reserva atômica,<br/>passes, validação"]
  end
  subgraph PKG["sendcommand/ (sem estado)"]
    LIM["limites"]
    OTA["ota"]
    COM["comandos"]
    RSP["respostas"]
    DV["demo_view"]
    BASE["ambiente · regras · requisicao"]
  end
  H --> RES
  H --> INV
  INV --> LIM & OTA & COM & RSP & DV
  CFG -. "valores" .-> INV
  CLI -. "clientes" .-> INV
  RES --> BASE
```

## 6. Visão de execução

### 6.1 Comando manual (clique → válvula → confirmação, ≈ 1,2 s)

```mermaid
sequenceDiagram
  autonumber
  actor T as Titular
  participant W as Site
  participant G as API Gateway + autorizador
  participant S as SendCommand
  participant F as Firestore
  participant I as IoT Core
  participant E as Estação
  participant A as AckToFirestore
  T->>W: Ligar por 3 min
  W->>G: POST /command {command_id, on, 180} + token
  G->>G: confere o token (cache de 300 s)
  G->>S: chama
  S->>S: limites por pessoa e por estação (RN-006, RN-007)
  S->>F: transação: posse, válvula livre, reserva do command_id
  S->>I: publica no tópico de comando da estação
  I->>E: entrega (TLS mútuo)
  E->>E: descarta repetido, confere a validade (45 s no LIGAR, RN-004), abre com teto
  E->>I: ACK started (guardado na NVS até o recibo)
  I->>A: regra
  A->>F: comando confirmado + histórico
  A->>I: recibo
  I->>E: recibo → apaga o ACK guardado
  F-->>W: tempo real: "confirmado pela estação"
```

Se a estação não confirmar em 150 s, o agendador marca o comando como "sem confirmação" (RN-009).

### 6.2 Telemetria que sobrevive a uma queda de internet

```mermaid
sequenceDiagram
  participant S as Sensors
  participant N as Net
  participant SD as Fila no SD
  participant I as IoT Core
  participant D as DynamoDB
  loop a cada leitura
    S->>N: leitura (telemetry_seq, boot_id)
    N->>SD: grava antes de enviar
    alt conectada
      N->>I: envia as mais antigas primeiro
      I->>D: grava (a regra confere estação × tópico)
      N->>SD: avança o cursor
    else sem internet
      N->>SD: mantém (até ~16 dias)
    end
  end
  Note over S,D: Bancada: 12,3 h sem internet, 1.528 de 1.528 leituras, 0 buracos, 0 repetidas
```

### 6.3 Agenda com previsão do tempo

```mermaid
sequenceDiagram
  participant EB as EventBridge (1 min)
  participant SC as Scheduler_Logic
  participant F as Firestore
  participant D as DynamoDB
  participant OM as Open-Meteo
  participant I as IoT Core
  EB->>SC: dispara
  SC->>F: agendas do minuto (fuso da estação, RN-021)
  SC->>D: última leitura (tem que ser recente, RN-023)
  SC->>SC: cadeia de decisão RN-022 (sessão, solo, falha de sensor)
  opt controle climático ligado
    SC->>OM: previsão (1 nova tentativa, e se falhar segue: RN-032)
  end
  alt irrigar
    SC->>F: reserva o comando
    SC->>I: publica
  else pular
    SC->>F: histórico com o motivo
  end
```

### 6.4 Resgate do passe de convidado

```mermaid
sequenceDiagram
  actor C as Convidado
  participant W as Site
  participant S as SendCommand
  participant F as Firestore
  participant A as Firebase Auth
  C->>W: código AGRO-XXXX-XXXX
  W->>S: POST /demo/claim
  S->>S: limite por IP, guardado como HMAC (RN-051)
  S->>F: transação: passe válido, não usado → marca usado e cria a sessão
  S->>A: token personalizado com os dados da sessão
  S-->>W: token (mesma mensagem de erro para qualquer falha)
  W->>A: entra com o token
  Note over W,F: Cada pedido seguinte confere a sessão no servidor:<br/>revogar vale no próximo pedido (ADR 0006)
```

### 6.5 Atualização de firmware (OTA)

```mermaid
sequenceDiagram
  actor T as Titular
  participant W as Site
  participant S as SendCommand
  participant E as Estação
  participant B as S3
  T->>W: Atualizar firmware
  W->>S: comando ota (só titular)
  S->>S: confere assinatura, versão maior e estação pronta (RN-080, RN-081)
  S->>E: manifesto assinado + link de 15 min
  E->>E: recusa se a válvula estiver aberta e reinicia limpo para ter memória
  E->>B: baixa (retoma até 10 vezes, em até 12 min)
  E->>E: confere tamanho, SHA-256 e ECDSA, e troca de partição
  E->>E: 90 s conectada e memória folgada?
  alt saudável
    E->>E: aprova a versão e começa a experiência de 24 h
    Note over E: 3 travamentos em 24 h: fecha a válvula,<br/>volta para a anterior e bloqueia a nova
  else falhou
    E->>E: volta sozinha para a anterior e bloqueia a nova
  end
```

## 7. Visão de implantação

```mermaid
flowchart TB
  subgraph CAMPO["Campo"]
    EST["ESP32 DevKit V1<br/>AHT20 + BMP280, solo, chuva, luz, UV<br/>relé → válvula 220 V, cartão SD, RTC"]
  end
  subgraph AWS["AWS · us-east-2 · conta única"]
    APIGW["API Gateway REST, estágio prod"]
    LAMB["7 Lambdas ativas (Python 3.11 e Node.js)<br/>+ 2 ferramentas de manutenção inativas"]
    IOTC["IoT Core: 1 Thing, 1 certificado, 3 regras"]
    DATA["DynamoDB (3 tabelas) · S3 (3 buckets) · SSM"]
    OBS["CloudWatch: logs 30 dias, 9 alarmes ·<br/>CloudTrail · Budgets · Device Defender"]
    EVB["EventBridge: agendador (1 min)<br/>e aquecimento da SendCommand (5 min)"]
  end
  subgraph GCP["Google Cloud · projeto agrosmart-v5"]
    FBH["Firebase Hosting (site)"]
    FBA["Firebase Auth"]
    FST["Firestore (default)"]
  end
  subgraph DEV["Computador do autor + GitHub"]
    PRIV["Repositório privado<br/>(fonte da verdade)"]
    PUB["Repositório público<br/>(gerado pelo exportador)"]
    CHAVE["Chave de assinatura do firmware<br/>(nunca sai do computador)"]
  end
  EST <-- "MQTT 8883, TLS mútuo" --> IOTC
  EST -- "HTTPS (OTA)" --> DATA
  PRIV -- "exportador + varredura" --> PUB
  CHAVE -. "assina imagens" .-> DATA
  PRIV -. "deploy com DIAGNOSTICO/CONFIRMO" .-> LAMB
```

**Como cada parte chega à produção:**

| Parte | Caminho | Volta |
|---|---|---|
| Lambdas | Script gerado por ferramenta (DIAGNOSTICO, CONFIRMO, CONFERIR) no CloudShell | Pacote anterior guardado, versão imutável e desfazer ([RB-08](../operacao/runbooks/rb-08-desfazer-deploy-lambda.md)) |
| Firmware | Imagem assinada no computador do autor, publicada no S3, instalada por OTA | Partição anterior na estação, com volta automática |
| Site e regras | Script de publicação no computador do autor: testes, build, prévia, confirmação digitada e deploy (regras antes do site), conferindo a versão no ar | Versão anterior do Hosting; backup do conjunto de regras |
| Infraestrutura (alarmes, permissões, chaves) | Pacotes `infra N` com trava no SDK (só as escritas do modo) | Estado de antes guardado e desfazer gerado antes de mudar |
| Repositório público | Exportador no computador do autor, só depois do merge e do deploy | Tag `ponto-restauracao-*` e backup ZIP |

## 8. Conceitos transversais

### 8.1 Segurança
- **Defesa em camadas:** o site esconde o que o papel não permite, mas quem decide é o servidor (regras
  do Firestore e funções). Detalhes no [modelo de ameaças](../seguranca/modelo-de-ameacas.md) (43 ameaças
  STRIDE) e nos [papéis e permissões](../especificacao/papeis-e-permissoes.md).
- **Menor privilégio:** um papel IAM por função, com recursos exatos (tabela, tópico, pasta, parâmetro);
  credenciais no Parameter Store como SecureString, lidas só pela função que precisa.
- **Segredos fora do código:** nada de chave no Git; o exportador barra padrões de segredo, valores
  proibidos e até endereços IP antes de publicar.
- **Ferramentas que não conseguem estragar:** scripts de auditoria e de infraestrutura têm uma trava no
  próprio SDK que recusa qualquer operação fora das permitidas naquele modo e qualquer leitura de valor
  secreto.

### 8.2 Idempotência e confirmação
Todo comando tem um `command_id`. A reserva no Firestore é uma transação; a estação guarda os IDs
recentes; o ACK fica na NVS até o recibo. Resultado: repetir não abre a válvula duas vezes e um reinício
não perde a confirmação ([ADR 0002](../adr/0002-idempotent-commands-with-durable-ack.md)).

### 8.3 Rastreabilidade
- **Horário:** sempre UTC, com milissegundos, em logs, relatórios e scripts.
- **Identificadores que atravessam o sistema:** `command_id` (comando), `boot_id` e `telemetry_seq`
  (leituras), `event_id` (ACK) e `run_id` (testes).
- **Logs:** JSON com `event_name`, sem token, e-mail, UID completo ou IP em claro.

### 8.4 Observabilidade
9 alarmes com aviso por e-mail (erros de qualquer função, falha das regras do IoT, 5XX e picos de 4XX,
agendador parado, picos de recusas, estação 15 min sem telemetria e falhas tratadas que a função não conta como erro), orçamento mensal, CloudTrail e auditoria diária do Device Defender.
Cada alarme tem um caminho no [runbook de triagem](../operacao/runbooks/rb-00-alarme-recebido.md).

### 8.5 Falha segura
Na dúvida, **não irrigar**: válvula fechada no boot, sem nuvem, com relógio inválido, com sensor em
falha ou com telemetria velha. A análise completa está nos [modos de falha](../operacao/modos-de-falha.md).

### 8.6 Configuração
Só o ponto de entrada de cada função lê o ambiente. Valores com limite (durações, cotas, janelas) ficam em
constantes com nome, conferidas contra os contratos no CI. O site não guarda segredo: a configuração web
do Firebase é pública por natureza e protegida pelas regras.

### 8.7 Versionamento e restauração
Cada componente tem a própria versão SemVer e tag. Toda mudança tem três caminhos de volta: tag
`ponto-restauracao-*` no Git, backup ZIP fora do Git e, em produção, versão imutável mais script de
desfazer ([política de versões](../versionamento.md)).

### 8.8 Testes
Lógica do firmware no PC (sem placa), testes de unidade e de caracterização das funções, regras do
Firestore no emulador, testes do site e contratos conferidos contra o código ([estratégia](../testing.md)).

## 9. Decisões de arquitetura

As decisões ficam em [ADRs](../adr/README.md) curtos (contexto, decisão, consequências), em inglês:

| ADR | Decisão |
|---|---|
| [0001](../adr/0001-mqtt-mutual-tls-per-station.md) | MQTT com TLS mútuo e um certificado por estação |
| [0002](../adr/0002-idempotent-commands-with-durable-ack.md) | Comandos idempotentes com ACK durável e recibo |
| [0003](../adr/0003-aws-for-devices-firebase-for-people.md) | AWS para aparelhos, Firebase para pessoas |
| [0004](../adr/0004-signed-ota-without-secure-boot.md) | OTA assinado com volta automática, sem Secure Boot |
| [0005](../adr/0005-public-repo-generated-by-exporter.md) | Repositório público gerado por um exportador de segurança |
| [0006](../adr/0006-api-authorizer-cache-300s.md) | Manter o cache do autorizador em 300 s |
| [0007](../adr/0007-pull-requests-and-three-restore-layers.md) | Toda mudança por Pull Request, com três camadas de restauração |
| [0008](../adr/0008-docs-as-code-with-verified-contracts.md) | Documentação como código, com contratos conferidos contra o código |
| [0009](../adr/0009-composition-root-for-the-command-function.md) | Raiz de composição para dividir a função de comandos |
| [0010](../adr/0010-local-fail-safe-valve.md) | A estação garante sozinha o estado seguro da válvula |
| [0012](../adr/0012-stay-on-arduino-core-2-for-the-field.md) | Ficar no núcleo Arduino 2.x no campo |
| [0013](../adr/0013-no-app-check-for-the-public-demo.md) | Sem App Check na demonstração pública |
| [0014](../adr/0014-ota-only-in-the-field-with-probation.md) | No campo só OTA, com período de experiência de 24 h |
| [0015](../adr/0015-test-image-only-on-ubuntu-lts.md) | Imagem de testes só em Ubuntu LTS |
| [0016](../adr/0016-manual-deploys-with-diagnose-and-confirm.md) | Deploys manuais com DIAGNOSTICO e CONFIRMO |
| [0017](../adr/0017-fifteen-minute-rollups-for-long-charts.md) | Resumos de 15 minutos para gráficos longos, com a leitura bruta guardada ([plataforma de dados](plataforma-de-dados.md)) |
| [0018](../adr/0018-docker-verifies-it-does-not-run-the-system.md) | O Docker serve para verificar o sistema, não para rodá-lo |

## 10. Requisitos de qualidade

Cada cenário diz o estímulo, a resposta esperada e a medida, e aponta a prova.

| ID | Qualidade | Cenário (estímulo → resposta) | Medida | Prova |
|---|---|---|---|---|
| Q-01 | Segurança física | A internet cai com a válvula aberta → a estação fecha | ≤ 3 min | RN-041; bancada nº 6 |
| Q-02 | Segurança física | A tarefa da válvula trava aberta → a guarda independente fecha | ≤ prazo + 5 s | RN-042 |
| Q-03 | Segurança física | Começa a chover com a válvula aberta → fecha | < 1 s após 600 ms de chuva confirmada | RN-030; bancada nº 5 |
| Q-04 | Segurança física | Um comando pede 1 hora → recusado no servidor e no firmware | teto de 900 s nos dois | RN-002 |
| Q-05 | Desempenho | O titular clica em LIGAR → o site mostra "confirmado pela estação" | ≈ 1,2 s | Bancada de 08/12/2026 (medição pontual; p50/p95 do uso real planejados, DOC-PERF-01) |
| Q-06 | Confiabilidade | 12 h sem internet, com reinícios → nada perdido nem repetido | 1.528/1.528, 0 buracos | [Teste de bancada](../testing.md) |
| Q-07 | Confiabilidade | O mesmo comando chega duas vezes → executa uma | 0 aberturas extras | RN-003; ADR 0002 |
| Q-08 | Confiabilidade | Um firmware novo não sobe → a estação volta sozinha | sem intervenção | RN-082; FM-17 |
| Q-09 | Segurança | Um convidado tenta ler outra estação ou um campo fora da visão reduzida → recusado no servidor | 100 % dos casos do emulador | 67 testes das regras |
| Q-10 | Segurança | O titular revoga um convidado → ele perde o acesso | no próximo pedido (≤ 30 s para leituras) | ADR 0006 |
| Q-11 | Segurança | Alguém tenta adivinhar passes → barrado, sem travar o convidado legítimo | 6/min por IP; 30 falhas → 10 min de bloqueio dos códigos errados; o certo sempre entra | RN-051 |
| Q-12 | Segurança | Imagem de firmware adulterada → recusada | 3/3 em bancada | RN-082 |
| Q-13 | Custo | Pico de pedidos abusivos → contido sem fatura | limites por rota e por pessoa; alarme de 4XX; orçamento de US$ 1 | D-01, D-05 |
| Q-14 | Manutenção | Mudar um limite no código sem atualizar o contrato → o CI falha | 31 conferências | ADR 0008 |
| Q-15 | Manutenção | Uma versão nova de função com defeito → volta ao código anterior | ~1 min, conferido por hash | RB-08 |
| Q-16 | Privacidade | Um log de 30 dias vaza → não identifica ninguém | IP como HMAC com chave secreta; sem e-mail ou UID completo | LGPD O5 |

## 11. Riscos e dívida técnica

**Riscos** (análise completa: [modelo de ameaças](../seguranca/modelo-de-ameacas.md#6-riscos-aceitos-e-pendências)
e [modos de falha](../operacao/modos-de-falha.md#7-onde-investir-o-que-a-análise-mostrou)):

| Risco | Prioridade | Situação |
|---|---|---|
| **Malha aberta:** a estação não mede se a água saiu (relé colado, válvula que não abre, sensor de solo errado) | Alta | Sensor de vazão e conferência de plausibilidade planejados para a fase final da V5; conferência manual no RB-03 |
| Acesso físico à estação revela certificado e Wi-Fi | Aceito | Sem Secure Boot (ADR 0004); troca de certificado documentada (RB-07) |
| Estação offline: as agendas param até ela voltar | Média | E-mail em cerca de 25 min (medido em 11/12/2026; alarme `AgroSmart-V5-Estacao-Offline`); RB-01; depois de 24 h sem a nuvem, rega de emergência local 1 vez por dia (firmware 5.33.0, FM-09) |
| Sem WAF e sem GuardDuty | Aceito | Custo; limites e alarmes cobrem o porte |
| Contas de serviço antigas do Google | Em andamento | Leitura retirada das permissões e chaves já desativadas; falta apagar as chaves e os 2 parâmetros antigos (passo irreversível, com DIAGNOSTICO e confirmação) |

**Dívida técnica:**

| Dívida | Impacto | Plano |
|---|---|---|
| Sem ambiente de *staging* | Toda mudança vai direto para produção | Compensado por AWS simulada, caracterização, versão imutável e desfazer |
| Infraestrutura por scripts, não por IaC (Terraform/CDK) | Estado da conta reconstruído por inventário | Os pacotes `infra N` são idempotentes e guardam o estado de antes. Próximo passo, ainda na V5 e depois da instalação no jardim: Terraform com `import` da infra existente, provado por um `plan` sem mudanças |
| SendCommand ainda com ~2.100 linhas de lógica no arquivo principal | Revisão mais lenta | Onda (c) **adiada de propósito**: o que sobrou fala com o Firestore em transação, e dividir agora aumenta o risco em produção ([guia da função, seção 9](funcao-de-comandos.md)). O arquivo encolhe quando as rotas antigas do passe forem apagadas (SC-05) |
| Rotas legadas do passe ativas por padrão (P-07) | Superfície extra | Medir o uso e desligar |
| Python 3.11 nas Lambdas: fim do suporte da AWS em 30/06/2027 | Atualização obrigatória | Migrar para 3.12 ou 3.13 antes da data |
| ~~Limite de 20 agendas aplicado só no site (RN-026)~~ | Resolvido | Desde o agendador 5.34.0 (16/12/2026) o servidor também aplica: acima de 20, as excedentes são puladas com o motivo no histórico |
| Script de reprocessamento das regras do IoT não existe (OPS-01) | Reprocessar é manual | Especificado no RB-09 |

## 12. Glossário

Os termos do domínio e técnicos estão no [glossário da especificação](../especificacao/glossario.md).
Os termos de arquitetura usados aqui:

| Termo | Significado |
|---|---|
| **arc42** | Modelo de documentação de arquitetura em 12 seções |
| **C4** | Diagramas em níveis: contexto, contêineres, componentes e código |
| **Contêiner (C4)** | Uma parte que roda separada: o site, uma função, o banco, a estação. Não tem relação com Docker |
| **ADR** | Registro curto de uma decisão de arquitetura e do seu porquê |
| **Raiz de composição** | O único lugar que lê a configuração, cria os clientes e liga as peças |
| **Falha segura** | Quando algo falha, o sistema vai para o estado que não causa dano: aqui, a válvula fechada |
