# Quanto custa rodar o AgroSmart

**Resposta curta:** uma estação custa **centavos de dólar por mês**. Cem estações custariam cerca de **US$ 10 por mês** com a
leitura de campo (15 min) e cerca de **US$ 83** com a leitura de bancada (30 s). O que mais pesa é guardar o histórico para
sempre; processar pedidos e regar custam pouco.

São estimativas em dólar, sem imposto. As contas estão em [`tools/qa/custos.py`](../../tools/qa/custos.py): o script multiplica o
que o código gera (mensagens, gravações, chamadas) pelo preço de cada serviço, e um teste reprova se esta página ficar
diferente dele.

## As tabelas

<!-- custos:inicio -->
**Leitura a cada 30 s (bancada), US$ por mês:**

| Serviço | 1 estação | 10 estações | 100 estações |
|---|---:|---:|---:|
| IoT Core (conexão, mensagens e regras) | 0,13 | 1,28 | 12,80 |
| DynamoDB (gravar, ler e guardar 12 meses) | 0,13 | 1,28 | 38,11 |
| DynamoDB (cópia contínua, PITR) | 0,25 | 2,52 | 25,21 |
| Lambda | 0 | 0 | 2,78 |
| API Gateway | 0,01 | 0,13 | 1,32 |
| Logs do CloudWatch | 0 | 0 | 0,06 |
| Firestore | 0 | 0 | 3,00 |
| S3 (trilha de auditoria) | 0,13 | 0,13 | 0,13 |
| **Total** | **0,65** | **5,35** | **83,42** |
| Por estação | 0,65 | 0,53 | 0,83 |

**Leitura a cada 15 min (jardim), US$ por mês:**

| Serviço | 1 estação | 10 estações | 100 estações |
|---|---:|---:|---:|
| IoT Core (conexão, mensagens e regras) | 0,02 | 0,19 | 1,94 |
| DynamoDB (gravar, ler e guardar 12 meses) | 0,01 | 0,10 | 1,03 |
| DynamoDB (cópia contínua, PITR) | 0,01 | 0,08 | 0,84 |
| Lambda | 0 | 0 | 1,46 |
| API Gateway | 0,01 | 0,13 | 1,32 |
| Logs do CloudWatch | 0 | 0 | 0 |
| Firestore | 0 | 0 | 3,00 |
| S3 (trilha de auditoria) | 0,13 | 0,13 | 0,13 |
| **Total** | **0,18** | **0,64** | **9,73** |
| Por estação | 0,18 | 0,06 | 0,10 |
<!-- custos:fim -->

## A conta bate com a fatura?

Na ordem de grandeza, sim. A fatura da AWS em dezembro de 2026, com uma estação lendo a cada 30 s, ficou em torno de
**US$ 0,51 com imposto**. O script dá US$ 0,65 sem imposto, mas supõe 12 meses de histórico guardado, e a tabela ainda não
tem isso. A comparação é com o total: a fatura não foi conferida serviço por serviço contra o script.

## O que está suposto

| Suposição | Valor | Por quê |
|---|---|---|
| Idade do histórico | 12 meses | A leitura bruta não tem prazo para ser apagada: a conta cresce a cada mês |
| Tamanho da leitura gravada | 1,2 KB | Acima de 1 KB o DynamoDB cobra a gravação em dobro |
| Site aberto | 1 h por dia por estação | O Monitor consulta a leitura mais nova a cada 30 s |
| Comandos | 6 por dia por estação | Agendas e botão |
| Duração das funções | 0,1 a 0,5 s | **Estimada, não medida.** Só pesa acima da parte gratuita |
| Preço do Firestore | o da primeira região da página do Google | O banco fica na multirregião `nam5`, que pode custar mais; **não conferido**. Só pesa acima da parte gratuita, na coluna de 100 estações |
| Cópias do Firestore | fora das tabelas | A volta por ponto no tempo e o backup diário não têm parte gratuita, mas o banco é pequeno: o backup custa US$ 0,03 por GiB por mês |
| IoT Core | sem parte gratuita | A do IoT só vale no primeiro ano da conta |

Preços: lista pública da AWS para a região `us-east-2` e página do Firestore, lidas em 28/12/2026. Ficam fora o domínio, a
internet da casa, a energia e as peças da estação.

## O que os números ensinam

1. **O intervalo da leitura é o maior botão de custo.** Passar de 30 s para 15 min corta mais de 85 % da conta de cem estações.
   O solo muda devagar: para irrigar, 15 min bastam.
2. **Guardar custa mais que processar.** Com leitura de 30 s, mais da metade da conta de cem estações é armazenamento e cópia
   contínua do histórico bruto. Os [resumos de 15 min](../arquitetura/plataforma-de-dados.md) já atendem os gráficos longos, então
   o próximo passo natural é dar prazo de validade à leitura bruta.
3. **O agendador roda uma vez por minuto com 1 ou 100 estações.** O que cresce com a frota são as leituras no Firestore que ele faz.

## O que quebra antes do custo

Com cem estações, o limite não seria o dinheiro. Estes pontos do código foram dimensionados para poucas estações:

| Limite de hoje | Efeito acima dele | Onde |
|---|---|---|
| 25 estações por varredura | Comando sem resposta das demais não é marcado como "sem confirmação", e a trava de uma atualização parada não é solta. Nada avisa | `UNACKED_MAX_DEVICES`, no agendador |
| 50 agendas no mesmo minuto | As demais podem não rodar: a consulta do minuto seguinte, última chance delas, pode trazer as mesmas 50. O log avisa | `MAX_SCHEDULES_PER_TICK`, no agendador |
| 200 estações na descoberta de fusos | Fuso usado só pelas demais é ignorado. O log avisa | `TZ_MAX_DEVICES`, no agendador |
| Leitura de todas as estações a cada minuto | Com cem estações, passa da parte gratuita do Firestore (50 mil leituras por dia) | `TZ_OFFSET_CACHE_TTL_SEC`, no agendador |
| Previsão do tempo gratuita | A Open-Meteo só permite uso **não comercial** no plano grátis. Vender o serviço exige o plano pago | [Termos da Open-Meteo](https://open-meteo.com/en/pricing) |

Os quatro primeiros têm valor configurável na função; subir os dois primeiros não resolve sozinho, porque a função tem 60 s
por execução. O caminho para muitas estações é dividir o trabalho por estação numa fila.

## Quem vigia

Um orçamento de US$ 1 por mês avisa por e-mail, e o [RB-14](runbooks/rb-14-estouro-do-orcamento.md) diz o que fazer quando ele
dispara. Os [limites por pessoa e por rota](runbooks/rb-06-limite-429.md) impedem que um abuso vire fatura.
