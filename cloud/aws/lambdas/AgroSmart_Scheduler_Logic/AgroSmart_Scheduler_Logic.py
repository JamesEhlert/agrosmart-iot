"""
=====================================================================================
ARQUIVO: backend/LambdasFuncs/AgroSmart_Scheduler_Logic/AgroSmart_Scheduler_Logic.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca (Fase 1B — Limites das Agendas Demo)
DATA DE CRIACAO: 2026-02-18 07:00
ULTIMA ATUALIZACAO: 2026-12-08T12:00:00Z (UTC)
VERSAO: v5.31.0 — Histórico do convidado em coleção separada e sanitizada (WEB-06)
=====================================================================================
CHANGELOG v5.31.0 (2026-12-08, backlog WEB-06):
- Agenda pulada (chuva, solo úmido, válvula ocupada, limite do convidado...), comando sem
  confirmação (`no_ack_timeout`) e agenda vencida sem confirmação gravam também a projeção
  `history_guest/cmd-{id}` na MESMA transação (bloco AGRO_GUEST_HISTORY v1, cópia exata de
  `backend/shared/agro_guest_history.py`). Mensagens geradas por código (o texto original,
  que pode citar origem interna ou OTA, não é copiado).
- Ao criar o comando `pending` da agenda, apaga a projeção antiga da mesma ocorrência (um
  'pulado' anterior não fica valendo; o desfecho vem do ACK).
- Erro na projeção só gera WARN `guest_history_projection_failed`; nada mais muda.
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
    """Lê variável de ambiente inteira com fallback seguro para não quebrar o cold start."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        parsed = int(raw.strip())
    except (TypeError, ValueError):
        return default
    if min_val is not None and parsed < min_val:
        return default
    if max_val is not None and parsed > max_val:
        return default
    return parsed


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

TELEMETRY_MAX_AGE_SEC = int(os.getenv("TELEMETRY_MAX_AGE_SEC", "180"))
MAX_FUTURE_CLOCK_SKEW_SEC = int(os.getenv("MAX_FUTURE_CLOCK_SKEW_SEC", "60"))
MAX_VALVE_DURATION_S = int(os.getenv("MAX_VALVE_DURATION_S", "900"))
MAX_SCHEDULES_PER_TICK = int(os.getenv("MAX_SCHEDULES_PER_TICK", "50"))
WEATHER_FORECAST_WINDOW_HOURS = int(os.getenv("WEATHER_FORECAST_WINDOW_HOURS", "3"))
RAIN_PROB_THRESHOLD_PCT = int(os.getenv("RAIN_PROB_THRESHOLD_PCT", "70"))
COMMAND_TTL_SECONDS = int(os.getenv("COMMAND_TTL_SECONDS", "120"))
STALE_LOCK_GRACE_SEC = int(os.getenv("STALE_LOCK_GRACE_SEC", "15"))
OTA_LOCK_TTL_SECONDS = int(os.getenv("OTA_LOCK_TTL_SECONDS", "300"))
SAFE_REMAINING_TIME_MS = int(os.getenv("SAFE_REMAINING_TIME_MS", "2500"))

# v5.27.0 (E4): comandos manuais sem confirmação
UNACKED_COMMAND_GRACE_SEC = _env_int("UNACKED_COMMAND_GRACE_SEC", 150, min_val=60, max_val=3600)
UNACKED_SWEEP_EVERY_MIN = _env_int("UNACKED_SWEEP_EVERY_MIN", 5, min_val=1, max_val=60)
UNACKED_MAX_DEVICES = _env_int("UNACKED_MAX_DEVICES", 25, min_val=1, max_val=200)
UNACKED_MAX_PER_DEVICE = _env_int("UNACKED_MAX_PER_DEVICE", 20, min_val=1, max_val=200)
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
        "fw_backend": "v5.31.0",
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
    """Converte `duration_minutes` da agenda em segundos inteiros limitados a `[1, MAX_VALVE_DURATION_S]`."""
    raw_dur_min = schedule_dict.get("duration_minutes", 5)
    try:
        val_min = float(raw_dur_min if raw_dur_min is not None else 5)
        if not math.isfinite(val_min):
            val_min = 5.0
    except Exception:
        val_min = 5.0
    raw_duration_s = int(val_min) * 60
    return max(1, min(raw_duration_s, MAX_VALVE_DURATION_S))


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
    cfg_interval_ms = int((settings or {}).get("telemetry_interval_ms") or 30000)
    cache_key = (device_id, cfg_interval_ms)
    if cache_key in _cycle_telemetry_cache:
        return _cycle_telemetry_cache[cache_key]

    fallback_max_age = compute_effective_telemetry_max_age_sec(settings or {}, None)

    try:
        t0 = time.perf_counter()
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

    hourly = data.get("hourly") or {}
    hourly_times = hourly.get("time") or []
    hourly_probs = hourly.get("precipitation_probability") or []

    if not hourly_probs:
        res = (False, "Sem dados de precipitação (prosseguindo)")
        _cycle_weather_cache[cache_key] = res
        return res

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
    """Verifica se há uma atualização OTA em andamento (`in_progress` ou `awaiting_reboot`)."""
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
    return now_epoch <= effective_deadline


def _normalize_schedule_label(value: Any) -> Optional[str]:
    return (value.strip()[:80] or None) if isinstance(value, str) else None


def _occurrence_schedule_label(history: dict, fallback: Optional[str]) -> Optional[str]:
    return _normalize_schedule_label(history.get("schedule_label", fallback))


# >>> AGRO_GUEST_HISTORY_BEGIN v1 (copia exata de backend/shared/agro_guest_history.py)
import datetime as _gh_dt
import re as _gh_re

GUEST_HISTORY_COLLECTION = "history_guest"
GUEST_PROJECTION_VERSION = 1
GUEST_RETENTION_DAYS = 90

_GH_ID_RE = _gh_re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_GH_REASON_RE = _gh_re.compile(r"^[a-z0-9_]{1,48}$")
_GH_SOIL_RE = _gh_re.compile(r"(\d{1,3})\s*%\s*\(Meta:\s*(\d{1,3})\s*%\)")

# Motivos de valvula que o convidado pode ver (o site ja traduz todos).
_GH_SAFE_REASONS = frozenset((
    "duration_elapsed", "timeout", "safety_timeout", "manual_stop", "manual_off",
    "already_off", "valve_not_on", "rain_interlock", "power_loss_reset",
    "duplicate_ignored", "command_expired", "rate_limited", "device_rate_limited",
    "valve_cooldown", "ack_outbox_busy", "ack_storage_unavailable",
    "failsafe_no_deadline", "failsafe", "power_unstable", "station_unstable",
    "power_loss_rollback", "failsafe_guard_timer", "valve_task_stall",
    "valve_guard_pending", "cancelled_by_off", "superseded_by_off",
    "valve_already_open", "no_ack_timeout", "local_button_stop", "button_stuck",
    "raining_before_activation", "raining_now", "valve_busy", "valve_failed_to_start",
    "brownout_safe_mode", "durable_reservation_failed", "station_busy",
    # motivos de agenda pulada (gerados por _gh_skip_reason)
    "demo_pass_expired", "demo_cooldown", "demo_quota_exhausted",
    "telemetry_unavailable", "soil_sensor_fault", "soil_already_wet",
    "rain_forecast", "schedule_skipped",
))
_GH_REASON_ALIASES = {
    "crash_loop_safe_mode": "station_unstable",
    "ota_busy": "station_busy",
    "ota_in_progress": "station_busy",
}
_GH_EARLY_STOP = frozenset((
    "manual_off", "manual_stop", "local_button_stop", "cancelled_by_off",
    "superseded_by_off", "button_stuck", "rain_interlock",
))
_GH_SKIP_TEXT = {
    "demo_pass_expired": "agenda do convidado pausada porque o passe terminou",
    "demo_cooldown": "limite de espera do convidado entre irrigações",
    "demo_quota_exhausted": "cota de irrigação do convidado esgotada",
    "station_busy": "estação em manutenção",
    "valve_busy": "válvula ocupada por outra operação",
    "telemetry_unavailable": "leituras da estação indisponíveis, proteção ativa",
    "soil_sensor_fault": "sensor de solo com falha",
    "raining_now": "chuva detectada no local",
    "rain_forecast": "previsão de chuva",
    "schedule_skipped": "proteção automática",
}


def _gh_str(value):
    return value.strip() if isinstance(value, str) else ""


def _gh_int(value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if lo <= value <= hi else None


def _gh_dur_text(seconds):
    """Mesmo padrao do historico ('por N s'): o site converte para '5 min'."""
    return f" por {seconds} s" if seconds else ""


def _gh_reason(value):
    r = _gh_str(value).lower()
    if not r or not _GH_REASON_RE.match(r):
        return None
    r = _GH_REASON_ALIASES.get(r, r)
    if r in _GH_SAFE_REASONS:
        return r
    return "station_busy" if r.startswith("ota_") else None


def _gh_skip_reason(record, extra):
    """Classifica a agenda pulada so por codigos e prefixos fixos (texto nunca copiado)."""
    code = _gh_reason(extra.get("reason"))
    if code:
        return code, None
    if extra.get("locked_origin") is not None:
        return "valve_busy", None
    if extra.get("telemetry_max_age_sec") is not None:
        return "telemetry_unavailable", None
    msg = _gh_str(record.get("message"))
    if _gh_str(record.get("source")) == "weather_ai":
        return ("raining_now", None) if "chuva no momento" in msg else ("rain_forecast", None)
    if "Sensor de solo" in msg:
        return "soil_sensor_fault", None
    m = _GH_SOIL_RE.search(msg)
    if m:
        return "soil_already_wet", (int(m.group(1)), int(m.group(2)))
    return "schedule_skipped", None


def guest_history_projection(record, *, now_epoch):
    """
    Recebe o registro de `history` (ja mesclado com o que existia) e devolve o
    documento sanitizado para `history_guest`, ou None se o convidado nao deve ve-lo.
    `timestamp`/`updated_at` passam como vierem (sentinela do servidor ou data).
    """
    if not isinstance(record, dict):
        return None
    details = record.get("details") if isinstance(record.get("details"), dict) else {}
    typ = _gh_str(record.get("type")).lower()
    src = _gh_str(record.get("source")).lower()
    if (
        typ == "security_alert"
        or src in ("unregistered", "device", "ota", "config")
        or _gh_str(record.get("event_code")) == "CMD_UNREGISTERED"
        or details.get("unregistered") is True
        or typ.startswith("ota")
    ):
        return None

    req = details.get("requested") if isinstance(details.get("requested"), dict) else {}
    fin = details.get("final") if isinstance(details.get("final"), dict) else {}
    req_d = _gh_int(req.get("duration"), 0, 86400)
    fin_d = _gh_int(fin.get("duration"), 0, 86400)
    status = _gh_str(record.get("status")).lower()
    result = _gh_str(record.get("result")).lower() or _gh_str(details.get("result")).lower()
    result = result if result in ("success", "failed") else None
    reason = _gh_reason(record.get("reason"))
    raw_cid = _gh_str(record.get("command_id"))
    cid = raw_cid if _GH_ID_RE.match(raw_cid) else None
    sched_id = _gh_str(record.get("schedule_id"))
    is_sched = bool(sched_id) or src == "schedule" or (cid or "").startswith("sched-")
    pre = "Agendamento: " if is_sched else ""

    if typ == "skipped":
        extra = record.get("extra") if isinstance(record.get("extra"), dict) else {}
        reason, soil = _gh_skip_reason(record, extra)
        out_type, out_src, action, status, result = "skipped", (
            "weather_ai" if src == "weather_ai" else "schedule"), "on", "skipped", None
        if soil:
            message = f"Agendamento não executado: solo já úmido ({soil[0]}%, meta {soil[1]}%)"
        else:
            message = f"Agendamento não executado: {_GH_SKIP_TEXT.get(reason, _GH_SKIP_TEXT['schedule_skipped'])}"
    elif typ == "local_action":
        kind = _gh_str(record.get("local_kind")).lower() or _gh_str(details.get("local_kind")).lower()
        if kind not in ("on", "off"):
            return None   # display e qualquer outro botao ficam de fora
        out_type, out_src, action, cid = "local_action", "local_button", kind, None
        if status not in ("started", "done", "failed"):
            return None
        if kind == "off":
            message = "Válvula desligada pelo botão da estação"
        elif status == "started":
            message = f"Irrigação ligada pelo botão da estação{_gh_dur_text(req_d)}"
        elif result == "failed" or status == "failed":
            message = "Irrigação pelo botão da estação não realizada"
        elif reason in _GH_EARLY_STOP:
            message = f"Irrigação pelo botão da estação encerrada antes do fim{_gh_dur_text(fin_d)}"
        else:
            message = f"Irrigação pelo botão da estação concluída{_gh_dur_text(fin_d or req_d)}"
    elif typ == "command_execution":
        action = _gh_str(req.get("action")).lower() or _gh_str(fin.get("action")).lower()
        if action not in ("on", "off"):
            return None   # OTA, config, display: so o titular ve
        if not status and result:
            status = "done" if result == "success" else "failed"
        if status not in ("done", "failed", "unconfirmed"):
            return None   # pending/started/received: so o desfecho e projetado
        if status == "unconfirmed":
            result = None   # sem confirmacao nao ha resultado (mesmo que um campo antigo diga outra coisa)
        out_type = "command_execution"
        out_src = "schedule" if is_sched else "manual"
        if status == "unconfirmed":
            message = f"{pre}{'irrigação' if action == 'on' else 'desligamento'} sem confirmação da estação"
        elif action == "off":
            message = f"{pre}válvula desligada" if result != "failed" else f"{pre}desligamento não realizado"
        elif result == "failed" or status == "failed":
            message = f"{pre}irrigação não realizada"
        elif reason in _GH_EARLY_STOP:
            message = f"{pre}irrigação encerrada antes do fim{_gh_dur_text(fin_d)}"
        else:
            message = f"{pre}irrigação concluída{_gh_dur_text(fin_d or req_d)}"
        message = message[0].upper() + message[1:]
    else:
        return None

    ts = record.get("timestamp")
    if ts is None:
        ts = record.get("updated_at")
    if ts is None:
        return None   # sem data o registro nao apareceria na linha do tempo
    doc = {
        "type": out_type,
        "source": out_src,
        "status": status,
        "result": result,
        "reason": reason,
        "message": message,
        "command_id": cid,
        "details": {
            "requested": {"action": action, "duration": req_d},
            "final": {"action": _gh_str(fin.get("action")).lower() or action, "duration": fin_d},
        },
        "timestamp": ts,
        "updated_at": record.get("updated_at") if record.get("updated_at") is not None else ts,
        "projection_version": GUEST_PROJECTION_VERSION,
        "expires_at": _gh_dt.datetime.fromtimestamp(
            int(now_epoch) + GUEST_RETENTION_DAYS * 86400, tz=_gh_dt.timezone.utc),
    }
    if is_sched:
        if sched_id and _GH_ID_RE.match(sched_id):
            doc["schedule_id"] = sched_id
        label = record.get("schedule_label")
        if isinstance(label, str) and label.strip():
            doc["schedule_label"] = label.strip()[:80]
    tzo = _gh_int(record.get("station_tz_offset"), -12, 14)
    if tzo is not None:
        doc["station_tz_offset"] = tzo
    for key in ("result", "reason", "command_id"):
        if doc[key] is None:
            del doc[key]
    for part in ("requested", "final"):
        if doc["details"][part]["duration"] is None:
            del doc["details"][part]["duration"]
    return doc
# <<< AGRO_GUEST_HISTORY_END v1


def _guest_ref(history_ref: Any) -> Any:
    return history_ref.parent.parent.collection(GUEST_HISTORY_COLLECTION).document(history_ref.id)


def _mirror_guest_history(transaction: Any, history_ref: Any, record: Dict[str, Any]) -> None:
    """v5.31.0 (WEB-06): projecao do convidado na MESMA transacao do historico.
    Falha da projecao nunca derruba a agenda: so sai o log WARN."""
    try:
        doc = guest_history_projection(record, now_epoch=int(time.time()))
    except Exception as exc:  # projecao e acessoria: a agenda e a valvula vem primeiro
        _log("WARN", "guest_history_projection_failed", history_id=history_ref.id, error=type(exc).__name__)
        return
    if doc is not None:
        transaction.set(_guest_ref(history_ref), doc)


def _set_history_and_guest(transaction: Any, history_ref: Any, record: Dict[str, Any],
                           *, merge: bool = False, base: Optional[Dict[str, Any]] = None) -> None:
    """Grava o historico e, em seguida, a projecao do convidado (registro ja mesclado)."""
    transaction.set(history_ref, record, merge=merge)
    merged = dict(base or {}) if merge else {}
    merged.update(record)
    _mirror_guest_history(transaction, history_ref, merged)


def _schedule_skip_record(
    device_id, log_type, source, message, command_id, schedule_id, schedule_label,
    history, extra=None, *, final_valve_conflict=False,
):
    record = {
        "type": log_type, "source": source, "device_id": device_id,
        "command_id": command_id, "schedule_id": schedule_id,
        "schedule_label": _occurrence_schedule_label(history, schedule_label),
        "message": message, "timestamp": firestore.SERVER_TIMESTAMP,
        "updated_at": firestore.SERVER_TIMESTAMP, "extra": extra or {},
    }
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
) -> Tuple[str, Optional[str], int, int, int]:
    """
    Executa numa única Transação Atómica (`@firestore.transactional`):
      1. Relê `schedules/{schedule_id}` (e `private/demo_auth` apenas para agendas Demo)
         para confirmar que a agenda continua `enabled == True`, no mesmo horário/dia
         (SCH-1), que a estação continua no mesmo fuso (v5.28.0, `expected_tz_offset`)
         e que a sessão Demo segue ativa (F1.3);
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
            _set_history_and_guest(
                transaction,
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
            new_retry_count = int(existing_cmd.get("retry_count") or 0) + 1
            prior_created = int(existing_cmd.get("created_epoch") or 0)
            prior_on_exp = int(existing_cmd.get("on_expires_epoch") or 0)
            if prior_created > 0 and prior_on_exp > now_epoch:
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
            _set_history_and_guest(transaction, history_ref, _schedule_skip_record(
                device_id, "skipped", "schedule",
                f"Ignorado (transação): Recurso ocupado por ({locked_origin}).",
                command_id, schedule_ref.id, fresh_label, history,
                {"locked_origin": locked_origin, "schedule_id": schedule_ref.id},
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

                _set_history_and_guest(
                    transaction,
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
        # v5.31.0 (WEB-06): um "pulado" anterior desta ocorrência deixa de valer para o convidado.
        transaction.delete(_guest_ref(history_ref))
        return ("created", None, effective_duration_s, effective_issued_at, effective_expires_at)

    tx = db.transaction()
    return _tx_schedule(tx)


def _rollback_scheduled_lock_on_publish_error(
    db: firestore.Client, device_ref: Any, command_id: str, error_msg: str
) -> None:
    """Registra erro MQTT, preservando a reserva nova quando a entrega é incerta."""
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
                "error": error_msg[:500],
            },
            merge=True,
        )
        if snap.exists:
            state = (snap.to_dict() or {}).get("state") or {}
            if state.get("current_command_id") == command_id and state.get("valve_pending") is not True:
                cleared_state = {
                    "valve_open": False,
                    "valve_origin": None,
                    "current_command_id": None,
                    "valve_ends_at": now_server,
                }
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
        _log("WARN", "rollback_scheduled_lock_failed", error=str(e))


def save_history_log(
    db, device_id, log_type, source, message, command_id, schedule_id, *,
    schedule_label, extra=None, final_valve_conflict=False,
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
            actual_extra["locked_origin"] = locked_origin
            actual_message = f"Ignorado: Válvula já se encontra aberta noutra operação ({locked_origin})."

        _set_history_and_guest(transaction, history_ref, _schedule_skip_record(
            device_id, log_type, source, actual_message, command_id, schedule_id,
            schedule_label, history, actual_extra, final_valve_conflict=final_valve_conflict,
        ))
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
        if outcome == "timeout":
            # v5.31.0 (WEB-06): o convidado vê a agenda sem confirmação (dados do próprio comando).
            sched = command.get("schedule") if isinstance(command.get("schedule"), dict) else {}
            _mirror_guest_history(transaction, history_ref, {
                "type": "command_execution", "source": "schedule", "status": "unconfirmed",
                "reason": "no_ack_timeout", "command_id": cmd_ref.id,
                "schedule_id": sched.get("id"), "schedule_label": sched.get("label"),
                "station_tz_offset": sched.get("tz_offset"),
                "details": {"requested": {
                    "action": command.get("requested_action") or command.get("action"),
                    "duration": command.get("requested_duration", command.get("duration")),
                }},
                "timestamp": command.get("created_at") or firestore.SERVER_TIMESTAMP,
                "updated_at": firestore.SERVER_TIMESTAMP,
            })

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
        # v5.31.0 (WEB-06): histórico + projeção do convidado (mesclada com o registro anterior)
        _set_history_and_guest(
            transaction, history_ref, record, merge=True,
            base=(hist_snap.to_dict() or {}) if hist_snap.exists else {},
        )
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


def _expire_unacked_manual_commands(db, now_epoch: int, dry_run: bool = False) -> Tuple[int, int]:
    """E4: varre os comandos `pending` de cada estação. Retorna (marcados, falhas).
    Com dry_run=True só conta os candidatos (nada é gravado)."""
    cutoff = now_epoch - UNACKED_COMMAND_GRACE_SEC
    marked = 0
    failures = 0
    ids: List[str] = []
    for dev_snap in db.collection("devices").select(["owner_uid"]).limit(UNACKED_MAX_DEVICES).stream():
        query = (
            dev_snap.reference.collection("commands")
            .where("last_status", "==", "pending")
            .limit(UNACKED_MAX_PER_DEVICE)
        )
        for snap in query.stream():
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
                     error=str(item_exc)[:200])
    if (marked or failures) and not dry_run:
        _log("INFO", "unacked_command_sweep", marked=marked, failures=failures,
             command_ids=ids[:20])
    if dry_run:
        _LAST_DRYRUN_IDS[:] = ids[:20]
    return marked, failures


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
    now_ref = now_utc.astimezone(pytz.timezone(TZ_NAME))
    now_epoch = int(time.time())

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

                owner_uid = str(device_data.get("owner_uid") or device_data.get("ownerUid") or "").strip()
                if not owner_uid:
                    _log("WARN", "schedule_skipped_unowned_device")
                    skipped += 1
                    continue

                settings = device_data.get("settings") or {}
                state = device_data.get("state") or {}
                ota_status = device_data.get("ota_status") or {}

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

                try:
                    target_moisture = float(settings.get("target_soil_moisture", 100))
                    if not math.isfinite(target_moisture):
                        target_moisture = 100.0
                    target_moisture = max(0.0, min(100.0, target_moisture))
                except Exception:
                    target_moisture = 100.0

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
                        },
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
                        )
                        skipped += 1
                        continue

                # 4) TRANSAÇÃO ATÓMICA DE RESERVA E DISPARO DO COMANDO
                now_ts = int(time.time())
                initial_expires_at = now_ts + COMMAND_TTL_SECONDS

                (
                    tx_status,
                    tx_detail,
                    effective_duration_s,
                    effective_issued_at,
                    effective_expires_at,
                ) = _atomic_reserve_and_create_scheduled_command(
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
                )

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
                    _rollback_scheduled_lock_on_publish_error(
                        db, device_ref, command_id, str(pub_err)
                    )
                    _log("WARN", "schedule_publish_error", command_id=command_id, error=str(pub_err))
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
                    error=str(item_err),
                )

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
