# Regras de negócio

Este documento diz **o que o sistema faz e por quê**, regra por regra. Cada regra tem um número fixo
(`RN-xxx`), o lugar do código que a garante e, quando existe, o teste automatizado que a prova.
Números nunca são reaproveitados: uma regra que deixa de valer fica marcada como **revogada**.

- Os valores entre parênteses (ex.: `MAX_DURATION_SECONDS`) são os nomes no código. Vários podem ser
  ajustados por variável de ambiente; aqui vale o **padrão do código**.
- "Titular" é o dono da estação; "convidado" é quem entra com um passe temporário (veja o
  [glossário](glossario.md) e [papéis e permissões](papeis-e-permissoes.md)).
- **Lacuna** = a regra existe no código, mas ainda não tem teste automatizado publicado. As lacunas são
  trabalho planejado, não esquecido.

<!-- rastreabilidade:inicio -->
**Onde estamos:** 42 regras, **34 com teste automatizado**.
Provadas em parte (falta o lado da estação): RN-002, RN-004, RN-006.
Lacunas: RN-030, RN-040, RN-041, RN-044, RN-045.
<!-- rastreabilidade:fim -->

Atalhos para o código citado:

| Apelido | Arquivo |
|---|---|
| SendCommand | [`cloud/aws/lambdas/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py`](../../cloud/aws/lambdas/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py) |
| Agendador | [`cloud/aws/lambdas/AgroSmart_Scheduler_Logic/AgroSmart_Scheduler_Logic.py`](../../cloud/aws/lambdas/AgroSmart_Scheduler_Logic/AgroSmart_Scheduler_Logic.py) |
| Regras do Firestore | [`cloud/firebase/firestore.rules`](../../cloud/firebase/firestore.rules) |
| Testes das regras | [`cloud/firebase/rules-tests/tests/firestore.rules.test.mjs`](../../cloud/firebase/rules-tests/tests/firestore.rules.test.mjs) (testes `R01`…`R67`) |
| Configuração do firmware | [`firmware/station/include/config/app_config.h`](../../firmware/station/include/config/app_config.h) |
| Tarefa da válvula | [`firmware/station/src/tasks/task_valve_control.cpp`](../../firmware/station/src/tasks/task_valve_control.cpp) |

---

## 1. Acionamento da válvula (comandos)

Fluxo: o site chama `POST /command` → o API Gateway confere o token (Authorizer) → a Lambda SendCommand
valida, reserva o comando no Firestore numa transação e publica no tópico MQTT da estação → a estação
executa e devolve uma confirmação (ACK), que a Lambda AckToFirestore grava.

| ID | Regra | Onde é garantida | Prova |
|---|---|---|---|
| RN-001 | Ações aceitas: `on` (ligar), `off` (desligar), `config` (ajustes da estação) e `ota` (atualizar firmware). Qualquer outra é recusada com 400. | SendCommand (`ALLOWED_ACTIONS`) | [`test_regras_sendcommand.py`](../../cloud/aws/tests/caracterizacao/test_regras_sendcommand.py) (ação desconhecida 400 sem publicar, normalização, convidado só on/off) |
| RN-002 | Duração de uma irrigação: de 1 a 900 s (15 min). O limite existe **duas vezes**: no servidor e no firmware, que corta em 900 s mesmo se receber mais. | SendCommand (`MAX_DURATION_SECONDS`); firmware (`MAX_VALVE_DURATION_S`) | Servidor: [`test_regras_sendcommand.py`](../../cloud/aws/tests/caracterizacao/test_regras_sendcommand.py) (0, −1, 901 e 3.600 s recusados; 1 e 900 s aceitos; DESLIGAR com 0; teto de 900 s mesmo com a variável de ambiente maior). Firmware: lacuna (TA-05) |
| RN-003 | **Idempotência:** todo comando tem um `command_id` único. Repetir o mesmo `command_id` com os mesmos dados devolve a mesma resposta e **não** aciona a válvula de novo. O mesmo `command_id` vindo de outra pessoa é recusado (409). Um comando parado em `pending` há 30 s ou mais pode ser reenviado; desde a SendCommand 5.47.0, o reenvio de um LIGAR só vale dentro da validade original (45 s) e, vencido, volta HTTP 409 `command_expired` sem publicar nem renovar. | SendCommand (`_execute_atomic_command_reservation`); firmware (registro dos `command_id` recentes) — [ADR 0002](../adr/0002-idempotent-commands-with-durable-ack.md) | Servidor: autoria e prefixos reservados em [`test_sendcommand_v5_29_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_29_0.py); firmware: [`durable_ack_host_test.cpp`](../../firmware/station/test_host/durable_ack_host_test.cpp) |
| RN-004 | Um LIGAR vale por 45 s; os outros comandos (DESLIGAR, OTA), por 120 s. A estação recusa comando vencido; um comando atrasado na rede nunca liga a válvula "fora de hora". Desde a SendCommand 5.47.0, o servidor nem envia LIGAR com a estação offline (HTTP 409 `station_offline`); DESLIGAR continua sempre liberado. | SendCommand (`COMMAND_TTL_ON_SECONDS`, `COMMAND_TTL_SECONDS`, `ON_REQUIRES_ONLINE`); firmware | Servidor: [`test_regras_sendcommand.py`](../../cloud/aws/tests/caracterizacao/test_regras_sendcommand.py) (`expires_at` = emissão + 45 s no LIGAR; nunca abaixo de 10 s) e [`test_sendcommand_v5_47_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_47_0.py) (DESLIGAR 120 s, faixa 20–120 s, LIGAR offline recusado sem publicar). Firmware (recusa do vencido): lacuna (TA-05) |
| RN-005 | **Válvula ocupada:** pedir para LIGAR enquanto ela está aberta por outra operação é recusado (mostra quem está usando: manual, agenda…). **DESLIGAR é sempre aceito** e cancela a operação em andamento. | SendCommand (`locked`, `cancel_command_id`) | [`test_regras_sendcommand.py`](../../cloud/aws/tests/caracterizacao/test_regras_sendcommand.py) (válvula aberta e reserva pendente → 409 com quem usa; trava velha expira; DESLIGAR aceito) |
| RN-006 | **Proteção do relé (rajada):** por estação, no máximo 6 LIGAR seguidos e depois 1 a cada 30 s. A regra existe no servidor e, igual, no firmware; o firmware também espera 2 s entre fechar e religar (golpe de aríete). Desligar nunca é barrado. Resposta: 429 com `Retry-After`. | SendCommand (`DEVICE_ON_BURST`, `DEVICE_ON_REFILL_SEC`); firmware (`FLOOD_ON_BURST`, `VALVE_MIN_OFF_TO_ON_MS`) | Servidor: [`test_regras_sendcommand.py`](../../cloud/aws/tests/caracterizacao/test_regras_sendcommand.py) (6 seguidos, o 7º recusado, recarga em 30 s; 429 com `Retry-After`; DESLIGAR passa com o balde esgotado). Firmware: lacuna (TA-05) |
| RN-007 | **Limite por pessoa (janela de 60 s):** titular 30 comandos/min; convidado 12/min **por sessão**; DESLIGAR só é barrado numa inundação (3× o limite). Ajustes da estação (`config`): 6/min por estação. Resposta: 429 com `Retry-After`. Se o banco do limite falhar, um limite em memória assume (nunca fica sem limite). | SendCommand (`USER_CMD_PER_MIN_*`, `DEVICE_CONFIG_PER_MIN`) | [`cloud/aws/tests/test_rate_limit_v540.py`](../../cloud/aws/tests/test_rate_limit_v540.py) |
| RN-008 | Com uma atualização de firmware (OTA) em andamento, comandos de válvula são recusados e agendas são puladas. Com o download confirmado pela estação a trava vale 15 minutos, nas duas funções (agendador desde a 5.36.0). | SendCommand e agendador (`ota_in_progress`) | [`test_regras_sendcommand.py`](../../cloud/aws/tests/caracterizacao/test_regras_sendcommand.py) (LIGAR durante OTA → 409 `ota_in_progress`, titular e convidado); [`test_scheduler_v5_36_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_36_0.py) (agenda no meio do download é pulada; mesma decisão nas duas funções) |
| RN-009 | Um comando que nunca foi confirmado pela estação vira **"sem confirmação"** 150 s depois de enviado (a varredura roda a cada 5 min). O histórico mostra o que aconteceu de fato, não só o que foi pedido. | Agendador (`UNACKED_COMMAND_GRACE_SEC`, `UNACKED_SWEEP_EVERY_MIN`) | [`test_regras_agendador.py`](../../cloud/aws/tests/caracterizacao/test_regras_agendador.py) (quem vira "sem confirmação": só manual on/off pendente antes do corte; 150 s e 5 min; prazo nunca abaixo de 60 s) |
| RN-010 | O corpo do pedido tem no máximo 16 KB; JSON inválido é recusado com 400. Erros internos respondem só "Erro interno", sem detalhes. | SendCommand (`MAX_BODY_BYTES`, `build_response`) | [`test_sendcommand_v5_29_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_29_0.py) (corpo inválido; respostas sem tópicos internos) |
## 2. Agendamentos

O agendador é uma Lambda chamada a cada minuto pelo Amazon EventBridge. Para cada agenda ativa naquele
minuto e dia, ele passa por uma **cadeia de verificações, nesta ordem**. A primeira que falhar
encerra a decisão e grava no histórico o motivo de a irrigação não ter acontecido.

| ID | Regra | Onde é garantida | Prova |
|---|---|---|---|
| RN-020 | Uma agenda tem: nome (1 a 80 caracteres), horário `HH:MM`, dias da semana (1 a 7), duração e "ativa/pausada". A duração vem em **segundos** em `duration_s` (10 a 900 s, opcional) e, sempre, em minutos inteiros em `duration_minutes` (1 a 15), que tem de ser `duration_s` dividido por 60 **arredondado para cima**: um agendador antigo que só lê minutos nunca rega menos que o pedido. Quando `duration_s` existe, o agendador usa ele; senão, `duration_minutes` × 60. Casos de borda na [seção 2.1](#21-duração-em-segundos-casos-de-borda). | Regras do Firestore (`isValidSchedulePayload`); Agendador (`_parse_schedule_duration_s`) | R32, R33 (minutos); R57–R60 (segundos e arredondamento) |
| RN-021 | A agenda dispara no **fuso da estação** (`timezone_offset`, de −12 a +14 h), não no fuso de quem cadastrou. | Agendador (grupos por fuso) | [`test_scheduler_v5_28_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_28_0.py) (estações em fusos diferentes, virada de dia, cache dos fusos) |
| RN-022 | Cadeia de decisão, em ordem: **(1)** agenda de convidado com sessão encerrada → é pausada e não dispara; **(2)** OTA em andamento → pula; **(3)** válvula ocupada por outra operação → pula; **(4)** telemetria ausente, incompleta ou velha → pula; **(5)** sensor de solo com falha elétrica → pula; **(6)** sensor de chuva molhado agora → pula; **(7)** solo já na umidade-meta ou acima → pula; **(8)** previsão de chuva (RN-031) → pula; **(9)** senão, reserva a válvula numa transação e envia o comando. Desde o agendador 5.34.0 a transação relê o dono e a umidade-meta: meta diferente da usada no item (7) → reavalia uma vez; dono diferente → não dispara. | Agendador (`lambda_handler`) | Item (1) em [`test_scheduler_v5_26_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_26_0.py); item (8) em [`test_scheduler_v5_28_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_28_0.py); itens (2) a (7) e a ordem em [`test_regras_agendador.py`](../../cloud/aws/tests/caracterizacao/test_regras_agendador.py) |
| RN-023 | **Telemetria "recente"** = a última leitura tem no máximo `max(180 s, 2 × intervalo + 120 s)` e no máximo 60 s "no futuro". Leitura sem os campos de chuva e de falha do solo é tratada como **inválida**, nunca como "sem chuva" (*fail-closed*: na dúvida, não irriga). Desde o agendador 5.35.0 a leitura com horário mais de 60 s no futuro é **deixada de lado** e vale a mais recente dentro do prazo (antes ela escondia as boas e toda agenda pulava). | Agendador (`get_latest_telemetry_snapshot`, `_parse_strict_sensor_bool`) | [`test_regras_agendador.py`](../../cloud/aws/tests/caracterizacao/test_regras_agendador.py) (fórmula da idade máxima; leitura velha, 61 s no futuro, sem chuva, chuva como texto, sem falha do solo e umidade fora de 0–100 → não irriga); [`test_scheduler_v5_35_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_35_0.py) (leitura de +2 h ao lado de uma boa → usa a boa; só leitura do futuro → não irriga) |
| RN-024 | Umidade-meta do solo: de 0 a 100 %. Se não estiver configurada (ou não for um número), vale **60 %**, o mesmo valor que o site mostra (até o agendador 5.33.0 valia 100 %). | Agendador (`_resolve_target_moisture`); Site (`device.schema.ts`); Regras do Firestore (`target_soil_moisture`) | R06, R07 (faixa); [`test_scheduler_v5_34_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_34_0.py) |
| RN-025 | No máximo 50 agendas processadas por minuto; o agendador para com folga antes do tempo-limite da Lambda, sem cortar uma transação pela metade. | Agendador (`MAX_SCHEDULES_PER_TICK`, `SAFE_REMAINING_TIME_MS`) | [`test_regras_agendador.py`](../../cloud/aws/tests/caracterizacao/test_regras_agendador.py) (50 por ciclo com 55 agendas; folga de 2,5 s; ciclo sem tempo não dispara) |
| RN-026 | Limite de 20 agendas por estação. O site aplica ao criar; desde o agendador 5.34.0 o servidor também: acima de 20, só as 20 primeiras (ordem do ID) disparam e as outras são puladas com `skip_code="schedule_limit"`. Duração em segundos (`duration_s`) só vale de 10 a 900 s, igual às regras. | Site; Agendador (`_schedule_ids_over_limit_guard`, `_parse_schedule_duration_s`) | [`test_scheduler_v5_34_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_34_0.py) |
| RN-027 | **Agendas sem sobreposição:** duas agendas **ativas** da mesma estação não podem regar ao mesmo tempo nem "coladas": entre o fim de uma rega (início + duração) e o começo da próxima tem de haver pelo menos **5 min**, em qualquer dia, contando a virada da meia-noite e de domingo para segunda. Agenda pausada não conta (pode ser salva, mas só ativa sem conflito). Vale para o titular e para o convidado, que conta contra todas as agendas da estação. Se mesmo assim duas se cruzarem (agendas antigas ou duas abas salvando juntas), o agendador pula a segunda com a válvula ocupada (RN-022 item 3). | Site ([`scheduleOverlap.ts`](../../apps/web/src/features/schedules/model/scheduleOverlap.ts), relê as agendas antes de gravar); Agendador (válvula ocupada). As regras do Firestore **não** comparam agendas entre si (limite registrado no R61) | [`web_584.test.ts`](../../apps/web/src/test/web_584.test.ts); E2E `SCH-OVERLAP-01` em [`demo-convidado.e2e.ts`](../../apps/web/e2e/demo-convidado.e2e.ts); R61 |

### 2.1 Duração em segundos: casos de borda

Desde o site 5.73.0 (rega manual) e 5.78.0 (agendas) a duração é escolhida em **segundos**: de 10 a 60 s de
1 em 1 s, e depois de 30 em 30 s até 900 s (15 min). O convidado para em 300 s (5 min). O site só oferece
esses valores, mas quem decide é o servidor (SendCommand para a rega manual, regras do Firestore para a
agenda) e, no fim, o firmware, que corta em 900 s.

| Duração pedida | Rega manual (SendCommand, `duration` em s) | Agenda (`duration_s` → `duration_minutes` exigido) |
|---|---|---|
| 0 s (LIGAR) | recusada (400) | recusada (`duration_s` abaixo de 10) |
| 10 s | aceita | aceita, `duration_minutes` = 1 |
| 59 s | aceita | aceita, `duration_minutes` = 1 |
| 60 s | aceita | aceita, `duration_minutes` = 1 |
| 61 s | aceita (o site não oferece; a escala pula de 60 para 90 s) | aceita, `duration_minutes` = 2 |
| 90 s | aceita | aceita, `duration_minutes` = 2 |
| 300 s | aceita (titular e convidado) | aceita (titular e convidado), `duration_minutes` = 5 |
| 301 s | titular: aceita; **convidado: recusada (403, `demo_duration_limit`)** | titular: aceita, `duration_minutes` = 6; **convidado: recusada** (`duration_minutes` acima de 5) |
| 900 s | aceita | aceita, `duration_minutes` = 15 |
| 901 s | **recusada (400)**; mesmo se passasse, o firmware corta em 900 s | **recusada** (`duration_s` acima de 900) |

- **Por que dois campos na agenda:** `duration_minutes` mantém funcionando qualquer leitor antigo (agendas
  criadas antes da 5.78.0 só têm minutos e continuam válidas). O arredondamento **para cima** é de propósito:
  na dúvida, um leitor antigo rega um pouco a mais, nunca menos do que o titular pediu.
- **Rega manual:** o pedido leva `duration` em segundos (1 a 900 s no servidor, RN-002; convidado até 300 s,
  RN-052). O tempo padrão do botão LIGAR fica em `manual_valve_duration_s` (seção 7).
- **Botão da caixa:** o firmware ainda usa minutos inteiros (`btn_irrig_min`, 1 a 15).

## 3. Clima e chuva

| ID | Regra | Onde é garantida | Prova |
|---|---|---|---|
| RN-030 | **Chuva durante a irrigação:** com a válvula aberta, a estação lê o sensor de chuva a cada 200 ms; chuva confirmada em 3 leituras seguidas (600 ms) fecha a válvula na hora e a confirmação informa o motivo (`rain_interlock`). | Firmware (`VALVE_RAIN_SAMPLE_EVERY_MS`, `VALVE_RAIN_DEBOUNCE_SAMPLES`, tarefa da válvula) | Lacuna |
| RN-031 | **Previsão para agendas:** se o controle climático estiver ligado e a estação tiver coordenadas, o agendador consulta a Open-Meteo; probabilidade de chuva **≥ 70 % nas próximas 3 h** cancela a irrigação (motivo `weather_ai` no histórico). | Agendador (`check_rain_forecast`, `RAIN_PROB_THRESHOLD_PCT`, `WEATHER_FORECAST_WINDOW_HOURS`) | [`test_scheduler_v5_28_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_28_0.py) (chuva prevista bloqueia; fora da janela não bloqueia; horários em UTC) |
| RN-032 | **Open-Meteo fora do ar:** 1 nova tentativa (tempo-limite de 5 s cada); se falhar, a agenda **segue** normalmente. Motivo: a previsão é uma economia de água, não uma proteção; as proteções são os sensores locais (RN-022 itens 4 a 7). A resposta é guardada por hora e por coordenada durante a execução. Desde o agendador 5.35.0 uma resposta em **formato inesperado** conta como fora do ar: a agenda segue. | Agendador (`check_rain_forecast`) | [`test_regras_agendador.py`](../../cloud/aws/tests/caracterizacao/test_regras_agendador.py) (2 falhas de 5 s → segue; falha e depois resposta → usa a resposta; guardada por hora e coordenada; falha no ciclo não impede a rega); [`test_scheduler_v5_35_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_35_0.py) (4 respostas em formato inesperado → segue) |
| RN-033 | **Aviso de "chuva provável" no site** (só aviso, não mexe em agendas): tendência da pressão em 3 h = leitura atual − mediana das leituras de ~3 h atrás. Risco **alto** se a pressão caiu ≥ 1,6 hPa e a previsão das próximas 6 h dá ≥ 50 %, ou caiu ≥ 3,6 hPa e a previsão dá ≥ 30 %. Se caiu ≥ 3,6 hPa e a previsão não concorda: **atenção** ("pressão caindo rápido"). Quedas menores são ignoradas (a pressão varia 1–2 hPa por dia naturalmente). | Site ([`pressureTrend.ts`](../../apps/web/src/features/telemetry/model/pressureTrend.ts)) | [`web_5670.test.ts`](../../apps/web/src/test/web_5670.test.ts) |

> **Por que dois critérios de chuva (RN-031 e RN-033)?** Têm propósitos diferentes. Cancelar uma
> irrigação é uma ação: exige uma previsão forte (70 % em 3 h). O aviso no site é informação: combina
> o barômetro da própria estação com a previsão e pode ser mais sensível.

## 4. Segurança física da estação

Detalhes de cada falha e da reação do sistema ficam nos [modos de falha](../operacao/modos-de-falha.md). Aqui
ficam as regras que o usuário percebe.

| ID | Regra | Onde é garantida | Prova |
|---|---|---|---|
| RN-040 | **Estado seguro = válvula fechada.** Ao ligar a placa, a válvula começa fechada. | Firmware (`valve_controller`) | Lacuna |
| RN-041 | **Sem nuvem por 3 min com a válvula aberta → fecha.** A estação não depende da internet para parar de irrigar. | Firmware (`VALVE_OFFLINE_FAILSAFE_MS`) | Lacuna |
| RN-042 | **Guarda independente da válvula:** a cada 500 ms confere o prazo; passou do prazo +5 s, ou a tarefa da válvula ficou 3 s sem dar sinal de vida → fecha e registra falha (`failsafe`). Desde o firmware 5.35.1 a guarda também fecha se o prazo guardado for impossível (mais de 900 s à frente) e lê o pino de volta: estado "fechada" com o pino no nível de aberta por 1 s → reafirma o nível fechado. | Firmware (`VALVE_GUARD_*`, `core/valve_guard.h`) | [`valve_guard_host_test.cpp`](../../firmware/station/test_host/valve_guard_host_test.cpp) |
| RN-043 | **Modo seguro:** uma série de quedas de energia (brownout) ou de travamentos bloqueia o LIGAR por 30 min. | Firmware (`POWER_SAFE_MODE_DURATION_MS`, `CRASH_SAFE_MODE_DURATION_MS`) | [`health/test_health_v5291.cpp`](../../firmware/station/test_host/health/test_health_v5291.cpp) |
| RN-044 | **Sem nuvem por muito tempo:** com 5 min sem MQTT a estação reinicia só o rádio Wi-Fi; com 6 h faz um reinício limpo como último recurso. As leituras desse período ficam no cartão e são enviadas depois. | Firmware (`NET_WIFI_SOFT_RESET_EVERY_MS`, `NET_SUPERVISOR_MAX_OFFLINE_MS`) | Lacuna (provado em bancada: 12,3 h sem internet, 1.528 de 1.528 leituras) |
| RN-045 | **Botão físico de irrigação:** segurar 1 s liga por 5 min (padrão); com a válvula aberta, qualquer toque desliga. Botão preso por mais de 10 s é tratado como defeito: se foi ele que ligou, a válvula é desligada, e ele só volta a valer depois de solto. | Firmware (`BTN_*`) | Lacuna |

## 5. Usuário convidado (passe temporário)

| ID | Regra | Onde é garantida | Prova |
|---|---|---|---|
| RN-050 | Só o titular gera e revoga passes. Um passe vale de 5 a 240 min, tem o formato `AGRO-XXXX-XXXX` (32 símbolos possíveis em cada uma das 8 posições, gerados com `secrets`) e é de **uso único**. Gerar um passe novo encerra a sessão anterior. | SendCommand (`_handle_owner_generate_demo_pass`, `_handle_owner_revoke_demo_pass`, `DEMO_MAX_PASS_MINUTES`) | [`test_sendcommand_v5_31_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_31_0.py), [`test_sendcommand_v5_30_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_30_0.py) (resgate, uso único, limites do passe) |
| RN-051 | **Tentativas de resgate:** 6 por minuto por IP (guardado só como HMAC com chave secreta, ~2 min). 30 falhas em 15 min bloqueiam o resgate por 10 min, mas **só para códigos errados**: desde a função de comandos 5.46.0 o código certo entra mesmo durante o bloqueio, para que um desconhecido não consiga travar o passe de um convidado legítimo. O bloqueio vira sinal no log (`demo_pass_bruteforce_signal`). A mensagem de erro é sempre a mesma ("inválido, expirado ou já utilizado") para não revelar qual caso aconteceu. | SendCommand (`MAX_IP_CLAIM_ATTEMPTS_PER_MIN`, `MAX_DEMO_FAILED_ATTEMPTS`, `DEMO_LOCK_SEC`, `DEMO_LOCK_BLOCKS_VALID_CODE`) | [`test_sendcommand_v5_29_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_29_0.py) (tentativas por IP, bloqueio), [`test_sendcommand_v5_31_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_31_0.py) (resposta 403 idêntica, com atraso) e [`test_demo_passe_v546.py`](../../cloud/aws/tests/caracterizacao/test_demo_passe_v546.py) (código certo entra durante o bloqueio; errado continua recusado sem gravar nada) |
| RN-052 | O convidado só liga e desliga a válvula: no máximo **5 min por acionamento**, **30 min no total por sessão** e um intervalo entre um LIGAR e outro (padrão do código: 60 s). Ajustes da estação e OTA são só do titular. | SendCommand (`DEMO_ALLOWED_ACTIONS`, `DEMO_MAX_ON_DURATION_SEC`, `DEMO_MAX_ON_SECONDS_PER_SESSION`, `DEMO_ON_COOLDOWN_SEC`) | [`test_sendcommand_v5_29_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_29_0.py) (duração, intervalo e cota nos limites exatos), [`test_sendcommand_v5_30_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_30_0.py) (respostas 403/429 com motivo) |
| RN-053 | Agendas do convidado: até 5 (espaços fixos ligados à sessão), no máximo 5 min cada, só as próprias. Quando a sessão acaba, as agendas dele são pausadas e não disparam. | Regras do Firestore (`demoScheduleSlotIds`, `isDemoScheduleDurationOk`); Agendador (RN-022 item 1) | R27–R31; agenda do convidado no agendador: [`test_scheduler_v5_26_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_26_0.py) (5 min no máximo, cota, sessão encerrada pausa) |
| RN-054 | O convidado vê uma **visão reduzida** da estação (`demo_view`): coordenadas arredondadas para 1 casa decimal (~11 km), sem dados do titular. | SendCommand (`_build_sanitized_demo_view_doc`, `DEMO_COORD_DECIMALS`) | R13–R15; [`test_sendcommand_v5_31_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_31_0.py) (casas decimais das coordenadas) |
| RN-055 | O convidado lê **todo** o histórico da estação (decisão de produto: a demonstração mostra o sistema completo), mas não exclui nada. | Regras do Firestore (`history`) | R24, R41 |
| RN-056 | **Leituras da estação (`GET /telemetry`, desde a função de leituras 5.30.0):** limite por minuto, em janela fixa de 60 s: titular 120, convidado 60 **por sessão**. Leitura curta (só as últimas, até 10) custa 1; consulta por período, gráfico ou página grande custa 5. Estourou: 429 com `Retry-After`, antes de ler qualquer dado. O convidado recebe só os campos que o site mostra (lista fechada); um campo novo da estação não aparece para ele até alguém decidir. O titular recebe a leitura inteira. | GetTelemetry (`TEL_RATE_OWNER_PER_MIN`, `TEL_RATE_DEMO_PER_MIN`, `_request_cost`, `GUEST_*_FIELDS`) | [`test_get_telemetry_v530.py`](../../cloud/aws/tests/test_get_telemetry_v530.py) (orçamentos, custos, 429 antes da leitura, plano B em RAM, lista do convidado conferida contra o código do site) |
| RN-083 | **Gráficos de períodos longos (`GET /telemetry?agg=auto`, desde a função de leituras 5.31.0):** a leitura bruta nunca é apagada nem alterada; os gráficos leem **resumos de 15 minutos** (quantidade, média, mínima e máxima por sensor), mantidos por uma função que recalcula o intervalo a partir da leitura bruta a cada gravação, inclusive leitura atrasada ou repetida. Até 6 horas o gráfico usa a leitura bruta; acima disso, os resumos mais os últimos 30 minutos da leitura bruta. O servidor escolhe o tamanho do ponto para caber em até 400 pontos e aceita até 400 dias. Leitura inválida (solo com falha, sensor de ar fora, pressão fora de 300–1100 hPa, relógio errado) não entra em média nenhuma. **Desde os resumos 5.1.0 / leituras 5.32.0 / site 5.86.1 (DATA-QUAL-01/02):** leitura fisicamente impossível também fica fora (ar inteiro com temperatura fora de −20..70 °C ou umidade fora de (0, 100] %; solo com o ADC fora de 100..4080), e períodos em **quarentena** (teste ou sensor com defeito, listados no código com o motivo e aprovados pelo titular) saem dos resumos sem apagar a leitura bruta. Sem os resumos, a resposta volta ao modo de janela comum. Posse da estação, limite de pedidos (RN-056) e lista de campos do convidado valem igual. | TelemetryRollup (`recompute`, `extract_values`, `put_rollup` com `rev`); GetTelemetry (`_agg_query`, `AGG_ROLLUP_LADDER`, `MAX_AGG_WINDOW_SEC`, `AGG_TAIL_SEC`) — [ADR 0017](../adr/0017-fifteen-minute-rollups-for-long-charts.md) | [`test_telemetry_rollup_v500.py`](../../cloud/aws/tests/test_telemetry_rollup_v500.py) (repetição, atraso, apagamento, trava, formato, só grava na tabela de resumos); [`test_get_telemetry_v531.py`](../../cloud/aws/tests/test_get_telemetry_v531.py) (resumo + ponta, fuso, convidado, queda para o modo comum, mesma regra de validade nas duas funções); site: [`web_586.test.ts`](../../apps/web/src/test/web_586.test.ts) |

## 6. Histórico (logs) e auditoria

| ID | Regra | Onde é garantida | Prova |
|---|---|---|---|
| RN-060 | Só o backend escreve no histórico; nenhum cliente cria ou altera um registro. | Regras do Firestore | R26, R44 |
| RN-061 | O titular pode excluir registros comuns, inclusive em lote. **Alertas de segurança** (incluindo comandos não reconhecidos) ficam protegidos por 30 dias, e um lote que contenha um deles é recusado inteiro. | Regras do Firestore (`isProtectedSecurityLog`) | R40, R45–R50 |
| RN-062 | Toda agenda que não disparou deixa no histórico o motivo (OTA, válvula ocupada, telemetria velha, chuva, solo úmido, previsão…). Desde o agendador 5.35.0 também o **erro interno** ("não executada: erro interno", só com o código do erro), gravado na última tentativa da ocorrência. Desde o agendador 5.36.0: se quem ocupava a válvula era **outra agenda**, o registro diz qual ("a válvula estava em uso pela agenda "<nome>"", `skip_code = schedule_overlap`); e a ocorrência que o agendador **não chegou a processar** (função parada por 2 minutos ou mais) é registrada em até 1 hora como "não executada" (`skip_code = missed_tick`), sem regar atrasado. | Agendador (`save_history_log`, `_sweep_missed_occurrences`) | [`test_regras_agendador.py`](../../cloud/aws/tests/caracterizacao/test_regras_agendador.py) (cada motivo de pulo grava um registro `skipped` com a mensagem); [`test_scheduler_v5_35_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_35_0.py) (erro interno: nada na primeira tentativa, registro na última, sem o texto da exceção); [`test_scheduler_v5_36_0.py`](../../cloud/aws/tests/caracterizacao/test_scheduler_v5_36_0.py) (agenda que ocupava a válvula citada pelo nome; ocorrência perdida registrada uma vez, sem publicar comando) |

## 7. Configurações da estação

Só o titular altera, e só estes campos, nestas faixas. Qualquer outro campo é recusado.

| Campo | Faixa | Observação |
|---|---|---|
| `device_name` | 1 a 60 caracteres | |
| `target_soil_moisture` | 0 a 100 % | RN-024 |
| `manual_valve_duration_s` | 10 a 900 s | duração padrão do botão LIGAR no site, em segundos (desde o site 5.73.0; R52–R54) |
| `manual_valve_duration` | 1 a 15 min | o mesmo padrão em minutos, para leitores antigos: o site grava os dois, com os segundos **arredondados ao minuto mais próximo** e mantidos entre 1 e 15 (ex.: 10 s → 1 min, 90 s → 2 min). Sem `manual_valve_duration_s`, o site usa este campo × 60 |
| `timezone_offset` | −12 a +14 h | RN-021 |
| `enable_weather_control` | sim/não | RN-031 |
| `latitude` / `longitude` | −90…90 / −180…180 | |
| `capabilities` | 1 a 5 de: `air`, `soil`, `light`, `rain`, `uv` | sensores que a estação tem |
| `telemetry_interval_ms` | 10 s a 1 h | mesma faixa no servidor e no firmware |
| `soil_raw_dry` / `soil_raw_wet` | 100 a 4080 (ADC), seco − úmido ≥ 100 | calibração do sensor de solo |

Garantido em: Regras do Firestore (`areAllowedSettingsFieldsValid`), SendCommand e firmware
(`config_validator`). Prova: R06, R07, R08, R09.

## 8. Atualização de firmware (OTA)

| ID | Regra | Onde é garantida | Prova |
|---|---|---|---|
| RN-080 | Só o titular atualiza. Só a versão **publicada** para a estação pode ser instalada; o cliente não escolhe o arquivo (o campo `s3_key` é recusado). | SendCommand (`action == "ota"`) | [`test_sendcommand_v5_32_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_32_0.py) (`s3_key` recusado, versão publicada, convidado 403) |
| RN-081 | Bloqueios: mesma versão, versão mais antiga (*downgrade*), versão atual desconhecida, estação não pronta (recém-ligada ou com reconexão recente). | SendCommand (`ota_same_version`, `ota_downgrade_blocked`, `_ota_station_not_ready`) | [`test_sendcommand_v5_32_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_32_0.py) (mesma versão, *downgrade*, versão desconhecida, pré-lançamento) |
| RN-082 | Toda imagem é assinada (ECDSA P-256) e conferida no servidor e na estação; o link de download vale 15 min (faixa 15–30 min no servidor); a estação confere tamanho, SHA-256 e assinatura antes de trocar de partição e volta sozinha para a versão anterior se a nova não se provar saudável. | SendCommand (`OTA_REQUIRE_SIGNATURE`, `OTA_PRESIGNED_URL_TTL_SEC`); firmware (`ota_signature`, `ota_manager`) — [ADR 0004](../adr/0004-signed-ota-without-secure-boot.md) | [`ota_robustez`](../../cloud/aws/tests/test_ota_robustez_v539.py) (servidor); bancada (3 de 3 imagens adulteradas recusadas); [`test_sendcommand_v5_32_0.py`](../../cloud/aws/tests/caracterizacao/test_sendcommand_v5_32_0.py) (assinatura ECDSA válida e adulterada, link nunca registrado em log) |

---

## Como manter este documento

- Mudou uma regra no código? Atualize a linha aqui **no mesmo Pull Request** e cite o número da regra
  no commit.
- Regra nova recebe o próximo número livre da seção. Regra que deixou de valer fica com
  **revogada em <versão>** em vez de ser apagada.
- Fechar uma lacuna = escrever o teste e trocar "Lacuna" pelo link dele.
