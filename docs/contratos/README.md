# Contratos de API

Descrição formal, legível por máquina, de tudo que entra e sai do sistema:

| Arquivo | Padrão | Descreve |
|---|---|---|
| [`openapi.yaml`](openapi.yaml) | [OpenAPI 3.1](https://spec.openapis.org/oas/v3.1.0) | A API REST usada pelo site: `POST /command`, `POST /demo/claim`, `GET /telemetry` — corpos, respostas, erros e autenticação. |
| [`asyncapi.yaml`](asyncapi.yaml) | [AsyncAPI 3.0](https://www.asyncapi.com/docs/reference/specification/v3.0.0) | As mensagens MQTT da estação: telemetria, comando, confirmação (ACK), recibo e presença. |

Por que dois padrões: o OpenAPI descreve pedido e resposta (HTTP); o AsyncAPI descreve mensagens
publicadas em tópicos (MQTT), onde não existe "resposta" — a confirmação chega depois, em outro tópico.

## Como ver
- No GitHub os arquivos aparecem como texto. Para ver como documentação navegável, cole o conteúdo em
  [editor.swagger.io](https://editor.swagger.io) (OpenAPI) ou [studio.asyncapi.com](https://studio.asyncapi.com) (AsyncAPI).
- Os dois citam as regras de negócio (`RN-xxx`) da [especificação](../especificacao/regras-de-negocio.md).

## Como o CI garante que o contrato é verdadeiro
O workflow **Docs** roda a cada mudança:

1. **Formato:** `redocly lint` (OpenAPI, regras recomendadas) e o parser oficial do AsyncAPI.
2. **Contrato × código** ([`verificar_contratos.mjs`](verificar_contratos.mjs)): lê as constantes do código
   das Lambdas e do firmware e compara com o contrato — ações aceitas, limites de duração, padrões do
   `device_id`/`command_id`/passe, faixas dos ajustes, limites da consulta de telemetria, tópicos MQTT,
   versão do formato da telemetria, respostas do recibo. Se alguém mudar o código e esquecer o contrato
   (ou o contrário), o CI fica vermelho. O próprio verificador foi testado com contratos propositalmente
   errados (mudar 900 para 899, tirar uma ação, renomear um tópico): todos reprovaram.
3. **Links:** [`../verificar_links.mjs`](../verificar_links.mjs) confere todos os links internos de toda a
   documentação, inclusive as âncoras (`#secao`).
4. **Diagramas:** [`verificar_mermaid.mjs`](verificar_mermaid.mjs) passa cada bloco ` ```mermaid ` da
   documentação pelo analisador oficial do Mermaid. Um erro de sintaxe (por exemplo, `;` dentro de uma
   mensagem de diagrama de sequência) faria o GitHub mostrar um quadro de erro no lugar do desenho;
   aqui ele reprova o CI antes de chegar à página.

Rodar na sua máquina (Node.js 22):

```bash
cd docs/contratos
npm ci
npx redocly lint openapi.yaml
node verificar_contratos.mjs
node ../verificar_links.mjs ../..
node verificar_mermaid.mjs ../..
```

## O que fica fora
- A publicação interna de releases OTA (chamada direta da Lambda pelo administrador, sem HTTP).
- O aquecimento periódico das Lambdas (evento interno, sem HTTP).
- Endereços reais da API e do IoT Core: o contrato usa variáveis (`{apiId}`, `{iotEndpoint}`).
