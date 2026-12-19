# Modelo de dados

Onde cada dado mora, quem escreve, quem lê e por quanto tempo fica:

```mermaid
flowchart LR
  E[Estação ESP32<br/>NVS + cartão microSD] -- MQTT --> I[AWS IoT Core]
  I -- regra de telemetria --> D[(DynamoDB<br/>AgroTelemetryData_V5)]
  D -- stream, só as chaves --> X[Função de resumos]
  X --> Q[(DynamoDB<br/>AgroTelemetryRollup_V5)]
  I -- ACK e presença --> L[Lambdas]
  L --> F[(Firestore<br/>agrosmart-v5)]
  S[Site] -- REST --> L
  S -- leitura e ajustes, com as regras --> F
  L -- limite de pedidos --> R[(DynamoDB<br/>AgroSmart_RateLimit_V5)]
```

Princípio: **AWS guarda o que a máquina produz** (telemetria em série temporal, barata de consultar
por tempo); **Firebase guarda o que as pessoas usam** (estado atual, agendas, comandos, histórico),
com leitura em tempo real no site — [ADR 0003](../adr/0003-aws-for-devices-firebase-for-people.md).

---

## 1. Firestore (`agrosmart-v5`)

```
users/{uid}
devices/{deviceId}
  ├─ private/demo_auth          (só backend)
  ├─ demo_view/current          (visão reduzida para o convidado)
  ├─ schedules/{scheduleId}
  ├─ commands/{commandId}
  ├─ history/{logId}
  └─ ack_events/{eventId}       (só backend)
```

### `users/{uid}`
Perfil mínimo de quem entra. Campos: `uid`, `role` (`customer`; nenhum usuário se promove pelo site).
Escreve: o próprio titular (sem mudar o papel) e o backend (perfil do convidado). Lê: o próprio usuário.

### `devices/{deviceId}` — a estação
| Grupo | Campos principais | Quem escreve |
|---|---|---|
| Identidade | `device_id`, `owner_uid`, `created_at` | titular ao cadastrar; `owner_uid` nunca muda pelo site |
| `settings` | nome, umidade-meta, duração padrão da rega manual (em segundos e em minutos), fuso, controle climático, coordenadas, sensores, intervalo da telemetria, calibração do solo — faixas em [regras de negócio, seção 7](regras-de-negocio.md#7-configurações-da-estação) | titular (pelas regras) e backend |
| `state` | `valve_open`, `valve_origin` (manual, agenda, botão…), `current_command_id`, prazo da operação | **só backend** (a partir das confirmações da estação) |
| presença | `online`, `last_seen_at`, `boot_id`, `session_seq` | só backend (Lambda de presença, a partir das mensagens de conexão da estação) |
| `ota_status` / `available_ota` | fase da atualização, versão publicada, SHA-256 | só backend |

### `private/demo_auth`
Sessão do convidado: identificador da sessão, validade (`expires_epoch`), se o passe já foi usado
(`pass_claimed`), contadores de tentativas e bloqueio. **Nenhum cliente lê ou escreve**, nem o titular
(R11, R12). As regras usam este documento para conferir a sessão a cada acesso.

### `demo_view/current`
Cópia reduzida da estação para o convidado (sem dados do titular; coordenadas com 1 casa decimal).
Escrita só pelo backend; lida pelo titular e pelo convidado com sessão ativa (R13–R15).

### `schedules/{scheduleId}`
`label`, `time` (`HH:MM`), `days` (1–7), `duration_minutes` (1–15), `duration_s` (10–900, opcional; quando vem,
`duration_minutes` = `duration_s` / 60 arredondado para cima, ver [RN-020](regras-de-negocio.md#2-agendamentos)), `enabled`; agendas de convidado
levam `created_by_demo` e `demo_session_id` e usam IDs fixos `demo-<sessão>-0` a `-4`.

### `commands/{commandId}` — cada pedido de ação
O ID é o próprio `command_id` (idempotência, RN-003). Campos: `requested_action`, `requested_by`
(`user_id`, tipo de usuário), `origin`, `issued_at`, `expires_at`, `status` / `last_status` e, conforme a
ação, metadados de ajuste ou de OTA.

Ciclo de vida do `status`:

```mermaid
stateDiagram-v2
  [*] --> pending: reservado e publicado
  pending --> publish_failed: falha ao publicar no MQTT
  pending --> started: estação confirmou o início
  pending --> unconfirmed: 150 s sem confirmação
  started --> done: terminou (inclui prazo, DESLIGAR, chuva)
  started --> failed: falha física ou guarda de segurança
  done --> [*]
  failed --> [*]
  publish_failed --> [*]
  unconfirmed --> [*]
```

Só o backend cria e altera comandos (R22). O titular lê e lista; o convidado lê só os próprios LIGAR/DESLIGAR.

### `history/{logId}` — histórico e auditoria
Um registro por acontecimento: comando e desfecho, agenda executada ou pulada (com o motivo), botão
físico, OTA, alerta de segurança. Escrito só pelo backend; excluir: só o titular, com os alertas de
segurança protegidos por 30 dias (RN-061).

### `ack_events/{eventId}`
Marca cada confirmação da estação já processada. Uma confirmação repetida (a estação reenvia até receber
o recibo) é reconhecida como `duplicate` e não grava nada duas vezes.

---

## 2. DynamoDB

### `AgroTelemetryData_V5` — telemetria
| Chave | Tipo | Significado |
|---|---|---|
| `device_id` (partição) | texto | estação |
| `timestamp` (ordenação) | número | época Unix em segundos, do relógio da estação |

Gravada pela regra do AWS IoT Core a partir do tópico de telemetria da estação. Conteúdo de cada item:

| Bloco | Campos |
|---|---|
| Identificação | `telemetry_seq` (contador sem buracos, base da prova "nada perdido, nada repetido"), `telemetry_id`, `boot_id` |
| `sensors` | `air_temp`, `air_humidity`, `soil_moisture` (%), `soil_raw`, `soil_fault`, `soil_fault_kind` (só em falha: `high` ou `low`), `soil_mv` (tensão no pino, diagnóstico), `light_level`, `rain_raw`, `rain_pct`, `rain_detected`, `uv_index`, `pressure_hpa` (só com barômetro e leitura válida) |
| `sys` | versão do firmware, partição, versão do formato (`schema`), saúde do hardware, uso do cartão e da fila, memória, contadores de erro (desde o formato 3, um contador só aparece quando é maior que zero) |

Lida pela Lambda GetTelemetry (tabela e gráficos curtos, até 90 dias por consulta), pela função de resumos
(só leitura) e pelo agendador (última leitura). O site nunca acessa o DynamoDB direto.

### `AgroTelemetryRollup_V5` — resumos de 15 minutos (desde a função de resumos 5.0.0)
Dado **derivado** da tabela acima: pode ser apagado e refeito a qualquer momento
([ADR 0017](../adr/0017-fifteen-minute-rollups-for-long-charts.md),
[plataforma de dados](../arquitetura/plataforma-de-dados.md)).

| Chave | Tipo | Significado |
|---|---|---|
| `device_id` (partição) | texto | estação |
| `bucket` (ordenação) | texto | `15m#AAAA-MM-DD`: um item por estação por **dia UTC** |

| Campo | Conteúdo |
|---|---|
| `slots_z` | binário: JSON compacto comprimido (zlib) com 96 intervalos de 15 min. Para cada intervalo, quantas leituras houve; para cada sensor do gráfico (`soil_moisture`, `air_temp`, `air_humidity`, `pressure_hpa`, `light_level`, `rain_pct`, `uv_index`), quantidade válida, média, mínima e máxima |
| `day`, `schema`, `res_s` | dia (`AAAA-MM-DD`), versão do formato (1) e tamanho do intervalo em segundos (900) |
| `raw_count`, `slots_with_data` | leituras brutas resumidas no dia e intervalos que têm pelo menos uma |
| `day_summary` | por sensor: quantidade, média, mínima e máxima do dia (legível sem descomprimir) |
| `rev`, `updated_at` | contador de gravações (trava otimista: duas execuções ao mesmo tempo não se atropelam) e hora da última |

Regras de validade (iguais na gravação e na leitura, com teste que compara as duas): solo com `soil_fault` não
entra; temperatura e umidade do ar não entram com `sys.aht_ok` falso; pressão só entre 300 e 1100 hPa; leitura
com relógio antes de 2024 ou mais de 1 dia no futuro é ignorada. Nenhum dado pessoal: só números de sensores.

Gravada só pela função `AgroSmart_V5_TelemetryRollup`, chamada pelo *stream* da tabela de telemetria (que
entrega só as chaves de cada gravação). Lida pela GetTelemetry com `agg=auto` (permissão só de leitura).

### `AgroSmart_RateLimit_V5` — limite de pedidos
Chave `rl_key` = `<tipo>:<sujeito>:<janela de 60 s>`; `attempt_count` é incrementado numa única operação
condicional (seguro com vários pedidos ao mesmo tempo); `expires_at` faz o próprio DynamoDB apagar o
item depois de ~2 min (TTL). O sujeito é guardado como *hash*, não como UID.

---

## 3. Na estação

| Onde | O quê | Por quê |
|---|---|---|
| NVS (memória interna) | configuração, `command_id` recentes, confirmações aguardando recibo, sequência de telemetria | sobrevive a quedas de energia; garante que uma válvula aberta sempre tenha a sua confirmação |
| Cartão microSD — fila | leituras ainda não confirmadas pela nuvem (segmentos de 256 KB, até 64 MB e sempre ≥ 8 MB livres) | sem internet, nada se perde; reenvia em lotes quando a conexão volta |
| Cartão microSD — histórico | CSV mensal das leituras, 180 dias, limpeza automática com ≥ 20 % livre | registro local independente da nuvem |

---

## 4. Retenção (quanto tempo cada dado fica)

| Dado | Hoje | Planejado |
|---|---|---|
| Telemetria bruta (DynamoDB) | sem expiração | arquivar em armazenamento barato e só então expirar ([plano da V6](../arquitetura/plataforma-de-dados.md)) |
| Resumos de 15 min (DynamoDB) | sem expiração (cerca de 1 MB por estação por ano); dado derivado, refeito da leitura bruta | — |
| Comandos e histórico (Firestore) | sem expiração | expiração automática (TTL) por tipo |
| Limite de pedidos | ~2 min (TTL) | — |
| Histórico no cartão | 180 dias | — |
| Sessão do convidado | até 240 min | — |
