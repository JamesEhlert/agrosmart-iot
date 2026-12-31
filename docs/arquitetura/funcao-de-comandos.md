# Função de comandos (`AgroSmart_V5_SendCommand`)

**Versão do documento:** 1.0 · **Escrito para a função 5.43.0** · **Data:** 2026-12-10

> **Revisão de 2026-12-25.** A estrutura descrita aqui (raiz de composição, 8 módulos sem estado, invólucros) continua
> valendo; a versão que está no ar fica na [política de versões](../versionamento.md). As contagens de linhas das
> seções 1 e 3 são as da 5.43.0: em 25/12/2026 (função 5.47.0) o arquivo principal tinha 3.567 linhas e os módulos
> 1.526, porque entraram regras novas (validade curta do LIGAR, recusa com a estação offline, proteção do passe).

A função de comandos é a única porta por onde um clique no site vira uma ação na válvula. Ela também
cuida dos passes de convidado e da publicação de atualizações (OTA). É uma Lambda em Python 3.11,
chamada pelo API Gateway depois do autorizador.

Este documento mostra como ela ficou depois da refatoração em módulos ([ADR 0009](../adr/0009-composition-root-for-the-command-function.md),
[estudo de caso 4](../estudos-de-caso.md#4-dividir-4100-linhas-em-produção-provando-que-nada-mudou)):
o que cada parte faz, como uma chamada atravessa as partes e o que ainda falta.

---

## 1. Em números

| | Antes (até 5.40.0) | Hoje (5.43.0) |
|---|---|---|
| Arquivos | 1 arquivo | 1 arquivo principal + 8 módulos |
| Linhas | ~4.100 num arquivo só | 3.306 no principal (245 são invólucros) + 1.490 nos módulos |
| Funções fora do principal | 0 | 50, todas sem estado e sem acesso à rede |
| Testes que protegem | 93 de caracterização | 92 de caracterização e de guarda + 41 de unidade |
| Nome, rota, handler, papel IAM e variáveis | — | **iguais**: para a AWS continua sendo a mesma função |

A divisão foi feita em duas ondas, cada uma publicada separadamente com versão imutável, script de
desfazer e 0 erros na hora seguinte:
- **onda (a), 5.41.0:** 19 funções puras;
- **onda (b), 5.42.0:** 30 funções que dependiam de configuração, agora recebida por parâmetro.

## 2. O mapa

```mermaid
flowchart TB
    API["API Gateway<br/>(depois do autorizador)"] --> H
    EB["EventBridge<br/>aquecimento a cada 5 min"] --> H
    subgraph principal["Arquivo principal: raiz de composição"]
        H["lambda_handler<br/>roteia e orquestra"]
        CFG["Ambiente e constantes<br/>lidos uma vez"]
        CLI["Clientes: DynamoDB, IoT, S3,<br/>SSM, Firestore, Firebase Auth"]
        PASS["Passes de convidado<br/>gerar, revogar, resgatar"]
        RES["Reserva atômica do comando<br/>transação no Firestore"]
        VAL["Validação e montagem<br/>do comando MQTT"]
        INV["Invólucros: injetam configuração<br/>e clientes nos módulos"]
    end
    subgraph pacote["Pacote sendcommand/: sem estado, sem rede"]
        M1["respostas<br/>CORS e JSON"]
        M2["requisicao<br/>evento HTTP, IP, HMAC"]
        M3["limites<br/>pedidos por minuto"]
        M4["regras<br/>autoria e identidade"]
        M5["comandos<br/>tópicos e idempotência"]
        M6["ota<br/>versão e assinatura"]
        M7["demo_view<br/>visão do convidado"]
        M8["ambiente<br/>leitura de variáveis"]
    end
    H --> VAL & PASS & RES
    H --> INV
    INV --> M1 & M2 & M3 & M4 & M5 & M6 & M7
    CFG --> M8
    RES --> CLI
    PASS --> CLI
    H -->|publica| IOT["AWS IoT Core<br/>tópico da estação"]
```

**A regra que organiza tudo:** só o arquivo principal lê o ambiente, cria clientes e fala com a rede.
Os módulos só recebem valores e devolvem valores. Por isso cada módulo pode ser testado sozinho, sem
AWS e sem Firebase, e uma prova automática consegue dizer que o comportamento não mudou.

## 3. Os módulos

| Módulo | Linhas | O que faz | Regras de negócio | Funções |
|---|---:|---|---|---|
| [`respostas.py`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/respostas.py) | 146 | Origem permitida (CORS), resposta JSON padronizada, leitura do corpo do pedido com limite de tamanho | RN-010 | `_resolve_cors_origin`, `_build_cors_headers`, `build_response`, `parse_json_body` |
| [`requisicao.py`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/requisicao.py) | 121 | Lê o evento HTTP (método, cabeçalhos, IP de origem); transforma o IP em pseudônimo (HMAC com chave secreta desde a 5.43.0); mensagens de limite | LGPD (O5) | `_get_http_method`, `_get_headers`, `_extract_source_ip`, `_sha256_ip`, `_hmac_ip`, `_hash_rate_subject`, `_rate_limited_message`, `parse_int`, `_command_id_from_idempotency_key` |
| [`limites.py`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/limites.py) | 370 | Janelas de 60 s por pessoa e por estação, tentativas de resgate por IP, cotas do convidado e o "balde" de LIGAR da estação; se o DynamoDB falhar, um limite em memória assume | RN-006, RN-007, RN-051, RN-052 | 11 funções, de `_rate_window` a `_check_command_rate_limits` |
| [`regras.py`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/regras.py) | 147 | Identidade e autoria: rota de resgate, resumo da sessão do convidado, quem é o autor de um `command_id`, trava contra resgate em dobro | RN-003, RN-050 | 8 funções |
| [`comandos.py`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/comandos.py) | 121 | Prefixos reservados, conflito de idempotência, trava da válvula, tópicos MQTT da estação, código do passe com entropia alta | RN-001 a RN-004 | `_has_reserved_client_cmd_prefix`, `_has_idempotency_metadata_conflict`, `_is_valve_lock_still_active`, `build_topics`, `_generate_high_entropy_demo_code` |
| [`ota.py`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/ota.py) | 391 | Versão no formato X.Y.Z, assinatura ECDSA conferida no servidor, artefato no S3 com link temporário, estação pronta para atualizar | RN-080 a RN-082 | 8 funções |
| [`demo_view.py`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/demo_view.py) | 133 | O que o convidado pode ver da estação, com coordenadas arredondadas | RN-054 | `_coarsen_coordinate`, `_build_sanitized_demo_view_doc` |
| [`ambiente.py`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/ambiente.py) | 61 | Leitura defensiva de variáveis: número inválido ou ausente vira o padrão, nunca um erro | — | `_env_int`, `_env_flag_default_true`, `_env_bool_default_true` |

As regras que valem para todo o pacote (o que um módulo pode importar, por que não tem estado, como
um teste de guarda reprova uma dependência escondida) estão no
[README do pacote](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/README.md).

## 4. O que ficou no arquivo principal

| Parte | Linhas | Por que ficou |
|---|---:|---|
| Log estruturado em JSON com tempo decorrido por pedido | ~60 | Usa variável de contexto do pedido (estado) |
| Configuração e constantes | ~145 | É a raiz: só aqui se lê o ambiente. O contrato da API é conferido contra estas constantes |
| Clientes da AWS e do Firebase | ~60 | Conexões criadas uma vez e reaproveitadas entre chamadas |
| Chave do HMAC do IP (SSM) | ~120 | Lê um segredo; a conta em si está em `requisicao.py` |
| Passes de convidado (gerar, revogar, resgatar) | ~620 | Transações no Firestore e chamadas ao Firebase Auth |
| Reserva atômica do comando | ~410 | Transação no Firestore: o coração da idempotência |
| Validação e montagem do comando MQTT | ~220 | Junta as regras dos módulos com a configuração |
| `lambda_handler` | ~600 | O roteiro de cada chamada (seção 5) |
| Invólucros dos módulos | 245 | Repassam configuração e clientes; 29 funções de uma linha útil cada |
| Aquecimento | ~25 | Responde ao EventBridge sem executar comando nenhum |

## 5. Como uma chamada atravessa a função

### Rotas

| Entrada | Quem chama | O que faz |
|---|---|---|
| `{"agrosmart_warmup": true}` | EventBridge, a cada 5 min | Prepara o Firestore e a chave do HMAC e responde `{"warmup": "ok"}`. Nunca executa comando. O corpo de um pedido da internet chega como texto em `body`, então a internet não alcança este caminho |
| Publicação de OTA | Só a própria conta AWS (IAM), pelo CloudShell | Registra uma versão assinada para a estação poder atualizar |
| `OPTIONS` | Navegador | Responde ao CORS |
| `POST /demo/claim` | Convidado, sem login Google | Resgata um passe (limite por IP, uso único) |
| `POST /command` | Titular ou convidado logado | Gera ou revoga passe (titular) ou envia `on`, `off`, `config`, `ota` |

### O caminho de um LIGAR

```mermaid
sequenceDiagram
    autonumber
    participant S as Site
    participant G as API Gateway
    participant H as lambda_handler
    participant M as Módulos
    participant F as Firestore
    participant D as DynamoDB
    participant I as AWS IoT Core
    S->>G: POST /command (token, command_id, on, 300 s)
    G->>H: pedido já autenticado pelo autorizador
    H->>M: respostas.parse_json_body e requisicao (método, cabeçalhos)
    H->>H: validate_and_build_command (ação, duração, estação)
    H->>M: limites._check_command_rate_limits
    M->>D: janela de 60 s (escrita condicional atômica)
    D-->>M: dentro do limite
    H->>F: transação: dono da estação, trava da válvula, reserva do command_id
    F-->>H: reservado (ou o mesmo resultado, se for repetição)
    H->>M: comandos.build_topics
    H->>I: publica no tópico da estação (com nova tentativa)
    I-->>H: publicado
    H-->>S: 200 (enviado, aguardando a confirmação da estação)
```

Cada passo pode encerrar a chamada com uma resposta clara, sem efeito colateral nos passos seguintes:
- pedido inválido: **400**;
- sem login: **401**;
- sem permissão na estação: **403**;
- estação que não existe: **404**;
- conflito (o mesmo `command_id` com dados diferentes, ou a válvula presa a outro comando): **409**;
- acima do limite: **429**, com o tempo de espera;
- Firestore ou IoT fora do ar: **503** com `Retry-After` e `reason: dependency_unavailable`, sem efeito pela metade
  (desde a 5.48.0 isso vale também para DESLIGAR e configuração, que antes respondiam 403);
- falha ao publicar: se a nuvem **recusou** o pedido, a reserva da válvula é solta na hora; se a entrega ficou
  incerta (tempo esgotado, erro interno), a reserva fica até vencer e o mesmo `command_id` pode ser repetido.

A confirmação de que a válvula abriu **não** passa por aqui: vem da estação para a função de ACK
([ADR 0002](../adr/0002-idempotent-commands-with-durable-ack.md)).

## 6. A raiz de composição em 10 linhas

```python
# sendcommand/limites.py: o corpo é o mesmo de antes; o que vinha do arquivo principal chega por nome
def _user_command_limit(action, is_demo, *, USER_CMD_PER_MIN_DEMO, USER_CMD_PER_MIN_OWNER, USER_OFF_FLOOD_FACTOR):
    ...

# arquivo principal: invólucro com o mesmo nome e a mesma assinatura de antes
def _user_command_limit(action, is_demo):
    return _limites._user_command_limit(
        action, is_demo,
        USER_CMD_PER_MIN_DEMO=USER_CMD_PER_MIN_DEMO, USER_CMD_PER_MIN_OWNER=USER_CMD_PER_MIN_OWNER,
        USER_OFF_FLOOD_FACTOR=USER_OFF_FLOOD_FACTOR,
    )
```

**Por que assim, e não com a configuração dentro de cada módulo:**
- os testes trocam cerca de 30 nomes do arquivo principal (um cliente falso no lugar do DynamoDB, por
  exemplo). O invólucro lê o nome na hora da chamada, então a troca continua valendo;
- os testes recarregam o principal com variáveis de ambiente diferentes, e um módulo só é carregado
  uma vez por processo;
- injeção de dependência sem framework: um lugar monta, o resto só usa.

## 7. Empacotamento e publicação

- **Pacote:** um ZIP com o arquivo principal e a pasta `sendcommand/`, sem `__pycache__`. A
  impressão digital do pacote (manifesto) dá o mesmo resultado no Windows, no Linux e na AWS. A
  publicação no repositório público só é aceita se o manifesto for igual ao que está no ar.
- **Deploy:** diagnóstico só de leitura → backup do código no ar → **versão imutável antes** → troca →
  teste de fumaça (aquecimento com o Firestore e CORS) → **versão imutável depois**. Se a fumaça falhar,
  o script volta sozinho para a versão anterior. Hoje existem as versões `:1` (5.40.0), `:2` (5.41.0),
  `:3` (5.42.0) e `:4` (5.43.0).
- **Camada:** as bibliotecas (Firebase Admin, `cryptography`…) vêm da camada
  [`agrosmart-py311-libs`](../../cloud/aws/layers/agrosmart-py311-libs/requirements.txt), vigiada pelo
  Dependabot.

## 8. Os testes que protegem a função

| Conjunto | Quantos | O que garante |
|---|---:|---|
| Caracterização ([`cloud/aws/tests/caracterizacao/`](../../cloud/aws/tests/caracterizacao/)) | 57 | O comportamento de cada rota é o mesmo de antes da refatoração: respostas, gravações e publicações |
| Guarda do pacote ([`test_sendcommand_modulos.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_modulos.py)) | 35 | Módulos sem estado, sem importar rede, sem dependência escondida; cada invólucro com o mesmo nome e assinatura |
| Limites ([`test_rate_limit_v540.py`](../../cloud/aws/tests/test_rate_limit_v540.py)) | 17 | 30/min, 12/min, 6 ajustes por estação, DESLIGAR só barrado em inundação, plano B em memória |
| HMAC do IP ([`test_ip_hmac_v543.py`](../../cloud/aws/tests/test_ip_hmac_v543.py)) | 13 | Pseudônimo com chave; sem chave, cai para SHA-256 com aviso; o IP nunca aparece |
| OTA ([`test_ota_robustez_v539.py`](../../cloud/aws/tests/test_ota_robustez_v539.py)) | 11 | Só oferece atualização com a estação pronta; pedido sem resposta não fica pendente |

Todos rodam no CI a cada mudança (workflow **Cloud functions**).

## 9. O que ainda falta (e o que eu recomendo)

| Item | O que é | Recomendação |
|---|---|---|
| **Onda (c)** | Mover os passes de convidado (~620 linhas), a reserva atômica (~410) e partes do handler para módulos, com os clientes injetados | **Não agora.** O que sobrou é justamente o que fala com o Firestore em transação: dividir aumenta o risco em produção e ganha pouco. Fazer só junto com uma mudança de comportamento nessas partes |
| **SC-05** | Rotas antigas de resgate de passe pelo `POST /command`, ainda ligadas por padrão | **Próximo passo de verdade:** medir o uso real nos logs e, sem uso, desligar e depois apagar. Diminui a superfície de ataque e o arquivo encolhe sozinho |
| **Código do App Check** | Verificação desligada por decisão de projeto (`APPCHECK_MODE=off`) | Apagar junto com o SC-05 |
| **SC-04** | A função tem 3.000 MB configurados e usa no máximo 162 MB | Medir o tempo de resposta com 1.024 MB antes de fixar (a CPU da Lambda cai junto com a memória) |
| **Python 3.13** | O runtime 3.11 deixa de receber atualização em 30/06/2027 | Migrar com a mesma rede de testes, junto com as outras funções |

---

Relacionados: [arquitetura (arc42)](README.md) · [contratos da API](../contratos/README.md) ·
[regras de negócio](../especificacao/regras-de-negocio.md) · [modelo de ameaças](../seguranca/modelo-de-ameacas.md)
