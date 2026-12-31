"""
=====================================================================================
ARQUIVO: backend/LambdasFuncs/AgroSmart_Scheduler_Logic/AgroSmart_Scheduler_Logic.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca (Fase 1B — Limites das Agendas Demo)
DATA DE CRIACAO: 2026-02-18 07:00
ULTIMA ATUALIZACAO: 2026-12-26T12:00:00Z (UTC)
VERSAO: v5.36.0 — O histórico diz qual agenda ocupava a válvula quando duas se cruzam, registra a
        agenda que não rodou porque o agendador ficou sem executar, e a trava do OTA vale 15 min
        com o download em andamento
=====================================================================================
CHANGELOG v5.36.0 (2026-12-25; fila da auditoria das Lambdas de 23/12):
- SCH-OVERLAP-RUN-01: agenda pulada porque OUTRA AGENDA ocupava a válvula ganha
  `skip_code="schedule_overlap"` (antes o genérico `valve_busy`), os campos `blocking_schedule_id`,
  `blocking_schedule_label` e `blocking_command_id` e a mensagem "a válvula estava em uso pela agenda
  "<nome>"". O nome vem do comando que tem a reserva (`commands/{current_command_id}.schedule`); se a
  leitura falhar, o registro sai sem o nome (WARN `overlap_holder_read_failed`). Válvula ocupada por
  comando manual, botão ou emergência continua como antes (`valve_busy`, mesmo texto).
- SCH-ITEM-NOHIST-01 (parte b): varredura de ocorrência perdida. A cada 5 minutos, depois das agendas
  do minuto, procura ocorrências de 3 a 60 minutos atrás sem comando e sem registro no histórico e
  grava `skipped` com `skip_code="missed_tick"` ("Não executada: o agendador ficou sem rodar no
  horário desta agenda"), mais WARN `schedule_occurrence_missed`. NÃO rega atrasado. Fica de fora a
  agenda criada ou alterada depois do próprio horário (`update_time` do documento), de estação sem
  dono ou de outro fuso. Mesmo `command_id` da ocorrência: repetir não duplica. No máximo 20 registros
  por varredura. Contagem sem gravar por invocação manual com IAM: `{"agrosmart_missed_dryrun": true}`.
- OTA-LOCK-TTL-01 (parte do agendador; revisão de 26/12): com o download do OTA confirmado pela estação
  (`ota_status.status == "started"`), a trava vale até `started_epoch + OTA_DOWNLOAD_LOCK_SECONDS`
  (900 s), como na SendCommand 5.47.0. Antes soltava em 300 s: a rega agendada entre 5 e 15 min do
  download era enviada, a estação recusava e a agenda ficava com o motivo errado. Agora é pulada com
  "OTA em andamento" (`skip_code="ota_in_progress"`). Variável nova `OTA_DOWNLOAD_LOCK_SECONDS`
  (300 a 1800; sem ela vale 900).
- Nada muda em: o que rega e quando fora de um OTA, a reserva da válvula, fuso, convidado, previsão, as
  outras varreduras e os nomes dos eventos de log que já existiam.
CHANGELOG v5.35.0 (2026-12-24; auditoria das Lambdas de 23/12, docs/auditorias/2026-12-23-auditoria-lambdas.md):
- SCH-FUTURE-TS-01: a "última leitura" é buscada com `timestamp <= agora + MAX_FUTURE_CLOCK_SKEW_SEC`.
  Antes vinha a de MAIOR horário; uma única leitura com o relógio adiantado escondia as boas e toda
  agenda pulava por "telemetria indisponível" até o tempo real alcançar aquele horário. Se a consulta
  com limite falhar, volta sozinha à consulta antiga (WARN `telemetry_bounded_query_failed`).
- SCH-WEATHER-SHAPE-01: resposta da previsão em formato inesperado vale como "clima indisponível"
  (WARN `weather_response_invalid`) e a agenda prossegue, igual a quando a Open-Meteo está fora do ar.
  Antes gerava exceção: a agenda não rodava e não deixava registro.
- SCH-ITEM-NOHIST-01 (parte a): erro interno ao processar uma agenda, na última tentativa da
  ocorrência (o minuto de tolerância), grava no histórico "Não executada: erro interno"
  (`skip_code="internal_error"`, com o código do erro, nunca o texto). Antes só existia o log.
  `settings.telemetry_interval_ms` inválido deixa de derrubar a agenda (vale 30 s).
- CMD-PUBFAIL-LOCK-01 (lado do agendador): quando a AWS RECUSA a publicação (acesso negado, pedido
  inválido, limite de chamadas), o comando não saiu da nuvem: a reserva da válvula é solta na hora
  (`confirmation_source="publish_rejected"`). Antes ficava presa até vencer (até ~17 min) e outro
  LIGAR recebia "válvula ocupada". Falha de entrega INCERTA (tempo esgotado, erro interno) mantém a
  reserva, como antes.
- CMD-RETRY-EXP-01 (ponta do agendador): o reenvio de um `publish_failed` só acontece dentro da
  validade ORIGINAL do comando (`on_expires_epoch`); vencida ou ausente, não publica de novo
  (`retry_expired`, WARN `schedule_retry_expired`). Antes ganhava emissão e validade novas.
- CFG-INT-01: as variáveis numéricas passam pelo leitor seguro `_env_int` (valor inválido ou fora da
  faixa = padrão, com WARN `config_env_invalid` no primeiro ciclo, só com o NOME da variável); `TZ_NAME`
  inválido vale UTC−3 em vez de derrubar todo ciclo.
- Nada muda em: horários, fuso, convidado, meta de umidade, OTA, idempotência e varreduras.
CHANGELOG v5.34.0 (2026-12-14, pacote do agendador antes do jardim; backlog § 2.2 item 3):
- SCH-TARGET-01: meta de umidade ausente ou inválida passa a valer 60 % (`DEFAULT_TARGET_SOIL_MOISTURE`,
  o MESMO padrão do site em `device.schema.ts`), não mais 100 %. A tela e a decisão voltam a concordar.
  O pulo/rega registra `extra.target_source="default"` e o log WARN `schedule_target_default_used`.
  Escolha: sem meta a agenda CONTINUA regando com 60 % (o que o titular vê na tela). Pular a rega
  pararia o jardim em silêncio, que é pior para a planta do que regar até a meta que o site mostra.
- SCH-TOCTOU-01: a transação da reserva relê `owner_uid` e a meta e compara com os usados na decisão
  "solo já úmido". Meta diferente -> `decision_changed`; o ciclo relê a estação e reavalia UMA vez
  (sem HTTP dentro da transação; a telemetria é a mesma do ciclo). Dono diferente ou ausente -> aborta.
- ERR-LEAK-01 (parte do agendador): `commands/{id}.error` grava só o código (`_safe_error_code`, igual à
  SendCommand 5.45.0), nunca o texto da exceção (o botocore põe o endereço do IoT Core). O log também
  sai mascarado (`_mask_error_text`).
- WATER-AVOID-DUP-01: regravar o histórico da mesma ocorrência preserva `water_avoided_counted` e os
  litros contados (`water_avoided_counted_l`/`_code`): úmido -> telemetria velha -> úmido soma 1 vez só.
- SCH-01: (a) teto de `MAX_SCHEDULES_PER_DEVICE` (20) agendas por estação também no servidor: além
  das 20 primeiras (ordem do ID), a agenda é pulada com `skip_code="schedule_limit"`; a contagem é feita
  uma vez por estação no ciclo e só quando alguma agenda dela vai disparar. (b) `duration_s` só vale
  na faixa das regras (10..900 s); fora dela cai nos minutos, como já acontecia com 0 ou 5000.
- SCH-UNACK-01 (decisão do titular 14/12 22:00Z, depois da conferência do Firestore: 39 pendentes, ~16 manuais
  antigos nunca marcados): a varredura dos manuais sem confirmação lia os 20 primeiros `pending` em ordem de ID
  (aleatória) e os já marcados ocupavam as vagas para sempre. Agora lê só a janela `UNACKED_LOOKBACK_SEC` (6 h),
  do mais novo para o mais velho, em páginas de 20 (até `UNACKED_MAX_PAGES`), com o índice composto
  `commands (last_status ASC, created_epoch DESC)`. Sem o índice (FAILED_PRECONDITION) volta sozinha à consulta
  antiga com WARN `unacked_sweep_window_fallback`: o deploy não depende da ordem. Marcação única dos antigos por
  invocação manual com IAM `{"agrosmart_unacked_backfill": "DIAGNOSTICO"|"CONFIRMO"}` (janela de 90 dias); a marca
  é a mesma da varredura (um ACK atrasado ainda corrige tudo).
- Nada muda em: horários, fuso, convidado, previsão, OTA, idempotência, varredura de agendas e de OTA.
CHANGELOG v5.33.0 (2026-12-12, WATER-04, roadmap docs/roadmap/consumo-de-agua.md, fase 2):
- Todo registro `skipped` ganha `extra.skip_code` (código estável para BI; a mensagem em português
  continua igual): rain_forecast, rain_sensor, soil_wet, soil_fault, telemetry_stale, valve_busy,
  ota_in_progress, demo_expired, demo_limit (ou `other`).
- Só os pulos "inteligentes" (rain_forecast, rain_sensor, soil_wet) com calibração de vazão em
  `devices/{id}.water_config` gravam `extra.water_avoided_l` (vazão x duração da agenda, com o teto do
  convidado) e somam em `devices/{id}/water_daily/{AAAA-MM-DD}.avoided_l.<código>` na MESMA transação
  do registro, uma vez por ocorrência (marca `water_avoided_counted`). Falha, conflito, OTA e limite do
  convidado NÃO contam como água evitada.
- Nada muda nas regras de disparo, bloqueios, idempotência, convidado ou previsão.
CHANGELOG v5.32.0 (2026-12-11, SCH-DUR-S-01; a 5.31.0 foi revertida em 08/12 e não é base desta):
- A agenda pode trazer `duration_s` (int, 1..MAX_VALVE_DURATION_S; o site grava 10..900), igual à rega
  manual. Quando existe e é válido, vale ele; senão, vale `duration_minutes` * 60 como antes. Agendas
  antigas (só minutos) não mudam. `True`/`False`, texto, fração e valor fora da faixa são ignorados
  (cai nos minutos), nunca viram 1 s.
- O teto do convidado (`DEMO_MAX_ON_DURATION_SEC`, 300 s) e o da válvula continuam aplicados depois.
CHANGELOG v5.30.0 (2026-12-07, BE-OTA-1):
- Caso real de 06/12: um pedido de OTA publicado com a estação reiniciando se perdeu (MQTT
  limpo) e `devices/{id}.ota_status` ficou `in_progress`/`pending` para sempre (o site já
  mostrava "Sem resposta" pelo prazo; o Firestore, o histórico e outras telas não).
- Na mesma varredura de 5 min dos comandos manuais, `ota_status` em andamento sem sinal:
  `pending` (nenhum `received`) há mais de `OTA_NO_ACK_GRACE_SEC` (120 s) -> motivo
  `ota_not_delivered`; `received`/`started` sem novo sinal há mais de
  `OTA_ACTIVE_TIMEOUT_SEC` (900 s; o download retomável do firmware 5.29.0 dura até 8 min)
  -> `ota_no_ack_timeout`. `awaiting_reboot` (reinício/verificação) fica com a
  PresenceToFirestore.
- Marca na mesma transação (relê antes de escrever): `ota_status` -> `failed` (merge: mantém
  versão, comando e prazos), espelho em `demo_view/current`, `confirmation="timeout"` no
  comando (o `last_status` NÃO muda: um ACK atrasado da estação ainda corrige tudo) e histórico
  `cmd-<id>` `status="unconfirmed"`, `event_code="OTA_NO_ACK_TIMEOUT"` (só se ainda não existe).
- Invocação manual `{"agrosmart_ota_stale_dryrun": true}` só conta (nada é gravado).
CHANGELOG v5.29.0 (2026-12-01, achados do teste E2E de fuso):
- O histórico (`history/cmd-*`, inclusive regas puladas) e o comando (`schedule.tz_offset`)
  passam a gravar `station_tz_offset`: o fuso da estação NO MOMENTO da rega. O site 5.51.0
  mostra cada evento no fuso em que aconteceu (antes usava o fuso atual da estação).
- Novo log INFO `schedule_dispatched` (schedule_id, command_id, tz_offset, horário local,
  duração) quando o comando é publicado: antes o disparo só aparecia no contador
  `executed`, e a auditoria não conseguia achar a agenda pelos logs.
- Somente campos e logs novos: nenhuma regra de disparo, bloqueio ou idempotência mudou.
CHANGELOG v5.28.0 (2026-11-30, defeito de fuso):
- DEFEITO: o "agora" era único (`TZ_NAME`, Brasília) e `settings.timezone_offset` nunca
  era lido. Uma agenda das 06:00 de uma estação em UTC−4 disparava às 05:00 locais.
- A cada ciclo, descobre os deslocamentos em uso lendo `devices` (só o campo
  `settings.timezone_offset`, cache de `TZ_OFFSET_CACHE_TTL_SEC` = 60 s no contêiner).
  Valor ausente/inválido = deslocamento atual de `TZ_NAME` (−3; Brasília não tem horário
  de verão desde 2019). Falha na descoberta = só o grupo padrão (comportamento antigo).
- Para cada deslocamento: dia da semana, horário e tolerância do minuto anterior locais e
  a MESMA consulta `collection_group("schedules")` (mesmo índice, sem índice novo).
- Cada agenda achada só segue se a estação estiver no deslocamento do grupo; a transação
  revalida o deslocamento (edição concorrente = `timezone_changed`, sem disparo).
- `command_id` usa a data/hora LOCAIS da estação: para UTC−3 os ids são idênticos aos da
  v5.27.0 (idempotência preservada na troca de versão).
- Previsão de chuva pedida e comparada em UTC (antes: horários de São Paulo comparados com
  o "agora" de Brasília). Janela (3 h) e limiar inalterados; cache por (lat, lon, hora UTC).
- Logs: `tz_offset` em cada decisão, grupos no `scheduler_tick`, `fw_backend` = v5.28.0.
- Inalterados: bloqueios (OTA, válvula, telemetria, solo, chuva), Demo, idempotência,
  varreduras de confirmação e de comandos manuais sem confirmação.
CHANGELOG v5.27.0 (2026-11-24, Fase 4.0-E E4 / backlog FS-01):
- Varredura a cada `UNACKED_SWEEP_EVERY_MIN` (5) minutos: comando MANUAL on/off que
  continua `pending` depois de `UNACKED_COMMAND_GRACE_SEC` (150 s = validade de 120 s
  + folga; depois disso a placa recusaria o comando de qualquer jeito) ganha
  `confirmation="timeout"` e um registro no histórico `cmd-<id>` com
  `status="unconfirmed"` e `reason="no_ack_timeout"`.
- NÃO altera `status`/`last_status` do comando nem o `state` da estação: se o ACK
  chegar atrasado, a AckToFirestore atualiza o comando e o histórico normalmente.
- Agendas continuam no fluxo próprio (`schedule_confirmation_due_epoch`). OTA/config
  ficam de fora. Consulta por estação (índice automático), sem índice novo; custo
  ~10 leituras a cada 5 min. Falhas viram WARN (não sujam a métrica de erro).
CHANGELOG v5.26.0 (2026-11-22):
- Fase 1B (Limites Unificados da Sessão Demo em Agendamentos):
  * Adiciona helper resiliente `_env_int` (não quebra cold start com env inválido) e
    as constantes alinhadas ao SendCommand: `DEMO_MAX_ON_DURATION_SEC=300`,
    `DEMO_ON_COOLDOWN_SEC=60` e `DEMO_MAX_ON_SECONDS_PER_SESSION=1800`.
  * Adiciona função pura `_evaluate_demo_schedule_limits(demo_auth, duration_s, now_epoch)`
    com a mesma semântica de espera (`demo_cooldown`) e cota (`demo_quota_exhausted`)
    do acionamento manual em `SendCommand`.
  * Aplica teto de duração (`min(effective_duration_s, DEMO_MAX_ON_DURATION_SEC)`)
    para agendas com `created_by_demo is True` dentro de `_tx_schedule`, cortando
    também agendas Demo antigas de até 15 min sem rejeitá-las.
  * Cobra `demo_on_seconds_used` e atualiza `demo_last_on_epoch` em `private/demo_auth`
    na mesma transação ACID quando a agenda Demo é aceita (`not is_retry`), e registra
    skip final em `history` retornando `("demo_limit", <motivo>, ...)` sem alterar
    `state` nem a agenda quando recusada. Retries de `publish_failed` não cobram de novo.
  * Evita ler ou alterar `private/demo_auth` para agendas do Operador Titular.
  * Trata `tx_status == "demo_limit"` no `lambda_handler` como `skipped += 1` com log
    estruturado `demo_schedule_limit_rejected` (usando apenas `sha256(demo_sid)[:8]`).

PROPÓSITO ARQUITETURAL:
Motor de agendamento inteligente acionado a cada minuto pelo Amazon EventBridge
(`rate(1 minute)`). Avalia todos os agendamentos ativos para o dia da semana e
minuto atuais, cruzando dados dos sensores de borda no DynamoDB com a previsão
meteorológica hiperlocal (Open-Meteo API).
=====================================================================================
"""

import base64
import contextvars
import datetime
import hashlib
import hmac
import json
import math
import os
import random
import re
import time
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import boto3

# --- INICIO HELPER SSM PARAMETER STORE GRATUITO (FINOPS ZERO-COST) ---
_agro_ssm_client = None


def _agro_fetch_secret_or_ssm(secret_id: str, region_name: str = "us-east-2", boto_cfg=None) -> dict:
    global _agro_ssm_client
    clean_id = (secret_id or "").strip()
    if clean_id.startswith("/"):
        if _agro_ssm_client is None:
            _agro_ssm_client = boto3.client("ssm", region_name=region_name, config=boto_cfg)
        param = _agro_ssm_client.get_parameter(Name=clean_id, WithDecryption=True)
        return {"SecretString": param["Parameter"]["Value"]}
    sm_cli = boto3.client("secretsmanager", region_name=region_name, config=boto_cfg)
    return sm_cli.get_secret_value(SecretId=clean_id)
# --- FIM HELPER SSM PARAMETER STORE ---


import pytz
from boto3.dynamodb.conditions import Key
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError
from google.cloud import firestore
from google.oauth2 import service_account


def _env_int(
    name: str,
    default: int,
    min_val: Optional[int] = None,
    max_val: Optional[int] = None,
) -> int:
    """Lê variável de ambiente inteira com fallback seguro para não quebrar o cold start.

    v5.35.0 (CFG-INT-01): valor recusado (não inteiro ou fora da faixa) fica anotado em
    `_ENV_INT_REJECTED` (só o nome) e sai num WARN no primeiro ciclo.
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        parsed = int(raw.strip())
    except (TypeError, ValueError):
        _ENV_INT_REJECTED.append(name)
        return default
    if min_val is not None and parsed < min_val:
        _ENV_INT_REJECTED.append(name)
        return default
    if max_val is not None and parsed > max_val:
        _ENV_INT_REJECTED.append(name)
        return default
    return parsed


_ENV_INT_REJECTED: List[str] = []


# =====================================================================================
# CONFIGURAÇÕES GERAIS E CONSTANTES DE SEGURANÇA
# =====================================================================================
AWS_REGION = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "us-east-2"
TZ_NAME = os.getenv("TZ_NAME", "America/Sao_Paulo")
# v5.28.0: fuso por estação (deslocamento fixo em horas, mesmo contrato das regras v5.32.0)
TZ_OFFSET_MIN_HOURS = -12
TZ_OFFSET_MAX_HOURS = 14
TZ_FALLBACK_OFFSET_HOURS = -3
TZ_OFFSET_CACHE_TTL_SEC = _env_int("TZ_OFFSET_CACHE_TTL_SEC", 60, min_val=0, max_val=900)
TZ_MAX_DEVICES = _env_int("TZ_MAX_DEVICES", 200, min_val=1, max_val=1000)
IOT_TOPIC_PREFIX = os.getenv("IOT_TOPIC_PREFIX", "agrosmart/v5").strip().strip("/")
IOT_DATA_ENDPOINT_URL = (
    os.getenv("IOT_DATA_ENDPOINT_URL", "").strip()
    or os.getenv("IOT_DATA_ENDPOINT", "").strip()
    or None
)

DYNAMO_TABLE = (
    os.getenv("DYNAMO_TABLE")
    or os.getenv("DYNAMODB_TABLE")
    or os.getenv("DYNAMODB_TABLE_NAME")
    or "AgroTelemetryData_V5"
)
DYNAMO_REGION = (
    os.getenv("DYNAMO_REGION")
    or os.getenv("DYNAMODB_REGION")
    or os.getenv("AWS_REGION")
    or AWS_REGION
)

DYNAMODB_PARTITION_KEY = os.getenv("DYNAMODB_PARTITION_KEY", "device_id")
DYNAMODB_SORT_KEY = os.getenv("DYNAMODB_SORT_KEY", "timestamp")

# v5.35.0 (CFG-INT-01): antes eram `int(os.getenv(...))`; um valor inválido impedia a função de carregar.
TELEMETRY_MAX_AGE_SEC = _env_int("TELEMETRY_MAX_AGE_SEC", 180, min_val=30, max_val=86400)
MAX_FUTURE_CLOCK_SKEW_SEC = _env_int("MAX_FUTURE_CLOCK_SKEW_SEC", 60, min_val=0, max_val=3600)
MAX_VALVE_DURATION_S = _env_int("MAX_VALVE_DURATION_S", 900, min_val=1, max_val=900)
MAX_SCHEDULES_PER_TICK = _env_int("MAX_SCHEDULES_PER_TICK", 50, min_val=1, max_val=500)
# v5.34.0 (SCH-01): mesmos limites do site e das regras do Firestore
MAX_SCHEDULES_PER_DEVICE = _env_int("MAX_SCHEDULES_PER_DEVICE", 20, min_val=1, max_val=200)
MIN_SCHEDULE_DURATION_S = 10
# v5.34.0 (SCH-TARGET-01): o mesmo padrão do site (`device.schema.ts`, `deviceRepository.ts`)
DEFAULT_TARGET_SOIL_MOISTURE = 60.0
WEATHER_FORECAST_WINDOW_HOURS = _env_int("WEATHER_FORECAST_WINDOW_HOURS", 3, min_val=1, max_val=24)
RAIN_PROB_THRESHOLD_PCT = _env_int("RAIN_PROB_THRESHOLD_PCT", 70, min_val=0, max_val=100)
COMMAND_TTL_SECONDS = _env_int("COMMAND_TTL_SECONDS", 120, min_val=30, max_val=600)
STALE_LOCK_GRACE_SEC = _env_int("STALE_LOCK_GRACE_SEC", 15, min_val=0, max_val=300)
OTA_LOCK_TTL_SECONDS = _env_int("OTA_LOCK_TTL_SECONDS", 300, min_val=60, max_val=3600)
# v5.36.0 (OTA-LOCK-TTL-01): mesma variável, padrão e faixa da SendCommand 5.47.0 (teste de contrato)
OTA_DOWNLOAD_LOCK_SECONDS = _env_int("OTA_DOWNLOAD_LOCK_SECONDS", 900, min_val=300, max_val=1800)
SAFE_REMAINING_TIME_MS = _env_int("SAFE_REMAINING_TIME_MS", 2500, min_val=0, max_val=60000)

# v5.27.0 (E4): comandos manuais sem confirmação
UNACKED_COMMAND_GRACE_SEC = _env_int("UNACKED_COMMAND_GRACE_SEC", 150, min_val=60, max_val=3600)
UNACKED_SWEEP_EVERY_MIN = _env_int("UNACKED_SWEEP_EVERY_MIN", 5, min_val=1, max_val=60)
UNACKED_MAX_DEVICES = _env_int("UNACKED_MAX_DEVICES", 25, min_val=1, max_val=200)
UNACKED_MAX_PER_DEVICE = _env_int("UNACKED_MAX_PER_DEVICE", 20, min_val=1, max_val=200)
# v5.34.0 (SCH-UNACK-01): janela da varredura (mais novo -> mais velho) e páginas por estação
UNACKED_LOOKBACK_SEC = _env_int("UNACKED_LOOKBACK_SEC", 6 * 3600, min_val=600, max_val=7 * 86400)
UNACKED_MAX_PAGES = _env_int("UNACKED_MAX_PAGES", 5, min_val=1, max_val=50)
UNACKED_BACKFILL_LOOKBACK_SEC = 90 * 86400
UNACKED_BACKFILL_MAX_PAGES = 20
# v5.30.0 (BE-OTA-1): pedido de OTA sem resposta da estação
OTA_NO_ACK_GRACE_SEC = _env_int("OTA_NO_ACK_GRACE_SEC", 120, min_val=60, max_val=3600)
OTA_ACTIVE_TIMEOUT_SEC = _env_int("OTA_ACTIVE_TIMEOUT_SEC", 900, min_val=300, max_val=7200)

# Limites unificados da sessão Demo (alinhados ao SendCommand)
DEMO_MAX_ON_DURATION_SEC = _env_int(
    "DEMO_MAX_ON_DURATION_SEC", 300, min_val=1, max_val=MAX_VALVE_DURATION_S
)
DEMO_ON_COOLDOWN_SEC = _env_int("DEMO_ON_COOLDOWN_SEC", 60, min_val=0)
DEMO_MAX_ON_SECONDS_PER_SESSION = _env_int(
    "DEMO_MAX_ON_SECONDS_PER_SESSION", 1800, min_val=1
)

GCP_SECRET_ARN = (
    os.getenv("GCP_SECRET_ARN", "").strip()
    or os.getenv("FIREBASE_SA_SECRET_ARN", "").strip()
)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
_LOG_RANK = {"DEBUG": 10, "INFO": 20, "WARN": 30, "WARNING": 30, "ERROR": 40}

# =====================================================================================
# CONTEXTVARS E LOG ESTRUTURADO JSON COM CRONÓMETRO DE EXECUÇÃO (ELAPSED_MS)
# =====================================================================================
_current_request_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "request_id", default=None
)
_request_start_ns: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "request_start_ns", default=None
)
_current_device_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "device_id", default=None
)
_current_schedule_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "schedule_id", default=None
)
_current_tz_offset: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "tz_offset", default=None
)


def _log(level: str, event_name: str, **fields: Any) -> None:
    """
    Emite log estruturado JSON no CloudWatch com `request_id`, `device_id`,
    `schedule_id` e `elapsed_ms` injetados automaticamente via `contextvars`.
    """
    lvl_upper = level.upper()
    if _LOG_RANK.get(lvl_upper, 20) < _LOG_RANK.get(LOG_LEVEL, 20):
        return

    rid = _current_request_id.get()
    if rid and "request_id" not in fields:
        fields["request_id"] = rid

    did = _current_device_id.get()
    if did and "device_id" not in fields:
        fields["device_id"] = did

    sid = _current_schedule_id.get()
    if sid and "schedule_id" not in fields:
        fields["schedule_id"] = sid

    tzo = _current_tz_offset.get()
    if tzo is not None and "tz_offset" not in fields:
        fields["tz_offset"] = tzo

    start_ns = _request_start_ns.get()
    elapsed_ms: Optional[float] = None
    if start_ns is not None:
        elapsed_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000.0, 2)

    payload = {
        "level": lvl_upper,
        "component": "SchedulerLogic",
        "fw_backend": "v5.36.0",
        "event_name": event_name,
        "elapsed_ms": elapsed_ms,
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        **{k: v for k, v in fields.items() if v is not None},
    }
    print(json.dumps(payload, ensure_ascii=False, default=str))


# =====================================================================================
# CLIENTES AWS COM TIMEOUT / RETRY PADRÃO E SINGLETON FIRESTORE
# =====================================================================================
_DEFAULT_BOTO_CONFIG = BotoConfig(
    connect_timeout=5,
    read_timeout=5,
    retries={"max_attempts": 3, "mode": "standard"},
)

dynamodb = boto3.resource(
    "dynamodb", region_name=DYNAMO_REGION, config=_DEFAULT_BOTO_CONFIG
)
table = dynamodb.Table(DYNAMO_TABLE)

if IOT_DATA_ENDPOINT_URL:
    _normalized_iot_ep = (
        IOT_DATA_ENDPOINT_URL
        if IOT_DATA_ENDPOINT_URL.startswith("https://")
        else f"https://{IOT_DATA_ENDPOINT_URL}"
    )
    iot_client = boto3.client(
        "iot-data",
        region_name=AWS_REGION,
        endpoint_url=_normalized_iot_ep,
        config=_DEFAULT_BOTO_CONFIG,
    )
else:
    iot_client = boto3.client(
        "iot-data", region_name=AWS_REGION, config=_DEFAULT_BOTO_CONFIG
    )

_firestore_client: Optional[firestore.Client] = None

# Caches temporários por ciclo de invocação (limpos no início de cada lambda_handler)
_cycle_weather_cache: Dict[Tuple[float, float, str], Tuple[bool, str]] = {}
_cycle_telemetry_cache: Dict[Tuple[str, int], Tuple[Optional[Dict[str, Any]], int]] = {}


def get_firestore_client() -> firestore.Client:
    """Inicializa e reutiliza o cliente Google Cloud Firestore via AWS SSM Parameter Store."""
    global _firestore_client
    if _firestore_client is not None:
        return _firestore_client

    if not GCP_SECRET_ARN:
        sa_raw = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
        if sa_raw:
            sa_info = json.loads(sa_raw)
            project_id = sa_info.get("project_id")
            creds = service_account.Credentials.from_service_account_info(sa_info)
            _firestore_client = firestore.Client(project=project_id, credentials=creds)
            _log("INFO", "firestore_connect_ok_from_env", project_id=project_id)
            return _firestore_client

        raise RuntimeError(
            "GCP_SECRET_ARN/FIREBASE_SA_SECRET_ARN não configurado no ambiente da Lambda."
        )

    t0 = time.perf_counter()
    resp = _agro_fetch_secret_or_ssm(GCP_SECRET_ARN, AWS_REGION, _DEFAULT_BOTO_CONFIG)

    if "SecretString" in resp and resp["SecretString"]:
        sa_info = json.loads(resp["SecretString"])
    else:
        sa_info = json.loads(
            base64.b64decode(resp["SecretBinary"]).decode("utf-8", errors="replace")
        )

    project_id = sa_info.get("project_id")
    creds = service_account.Credentials.from_service_account_info(sa_info)
    _firestore_client = firestore.Client(project=project_id, credentials=creds)

    _log(
        "INFO",
        "firestore_connect_ok",
        project_id=project_id,
        init_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
    )
    return _firestore_client


# =====================================================================================
# v5.28.0: RELÓGIO E FUSO POR ESTAÇÃO
# =====================================================================================
_tz_offsets_cache: Dict[str, Any] = {"expires_mono": 0.0, "offsets": None}


def _utcnow() -> datetime.datetime:
    """Relógio UTC do ciclo (isolado para os testes poderem fixar o horário)."""
    return datetime.datetime.now(datetime.timezone.utc)


def _reference_tz() -> datetime.tzinfo:
    """v5.35.0 (CFG-INT-01): fuso de referência das varreduras. `TZ_NAME` inválido valia uma exceção em
    todo ciclo (nenhuma agenda rodava); agora vale o deslocamento fixo UTC−3."""
    try:
        return pytz.timezone(TZ_NAME)
    except Exception:
        return datetime.timezone(datetime.timedelta(hours=TZ_FALLBACK_OFFSET_HOURS))


def _default_tz_offset_hours(now_utc: datetime.datetime) -> int:
    """Deslocamento padrão = o de `TZ_NAME` agora (−3 em Brasília); inválido = −3."""
    try:
        off = now_utc.astimezone(pytz.timezone(TZ_NAME)).utcoffset()
        secs = int(off.total_seconds()) if off is not None else None
        if secs is not None and secs % 3600 == 0:
            hours = secs // 3600
            if TZ_OFFSET_MIN_HOURS <= hours <= TZ_OFFSET_MAX_HOURS:
                return hours
    except Exception:
        pass
    return TZ_FALLBACK_OFFSET_HOURS


def _parse_tz_offset(raw: Any, default: int) -> int:
    """Aceita só inteiro (ou float inteiro) entre −12 e +14; o resto vira `default`."""
    if isinstance(raw, bool):
        return default
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, float) and math.isfinite(raw) and raw.is_integer():
        value = int(raw)
    else:
        return default
    if TZ_OFFSET_MIN_HOURS <= value <= TZ_OFFSET_MAX_HOURS:
        return value
    return default


def _device_tz_offset(device_data: Dict[str, Any], default: int) -> int:
    settings = (device_data or {}).get("settings") or {}
    if not isinstance(settings, dict):
        return default
    return _parse_tz_offset(settings.get("timezone_offset"), default)


def _station_now(now_utc: datetime.datetime, offset_hours: int) -> datetime.datetime:
    """Horário local da estação com deslocamento fixo (sem horário de verão)."""
    return now_utc.astimezone(datetime.timezone(datetime.timedelta(hours=offset_hours)))


def _local_slot(now_utc: datetime.datetime, offset_hours: int) -> Dict[str, Any]:
    """Dia (1=Seg..7=Dom), horário e tolerância do minuto anterior no MESMO dia local."""
    now_local = _station_now(now_utc, offset_hours)
    current_time_str = now_local.strftime("%H:%M")
    candidate_times = [current_time_str]
    prev_dt = now_local - datetime.timedelta(minutes=1)
    if prev_dt.date() == now_local.date():
        prev_time_str = prev_dt.strftime("%H:%M")
        if prev_time_str != current_time_str:
            candidate_times.append(prev_time_str)
    return {
        "tz_offset": offset_hours,
        "now_local": now_local,
        "day_flutter": now_local.weekday() + 1,
        "current_time": current_time_str,
        "candidate_times": candidate_times,
    }


def _discover_tz_offsets(db: Any, default_offset: int) -> Tuple[List[int], str, int]:
    """
    Deslocamentos em uso nas estações (lê só `settings.timezone_offset`).
    Retorna (deslocamentos ordenados, origem, estações lidas). Em falha, só o padrão.
    """
    now_mono = time.monotonic()
    cached = _tz_offsets_cache.get("offsets")
    if cached is not None and now_mono < float(_tz_offsets_cache.get("expires_mono") or 0.0):
        return (list(cached), "cache", 0)
    try:
        offsets = set()
        read = 0
        for dev_snap in (
            db.collection("devices")
            .select(["settings.timezone_offset"])
            .limit(TZ_MAX_DEVICES)
            .stream()
        ):
            read += 1
            offsets.add(_device_tz_offset(dev_snap.to_dict() or {}, default_offset))
        if not offsets:
            offsets.add(default_offset)
        result = sorted(offsets)
        _tz_offsets_cache["offsets"] = list(result)
        _tz_offsets_cache["expires_mono"] = now_mono + TZ_OFFSET_CACHE_TTL_SEC
        if read >= TZ_MAX_DEVICES:
            _log("WARN", "tz_offsets_device_limit_reached", devices_read=read, limit=TZ_MAX_DEVICES)
        return (result, "firestore", read)
    except Exception as exc:
        _log("WARN", "tz_offsets_discovery_failed", error=str(exc)[:200])
        return ([default_offset], "fallback", 0)


def _has_enough_lambda_time(context: Any) -> bool:
    """Verifica se restam pelo menos `SAFE_REMAINING_TIME_MS` antes do timeout da Lambda."""
    if context is None or not hasattr(context, "get_remaining_time_in_millis"):
        return True
    try:
        return int(context.get_remaining_time_in_millis()) > SAFE_REMAINING_TIME_MS
    except Exception:
        return True


def build_device_command_topic(device_id: str) -> str:
    """Retorna o tópico MQTT de comando exclusivo do dispositivo."""
    return f"{IOT_TOPIC_PREFIX}/{device_id}/command"


def build_command_id(
    schedule_id: str,
    now_local: datetime.datetime,
    scheduled_time_hhmm: Optional[str] = None,
) -> str:
    """
    Gera um `command_id` determinístico por agendamento e horário planeado (`sched-<sha1_16>`),
    garantindo idempotência tanto em disparos duplos no mesmo minuto quanto na janela de
    tolerância de 1 minuto.
    """
    date_part = now_local.strftime("%Y%m%d")
    if scheduled_time_hhmm and ":" in scheduled_time_hhmm:
        hhmm_clean = scheduled_time_hhmm.replace(":", "").strip()[:4]
    else:
        hhmm_clean = now_local.strftime("%H%M")
    minute_key = f"{date_part}{hhmm_clean}"
    raw = f"{schedule_id}:{minute_key}".encode("utf-8")
    h = hashlib.sha1(raw).hexdigest()[:16]
    return f"sched-{h}"


def _safe_nonneg_int(raw_val: Any, default: int = 0) -> int:
    """Converte um valor em inteiro >= 0; valores ausentes, negativos ou de tipo inválido valem `default`."""
    if raw_val is None or isinstance(raw_val, bool):
        return default
    try:
        val = int(raw_val)
        return val if val >= 0 else default
    except (TypeError, ValueError):
        return default


def _hash_demo_sid_for_log(demo_sid: Optional[str]) -> Optional[str]:
    """Retorna hash SHA-256 truncado (8 chars) do `demo_sid` para correlação segura em logs."""
    if not isinstance(demo_sid, str):
        return None
    clean = demo_sid.strip()
    if not clean:
        return None
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:8]


def _evaluate_demo_schedule_limits(
    demo_auth: Dict[str, Any],
    duration_s: int,
    now_epoch: int,
) -> Tuple[bool, Optional[str], Optional[int]]:
    """
    Avalia espera (`demo_cooldown`) e cota acumulada (`demo_quota_exhausted`) de uma
    agenda Demo contra os mesmos contadores do acionamento manual em `private/demo_auth`.
    Valores ausentes, negativos ou de tipo inválido são tratados como 0.
    """
    safe_auth = demo_auth if isinstance(demo_auth, dict) else {}
    safe_duration = _safe_nonneg_int(duration_s, 0)

    last_on_epoch = _safe_nonneg_int(safe_auth.get("demo_last_on_epoch"), 0)
    if last_on_epoch > 0 and DEMO_ON_COOLDOWN_SEC > 0:
        unlock_epoch = last_on_epoch + DEMO_ON_COOLDOWN_SEC
        if now_epoch < unlock_epoch:
            retry_after = max(1, unlock_epoch - now_epoch)
            return (False, "demo_cooldown", retry_after)

    used_seconds = _safe_nonneg_int(safe_auth.get("demo_on_seconds_used"), 0)
    if (used_seconds + safe_duration) > DEMO_MAX_ON_SECONDS_PER_SESSION:
        return (False, "demo_quota_exhausted", None)

    return (True, None, None)


def _parse_schedule_duration_s(schedule_dict: Dict[str, Any]) -> int:
    """Duração da agenda em segundos, limitada a `[1, MAX_VALVE_DURATION_S]`.

    v5.32.0: `duration_s` (int de verdade) tem prioridade; senão `duration_minutes` * 60.
    v5.34.0: `duration_s` só vale de `MIN_SCHEDULE_DURATION_S` (10) a 900, igual às regras.
    """
    raw_s = schedule_dict.get("duration_s")
    # v5.34.0 (SCH-01): mesma faixa das regras (10..900); fora dela cai nos minutos
    if (
        isinstance(raw_s, int)
        and not isinstance(raw_s, bool)
        and MIN_SCHEDULE_DURATION_S <= raw_s <= MAX_VALVE_DURATION_S
    ):
        return raw_s
    raw_dur_min = schedule_dict.get("duration_minutes", 5)
    try:
        val_min = float(raw_dur_min if raw_dur_min is not None else 5)
        if not math.isfinite(val_min):
            val_min = 5.0
    except Exception:
        val_min = 5.0
    raw_duration_s = int(val_min) * 60
    return max(1, min(raw_duration_s, MAX_VALVE_DURATION_S))


def _resolve_target_moisture(settings: Any) -> Tuple[float, str]:
    """v5.34.0 (SCH-TARGET-01): meta de umidade (0..100) e de onde veio ("settings" ou "default").

    Ausente, booleana, texto, NaN/infinito -> `DEFAULT_TARGET_SOIL_MOISTURE` (60, igual ao site).
    Número fora de 0..100 (só um escritor administrativo consegue; as regras barram o cliente) é
    limitado à faixa, como antes.
    """
    raw = settings.get("target_soil_moisture") if isinstance(settings, dict) else None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return DEFAULT_TARGET_SOIL_MOISTURE, "default"
    val = float(raw)
    if not math.isfinite(val):
        return DEFAULT_TARGET_SOIL_MOISTURE, "default"
    return max(0.0, min(100.0, val)), "settings"


def _owner_of(device_data: Any) -> str:
    if not isinstance(device_data, dict):
        return ""
    return str(device_data.get("owner_uid") or device_data.get("ownerUid") or "").strip()


_SAFE_CODE_CHARS = "_.-"


def _safe_error_code(exc: BaseException) -> str:
    """v5.34.0 (ERR-LEAK-01): código curto e estável da exceção, seguro para o Firestore.

    Mesmo contrato da SendCommand 5.45.0 (`sendcommand/requisicao.py`): nome da classe e, num
    `ClientError`, o código da AWS (ex. `ClientError:ThrottlingException`). Nunca o texto: o botocore
    põe ali o endereço do IoT Core, e `commands/{id}` é lido pelo site, inclusive pelo convidado.
    """
    nome = type(exc).__name__ if isinstance(exc, BaseException) else ""
    nome = "".join(c for c in nome if c.isascii() and (c.isalnum() or c in _SAFE_CODE_CHARS))[:48] or "Erro"
    codigo = ""
    resposta = getattr(exc, "response", None)
    if isinstance(resposta, dict):
        erro = resposta.get("Error")
        if isinstance(erro, dict):
            codigo = str(erro.get("Code") or "")
    codigo = "".join(c for c in codigo if c.isascii() and (c.isalnum() or c in _SAFE_CODE_CHARS))[:64]
    return f"{nome}:{codigo}" if codigo else nome


_URL_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://[^\s'\"<>]+")
_HOST_RE = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.amazonaws\.com\b", re.IGNORECASE)
_ARN_RE = re.compile(r"arn:aws[a-z-]*:[^\s'\"]+")
_ACCOUNT_RE = re.compile(r"\b\d{12}\b")


def _mask_error_text(text: Any, limit: int = 200) -> str:
    """v5.34.0: texto de exceção para o LOG (CloudWatch) sem endereço, ARN nem número de conta."""
    t = str(text or "")
    t = _URL_RE.sub("<url>", t)
    t = _HOST_RE.sub("<host-aws>", t)
    t = _ARN_RE.sub("<arn>", t)
    t = _ACCOUNT_RE.sub("<conta>", t)
    return t[:limit]


def _is_demo_schedule_expired_or_revoked(
    schedule_dict: Dict[str, Any],
    demo_auth_dict: Optional[Dict[str, Any]],
    now_epoch: int,
) -> Tuple[bool, str]:
    """
    Valida estritamente agendas criadas em sessão de Usuário Teste (`created_by_demo == True`):
      1. Exige `demo_session_id` gravado na agenda (agendas demo legadas sem vínculo são
         colocadas em quarentena e pausadas);
      2. Consulta `devices/{device_id}/private/demo_auth` (exclusivo do backend);
      3. Exige passe reivindicado (`pass_claimed == True`), expiração estritamente no futuro
         (`now_epoch < expires_epoch`, alinhado com `firestore.rules`) e correspondência exata
         entre `schedule.demo_session_id` e `demo_auth.session_id` (impede vazamento entre
         sessão A e sessão B).
    Agendamentos do Operador Titular (`created_by_demo != True`) nunca expiram por passe demo.
    """
    if not isinstance(schedule_dict, dict) or schedule_dict.get("created_by_demo") is not True:
        return (False, "")

    sched_sid = str(schedule_dict.get("demo_session_id") or "").strip()
    if not sched_sid:
        return (True, "agendamento demo legado sem vínculo de sessão (quarentena automática)")

    if not isinstance(demo_auth_dict, dict) or not demo_auth_dict:
        return (True, "nenhuma sessão ativa de Usuário Teste registrada na estação")

    is_claimed = bool(demo_auth_dict.get("pass_claimed") is True)
    active_sid = str(demo_auth_dict.get("session_id") or "").strip()
    try:
        demo_exp = int(demo_auth_dict.get("expires_epoch") or 0)
    except Exception:
        demo_exp = 0

    if not is_claimed or not active_sid or demo_exp <= 0:
        return (True, "passe temporário de Usuário Teste encerrado ou revogado pelo administrador")

    # Corte inclusivo alinhado com `demo_auth.expires_epoch > now` do firestore.rules
    if now_epoch >= demo_exp:
        return (True, "tempo do passe temporário de Usuário Teste expirado")

    if not hmac.compare_digest(active_sid, sched_sid):
        return (True, "agendamento pertence a uma sessão de Usuário Teste anterior já substituída")

    return (False, "")


def compute_effective_telemetry_max_age_sec(
    settings: Dict[str, Any],
    sys_block: Optional[Dict[str, Any]] = None,
) -> int:
    """
    Calcula dinamicamente a idade máxima permitida (em segundos) para considerar a última
    telemetria válida, adaptando-se automaticamente ao intervalo configurado na placa
    (ex.: 30s na bancada vs 10 min ou 30 min no campo):
      `effective_max_age = max(TELEMETRY_MAX_AGE_SEC, (intervalo_s * 2) + 120)`
    """
    interval_ms = 0
    if isinstance(sys_block, dict) and sys_block.get("tele_int_ms") is not None:
        try:
            interval_ms = int(float(sys_block["tele_int_ms"]))
        except Exception:
            interval_ms = 0

    if interval_ms <= 0 and isinstance(settings, dict):
        raw_cfg = settings.get("telemetry_interval_ms")
        if raw_cfg is not None:
            try:
                interval_ms = int(float(raw_cfg))
            except Exception:
                interval_ms = 0

    if interval_ms < 10000 or interval_ms > 3600000:
        return TELEMETRY_MAX_AGE_SEC

    interval_sec = interval_ms // 1000
    dynamic_limit = (interval_sec * 2) + 120
    return max(TELEMETRY_MAX_AGE_SEC, dynamic_limit)


def _parse_strict_sensor_bool(raw_value: Any) -> Optional[bool]:
    """
    Converte indicadores físicos obrigatórios (`rain_detected`, `soil_fault`) de forma
    estrita (fail-closed): retorna `None` se ausente ou de tipo inválido, nunca presumindo `False`.
    """
    if isinstance(raw_value, bool):
        return raw_value
    if isinstance(raw_value, int) and raw_value in (0, 1):
        return bool(raw_value)
    return None


# =====================================================================================
# LEITURA ANTI-STALE DE TELEMETRIA E PREVISÃO CLIMÁTICA (COM CACHE DE CICLO)
# =====================================================================================
def get_latest_telemetry_snapshot(
    device_id: str,
    settings: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[Dict[str, Any]], int]:
    """
    Consulta a leitura mais recente (`Limit=1`) do dispositivo no DynamoDB e valida:
      - Pacote recente (`-60 <= age <= effective_max_age_sec`);
      - `soil_moisture` finito entre 0 e 100%;
      - `rain_detected` e `soil_fault` presentes e válidos (fail-closed — F3.5).
    """
    # v5.35.0 (SCH-ITEM-NOHIST-01): valor inválido em `settings` não derruba mais a agenda (vale 30 s).
    try:
        cfg_interval_ms = int(float((settings or {}).get("telemetry_interval_ms") or 30000))
    except (TypeError, ValueError, OverflowError):
        cfg_interval_ms = 30000
    cache_key = (device_id, cfg_interval_ms)
    if cache_key in _cycle_telemetry_cache:
        return _cycle_telemetry_cache[cache_key]

    fallback_max_age = compute_effective_telemetry_max_age_sec(settings or {}, None)

    try:
        t0 = time.perf_counter()
        # v5.35.0 (SCH-FUTURE-TS-01): a mais recente ATÉ agora (+ tolerância de relógio). Sem o limite,
        # uma leitura com horário do futuro era "a mais recente" e escondia todas as boas.
        max_ts = int(time.time()) + MAX_FUTURE_CLOCK_SKEW_SEC
        try:
            resp = table.query(
                KeyConditionExpression=(
                    Key(DYNAMODB_PARTITION_KEY).eq(device_id) & Key(DYNAMODB_SORT_KEY).lte(max_ts)
                ),
                ScanIndexForward=False,
                Limit=1,
            )
        except Exception as bounded_err:
            # Nunca piorar: se a consulta com limite falhar, vale a consulta antiga (sem limite).
            _log("WARN", "telemetry_bounded_query_failed", error_code=_safe_error_code(bounded_err))
            resp = table.query(
                KeyConditionExpression=Key(DYNAMODB_PARTITION_KEY).eq(device_id),
                ScanIndexForward=False,
                Limit=1,
            )
        dynamo_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        items = resp.get("Items", []) or []
        if not items:
            _log("WARN", "telemetry_empty", table=DYNAMO_TABLE, dynamo_ms=dynamo_ms)
            _cycle_telemetry_cache[cache_key] = (None, fallback_max_age)
            return None, fallback_max_age

        item = items[0]
        ts_raw = item.get(DYNAMODB_SORT_KEY)
        ts_int: Optional[int] = int(ts_raw) if ts_raw is not None and not isinstance(ts_raw, bool) else None

        sensors = item.get("sensors") or {}
        sys_block = item.get("sys") or {}
        effective_max_age = compute_effective_telemetry_max_age_sec(
            settings or {}, sys_block
        )

        moisture_raw = sensors.get("soil_moisture")
        if moisture_raw is None or isinstance(moisture_raw, bool):
            _log("WARN", "soil_moisture_missing_field", sensors_keys=list(sensors.keys()))
            _cycle_telemetry_cache[cache_key] = (None, effective_max_age)
            return None, effective_max_age

        try:
            val = float(moisture_raw)
        except Exception:
            _log("WARN", "soil_moisture_invalid_type", raw_value=str(moisture_raw)[:40])
            _cycle_telemetry_cache[cache_key] = (None, effective_max_age)
            return None, effective_max_age

        if not math.isfinite(val) or val < 0.0 or val > 100.0:
            _log("WARN", "soil_moisture_out_of_range_or_nan", soil_moisture=str(moisture_raw)[:40])
            _cycle_telemetry_cache[cache_key] = (None, effective_max_age)
            return None, effective_max_age

        # Validação fail-closed de chuva e saúde elétrica do sensor de solo (F3.5)
        rain_detected = _parse_strict_sensor_bool(sensors.get("rain_detected"))
        if rain_detected is None:
            _log("WARN", "rain_detected_missing_or_invalid", sensors_keys=list(sensors.keys()))
            _cycle_telemetry_cache[cache_key] = (None, effective_max_age)
            return None, effective_max_age

        soil_fault_sensors = _parse_strict_sensor_bool(sensors.get("soil_fault"))
        soil_fault_sys = _parse_strict_sensor_bool(sys_block.get("soil_fault"))
        if soil_fault_sensors is None and soil_fault_sys is None:
            _log("WARN", "soil_fault_missing_or_invalid", sensors_keys=list(sensors.keys()))
            _cycle_telemetry_cache[cache_key] = (None, effective_max_age)
            return None, effective_max_age

        soil_fault = bool(soil_fault_sensors is True or soil_fault_sys is True)

        now = int(time.time())
        age = (now - ts_int) if ts_int is not None else None

        _log(
            "DEBUG",
            "telemetry_item_inspected",
            dynamo_latency_ms=dynamo_ms,
            telemetry_ts=ts_int,
            server_now_ts=now,
            telemetry_age_sec=age,
            effective_max_age_sec=effective_max_age,
            tele_int_ms=sys_block.get("tele_int_ms") or cfg_interval_ms,
            soil_moisture=val,
            soil_raw=sensors.get("soil_raw"),
            soil_fault=soil_fault,
            rain_detected=rain_detected,
            device_fw=sys_block.get("fw"),
            device_part=sys_block.get("part"),
        )

        # Proteção contra relógio no futuro (age < -60s) ou telemetria expirada
        if (
            age is None
            or age < -MAX_FUTURE_CLOCK_SKEW_SEC
            or age > effective_max_age
        ):
            _log(
                "WARN",
                "telemetry_stale_or_future_skew",
                soil_moisture=val,
                telemetry_ts=ts_int,
                telemetry_age_sec=age,
                effective_max_age_sec=effective_max_age,
            )
            _cycle_telemetry_cache[cache_key] = (None, effective_max_age)
            return None, effective_max_age

        result_snap = {
            "soil_moisture": val,
            "rain_detected": rain_detected,
            "soil_fault": soil_fault,
            "age_sec": age,
            "effective_max_age_sec": effective_max_age,
        }
        _cycle_telemetry_cache[cache_key] = (result_snap, effective_max_age)
        return result_snap, effective_max_age

    except Exception as e:
        _log("WARN", "telemetry_read_failed", error=f"{type(e).__name__}: {e}")
        return None, fallback_max_age


def _rain_decision_from_forecast(
    data: Dict[str, Any], now_utc_ref: datetime.datetime
) -> Tuple[bool, str]:
    """Lê a resposta da Open-Meteo e decide. Qualquer formato inesperado gera exceção, que quem chama
    trata como "clima indisponível" (v5.35.0, SCH-WEATHER-SHAPE-01)."""
    hourly = data.get("hourly") or {}
    hourly_times = hourly.get("time") or []
    hourly_probs = hourly.get("precipitation_probability") or []

    if not hourly_probs:
        return (False, "Sem dados de precipitação (prosseguindo)")

    now_naive = now_utc_ref.replace(tzinfo=None)
    window_start = now_naive.replace(minute=0, second=0, microsecond=0)
    window_end = now_naive + datetime.timedelta(hours=WEATHER_FORECAST_WINDOW_HOURS)

    probs_in_window: List[int] = []
    if hourly_times and len(hourly_times) == len(hourly_probs):
        for t_str, p in zip(hourly_times, hourly_probs):
            if p is None:
                continue
            try:
                t_dt = datetime.datetime.fromisoformat(str(t_str))
                if window_start <= t_dt <= window_end:
                    probs_in_window.append(int(p))
            except Exception:
                continue

    if not probs_in_window:
        start_idx = min(now_naive.hour, max(0, len(hourly_probs) - 1))
        probs_in_window = [
            int(x)
            for x in hourly_probs[start_idx : start_idx + WEATHER_FORECAST_WINDOW_HOURS]
            if x is not None
        ]

    max_prob = max(probs_in_window or [0])
    if max_prob >= RAIN_PROB_THRESHOLD_PCT:
        res = (
            True,
            f"Alta chance de chuva nas próximas {WEATHER_FORECAST_WINDOW_HOURS}h (máx={max_prob}%)",
        )
    else:
        res = (
            False,
            f"Chance de chuva aceitável nas próximas {WEATHER_FORECAST_WINDOW_HOURS}h (máx={max_prob}%)",
        )
    return res


def check_rain_forecast(
    lat: float, lon: float, now_local: datetime.datetime
) -> Tuple[bool, str]:
    """
    Consulta a API Open-Meteo (com 1 retry rápido em caso de falha transitória) e avalia
    a probabilidade de precipitação nas próximas `WEATHER_FORECAST_WINDOW_HOURS` (3h).
    v5.28.0: horários pedidos e comparados em UTC (GMT é o padrão da Open-Meteo), então
    serve para qualquer fuso; `now_local` pode estar em qualquer fuso (com tzinfo).
    """
    if not (
        math.isfinite(lat)
        and math.isfinite(lon)
        and -90.0 <= lat <= 90.0
        and -180.0 <= lon <= 180.0
    ):
        return (False, "Coordenadas GPS fora do intervalo válido (prosseguindo)")

    if now_local.tzinfo is None:
        now_utc_ref = now_local.replace(tzinfo=datetime.timezone.utc)
    else:
        now_utc_ref = now_local.astimezone(datetime.timezone.utc)
    hour_key = now_utc_ref.strftime("%Y%m%d%H")
    cache_key = (round(float(lat), 4), round(float(lon), 4), hour_key)

    if cache_key in _cycle_weather_cache:
        return _cycle_weather_cache[cache_key]

    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat:.4f}&longitude={lon:.4f}"
        "&hourly=precipitation_probability"
        "&forecast_days=2"
    )

    data: Optional[Dict[str, Any]] = None
    for attempt in range(1, 3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "AgroSmart-Precision-IoT/5.29.0"}
            )
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.loads(response.read().decode("utf-8", errors="replace"))
            break
        except Exception as e:
            if attempt == 1:
                time.sleep(0.4)
            else:
                _log("WARN", "weather_api_failed", error=str(e))
                return (False, "Falha ao consultar clima (prosseguindo por segurança)")

    if not isinstance(data, dict):
        return (False, "Sem dados meteorológicos (prosseguindo)")

    # v5.35.0 (SCH-WEATHER-SHAPE-01): resposta em formato inesperado = clima indisponível (prossegue).
    # Antes a exceção subia e a agenda não rodava nem deixava registro.
    try:
        res = _rain_decision_from_forecast(data, now_utc_ref)
    except Exception as shape_err:
        _log("WARN", "weather_response_invalid", error_type=type(shape_err).__name__)
        res = (False, "Resposta do clima em formato inesperado (prosseguindo)")

    _cycle_weather_cache[cache_key] = res
    return res


# =====================================================================================
# TRANSAÇÃO ATÓMICA DE RESERVA E CRIAÇÃO DE COMANDO AGENDADO
# =====================================================================================
def _is_valve_lock_still_active(
    state: Dict[str, Any], now_utc: datetime.datetime
) -> bool:
    """
    A reserva pendente e a abertura confirmada bloqueiam novos comandos ON.
    Aplica fallback seguro caso `reservation_expires_epoch` esteja ausente em registro legado.
    """
    if not isinstance(state, dict):
        return False

    now_ts = now_utc.timestamp()

    if state.get("valve_pending") is True and state.get("current_command_id"):
        deadline = state.get("reservation_expires_epoch")
        if isinstance(deadline, (int, float)) and not isinstance(deadline, bool) and deadline > 0:
            return now_ts <= float(deadline)

        reserved_ep = state.get("reserved_epoch")
        if isinstance(reserved_ep, (int, float)) and not isinstance(reserved_ep, bool) and reserved_ep > 0:
            fallback_deadline = (
                float(reserved_ep)
                + COMMAND_TTL_SECONDS
                + MAX_VALVE_DURATION_S
                + STALE_LOCK_GRACE_SEC
            )
            return now_ts <= fallback_deadline

        return False

    if state.get("valve_open") is not True:
        return False

    ends_at = state.get("valve_ends_at")
    if not isinstance(ends_at, datetime.datetime):
        return False

    if ends_at.tzinfo is None:
        ends_at = ends_at.replace(tzinfo=datetime.timezone.utc)
    if now_utc > (ends_at + datetime.timedelta(seconds=STALE_LOCK_GRACE_SEC)):
        return False

    return True


def _is_ota_lock_still_active(ota_status: Dict[str, Any], now_epoch: int) -> bool:
    """Verifica se há uma atualização OTA em andamento (`in_progress` ou `awaiting_reboot`).

    v5.36.0 (OTA-LOCK-TTL-01): com o download confirmado pela estação (`status == "started"`), a trava
    vale até `started_epoch + OTA_DOWNLOAD_LOCK_SECONDS` (900 s), igual à SendCommand desde a 5.47.0.
    Antes o agendador soltava em 300 s e mandava a rega agendada no meio do download (a estação
    recusava, e a agenda se perdia com o motivo errado). Pedido de OTA sem resposta continua em 300 s.
    """
    if not isinstance(ota_status, dict) or not (
        ota_status.get("in_progress") is True or ota_status.get("awaiting_reboot") is True
    ):
        return False

    expires_epoch = int(ota_status.get("expires_epoch") or 0)
    started_epoch = int(ota_status.get("started_epoch") or 0)

    if expires_epoch <= 0 and started_epoch <= 0:
        return False

    effective_deadline = (
        expires_epoch
        if expires_epoch > 0
        else (started_epoch + OTA_LOCK_TTL_SECONDS)
    )
    status = str(ota_status.get("status") or "").strip().lower()
    if status == "started" and started_epoch > 0:
        effective_deadline = max(effective_deadline, started_epoch + OTA_DOWNLOAD_LOCK_SECONDS)
    return now_epoch <= effective_deadline


def _normalize_schedule_label(value: Any) -> Optional[str]:
    return (value.strip()[:80] or None) if isinstance(value, str) else None


def _occurrence_schedule_label(history: dict, fallback: Optional[str]) -> Optional[str]:
    return _normalize_schedule_label(history.get("schedule_label", fallback))


# v5.33.0 (WATER-04): motivo do pulo em código estável e água não usada
WATER_FLOW_MIN_LPM = 0.1
WATER_FLOW_MAX_LPM = 60.0
WATER_AVOIDED_CODES = ("rain_forecast", "rain_sensor", "soil_wet")
_WATER_CAL_ID_RE = re.compile(r"^cal-[0-9]{8}T[0-9]{4}Z$")


def _infer_skip_code(extra: Optional[Dict[str, Any]], final_valve_conflict: bool) -> str:
    """Código do pulo para os registros que ainda não o informam (o texto em português não muda)."""
    e = extra or {}
    reason = str(e.get("reason") or "")
    if reason == "demo_pass_expired":
        return "demo_expired"
    if reason.startswith("demo_"):
        return "demo_limit"
    if reason == "ota_in_progress":
        return "ota_in_progress"
    if final_valve_conflict or "locked_origin" in e:
        return "valve_busy"
    if "telemetry_max_age_sec" in e:
        return "telemetry_stale"
    if "soil_moisture" in e:
        return "soil_wet"
    return "other"


def _water_avoided(device_data: Dict[str, Any], duration_s: Any) -> Optional[Dict[str, Any]]:
    """Litros que a agenda teria usado, com a calibração em vigor; None sem calibração válida."""
    cfg = (device_data or {}).get("water_config")
    if not isinstance(cfg, dict):
        return None
    flow = cfg.get("flow_lpm")
    if isinstance(flow, bool) or not isinstance(flow, (int, float)):
        return None
    if not (WATER_FLOW_MIN_LPM <= float(flow) <= WATER_FLOW_MAX_LPM):
        return None
    cal_id = str(cfg.get("calibration_id") or "")
    if not _WATER_CAL_ID_RE.match(cal_id):
        return None
    if isinstance(duration_s, bool) or not isinstance(duration_s, int) or not (0 < duration_s <= MAX_VALVE_DURATION_S):
        return None
    return {"liters": round(float(flow) * duration_s / 60.0, 1), "calibration_id": cal_id}


# v5.36.0 (SCH-OVERLAP-RUN-01): quando quem ocupa a válvula é OUTRA AGENDA, o histórico diz qual.
OVERLAP_SKIP_CODE = "schedule_overlap"


def _valve_holder_schedule(device_ref: Any, state: Any, transaction: Any = None) -> Optional[Dict[str, Any]]:
    """Quem ocupa a válvula, quando é uma agenda: `blocking_command_id`, `blocking_schedule_id` e
    `blocking_schedule_label` (lidos do comando que tem a reserva). None quando a ocupação não é de
    agenda. A leitura serve só ao texto do histórico: se falhar, o registro sai sem o nome e a
    decisão (pular) não muda. Dentro de transação, é chamada ANTES de qualquer escrita."""
    if not isinstance(state, dict) or str(state.get("valve_origin") or "") != "schedule":
        return None
    holder_id = str(state.get("current_command_id") or "").strip()
    info: Dict[str, Any] = {
        "blocking_command_id": holder_id[:64] or None,
        "blocking_schedule_id": None,
        "blocking_schedule_label": None,
    }
    if not holder_id:
        return info
    try:
        holder_ref = device_ref.collection("commands").document(holder_id)
        snap = holder_ref.get(transaction=transaction) if transaction is not None else holder_ref.get()
        holder = (snap.to_dict() or {}) if snap.exists else {}
        sched_info = holder.get("schedule")
        if isinstance(sched_info, dict):
            sid = sched_info.get("id")
            if isinstance(sid, str) and sid.strip():
                info["blocking_schedule_id"] = sid.strip()[:128]
            info["blocking_schedule_label"] = _normalize_schedule_label(sched_info.get("label"))
    except Exception as exc:
        _log("WARN", "overlap_holder_read_failed", error_code=_safe_error_code(exc))
    return info


def _valve_busy_message_and_extra(
    locked_origin: str, holder: Optional[Dict[str, Any]], fallback_message: str,
) -> Tuple[str, Dict[str, Any]]:
    """Texto e campos do pulo por válvula ocupada. Sem agenda na reserva, nada muda (texto antigo e
    `skip_code` inferido = `valve_busy`). Com agenda: `skip_code="schedule_overlap"` e o nome dela."""
    extra: Dict[str, Any] = {"locked_origin": locked_origin}
    if holder is None:
        return fallback_message, extra
    extra["skip_code"] = OVERLAP_SKIP_CODE
    extra.update({k: v for k, v in holder.items() if v is not None})
    label = holder.get("blocking_schedule_label")
    if label:
        return f'Ignorado: a válvula estava em uso pela agenda "{label}".', extra
    return "Ignorado: a válvula estava em uso por outra agenda.", extra


def _schedule_skip_record(
    device_id, log_type, source, message, command_id, schedule_id, schedule_label,
    history, extra=None, *, final_valve_conflict=False,
):
    record = {
        "type": log_type, "source": source, "device_id": device_id,
        "command_id": command_id, "schedule_id": schedule_id,
        "schedule_label": _occurrence_schedule_label(history, schedule_label),
        "message": message, "timestamp": firestore.SERVER_TIMESTAMP,
        "updated_at": firestore.SERVER_TIMESTAMP, "extra": dict(extra or {}),
    }
    if "skip_code" not in record["extra"]:
        record["extra"]["skip_code"] = _infer_skip_code(extra, final_valve_conflict)
    # v5.29.0: fuso da estação no momento da decisão (o site mostra o evento nesse fuso)
    tzo = _current_tz_offset.get()
    if tzo is not None:
        record["station_tz_offset"] = tzo
    if final_valve_conflict:
        record["schedule_skip_final"] = True
    return record


def _atomic_reserve_and_create_scheduled_command(
    db: firestore.Client,
    device_ref: Any,
    command_id: str,
    duration_s: int,
    schedule_ref: Any,
    schedule_label: Optional[str],
    now_local: datetime.datetime,
    expected_sched_time: str,
    expected_day_flutter: int,
    command_expires_epoch: Optional[int] = None,
    expected_tz_offset: Optional[int] = None,
    default_tz_offset: int = TZ_FALLBACK_OFFSET_HOURS,
    expected_target_moisture: Optional[float] = None,
    expected_owner_uid: Optional[str] = None,
) -> Tuple[str, Optional[str], int, int, int]:
    """
    Executa numa única Transação Atómica (`@firestore.transactional`):
      1. Relê `schedules/{schedule_id}` (e `private/demo_auth` apenas para agendas Demo)
         para confirmar que a agenda continua `enabled == True`, no mesmo horário/dia
         (SCH-1), que a estação continua no mesmo fuso (v5.28.0, `expected_tz_offset`)
         e que a sessão Demo segue ativa (F1.3);
         v5.34.0 (SCH-TOCTOU-01): relê também o dono e a meta de umidade usados na decisão
         "solo já úmido" (`expected_owner_uid`, `expected_target_moisture`); dono diferente ->
         `owner_changed`, meta diferente -> `decision_changed` (o ciclo reavalia uma vez);
      2. Aplica teto de 300s para agendas Demo (`created_by_demo is True`);
      3. Verifica se `commands/{command_id}` já existe (permitindo retry de
         `publish_failed` sem cobrar novamente, CMD-2);
      4. Verifica se `ota_status` ou `state` está bloqueado por outra operação;
      5. Avalia espera e cota da Demo via `_evaluate_demo_schedule_limits` e cobra
         `demo_on_seconds_used`/`demo_last_on_epoch` na mesma transação quando aceita;
      6. Cria reserva pendente em `devices/{id}` (espelhando `state` em `demo_view/current`),
         e persiste `commands/{command_id}` e `history/cmd-{command_id}`.
    """
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    now_epoch = int(time.time())
    default_expires_epoch = command_expires_epoch or (now_epoch + COMMAND_TTL_SECONDS)
    now_server = firestore.SERVER_TIMESTAMP
    device_id = device_ref.id
    topic = build_device_command_topic(device_id)
    cmd_ref = device_ref.collection("commands").document(command_id)
    history_ref = device_ref.collection("history").document(f"cmd-{command_id}")
    demo_auth_ref = device_ref.collection("private").document("demo_auth")
    demo_view_ref = device_ref.collection("demo_view").document("current")

    @firestore.transactional
    def _tx_schedule(
        transaction: firestore.Transaction,
    ) -> Tuple[str, Optional[str], int, int, int]:
        # Todas as leituras ocorrem estritamente ANTES de qualquer escrita na transação
        sched_snap = schedule_ref.get(transaction=transaction)
        cmd_snap = cmd_ref.get(transaction=transaction)
        dev_snap = device_ref.get(transaction=transaction)
        history_snap = history_ref.get(transaction=transaction)
        demo_view_snap = demo_view_ref.get(transaction=transaction)

        fresh_sched = (sched_snap.to_dict() or {}) if sched_snap.exists else {}
        is_demo_schedule = fresh_sched.get("created_by_demo") is True
        demo_auth_snap = (
            demo_auth_ref.get(transaction=transaction) if is_demo_schedule else None
        )

        if not dev_snap.exists:
            return ("device_missing", None, duration_s, now_epoch, default_expires_epoch)

        # 1. Revalidação Atômica da Agenda dentro da Transação (SCH-1)
        if not sched_snap.exists:
            return ("schedule_disabled_or_changed", "deleted", duration_s, now_epoch, default_expires_epoch)

        if fresh_sched.get("enabled") is not True:
            return ("schedule_disabled_or_changed", "disabled", duration_s, now_epoch, default_expires_epoch)

        fresh_time = str(fresh_sched.get("time") or "").strip()
        fresh_days = fresh_sched.get("days")
        if (
            fresh_time != expected_sched_time
            or not isinstance(fresh_days, list)
            or expected_day_flutter not in fresh_days
        ):
            return ("schedule_disabled_or_changed", "reconfigured", duration_s, now_epoch, default_expires_epoch)

        # v5.28.0: o fuso da estação mudou entre a consulta e a transação
        if expected_tz_offset is not None:
            fresh_offset = _device_tz_offset(dev_snap.to_dict() or {}, default_tz_offset)
            if fresh_offset != expected_tz_offset:
                return ("schedule_disabled_or_changed", "timezone_changed", duration_s, now_epoch, default_expires_epoch)

        # v5.34.0 (SCH-TOCTOU-01): dono e meta relidos dentro da transação
        fresh_dev = dev_snap.to_dict() or {}
        if expected_owner_uid is not None and _owner_of(fresh_dev) != expected_owner_uid:
            return ("owner_changed", "owner_changed", duration_s, now_epoch, default_expires_epoch)
        if expected_target_moisture is not None:
            fresh_target, _ = _resolve_target_moisture(fresh_dev.get("settings") or {})
            if fresh_target != expected_target_moisture:
                return ("decision_changed", "target_changed", duration_s, now_epoch, default_expires_epoch)

        effective_duration_s = _parse_schedule_duration_s(fresh_sched)
        if is_demo_schedule:
            effective_duration_s = min(effective_duration_s, DEMO_MAX_ON_DURATION_SEC)
        fresh_label = _normalize_schedule_label(fresh_sched.get("label")) or schedule_label

        dev_data = dev_snap.to_dict() or {}
        demo_auth_data = (
            (demo_auth_snap.to_dict() or {})
            if (demo_auth_snap is not None and demo_auth_snap.exists)
            else {}
        )
        history = (history_snap.to_dict() or {}) if history_snap.exists else {}

        # 1B. Guarda Zero-Trust por Sessão para Agendamentos Demo (F1.3)
        demo_expired, demo_exp_reason = _is_demo_schedule_expired_or_revoked(
            fresh_sched, demo_auth_data, now_epoch
        )
        if demo_expired:
            transaction.set(
                schedule_ref,
                {"enabled": False},
                merge=True,
            )
            transaction.set(
                history_ref,
                _schedule_skip_record(
                    device_id,
                    "skipped",
                    "schedule",
                    f"Ignorado e pausado: Agendamento de Usuário Teste encerrado ({demo_exp_reason}).",
                    command_id,
                    schedule_ref.id,
                    fresh_label,
                    history,
                    {"reason": "demo_pass_expired", "schedule_id": schedule_ref.id},
                ),
            )
            return ("demo_schedule_expired", demo_exp_reason, effective_duration_s, now_epoch, default_expires_epoch)

        # 2. Verificação de Comando Existente e Retentativa de publish_failed (CMD-2)
        existing_cmd = (cmd_snap.to_dict() or {}) if cmd_snap.exists else {}
        is_retry = False
        new_retry_count = 0
        effective_issued_at = now_epoch
        effective_expires_at = default_expires_epoch

        if cmd_snap.exists:
            existing_status = str(
                existing_cmd.get("last_status") or existing_cmd.get("status") or ""
            ).strip().lower()
            if existing_cmd.get("reservation_released_by_off_id") or existing_status != "publish_failed":
                return ("duplicate", existing_status, effective_duration_s, effective_issued_at, effective_expires_at)

            is_retry = True
            new_retry_count = _safe_nonneg_int(existing_cmd.get("retry_count"), 0) + 1
            prior_created = _safe_nonneg_int(existing_cmd.get("created_epoch"), 0)
            prior_on_exp = _safe_nonneg_int(existing_cmd.get("on_expires_epoch"), 0)
            # v5.35.0 (CMD-RETRY-EXP-01): reenvio só dentro da validade ORIGINAL. Antes, vencida ou
            # ausente, o comando ganhava emissão e validade novas (uma intenção antiga virava rega agora).
            if not (prior_created > 0 and prior_on_exp > now_epoch):
                return ("retry_expired", existing_status, effective_duration_s, effective_issued_at, effective_expires_at)
            effective_issued_at = prior_created
            effective_expires_at = prior_on_exp
            if existing_cmd.get("requested_duration"):
                effective_duration_s = int(existing_cmd["requested_duration"])
                if is_demo_schedule:
                    effective_duration_s = min(effective_duration_s, DEMO_MAX_ON_DURATION_SEC)

        if history.get("schedule_skip_final") is True:
            return ("already_blocked", None, effective_duration_s, effective_issued_at, effective_expires_at)

        state = dev_data.get("state") or {}
        ota_status = dev_data.get("ota_status") or {}

        if _is_ota_lock_still_active(ota_status, now_epoch):
            return ("locked", "ota_in_progress", effective_duration_s, effective_issued_at, effective_expires_at)

        same_valve_holder = str(state.get("current_command_id") or "") == command_id
        if same_valve_holder and state.get("valve_open") is True:
            return ("duplicate", "started", effective_duration_s, effective_issued_at, effective_expires_at)

        if _is_valve_lock_still_active(state, now_utc) and not (same_valve_holder and is_retry):
            locked_origin = str(state.get("valve_origin") or "manual")
            if cmd_snap.exists:
                return ("locked", locked_origin, effective_duration_s, effective_issued_at, effective_expires_at)
            # v5.36.0 (SCH-OVERLAP-RUN-01): leitura do comando que ocupa, antes da única escrita deste ramo
            busy_msg, busy_extra = _valve_busy_message_and_extra(
                locked_origin, _valve_holder_schedule(device_ref, state, transaction),
                f"Ignorado (transação): Recurso ocupado por ({locked_origin}).",
            )
            busy_extra["schedule_id"] = schedule_ref.id
            transaction.set(history_ref, _schedule_skip_record(
                device_id, "skipped", "schedule", busy_msg,
                command_id, schedule_ref.id, fresh_label, history, busy_extra,
                final_valve_conflict=True,
            ))
            return ("blocked_valve", locked_origin, effective_duration_s, effective_issued_at, effective_expires_at)

        # 3. Cobrança de Cota e Espera Unificadas para Agendas Demo (Fase 1B)
        if is_demo_schedule and not is_retry:
            demo_ok, demo_limit_reason, demo_retry_after = _evaluate_demo_schedule_limits(
                demo_auth_data, effective_duration_s, now_epoch
            )
            if not demo_ok:
                if demo_limit_reason == "demo_cooldown":
                    wait_sec = demo_retry_after or DEMO_ON_COOLDOWN_SEC
                    skip_msg = f"Ignorado: limite do Usuário Teste (aguarde {wait_sec}s)."
                else:
                    skip_msg = "Ignorado: cota de irrigação da sessão do Usuário Teste esgotada."

                skip_extra: Dict[str, Any] = {
                    "reason": demo_limit_reason,
                    "schedule_id": schedule_ref.id,
                }
                if demo_retry_after is not None:
                    skip_extra["retry_after_sec"] = demo_retry_after

                transaction.set(
                    history_ref,
                    _schedule_skip_record(
                        device_id,
                        "skipped",
                        "schedule",
                        skip_msg,
                        command_id,
                        schedule_ref.id,
                        fresh_label,
                        history,
                        skip_extra,
                        final_valve_conflict=True,
                    ),
                )
                return ("demo_limit", demo_limit_reason, effective_duration_s, now_epoch, default_expires_epoch)

        existing_schedule = existing_cmd.get("schedule")
        fallback_label = (
            _normalize_schedule_label(existing_schedule["label"])
            if isinstance(existing_schedule, dict) and "label" in existing_schedule
            else fresh_label
        )
        occurrence_label = _occurrence_schedule_label(history, fallback_label)
        # v5.29.0: fuso da estação no momento da reserva (vai para o comando e o histórico)
        event_tz_offset = expected_tz_offset if expected_tz_offset is not None else _current_tz_offset.get()
        confirmation_due = effective_expires_at + effective_duration_s + STALE_LOCK_GRACE_SEC

        cmd_doc: Dict[str, Any] = {
            "device_id": device_id,
            "command_id": command_id,
            "origin": "schedule",
            "schedule_confirmation_due_epoch": confirmation_due,
            "on_expires_epoch": effective_expires_at,
            "schedule_confirmation": "dispatching",
            "status": "pending",
            "last_status": "pending",
            "requested_action": "on",
            "requested_duration": effective_duration_s,
            "action": "on",
            "duration": effective_duration_s,
            "created_at": existing_cmd.get("created_at") if is_retry and existing_cmd.get("created_at") else now_server,
            "created_epoch": effective_issued_at,
            "updated_at": now_server,
            "schedule": {
                "id": schedule_ref.id,
                "path": schedule_ref.path,
                "local_time": now_local.isoformat(),
                "label": occurrence_label,
                "tz_offset": event_tz_offset,
            },
            "mqtt": {"topic": topic, "qos": 1},
            "schema_version": 2,
            "valve_reservation_schema": 1,
        }
        if is_retry:
            cmd_doc["retry_count"] = new_retry_count

        new_state_map = {
            "valve_open": False,
            "valve_pending": True,
            "reservation_expires_epoch": confirmation_due,
            "valve_origin": "schedule",
            "current_command_id": command_id,
            "reserved_epoch": effective_issued_at,
            "reserved_at": (
                state.get("reserved_at")
                if (same_valve_holder and is_retry and state.get("reserved_at") is not None)
                else now_server
            ),
            "valve_started_at": None,
            "valve_ends_at": None,
            "confirmation_source": None,
            "execution_evidence": "awaiting_started_ack",
            "reconciled_command_id": None,
        }

        transaction.set(device_ref, {"state": new_state_map}, merge=True)
        if demo_view_snap.exists:
            transaction.set(
                demo_view_ref,
                {"state": new_state_map, "updated_at": now_server},
                merge=True,
            )
        if is_demo_schedule and not is_retry:
            prev_used = _safe_nonneg_int(demo_auth_data.get("demo_on_seconds_used"), 0)
            transaction.set(
                demo_auth_ref,
                {
                    "demo_on_seconds_used": prev_used + effective_duration_s,
                    "demo_last_on_epoch": now_epoch,
                },
                merge=True,
            )
        transaction.set(cmd_ref, cmd_doc, merge=True)
        transaction.set(history_ref, {
            "type": "command_execution", "source": "schedule", "status": "pending",
            "device_id": device_id, "command_id": command_id, "schedule_id": schedule_ref.id,
            "schedule_label": occurrence_label,
            "station_tz_offset": event_tz_offset,
            "message": "Agendamento em processamento; execução ainda não confirmada.",
            "timestamp": now_server, "updated_at": now_server,
        }, merge=True)
        return ("created", None, effective_duration_s, effective_issued_at, effective_expires_at)

    tx = db.transaction()
    return _tx_schedule(tx)


def _list_device_schedule_ids(device_ref: Any, limit: int) -> List[str]:
    """IDs das agendas da estação em ordem de ID (padrão do Firestore), no máximo `limit`.

    A projeção num campo só (`enabled`) traz cada documento sem o resto dos dados (agenda sem o
    campo também volta). Custo: uma leitura por agenda, no máximo `limit`.
    """
    return [snap.id for snap in device_ref.collection("schedules").select(["enabled"]).limit(limit).stream()]


def _schedule_ids_over_limit_guard(device_ref: Any, cache: Dict[str, Optional[List[str]]]) -> Optional[List[str]]:
    """v5.34.0 (SCH-01): None = estação dentro do limite (todas valem); lista = só estas valem.

    Lê no máximo `MAX_SCHEDULES_PER_DEVICE + 1` IDs, uma vez por estação no ciclo. Acima do limite
    valem as `MAX_SCHEDULES_PER_DEVICE` primeiras em ordem de ID (determinístico). Falha na leitura
    = não bloqueia (WARN): o limite protege contra excesso do próprio titular, e parar a rega do
    jardim por uma falha de contagem seria pior.
    """
    key = device_ref.id
    if key in cache:
        return cache[key]
    allowed: Optional[List[str]] = None
    try:
        ids = _list_device_schedule_ids(device_ref, MAX_SCHEDULES_PER_DEVICE + 1)
        if len(ids) > MAX_SCHEDULES_PER_DEVICE:
            allowed = ids[:MAX_SCHEDULES_PER_DEVICE]
    except Exception as exc:
        _log("WARN", "schedule_limit_count_failed", error_code=_safe_error_code(exc),
             error=_mask_error_text(exc))
    cache[key] = allowed
    return allowed


# v5.35.0 (CMD-PUBFAIL-LOCK-01): respostas em que a AWS RECUSOU o pedido de publicação, ou seja, o
# comando com certeza não saiu da nuvem. Erro interno e tempo esgotado ficam de fora (entrega incerta).
_PUBLISH_REJECTED_AWS_CODES = frozenset({
    "ForbiddenException",
    "AccessDeniedException",
    "UnauthorizedException",
    "InvalidRequestException",
    "MethodNotAllowedException",
    "ThrottlingException",
})


def _publish_was_rejected(error_code: Any) -> bool:
    """True quando o código (de `_safe_error_code`, ex. `ClientError:ForbiddenException`) é uma recusa certa."""
    partes = str(error_code or "").split(":", 1)
    return len(partes) == 2 and partes[1] in _PUBLISH_REJECTED_AWS_CODES


def _rollback_scheduled_lock_on_publish_error(
    db: firestore.Client, device_ref: Any, command_id: str, error_code: str
) -> None:
    """Registra erro MQTT, preservando a reserva nova quando a entrega é incerta.

    v5.34.0 (ERR-LEAK-01): `error_code` vem de `_safe_error_code` (nunca o texto da exceção).
    v5.35.0 (CMD-PUBFAIL-LOCK-01): publicação RECUSADA pela AWS solta a reserva desta ocorrência na hora
    (o comando não saiu da nuvem). Antes a reserva ficava até vencer, porque o ramo que a soltaria
    exigia `valve_pending` diferente de True e a reserva nova é sempre `valve_pending=True`.
    """
    rejected = _publish_was_rejected(error_code)
    now_server = firestore.SERVER_TIMESTAMP
    cmd_ref = device_ref.collection("commands").document(command_id)
    demo_view_ref = device_ref.collection("demo_view").document("current")

    @firestore.transactional
    def _tx_rollback(transaction: firestore.Transaction) -> None:
        cmd_snap = cmd_ref.get(transaction=transaction)
        snap = device_ref.get(transaction=transaction)
        demo_view_snap = demo_view_ref.get(transaction=transaction)
        command = (cmd_snap.to_dict() or {}) if cmd_snap.exists else {}
        if command.get("last_status", command.get("status")) != "pending":
            return
        transaction.set(
            cmd_ref,
            {
                "status": "publish_failed",
                "last_status": "publish_failed",
                "updated_at": now_server,
                "error": str(error_code or "Erro")[:120],
            },
            merge=True,
        )
        if snap.exists:
            state = (snap.to_dict() or {}).get("state") or {}
            if (
                rejected
                and state.get("current_command_id") == command_id
                and state.get("valve_open") is not True
            ):
                cleared_state = {
                    "valve_open": False,
                    "valve_pending": False,
                    "reservation_expires_epoch": 0,
                    "reserved_epoch": 0,
                    "valve_origin": None,
                    "current_command_id": None,
                    "valve_ends_at": now_server,
                    "confirmation_source": "publish_rejected",
                    "execution_evidence": "not_published",
                }
            elif state.get("current_command_id") == command_id and state.get("valve_pending") is not True:
                cleared_state = {
                    "valve_open": False,
                    "valve_origin": None,
                    "current_command_id": None,
                    "valve_ends_at": now_server,
                }
            else:
                cleared_state = None
            if cleared_state is not None:
                transaction.set(device_ref, {"state": cleared_state}, merge=True)
                if demo_view_snap.exists:
                    transaction.set(
                        demo_view_ref,
                        {"state": cleared_state, "updated_at": now_server},
                        merge=True,
                    )

    try:
        tx = db.transaction()
        _tx_rollback(tx)
    except Exception as e:
        _log("WARN", "rollback_scheduled_lock_failed", error_code=_safe_error_code(e),
             error=_mask_error_text(e))


def save_history_log(
    db, device_id, log_type, source, message, command_id, schedule_id, *,
    schedule_label, extra=None, final_valve_conflict=False,
    skip_code=None, water=None, water_day=None,
) -> bool:
    """
    Registra o bloqueio na mesma entrada que receberá a confirmação do comando.
    Quando `final_valve_conflict=True`, relê o documento da estação dentro da transação
    para confirmar que a válvula ainda está ocupada antes de gravar `schedule_skip_final=True`.
    """
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    device_ref = db.collection("devices").document(device_id)
    cmd_ref = device_ref.collection("commands").document(command_id)
    history_ref = device_ref.collection("history").document(f"cmd-{command_id}")

    @firestore.transactional
    def write_skip(transaction) -> bool:
        if cmd_ref.get(transaction=transaction).exists:
            return True
        history_snap = history_ref.get(transaction=transaction)
        history = (history_snap.to_dict() or {}) if history_snap.exists else {}
        if history.get("schedule_skip_final") is True:
            return True

        actual_extra = dict(extra or {})
        actual_message = message
        if skip_code:
            actual_extra["skip_code"] = skip_code
        # v5.33.0 (WATER-04): água não usada, contada UMA vez por ocorrência (mesma transação).
        count_water = bool(
            water and water_day and skip_code in WATER_AVOIDED_CODES
            and history.get("water_avoided_counted") is not True
        )
        if water and skip_code in WATER_AVOIDED_CODES:
            actual_extra["water_avoided_l"] = water["liters"]
            actual_extra["calibration_id"] = water["calibration_id"]

        if final_valve_conflict:
            dev_snap = device_ref.get(transaction=transaction)
            if not dev_snap.exists:
                return False
            dev_state = (dev_snap.to_dict() or {}).get("state") or {}
            if (
                not _is_valve_lock_still_active(dev_state, now_utc)
                or str(dev_state.get("current_command_id") or "") == command_id
            ):
                return False
            locked_origin = str(dev_state.get("valve_origin") or "manual")
            # v5.36.0 (SCH-OVERLAP-RUN-01): se a reserva é de outra agenda, o registro diz qual
            actual_message, busy_extra = _valve_busy_message_and_extra(
                locked_origin, _valve_holder_schedule(device_ref, dev_state, transaction),
                f"Ignorado: Válvula já se encontra aberta noutra operação ({locked_origin}).",
            )
            actual_extra.update(busy_extra)

        record = _schedule_skip_record(
            device_id, log_type, source, actual_message, command_id, schedule_id,
            schedule_label, history, actual_extra, final_valve_conflict=final_valve_conflict,
        )
        if water and skip_code in WATER_AVOIDED_CODES:
            record["water_avoided_counted"] = True
        # v5.34.0 (WATER-AVOID-DUP-01): a regravação da MESMA ocorrência (ex.: telemetria velha
        # depois de um "solo úmido") não apaga a marca; sem ela, o 3º pulo somaria os litros de novo.
        if history.get("water_avoided_counted") is True:
            record["water_avoided_counted"] = True
            for k in ("water_avoided_counted_l", "water_avoided_counted_code"):
                if k in history:
                    record[k] = history[k]
        elif count_water:
            record["water_avoided_counted_l"] = water["liters"]
            record["water_avoided_counted_code"] = skip_code
        transaction.set(history_ref, record)
        if count_water:
            transaction.set(
                device_ref.collection("water_daily").document(water_day),
                {
                    "schema": 1,
                    "avoided_l": {skip_code: firestore.Increment(water["liters"])},
                    "avoided_count": firestore.Increment(1),
                    "calibration_ids": firestore.ArrayUnion([water["calibration_id"]]),
                    "updated_at": firestore.SERVER_TIMESTAMP,
                },
                merge=True,
            )
        return True

    return bool(write_skip(db.transaction()))


def _update_schedule_confirmation(db, cmd_ref, outcome, now_epoch=None):
    history_ref = cmd_ref.parent.parent.collection("history").document(f"cmd-{cmd_ref.id}")

    @firestore.transactional
    def update(transaction):
        snapshot = cmd_ref.get(transaction=transaction)
        command = snapshot.to_dict() or {}
        if command.get("origin") != "schedule":
            return
        due = command.get("schedule_confirmation_due_epoch")
        if due is None:
            return
        status = command.get("last_status", command.get("status"))
        if status in ("done", "failed"):
            if outcome == "timeout":
                transaction.update(cmd_ref, {"schedule_confirmation_due_epoch": firestore.DELETE_FIELD})
            return
        if outcome == "timeout":
            if due > now_epoch:
                return
            message = "Agendamento: prazo expirado; execução não confirmada."
            if status == "started":
                message = "Agendamento: início confirmado; término não confirmado no prazo."
        else:
            if status not in ("pending", "publish_failed") or command.get("schedule_confirmation") != "dispatching":
                return
            message = ("Comando publicado; aguardando confirmação do controlador."
                       if outcome == "published" else "Falha na publicação MQTT; entrega não confirmada.")
        updates = {"schedule_confirmation": outcome, "updated_at": firestore.SERVER_TIMESTAMP}
        if outcome == "timeout":
            updates["schedule_confirmation_due_epoch"] = firestore.DELETE_FIELD
        transaction.update(cmd_ref, updates)
        transaction.set(history_ref, {
            "message": message, "updated_at": firestore.SERVER_TIMESTAMP,
            "status": "unconfirmed" if outcome == "timeout" else status,
            "schedule_confirmation": outcome,
        }, merge=True)

    update(db.transaction())


def _expire_scheduled_confirmations(db: firestore.Client, now_epoch: int) -> int:
    """
    Varre até 50 comandos agendados com `schedule_confirmation_due_epoch <= now_epoch`
    com isolamento de erro individual por documento. Retorna a contagem de falhas.
    """
    sweep_errors = 0
    due = db.collection_group("commands").where(
        "schedule_confirmation_due_epoch", "<=", now_epoch
    ).limit(50)
    for snapshot in due.stream():
        try:
            _update_schedule_confirmation(db, snapshot.reference, "timeout", now_epoch)
        except Exception as item_exc:
            sweep_errors += 1
            _log(
                "WARN",
                "schedule_confirmation_item_timeout_failed",
                cmd_path=snapshot.reference.path,
                error=str(item_exc),
            )
    return sweep_errors


def _is_unacked_manual_candidate(cmd: Dict[str, Any], cutoff_epoch: int) -> bool:
    """E4 (v5.27.0): comando manual on/off ainda `pending`, criado antes do corte e não marcado."""
    if not isinstance(cmd, dict):
        return False
    if str(cmd.get("last_status") or cmd.get("status") or "").strip().lower() != "pending":
        return False
    if cmd.get("origin") == "schedule" or cmd.get("schedule_confirmation_due_epoch") is not None:
        return False
    action = str(cmd.get("requested_action") or cmd.get("action") or "").strip().lower()
    if action not in ("on", "off"):
        return False
    if cmd.get("confirmation_timeout_epoch"):
        return False
    created = _safe_nonneg_int(cmd.get("created_epoch"), 0)
    return 0 < created <= cutoff_epoch


def _mark_command_unconfirmed(db, cmd_ref, cutoff_epoch: int, now_epoch: int) -> bool:
    """E4: marca o comando e grava o histórico na mesma transação (relê antes de escrever)."""
    history_ref = cmd_ref.parent.parent.collection("history").document(f"cmd-{cmd_ref.id}")

    @firestore.transactional
    def mark(transaction) -> bool:
        snap = cmd_ref.get(transaction=transaction)
        if not snap.exists:
            return False
        cmd = snap.to_dict() or {}
        if not _is_unacked_manual_candidate(cmd, cutoff_epoch):
            return False
        hist_snap = history_ref.get(transaction=transaction)
        action = str(cmd.get("requested_action") or cmd.get("action") or "").strip().lower()
        duration = _safe_nonneg_int(cmd.get("requested_duration", cmd.get("duration")), 0)
        transaction.update(cmd_ref, {
            "confirmation": "timeout",
            "confirmation_timeout_epoch": now_epoch,
            "updated_at": firestore.SERVER_TIMESTAMP,
        })
        record = {
            "device_id": cmd.get("device_id") or cmd_ref.parent.parent.id,
            "command_id": cmd_ref.id,
            "type": "command_execution",
            "source": str(cmd.get("origin") or "manual"),
            "status": "unconfirmed",
            "reason": "no_ack_timeout",
            "message": (
                "Sem confirmação da estação: o comando expirou sem resposta. "
                "Se a estação ainda confirmar, este registro será atualizado."
            ),
            "details": {"requested": {"action": action, "duration": duration}, "confirmation": "timeout"},
            "schema_version": 2,
            "event_code": "CMD_NO_ACK_TIMEOUT",
            "ui_hint": {"kind": "command", "severity": "warning"},
            "updated_at": firestore.SERVER_TIMESTAMP,
        }
        if not hist_snap.exists:
            record["timestamp"] = cmd.get("created_at") or firestore.SERVER_TIMESTAMP
        transaction.set(history_ref, record, merge=True)
        return True

    return bool(mark(db.transaction()))


# =====================================================================================
# v5.30.0 (BE-OTA-1): OTA "em andamento" sem sinal da estação
# =====================================================================================
def _epoch_of(value: Any) -> Optional[float]:
    """Epoch (s) de um número ou de um timestamp do Firestore; None se não der para saber."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    ts = getattr(value, "timestamp", None)
    if callable(ts):
        try:
            return float(ts())
        except Exception:
            return None
    return None


def _ota_stale_reason(ota: Dict[str, Any], now_epoch: int) -> Optional[str]:
    """Motivo se o OTA em andamento ficou sem sinal da estação além do prazo; senão None."""
    if not isinstance(ota, dict) or ota.get("in_progress") is not True:
        return None
    if ota.get("awaiting_reboot") is True:
        return None  # reinício/verificação: quem decide é a PresenceToFirestore
    st = str(ota.get("status") or "").strip().lower()
    started = _safe_nonneg_int(ota.get("started_epoch"), 0)
    upd = _epoch_of(ota.get("updated_at"))
    if st == "pending":
        base = started or (int(upd) if upd else 0)
        if base and now_epoch - base > OTA_NO_ACK_GRACE_SEC:
            return "ota_not_delivered"
        return None
    if st in ("received", "started", ""):
        last = int(upd) if upd else started
        if last and now_epoch - last > OTA_ACTIVE_TIMEOUT_SEC:
            return "ota_no_ack_timeout"
    return None


_OTA_STALE_MESSAGES = {
    "ota_not_delivered": (
        "Atualização não entregue: a estação não recebeu o pedido (provavelmente estava "
        "reiniciando ou sem conexão). Nada foi gravado na placa; pode tentar de novo."
    ),
    "ota_no_ack_timeout": (
        "Atualização sem resposta da estação dentro do prazo. A versão anterior continua "
        "instalada; se a estação ainda responder, este registro será atualizado."
    ),
}


def _mark_ota_stale(db, dev_ref, now_epoch: int) -> Optional[str]:
    """Marca o OTA vencido numa transação (relê antes de escrever). Devolve o motivo ou None."""

    @firestore.transactional
    def mark(transaction) -> Optional[str]:
        snap = dev_ref.get(transaction=transaction)
        if not snap.exists:
            return None
        ota = (snap.to_dict() or {}).get("ota_status") or {}
        reason = _ota_stale_reason(ota, now_epoch)
        if not reason:
            return None
        cmd_id = str(ota.get("last_command_id") or "").strip()
        demo_ref = dev_ref.collection("demo_view").document("current")
        demo_snap = demo_ref.get(transaction=transaction)
        cmd_ref = dev_ref.collection("commands").document(cmd_id) if cmd_id else None
        cmd_snap = cmd_ref.get(transaction=transaction) if cmd_ref is not None else None
        hist_ref = dev_ref.collection("history").document(f"cmd-{cmd_id}") if cmd_id else None
        hist_snap = hist_ref.get(transaction=transaction) if hist_ref is not None else None

        ts = firestore.SERVER_TIMESTAMP
        transaction.set(dev_ref, {"ota_status": {
            "in_progress": False,
            "awaiting_reboot": False,
            "status": "failed",
            "reason": reason,
            "error": "no_station_response",
            "timeout_epoch": now_epoch,
            "updated_at": ts,
        }}, merge=True)
        if demo_snap.exists:
            transaction.set(demo_ref, {"ota_status": {
                "in_progress": False,
                "awaiting_reboot": False,
                "status": "failed",
                "reason": reason,
                "updated_at": ts,
            }, "updated_at": ts}, merge=True)
        cmd = (cmd_snap.to_dict() or {}) if (cmd_snap is not None and cmd_snap.exists) else {}
        cmd_status = str(cmd.get("last_status") or cmd.get("status") or "").strip().lower()
        if cmd_snap is not None and cmd_snap.exists and cmd_status not in ("done", "failed"):
            transaction.update(cmd_ref, {
                "confirmation": "timeout",
                "confirmation_timeout_epoch": now_epoch,
                "updated_at": ts,
            })
        if hist_ref is not None and (hist_snap is None or not hist_snap.exists):
            transaction.set(hist_ref, {
                "device_id": dev_ref.id,
                "command_id": cmd_id,
                "type": "command_execution",
                "source": str(cmd.get("origin") or "manual"),
                "status": "unconfirmed",
                "reason": reason,
                "message": _OTA_STALE_MESSAGES.get(reason, _OTA_STALE_MESSAGES["ota_no_ack_timeout"]),
                "details": {
                    "requested": {"action": "ota", "target_version": ota.get("target_version")},
                    "confirmation": "timeout",
                },
                "schema_version": 2,
                "event_code": "OTA_NO_ACK_TIMEOUT",
                "ui_hint": {"kind": "command", "severity": "warning"},
                "timestamp": cmd.get("created_at") or ts,
                "updated_at": ts,
            }, merge=True)
        return reason

    return mark(db.transaction())


def _expire_stale_ota(db, now_epoch: int, dry_run: bool = False) -> Tuple[int, int]:
    """Varre `ota_status` das estações. Retorna (marcados, falhas); dry_run só conta."""
    marked = 0
    failures = 0
    ids: List[str] = []
    for dev_snap in db.collection("devices").select(["ota_status"]).limit(UNACKED_MAX_DEVICES).stream():
        ota = (dev_snap.to_dict() or {}).get("ota_status") or {}
        if not _ota_stale_reason(ota, now_epoch):
            continue
        cmd_id = str(ota.get("last_command_id") or "")
        if dry_run:
            marked += 1
            ids.append(cmd_id)
            continue
        try:
            reason = _mark_ota_stale(db, dev_snap.reference, now_epoch)
            if reason:
                marked += 1
                ids.append(f"{cmd_id}:{reason}")
        except Exception as item_exc:
            failures += 1
            _log("WARN", "ota_stale_mark_failed", device_path=dev_snap.reference.path,
                 error=str(item_exc)[:200])
    if (marked or failures) and not dry_run:
        _log("INFO", "ota_stale_sweep", marked=marked, failures=failures, command_ids=ids[:10])
    return marked, failures


_LAST_DRYRUN_IDS: List[str] = []


def _pending_commands_window(dev_ref: Any, low_epoch: int, high_epoch: int, max_pages: int) -> List[Any]:
    """v5.34.0 (SCH-UNACK-01): `pending` criados em [low, high], do mais novo para o mais velho, paginado.

    Precisa do índice composto `commands (last_status ASC, created_epoch DESC)`; sem ele o Firestore recusa
    (FAILED_PRECONDITION) e quem chama volta à consulta antiga. Junta as páginas ANTES de devolver, para a
    falha aparecer aqui e não no meio da marcação.
    """
    base = (
        dev_ref.collection("commands")
        .where("last_status", "==", "pending")
        .where("created_epoch", ">=", int(low_epoch))
        .where("created_epoch", "<=", int(high_epoch))
        .order_by("created_epoch", direction="DESCENDING")
        .limit(UNACKED_MAX_PER_DEVICE)
    )
    out: List[Any] = []
    last = None
    for _ in range(max(1, int(max_pages))):
        page = list((base.start_after(last) if last is not None else base).stream())
        out.extend(page)
        if len(page) < UNACKED_MAX_PER_DEVICE:
            break
        last = page[-1]
    return out


def _pending_commands_legacy(dev_ref: Any) -> List[Any]:
    """Consulta da v5.27.0 (só igualdade, índice automático): os 20 primeiros `pending` em ordem de ID."""
    return list(
        dev_ref.collection("commands")
        .where("last_status", "==", "pending")
        .limit(UNACKED_MAX_PER_DEVICE)
        .stream()
    )


def _expire_unacked_manual_commands(
    db, now_epoch: int, dry_run: bool = False, *,
    lookback_sec: Optional[int] = None, max_pages: Optional[int] = None,
) -> Tuple[int, int]:
    """E4: varre os comandos `pending` de cada estação. Retorna (marcados, falhas).
    Com dry_run=True só conta os candidatos (nada é gravado).
    v5.34.0 (SCH-UNACK-01): janela `lookback_sec` (padrão `UNACKED_LOOKBACK_SEC`) em páginas; sem o índice,
    a consulta antiga (WARN `unacked_sweep_window_fallback`)."""
    cutoff = now_epoch - UNACKED_COMMAND_GRACE_SEC
    janela = int(lookback_sec or UNACKED_LOOKBACK_SEC)
    paginas = int(max_pages or UNACKED_MAX_PAGES)
    marked = 0
    failures = 0
    ids: List[str] = []
    for dev_snap in db.collection("devices").select(["owner_uid"]).limit(UNACKED_MAX_DEVICES).stream():
        try:
            snaps = _pending_commands_window(dev_snap.reference, cutoff - janela, cutoff, paginas)
        except Exception as win_exc:
            _log("WARN", "unacked_sweep_window_fallback", error_code=_safe_error_code(win_exc),
                 error=_mask_error_text(win_exc))
            snaps = _pending_commands_legacy(dev_snap.reference)
        for snap in snaps:
            if not _is_unacked_manual_candidate(snap.to_dict() or {}, cutoff):
                continue
            if dry_run:
                marked += 1
                ids.append(snap.id)
                continue
            try:
                if _mark_command_unconfirmed(db, snap.reference, cutoff, now_epoch):
                    marked += 1
                    ids.append(snap.id)
            except Exception as item_exc:
                failures += 1
                _log("WARN", "unacked_command_mark_failed", cmd_path=snap.reference.path,
                     error_code=_safe_error_code(item_exc), error=_mask_error_text(item_exc))
    if (marked or failures) and not dry_run:
        _log("INFO", "unacked_command_sweep", marked=marked, failures=failures,
             command_ids=ids[:20])
    if dry_run:
        _LAST_DRYRUN_IDS[:] = ids[:20]
    return marked, failures


# =====================================================================================
# v5.36.0 (SCH-ITEM-NOHIST-01, parte b): ocorrência que o agendador não chegou a processar.
# O ciclo normal só olha o minuto atual e o anterior: se ele ficar 2 minutos ou mais sem rodar
# (função fora do ar, EventBridge sem disparar, Firestore indisponível), a ocorrência sumia sem
# registro. A varredura NÃO rega atrasado: só grava "não executada" no histórico.
# =====================================================================================
MISSED_SKIP_CODE = "missed_tick"
MISSED_SWEEP_EVERY_MIN = 5       # a cada quantos minutos a varredura roda
MISSED_SWEEP_MIN_AGE_MIN = 3     # T+0 e T+1 são do ciclo normal; T+2 é folga para um ciclo lento
MISSED_SWEEP_WINDOW_MIN = 60     # até onde olha para trás (parada mais longa que isso não é coberta)
MISSED_SWEEP_QUERY_LIMIT = 200   # agendas lidas por consulta
MISSED_SWEEP_MAX_RECORDS = 20    # registros gravados por varredura
_FIRESTORE_IN_MAX = 30           # limite do operador `in` do Firestore


def _missed_sweep_groups(now_local: datetime.datetime) -> List[Tuple[datetime.date, int, List[str]]]:
    """Minutos locais da janela da varredura, por dia local: (data, dia 1=Seg..7=Dom, ["HH:MM", ...]).
    Perto da meia-noite a janela pega dois dias (a ocorrência das 23:59 é de ontem)."""
    base = now_local.replace(second=0, microsecond=0)
    por_dia: Dict[datetime.date, List[str]] = {}
    for age in range(MISSED_SWEEP_MIN_AGE_MIN, MISSED_SWEEP_WINDOW_MIN + 1):
        dt = base - datetime.timedelta(minutes=age)
        por_dia.setdefault(dt.date(), []).append(dt.strftime("%H:%M"))
    return [(dia, dia.weekday() + 1, horas) for dia, horas in por_dia.items()]


def _sweep_missed_occurrences(
    db: Any, slots: List[Dict[str, Any]], default_offset: int, context: Any = None, dry_run: bool = False,
) -> Tuple[int, int, List[str]]:
    """Procura ocorrências de agenda entre `MISSED_SWEEP_MIN_AGE_MIN` e `MISSED_SWEEP_WINDOW_MIN`
    minutos atrás que não deixaram NENHUM rastro (nem comando, nem registro no histórico) e grava
    `skipped` com `skip_code="missed_tick"`. Devolve (achadas, gravadas, command_ids).

    Não é contada como perdida a agenda: criada ou alterada depois do próprio horário (não dá para
    saber como ela estava), de estação em outro fuso, sem dono ou sem documento. O registro usa o
    mesmo `command_id` determinístico da ocorrência: repetir a varredura não duplica nada.
    """
    found = 0
    recorded = 0
    command_ids: List[str] = []
    devices: Dict[str, Optional[Dict[str, Any]]] = {}
    utc = datetime.timezone.utc
    for sl in slots:
        base = sl["now_local"].replace(second=0, microsecond=0)
        for dia, day_flutter, horas in _missed_sweep_groups(base):
            for i in range(0, len(horas), _FIRESTORE_IN_MAX):
                chunk = horas[i:i + _FIRESTORE_IN_MAX]
                docs = list(
                    db.collection_group("schedules")
                    .where("enabled", "==", True)
                    .where("days", "array_contains", day_flutter)
                    .where("time", "in", chunk)
                    .limit(MISSED_SWEEP_QUERY_LIMIT)
                    .stream()
                )
                for doc in docs:
                    if not _has_enough_lambda_time(context):
                        return found, recorded, command_ids
                    schedule = doc.to_dict() or {}
                    device_ref = doc.reference.parent.parent
                    hhmm = str(schedule.get("time") or "").strip()
                    if device_ref is None or hhmm not in chunk:
                        continue
                    occ_local = datetime.datetime(
                        dia.year, dia.month, dia.day, int(hhmm[:2]), int(hhmm[3:5]), tzinfo=base.tzinfo,
                    )
                    # agenda criada ou alterada depois do horário: não dá para afirmar que era dela
                    upd = getattr(doc, "update_time", None)
                    if isinstance(upd, datetime.datetime):
                        if upd.tzinfo is None:
                            upd = upd.replace(tzinfo=utc)
                        if upd >= occ_local:
                            continue
                    schedule_id = doc.reference.id
                    command_id = build_command_id(schedule_id, occ_local, hhmm)
                    if device_ref.collection("history").document(f"cmd-{command_id}").get().exists:
                        continue
                    if device_ref.collection("commands").document(command_id).get().exists:
                        continue
                    device_id = device_ref.id
                    if device_id not in devices:
                        dev_snap = device_ref.get()
                        devices[device_id] = (dev_snap.to_dict() or {}) if dev_snap.exists else None
                    device_data = devices[device_id]
                    if device_data is None or not _owner_of(device_data):
                        continue
                    if _device_tz_offset(device_data, default_offset) != sl["tz_offset"]:
                        continue
                    found += 1
                    command_ids.append(command_id)
                    if dry_run or recorded >= MISSED_SWEEP_MAX_RECORDS:
                        continue
                    age_min = int((base - occ_local).total_seconds() // 60)
                    _current_device_id.set(device_id)
                    _current_schedule_id.set(schedule_id)
                    _current_tz_offset.set(sl["tz_offset"])
                    try:
                        wrote = save_history_log(
                            db, device_id, "skipped", "schedule",
                            f"Não executada: o agendador ficou sem rodar no horário desta agenda ({hhmm}).",
                            schedule_id=schedule_id,
                            schedule_label=_normalize_schedule_label(schedule.get("label")),
                            command_id=command_id,
                            extra={"schedule_id": schedule_id, "scheduled_time": hhmm,
                                   "scheduled_date": dia.isoformat(), "detected_after_min": age_min},
                            skip_code=MISSED_SKIP_CODE,
                        )
                    except Exception as exc:  # um registro que falha não trava os outros
                        wrote = False
                        _log("WARN", "missed_occurrence_record_failed", command_id=command_id,
                             error_code=_safe_error_code(exc))
                    if wrote:
                        recorded += 1
                        _log("WARN", "schedule_occurrence_missed", command_id=command_id,
                             scheduled_time=hhmm, detected_after_min=age_min)
    return found, recorded, command_ids


def publish_iot_command(device_id: str, payload: dict) -> str:
    """Publica o comando agendado no tópico MQTT com QoS 1 e retentativa anti-throttling."""
    topic = build_device_command_topic(device_id)
    mqtt_json_str = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    t0 = time.perf_counter()

    try:
        iot_client.publish(topic=topic, qos=1, payload=mqtt_json_str)
    except ClientError as e:
        err_code = e.response.get("Error", {}).get("Code", "")
        if err_code in (
            "ThrottlingException",
            "InternalFailureException",
            "ServiceUnavailableException",
        ):
            backoff_sec = round(0.4 + random.random() * 0.4, 3)
            time.sleep(backoff_sec)
            iot_client.publish(topic=topic, qos=1, payload=mqtt_json_str)
        else:
            raise

    _log(
        "DEBUG",
        "iot_command_published",
        topic=topic,
        publish_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
    )
    return topic


# =====================================================================================
# HANDLER PRINCIPAL DA LAMBDA
# =====================================================================================
def lambda_handler(event: Any, context: Any) -> Dict[str, Any]:
    """Ponto de entrada acionado a cada minuto pelo Amazon EventBridge."""
    request_id = getattr(context, "aws_request_id", "n/a")
    _current_request_id.set(request_id)
    _request_start_ns.set(time.perf_counter_ns())
    _current_device_id.set(None)
    _current_schedule_id.set(None)

    _cycle_weather_cache.clear()
    _cycle_telemetry_cache.clear()

    _current_tz_offset.set(None)

    # v5.28.0: um único relógio UTC; o horário de referência (`TZ_NAME`) só serve às
    # varreduras e ao corpo da resposta. Cada estação usa o próprio horário local.
    now_utc = _utcnow()
    now_ref = now_utc.astimezone(_reference_tz())
    now_epoch = int(time.time())

    # v5.35.0 (CFG-INT-01): variável numérica recusada na carga (vale o padrão); só o nome vai ao log.
    if _ENV_INT_REJECTED:
        _log("WARN", "config_env_invalid", names=sorted(set(_ENV_INT_REJECTED)))

    # v5.27.0 (E4): contagem sem gravar, só por invocação manual com IAM (o EventBridge
    # nunca envia esta chave; não há rota de API para esta Lambda).
    if isinstance(event, dict) and event.get("agrosmart_ota_stale_dryrun") is True:
        found, _ = _expire_stale_ota(get_firestore_client(), now_epoch, dry_run=True)
        _log("INFO", "ota_stale_dryrun", candidates=found)
        return {"dry_run": True, "ota_stale_candidates": found,
                "grace_sec": OTA_NO_ACK_GRACE_SEC, "active_timeout_sec": OTA_ACTIVE_TIMEOUT_SEC}
    if isinstance(event, dict) and event.get("agrosmart_unacked_dryrun") is True:
        found, _ = _expire_unacked_manual_commands(get_firestore_client(), now_epoch, dry_run=True)
        _log("INFO", "unacked_command_dryrun", candidates=found)
        return {"dry_run": True, "unacked_candidates": found, "command_ids": list(_LAST_DRYRUN_IDS),
                "grace_sec": UNACKED_COMMAND_GRACE_SEC}
    # v5.34.0 (SCH-UNACK-01): marcação única dos manuais antigos que a varredura nunca alcançou. Só por
    # invocação manual com IAM (CloudShell); o EventBridge nunca manda esta chave. DIAGNOSTICO só conta.
    if isinstance(event, dict) and "agrosmart_unacked_backfill" in event:
        modo = event.get("agrosmart_unacked_backfill")
        if modo not in ("DIAGNOSTICO", "CONFIRMO"):
            return {"backfill": "recusado", "motivo": "use DIAGNOSTICO ou CONFIRMO"}
        seco = modo != "CONFIRMO"
        found, falhas = _expire_unacked_manual_commands(
            get_firestore_client(), now_epoch, dry_run=seco,
            lookback_sec=UNACKED_BACKFILL_LOOKBACK_SEC, max_pages=UNACKED_BACKFILL_MAX_PAGES,
        )
        _log("INFO", "unacked_backfill", mode=modo, candidates=found, failures=falhas)
        return {"backfill": modo, "unacked_candidates" if seco else "marked": found, "failures": falhas,
                "command_ids": list(_LAST_DRYRUN_IDS) if seco else None,
                "lookback_days": UNACKED_BACKFILL_LOOKBACK_SEC // 86400}

    # v5.36.0 (SCH-ITEM-NOHIST-01, parte b): contagem sem gravar das ocorrências que a varredura
    # registraria agora. Só por invocação manual com IAM (o EventBridge nunca manda esta chave).
    if isinstance(event, dict) and event.get("agrosmart_missed_dryrun") is True:
        dry_db = get_firestore_client()
        dry_default = _default_tz_offset_hours(now_utc)
        dry_offsets, _, _ = _discover_tz_offsets(dry_db, dry_default)
        found, _, ids = _sweep_missed_occurrences(
            dry_db, [_local_slot(now_utc, off) for off in dry_offsets], dry_default, context, dry_run=True,
        )
        _log("INFO", "missed_occurrence_dryrun", candidates=found)
        return {"dry_run": True, "missed_candidates": found, "command_ids": ids[:50],
                "min_age_min": MISSED_SWEEP_MIN_AGE_MIN, "window_min": MISSED_SWEEP_WINDOW_MIN}

    default_offset = _default_tz_offset_hours(now_utc)

    try:
        db = get_firestore_client()

        # v5.28.0: um grupo por deslocamento em uso (dia, horário e tolerância LOCAIS)
        tz_offsets, tz_source, tz_devices_read = _discover_tz_offsets(db, default_offset)
        slots = [_local_slot(now_utc, off) for off in tz_offsets]

        _log(
            "INFO",
            "scheduler_tick",
            now_utc=now_utc.isoformat(),
            now_local=now_ref.isoformat(),
            default_tz_offset=default_offset,
            tz_source=tz_source,
            tz_devices_read=tz_devices_read,
            tz_groups=[
                {
                    "tz_offset": sl["tz_offset"],
                    "now_local": sl["now_local"].isoformat(),
                    "day_flutter": sl["day_flutter"],
                    "candidate_times": sl["candidate_times"],
                }
                for sl in slots
            ],
            dynamo_table=DYNAMO_TABLE,
        )

        t0_q = time.perf_counter()
        work_items: List[Tuple[Dict[str, Any], Any]] = []
        for sl in slots:
            group_docs = list(
                db.collection_group("schedules")
                .where("enabled", "==", True)
                .where("days", "array_contains", sl["day_flutter"])
                .where("time", "in", sl["candidate_times"])
                .limit(MAX_SCHEDULES_PER_TICK)
                .stream()
            )
            if len(group_docs) >= MAX_SCHEDULES_PER_TICK:
                _log(
                    "WARN",
                    "scheduler_tick_limit_reached",
                    matched_count=len(group_docs),
                    max_schedules_per_tick=MAX_SCHEDULES_PER_TICK,
                    tz_offset=sl["tz_offset"],
                )
            for group_doc in group_docs:
                work_items.append((sl, group_doc))
        query_ms = round((time.perf_counter() - t0_q) * 1000.0, 2)

        _log(
            "DEBUG",
            "schedules_collection_group_queried",
            matched_count=len(work_items),
            tz_groups=len(slots),
            query_latency_ms=query_ms,
        )

        executed = 0
        skipped = 0
        duplicates = 0
        errors = 0
        demo_auth_cache: Dict[str, Dict[str, Any]] = {}
        sched_limit_cache: Dict[str, Optional[List[str]]] = {}

        try:
            errors += _expire_scheduled_confirmations(db, now_epoch)
        except Exception as exc:
            errors += 1
            _log("ERROR", "schedule_confirmation_sweep_failed", error=str(exc))

        # v5.27.0 (E4): comandos manuais sem confirmação (a cada N minutos; falha = WARN)
        if now_ref.minute % UNACKED_SWEEP_EVERY_MIN == 0:
            try:
                _expire_unacked_manual_commands(db, now_epoch)
            except Exception as exc:
                _log("WARN", "unacked_command_sweep_failed", error=str(exc)[:200])
            # v5.30.0 (BE-OTA-1): OTA em andamento sem sinal da estação
            try:
                _expire_stale_ota(db, now_epoch)
            except Exception as exc:
                _log("WARN", "ota_stale_sweep_failed", error=str(exc)[:200])

        for slot, doc in work_items:
            # v5.28.0: horário local do grupo de fuso desta agenda
            now_local = slot["now_local"]
            current_day_flutter = slot["day_flutter"]
            current_time_str = slot["current_time"]
            _current_tz_offset.set(slot["tz_offset"])

            if not _has_enough_lambda_time(context):
                _log(
                    "WARN",
                    "scheduler_tick_time_budget_exhausted",
                    executed=executed,
                    skipped=skipped,
                )
                break

            # v5.35.0 (SCH-ITEM-NOHIST-01): o que o registro de "erro interno" precisa saber da ocorrência
            item_ctx: Dict[str, Any] = {}

            try:
                schedule = doc.to_dict() or {}
                device_ref = doc.reference.parent.parent
                if device_ref is None:
                    continue

                device_id = device_ref.id
                schedule_ref = doc.reference
                schedule_id = schedule_ref.id

                _current_device_id.set(device_id)
                _current_schedule_id.set(schedule_id)

                sched_time_str = str(schedule.get("time") or current_time_str).strip()
                is_catchup_from_prev_min = (sched_time_str != current_time_str)
                command_id = build_command_id(schedule_id, now_local, sched_time_str)
                item_ctx = {
                    "device_id": device_id,
                    "schedule_id": schedule_id,
                    "command_id": command_id,
                    "label": _normalize_schedule_label(schedule.get("label")),
                    # última tentativa da ocorrência: o minuto de tolerância (ou 23:59, que não tem)
                    "last_attempt": is_catchup_from_prev_min or sched_time_str == "23:59",
                }

                if is_catchup_from_prev_min:
                    existing_cmd_snap = (
                        device_ref.collection("commands").document(command_id).get()
                    )
                    if existing_cmd_snap.exists:
                        existing_cmd_data = existing_cmd_snap.to_dict() or {}
                        existing_st = str(
                            existing_cmd_data.get("last_status")
                            or existing_cmd_data.get("status")
                            or ""
                        ).strip().lower()
                        if (
                            existing_cmd_data.get("reservation_released_by_off_id")
                            or existing_st != "publish_failed"
                        ):
                            continue
                    else:
                        existing_hist_snap = (
                            device_ref.collection("history").document(f"cmd-{command_id}").get()
                        )
                        if existing_hist_snap.exists:
                            continue

                label = _normalize_schedule_label(schedule.get("label"))
                duration_s = _parse_schedule_duration_s(schedule)

                device_doc = device_ref.get()
                if not device_doc.exists:
                    _log("WARN", "device_not_found")
                    errors += 1
                    continue

                device_data = device_doc.to_dict() or {}

                # v5.28.0: só dispara no grupo do fuso da própria estação
                device_offset = _device_tz_offset(device_data, default_offset)
                if device_offset != slot["tz_offset"]:
                    _log(
                        "DEBUG",
                        "schedule_skipped_other_tz_group",
                        device_tz_offset=device_offset,
                    )
                    continue

                owner_uid = _owner_of(device_data)
                if not owner_uid:
                    _log("WARN", "schedule_skipped_unowned_device")
                    skipped += 1
                    continue

                # v5.34.0 (SCH-01): no máximo MAX_SCHEDULES_PER_DEVICE agendas por estação no servidor
                allowed_ids = _schedule_ids_over_limit_guard(device_ref, sched_limit_cache)
                if allowed_ids is not None and schedule_id not in allowed_ids:
                    save_history_log(
                        db,
                        device_id,
                        "skipped",
                        "schedule",
                        f"Ignorado: a estação passou do limite de {MAX_SCHEDULES_PER_DEVICE} agendas.",
                        schedule_id=schedule_id,
                        schedule_label=label,
                        command_id=command_id,
                        extra={"schedule_id": schedule_id, "max_schedules": MAX_SCHEDULES_PER_DEVICE},
                        skip_code="schedule_limit",
                    )
                    _log("WARN", "schedule_over_device_limit", max_schedules=MAX_SCHEDULES_PER_DEVICE)
                    skipped += 1
                    continue

                settings = device_data.get("settings") or {}
                state = device_data.get("state") or {}
                ota_status = device_data.get("ota_status") or {}

                # v5.33.0 (WATER-04): litros que esta ocorrência usaria (com o teto do convidado).
                water_duration_s = (
                    min(duration_s, DEMO_MAX_ON_DURATION_SEC)
                    if schedule.get("created_by_demo") is True and isinstance(duration_s, int)
                    else duration_s
                )
                water_avoided = _water_avoided(device_data, water_duration_s)
                water_day = now_local.strftime("%Y-%m-%d")

                # 0) GUARDA ZERO-TRUST POR SESSÃO PARA AGENDAMENTOS DEMO (F1.1 + F1.3)
                if schedule.get("created_by_demo") is True:
                    if device_id not in demo_auth_cache:
                        auth_snap = device_ref.collection("private").document("demo_auth").get()
                        demo_auth_cache[device_id] = (
                            (auth_snap.to_dict() or {}) if auth_snap.exists else {}
                        )
                    demo_expired, demo_exp_reason = _is_demo_schedule_expired_or_revoked(
                        schedule, demo_auth_cache[device_id], now_epoch
                    )
                    if demo_expired:
                        try:
                            schedule_ref.set({"enabled": False}, merge=True)
                        except Exception as pause_err:
                            _log("WARN", "demo_schedule_autopause_failed", error=str(pause_err))
                        msg = f"Ignorado e pausado: Agendamento de Usuário Teste encerrado ({demo_exp_reason})."
                        save_history_log(
                            db,
                            device_id,
                            "skipped",
                            "schedule",
                            msg,
                            schedule_id=schedule_id,
                            schedule_label=label,
                            command_id=command_id,
                            extra={"schedule_id": schedule_id, "reason": "demo_pass_expired"},
                        )
                        skipped += 1
                        _log("INFO", "demo_schedule_autopause_triggered", reason=demo_exp_reason)
                        continue

                # 1A) CHECAGEM DE OTA EM ANDAMENTO
                if _is_ota_lock_still_active(ota_status, now_epoch):
                    msg = "Ignorado: Estação em processo de atualização de firmware (OTA)."
                    save_history_log(
                        db,
                        device_id,
                        "skipped",
                        "schedule",
                        msg,
                        schedule_id=schedule_id,
                        schedule_label=label,
                        command_id=command_id,
                        extra={"schedule_id": schedule_id, "reason": "ota_in_progress"},
                    )
                    skipped += 1
                    continue

                # 1B) CHECAGEM DE CONCORRÊNCIA DE VÁLVULA (EXCETUANDO PRÓPRIO RETRY DE PUBLISH_FAILED)
                same_holder_now = str(state.get("current_command_id") or "") == command_id
                if _is_valve_lock_still_active(state, now_utc) and not same_holder_now:
                    locked_origin = state.get("valve_origin") or "manual"
                    msg = f"Ignorado: Válvula já se encontra aberta noutra operação ({locked_origin})."
                    was_locked_in_tx = save_history_log(
                        db,
                        device_id,
                        "skipped",
                        "schedule",
                        msg,
                        schedule_id=schedule_id,
                        schedule_label=label,
                        command_id=command_id,
                        extra={"locked_origin": locked_origin, "schedule_id": schedule_id},
                        final_valve_conflict=True,
                    )
                    if was_locked_in_tx:
                        skipped += 1
                        continue

                # v5.34.0 (SCH-TARGET-01): sem meta válida vale 60 %, igual ao site (antes: 100 %)
                target_moisture, target_source = _resolve_target_moisture(settings)
                if target_source == "default":
                    _log("WARN", "schedule_target_default_used", target_moisture=target_moisture)

                enable_weather = bool(settings.get("enable_weather_control", False))
                try:
                    lat = float(settings.get("latitude", 0.0) or 0.0)
                    lon = float(settings.get("longitude", 0.0) or 0.0)
                except Exception:
                    lat, lon = 0.0, 0.0

                # 2) TELEMETRIA & SENSORES DE BORDA (FAIL-CLOSED ESTRITO — F3.5)
                snapshot, effective_max_age = get_latest_telemetry_snapshot(
                    device_id, settings=settings
                )
                if snapshot is None:
                    msg = "Ignorado: Telemetria indisponível, incompleta ou desatualizada (proteção fail-closed)."
                    save_history_log(
                        db,
                        device_id,
                        "skipped",
                        "schedule",
                        msg,
                        schedule_id=schedule_id,
                        schedule_label=label,
                        command_id=command_id,
                        extra={"telemetry_max_age_sec": effective_max_age},
                    )
                    skipped += 1
                    continue

                if snapshot.get("soil_fault") is True:
                    msg = "Ignorado: Sensor de solo reportou falha elétrica (cabo desligado ou curto)."
                    save_history_log(
                        db,
                        device_id,
                        "skipped",
                        "schedule",
                        msg,
                        schedule_id=schedule_id,
                        schedule_label=label,
                        command_id=command_id,
                        skip_code="soil_fault",
                    )
                    skipped += 1
                    continue

                if snapshot.get("rain_detected") is True:
                    msg = "Ignorado: Sensor físico da estação detetou chuva no momento."
                    save_history_log(
                        db,
                        device_id,
                        "skipped",
                        "weather_ai",
                        msg,
                        schedule_id=schedule_id,
                        schedule_label=label,
                        command_id=command_id,
                        skip_code="rain_sensor",
                        water=water_avoided,
                        water_day=water_day,
                    )
                    skipped += 1
                    continue

                current_moisture = snapshot["soil_moisture"]
                if current_moisture >= target_moisture:
                    msg = f"Ignorado: Solo já húmido em {int(current_moisture)}% (Meta: {int(target_moisture)}%)"
                    save_history_log(
                        db,
                        device_id,
                        "skipped",
                        "schedule",
                        msg,
                        schedule_id=schedule_id,
                        schedule_label=label,
                        command_id=command_id,
                        extra={
                            "soil_moisture": current_moisture,
                            "target_moisture": target_moisture,
                            **({"target_source": "default"} if target_source == "default" else {}),
                        },
                        skip_code="soil_wet",
                        water=water_avoided,
                        water_day=water_day,
                    )
                    skipped += 1
                    continue

                # 3) PREVISÃO DE CLIMA EXTERNA NAS PRÓXIMAS 3 HORAS (Open-Meteo)
                if enable_weather and (lat != 0.0 or lon != 0.0):
                    should_skip, reason = check_rain_forecast(lat, lon, now_local)
                    if should_skip:
                        save_history_log(
                            db,
                            device_id,
                            "skipped",
                            "weather_ai",
                            f"Cancelado: {reason}",
                            schedule_id=schedule_id,
                            schedule_label=label,
                            command_id=command_id,
                            skip_code="rain_forecast",
                            water=water_avoided,
                            water_day=water_day,
                        )
                        skipped += 1
                        continue

                # 4) TRANSAÇÃO ATÓMICA DE RESERVA E DISPARO DO COMANDO
                now_ts = int(time.time())
                initial_expires_at = now_ts + COMMAND_TTL_SECONDS

                def _reserve(expected_target: float):
                    return _atomic_reserve_and_create_scheduled_command(
                        db=db,
                        device_ref=device_ref,
                        command_id=command_id,
                        duration_s=duration_s,
                        schedule_ref=schedule_ref,
                        schedule_label=label,
                        now_local=now_local,
                        expected_sched_time=sched_time_str,
                        expected_day_flutter=current_day_flutter,
                        command_expires_epoch=initial_expires_at,
                        expected_tz_offset=slot["tz_offset"],
                        default_tz_offset=default_offset,
                        expected_target_moisture=expected_target,
                        expected_owner_uid=owner_uid,
                    )

                (
                    tx_status,
                    tx_detail,
                    effective_duration_s,
                    effective_issued_at,
                    effective_expires_at,
                ) = _reserve(target_moisture)

                # v5.34.0 (SCH-TOCTOU-01): a meta mudou entre a decisão e a reserva -> reavalia UMA vez
                if tx_status == "decision_changed":
                    old_target = target_moisture
                    fresh_doc = device_ref.get()
                    fresh_data = (fresh_doc.to_dict() or {}) if fresh_doc.exists else {}
                    target_moisture, target_source = _resolve_target_moisture(fresh_data.get("settings") or {})
                    _log("INFO", "schedule_decision_reevaluated", command_id=command_id,
                         old_target=old_target, new_target=target_moisture)
                    if current_moisture >= target_moisture:
                        save_history_log(
                            db,
                            device_id,
                            "skipped",
                            "schedule",
                            f"Ignorado: Solo já húmido em {int(current_moisture)}% (Meta: {int(target_moisture)}%)",
                            schedule_id=schedule_id,
                            schedule_label=label,
                            command_id=command_id,
                            extra={
                                "soil_moisture": current_moisture,
                                "target_moisture": target_moisture,
                                "target_changed_from": old_target,
                                **({"target_source": "default"} if target_source == "default" else {}),
                            },
                            skip_code="soil_wet",
                            water=water_avoided,
                            water_day=water_day,
                        )
                        skipped += 1
                        continue
                    (
                        tx_status,
                        tx_detail,
                        effective_duration_s,
                        effective_issued_at,
                        effective_expires_at,
                    ) = _reserve(target_moisture)
                    if tx_status == "decision_changed":
                        save_history_log(
                            db,
                            device_id,
                            "skipped",
                            "schedule",
                            "Ignorado: a meta de umidade mudou duas vezes durante a decisão; a próxima agenda usa a meta nova.",
                            schedule_id=schedule_id,
                            schedule_label=label,
                            command_id=command_id,
                            extra={"schedule_id": schedule_id, "reason": "target_changed"},
                            skip_code="settings_changed",
                        )
                        _log("WARN", "schedule_decision_changed_twice", command_id=command_id)
                        skipped += 1
                        continue

                if tx_status == "owner_changed":
                    skipped += 1
                    _log("WARN", "schedule_aborted_owner_changed", command_id=command_id)
                    continue

                if tx_status in ("schedule_disabled_or_changed", "demo_schedule_expired"):
                    skipped += 1
                    _log(
                        "INFO",
                        "schedule_aborted_at_transaction",
                        command_id=command_id,
                        decision=tx_status,
                        reason=tx_detail,
                    )
                    continue

                if tx_status == "demo_limit":
                    skipped += 1
                    sched_sid = str(schedule.get("demo_session_id") or "").strip()
                    _log(
                        "WARN",
                        "demo_schedule_limit_rejected",
                        command_id=command_id,
                        reason=tx_detail,
                        demo_sid_hash=_hash_demo_sid_for_log(sched_sid),
                    )
                    continue

                if tx_status == "retry_expired":
                    # v5.35.0 (CMD-RETRY-EXP-01): o comando que falhou ao publicar já venceu; não reenvia.
                    skipped += 1
                    _log("WARN", "schedule_retry_expired", command_id=command_id)
                    continue

                if tx_status == "duplicate":
                    if not is_catchup_from_prev_min:
                        duplicates += 1
                        _log("INFO", "duplicate_scheduled_command", command_id=command_id)
                    continue

                if tx_status in ("already_blocked", "blocked_valve"):
                    skipped += 1
                    _log(
                        "INFO",
                        "scheduled_occurrence_blocked",
                        command_id=command_id,
                        decision=tx_status,
                        locked_origin=tx_detail,
                    )
                    continue

                if tx_status == "locked":
                    skipped += 1
                    msg = f"Ignorado (transação): Recurso ocupado por ({tx_detail})."
                    save_history_log(
                        db,
                        device_id,
                        "skipped",
                        "schedule",
                        msg,
                        schedule_id=schedule_id,
                        schedule_label=label,
                        command_id=command_id,
                        extra={"locked_origin": tx_detail, "schedule_id": schedule_id},
                    )
                    continue

                if tx_status != "created":
                    errors += 1
                    continue

                payload = {
                    "device_id": device_id,
                    "command_id": command_id,
                    "action": "on",
                    "duration": effective_duration_s,
                    "origin": "schedule",
                    "schedule_id": schedule_id,
                    "issued_at": effective_issued_at,
                    "expires_at": effective_expires_at,
                }

                try:
                    publish_iot_command(device_id, payload)
                except Exception as pub_err:
                    errors += 1
                    pub_code = _safe_error_code(pub_err)
                    _rollback_scheduled_lock_on_publish_error(
                        db, device_ref, command_id, pub_code
                    )
                    _log("WARN", "schedule_publish_error", command_id=command_id,
                         error_code=pub_code, error=_mask_error_text(pub_err))
                    _update_schedule_confirmation(
                        db, device_ref.collection("commands").document(command_id), "publish_error"
                    )
                    continue

                _update_schedule_confirmation(
                    db, device_ref.collection("commands").document(command_id), "published"
                )
                # v5.29.0: disparo visível nos logs (schedule_id/device_id/tz_offset vêm do contexto)
                _log(
                    "INFO",
                    "schedule_dispatched",
                    command_id=command_id,
                    local_time=now_local.isoformat(),
                    duration_s=effective_duration_s,
                )
                executed += 1

            except Exception as item_err:
                errors += 1
                _log(
                    "ERROR",
                    "schedule_item_processing_failed",
                    error_type=type(item_err).__name__,
                    error_code=_safe_error_code(item_err),
                    error=_mask_error_text(item_err, 300),
                )
                # v5.35.0 (SCH-ITEM-NOHIST-01): na última tentativa da ocorrência o usuário passa a ver
                # no histórico que a agenda não rodou. Na primeira tentativa não grava, para o minuto de
                # tolerância ainda poder tentar de novo. Se o comando já existe, `save_history_log` não
                # escreve por cima (a varredura de confirmação cuida dele).
                if item_ctx.get("last_attempt"):
                    try:
                        save_history_log(
                            db,
                            item_ctx["device_id"],
                            "skipped",
                            "schedule",
                            "Não executada: erro interno do agendador. A próxima ocorrência segue normalmente.",
                            schedule_id=item_ctx["schedule_id"],
                            schedule_label=item_ctx["label"],
                            command_id=item_ctx["command_id"],
                            extra={
                                "schedule_id": item_ctx["schedule_id"],
                                "error_code": _safe_error_code(item_err),
                            },
                            skip_code="internal_error",
                        )
                    except Exception as hist_err:
                        _log("WARN", "schedule_item_error_history_failed",
                             error_code=_safe_error_code(hist_err))

        # v5.36.0 (SCH-ITEM-NOHIST-01, parte b): depois das agendas do minuto, para nunca atrasar uma
        # rega. Falha aqui é só aviso: não muda o resultado do ciclo.
        if now_ref.minute % MISSED_SWEEP_EVERY_MIN == 0 and _has_enough_lambda_time(context):
            try:
                missed_found, missed_recorded, _ = _sweep_missed_occurrences(db, slots, default_offset, context)
                if missed_found:
                    _log("WARN", "missed_occurrence_sweep", found=missed_found, recorded=missed_recorded)
            except Exception as exc:
                _log("WARN", "missed_occurrence_sweep_failed", error_code=_safe_error_code(exc))

        _current_device_id.set(None)
        _current_schedule_id.set(None)
        _current_tz_offset.set(None)

        body = {
            "message": "Scheduler cycle completed",
            "executed": executed,
            "skipped": skipped,
            "duplicates": duplicates,
            "errors": errors,
            "timestamp": now_ref.isoformat(),
            "tz_groups": [sl["tz_offset"] for sl in slots],
            "request_id": request_id,
        }

        if errors > 0:
            _log("WARN", "scheduler_cycle_had_errors", **body)
        else:
            _log("INFO", "scheduler_cycle_completed", **body)

        return {
            "statusCode": 200,
            "body": json.dumps(body, ensure_ascii=False),
        }

    except Exception as e:
        _log(
            "ERROR",
            "scheduler_critical_error",
            error_type=type(e).__name__,
            error=str(e),
        )
        raise


# =====================================================================================
# v5.32.0 — Aquecimento / teste de fumaça do deploy (tools/aws/gerar_deploy_lambda.py)
# Só reage a {"agrosmart_warmup": true} no NÍVEL MAIS ALTO do evento. O EventBridge nunca
# manda essa chave e esta Lambda não tem rota de API. Este caminho NÃO roda ciclo de agendas,
# não lê agendas e não publica comando: só abre o cliente do Firestore e devolve {"warmup": "ok"}.
# =====================================================================================
_agrosmart_handler_original = lambda_handler


def lambda_handler(event: Any, context: Any) -> Dict[str, Any]:  # noqa: F811
    if isinstance(event, dict) and event.get("agrosmart_warmup") is True:
        t0 = time.perf_counter()
        try:
            estado = "ok" if get_firestore_client() is not None else "sem_cliente"
        except Exception as e:  # nunca falha o aquecimento
            estado = "erro:" + type(e).__name__
        return {"warmup": "ok", "firestore": estado, "version": "5.36.0",
                "ms": int((time.perf_counter() - t0) * 1000)}
    return _agrosmart_handler_original(event, context)
