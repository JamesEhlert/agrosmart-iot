# Especificação do sistema

O que o AgroSmart faz, quem pode fazer o quê e onde cada dado mora. É a referência para quem vai
avaliar, manter ou testar o sistema. Cada regra aponta para o código que a garante e para o teste que
a prova.

| Documento | Responde |
|---|---|
| [Regras de negócio](regras-de-negocio.md) | Como o sistema decide: válvula, agendas, chuva, segurança física, convidado, histórico, OTA. |
| [Papéis e permissões](papeis-e-permissoes.md) | Quem pode fazer o quê, e onde isso é conferido. |
| [Máquinas de estado e relógios](maquinas-de-estado.md) | O que um comando, a válvula e uma atualização podem ser, o que os faz mudar e todos os prazos. |
| [Modelo de dados](modelo-de-dados.md) | Coleções, tabelas, campos, ciclo de vida dos comandos, retenção. |
| [Glossário](glossario.md) | O significado dos termos usados no projeto. |

Contratos legíveis por máquina: [API REST (OpenAPI) e mensagens MQTT (AsyncAPI)](../contratos/),
conferidos contra o código no CI.

Modos de falha e reação do sistema (FMEA) e runbooks de operação: [`docs/operacao/`](../operacao/README.md).
Visão de arquitetura no modelo arc42, com diagramas C4: [`docs/arquitetura/`](../arquitetura/README.md).
Mapa de toda a documentação: [`docs/README.md`](../README.md).

**Convenções**
- Documentação em português; nomes de código, campos e tópicos ficam como estão no código.
- Esta pasta é mantida junto com o código ("docs as code"): uma mudança de regra atualiza o documento
  no mesmo Pull Request.
- Diagramas em Mermaid, que o GitHub desenha direto na página.
