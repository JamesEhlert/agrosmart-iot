# RB-09 — Reprocessar mensagens que uma regra do IoT perdeu

**Quando usar:** disparou o alarme `AgroSmart-V5-IoT-Regras-Erros`.
**Falha relacionada:** FM-19 nos [modos de falha](../modos-de-falha.md).

## Como funciona

As três regras do AWS IoT Core levam as mensagens da estação ao destino:

| Regra | Mensagem | Destino | Precisa reprocessar? |
|---|---|---|---|
| `AgroSmart_V5_To_DynamoDB` | Telemetria (leituras) | Tabela `AgroTelemetryData_V5` | **Sim.** A estação já deu a leitura como entregue e não envia de novo |
| `AgroSmart_V5_AckToLambda` | Confirmações (ACK) | Função `AgroSmart_V5_AckToFirestore` | **Não.** Sem recibo, a estação reenvia sozinha por ~2 h ([ADR 0002](../../adr/0002-idempotent-commands-with-durable-ack.md)) |
| `AgroSmart_V5_PresenceToFirestore` | Presença (online/offline) | Função `AgroSmart_V5_PresenceToFirestore` | **Não.** A estação republica a cada 5 min |

Quando a regra não consegue entregar, a **ação de erro** dela grava no grupo de logs
`/aws/iot/agrosmart-v5-rule-errors` (retenção de 30 dias):

- o nome da regra;
- o tópico;
- o motivo da falha;
- a **mensagem original**, em base64, no campo `base64OriginalPayload`.

Um filtro conta cada registro, e o alarme avisa no primeiro.

Atenção: a ação de erro cobre a falha **ao entregar** a mensagem. Se a função de ACK recebe a mensagem e
depois falha lá dentro, isso aparece no alarme de erros das Lambdas, não aqui. Esse caso é coberto pelo
reenvio da estação.

## Passos

1. **Baixar os registros do período** (CloudShell, só leitura). O arquivo fica no seu CloudShell; apague
   no fim.

   ```bash
   aws logs filter-log-events --log-group-name /aws/iot/agrosmart-v5-rule-errors \
     --start-time $(( ($(date +%s) - 86400) * 1000 )) \
     --query 'events[].message' --output json > ~/erros_regras_$(date -u +%Y%m%dT%H%M%SZ).json
   ```

2. **Resumir sem abrir o conteúdo** (regra, motivo e quantidade):

   ```bash
   python3 - ~/erros_regras_*.json <<'EOF'
   import json, sys, collections
   c = collections.Counter()
   for caminho in sys.argv[1:]:
       for m in json.load(open(caminho)):
           e = json.loads(m)
           motivo = (e.get("failures") or [{}])[0].get("errorMessage", "?")[:120]
           c[(e.get("ruleName"), motivo)] += 1
   for (regra, motivo), n in c.most_common():
       print(n, regra, motivo)
   EOF
   ```

3. **Corrigir a causa antes de reprocessar.** Reprocessar com a causa ainda presente só gera novos
   erros.

   | Motivo típico | Causa | Correção |
   |---|---|---|
   | `ProvisionedThroughputExceeded`, `Throttling` | Pico na tabela | Passa sozinho; reprocesse depois |
   | `AccessDenied` | O papel da regra perdeu a permissão | Volte a permissão (o inventário da conta mostra a anterior) |
   | `ValidationException` | Mensagem fora do formato da tabela (chave ausente, tipo errado) | Defeito no firmware: corrigir lá. Estas mensagens **não** se reprocessam sem ajuste |
   | Função não encontrada ou sem permissão de invocação | Política de recurso da função alterada | Volte a política (o pacote infra 1 guardou o estado anterior) |

4. **Reprocessar a telemetria**, só da regra `AgroSmart_V5_To_DynamoDB`. Para cada registro:
   1. decodifique o `base64OriginalPayload`;
   2. confira que o `device_id` da mensagem é igual ao do tópico (`agrosmart/v5/<DEVICE_ID>/telemetry`),
      como a própria regra exige;
   3. acrescente o campo `mqtt_topic` com o tópico, como a regra faz;
   4. grave na tabela com a condição "**só se ainda não existir**" (`attribute_not_exists(device_id)`).
      A chave é `device_id` + `timestamp`, então repetir o reprocessamento não duplica nem sobrescreve
      nada.

   Isso é uma escrita em produção: segue o método DIAGNOSTICO/CONFIRMO.
   - O DIAGNOSTICO lista quantas leituras seriam gravadas e quantas já existem.
   - O CONFIRMO grava e salva um relatório.

   O script desse passo **ainda não existe** e está no backlog. Até lá, peça que ele seja gerado no
   primeiro caso real, com estes quatro pontos como especificação.
5. **ACK e presença:** não reprocesse à mão. Confira só que a causa foi resolvida e que os comandos
   recentes têm ACK, ou aparecem como "sem confirmação" quando a estação desistiu depois de ~2 h
   (RN-009).

## Conferir

- No gráfico do período, as leituras reprocessadas aparecem. O `telemetry_seq` segue sem saltos.
- O alarme volta a OK no período seguinte sem falhas.
- Apague os arquivos baixados no passo 1 (`rm ~/erros_regras_*.json`): eles têm leituras da estação.
