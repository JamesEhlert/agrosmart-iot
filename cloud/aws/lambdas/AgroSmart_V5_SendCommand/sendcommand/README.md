# `sendcommand/` — módulos da Lambda SendCommand

> Visão geral com diagramas (mapa dos módulos, caminho de um LIGAR, testes e o que falta):
> [`docs/arquitetura/funcao-de-comandos.md`](../../../../../docs/arquitetura/funcao-de-comandos.md).

A função `AgroSmart_V5_SendCommand` era um arquivo único de ~4.100 linhas. O CODE-01 divide esse arquivo
em módulos **dentro da mesma Lambda**: mesmo nome, mesmo handler (`lambda_function.lambda_handler`),
mesma rota, mesmo papel IAM e mesmas variáveis.

Não vira várias Lambdas. Isso exigiria rotas, permissões e aquecimento novos, com mais risco em
produção e pouco ganho.

| Módulo | Conteúdo | Desde |
|---|---|---|
| `ambiente.py` | Leitura defensiva de variáveis de ambiente | v5.41.0 (onda a) |
| `regras.py` | Regras puras de identidade e autoria: rota de resgate, *hash* da sessão do convidado, autoria de `command_id`, trava de resgate | v5.41.0 (onda a) |
| `requisicao.py` | Leitura do evento HTTP (método, cabeçalhos, IP de origem), *hashes* para limites, conversões; desde a v5.43.0, o HMAC do IP (`_hmac_ip`, chave recebida por parâmetro); desde a v5.48.0, a classificação dos erros (`_publish_was_rejected`, `_publish_error_is_transient`, `_is_dependency_error`) e o nome reservado do Firestore (`_is_firestore_reserved_id`) | v5.41.0 (onda a) |
| `limites.py` | Limites de pedidos: janela por pessoa e por estação, tentativas de resgate por IP, cotas do convidado, balde de LIGAR da estação (RN-006, RN-007, RN-051, RN-052) | v5.42.0 (onda b) |
| `ota.py` | Versão, assinatura ECDSA conferida no servidor, artefato no S3 com link temporário, prontidão da estação (RN-080 a RN-082) | v5.42.0 (onda b) |
| `comandos.py` | Prefixos reservados, conflito de idempotência, trava da válvula, tópicos MQTT, código do passe | v5.42.0 (onda b) |
| `respostas.py` | CORS por lista de origens, resposta JSON padronizada, leitura do corpo do pedido (RN-010) | v5.42.0 (onda b) |
| `demo_view.py` | Visão reduzida da estação para o convidado, com coordenadas arredondadas (RN-054) | v5.42.0 (onda b) |

O arquivo principal ficou com o que **liga as peças**:
- leitura do ambiente e constantes;
- clientes da AWS e do Firebase, e a chave do HMAC do IP (lida do SSM, v5.43.0);
- log;
- App Check;
- passes de convidado e reserva atômica do comando no Firestore;
- validação do comando;
- handler.

## Como um módulo recebe o que precisa (onda b)

Cada função tem o **mesmo corpo** que tinha no arquivo principal. O que ela usava de lá chega como
**parâmetro só-nome** (*keyword-only*), com o mesmo nome:
- configuração lida do ambiente;
- clientes da AWS;
- outras funções;
- o log.

```python
# sendcommand/limites.py
def _user_command_limit(
    action: str,
    is_demo: bool,
    *,
    USER_CMD_PER_MIN_DEMO,
    USER_CMD_PER_MIN_OWNER,
    USER_OFF_FLOOD_FACTOR,
) -> int:
    ...  # mesmo corpo da v5.41.0

# arquivo principal: invólucro de mesmo nome e mesma assinatura, que só repassa
def _user_command_limit(action: str, is_demo: bool) -> int:
    return _limites._user_command_limit(
        action, is_demo,
        USER_CMD_PER_MIN_DEMO=USER_CMD_PER_MIN_DEMO, USER_CMD_PER_MIN_OWNER=USER_CMD_PER_MIN_OWNER,
        USER_OFF_FLOOD_FACTOR=USER_OFF_FLOOD_FACTOR,
    )
```

O arquivo principal é a **raiz de composição**: só ele lê o ambiente, cria clientes e decide o que
cada peça recebe.

**Por que não mover a configuração junto:**

1. **Os testes trocam ~30 nomes do principal** (`mod.ddb_client = falso`). Uma função que vivesse em outro
   módulo lendo o próprio global não veria a troca. O invólucro lê o global do principal na hora da
   chamada, então a troca continua valendo.
2. **Os testes recarregam o principal com variáveis de ambiente diferentes** (`DEMO_COORD_DECIMALS`,
   `LEGACY_CLAIM_ON_COMMAND`…). Um módulo do pacote é carregado uma vez só por processo. Se ele lesse o
   ambiente, a segunda carga continuaria com o valor da primeira.
3. **O contrato da API é conferido contra as constantes do arquivo principal**
   (`docs/contratos/verificar_contratos.mjs`). Elas ficam onde estão.

## Regras do pacote (conferidas por `tests/caracterizacao/test_sendcommand_modulos.py`)

1. **Importações:** no nível do módulo, só a biblioteca padrão e o próprio pacote. Nunca o arquivo
   principal, boto3, Firebase ou Google. Dentro de uma função é permitido importar biblioteca que não
   fala com a rede (`cryptography` na conferência da assinatura).
2. **Sem estado:** o módulo só tem docstring, importações e funções.
3. **Sem dependência escondida:** uma função só usa parâmetros, importações do módulo, outras funções
   do mesmo módulo e nomes embutidos do Python.
4. **Mesmo nome no principal:** todo nome do pacote existe lá.
   - Ou é o mesmo objeto (reexportado).
   - Ou é um invólucro com os mesmos parâmetros, que só faz
     `return _<modulo>.<nome>(<parâmetros>, NOME=NOME, ...)`.
5. **Prova a cada onda:** comparação por AST com a versão anterior (`tools/refatoracao/provar_onda_b.py`,
   no repositório privado). Ela confirma:
   - o corpo de cada função movida é idêntico;
   - os parâmetros injetados são exatamente os nomes que a função usava;
   - os invólucros só repassam;
   - o resto do arquivo é igual.

   As suítes de unidade e de caracterização passam sem mudar nenhum teste de comportamento.

**Na AWS**, o pacote é um ZIP com `lambda_function.py` (o arquivo principal, renomeado) e a pasta
`sendcommand/`. O deploy é feito pelo script do CloudShell, com DIAGNOSTICO, CONFIRMO e desfazer.

## Próxima onda (c), ainda não feita

As partes grandes que falam com o Firestore usam de 7 a 16 nomes do principal cada uma:
- passes de convidado;
- reserva atômica do comando;
- validação do comando;
- publicação do OTA.

Para elas, o plano é um objeto de dependências explícito, em vez de dezenas de parâmetros. Como isso
muda o corpo das funções, a prova deixa de ser "AST idêntica" e passa a ser só a das suítes de
caracterização.
