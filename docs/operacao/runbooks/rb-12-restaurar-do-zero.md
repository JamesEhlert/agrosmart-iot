# RB-12 — Restaurar o sistema do zero

**Quando usar:**
- uma tabela, o Firestore ou uma função foi apagada ou corrompida;
- a conta inteira da AWS ou do Google se perdeu;
- uma vez por semestre, como **ensaio** (numa cópia, sem tocar no que está no ar).

**Falha relacionada:** perda de dados ou de conta; complementa os [modos de falha](../modos-de-falha.md), que tratam das falhas
do dia a dia. Se a causa foi invasão, faça **antes** o [RB-11](rb-11-conta-comprometida.md): restaurar com o invasor dentro é trabalho perdido.

**Estado deste runbook:** escrito em 2026-12-28 a partir do código, dos scripts e da documentação oficial. **Ainda não foi
ensaiado por inteiro.** Tempo de volta (RTO) e perda máxima de dados (RPO) são **metas**, não medidas: 1 dia e 24 h.

## O que existe para restaurar

| Peça | De onde volta | O que se perde |
|---|---|---|
| Código, regras, contratos, documentação | Git (GitHub e a cópia do computador) | Nada que foi enviado |
| Site | Versão anterior no Hosting, ou build da tag `web-v…` | Nada |
| Lambdas | Versão imutável na AWS; pacote no CloudShell; build da tag | Nada |
| Leituras (`AgroTelemetryData_V5`) | Recuperação por ponto no tempo (PITR), de 1 a 35 dias conforme a configuração | O que a estação mandou depois do ponto escolhido |
| Resumos de 15 min | **Refeitos** a partir das leituras ([RB-16](rb-16-resumos-da-telemetria.md)) | Nada |
| Limites de pedidos | Tabela vazia serve | Nada: os contadores duram minutos |
| Firestore (estação, agendas, comandos, histórico) | Volta por ponto no tempo (PITR), a qualquer minuto dos últimos 7 dias; ou backup diário, guardado 7 dias | Com a PITR, até 1 minuto; com o backup diário, até 24 h |
| Infraestrutura (regras do IoT, API, alarmes, papéis) | Scripts do repositório privado | Tempo |
| Certificado da estação e chave do firmware | Cópia offline do titular ([RB-07](rb-07-troca-de-certificado.md), [RB-10](rb-10-chave-do-ota.md)) | Sem a cópia, a volta passa pelo cabo USB |
| Estação | Continua regando e guardando leituras no cartão | Nada enquanto o cartão tiver espaço |

## Passo 0: conferir hoje se dá para voltar (só leitura)

```bash
# AWS CloudShell
for t in AgroTelemetryData_V5 AgroTelemetryRollup_V5; do
  aws dynamodb describe-continuous-backups --table-name "$t" \
    --query 'ContinuousBackupsDescription.PointInTimeRecoveryDescription' --output table
done
```

```bash
# Google Cloud Shell
gcloud firestore databases describe --database='(default)' \
  --format='value(pointInTimeRecoveryEnablement,deleteProtectionState,locationId)'
gcloud firestore backups schedules list --database='(default)'
gcloud firestore backups list --format='table(name,database,state)'
```

O esperado no Firestore: PITR e proteção contra apagar o banco ligadas, um agendamento diário e cópias com estado `READY`. A PITR
e a proteção foram conferidas em 2026-12-29, dia em que o backup diário foi ligado; a primeira cópia ficou pronta em 2026-12-30.
Se um dia não houver nem PITR nem backup, **esta é a primeira coisa a corrigir**, e não há runbook que substitua.

## Duas regras que valem para toda restauração

1. **Restaurar sempre ao lado, nunca por cima.** O DynamoDB e o Firestore só restauram para uma tabela ou um banco **novo**.
   Compare com o que está no ar antes de trocar qualquer coisa.
2. **Comando restaurado nunca é reenviado.** Um pedido de ligar a válvula de ontem não vale hoje. O que volta do backup é
   história; a água só abre com um pedido novo.

## Passos

### 1. Parar o que pode agir sozinho

1. Anote a hora em UTC e escolha o **ponto de volta**: o último minuto em que tudo estava certo.
2. Desligue o gatilho do agendador (EventBridge → regra do agendador → Desabilitar). Dado restaurado com agenda ativa
   regaria sem ninguém conferir.
3. Deixe a estação ligada: sem nuvem ela fecha a válvula, guarda as leituras no cartão e entrega depois.

### 2. Leituras (DynamoDB)

**A tabela sumiu:** restaure com o **nome original**, que está livre. Assim a regra do IoT e as funções a encontram sem mudar nada.

**A tabela existe, mas tem dado errado:** restaure com outro nome, compare e **copie só o que falta**. Não troque o nome
usado pela regra do IoT.

```bash
aws dynamodb restore-table-to-point-in-time \
  --source-table-name AgroTelemetryData_V5 --target-table-name AgroTelemetryData_V5_volta \
  --restore-date-time 2027-01-15T12:00:00Z
aws dynamodb describe-table --table-name AgroTelemetryData_V5_volta --query 'Table.[TableStatus,ItemCount]'
```

A tabela restaurada **não** traz estas configurações, que precisam ser refeitas
([documentação da AWS](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/pointintimerecovery_restores.html)):

- fluxo (*stream*), que alimenta a função de resumos, e a ligação dele com a função;
- PITR e proteção contra exclusão;
- TTL, etiquetas, alarmes e permissões que citem a tabela.

Depois, refaça os resumos ([RB-16](rb-16-resumos-da-telemetria.md)).

### 3. Firestore

Erro de menos de 7 dias (documento apagado ou gravado errado): comece pela [volta por ponto no
tempo](https://firebase.google.com/docs/firestore/use-pitr), que perde menos. O backup diário abaixo serve quando ela não
alcança.

1. Restaure para um banco **novo** ([documentação do Google](https://docs.cloud.google.com/firestore/docs/backups)):

   ```bash
   gcloud firestore databases restore \
     --source-backup='projects/agrosmart-v5/locations/<REGIÃO>/backups/<ID_DO_BACKUP>' \
     --destination-database='volta-20270115'
   gcloud firestore operations list --database='volta-20270115'
   ```

   As regras de segurança e o TTL **não** vêm no backup. Banco novo sem regra publicada fica fechado para o site, e é assim
   que deve ficar enquanto você confere.
2. O sistema lê o banco `(default)`. Copie do banco restaurado só as coleções que faltam, nesta ordem e com estes cuidados:

   | Documento | Como volta |
   |---|---|
   | `users`, `devices/{id}` | Como estava, menos `state` e `ota_status` |
   | `devices/{id}.state` | **Não copiar.** A estação conta o estado de verdade na próxima confirmação |
   | `ota_status`, `available_ota` | **Não copiar.** Publicar de novo, se for o caso |
   | `schedules` | Com `enabled: false`. O titular liga uma por uma depois de conferir |
   | `commands` | Só para consulta. `pending` e `started` entram como `unconfirmed` |
   | `history`, `ack_events` | Como estavam |
   | `private/demo_auth` | **Não copiar.** Passe antigo não vale; gere outro |

3. Publique as regras do repositório e rode os testes delas antes de abrir o site.

### 4. Funções, API, regras do IoT e alarmes

1. Só o código: volte pela versão imutável ([RB-08](rb-08-desfazer-deploy-lambda.md)).
2. Conta nova: siga os pacotes do repositório privado na ordem (tabelas → papéis → parâmetros → funções → API → regras do
   IoT → alarmes). Os **segredos** são recriados, nunca copiados: conta de serviço do Google, chave do HMAC, certificado da estação.
3. O endereço da API muda numa conta nova: gere o site de novo com o endereço novo e ajuste a CSP.

### 5. Estação

Na mesma conta, nada a fazer. Em conta nova, o endereço do IoT e o certificado mudam: grave pelo cabo USB
([RB-13](rb-13-trocar-a-placa-no-campo.md)), porque uma atualização remota precisa da conta antiga.

### 6. Religar

1. Site no ar, regras conferidas, um login de titular e **um DESLIGAR** (é seguro e prova o caminho inteiro).
2. Com alguém olhando a instalação, um LIGAR de 10 s.
3. Ligar as agendas uma por uma, e só então o gatilho do agendador.

## Conferir

- O `telemetry_seq` continua do ponto em que parou, e as leituras guardadas no cartão chegaram.
- Nenhum comando antigo apareceu como executado depois da volta.
- Os 9 alarmes existem e estão em OK; o orçamento tem e-mail confirmado.
- PITR, proteção contra exclusão e fluxo ligados na tabela restaurada (passo 0 de novo).
- Anote o **tempo real** de cada etapa e a **última leitura recuperada**: são o RTO e o RPO de verdade, e substituem as metas
  do topo.

## Ensaio (uma vez por semestre)

Restaure com nome novo, confira a contagem, meça o tempo e **apague a cópia no mesmo dia**: tabela e banco restaurados são
cobrados pelo tamanho enquanto existirem. O banco e a tabela em uso não são tocados.
