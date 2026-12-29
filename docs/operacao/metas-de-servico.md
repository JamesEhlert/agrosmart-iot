# Metas de serviço e relatório do mês

"Está funcionando bem?" precisa de um número, combinado antes de olhar o resultado. Esse número chama-se **SLO** (*service
level objective*, meta de nível de serviço). O AgroSmart tem quatro, conferidas uma vez por mês por um script que só lê.

## As metas

| Meta | Alvo no mês | O que conta como falha |
|---|---|---|
| Comando confirmado | 99 % em até 5 s | A estação não respondeu, ou respondeu depois de 5 s. Vale para comandos do site e das agendas |
| Leituras gravadas | 99,9 % | Falta um número de série entre duas leituras gravadas |
| API no ar | 99,5 % | O servidor respondeu com erro 5XX |
| Segurança da válvula | **zero casos** | Válvula aberta além do pedido ou de 900 s, ou aberta sem um registro que explique |

As três primeiras aceitam falhas, porque a internet de uma casa falha. O quanto elas aceitam é o **orçamento de erro**: com 400
comandos no mês e meta de 99 %, até 4 podem falhar. Se as falhas passarem disso, consertar vem antes de criar função nova.

A quarta não tem porcentagem de propósito. Uma válvula que ficou aberta uma vez em mil regas daria 99,9 %, um número bonito
para um jardim alagado. Por isso ela é contada caso a caso e nunca entra em média.

## Como cada número é medido

**Comando confirmado.** Tempo entre o servidor registrar o comando e registrar a resposta da estação, os dois pelo relógio do
servidor. Para LIGAR, a resposta é "abriu" ou "recusei"; para os outros, "terminou". Uma recusa conta como confirmação: a
pessoa soube o que aconteceu. Atualização de firmware fica fora, porque leva minutos.

**Leituras gravadas.** Cada leitura leva um número de série. Se a tabela tem a 100 e a 103, faltam duas. Num reinício a estação
pula até 10 números de propósito, para nunca repetir um; esse pulo não é contado como perda.

**API no ar.** Pedidos e erros contados pelo próprio API Gateway.

**Segurança da válvula.** São duas fontes que não dependem uma da outra: o registro de cada comando, no Firestore, e o estado
da válvula que vai em cada leitura, no DynamoDB. O relatório cruza as duas. Uma abertura que a telemetria viu e que nenhum
comando, agenda, botão ou rega de emergência explica aparece como caso, com a hora.

O relatório traz ainda três idades na hora da coleta: último contato da estação, leitura mais nova e tamanho da fila no cartão.
Separadas, elas mostram onde a corrente parou.

## O que estes números não enxergam

- **Água de verdade.** O estado da válvula é o que a placa mandou o relé fazer. Um relé colado ou um cano rompido só aparece com
  um sensor de vazão, que ainda não existe.
- **Falha antes da API.** Se o DNS ou a internet de quem usa cair, o pedido nem chega e não é contado. A [vigia do
  site](../../tools/qa/vigia_site.py) cobre parte disso, de fora.
- **Leitura que nunca nasceu.** Estação desligada não perde leitura, ela não faz. O relatório mostra esse tempo à parte.
- **Até 10 leituras perdidas junto com um reinício**, porque se confundem com o pulo de propósito.
- **Abertura curta entre duas leituras.** Com leitura a cada 15 minutos, uma rega de 1 minuto pode não aparecer na telemetria.
  Nesse caso só o registro do comando a conta.
- **Mês com menos de 20 eventos** sai como "poucos dados", sem porcentagem.

## Como gerar

O [script](../../tools/qa/slo_mensal.py) roda em cada nuvem e depois junta as partes. Troque o mês e o nome da estação:

```bash
# AWS CloudShell
python3 -I slo_mensal.py aws --mes 2026-12 --estacao NOME-DA-ESTACAO
# Google Cloud Shell
python3 -I slo_mensal.py google --mes 2026-12 --estacao NOME-DA-ESTACAO
# em qualquer computador, com os dois arquivos .json na mesma pasta
python3 -I slo_mensal.py juntar slo_2026-12_aws.json slo_2026-12_google.json
```

Ele só faz consultas: qualquer outra chamada é recusada pelo próprio código. Um mês de leituras a cada 30 s custa menos de um
centavo de dólar para consultar.

## Exemplo com dados inventados

<!-- exemplo:inicio -->
```markdown
# Metas de serviço: 2026-11

Estação `ESTACAO-1`. Coleta: AWS 2026-12-01 01:00:00Z, Google 2026-12-01 01:00:00Z.

| Meta | Alvo | Resultado | Falhas usadas do que o mês permitia | Situação |
|---|---|---|---|---|
| Comando confirmado em até 5 s | 99,00 % | 99,50 % | 2 de 4 | ✅ cumprida |
| Leituras gravadas, sem buraco | 99,90 % | 99,99 % | 2 de 86 | ✅ cumprida |
| API respondeu sem erro do servidor | 99,50 % | 99,94 % | 3 de 26 | ✅ cumprida |
| Segurança da válvula | 0 casos | 0 | nenhuma é permitida | ✅ cumprida |

## Segurança da válvula

- Ficou aberta além do pedido ou do teto de 900 s: 0 pelo registro do comando, 0 pela telemetria.
- Abriu com um comando que o sistema não criou: 0.
- Aberta na telemetria sem nenhum registro que explique: 0.
- Regas terminadas sem duração provada: 0. Não contam como violação, mas também não provam que correu bem.

## Comandos

Metade foi confirmada em até 1,6 s; 95 % em até 2,2 s. Atualizações de firmware ficam fora desta conta. Em andamento na coleta: 0.

| Criado (UTC) | Comando | Ação | Origem | Confirmação | Estado |
|---|---|---|---|---|---|
| 2026-11-09 08:00:00Z | `exemplo-120` | on | manual | nunca | pending |
| 2026-11-21 20:00:00Z | `exemplo-300` | on | manual | 7,4 s | done |

## Leituras

86398 gravadas, 2 faltando, 0 repetidas, 0 sem número de série.
- faltam 2 depois de 2026-11-14 21:19:30Z

## API

5210 pedidos, 3 com erro do servidor (5XX).
- 2026-11-09: 3

## Idade dos dados na hora da coleta

- Último contato da estação: 2 min
- Leitura mais nova gravada no mês: 0 min antes do fim da janela
- Fila guardada no cartão, segundo essa leitura: 0 bytes
```
<!-- exemplo:fim -->

## O que fazer com o resultado

| Resultado | Próximo passo |
|---|---|
| Qualquer caso na segurança da válvula | Desligar as agendas, olhar a instalação e abrir um registro de incidente no mesmo dia |
| Comando fora da meta | [RB-01](runbooks/rb-01-estacao-offline.md): quase sempre a estação estava sem internet na hora |
| Leitura faltando | [RB-04](runbooks/rb-04-cartao-sd.md) e [RB-09](runbooks/rb-09-reprocessar-regra-iot.md) |
| API com erro | [RB-00](runbooks/rb-00-alarme-recebido.md), com o dia que o relatório aponta |
| Tudo cumprido por três meses | Apertar a meta mais folgada, ou espaçar o relatório |
