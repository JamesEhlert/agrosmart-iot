# RB-00 — Recebi um alarme por e-mail

**Quando usar:** chegou um e-mail "ALARM" da AWS (CloudWatch) ou o aviso do orçamento mensal.
**Tempo típico:** 5 a 15 min para descobrir a causa. **Risco dos passos 1 e 2:** nenhum (só leitura).

## Os 9 alarmes e o que cada um quer dizer

| Alarme | Dispara quando | Primeira suspeita | Vá para |
|---|---|---|---|
| `AgroSmart-Erros-Lambdas` | Qualquer função (inclusive o autorizador) registrou 1 erro em 5 min | Deploy recente, credencial do Google, Firestore ou DynamoDB fora. **Esperado em todo deploy de Lambda:** o teste de borda "token falso" faz o autorizador recusar o token, e a AWS conta isso como 1 erro (OBS-AUTH-NOISE-01); se o log do autorizador mostra só `authorizer_token_rejected` no horário do deploy, não há nada a fazer. A partir do autorizador 5.34.0, os eventos que pedem ação são outros dois: `authorizer_dependency_unavailable` (as chaves públicas do Google não responderam; a API devolve 500 e o site pede para tentar de novo; costuma passar sozinho, e se durar mais de 15 min confira o estado do Firebase) e `authorizer_internal_error` (defeito do código: desfazer o deploy) | Passo 2; se houve deploy, [RB-08](rb-08-desfazer-deploy-lambda.md) |
| `AgroSmart-V5-IoT-Regras-Erros` | Uma regra do IoT não conseguiu entregar uma mensagem da estação | Tabela indisponível, mensagem fora do formato ou permissão | [RB-09](rb-09-reprocessar-regra-iot.md) |
| `AgroSmart-Scheduler-Parado` | O agendador não rodou nenhuma vez no período | Gatilho de 1 minuto desligado ou função com erro antes de começar | Passo 2 com a função do agendador; FM-22 |
| `AgroSmart-API-5XX` | A API devolveu 5 ou mais erros de servidor | Mesmo que erros das Lambdas | Passo 2 |
| `AgroSmart-V5-APIGW-4XX-AbuseSpike` | Pico de recusas 4XX (40 ou mais) | Robô testando a API, ou o site em laço depois de uma sessão vencida | [RB-06](rb-06-limite-429.md) |
| `AgroSmart-Pico-Tokens-Recusados` | 20 ou mais tokens recusados pelo autorizador | Tokens forjados ou vencidos em massa | Passo 2 com o autorizador |
| `AgroSmart-V5-Estacao-Offline` | 15 min sem nenhuma telemetria da estação (e e-mail de OK quando volta) | Internet do local, energia ou estação travada | [RB-01](rb-01-estacao-offline.md) |
| `AgroSmart-Pico-Resgates-Demo-Recusados` | 15 ou mais resgates de passe de convidado recusados | Tentativa de adivinhar passes (já barrada pelos limites, RN-051) | Passo 2 com a SendCommand |
| `AgroSmart-V5-Avisos-Silenciosos` | Uma função tratou uma falha e terminou com "sucesso" (ex.: rega agendada que não foi publicada, proteção caindo para o modo de emergência). E-mail de OK 5 min depois | Agendador sem tempo ou sem publicar no IoT; tabela de limites fora; chave de segurança desligada | Passo 2b |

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

   **2b. Alarme `AgroSmart-V5-Avisos-Silenciosos`.** Ele soma linhas de log de eventos escolhidos: 11 eventos em
   4 funções (agendador, ACK, comandos e leituras) desde a primeira versão e, depois que a segunda versão do
   pacote for aplicada, 17 eventos em 7 funções (entram presença, resumos e autorizador), com um padrão próprio
   em cada função. Para saber qual evento foi, filtre cada função pelo padrão do filtro de métrica
   `AgroSmart-V5-AvisosSilenciosos` do grupo de log dela (função sem filtro é pulada):

   ```bash
   for FN in AgroSmart_Scheduler_Logic AgroSmart_V5_AckToFirestore AgroSmart_V5_SendCommand AgroSmart_V5_GetTelemetry \
             AgroSmart_V5_PresenceToFirestore AgroSmart_V5_TelemetryRollup AgroSmart_Firebase_Authorizer; do
     echo "== $FN"
     P=$(aws logs describe-metric-filters --log-group-name "/aws/lambda/$FN" \
         --filter-name-prefix AgroSmart-V5-AvisosSilenciosos --query 'metricFilters[0].filterPattern' --output text)
     [ -z "$P" ] || [ "$P" = "None" ] && { echo "(sem filtro neste grupo)"; continue; }
     aws logs filter-log-events --log-group-name "/aws/lambda/$FN" \
       --start-time $(( ($(date +%s) - 3600) * 1000 )) --filter-pattern "$P" \
       --query 'events[].message' --output text | head -20
   done
   ```

   | `event_name` | O que quer dizer | O que fazer |
   |---|---|---|
   | `scheduler_cycle_had_errors` | Uma ou mais agendas do minuto falharam (inclusive ao publicar no IoT) | Procure `schedule_publish_error` ou `schedule_item_processing_failed` no mesmo minuto; a rega não saiu: regue pelo site se precisar |
   | `scheduler_tick_time_budget_exhausted` | O ciclo ficou sem tempo e parou no meio | As agendas restantes daquele minuto não saíram; veja a duração do ciclo e o Firestore |
   | `scheduler_tick_limit_reached` | Mais de 50 agendas no mesmo minuto | Espalhe os horários (SCH-01) |
   | `unacked_command_sweep_failed`, `ota_stale_sweep_failed` | A varredura de comandos ou OTA sem resposta falhou | Comandos podem ficar "pendentes" na tela; confira o Firestore |
   | `ack_local_events_rate_limited`, `ack_unregistered_rate_limited` | A estação mandou eventos demais e alguns não foram gravados no histórico | Veja o botão físico e o firmware; o estado da válvula continua certo |
   | `cmd_rate_limit_fallback_ram`, `demo_rate_limit_fallback_ram` | A tabela de limites falhou e os limites passaram a valer só na memória da função | Confira a tabela `AgroSmart_RateLimit_V5` (DynamoDB) |
   | `ip_hmac_key_unavailable` | A chave que protege o IP nos limites não foi lida | Confira o parâmetro da chave no SSM (sem imprimir o valor) |
   | `security_flag_disabled` | A conferência de dono da estação está desligada de propósito | Se não foi você, volte `ENFORCE_DEVICE_OWNERSHIP` para `true` na configuração da função na hora (FLAG-01) |
   | `config_env_invalid` (segunda versão) | Uma variável numérica da função tem valor inválido ou fora da faixa; a função segue com o valor padrão | A linha traz o nome da variável (nunca o valor): corrija na configuração da função |
   | `presence_unknown_device_ignored` (segunda versão) | Uma estação com certificado válido, mas sem cadastro, tentou marcar presença; nada foi gravado | Se é uma estação nova, termine o cadastro; se não reconhece o `device_id`, revogue o certificado dela |
   | `rollup_day_repaired`, `rollup_day_close_failed` (segunda versão) | A conferência diária dos resumos achou diferença no dia anterior e consertou, ou não conseguiu rodar | Consertado: os gráficos já estão certos, mas um lote de leituras se perdeu no caminho (veja os erros da função de resumos). Falhou: ela tenta de novo sozinha; se repetir, [RB-16](rb-16-resumos-da-telemetria.md) |
   | `authorizer_dependency_unavailable`, `authorizer_internal_error` (segunda versão) | O autorizador não conseguiu conferir o login (chaves do Google fora do ar ou configuração faltando) ou falhou no próprio código; o site mostra "tente de novo" | Fora do ar por minutos: esperar. Depois de um deploy: voltar o código ([RB-08](rb-08-desfazer-deploy-lambda.md)). Não é token recusado, que tem alarme próprio |

   Uma linha com `"agrosmart_teste": true` é o teste do próprio alarme (TA-38) e pode ser ignorada.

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
