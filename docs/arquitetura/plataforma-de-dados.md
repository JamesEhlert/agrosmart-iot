# Plataforma de dados: onde estamos e o plano da V6

Este documento conta, em linguagem simples, como o AgroSmart trata os dados dos sensores hoje, o que foi
feito na V5 para os gráficos de meses e anos ficarem leves, e o que está planejado para a próxima geração
(V6): engenharia de dados em camadas (bronze, prata e ouro), painéis de BI e ciência de dados.

**O que é fato e o que é plano:** as seções 1 a 4 descrevem código que existe neste repositório, com teste.
A seção 5 em diante é **plano**: nada dela está implementado, e cada fase diz o que precisa provar antes
de ser considerada pronta.

---

## 1. O problema, em números

A estação mede solo, ar, luz, chuva, UV e pressão e manda uma **leitura** para a nuvem:
- na bancada, uma a cada 30 segundos: **2.880 por dia**, cerca de **1.050.000 por ano**;
- no jardim, uma a cada 15 minutos: 96 por dia.

Cada leitura vira um item na tabela `AgroTelemetryData_V5` (DynamoDB) e nunca é apagada. Para desenhar um
gráfico, a função de leituras buscava as leituras **brutas** do período e ficava com 1 a cada N:

| Período pedido | Leituras lidas no banco | O que acontecia |
|---|---|---|
| 24 horas | cerca de 2.900 | funcionava, lendo 16 vezes mais do que mostrava |
| 7 dias | cerca de 20.000 | passava do limite de 6.000 e o gráfico vinha **cortado** |
| 30 dias ou 1 ano | 86.000 a 1.050.000 | impossível numa consulta |

E ficar com "1 a cada N" tem um defeito pior que a lentidão: um pico de 30 segundos (a rega, uma rajada de
sol) pode simplesmente não estar entre os pontos escolhidos.

## 2. O que a V5 faz: resumos de 15 minutos

A ideia é a mesma de um extrato bancário mensal: os lançamentos continuam guardados, mas para olhar o ano
você lê os totais do mês. Aqui o "total" é o **resumo de 15 minutos**: para cada sensor, quantas leituras
houve no intervalo, a **média**, a **mínima** e a **máxima**.

```mermaid
flowchart LR
  E["Estação<br/>1 leitura a cada 30 s ou 15 min"] -- MQTT --> I["AWS IoT Core"]
  I -- regra --> B[("Leitura bruta<br/>AgroTelemetryData_V5<br/>nunca apagada")]
  B -- "stream: só as chaves<br/>de cada gravação" --> R["Função de resumos<br/>TelemetryRollup"]
  R -- "relê o intervalo<br/>e recalcula" --> B
  R -- "1 item por estação por dia<br/>96 intervalos de 15 min" --> S[("Resumos<br/>AgroTelemetryRollup_V5")]
  S -- "dias fechados" --> G["Função de leituras<br/>GET /telemetry?agg=auto"]
  B -- "últimos 30 min" --> G
  G -- "até 400 pontos<br/>média + mín + máx" --> W["Site: gráficos de<br/>6 h, 24 h, 7 d, 30 d, 1 ano"]
```

Como funciona, passo a passo:
1. A leitura chega e é gravada na tabela bruta, como sempre.
2. O DynamoDB avisa a função de resumos **quais** leituras foram gravadas (só as chaves: estação e horário).
3. A função descobre quais intervalos de 15 minutos foram tocados, **relê as leituras brutas daqueles
   intervalos e recalcula** o resumo. Não soma em cima do que já havia.
4. O resumo do dia inteiro (96 intervalos) fica num único item, compactado: cerca de 3 KB por dia e
   1 MB por ano por estação.
5. Quando o site pede um gráfico, a função de leituras lê os resumos dos dias do período e **só os últimos
   30 minutos** da tabela bruta (a parte que o resumo pode ainda não ter). Ela escolhe o tamanho de cada
   ponto para caber em até 400 pontos e alinha os pontos ao fuso da estação.

| Período | Tamanho de cada ponto | Itens lidos antes | Itens lidos agora |
|---|---|---|---|
| 24 horas | 15 min | ~2.900 | 2 resumos + a ponta |
| 7 dias | 30 min | cortado em 6.000 | 8 resumos + a ponta |
| 30 dias | 2 horas | impossível | 31 resumos + a ponta |
| 1 ano | 1 dia | impossível | 366 resumos + a ponta |

### Garantias (cada uma tem teste)

| Garantia | Por quê |
|---|---|
| A leitura bruta nunca é alterada nem apagada | A função de resumos só tem permissão de **ler** a tabela bruta |
| Repetir não estraga | Recalcular o intervalo dá o mesmo resultado se o aviso chegar duas vezes |
| Leitura atrasada entra no lugar certo | Depois de horas sem internet, a estação despeja a fila do cartão; cada leitura atualiza o intervalo do **horário dela** |
| Dado inválido não contamina a média | Solo com falha, ar com o sensor fora, pressão fora da faixa e relógio errado ficam de fora, com a **mesma regra** nas duas funções (um teste compara) |
| O pico não some | Cada ponto leva a mínima e a máxima reais do intervalo, e o resumo da tela usa esses extremos |
| Se o resumo faltar, o gráfico não quebra | Tabela ausente, vazia ou sem permissão: a função volta ao caminho antigo e registra um aviso |
| O resumo é descartável | Pode ser apagado e refeito da leitura bruta (`backfill`); `verify` prova que um dia gravado é igual ao recalculado |
| Convidado vê o mesmo gráfico, com os mesmos limites | Mesma conferência de posse da estação, mesmo limite de pedidos e a mesma lista fechada de campos |

A decisão, as alternativas descartadas e as referências estão no
[ADR 0017](../adr/0017-fifteen-minute-rollups-for-long-charts.md).

## 3. Como projetos parecidos resolvem

A V5 não inventou nada aqui; ela aplica, no tamanho de um jardim, o que sistemas maiores fazem:

| Projeto | O que faz | O que aproveitamos |
|---|---|---|
| [Home Assistant](https://contributors.home-assistant.io/data/reference/statistics/) (automação residencial) | Guarda estados brutos e estatísticas de 5 min por poucos dias, e estatísticas por hora (média, mínima, máxima) para sempre | Média + mínima + máxima por intervalo; gráfico longo lê só as estatísticas |
| [Thanos](https://thanos.io/tip/components/compact.md/) (métricas Prometheus em escala) | Compacta em 5 min e 1 h guardando contagem, soma, mínima e máxima; mantém o bruto para o "zoom" | Guardar contagem junto da média permite juntar intervalos sem errar a média |
| [TimescaleDB](https://www.tigerdata.com/blog/real-time-analytics-for-time-series-continuous-aggregates) (*continuous aggregates*) | Agregados materializados + a ponta recente lida do bruto na hora da consulta | A ponta dos últimos 30 minutos vem da leitura bruta |
| [ThingsBoard](https://thingsboard.io/docs/user-guide/time-window/) (plataforma IoT) | O painel pede "função de agregação + intervalo + máximo de pontos" | O servidor escolhe o intervalo para caber no máximo de pontos |
| [AWS: agregações com DynamoDB Streams](https://aws.amazon.com/blogs/database/build-aggregations-for-amazon-dynamodb-tables-using-amazon-dynamodb-streams/) | Uma função lê o *stream* da tabela e mantém a tabela agregada | O gatilho; no lugar de somar, **recalculamos** (a soma conta duas vezes quando um aviso se repete) |

## 4. Onde isso já encosta no modelo em camadas

O modelo "medalhão" separa os dados em três camadas. A V5 já tem um pedaço de cada uma, sem ainda ter a
plataforma:

| Camada | Ideia | O que a V5 já tem | O que falta |
|---|---|---|---|
| **Bronze** | o dado como chegou, imutável | leitura bruta no DynamoDB; cópia no cartão SD da estação; histórico de comandos e eventos no Firestore | arquivo barato e durável fora do banco de operação; esquema versionado por arquivo |
| **Prata** | dado limpo, validado e padronizado | resumos de 15 min com regras de validade testadas; contador sem buracos (`telemetry_seq`) que prova "nada perdido, nada repetido" | calibração aplicada, fusos e unidades num só lugar; testes de qualidade rodando sozinhos |
| **Ouro** | números prontos para decidir | resumo do dia em cada item de resumo; consumo de água por dia (`water_daily`) com água usada e água poupada | modelo dimensional, métricas agronômicas, painel de BI |

## 5. Plano da V6 (não implementado)

A V6 é a próxima geração do sistema. O plano de dados dela parte de uma regra: **o banco que opera a
válvula não é o banco que responde perguntas de análise.** Cada fase abaixo só começa depois da anterior
provar o que promete.

```mermaid
flowchart TB
  subgraph Operacao["Operação (o que já existe)"]
    DDB[("DynamoDB<br/>leituras")]
    FS[("Firestore<br/>comandos · eventos · água")]
  end
  subgraph Lago["Lago de dados (plano)"]
    BR["Bronze<br/>arquivos como chegaram<br/>Parquet por estação e dia"]
    PR["Prata<br/>limpo, validado,<br/>calibrado, sem duplicata"]
    OU["Ouro<br/>fatos e dimensões<br/>métricas do jardim"]
  end
  DDB -- "exportação diária" --> BR
  FS -- "exportação diária<br/>sem dado pessoal" --> BR
  BR -- "testes de qualidade" --> PR
  PR -- "modelo dimensional" --> OU
  OU --> BI["Painel de BI"]
  OU --> DS["Ciência de dados<br/>previsão · anomalia · recomendação"]
  DS -. "só sugere;<br/>nunca abre a válvula" .-> SITE["Site"]
```

| Fase | O que entrega | Como se prova | Depende de |
|---|---|---|---|
| **D0. Contrato de dados** | Esquema versionado de cada evento (leitura, comando, rega, pulo de rega), com unidade, faixa válida e dono | Teste no CI recusa evento fora do contrato | (base de tudo) |
| **D1. Bronze** | Exportação diária das leituras e dos eventos para arquivos colunares (Parquet), particionados por estação e dia, imutáveis | Contagem do arquivo = contagem do banco; `telemetry_seq` sem buracos por dia | D0 |
| **D2. Prata** | Limpeza e padronização: validade, deduplicação, calibração do solo aplicada, UTC + fuso da estação, unidades | Testes de qualidade por lote (completude, faixa, frescor, unicidade) com relatório | D1 |
| **D3. Ouro** | Modelo dimensional: fatos de rega, rega evitada, consumo diário e telemetria por hora; dimensões de estação, agenda, tempo e calibração (com histórico de mudanças) | Totais do ouro conferem com os do painel de operação | D2 |
| **D4. BI** | Painel de leitura: água usada e poupada, horas de solo seco, regas evitadas por chuva, saúde da estação | Cada número do painel aponta a consulta que o gera | D3 |
| **D5. Ciência de dados** | 1) detecção de anomalia simples (sensor travado, vazamento); 2) previsão da umidade do solo; 3) recomendação de duração e horário de rega com evapotranspiração | Avaliação fora de linha contra semanas reais antes de aparecer na tela; a recomendação **nunca** aciona a válvula sozinha | D3 |
| **D6. Governança** | Retenção por camada, expiração da leitura bruta **depois** de arquivada, catálogo, linhagem, custo por consulta | Restauração de um dia a partir do bronze; nenhuma coluna pessoal fora da operação | D1 |

### Princípios do plano

- **Custo perto de zero e sem servidor ligado:** arquivos em armazenamento barato e consulta sob demanda
  (por exemplo, Parquet consultado por um motor SQL sem servidor ou por DuckDB num notebook). Nada de
  *cluster* para um jardim.
- **Privacidade desde a exportação:** nenhuma camada analítica recebe identificador de usuário, e-mail,
  IP ou coordenada exata. O que identifica é a estação, por um apelido.
- **Segurança física fora do caminho:** dado analítico e modelo só **sugerem**. Quem decide abrir a
  válvula continua sendo a regra simples e auditável da estação e do agendador.
- **Reprocessável:** cada camada pode ser apagada e refeita da anterior, como já é verdade para os
  resumos da V5.
- **Evento com motivo em código:** toda decisão automática (regou, pulou por chuva, pulou por solo
  úmido) registra um código estável, para virar número sem interpretar texto.

### Decisões em aberto (de propósito)

| Pergunta | Opções em estudo | O que vai decidir |
|---|---|---|
| Onde ficam os arquivos e quem consulta | armazenamento de objetos + motor SQL sem servidor; ou arquivos + DuckDB | custo por consulta com 1 ano de dados reais; simplicidade de operar sozinho |
| Formato de tabela | Parquet puro particionado; ou Apache Iceberg | necessidade real de corrigir dados antigos e de evoluir esquema |
| Transformações | SQL versionado com testes (estilo dbt); ou Python puro | quem vai manter e quanto os testes de qualidade ficam legíveis |
| Painel | ferramenta de BI de mercado; ou página do próprio site lendo o ouro | o que comunica melhor num portfólio sem custo fixo |
| Granularidade fina | manter 15 min; ou acrescentar 1 min e "por rega" | perguntas que os 15 min não respondem depois de uma estação no jardim |

## 6. O que a V5 deixa de fora, e por quê

- **Apagar leitura bruta antiga.** Só faz sentido depois de existir o arquivo bronze (fase D1). Hoje a
  bruta é a única cópia completa na nuvem.
- **Outros intervalos além de 15 min.** O gráfico de até 6 horas já lê a leitura bruta e mostra tudo.
- **Alarme próprio para resumo atrasado.** A falha da função já cai no alarme geral das funções; um
  alarme de atraso do *stream* fica registrado como melhoria.
- **Resumo dos eventos de rega.** O consumo de água por dia já é um resumo; os fatos de rega são da fase D3.

## 7. Onde ver o código e as provas

| O quê | Onde |
|---|---|
| Função de resumos | [`AgroSmart_V5_TelemetryRollup.py`](../../cloud/aws/lambdas/AgroSmart_V5_TelemetryRollup/AgroSmart_V5_TelemetryRollup.py) |
| Leitura com resumos (`agg=auto`) | [`AgroSmart_V5_GetTelemetry.py`](../../cloud/aws/lambdas/AgroSmart_V5_GetTelemetry/AgroSmart_V5_GetTelemetry.py) |
| Testes da função de resumos (validade, repetição, atraso, trava, formato) | [`test_telemetry_rollup_v500.py`](../../cloud/aws/tests/test_telemetry_rollup_v500.py) |
| Testes da leitura (resumo + ponta, fuso, convidado, queda para o caminho antigo, mesma regra nas duas funções) | [`test_get_telemetry_v531.py`](../../cloud/aws/tests/test_get_telemetry_v531.py) |
| Regras do gráfico no site | [`chartAgg.ts`](../../apps/web/src/features/telemetry/model/chartAgg.ts) e [`web_586.test.ts`](../../apps/web/src/test/web_586.test.ts) |
| Contrato da API | [`openapi.yaml`](../contratos/openapi.yaml) (`GET /telemetry`, parâmetros `agg` e `tz`) |
| Tabela e retenção | [modelo de dados](../especificacao/modelo-de-dados.md) |
| Operação | [RB-16: resumos da telemetria](../operacao/runbooks/rb-16-resumos-da-telemetria.md) |
