# RB-00 — Recebi um alarme por e-mail

**Quando usar:** chegou um e-mail "ALARM" da AWS (CloudWatch) ou o aviso do orçamento mensal.
**Tempo típico:** 5 a 15 min para descobrir a causa. **Risco dos passos 1 e 2:** nenhum (só leitura).

## Os 8 alarmes e o que cada um quer dizer

| Alarme | Dispara quando | Primeira suspeita | Vá para |
|---|---|---|---|
| `AgroSmart-Erros-Lambdas` | Qualquer função (inclusive o autorizador) registrou 1 erro em 5 min | Deploy recente, credencial do Google, Firestore ou DynamoDB fora | Passo 2; se houve deploy, [RB-08](rb-08-desfazer-deploy-lambda.md) |
| `AgroSmart-V5-IoT-Regras-Erros` | Uma regra do IoT não conseguiu entregar uma mensagem da estação | Tabela indisponível, mensagem fora do formato ou permissão | [RB-09](rb-09-reprocessar-regra-iot.md) |
| `AgroSmart-Scheduler-Parado` | O agendador não rodou nenhuma vez no período | Gatilho de 1 minuto desligado ou função com erro antes de começar | Passo 2 com a função do agendador; FM-22 |
| `AgroSmart-API-5XX` | A API devolveu 5 ou mais erros de servidor | Mesmo que erros das Lambdas | Passo 2 |
| `AgroSmart-V5-APIGW-4XX-AbuseSpike` | Pico de recusas 4XX (40 ou mais) | Robô testando a API, ou o site em laço depois de uma sessão vencida | [RB-06](rb-06-limite-429.md) |
| `AgroSmart-Pico-Tokens-Recusados` | 20 ou mais tokens recusados pelo autorizador | Tokens forjados ou vencidos em massa | Passo 2 com o autorizador |
| `AgroSmart-V5-Estacao-Offline` | 15 min sem nenhuma telemetria da estação (e e-mail de OK quando volta) | Internet do local, energia ou estação travada | [RB-01](rb-01-estacao-offline.md) |
| `AgroSmart-Pico-Resgates-Demo-Recusados` | 15 ou mais resgates de passe de convidado recusados | Tentativa de adivinhar passes (já barrada pelos limites, RN-051) | Passo 2 com a SendCommand |

O **orçamento mensal** avisa quando o gasto previsto passa do limite combinado. Abuso que vira fatura
é a ameaça D-05 do [modelo de ameaças](../../seguranca/modelo-de-ameacas.md). Confira primeiro os
alarmes de 4XX e de tokens recusados.

## Passos

1. **Ver o que está em alarme agora** (CloudShell, região `us-east-2`):

   ```bash
   aws cloudwatch describe-alarms --state-value ALARM \
     --query 'MetricAlarms[].{alarme:AlarmName,desde:StateUpdatedTimestamp,motivo:StateReason}' --output table
   ```

   Se a lista vier vazia, o alarme já voltou ao normal. Mesmo assim, faça o passo 2 para saber o que foi.

2. **Ler os erros da função suspeita na última hora.** As funções escrevem logs em JSON com o campo
   `level`:

   ```bash
   FN=AgroSmart_V5_SendCommand   # troque pela função suspeita
   aws logs filter-log-events --log-group-name "/aws/lambda/$FN" \
     --start-time $(( ($(date +%s) - 3600) * 1000 )) \
     --filter-pattern '{ $.level = "ERROR" }' --query 'events[].message' --output text | head -40
   ```

   Procure o `event_name` e o horário (UTC). Os logs não trazem tokens, e-mails nem UIDs completos.

   Um erro **não tratado** (exceção, tempo esgotado) sai como texto, não como JSON. Se o filtro acima
   vier vazio mas o alarme disparou, troque o filtro por
   `--filter-pattern '?Traceback ?"Task timed out" ?"[ERROR]"'`.

3. **Decidir:**
   - **Houve deploy nas últimas horas?** O caminho mais rápido é voltar o código anterior
     ([RB-08](rb-08-desfazer-deploy-lambda.md)) e investigar com calma depois.
   - **Erro de acesso ao Firestore** (`PermissionDenied`, `Unauthenticated`, falha ao ler o parâmetro
     da credencial): a credencial do Google pode ter sido trocada ou revogada (FM-23). Não gere uma
     credencial nova às pressas; confira primeiro qual parâmetro cada função usa.
   - **Pico de recusas** sem erros de servidor: os limites estão funcionando. Siga o
     [RB-06](rb-06-limite-429.md) só se uma pessoa legítima estiver sendo barrada.

4. **Conferir a estação**, se o alarme for das funções de ACK ou de presença: com essas funções falhando,
   a estação guarda os ACKs e reenvia sozinha (FM-20), e nenhuma válvula depende disso.

## Depois

- Anote o horário (UTC), o alarme, a causa e o que foi feito.
- Se o alarme não ajudou a achar a causa, ajuste o texto deste runbook.
