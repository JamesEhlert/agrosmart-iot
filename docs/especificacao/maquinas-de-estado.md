# Máquinas de estado e relógios

Uma *máquina de estados* é a lista do que uma coisa pode ser (válvula **fechada** ou **aberta**) e do que a faz mudar.
Este documento junta as três que importam aqui (o comando, a válvula e a atualização de firmware) e os **relógios** que as
governam. As regras completas estão em [regras de negócio](regras-de-negocio.md); as falhas, nos
[modos de falha](../operacao/modos-de-falha.md).

Os tempos da [seção 4](#4-relógios) são conferidos contra o código a cada mudança (`tools/qa/conferir_relogios.py`): se
alguém mudar um prazo e esquecer a tabela, o CI reprova.

---

## 1. O comando

Um documento em `devices/{id}/commands/{command_id}` conta a história de um pedido. Só o servidor escreve nele.

```mermaid
stateDiagram-v2
  [*] --> pending: servidor reservou e publicou
  pending --> publish_failed: a AWS recusou a publicação
  pending --> received: estação recebeu (só OTA)
  pending --> started: estação abriu a válvula
  received --> started
  pending --> done: ação curta (DESLIGAR, ajuste)
  pending --> failed: estação recusou (vencido, válvula ocupada, modo seguro)
  started --> done: terminou (prazo, DESLIGAR, chuva)
  started --> failed: falha física ou guarda de segurança
  received --> failed: atualização recusada ou interrompida
  pending --> unconfirmed: ninguém respondeu em 150 s
  unconfirmed --> done: a resposta chegou atrasada
  unconfirmed --> failed: a resposta chegou atrasada
  done --> failed: só OTA, quando a versão nova volta atrás
```

| Passagem | Quem decide | Regra |
|---|---|---|
| nada → `pending` | Função de comandos, numa transação do Firestore; no caso de agenda, o agendador | RN-003, RN-005 |
| `pending` → `started`, `done` ou `failed` | **Só a estação.** A função de confirmações grava o que ela contou | RN-003, RN-004 |
| `pending` → `unconfirmed` | Agendador, na varredura de 5 em 5 min | RN-009 |
| `unconfirmed` → `done` ou `failed` | A estação, com uma confirmação guardada na memória dela até haver recibo | RN-009 |

Duas proteções contra mensagem fora de ordem:

- um estado só **avança** (`pending` < `received` < `started` < `done`/`failed`). Um `started` que chega depois do `done` é
  ignorado e vira linha de log;
- depois do primeiro final, o segundo não vale. A exceção é a atualização de firmware: "instalada" pode virar "voltou para a
  versão anterior".

**`unconfirmed` não é "não aconteceu".** É "não sei". A água pode ter corrido. Por isso o site oferece **Enviar parada de
segurança** em vez de fingir que nada houve.

### O que a tela mostra

| Tela | Situação | De onde vem |
|---|---|---|
| Iniciar irrigação | Válvula fechada e estação online | `state.valve_open` e presença |
| Aguardando confirmação | Pedido enviado, até 20 s | Relógio do site |
| Parar irrigação | A estação confirmou que abriu | Confirmação do servidor, nunca só o cache do navegador |
| Enviar parada de segurança | Passaram 20 s sem resposta, ou o final é desconhecido | O site segue escutando **o mesmo** `command_id` por 65 min |
| Estação offline | Sem conexão | Presença |
| Atualização em andamento | Firmware sendo trocado | `ota_status` |

O site confirma por três caminhos: o ouvinte em tempo real do Firestore, uma consulta direta ao servidor a partir de 5 s e a
própria leitura da estação na AWS. Escutar por 65 min **não** autoriza rega nova: só atualiza o que aconteceu com o
pedido que já existia.

## 2. A válvula

```mermaid
stateDiagram-v2
  [*] --> Fechada: ligar a placa
  Fechada --> Aberta: LIGAR válido, agenda, botão ou rega de emergência
  Aberta --> Fechada: fim do tempo pedido
  Aberta --> Fechada: DESLIGAR ou toque no botão
  Aberta --> Fechada: chuva confirmada (600 ms)
  Aberta --> Fechada: 3 min sem nuvem
  Aberta --> Fechada: guarda independente
  Aberta --> Fechada: teto de 900 s
  Fechada --> Bloqueada: 3 quedas de tensão ou 3 travamentos em série
  Bloqueada --> Fechada: 30 min
```

- **Fechada** é o estado seguro: energia caiu, placa reiniciou ou dado faltou, a válvula fecha (RN-040).
- **Bloqueada** é fechada e recusando LIGAR, inclusive pelo botão. DESLIGAR continua aceito, e a estação segue mandando
  leituras e aceitando atualização (RN-043).
- O **teto de 900 s** existe três vezes, em lugares que falham separado: servidor, tarefa da válvula e guarda independente.
- Durante uma atualização de firmware a válvula não abre (RN-008).

| Passagem | Regra | Prova |
|---|---|---|
| LIGAR válido | RN-002 a RN-006 | [testes da função de comandos](../../cloud/aws/tests/caracterizacao/test_regras_sendcommand.py) |
| Chuva fecha | RN-030 | Lacuna no PC; provado na bancada |
| 3 min sem nuvem | RN-041 | Lacuna no PC; provado na bancada |
| Guarda independente | RN-042 | [`valve_guard_host_test.cpp`](../../firmware/station/test_host/valve_guard_host_test.cpp) |
| Modo seguro | RN-043 | [`health/test_health_v5291.cpp`](../../firmware/station/test_host/health/test_health_v5291.cpp) |

## 3. A atualização de firmware (OTA)

```mermaid
stateDiagram-v2
  [*] --> Conferindo: titular aprova no site
  Conferindo --> Recusada: assinatura, versão, endereço ou válvula aberta
  Conferindo --> Reinicio_limpo: pouca memória livre
  Reinicio_limpo --> Baixando
  Conferindo --> Baixando
  Baixando --> Recusada: prazo, rede ou SHA-256 diferente
  Baixando --> Autoteste: grava na outra partição e reinicia
  Autoteste --> Experiencia: 90 s seguidos conectada à nuvem
  Autoteste --> Voltou: não conectou no prazo
  Experiencia --> Definitiva: 24 h
  Experiencia --> Voltou: 3 travamentos
  Voltou --> [*]: versão anterior no ar, a nova fica bloqueada
  Definitiva --> [*]
  Recusada --> [*]: nada mudou na placa
```

- Até o fim do download a versão em uso **não é tocada**: a nova vai para a outra metade da memória.
- Queda de energia não conta como defeito da versão nova; travamento conta.
- `done` no comando quer dizer "gravada, vou reiniciar". A prova de que deu certo é a estação voltar com a versão nova: é o que
  o site espera antes de escrever "verificada".

Decisões: [ADR 0004](../adr/0004-signed-ota-without-secure-boot.md) e
[ADR 0014](../adr/0014-ota-only-in-the-field-with-probation.md). Quando algo falha:
[RB-02](../operacao/runbooks/rb-02-ota-rollback.md).

## 4. Relógios

Um LIGAR às 10:00:00, do ponto de vista de cada parte:

| Hora | O que vence |
|---|---|
| 10:00:05 | O site começa a perguntar direto ao servidor, sem esperar o tempo real |
| 10:00:20 | O site para de esperar e mostra "Enviar parada de segurança" |
| 10:00:30 | Um reenvio do mesmo `command_id` volta a ser possível, se ainda estiver na validade |
| 10:00:45 | O pedido **vence**: a estação recusa, mesmo que a mensagem chegue |
| 10:02:30 | Sem resposta até aqui, a varredura seguinte grava "sem confirmação" |
| 11:00:00 | A AWS descarta a mensagem guardada para uma estação que estava fora (padrão do serviço) |
| 11:05:00 | O site para de escutar aquele pedido |

A ordem é de propósito: a validade (45 s) termina **antes** de o servidor desistir (150 s), e o site escuta **mais** do que a AWS
guarda (65 min contra 1 h). Assim uma resposta que ainda possa chegar sempre encontra alguém ouvindo.

Os valores são os padrões do código:

<!-- relogios:inicio -->
| Relógio | Valor | Nome no código | Arquivo |
|---|---|---|---|
| Validade de um LIGAR | 45 s | `COMMAND_TTL_ON_SECONDS` | `cloud/aws/lambdas/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py` |
| Validade dos outros comandos | 120 s | `COMMAND_TTL_SECONDS` | `cloud/aws/lambdas/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py` |
| Validade do LIGAR de uma agenda | 120 s | `COMMAND_TTL_SECONDS` | `cloud/aws/lambdas/AgroSmart_Scheduler_Logic/AgroSmart_Scheduler_Logic.py` |
| Reenvio de um pedido sem resposta | 30 s | `PENDING_RETRY_AFTER_SEC` | `cloud/aws/lambdas/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py` |
| Vira "sem confirmação" | 150 s | `UNACKED_COMMAND_GRACE_SEC` | `cloud/aws/lambdas/AgroSmart_Scheduler_Logic/AgroSmart_Scheduler_Logic.py` |
| Trava de atualização no servidor | 300 s | `OTA_LOCK_TTL_SECONDS` | `cloud/aws/lambdas/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py` |
| Espera da tela | 20 s | `ACK_TIMEOUT_MS` | `apps/web/src/features/irrigation/hooks/useValveControl.ts` |
| 1ª consulta direta ao servidor | 5 s | `ACK_SERVER_CHECK_FIRST_MS` | `apps/web/src/features/irrigation/api/commandApi.ts` |
| Escuta tardia do mesmo pedido | 3900 s | `LATE_ACK_WATCH_MS` | `apps/web/src/features/irrigation/api/commandApi.ts` |
| Teto da válvula na estação | 900 s | `MAX_VALVE_DURATION_S` | `firmware/station/include/config/app_config.h` |
| Folga da guarda depois do prazo | 5 s | `VALVE_GUARD_GRACE_MS` | `firmware/station/include/config/app_config.h` |
| Tarefa da válvula muda | 3 s | `VALVE_GUARD_HEARTBEAT_STALE_MS` | `firmware/station/include/config/app_config.h` |
| Fechar e religar | 2 s | `VALVE_MIN_OFF_TO_ON_MS` | `firmware/station/include/config/app_config.h` |
| Sem nuvem com a válvula aberta | 180 s | `VALVE_OFFLINE_FAILSAFE_MS` | `firmware/station/include/config/app_config.h` |
| Sem nuvem: recicla o rádio | 300 s | `NET_WIFI_SOFT_RESET_EVERY_MS` | `firmware/station/include/config/app_config.h` |
| Sem nuvem: reinício controlado | 21600 s | `NET_SUPERVISOR_MAX_OFFLINE_MS` | `firmware/station/include/config/app_config.h` |
| Modo seguro por queda de tensão | 1800 s | `POWER_SAFE_MODE_DURATION_MS` | `firmware/station/include/config/app_config.h` |
| Modo seguro por travamento | 1800 s | `CRASH_SAFE_MODE_DURATION_MS` | `firmware/station/include/config/app_config.h` |
| Leitura do cartão sai da fila | 75 s | `TEL_CONFIRM_MS` | `firmware/station/include/config/app_config.h` |
| Tentativa de download da OTA | 180 s | `OTA_MAX_ATTEMPT_TIME_MS` | `firmware/station/include/config/app_config.h` |
| Autoteste: conectar à nuvem | 90 s | `OTA_SELF_TEST_DEADLINE_MS` | `firmware/station/include/config/app_config.h` |
| Autoteste: prazo absoluto | 600 s | `OTA_SELF_TEST_ABSOLUTE_DEADLINE_MS` | `firmware/station/include/config/app_config.h` |
| Conexão estável para aprovar | 90 s | `OTA_OBSERVATION_STABLE_MS` | `firmware/station/include/config/app_config.h` |
| Experiência da versão nova | 86400 s | `OTA_PROBATION_PERIOD_S` | `firmware/station/include/config/app_config.h` |
<!-- relogios:fim -->

O relógio que **decide** a validade é o da própria estação, acertado pela internet e guardado num módulo com bateria. Sem hora
confiável, ela recusa o LIGAR remoto em vez de adivinhar.
