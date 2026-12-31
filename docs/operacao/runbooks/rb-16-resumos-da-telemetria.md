# RB-16 — Resumos da telemetria atrasados, errados ou ausentes

**Quando usar:**
- o gráfico de 24 horas ou mais mostra um buraco que a tabela de leituras não tem;
- o gráfico longo voltou a ficar lento ou "cortado" (sinal de que a função de leituras caiu no caminho antigo);
- chegou o e-mail do alarme `AgroSmart-Erros-Lambdas` e a função com erro é a `AgroSmart_V5_TelemetryRollup`;
- depois de reprocessar leituras antigas ([RB-09](rb-09-reprocessar-regra-iot.md)) ou de corrigir a função de resumos.

**Falha relacionada:** [ADR 0017](../../adr/0017-fifteen-minute-rollups-for-long-charts.md) e
[plataforma de dados](../../arquitetura/plataforma-de-dados.md).

**Tempo:** 5 min para diagnosticar; 2 a 10 min para refazer os resumos. **Impacto:** nenhum na estação, na válvula ou
nas leituras. O resumo é um dado **derivado**: a leitura bruta continua inteira e o gráfico de até 6 horas não usa
resumo. Na pior hipótese o gráfico longo fica como era antes dos resumos.

## Como o sistema se protege sozinho

| Situação | O que acontece sem ninguém fazer nada |
|---|---|
| A função de resumos falha num lote | O lote é tentado de novo (até 10 vezes), dividido ao meio para isolar o registro ruim |
| O mesmo aviso chega duas vezes | Nada muda: o intervalo é recalculado da leitura bruta, dá o mesmo resultado e, desde a 5.2.0, nem é regravado |
| Um lote se perde de vez (10 tentativas ou 6 horas) | Desde a 5.2.0, o primeiro lote do dia seguinte (a partir de 00:30 UTC) confere o dia anterior inteiro contra a leitura bruta, conserta a diferença e registra `rollup_day_repaired` |
| Um resumo gravado fica ilegível | Desde a 5.2.0, o dia inteiro é refeito da leitura bruta (`rollup_item_unreadable_full_day_recompute`), em vez de regravar só o intervalo tocado |
| Leitura atrasada (fila do cartão SD) | Atualiza o intervalo do horário **da leitura**, mesmo dias depois |
| Tabela de resumos ausente, vazia ou sem permissão | A função de leituras registra `telemetry_rollup_unavailable` ou `telemetry_rollup_empty_fallback_raw` e responde pelo caminho antigo |
| Últimos 30 minutos | Sempre vêm da leitura bruta, então o resumo pode atrasar alguns minutos sem aparecer na tela |

## Passos

1. **Ver o estado** (só leitura). No AWS CloudShell, com o script do pacote de infraestrutura 6:
   `bash ~/infra6_aws_v1.sh < /dev/null`. O relatório mostra a tabela, a função, o gatilho e as permissões.
   Gatilho diferente de `Enabled`, ou "ESTADO PARCIAL": guarde o relatório e vá ao passo 4.
2. **Ver os erros da função** no CloudWatch (grupo `/aws/lambda/AgroSmart_V5_TelemetryRollup`). As linhas são JSON:
   - `rollup_recompute_failed` (nível `ERROR`): um dia de uma estação não pôde ser recalculado (o campo `error` diz o tipo);
   - `rollup_stream_batch` com `failures` maior que zero: o lote teve falha e será tentado de novo;
   - `rollup_manual_rejected`: uma chamada manual com dia ou estação inválidos;
   - `rollup_day_repaired` (nível `WARN`): a conferência diária achou diferença no dia anterior e consertou (um lote se perdeu);
   - `rollup_day_close_failed` (nível `WARN`): a conferência diária falhou e será tentada de novo em 15 minutos;
   - `rollup_stream_records_skipped` (nível `WARN`): registros com chave inválida foram ignorados;
   - nenhuma linha nos últimos 10 minutos com a estação ligada: o gatilho está parado.
3. **Refazer os resumos** (seguro, pode repetir): `bash ~/infra6_aws_v1.sh BACKFILL < /dev/null`.
   Ele percorre do primeiro dia com leitura até hoje, regrava os resumos e **confere** dois dias fechados contra a
   leitura bruta. O relatório termina com `PRONTO` e a contagem de leituras resumidas.
4. **Se o estado estiver parcial ou o gatilho não ligar:** rode o desfazer impresso no relatório da aplicação
   (`bash ~/desfazer_infra6_<data>.sh`) e aplique de novo com `CONFIRMO`. O desfazer apaga a tabela de **resumos**
   (que o `CONFIRMO` refaz inteira) e não toca na leitura bruta.
5. **Conferir na tela:** abra os gráficos em 24 h e 30 dias. A frase abaixo do gráfico deve dizer "cada um com a
   média de …"; sem essa parte, a resposta veio do caminho antigo.

## O que **não** fazer

- Não apagar nem editar itens da tabela `AgroTelemetryData_V5`: ela é a fonte de tudo.
- Não editar itens da tabela de resumos à mão: o próximo lote sobrescreve. Corrija a leitura bruta ou o código e
  rode o `BACKFILL`.
- Não desligar o *stream* da tabela bruta para "parar erros": os resumos param de atualizar e os lotes pendentes
  vencem em poucas horas. Corrigir a função e deixar o gatilho tentar de novo é o caminho.

## Depois

Anotar no registro de incidentes: horário (UTC), o que apareceu na tela, o evento de log e o que resolveu. Se a
causa foi o código da função, a correção passa por Pull Request e novo deploy com diagnóstico e confirmação
([ADR 0016](../../adr/0016-manual-deploys-with-diagnose-and-confirm.md)).
