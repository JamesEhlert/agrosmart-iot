# Modelo de ameaças

**Versão:** 1.5 · **Data da análise:** 2026-12-09 (1.1: resultados do pacote infra 1; 1.2: P-01 decidido no ADR 0006, ligações com os [modos de falha e runbooks](../operacao/README.md); 1.3: P-04 resolvido; 1.4: P-05 em andamento; 1.5: alarme de estação offline, D-05; **1.6, revisão de 2026-12-25:** função de resumos da telemetria, o *stream* e a tabela de resumos entram no diagrama (F13) e ganham as ameaças T-10, T-11, D-10 e E-07; contagens de testes e prazo do link do OTA corrigidos) · **Método:** STRIDE por elemento do diagrama de
fluxo de dados (DFD), seguindo as quatro perguntas do
[OWASP Threat Modeling](https://owasp.org/www-community/Threat_Modeling):

1. **No que estamos trabalhando?** → seções 1 a 4 (ativos, atores, diagrama, fronteiras).
2. **O que pode dar errado?** → seção 5 (ameaças por categoria STRIDE).
3. **O que fazemos a respeito?** → mitigação de cada ameaça, com a evidência.
4. **Fizemos um bom trabalho?** → seção 6 (riscos aceitos e abertos) e seção 7 (como revisar).

**De onde vêm as evidências:** o código deste repositório, os testes publicados e um **inventário só
leitura da conta AWS** feito em 2026-12-09 (permissões IAM de cada função, rotas do API Gateway,
buckets, tabelas, alarmes e retenção de logs). A ferramenta de inventário fica no repositório privado,
porque o relatório completo tem identificadores da conta; aqui entram só as conclusões.

STRIDE são as seis categorias de ameaça: **S**poofing (falsificar identidade), **T**ampering (adulterar
dados), **R**epudiation (negar uma ação), **I**nformation disclosure (vazar informação), **D**enial of
service (negar o serviço) e **E**levation of privilege (ganhar permissão que não tem).

## Sumário
- [1. Ativos](#1-ativos)
- [2. Atores](#2-atores)
- [3. Diagrama de fluxo de dados](#3-diagrama-de-fluxo-de-dados)
- [4. Fronteiras de confiança](#4-fronteiras-de-confiança)
- [5. Ameaças e mitigações](#5-ameaças-e-mitigações)
- [6. Riscos aceitos e pendências](#6-riscos-aceitos-e-pendências)
- [7. Como este documento é mantido](#7-como-este-documento-é-mantido)

## 1. Ativos

O que o sistema precisa proteger, do mais grave para o menos grave.

| ID | Ativo | Por que importa |
|---|---|---|
| A1 | **A válvula** (água e segurança física) | Uma abertura indevida desperdiça água ou alaga; uma válvula que não fecha é o pior caso do sistema |
| A2 | **Credenciais** | Certificado X.509 da estação, contas de serviço do Firebase/Google guardadas na AWS, chave privada que assina o firmware (fica fora de qualquer nuvem) |
| A3 | **Integridade do firmware** | Quem instala firmware na estação controla a válvula |
| A4 | **Dados do titular** | E-mail da conta, identificador (UID), coordenadas da estação (revelam onde ela está) |
| A5 | **Histórico e telemetria** | Prova do que aconteceu; base das decisões das agendas |
| A6 | **Disponibilidade** | Site, API, regras do IoT, agendador |
| A7 | **Custo** | Conta no nível gratuito; um abuso não pode virar fatura |

## 2. Atores

| Ator | Confiança | O que pode fazer legitimamente |
|---|---|---|
| Titular | Alta (conta Google com e-mail verificado, conferido no servidor) | Tudo na própria estação |
| Convidado | Baixa e temporária | Com um passe de uso único: ver a estação em visão reduzida, ligar e desligar com limites ([RN-050 a RN-055](../especificacao/regras-de-negocio.md#5-usuário-convidado-passe-temporário)) |
| Anônimo da internet | Nenhuma | Abrir o site e tentar resgatar um passe |
| A estação | Alta para a própria identidade | Publicar leituras e confirmações **só nos próprios tópicos** e receber comandos |
| Alguém com acesso físico à estação | Fora do modelo de software | Ver seção 6 (risco aceito) |
| Desenvolvedor e assistentes de IA | Alta, com controles | Código entra por PR revisado; segredos nunca entram no Git |
| Provedores (AWS, Google, Open-Meteo, GitHub) | Confiança de contrato | Hospedam e executam; a Open-Meteo só informa a previsão |

## 3. Diagrama de fluxo de dados

As caixas tracejadas são **fronteiras de confiança**: todo dado que cruza uma delas é validado do lado
de dentro. Os números (F1…F13) são usados na seção 5.

```mermaid
flowchart LR
  subgraph TB1["TB1 · Internet (não confiável)"]
    U["Titular / convidado<br/>(navegador)"]
    X["Anônimo"]
  end
  subgraph TB2["TB2 · Google Firebase"]
    AUTH["Firebase Auth"]
    FS[("Firestore<br/>+ regras")]
    HOST["Hosting (site)"]
  end
  subgraph TB3["TB3 · AWS (us-east-2)"]
    GW["API Gateway<br/>limites + validação"]
    AZ["Autorizador<br/>(Lambda Node.js)"]
    L["Lambdas<br/>comando · leituras · agenda ·<br/>confirmação · presença · resumos"]
    IOT["IoT Core<br/>mTLS + políticas"]
    DDB[("DynamoDB<br/>telemetria · resumos · limites")]
    S3[("S3<br/>firmware assinado")]
    SSM[("Parameter Store<br/>SecureString")]
  end
  subgraph TB4["TB4 · Campo"]
    E["Estação ESP32<br/>+ válvula"]
  end
  subgraph TB5["TB5 · Computador do autor"]
    K["Chave de assinatura<br/>do firmware"]
  end
  OM["Open-Meteo<br/>(previsão)"]

  U -- "F1 HTTPS: site" --> HOST
  U -- "F2 login" --> AUTH
  U -- "F3 leitura (regras)" --> FS
  U -- "F4 HTTPS + token" --> GW
  X -- "F5 resgate de passe" --> GW
  GW -- "F6 confere token" --> AZ
  GW -- "F7" --> L
  L -- "F8 Admin SDK" --> FS
  L -- "F9 publica comando" --> IOT
  IOT <-- "F10 MQTT/TLS mútuo" --> E
  IOT -- "F11 regras: leituras, ACK, presença" --> DDB
  IOT -- "F11" --> L
  DDB -- "F13 stream: só as chaves" --> L
  L -- "F13 resumo do dia" --> DDB
  L -- "lê segredos" --> SSM
  L -- "link de 15 min" --> S3
  E -- "F12 baixa firmware" --> S3
  K -. "assina offline" .-> S3
  L -- "previsão" --> OM
```

## 4. Fronteiras de confiança

| Fronteira | O que cruza | Controle na entrada |
|---|---|---|
| TB1 → TB2 | Login, leituras do Firestore | Firebase Auth; **regras do Firestore** por papel (titular, convidado, intruso, anônimo), 67 testes no emulador |
| TB1 → TB3 | Chamadas à API (`/command`, `/telemetry`, `/demo/claim`) | API Gateway regional com limites por rota, validador de pedido, autorizador (token do Firebase verificado por assinatura), CORS só para o domínio oficial; a Lambda confere **de novo** a posse da estação e o papel |
| TB3 → TB4 | Comandos MQTT | Um certificado X.509 por estação (TLS mútuo); cada função só pode publicar no tópico de comando da estação ([ADR 0001](../adr/0001-mqtt-mutual-tls-per-station.md)) |
| TB4 → TB3 | Leituras, confirmações, presença | Regras do IoT encaminham por tópico; as Lambdas validam o formato e descartam o que não reconhecem |
| TB3 ↔ TB2 | Lambdas escrevendo no Firestore | Conta de serviço guardada como SecureString, lida só pela função que precisa |
| TB5 → TB4 | Imagens de firmware | Assinatura ECDSA P-256 feita offline; a estação confere antes de trocar de partição ([ADR 0004](../adr/0004-signed-ota-without-secure-boot.md)) |

## 5. Ameaças e mitigações

**Status:** ✅ mitigado com evidência · 🟡 mitigado em parte · ⚠️ risco aceito (seção 6) · 🔲 aberto.
"Inventário" = conferido na conta AWS em 2026-12-09.

### S — Falsificação de identidade

| ID | Ameaça | Onde | Mitigação | Evidência | Status |
|---|---|---|---|---|---|
| S-01 | Um script se passa pela estação e publica leituras ou confirmações falsas | F10 | TLS mútuo com certificado por estação; a política MQTT usa o **nome da Thing ligada ao certificado** (`iot:Connection.Thing.ThingName`) e exige que ele esteja de fato anexado (`IsAttached`): uma estação só conecta com o próprio nome e só publica, assina e recebe nos **próprios** tópicos (leituras, ACK, presença, comando, recibo). Trocar o *client id* não dá acesso a outra estação | ADR 0001; inventário do IoT (política, certificado ativo, 1 Thing) | ✅ |
| S-02 | Alguém chama a API sem login ou com token forjado | F4, F6 | Autorizador confere a assinatura do token do Firebase (chaves públicas do Google), emissor, público e validade; o titular precisa de e-mail verificado | Código do autorizador; inventário: `POST /command` e `GET /telemetry` com autorizador | ✅ |
| S-03 | Força bruta de passes de convidado | F5 | Passe com 32⁸ combinações, uso único; 6 tentativas/min por IP, bloqueio de códigos errados após 30 falhas; rota limitada a 1 pedido/s (rajada 3); mensagem de erro idêntica para todos os casos; alarme de pico de recusas | RN-050, RN-051; [testes](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_29_0.py); inventário (limite da rota e alarme) | ✅ |
| S-04 | Outra função ou serviço da conta invoca uma Lambda diretamente | — | Política de recurso de cada Lambda aceita só o serviço certo **e** a origem exata (a rota da API ou a regra do IoT) | Inventário: todas as políticas com condição de origem; nenhuma URL pública de função | ✅ |
| S-05 | Usuário comum se promove a titular | F3, F8 | O papel nunca é escrito pelo site; titular conferido no servidor por e-mail verificado | [Papéis e permissões](../especificacao/papeis-e-permissoes.md): R35–R38 (perfil sem mudar o papel), R03 (e-mail não verificado não entra) | ✅ |

### T — Adulteração

| ID | Ameaça | Onde | Mitigação | Evidência | Status |
|---|---|---|---|---|---|
| T-01 | Comando repetido abre a válvula duas vezes | F9, F10 | `command_id` único reservado numa transação; a estação guarda os IDs recentes; confirmação durável com recibo | RN-003; ADR 0002; teste do firmware [`durable_ack_host_test.cpp`](../../firmware/station/test_host/durable_ack_host_test.cpp) | ✅ |
| T-02 | Comando atrasado (rede lenta, fila) liga a válvula fora de hora | F10 | Prazo conferido pelo relógio da estação (45 s no LIGAR, 120 s nos outros); sem relógio confiável, recusa. O servidor não envia LIGAR com a estação offline | RN-004 | ✅ |
| T-03 | Firmware adulterado instalado pela atualização remota | F12 | Assinatura ECDSA P-256 conferida no servidor e na estação; SHA-256 e tamanho; link de 15 min; sem *downgrade*; o cliente não escolhe o arquivo | RN-080 a RN-082; [testes](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_32_0.py); bancada: 3 de 3 imagens adulteradas recusadas | ✅ |
| T-04 | Alguém edita configurações ou agendas fora das faixas | F3 | Regras do Firestore validam campo a campo; o firmware valida de novo | RN-020, seção 7 das regras; testes R06–R09, R32, R33 | ✅ |
| T-05 | Cliente grava no histórico ou altera um comando | F3 | Só o backend escreve histórico e comandos | R22, R26, R44 | ✅ |
| T-06 | Bucket do firmware alterado ou exposto | F12 | Bloqueio total de acesso público, versionamento ligado, criptografia, recusa de acesso sem TLS; a função de comando só **lê** a pasta de firmware | Inventário (S3 e papel IAM) | ✅ |
| T-08 | Leitura de uma estação gravada como se fosse de outra | F11 | A regra de telemetria só grava se o `device_id` da mensagem for igual ao do tópico (`WHERE device_id = topic(3)`); as regras de ACK e presença tiram o ID do tópico | Inventário (SQL das 3 regras) | ✅ |
| T-09 | Conexão com TLS antigo ou cifra fraca | F10 | Endpoint de dados com a política `IoTSecurityPolicy_TLS13_1_2_2022_10` (só TLS 1.2 e 1.3) | Inventário (domínio `iot:Data-ATS`) | ✅ |
| T-10 | Leitura repetida, atrasada ou fora de ordem distorce os resumos dos gráficos (o *stream* entrega pelo menos uma vez e a estação reenvia o que não foi confirmado) | F13 | A função de resumos **recalcula** o intervalo de 15 min a partir da leitura bruta, em vez de somar; grava o dia com trava otimista (`rev`); a leitura bruta nunca é alterada | RN-083; [ADR 0017](../adr/0017-fifteen-minute-rollups-for-long-charts.md); [`test_telemetry_rollup_v500.py`](../../cloud/aws/tests/test_telemetry_rollup_v500.py) | ✅ |
| T-11 | Leitura fisicamente impossível (sensor com defeito, quadro corrompido) ou de um período de teste entra nas médias e engana quem decide pela tela | F11, F13 | Faixa física conferida do mesmo jeito no site e nas duas funções (um teste compara os números); períodos de teste ficam em quarentena por lista versionada, sem apagar a leitura bruta; o firmware confere o CRC do sensor do ar desde a 5.35.3 | RN-083; [`test_telemetry_rollup_v510.py`](../../cloud/aws/tests/test_telemetry_rollup_v510.py) | 🟡 (o horário informado pela estação ainda não tem teto na gravação; pendência no backlog) |
| T-07 | Código malicioso entra por uma dependência ou Action do CI | Repositório | Actions fixadas por SHA; Dependabot com espera de 7 dias; varredura de segredos; SBOM; Scorecard | [security.md](../security.md#secrets-and-supply-chain) | ✅ |

### R — Repúdio

| ID | Ameaça | Onde | Mitigação | Evidência | Status |
|---|---|---|---|---|---|
| R-01 | "Eu não mandei esse comando" | F4 | Cada comando guarda quem pediu (UID e papel), origem, horários e a confirmação da própria estação | Modelo de dados (`commands`, `history`) | ✅ |
| R-02 | Apagar o rastro de um alerta de segurança | F3 | Alertas protegidos por 30 dias; lote com um alerta é recusado inteiro | RN-061; R40, R45–R50 | ✅ |
| R-03 | Mudança na conta AWS sem registro | Conta | CloudTrail multirregião com validação de integridade dos arquivos; bucket próprio com expiração em 365 dias | Inventário | ✅ |

### I — Vazamento de informação

| ID | Ameaça | Onde | Mitigação | Evidência | Status |
|---|---|---|---|---|---|
| I-01 | Convidado ou intruso lê dados de outra estação (IDOR) | F3, F4 | Posse conferida no servidor em toda rota e nas regras | R01–R10, R13–R22, R39 (caminho não previsto é negado); 67 testes das regras | ✅ |
| I-02 | Convidado descobre onde a estação fica | F3 | Visão reduzida com coordenadas de 1 casa decimal (~11 km) | RN-054; [teste](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_31_0.py) | ✅ |
| I-03 | Segredo no repositório público | Repositório | Exportador por lista de permissão + valores proibidos + varredura de segredos + gitleaks + proteção de push | [ADR 0005](../adr/0005-public-repo-generated-by-exporter.md) | ✅ |
| I-04 | Erro da API revela detalhes internos | F4 | Respostas de erro genéricas; nenhum tópico interno ou rastro de pilha | RN-010; teste de caracterização | ✅ |
| I-05 | Segredo legível por uma função que não precisa dele | TB3 | Cada função só lê os parâmetros SecureString que usa; `kms:Decrypt` só pelo Parameter Store | Inventário (papéis IAM) | ✅ |
| I-06 | Logs guardam dados pessoais para sempre | TB3 | Retenção de 30 dias em todos os grupos de log; IP guardado como HMAC-SHA256 com chave secreta nos limites de tentativa e nos logs da função (P-04) | Inventário; [teste](../../cloud/aws/tests/test_ip_hmac_v543.py); ver [privacidade](privacidade-lgpd.md) | ✅ |
| I-07 | Link de download do firmware vaza em log | F12 | O link assinado nunca é registrado | [teste](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_32_0.py) | ✅ |

### D — Negação de serviço e abuso de custo

| ID | Ameaça | Onde | Mitigação | Evidência | Status |
|---|---|---|---|---|---|
| D-01 | Inundação de pedidos na API | F4, F5 | Limites no API Gateway por rota (10/s geral, 3/s em `/command`, 1/s no resgate) e no servidor por pessoa e por estação, com 429 | RN-007; [`test_rate_limit_v540.py`](../../cloud/aws/tests/test_rate_limit_v540.py); inventário | ✅ |
| D-02 | Desgaste do relé por LIGAR repetido | F10 | Rajada de 6 e depois 1 a cada 30 s, no servidor **e** no firmware; DESLIGAR nunca barrado | RN-006 | ✅ |
| D-03 | Botão físico usado para encher a fila de confirmações | TB4 | Pausa de 30 s depois de 10 trocas em 60 s; um registro por rajada | CHANGELOG fw 5.30.4 | ✅ |
| D-04 | Previsão do tempo fora do ar trava as agendas | Open-Meteo | Uma nova tentativa com prazo; se falhar, a agenda segue (as proteções são os sensores locais) | RN-032 | ✅ |
| D-05 | Abuso vira fatura | Conta | Orçamento mensal de US$ 1 com aviso por e-mail; 9 alarmes com aviso (erros de qualquer Lambda, falhas das regras do IoT, 5XX e picos de 4XX da API, agendador parado, picos de recusas, estação sem telemetria, falhas tratadas e proteções em modo de emergência) | Inventário; pacotes infra 1, infra 4 (2026-12-09) e infra 5 (2026-12-14) | ✅ |
| D-07 | Falha numa regra do IoT apaga leituras em silêncio | F11 | As 3 regras têm ação de erro que grava a mensagem original num log (30 dias), de onde ela pode ser reprocessada; um filtro de métrica conta cada falha e um alarme avisa por e-mail na primeira; reprocessamento no [RB-09](../operacao/runbooks/rb-09-reprocessar-regra-iot.md) | Inventário; pacote infra 1 (2026-12-09) | ✅ |
| D-08 | Desconhecido trava o passe do convidado de propósito (30 códigos errados com o `device_id`, que é público) | F5 | Desde a função de comandos 5.46.0 o bloqueio só recusa códigos errados: o código certo sempre entra; o bloqueio vira sinal no log | RN-051; [`test_demo_passe_v546.py`](../../cloud/aws/tests/caracterizacao/test_demo_passe_v546.py) | ✅ no código (implantação pendente) |
| D-09 | Convidado apaga a conta Demo compartilhada com o próprio token | F5 | Desde a função de comandos 5.46.0 o resgate recria a conta com o mesmo UID (no máximo 1 vez a cada 10 min) e registra um erro que vira alarme; desligar a exclusão pelo cliente no Firebase Auth fecha a porta de vez | [`test_demo_passe_v546.py`](../../cloud/aws/tests/caracterizacao/test_demo_passe_v546.py) | 🟡 recriação no código (implantação pendente); configuração do Firebase a conferir |
| D-10 | Gráfico de período longo lê a tabela inteira (custo e lentidão) ou para de funcionar se a tabela de resumos falhar | F4, F13 | Períodos longos saem dos resumos (cerca de 365 itens por ano, no máximo 400 pontos e 400 dias por pedido); limite por minuto em `/telemetry` (120 do titular, 60 por sessão de convidado); sem a tabela de resumos a função volta ao caminho antigo e registra um aviso | RN-056, RN-083; [`test_get_telemetry_v531.py`](../../cloud/aws/tests/test_get_telemetry_v531.py) | ✅ |
| D-06 | Internet cai e dados se perdem | F10 | Fila no cartão SD com confirmação; sem nuvem por 3 min com a válvula aberta, ela fecha | RN-041, RN-044; prova de 12,3 h | ✅ |

### E — Elevação de privilégio

| ID | Ameaça | Onde | Mitigação | Evidência | Status |
|---|---|---|---|---|---|
| E-01 | Convidado executa ação de titular (ajustes, OTA, passes) | F4 | Lista fechada de ações do convidado no servidor; limites de duração e de sessão | RN-052; [testes](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_30_0.py) | ✅ |
| E-02 | Sessão de convidado revogada continua valendo | F3, F4 | Sessão conferida a cada acesso nas regras e nas funções; gerar um passe novo encerra o anterior | RN-050; R11, R12 | ✅ (cache do autorizador não interfere: [ADR 0006](../adr/0006-api-authorizer-cache-300s.md)) |
| E-03 | Uma função comprometida alcança o resto da conta | TB3 | Um papel IAM por função, com ações e recursos exatos (uma tabela, um tópico, uma pasta do S3); nenhuma política com curinga de ação | Inventário (seção de papéis) | ✅ |
| E-04 | Ferramentas antigas que apagam dados são acionadas | TB3 | As duas funções de manutenção antigas estão neutralizadas: concorrência reservada **0** (não executam) e papel sem permissão além de escrever log | Inventário | ✅ |
| E-05 | Conta administrativa invadida | Conta | MFA na raiz e no usuário administrador; nenhuma chave de acesso de longo prazo; política de senha forte; IAM Access Analyzer ligado | Inventário | ✅ |
| E-06 | Certificado de estação vazado ou compartilhado passa despercebido | IoT | Auditoria diária do AWS IoT Device Defender (16 verificações, entre elas certificado compartilhado, IDs de cliente em conflito, qualidade da chave e validade) | Inventário | ✅ |
| E-07 | A função de resumos, acionada por todo dado que a estação grava, é usada para alterar leituras ou comandar a estação | F13 | Papel IAM próprio: só consulta a tabela de leituras e o *stream* dela (que leva só as chaves) e só grava na tabela de resumos; sem permissão de IoT, de Firestore ou de segredos | Política do papel declarada em código na ferramenta de infraestrutura (repositório privado) e conferida na criação, em 18/12/2026 | ✅ |

## 6. Riscos aceitos e pendências

| ID | Risco | Decisão | Motivo | Próximo passo |
|---|---|---|---|---|
| P-01 | O autorizador guarda a decisão por **300 s** por token. A documentação antiga dizia 0 | ✅ decidido em 2026-12-09: manter ([ADR 0006](../adr/0006-api-authorizer-cache-300s.md)) | O autorizador só confere o próprio token (assinatura, emissor, validade) e libera o estágio inteiro; nunca lê a sessão. Quem confere a sessão do convidado e a posse da estação são as funções, a cada pedido. Efeito real do cache: um token pode passar pelo Gateway até 5 min depois de vencer (1 h 05 em vez de 1 h) | Rever se o App Check passar a barrar, se o autorizador passar a conferir revogação ou sessão, ou se a política deixar de cobrir o estágio inteiro |
| P-02 | Acesso físico à estação permite ler o certificado e o Wi-Fi da memória | ⚠️ aceito | Sem Secure Boot e criptografia da flash ([ADR 0004](../adr/0004-signed-ota-without-secure-boot.md)) | Provisionar as credenciais na NVS e tirá-las do binário (SEC-09); revogar o certificado se a estação for roubada |
| P-03 | Sem WAF e sem GuardDuty | ⚠️ aceito | Custam fora do nível gratuito; os limites por rota e por pessoa, os alarmes e o CloudTrail cobrem o porte do projeto | Reavaliar se houver mais de uma estação ou usuários reais |
| P-04 | O IP nos limites de tentativa era um SHA-256 **sem chave secreta**; o espaço de IPv4 é pequeno o bastante para reverter | ✅ resolvido em 2026-12-09 (Comandos 5.43.0) | HMAC-SHA256 com chave de 32 bytes no Parameter Store (SecureString), que só a função de comandos lê; sem a chave, volta ao SHA-256 com aviso no log, sem travar o resgate | O IP em claro continua no log de acesso da API (30 dias): ver LGPD-04 |
| P-05 | Contas de serviço antigas ainda autorizadas | 🟡 em andamento | 2026-12-09: a última leitura das 2 antigas foi em 22/11 (CloudTrail); a permissão de lê-las saiu de 5 políticas (simulação da IAM: negado nos 7 papéis; o que está em uso continua permitido). No Google, as 2 chaves antigas já estavam desativadas desde a troca de 22/11 | Apagar as chaves antigas no Google e os 2 parâmetros no SSM (irreversível), a partir de 2026-12-12 |
| P-06 | Bucket de backups sem a regra que recusa acesso sem TLS | ✅ resolvido em 2026-12-09 | Mesma política dos outros dois buckets (pacote infra 1) | — |
| P-07 | Rotas legadas do passe ainda aceitas por padrão | 🔲 aberto | Compatibilidade com versões antigas do site | Medir uso nos logs e desligar (SC-05) |
| P-08 | Chaves de contas de serviço de longa duração | ⚠️ aceito por ora | O Firebase Admin SDK fora do Google exige credencial; estão como SecureString com leitura mínima | Federação de identidade (sem chave) numa versão futura |
| P-10 | Erros das regras do IoT iam para um log sem alarme | ✅ resolvido em 2026-12-09 | Os 5 alarmes de erro por função viraram 1 alarme da soma de erros de todas as Lambdas (que passou a cobrir também o autorizador); a vaga foi para o alarme das regras do IoT. Total: 7 de 10 alarmes gratuitos | — |
| P-11 | Certificado da estação vale até 2049 | ⚠️ aceito | Validade longa é o padrão dos certificados emitidos pelo AWS IoT; a proteção real é poder **revogar** e trocar. Procedimento escrito: [RB-07](../operacao/runbooks/rb-07-troca-de-certificado.md) (chave gerada no PC, troca com volta automática pela OTA) | Ensaiar o RB-07 uma vez |
| P-09 | App Check desligado | ⚠️ aceito | Ligado, ele bloqueava avaliadores com VPN ou bloqueadores. O site **removeu** o App Check na 5.59.0, então religar exige reimplementar no site; na função de comandos resta só o modo `log`, que sai junto com a limpeza das rotas antigas do passe (SC-05) | Reimplementar se surgir abuso automatizado |

## 7. Como este documento é mantido

- **Quando revisar:** toda mudança que crie uma rota, um tópico MQTT, uma função, um papel IAM, um
  bucket ou uma tabela; toda mudança de quem pode fazer o quê; e uma revisão completa a cada trimestre.
- **Como:** rodar de novo o inventário só leitura da AWS, comparar com a seção 5 e atualizar o status e
  a data no topo. Uma ameaça só fica ✅ com evidência (teste, contrato ou item do inventário).
- **Onde as pendências viram trabalho:** os itens 🔲 da seção 6 estão no backlog do projeto com o mesmo
  ID e entram em versões com o processo de produção (DIAGNOSTICO, CONFIRMO e desfazer).

Veja também: [privacidade e LGPD](privacidade-lgpd.md) · [visão geral de segurança](../security.md) ·
[regras de negócio](../especificacao/regras-de-negocio.md) · [papéis e permissões](../especificacao/papeis-e-permissoes.md).
