"""
=====================================================================================
ARQUIVO: backend/LambdasFuncs/AgroSmart_V5_GetTelemetry/AgroSmart_V5_GetTelemetry.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca (Fase 1 & 3 — F1.1, F1.5, F3.3, F3.4)
DATA DE CRIACAO: 2026-02-18 06:45
ULTIMA ATT: 2026-12-25T03:59:00Z (UTC)
VERSAO: v5.33.0 (auditoria das Lambdas: erro de dependência vira 503, "última leitura" sem horário do futuro)
=====================================================================================
PROPÓSITO ARQUITETURAL:
Função AWS Lambda acionada pelo Amazon API Gateway (`GET /telemetry`) para consultar
séries temporais de telemetria armazenadas na tabela `AgroTelemetryData_V5` do Amazon
DynamoDB, com validação estrita de propriedade Multi-Tenant (`owner_uid`) ou sessão
temporária Zero-Credential (`demo_sid` e `demo_device_id`) via `private/demo_auth`.

CHANGELOG v5.33.0 (2026-12-25, auditoria das Lambdas de 23/12, pacote `tel` 5.33.0):
- ERR-CLASS-01: "não consegui conferir" deixa de virar "sem permissão". Falha do Firestore na leitura da
  posse (titular ou convidado) respondia 403; agora responde 503 com `Retry-After` e
  `reason="dependency_unavailable"`. DynamoDB limitando ou fora do ar na leitura respondia 500 sem
  `Retry-After`; agora também é 503. Recusa de verdade (outra conta, sessão revogada) continua 403.
- SCH-FUTURE-TS-01 (metade da GetTelemetry): a "última leitura" (pedido sem `start_time`/`end_time`)
  passa a consultar `timestamp <= agora + MAX_FUTURE_CLOCK_SKEW_SEC` (padrão 60 s). Antes, uma leitura
  gravada com o relógio adiantado ficava no topo e escondia as leituras boas até o tempo real alcançar
  aquele horário. Consulta por período não muda (o fim da janela já vem do pedido).
- OBS-SKIP-01: dia de resumo que não deu para ler (formato desconhecido ou corrompido) deixa de ser
  pulado em silêncio: sai um WARN `telemetry_rollup_day_unreadable` com a quantidade, uma vez por pedido.
- CFG-INT-01: as 11 variáveis numéricas passam a ser lidas com faixa; valor que não é número ou está fora
  da faixa volta ao padrão e sai um WARN `config_env_invalid` só com o nome. Antes um valor inválido
  impedia a função de carregar (todo pedido virava 502).
- O campo `fw_backend` do log acompanha a versão.

CHANGELOG v5.32.1 (2026-12-24, backlog DATA-QUAL-02 / TB-62):
- Mesmo bloco QUARENTENA da TelemetryRollup 5.1.1: mais 2 períodos de teste do titular (05/11 08:15–09:15Z,
  −16,4 °C; 09/12 18:15–20:15Z, até 42,3 °C). Nada mais muda.

CHANGELOG v5.32.0 (2026-12-21, backlog DATA-QUAL-01):
- `_agg_values` (pontos resumidos da leitura bruta: período até 6 h e os últimos 30 a 45 min dos períodos
  longos) usa as mesmas regras da TelemetryRollup 5.1.0: ar inteiro fora com temperatura fora de −20..70 °C
  ou umidade fora de (0, 100] % (o 0,0 °C/0 % e o 149,8 °C do FW-AHT-ZERO-01); solo fora com `soil_raw`
  fora de 100..4080. A leitura bruta (sem `agg`) continua saindo como está gravada: quem filtra é o site.
- DATA-QUAL-02: bloco QUARENTENA (igual ao da TelemetryRollup) tira dos pontos resumidos os sensores
  dos períodos em quarentena (leitura que não era o clima do jardim). A leitura bruta sem `agg` não muda.
- Nada muda em autenticação, posse, limite de pedidos, projeção do convidado ou formato da resposta.

CHANGELOG v5.31.0 (2026-12-18, backlog DATA-01: gráficos leves em períodos longos):
- Parâmetro novo e opcional `agg=auto` (com `start_time`/`end_time`). Sem ele, NADA muda (v5.30.0).
  - Período de até 6 h: lê a leitura bruta como antes; se passar do número de pontos pedido, agrupa em
    intervalos (1, 2, 5... min) com MÉDIA, mínima e máxima de verdade (antes: 1 leitura a cada N, que
    escondia picos).
  - Período maior: lê a tabela de resumos `AgroTelemetryRollup_V5` (1 item por dia com 96 intervalos de
    15 min, mantida pela Lambda TelemetryRollup). 24 h = 2 itens em vez de ~2.900; 1 ano = ~366 itens
    (antes, 7 dias já vinha cortado em 6.000 leituras). Os últimos 30 a 45 min vêm sempre da leitura bruta,
    para o fim do gráfico estar em dia mesmo se o resumo atrasar.
  - O servidor escolhe o tamanho do intervalo (15 min ... 7 dias) para caber em `downsample` pontos
    (padrão 240, teto 400) e alinha os intervalos ao fuso da estação (`tz`, em minutos).
  - Cada ponto tem o formato de uma leitura (`timestamp` = início do intervalo, `sensors` = médias) mais o
    bloco `agg` (`n`, `min`, `max`). Sensor sem leitura válida no intervalo: solo sai com `soil_fault`,
    ar com `sys.aht_ok=false` (o site já interrompe a linha nesses casos).
  - Janela máxima com `agg=auto`: 400 dias (`MAX_AGG_WINDOW_SEC`); sem ele continua 90 dias.
  - Resumo fora do ar, sem permissão ou sem nenhum dia no período: WARN `telemetry_rollup_unavailable`
    (só o tipo do erro) e a resposta sai pelo caminho antigo. `ROLLUP_TABLE` vazia desliga os resumos.
- Mesmas travas de antes, na mesma ordem: limite de pedidos (custo 5), posse da estação ou sessão do
  convidado, e só então qualquer leitura. O convidado recebe os pontos pela mesma projeção (TEL-PROJ-01;
  `agg` entrou em `GUEST_TOP_FIELDS` porque o site passou a ler).

CHANGELOG v5.30.0 (2026-12-15, backlog API-05, TEL-PROJ-01, LOG-MIN-01 e CORS-02):
- API-05: limite de pedidos em janela fixa de 60 s na tabela `AgroSmart_RateLimit_V5` (a mesma da SendCommand),
  ANTES de qualquer leitura no Firestore ou no DynamoDB. Orçamento por minuto: titular 120 (por UID), convidado
  60 (por sessão `demo_sid`). Custo de cada pedido: leitura curta (sem janela de tempo e `limit` <= 10, como a
  "última leitura" a cada 30 s e a conferência da válvula a cada 2,5 s) = 1; consulta por período, gráfico ou
  página grande = 5. Estourou: HTTP 429 `reason=telemetry_rate_limited`, `retry_after_sec` e `Retry-After`
  (o site já trata o 429). DynamoDB fora do ar ou sem permissão: plano B em RAM por container, WARN
  `tel_rate_limit_fallback_ram` no máximo 1 vez a cada 5 min. `TEL_RATE_OWNER_PER_MIN`/`TEL_RATE_DEMO_PER_MIN`
  = 0 desliga. A chave guarda só um hash do UID/sessão (nunca o valor).
- TEL-PROJ-01: o convidado recebe só os campos que o site lê (`GUEST_*_FIELDS`, conferidos contra o código do
  site no teste `test_get_telemetry_v530.py`). Campo novo do firmware não chega ao convidado até alguém decidir.
  O titular continua recebendo a linha inteira.
- LOG-MIN-01: nenhuma linha de log leva o UID inteiro. `user_id` vira `uid8` (8 primeiros caracteres) +
  `uid_hash` (SHA-256, 12 hex), igual à SendCommand 5.46.0; UID dentro de texto de erro vira `<uid8…>`.
- CORS-02: sem `ALLOWED_ORIGINS`, o padrão tem só os domínios oficiais (localhost só pela variável).

CHANGELOG v5.29.0 (2026-12-10, auditoria de segurança de 10/12: FLAG-01):
- `REQUIRE_AUTH` e `ENFORCE_DEVICE_OWNERSHIP` só desligam com o valor explícito "false". Antes, qualquer
  valor diferente de "true" ("1", "yes", "true " com espaço) desligava a conferência de posse e da sessão
  do convidado: qualquer token aceito pelo autorizador (inclusive de um passe já expirado) leria a
  telemetria de qualquer estação. Desligada de propósito, sai um WARN `security_flag_disabled` uma vez por
  container. Com a configuração no ar o comportamento é idêntico ao da v5.28.0 (que nunca foi implantada:
  o próximo deploy leva CORS-01 + FLAG-01 juntos).

CHANGELOG v5.28.0 (2026-12-10, backlog CORS-01):
- `ALLOWED_ORIGINS` com "*" (configuração errada) não libera mais qualquer site: o curinga é ignorado e,
  se só sobrar ele, volta a lista oficial `DEFAULT_ALLOWED_ORIGINS`. WARN `cors_wildcard_ignored` uma vez
  por container, sem o valor configurado. `_resolve_cors_origin` nunca devolve "*". Com a configuração
  atual (lista restrita) o comportamento é idêntico ao da v5.27.0.

CHANGELOG v5.27.0 (2026-11-21):
- F1.1 & F1.5: Valida sessão Demo exclusivamente contra `devices/{id}/private/demo_auth`
  com corte inclusivo (`now_epoch >= demo_exp`) e cache demo desativado por padrão
  (`DEMO_OWNERSHIP_CACHE_TTL_SEC = 0`) para revogação imediata. Remove `shared_uids`
  e fallback legado `ALLOW_LEGACY_DEMO_AUTH`.
- F3.3: Exige `TOKEN_SECRET` dedicado (env var ou parâmetro SSM `/...`) em modo
  fail-closed, eliminando o reuso inseguro da chave privada RSA do Google e a chave
  efêmera em RAM. Remove cliente ocioso de `secretsmanager`.
- F3.4: Omite `Access-Control-Allow-Origin` quando `Origin` não está na allowlist.
=====================================================================================
"""

from __future__ import annotations

import base64
import contextvars
import datetime
import hashlib
import hmac
import json
import math
import os
import re
import time
import zlib
from decimal import Decimal
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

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


from boto3.dynamodb.conditions import Key
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

# =====================================================================================
# CONTEXTVARS E LOG ESTRUTURADO JSON COM CRONÓMETRO DE EXECUÇÃO (ELAPSED_MS)
# =====================================================================================
_current_request_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "request_id", default=None
)
_request_start_ns: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "request_start_ns", default=None
)
_current_user_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "user_id", default=None
)
_current_device_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "device_id", default=None
)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
_LOG_RANK = {"DEBUG": 10, "INFO": 20, "WARN": 30, "WARNING": 30, "ERROR": 40}


def _uid8(uid: Any) -> str:
    """v5.30.0 (LOG-MIN-01): os 8 primeiros caracteres do UID (o titular reconhece "sou eu")."""
    return str(uid).strip()[:8]


def _uid_hash(uid: Any) -> str:
    """v5.30.0 (LOG-MIN-01): pseudônimo estável do UID (SHA-256, 12 hex), igual ao da SendCommand."""
    return hashlib.sha256(str(uid).strip().encode("utf-8")).hexdigest()[:12]


def _mask_uid_fields(fields: Dict[str, Any], uid: Optional[str]) -> None:
    """v5.30.0 (LOG-MIN-01): troca `user_id` por `uid8` + `uid_hash` e tira o UID inteiro de textos."""
    explicit = fields.pop("user_id", None)
    alvo = str(explicit or uid or "").strip()
    if not alvo:
        return
    fields.setdefault("uid8", _uid8(alvo))
    fields.setdefault("uid_hash", _uid_hash(alvo))
    if len(alvo) < 9:
        return
    troca = f"<{_uid8(alvo)}…>"
    for k, v in list(fields.items()):
        if isinstance(v, str) and alvo in v:
            fields[k] = v.replace(alvo, troca)


def _log(level: str, event_name: str, **fields: Any) -> None:
    """
    Emite log estruturado em JSON no CloudWatch com `request_id`, `uid8`/`uid_hash`
    (nunca o UID inteiro, v5.30.0), `device_id` e `elapsed_ms` injetados via `contextvars`.
    """
    lvl_upper = level.upper()
    if _LOG_RANK.get(lvl_upper, 20) < _LOG_RANK.get(LOG_LEVEL, 20):
        return

    rid = _current_request_id.get()
    if rid and "request_id" not in fields:
        fields["request_id"] = rid

    _mask_uid_fields(fields, _current_user_id.get())

    did = _current_device_id.get()
    if did and "device_id" not in fields:
        fields["device_id"] = did

    start_ns = _request_start_ns.get()
    elapsed_ms: Optional[float] = None
    if start_ns is not None:
        elapsed_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000.0, 2)

    payload = {
        "level": lvl_upper,
        "component": "GetTelemetry",
        "fw_backend": "v5.33.0",
        "event_name": event_name,
        "elapsed_ms": elapsed_ms,
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        **{k: v for k, v in fields.items() if v is not None},
    }
    print(json.dumps(payload, ensure_ascii=False, default=str))


# =====================================================================================
# CONFIGURAÇÕES E CONSTANTES DE SEGURANÇA, PERFORMANCE E PAGINAÇÃO
# =====================================================================================
AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
TABLE_NAME = os.getenv("DYNAMODB_TABLE", "AgroTelemetryData_V5")


def _env_flag_default_true(name: str) -> bool:
    """v5.29.0 (FLAG-01): flag de segurança fail-closed. Só "false" (sem diferenciar maiúsculas, ignorando
    espaços) desliga; ausente ou qualquer outro valor mantém ligada. Mesma regra da SendCommand."""
    raw = os.getenv(name)
    if raw is None:
        return True
    return raw.strip().lower() != "false"


REQUIRE_AUTH = _env_flag_default_true("REQUIRE_AUTH")
ENFORCE_DEVICE_OWNERSHIP = _env_flag_default_true("ENFORCE_DEVICE_OWNERSHIP")
for _flag_nome, _flag_valor in (("REQUIRE_AUTH", REQUIRE_AUTH), ("ENFORCE_DEVICE_OWNERSHIP", ENFORCE_DEVICE_OWNERSHIP)):
    if not _flag_valor:
        _log("WARN", "security_flag_disabled", flag=_flag_nome)

def _env_number(name: str, default: float, min_val: float, max_val: float, *, as_float: bool = False) -> Any:
    """v5.33.0 (CFG-INT-01): número do ambiente com faixa. Ausente = padrão. Valor que não é número, não é
    finito ou está fora da faixa também volta ao padrão, com um WARN que traz só o NOME da variável
    (nunca o valor). Antes era `int(os.getenv(...))` direto: um valor inválido impedia a função de carregar."""
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        parsed = float(str(raw).strip()) if as_float else int(str(raw).strip())
    except (TypeError, ValueError):
        parsed = None
    if parsed is None or not math.isfinite(parsed) or parsed < min_val or parsed > max_val:
        _log("WARN", "config_env_invalid", name=name)
        return default
    return parsed


def _env_int(name: str, default: int, min_val: int, max_val: int) -> int:
    """Inteiro do ambiente dentro da faixa (ver `_env_number`)."""
    return _env_number(name, default, min_val, max_val)


MAX_LIMIT = _env_int("MAX_LIMIT", 200, 1, 1000)
MAX_RANGE_LIMIT = _env_int("MAX_RANGE_LIMIT", 3000, 1, 10000)
MAX_RAW_SCAN_ITEMS = _env_int("MAX_RAW_SCAN_ITEMS", 3000, 1, 20000)
MAX_CHART_RAW_SCAN_ITEMS = _env_int("MAX_CHART_RAW_SCAN_ITEMS", 6000, 1, 20000)
MAX_INTERNAL_DYNAMO_PAGES = _env_int("MAX_INTERNAL_DYNAMO_PAGES", 6, 1, 50)
MAX_TIME_WINDOW_SEC = _env_int("MAX_TIME_WINDOW_SEC", 90 * 86400, 3600, 366 * 86400)

MAX_QUERY_TIME_SEC = _env_number("MAX_QUERY_TIME_SEC", 2.5, 0.1, 25.0, as_float=True)
SAFE_REMAINING_TIME_MS = _env_int("SAFE_REMAINING_TIME_MS", 1800, 0, 60000)

OWNERSHIP_CACHE_TTL_SEC = _env_int("OWNERSHIP_CACHE_TTL_SEC", 30, 0, 3600)
# Cache demo = 0s por padrão para garantir revogação imediata sincronizada com o Firestore
DEMO_OWNERSHIP_CACHE_TTL_SEC = _env_int("DEMO_OWNERSHIP_CACHE_TTL_SEC", 0, 0, 300)
# v5.33.0 (SCH-FUTURE-TS-01): quanto o horário de uma leitura pode passar do relógio da nuvem e ainda
# entrar na "última leitura". Mesmo padrão do agendador 5.35.0.
MAX_FUTURE_CLOCK_SKEW_SEC = _env_int("MAX_FUTURE_CLOCK_SKEW_SEC", 60, 0, 3600)
# v5.33.0 (ERR-CLASS-01): espera sugerida quando o Firestore ou o DynamoDB não responderam (503).
DEPENDENCY_RETRY_AFTER_SEC = 5
FIRESTORE_INIT_RETRY_COOLDOWN_SEC = 15.0

MIN_DOWNSAMPLE_POINTS = 10
MAX_DOWNSAMPLE_POINTS = 1500

TOKEN_TTL_SEC = _env_int("TOKEN_TTL_SEC", 3600, 60, 86400)

# v5.30.0 (CORS-02): o padrão tem só os domínios oficiais. Para testar o site local (localhost:5173),
# coloque a origem na variável ALLOWED_ORIGINS; sem a variável, localhost não vale em produção.
DEFAULT_ALLOWED_ORIGINS = (
    "https://agrosmart-v5.web.app,"
    "https://agrosmart-v5.firebaseapp.com"
)
ALLOWED_ORIGINS_RAW = os.getenv("ALLOWED_ORIGINS", DEFAULT_ALLOWED_ORIGINS).strip()
# v5.28.0 (CORS-01): curinga "*" nunca vale (fail-closed). Se aparecer na configuração, é ignorado;
# se só sobrar ele, volta para a lista oficial acima. O aviso no log não mostra o valor configurado.
if "*" in [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",")]:
    _sem_curinga = [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",") if o.strip() and o.strip() != "*"]
    ALLOWED_ORIGINS_RAW = ",".join(_sem_curinga) if _sem_curinga else DEFAULT_ALLOWED_ORIGINS
    _log("WARN", "cors_wildcard_ignored", fallback_default=not _sem_curinga)

DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")


def _env_nonneg_int(name: str, default: int) -> int:
    """Inteiro >= 0 do ambiente; valor ausente, inválido ou negativo volta ao padrão."""
    try:
        val = int(str(os.getenv(name, str(default))).strip())
    except (TypeError, ValueError):
        return default
    return val if val >= 0 else default


# v5.30.0 (API-05): limite de pedidos por pessoa (titular) e por sessão (convidado), janela fixa de 60 s.
RATE_LIMIT_TABLE = os.getenv("RATE_LIMIT_TABLE", "AgroSmart_RateLimit_V5").strip()
TEL_RATE_WINDOW_SEC = 60
TEL_RATE_OWNER_PER_MIN = _env_nonneg_int("TEL_RATE_OWNER_PER_MIN", 120)
TEL_RATE_DEMO_PER_MIN = _env_nonneg_int("TEL_RATE_DEMO_PER_MIN", 60)
TEL_RATE_LIGHT_MAX_LIMIT = 10   # sem janela de tempo e limit <= 10 = leitura curta
TEL_RATE_COST_LIGHT = 1
TEL_RATE_COST_HEAVY = 5         # período, gráfico ou página grande (até 3.000/6.000 itens lidos)
MAX_TRACKED_RATE_KEYS = 2000
RATE_FALLBACK_LOG_EVERY_SEC = 300.0
_ram_rate_windows: Dict[str, Tuple[int, int]] = {}
_rate_fallback_logged_mono: Dict[str, float] = {}

# v5.31.0 (DATA-01): gráficos pelos resumos de 15 min (tabela mantida pela Lambda TelemetryRollup).
# O formato do resumo (AGG_SCHEMA, 96 intervalos, zlib+JSON) é o mesmo de AgroSmart_V5_TelemetryRollup.py;
# o teste test_get_telemetry_v531.py grava com uma função e lê com a outra para garantir que não divergem.
ROLLUP_TABLE = os.getenv("ROLLUP_TABLE", "AgroTelemetryRollup_V5").strip()
AGG_SCHEMA = 1
AGG_RES_S = 900
AGG_SLOTS_PER_DAY = 86400 // AGG_RES_S
AGG_BUCKET_PREFIX = "15m#"
AGG_SENSORS = (
    "soil_moisture", "air_temp", "air_humidity", "pressure_hpa", "light_level", "rain_pct", "uv_index",
)
AGG_PRESSURE_MIN_HPA = 300.0
AGG_PRESSURE_MAX_HPA = 1100.0
# v5.32.0 (DATA-QUAL-01): faixa física plausível, igual à TelemetryRollup 5.1.0 e ao site (sensorPlausibility.ts).
AGG_AIR_TEMP_MIN_C = -20.0
AGG_AIR_TEMP_MAX_C = 70.0
AGG_SOIL_RAW_MIN_VALID = 100
AGG_SOIL_RAW_MAX_VALID = 4080
AGG_RAW_MAX_SPAN_SEC = _env_nonneg_int("AGG_RAW_MAX_SPAN_SEC", 6 * 3600)   # até aqui: leitura bruta
MAX_AGG_WINDOW_SEC = _env_nonneg_int("MAX_AGG_WINDOW_SEC", 400 * 86400) or 400 * 86400
AGG_TAIL_SEC = 1800               # os últimos 30 a 45 min saem sempre da leitura bruta
AGG_TAIL_MAX_ITEMS = 400
AGG_DEFAULT_POINTS = 240
AGG_MAX_POINTS = 400
AGG_MAX_ROLLUP_PAGES = 8          # ~8 MB de resumos (~3 KB por dia: mais de 5 anos)
AGG_ROLLUP_LADDER = (900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800)
AGG_RAW_LADDER = (60, 120, 300, 600, 900, 1800, 3600)
AGG_TZ_MIN_MINUTES = -720
AGG_TZ_MAX_MINUTES = 840

# v5.30.0 (TEL-PROJ-01): campos que o convidado recebe = os que o site lê (telemetry.schema.ts e
# telemetryApi.ts). O teste test_get_telemetry_v530.py confere estas listas contra o código do site:
# se o site passar a ler um campo novo, o teste falha até alguém decidir se o convidado pode vê-lo.
GUEST_TOP_FIELDS = frozenset({
    "device_id", "timestamp", "telemetry_seq", "telemetry_id", "valve_state", "sensors", "sys",
    "agg",  # v5.31.0 (DATA-01): quantidade, mínima e máxima do intervalo (só dos sensores acima)
})
GUEST_SENSOR_FIELDS = frozenset({
    "air_temp", "air_humidity", "soil_moisture", "soil_raw", "soil_fault", "soil_fault_kind", "soil_mv",
    "light_level", "rain_raw", "rain_pct", "rain_detected", "uv_index", "pressure_hpa",
    "battery_v", "battery_pct",
})
GUEST_SYS_FIELDS = frozenset({
    "fw", "part", "health", "uptime_s", "heap", "rssi", "boot_id", "boot_count", "session_seq",
    "reset_reason", "ts_source", "tele_int_ms", "soil_dry", "soil_wet", "wifi_disc", "mqtt_reconn",
    "valve_state", "battery_v", "battery_pct",
    "sd_ok", "rtc_ok", "aht_ok", "soil_fault", "sd_err", "sd_err_ago", "corrupt_lines", "rain_interlocks",
    "bmp_err", "aht_hum_frozen", "aht_drift", "safe", "crash_streak", "i2c_err", "i2c_rec", "aht_frozen",
    "tel_trim", "sd_used_pct", "sd_free_mb", "hist_days", "hist_del", "pending_bytes", "tel_unconf",
    "sd_vfail", "sd_repair", "sd_lost", "q_full",
    "disp", "disp_def", "disp_left_s", "btn_min", "btn_fault", "disp_tap_ign", "disp_pause",
    "ack_outbox_used", "ack_outbox_free", "ack_outbox_pending", "ack_outbox_fault", "flood_rejects",
    "cmd_rejected", "ack_write_fail", "ack_abandoned", "ack_repaired", "nvs_free",
})

_DEFAULT_BOTO_CONFIG = BotoConfig(
    connect_timeout=3,
    read_timeout=3,
    retries={"max_attempts": 2, "mode": "standard"},
)

dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION, config=_DEFAULT_BOTO_CONFIG)
table = dynamodb.Table(TABLE_NAME)
# v5.30.0 (API-05): cliente de baixo nível para o UpdateItem condicional do limite de pedidos.
ddb_client = boto3.client("dynamodb", region_name=AWS_REGION, config=_DEFAULT_BOTO_CONFIG)

try:
    import firebase_admin
    from firebase_admin import credentials, firestore

    FIREBASE_AVAILABLE = True
except ImportError:
    firebase_admin = None
    credentials = None
    firestore = None
    FIREBASE_AVAILABLE = False
    _log(
        "WARN",
        "firebase_layer_missing",
        message="Layer Firebase ausente. Ownership não pode ser verificado.",
    )

_firestore_client: Optional[Any] = None
_firestore_retry_after_mono: float = 0.0
_cached_sa_obj: Optional[Dict[str, Any]] = None

# Cache em memória para autorização de leitura do Operador Titular: {(device_id, user_uid): (True, expires_mono)}
_ownership_cache: Dict[Tuple[str, str], Tuple[bool, float]] = {}

_token_hmac_key_cache: Optional[bytes] = None


# =====================================================================================
# SERIALIZAÇÃO DECIMAL SEGURA E RESPOSTAS HTTP / CORS
# =====================================================================================
class DecimalEncoder(json.JSONEncoder):
    """Converte objetos `Decimal` do DynamoDB para `int` ou `float` nativos do JSON."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            if obj.is_nan() or obj.is_infinite():
                return None
            return int(obj) if obj % 1 == 0 else float(obj)
        return super().default(obj)


def _get_headers(event: Dict[str, Any]) -> Dict[str, str]:
    """Normaliza os cabeçalhos HTTP do evento para chaves em letras minúsculas."""
    headers = (event or {}).get("headers", {}) if isinstance(event, dict) else {}
    if not isinstance(headers, dict):
        return {}
    return {
        k.lower(): v
        for k, v in headers.items()
        if isinstance(k, str) and isinstance(v, str)
    }


def _resolve_cors_origin(event: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Resolve a origem permitida para CORS, omitindo o cabeçalho para origens não autorizadas (F3.4)."""
    # CORS-01 (v5.28.0): o curinga "*" nunca é devolvido, mesmo se a configuração mudar em tempo de execução.
    allowed = [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",") if o.strip() and o.strip() != "*"]
    if not allowed:
        return None
    if not event:
        return allowed[0]
    req_origin = _get_headers(event).get("origin", "").strip()
    if not req_origin:
        return allowed[0]
    if req_origin in allowed:
        return req_origin
    return None


def build_response(
    status_code: int,
    body: Dict[str, Any],
    event: Optional[Dict[str, Any]] = None,
    extra_headers: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Constrói resposta HTTP padronizada mantendo compatibilidade total com Web."""
    if status_code >= 400 and isinstance(body, dict):
        if "error" in body and "message" not in body:
            body["message"] = body["error"]
        elif "message" in body and "error" not in body:
            body["error"] = body["message"]

    cors_origin = _resolve_cors_origin(event)
    headers_out: Dict[str, str] = {
        "Content-Type": "application/json",
        "Access-Control-Allow-Methods": "GET, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Authorization",
        "Vary": "Origin",
    }
    if cors_origin:
        headers_out["Access-Control-Allow-Origin"] = cors_origin
    if extra_headers:
        headers_out.update(extra_headers)

    return {
        "statusCode": status_code,
        "headers": headers_out,
        "body": json.dumps(body, cls=DecimalEncoder, ensure_ascii=False),
    }


def _get_http_method(event: Dict[str, Any]) -> str:
    """Extrai o método HTTP do evento do API Gateway (suporta v1 e v2)."""
    if isinstance(event, dict) and "httpMethod" in event:
        return (event.get("httpMethod") or "").upper()
    rc = event.get("requestContext", {}) if isinstance(event, dict) else {}
    http = (rc.get("http", {}) if isinstance(rc, dict) else {}) or {}
    return (http.get("method") or "").upper()


def _extract_auth_context(event: Dict[str, Any]) -> Dict[str, str]:
    """
    Extrai `user_uid`, `auth_mode`, `demo_sid`, `demo_device_id` e `is_demo` do
    contexto do Custom Authorizer.
    """
    out: Dict[str, str] = {
        "user_uid": "",
        "auth_mode": "firebase_jwt",
        "demo_sid": "",
        "demo_device_id": "",
        "is_demo": "false",
    }
    if not isinstance(event, dict):
        return out

    rc = event.get("requestContext", {}) or {}
    auth = rc.get("authorizer", {}) or {}
    if not isinstance(auth, dict):
        return out

    out["auth_mode"] = str(auth.get("auth_mode") or "firebase_jwt").strip()
    out["demo_sid"] = str(auth.get("demo_sid") or "").strip()
    out["demo_device_id"] = str(auth.get("demo_device_id") or "").strip()
    out["is_demo"] = "true" if str(auth.get("is_demo") or "").strip().lower() == "true" else "false"

    uid = auth.get("uid") or auth.get("user_id") or auth.get("sub") or auth.get("principalId")
    jwt = auth.get("jwt")
    if not uid and isinstance(jwt, dict):
        claims = jwt.get("claims", {}) or {}
        if isinstance(claims, dict):
            uid = claims.get("user_id") or claims.get("sub")

    if isinstance(uid, str) and uid.strip() and uid.strip() not in ("user", "demo-pass-claim"):
        clean_uid = uid.strip()
        out["user_uid"] = clean_uid
        _current_user_id.set(clean_uid)

    return out


# =====================================================================================
# FIRESTORE CLIENT, CHAVE HMAC SEGURA E VERIFICAÇÃO DE OWNERSHIP / DEMO VIEWER
# =====================================================================================
def _get_secret_arn() -> str:
    """Retorna o caminho SSM/ARN da Service Account do Firebase configurado no ambiente."""
    return (
        os.getenv("FIREBASE_SA_SECRET_ARN", "").strip()
        or os.getenv("GCP_SECRET_ARN", "").strip()
    )


def _load_service_account_json() -> Optional[Dict[str, Any]]:
    """Carrega e faz cache em memória do JSON da Service Account a partir do SSM."""
    global _cached_sa_obj
    if _cached_sa_obj is not None:
        return _cached_sa_obj

    secret_arn = _get_secret_arn()
    if not secret_arn:
        sa_raw = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
        if sa_raw:
            try:
                _cached_sa_obj = json.loads(sa_raw)
                return _cached_sa_obj
            except Exception as e:
                _log("ERROR", "firebase_sa_env_json_invalid", error=str(e))
        return None

    try:
        resp = _agro_fetch_secret_or_ssm(secret_arn, AWS_REGION, _DEFAULT_BOTO_CONFIG)
        if resp.get("SecretString"):
            _cached_sa_obj = json.loads(resp["SecretString"])
            return _cached_sa_obj
        if resp.get("SecretBinary"):
            decoded = base64.b64decode(resp["SecretBinary"]).decode("utf-8", errors="replace")
            _cached_sa_obj = json.loads(decoded)
            return _cached_sa_obj
    except Exception as e:
        _log("ERROR", "secret_fetch_failed", error=str(e))
        return None
    return None


def _get_token_hmac_key() -> bytes:
    """
    Obtém a chave criptográfica dedicada de 32 bytes para assinatura HMAC-SHA256 dos
    cursores de paginação (`next_token`) em modo fail-closed (F3.3).
    Suporta valor direto em `TOKEN_SECRET` ou caminho SSM iniciando por `/`.
    """
    global _token_hmac_key_cache
    if _token_hmac_key_cache is not None:
        return _token_hmac_key_cache

    env_secret = os.getenv("TOKEN_SECRET", "").strip()
    if env_secret.startswith("/"):
        resp = _agro_fetch_secret_or_ssm(env_secret, AWS_REGION, _DEFAULT_BOTO_CONFIG)
        secret_val = str(resp.get("SecretString") or "").strip()
        if len(secret_val) >= 16:
            _token_hmac_key_cache = hashlib.sha256(secret_val.encode("utf-8")).digest()
            return _token_hmac_key_cache
        raise RuntimeError("Parâmetro SSM de TOKEN_SECRET ausente ou curto demais.")

    if len(env_secret) >= 16:
        _token_hmac_key_cache = hashlib.sha256(env_secret.encode("utf-8")).digest()
        return _token_hmac_key_cache

    raise RuntimeError(
        "TOKEN_SECRET não configurado (mínimo 16 caracteres) para assinatura HMAC dos cursores."
    )


def _get_firestore() -> Optional[Any]:
    """
    Inicializa e retorna a instância Singleton do cliente Firestore, aplicando um
    cooldown temporizado de 15s em caso de falha transitória.
    """
    global _firestore_client, _firestore_retry_after_mono

    if not FIREBASE_AVAILABLE:
        return None
    if _firestore_client is not None:
        return _firestore_client

    now_mono = time.monotonic()
    if now_mono < _firestore_retry_after_mono:
        return None

    if getattr(firebase_admin, "_apps", None) and firebase_admin._apps:
        _firestore_client = firestore.client()
        return _firestore_client

    secret_arn = _get_secret_arn()
    sa_obj = _load_service_account_json()

    if secret_arn and not sa_obj:
        _firestore_retry_after_mono = now_mono + FIRESTORE_INIT_RETRY_COOLDOWN_SEC
        return None

    try:
        if sa_obj:
            cred = credentials.Certificate(sa_obj)
            firebase_admin.initialize_app(cred)
        else:
            firebase_admin.initialize_app()

        _firestore_client = firestore.client()
        _firestore_retry_after_mono = 0.0
        return _firestore_client

    except Exception as e:
        _log("ERROR", "firebase_init_failed", error=str(e))
        _firestore_retry_after_mono = now_mono + FIRESTORE_INIT_RETRY_COOLDOWN_SEC
        return None


class _OwnershipCheckUnavailable(Exception):
    """v5.33.0 (ERR-CLASS-01): não deu para conferir a posse (Firestore fora, prazo, erro de leitura).
    É diferente de "não tem permissão": quem chama responde 503 + Retry-After, não 403."""


def _dependency_unavailable_response(event: Dict[str, Any]) -> Dict[str, Any]:
    return build_response(
        503,
        {
            "message": "Serviço temporariamente indisponível. Tente de novo em instantes.",
            "reason": "dependency_unavailable",
            "retry_after_sec": DEPENDENCY_RETRY_AFTER_SEC,
        },
        event,
        extra_headers={
            "Retry-After": str(DEPENDENCY_RETRY_AFTER_SEC),
            "Access-Control-Expose-Headers": "Retry-After",
        },
    )


def _is_dynamo_transient(exc: BaseException) -> bool:
    """v5.33.0 (ERR-CLASS-01): o DynamoDB limitou ou não respondeu agora (o site pode tentar de novo)."""
    code = ""
    resposta = getattr(exc, "response", None)
    if isinstance(resposta, dict) and isinstance(resposta.get("Error"), dict):
        code = str(resposta["Error"].get("Code") or "")
    if code in (
        "ProvisionedThroughputExceededException", "ThrottlingException", "RequestLimitExceeded",
        "InternalServerError", "ServiceUnavailable", "LimitExceededException",
    ):
        return True
    return type(exc).__name__ in (
        "EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError", "ConnectionClosedError",
    )


def _assert_device_ownership(
    device_id: str,
    user_uid: str,
    caller_demo_sid: str = "",
    caller_demo_device_id: str = "",
    caller_is_demo_jwt: bool = False,
) -> bool:
    """
    Valida no Firestore se o usuário autenticado possui permissão de leitura da estação:
      - Operador Titular: `devices/{device_id}.owner_uid == user_uid` (cache 30s);
      - Sessão Demo: `devices/{device_id}/private/demo_auth` com `pass_claimed == True`,
        `now_epoch < expires_epoch` e `session_id == caller_demo_sid` (sem cache por padrão).
    v5.33.0 (ERR-CLASS-01): devolve False só quando a resposta do Firestore diz que NÃO pode. Se a
    leitura falhar, levanta `_OwnershipCheckUnavailable` (quem chama responde 503).
    """
    if not user_uid:
        return False

    db = _get_firestore()
    if db is None:
        raise _OwnershipCheckUnavailable("firestore_client_unavailable")

    now_mono = time.monotonic()

    # Caminho 1: Sessão Demo Zero-Credential (F1.1 + F1.5 — revogação imediata)
    if caller_is_demo_jwt:
        if not caller_demo_device_id or caller_demo_device_id != device_id or not caller_demo_sid:
            return False
        try:
            auth_doc = (
                db.collection("devices")
                .document(device_id)
                .collection("private")
                .document("demo_auth")
                .get()
            )
            if not auth_doc.exists:
                return False

            auth_data = auth_doc.to_dict() or {}
            now_epoch = int(time.time())
            try:
                demo_exp = int(auth_data.get("expires_epoch") or 0)
            except Exception:
                demo_exp = 0

            if demo_exp <= 0 or now_epoch >= demo_exp:
                _log(
                    "WARN",
                    "demo_viewer_pass_expired_or_revoked",
                    user_id=user_uid,
                    device_id=device_id,
                    demo_expires_epoch=demo_exp,
                )
                return False

            expected_sid = str(auth_data.get("session_id") or "").strip()
            is_claimed = bool(auth_data.get("pass_claimed") is True)
            if (
                not is_claimed
                or not expected_sid
                or not hmac.compare_digest(expected_sid, caller_demo_sid)
            ):
                _log(
                    "WARN",
                    "demo_viewer_session_id_mismatch",
                    user_id=user_uid,
                    device_id=device_id,
                    has_caller_sid=bool(caller_demo_sid),
                )
                return False

            _log(
                "INFO",
                "demo_viewer_telemetry_authorized",
                user_id=user_uid,
                device_id=device_id,
            )
            return True
        except Exception as e:
            _log("ERROR", "demo_ownership_check_error", error_type=type(e).__name__, error=str(e))
            raise _OwnershipCheckUnavailable("demo_auth_read_failed") from None

    # Caminho 2: Operador Titular (com cache positivo curto)
    cache_key = (device_id, user_uid)
    cached_entry = _ownership_cache.get(cache_key)
    if cached_entry is not None:
        is_allowed_cached, expires_at = cached_entry
        if now_mono < expires_at and is_allowed_cached:
            return True

    try:
        doc_snap = db.collection("devices").document(device_id).get()
        if not doc_snap.exists:
            _ownership_cache.pop(cache_key, None)
            return False

        data = doc_snap.to_dict() or {}
        owner = data.get("owner_uid") or data.get("ownerUid")
        is_owner = isinstance(owner, str) and owner == user_uid

        if is_owner:
            _ownership_cache[cache_key] = (True, now_mono + float(OWNERSHIP_CACHE_TTL_SEC))
        else:
            _ownership_cache.pop(cache_key, None)

        return is_owner

    except Exception as e:
        _log("ERROR", "ownership_check_error", error_type=type(e).__name__, error=str(e))
        raise _OwnershipCheckUnavailable("device_read_failed") from None


# =====================================================================================
# ASSINATURA E VERIFICAÇÃO ESTRITA HMAC-SHA256 DO TOKEN DE PAGINAÇÃO
# =====================================================================================
def _parse_int(value: Any, default: int) -> int:
    """Converte um parâmetro de entrada em inteiro rejeitando booleanos, NaN e decimais."""
    if value is None:
        return default
    if isinstance(value, bool):
        raise ValueError("invalid int (bool)")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError("decimal or non-finite not allowed")
        return int(value)
    if isinstance(value, str) and value.strip():
        f_val = float(value.strip())
        if not math.isfinite(f_val) or not f_val.is_integer():
            raise ValueError("decimal or non-finite not allowed")
        return int(f_val)
    return default


def _encode_next_token(
    last_evaluated_key: Dict[str, Any],
    device_id: str,
    user_uid: Optional[str] = None,
    start_ts: Optional[int] = None,
    end_ts: Optional[int] = None,
) -> str:
    """
    Empacota `LastEvaluatedKey` assinado com HMAC-SHA256 em Base64 URL-safe,
    vinculando o cursor ao dispositivo, ao usuário e à janela temporal da consulta.
    """
    hmac_key = _get_token_hmac_key()
    payload_obj = {
        "lek": last_evaluated_key,
        "d": device_id,
        "u": user_uid or "",
        "st": start_ts,
        "et": end_ts,
        "t": int(time.time()),
    }
    raw_bytes = json.dumps(
        payload_obj, cls=DecimalEncoder, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    sig = hmac.new(hmac_key, raw_bytes, hashlib.sha256).hexdigest()

    envelope = {
        "p": json.loads(raw_bytes.decode("utf-8")),
        "s": sig,
    }
    envelope_bytes = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(envelope_bytes).decode("utf-8")


def _decode_next_token(
    token: str,
    expected_device_id: str,
    expected_user_uid: Optional[str] = None,
    expected_start_ts: Optional[int] = None,
    expected_end_ts: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Decodifica e exige obrigatoriamente a assinatura HMAC-SHA256 válida, o prazo de
    expiração (`TOKEN_TTL_SEC`) e a vinculação estrita ao `expected_device_id`,
    ao `expected_user_uid` e à janela temporal `(expected_start_ts, expected_end_ts)`.
    """
    if not token or len(token) > 2048:
        raise ValueError("Token inválido")

    hmac_key = _get_token_hmac_key()

    padded = token + "=" * (-len(token) % 4)
    decoded_str = base64.urlsafe_b64decode(padded.encode("utf-8")).decode(
        "utf-8", errors="strict"
    )
    decoded_obj = json.loads(decoded_str, parse_float=Decimal)

    if not isinstance(decoded_obj, dict) or "p" not in decoded_obj or "s" not in decoded_obj:
        raise ValueError("Formato de token inválido ou não assinado")

    payload_obj = decoded_obj["p"]
    sig_received = str(decoded_obj["s"])

    if not isinstance(payload_obj, dict):
        raise ValueError("Payload do token inválido")

    raw_bytes = json.dumps(
        payload_obj, cls=DecimalEncoder, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    expected_sig = hmac.new(hmac_key, raw_bytes, hashlib.sha256).hexdigest()

    if not hmac.compare_digest(sig_received, expected_sig):
        raise ValueError("Assinatura do token inválida")

    now_ts = int(time.time())
    issued_at = int(payload_obj.get("t") or 0)
    if issued_at <= 0 or (now_ts - issued_at) > TOKEN_TTL_SEC or issued_at > (now_ts + 60):
        raise ValueError("Token de paginação expirado ou com data inválida")

    if payload_obj.get("d") != expected_device_id:
        raise ValueError("Token não pertence a este dispositivo")

    token_uid = payload_obj.get("u")
    if token_uid and expected_user_uid and token_uid != expected_user_uid:
        raise ValueError("Token não pertence ao usuário autenticado")

    if "st" in payload_obj or "et" in payload_obj:
        tok_st = int(payload_obj["st"]) if payload_obj.get("st") is not None else None
        tok_et = int(payload_obj["et"]) if payload_obj.get("et") is not None else None
        if tok_st != expected_start_ts or tok_et != expected_end_ts:
            raise ValueError("Token não corresponde à janela temporal solicitada")

    lek = payload_obj.get("lek")
    if not isinstance(lek, dict) or lek.get("device_id") != expected_device_id:
        raise ValueError("Chave de paginação inválida")

    lek_ts = lek.get("timestamp")
    if lek_ts is None or isinstance(lek_ts, bool):
        raise ValueError("Timestamp da chave de paginação inválido")
    lek_ts_int = int(lek_ts)
    if expected_start_ts is not None and expected_end_ts is not None:
        if not (expected_start_ts <= lek_ts_int <= expected_end_ts):
            raise ValueError("Cursor fora dos limites da janela temporal")

    return lek


# =====================================================================================
# PAGINAÇÃO INTERNA COM GUARDA DE TIMEOUT E DOWNSAMPLING PARA GRÁFICOS
# =====================================================================================
def _downsample_items_uniform(
    items: List[Dict[str, Any]], target_count: int
) -> List[Dict[str, Any]]:
    """Reduz uniformemente uma lista de registos preservando extremos."""
    n = len(items)
    if target_count <= 0 or n <= target_count:
        return items

    if target_count == 1:
        return [items[0]]

    step = (n - 1) / float(target_count - 1)
    selected_indices: List[int] = []
    last_idx = -1

    for i in range(target_count):
        idx = int(round(i * step))
        if idx >= n:
            idx = n - 1
        if idx != last_idx:
            selected_indices.append(idx)
            last_idx = idx

    if selected_indices[-1] != (n - 1):
        selected_indices[-1] = n - 1

    return [items[i] for i in selected_indices]


def _has_enough_lambda_time(context: Any) -> bool:
    """Verifica se restam pelo menos `SAFE_REMAINING_TIME_MS` antes do Timeout da Lambda."""
    if context is None or not hasattr(context, "get_remaining_time_in_millis"):
        return True
    try:
        remaining_ms = int(context.get_remaining_time_in_millis())
        return remaining_ms > SAFE_REMAINING_TIME_MS
    except Exception:
        return True


# =====================================================================================
# v5.30.0 (API-05): LIMITE DE PEDIDOS POR PESSOA / SESSÃO DE CONVIDADO
# =====================================================================================
def _hash_rate_subject(raw: str) -> str:
    """Identificador curto e estável para a chave do limite (nunca grava o UID ou a sessão por inteiro)."""
    return hashlib.sha256(str(raw).encode("utf-8")).hexdigest()[:16]


def _rate_window(now_epoch: int) -> Tuple[int, int]:
    """Janela fixa de 60 s: (número da janela, segundos até a próxima, no mínimo 1)."""
    window = int(now_epoch) // TEL_RATE_WINDOW_SEC
    retry_after = max(1, (window + 1) * TEL_RATE_WINDOW_SEC - int(now_epoch))
    return window, retry_after


def _request_cost(has_time_window: bool, limit: int) -> int:
    """Leitura curta (sem período, limit <= 10) custa 1; período, gráfico ou página grande custa 5."""
    if not has_time_window and int(limit) <= TEL_RATE_LIGHT_MAX_LIMIT:
        return TEL_RATE_COST_LIGHT
    return TEL_RATE_COST_HEAVY


def _log_rate_fallback(reason: str, **fields: Any) -> None:
    """WARN do plano B no máximo 1 vez a cada 5 min por motivo (não inunda o log nem o alarme de WARN)."""
    now_m = time.monotonic()
    last = _rate_fallback_logged_mono.get(reason)
    if last is not None and (now_m - last) < RATE_FALLBACK_LOG_EVERY_SEC:
        return
    _rate_fallback_logged_mono[reason] = now_m
    _log("WARN", "tel_rate_limit_fallback_ram", reason=reason, **fields)


def _consume_ram_rate_window(rl_key: str, window: int, max_count: int, cost: int) -> bool:
    """Plano B em RAM (por container) quando o DynamoDB falha ou não está configurado."""
    if len(_ram_rate_windows) >= MAX_TRACKED_RATE_KEYS:
        for k in [k for k, v in _ram_rate_windows.items() if v[0] < window]:
            _ram_rate_windows.pop(k, None)
        while len(_ram_rate_windows) >= MAX_TRACKED_RATE_KEYS:
            _ram_rate_windows.pop(next(iter(_ram_rate_windows)), None)
    w, n = _ram_rate_windows.get(rl_key, (window, 0))
    if w != window:
        n = 0
    if n + cost > max_count:
        _ram_rate_windows[rl_key] = (window, n)
        return False
    _ram_rate_windows[rl_key] = (window, n + cost)
    return True


def _consume_rate_window(prefix: str, subject: str, max_count: int, cost: int, now_epoch: int) -> Tuple[bool, int]:
    """
    Consome `cost` unidades da janela de 60 s de `prefix:subject` (mesmo desenho da SendCommand 5.40.0):
      - `UpdateItem` com `ConditionExpression` (atômico sob concorrência) e TTL `expires_at`;
      - `ConditionalCheckFailedException` -> (False, segundos até a próxima janela);
      - outro erro (ou tabela não configurada) -> plano B em RAM, WARN espaçado.
    `max_count <= 0` desliga (sempre permite, sem tocar no DynamoDB).
    """
    window, retry_after = _rate_window(now_epoch)
    if max_count <= 0:
        return True, retry_after
    cost = max(1, int(cost))
    if cost > max_count:
        return False, retry_after
    rl_key = f"{prefix}:{subject}:{window}"
    if not RATE_LIMIT_TABLE:
        _log_rate_fallback("rate_limit_table_unconfigured", kind=prefix)
        return _consume_ram_rate_window(rl_key, window, max_count, cost), retry_after
    try:
        ddb_client.update_item(
            TableName=RATE_LIMIT_TABLE,
            Key={"rl_key": {"S": rl_key}},
            UpdateExpression=(
                "ADD attempt_count :cost "
                "SET expires_at = if_not_exists(expires_at, :exp), last_attempt_epoch = :now"
            ),
            ConditionExpression="attribute_not_exists(attempt_count) OR attempt_count <= :room",
            ExpressionAttributeValues={
                ":cost": {"N": str(cost)},
                ":room": {"N": str(int(max_count) - cost)},
                ":exp": {"N": str((window + 2) * TEL_RATE_WINDOW_SEC)},
                ":now": {"N": str(int(now_epoch))},
            },
        )
        return True, retry_after
    except ClientError as exc:
        err_code = exc.response.get("Error", {}).get("Code", "") if hasattr(exc, "response") else ""
        if err_code == "ConditionalCheckFailedException":
            return False, retry_after
        _log_rate_fallback("dynamodb_client_error", error_code=err_code or "unknown", kind=prefix)
        return _consume_ram_rate_window(rl_key, window, max_count, cost), retry_after
    except Exception as exc:
        _log_rate_fallback("dynamodb_unexpected_error", error_type=type(exc).__name__, kind=prefix)
        return _consume_ram_rate_window(rl_key, window, max_count, cost), retry_after


def _check_rate_limit(
    user_uid: str, is_demo: bool, demo_sid: str, has_time_window: bool, limit: int,
    now_epoch: Optional[int] = None,
) -> Optional[int]:
    """Aplica o API-05. Devolve None se pode seguir, ou os segundos do `Retry-After` para o HTTP 429."""
    if not user_uid:
        return None
    now_epoch = int(time.time()) if now_epoch is None else int(now_epoch)
    if is_demo:
        prefix, subject, max_count = "tel_demo", _hash_rate_subject(demo_sid or user_uid), TEL_RATE_DEMO_PER_MIN
    else:
        prefix, subject, max_count = "tel_user", _hash_rate_subject(user_uid), TEL_RATE_OWNER_PER_MIN
    cost = _request_cost(has_time_window, limit)
    ok, retry_after = _consume_rate_window(prefix, subject, max_count, cost, now_epoch)
    if ok:
        return None
    _log("WARN", "telemetry_rate_limited", is_demo=is_demo, cost=cost, max_per_min=max_count,
         retry_after_sec=retry_after)
    return retry_after


# =====================================================================================
# v5.30.0 (TEL-PROJ-01): O CONVIDADO RECEBE SÓ OS CAMPOS QUE O SITE LÊ
# =====================================================================================
def _project_item_for_guest(item: Any) -> Dict[str, Any]:
    """Cópia da linha só com os campos permitidos (raiz, `sensors` e `sys`). Campo desconhecido não sai."""
    if not isinstance(item, dict):
        return {}
    out: Dict[str, Any] = {}
    for key in GUEST_TOP_FIELDS:
        if key not in item:
            continue
        if key == "sensors":
            val = item[key]
            if isinstance(val, dict):
                out[key] = {k: v for k, v in val.items() if k in GUEST_SENSOR_FIELDS}
        elif key == "sys":
            val = item[key]
            if isinstance(val, dict):
                out[key] = {k: v for k, v in val.items() if k in GUEST_SYS_FIELDS}
        else:
            out[key] = item[key]
    return out


def _query_dynamodb_window(
    key_condition: Any,
    target_items_limit: int,
    exclusive_start_key: Optional[Dict[str, Any]] = None,
    allow_multi_page: bool = False,
    lightweight_chart_projection: bool = False,
    context: Any = None,
    chart_flags_projection: bool = False,
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]], int, bool]:
    """Executa a consulta na tabela do DynamoDB com projeção leve opcional e guarda de tempo."""
    collected: List[Dict[str, Any]] = []
    current_lek: Optional[Dict[str, Any]] = exclusive_start_key
    pages_fetched = 0
    truncated_by_1mb = False
    t_start = time.perf_counter()

    while True:
        remaining = target_items_limit - len(collected)
        if remaining <= 0:
            break

        query_params: Dict[str, Any] = {
            "KeyConditionExpression": key_condition,
            "ScanIndexForward": False,
            "Limit": remaining,
        }
        if current_lek:
            query_params["ExclusiveStartKey"] = current_lek

        if chart_flags_projection:
            # v5.31.0 (DATA-01): sensores + as 2 marcas de falha que decidem se a leitura vale no gráfico.
            query_params["ProjectionExpression"] = "device_id, #ts, #sensors, #sy.aht_ok, #sy.soil_fault"
            query_params["ExpressionAttributeNames"] = {
                "#ts": "timestamp",
                "#sensors": "sensors",
                "#sy": "sys",
            }
        elif lightweight_chart_projection:
            query_params["ProjectionExpression"] = "device_id, #ts, #sensors"
            query_params["ExpressionAttributeNames"] = {
                "#ts": "timestamp",
                "#sensors": "sensors",
            }

        response = table.query(**query_params)
        pages_fetched += 1

        batch = response.get("Items", []) or []
        collected.extend(batch)
        current_lek = response.get("LastEvaluatedKey")

        if pages_fetched == 1 and current_lek is not None and len(batch) < remaining:
            truncated_by_1mb = True

        if not allow_multi_page or not current_lek:
            break

        elapsed_s = time.perf_counter() - t_start
        if (
            pages_fetched >= MAX_INTERNAL_DYNAMO_PAGES
            or elapsed_s >= MAX_QUERY_TIME_SEC
            or not _has_enough_lambda_time(context)
        ):
            break

    return collected, current_lek, pages_fetched, truncated_by_1mb


# =====================================================================================
# v5.31.0 (DATA-01): PONTOS RESUMIDOS PARA OS GRÁFICOS (`agg=auto`)
# =====================================================================================
def _agg_num(val: Any) -> Optional[float]:
    """Número finito ou None (Decimal do DynamoDB, int, float ou texto; booleano não é número)."""
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError, ArithmeticError):
        return None
    return f if math.isfinite(f) else None


def _agg_flag(val: Any, default: bool) -> bool:
    """Booleano tolerante, como o `parseBoolWithDefault` do site."""
    if isinstance(val, bool):
        return val
    if val is None:
        return default
    if isinstance(val, (int, float, Decimal)):
        return val != 0
    txt = str(val).strip().lower()
    if txt in ("true", "1", "yes", "on"):
        return True
    if txt in ("false", "0", "no", "off"):
        return False
    return default


def _agg_clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


# >>> QUARENTENA DE DADOS (DATA-QUAL-02, 21/12/2026) — bloco IDÊNTICO na TelemetryRollup e na GetTelemetry
# (o teste backend/tests/test_quarentena_dados.py compara os dois). Períodos em que a leitura NÃO era o clima do
# jardim (sensor do ar com defeito, teste com ar quente, geladeira). Escolha do titular: quarentena, não apagar: a
# leitura bruta fica guardada; os sensores marcados saem dos resumos e dos pontos resumidos (gráficos, médias,
# mínimas e máximas). Mudar = PR (o titular aprova cada período no diff) + deploy das duas funções + BACKFILL do
# infra 6. Início e fim em UTC com "Z" (o fim não entra). Grupos: ar (temperatura + umidade do AHT), temp_ar,
# umidade_ar, pressao, solo, chuva, luz, uv ou tudo. Configuração errada derruba a importação de propósito (o deploy
# testa e volta sozinho).
QUARENTENA_GRUPOS = {
    "ar": ("air_temp", "air_humidity"),
    "temp_ar": ("air_temp",),
    "umidade_ar": ("air_humidity",),
    "pressao": ("pressure_hpa",),
    "solo": ("soil_moisture",),
    "chuva": ("rain_pct",),
    "luz": ("light_level",),
    "uv": ("uv_index",),
}
QUARENTENA_GRUPOS["tudo"] = tuple(c for g in ("ar", "pressao", "solo", "chuva", "luz", "uv") for c in QUARENTENA_GRUPOS[g])

# (inicio UTC, fim UTC exclusivo, grupos, motivo). Períodos do raio-X dos resumos de 21/12/2026 18:30:06Z
# (tools/aws/raio_x_resumos.py, relatório sha256 f5182be6…dd93c, 113 dias de 06/03 a 21/12) e, os dois marcados
# "24/12", do raio-X v2 de 24/12/2026 04:41:42Z (relatório sha256 f9bc7a86…3149bc, 116 dias; TB-62).
QUARENTENA_TEXTO: Tuple[Tuple[str, str, Tuple[str, ...], str], ...] = (
    ("2026-03-06T00:00:00Z", "2026-12-09T00:00:00Z", ("umidade_ar",),
     "sensor de ar antigo com defeito: umidade presa perto de 100 % (48 dias com mais da metade do dia >= 98 %; "
     "100 % o dia inteiro em 07-11/11); trocado pelo AHT20+BMP280 em 08/12 (pressão aparece nesse dia)"),
    ("2026-07-03T00:00:00Z", "2026-07-04T00:00:00Z", ("ar",),
     "teste na geladeira: mínima 3,9 °C e média do dia 9,3 °C (abaixo de 5 °C das 08:30 às 11:45Z)"),
    ("2026-11-05T08:15:00Z", "2026-11-05T09:15:00Z", ("ar",),
     "24/12: teste do titular (geladeira ou soprador; Porto Alegre não chega a esse frio): −16,4 °C às 08:15Z, ainda "
     "10,7 e 11,1 °C nos 30 min seguintes, mais 15 min para o sensor voltar; o −29,6 °C do mesmo intervalo a faixa "
     "física já tirava"),
    ("2026-11-05T15:30:00Z", "2026-11-05T16:45:00Z", ("ar",),
     "teste com ar quente: máxima 52,6 °C das 15:30 às 16:15Z, mais 30 min para o sensor esfriar"),
    ("2026-11-24T03:45:00Z", "2026-11-24T04:00:00Z", ("ar",),
     "leitura corrompida (149,8 °C e 1 %) sem CRC do AHT (FW-AHT-ZERO-01): o intervalo inteiro sai"),
    ("2026-12-09T18:15:00Z", "2026-12-09T20:15:00Z", ("ar",),
     "24/12: teste do titular com o sensor novo (soprador térmico): 39,0 a 42,3 °C das 18:30 às 19:30Z, leituras "
     "0,0 °C/0 % às 18:15-18:45Z (FW-AHT-ZERO-01) e mais 30 min para o sensor esfriar"),
)


def _quarentena_epoch(txt: str) -> int:
    if not isinstance(txt, str) or not txt.endswith("Z"):
        raise ValueError(f"data sem 'Z' (UTC): {txt!r}")
    return int(datetime.datetime.fromisoformat(txt[:-1] + "+00:00").timestamp())


def quarentena_compilar(janelas: Iterable[Tuple[str, str, Tuple[str, ...], str]]) -> Tuple[Tuple[int, int, FrozenSet[str]], ...]:
    out = []
    for ini, fim, grupos, motivo in janelas:
        a, b = _quarentena_epoch(ini), _quarentena_epoch(fim)
        if b <= a:
            raise ValueError(f"janela com fim antes do início: {ini} .. {fim}")
        if not grupos or any(g not in QUARENTENA_GRUPOS for g in grupos):
            raise ValueError(f"grupo desconhecido em {ini} .. {fim}: {grupos}")
        if not isinstance(motivo, str) or len(motivo.strip()) < 5:
            raise ValueError(f"janela sem motivo: {ini} .. {fim}")
        out.append((a, b, frozenset(c for g in grupos for c in QUARENTENA_GRUPOS[g])))
    return tuple(sorted(out))


QUARENTENA_JANELAS = quarentena_compilar(QUARENTENA_TEXTO)


def campos_em_quarentena(ts) -> FrozenSet[str]:
    """Campos de `sensors` que não valem para uma leitura com este horário (epoch em segundos)."""
    if not QUARENTENA_JANELAS or ts is None:
        return frozenset()
    try:
        t = int(ts)
    except (TypeError, ValueError):
        return frozenset()
    fora = set()
    for a, b, campos in QUARENTENA_JANELAS:
        if a <= t < b:
            fora |= campos
    return frozenset(fora)
# <<< QUARENTENA DE DADOS


def _agg_values(item: Dict[str, Any]) -> Dict[str, float]:
    """
    Valores VÁLIDOS de uma leitura bruta para o gráfico. Mesmas regras do site (telemetry.schema.ts) e da
    Lambda TelemetryRollup (`extract_values`): solo fora em `soil_fault` ou com o ADC no teto/chão, ar fora
    sem `aht_ok` ou com leitura impossível (v5.32.0, DATA-QUAL-01), pressão só entre 300 e 1100 hPa, chuva
    pelo `rain_pct` (ou calculada do `rain_raw`).
    """
    sensors = item.get("sensors") if isinstance(item.get("sensors"), dict) else {}
    sys_blk = item.get("sys") if isinstance(item.get("sys"), dict) else {}
    out: Dict[str, float] = {}

    soil_fault = _agg_flag(sensors.get("soil_fault"), False) or _agg_flag(sys_blk.get("soil_fault"), False)
    soil = _agg_num(sensors.get("soil_moisture"))
    soil_raw = _agg_num(sensors.get("soil_raw"))
    soil_raw_ok = soil_raw is None or AGG_SOIL_RAW_MIN_VALID <= soil_raw <= AGG_SOIL_RAW_MAX_VALID
    if soil is not None and not soil_fault and soil_raw_ok:
        out["soil_moisture"] = _agg_clamp(soil, 0.0, 100.0)

    if _agg_flag(sys_blk.get("aht_ok"), True):
        # Temperatura e umidade vêm da mesma leitura do AHT20: uma impossível estraga as duas.
        temp = _agg_num(sensors.get("air_temp"))
        hum = _agg_num(sensors.get("air_humidity"))
        if (temp is not None and hum is not None
                and AGG_AIR_TEMP_MIN_C <= temp <= AGG_AIR_TEMP_MAX_C and 0.0 < hum <= 100.0):
            out["air_temp"] = temp
            out["air_humidity"] = hum

    pres = _agg_num(sensors.get("pressure_hpa"))
    if pres is not None and AGG_PRESSURE_MIN_HPA <= pres <= AGG_PRESSURE_MAX_HPA:
        out["pressure_hpa"] = pres

    light = _agg_num(sensors.get("light_level"))
    if light is not None:
        out["light_level"] = _agg_clamp(light, 0.0, 100.0)

    rain = _agg_num(sensors.get("rain_pct"))
    if rain is not None:
        out["rain_pct"] = _agg_clamp(float(round(rain)), 0.0, 100.0)
    else:
        rain_raw = _agg_num(sensors.get("rain_raw"))
        if rain_raw is not None:
            out["rain_pct"] = _agg_clamp(float(math.trunc(((4095 - rain_raw) * 100) / (4095 - 1500))), 0.0, 100.0)

    uv = _agg_num(sensors.get("uv_index"))
    if uv is not None:
        out["uv_index"] = max(0.0, uv)

    # v5.32.0 (DATA-QUAL-02): mesmo período em quarentena da TelemetryRollup.
    for campo in campos_em_quarentena(_agg_num(item.get("timestamp"))):
        out.pop(campo, None)
    return out


def _agg_choose_bucket(span_s: int, max_points: int, ladder: Tuple[int, ...]) -> int:
    """Menor intervalo da escada que faz o período caber em `max_points` pontos."""
    span = max(1, int(span_s))
    for bucket in ladder:
        if math.ceil(span / bucket) <= max_points:
            return bucket
    return ladder[-1]


def _agg_bucket_start(ts: int, bucket_s: int, tz_s: int) -> int:
    """Início do intervalo que contém `ts`, alinhado ao relógio local da estação (`tz_s`)."""
    return ((int(ts) + tz_s) // bucket_s) * bucket_s - tz_s


def _agg_merge(acc: Dict[int, Dict[str, Any]], key: int, n_total: int,
               per_sensor: Dict[str, Tuple[float, float, float, float]]) -> None:
    """Soma num intervalo: `per_sensor[nome] = (n, soma, mín, máx)`."""
    b = acc.get(key)
    if b is None:
        b = acc[key] = {"n": 0, "s": {}}
    b["n"] += int(n_total)
    for name, (cnt, total, lo, hi) in per_sensor.items():
        st = b["s"].get(name)
        if st is None:
            b["s"][name] = [cnt, total, lo, hi]
        else:
            st[0] += cnt
            st[1] += total
            if lo < st[2]:
                st[2] = lo
            if hi > st[3]:
                st[3] = hi


def _agg_add_raw(acc: Dict[int, Dict[str, Any]], item: Dict[str, Any], bucket_s: int, tz_s: int) -> bool:
    ts = _agg_num(item.get("timestamp"))
    if ts is None or ts <= 0:
        return False
    vals = _agg_values(item)
    _agg_merge(acc, _agg_bucket_start(int(ts), bucket_s, tz_s), 1, {k: (1, v, v, v) for k, v in vals.items()})
    return True


def _agg_round(v: float) -> Any:
    r = round(float(v), 2)
    return int(r) if r.is_integer() else r


def _agg_items(device_id: str, acc: Dict[int, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Um item por intervalo, do mais novo para o mais antigo, no MESMO formato de uma leitura:
    `timestamp` = início do intervalo, `sensors` = médias, e `agg` = {n, min, max}.
    """
    out: List[Dict[str, Any]] = []
    for key in sorted(acc, reverse=True):
        b = acc[key]
        if b["n"] <= 0:
            continue
        sensors: Dict[str, Any] = {}
        mins: Dict[str, Any] = {}
        maxs: Dict[str, Any] = {}
        for name in AGG_SENSORS:
            st = b["s"].get(name)
            if not st or st[0] <= 0:
                continue
            sensors[name] = _agg_round(st[1] / st[0])
            mins[name] = _agg_round(st[2])
            maxs[name] = _agg_round(st[3])
        if "soil_moisture" not in sensors:
            sensors["soil_fault"] = True     # nenhuma leitura válida do solo no intervalo
        out.append({
            "device_id": device_id,
            "timestamp": int(key),
            "sensors": sensors,
            "sys": {"aht_ok": "air_temp" in sensors or "air_humidity" in sensors},
            "agg": {"n": int(b["n"]), "min": mins, "max": maxs},
        })
    return out


def _agg_day(ts: int) -> str:
    return datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%Y-%m-%d")


def _agg_decode_day(item: Dict[str, Any]) -> Optional[Tuple[int, Dict[str, Any]]]:
    """(início do dia UTC, resumo) de um item da tabela de resumos; formato desconhecido = None."""
    try:
        bucket = item["bucket"]["S"]
        if not bucket.startswith(AGG_BUCKET_PREFIX):
            return None
        day = datetime.datetime.strptime(bucket[len(AGG_BUCKET_PREFIX):], "%Y-%m-%d").replace(
            tzinfo=datetime.timezone.utc)
        blob = item["slots_z"]["B"]
        payload = json.loads(zlib.decompress(bytes(blob)).decode("utf-8"))
        if payload.get("v") != AGG_SCHEMA or payload.get("res") != AGG_RES_S:
            return None
        if len(payload["n"]) != AGG_SLOTS_PER_DAY:
            return None
        return int(day.timestamp()), payload
    except Exception:
        return None


def _query_rollup_days(device_id: str, day_from: str, day_to: str,
                       context: Any) -> Tuple[List[Dict[str, Any]], bool]:
    """Itens de resumo dos dias pedidos (mais novos primeiro) e se a leitura foi cortada por limite."""
    items: List[Dict[str, Any]] = []
    params: Dict[str, Any] = {
        "TableName": ROLLUP_TABLE,
        "KeyConditionExpression": "#d = :d AND #b BETWEEN :a AND :b",
        "ExpressionAttributeNames": {"#d": "device_id", "#b": "bucket"},
        "ExpressionAttributeValues": {
            ":d": {"S": device_id},
            ":a": {"S": AGG_BUCKET_PREFIX + day_from},
            ":b": {"S": AGG_BUCKET_PREFIX + day_to},
        },
        "ScanIndexForward": False,
    }
    pages = 0
    t0 = time.perf_counter()
    while True:
        resp = ddb_client.query(**params)
        pages += 1
        items.extend(resp.get("Items") or [])
        lek = resp.get("LastEvaluatedKey")
        if not lek:
            return items, False
        if (
            pages >= AGG_MAX_ROLLUP_PAGES
            or (time.perf_counter() - t0) >= MAX_QUERY_TIME_SEC
            or not _has_enough_lambda_time(context)
        ):
            return items, True
        params["ExclusiveStartKey"] = lek


def _agg_response(items: List[Dict[str, Any]], raw_count: int, downsampled: bool, partial: bool,
                  covered_start: Optional[int], covered_end: Optional[int], meta: Dict[str, Any],
                  caller_is_demo: bool) -> Dict[str, Any]:
    if caller_is_demo:
        items = [_project_item_for_guest(it) for it in items]
    return {
        "data": items,
        "count": len(items),
        "raw_scanned_count": int(raw_count),
        "downsampled": bool(downsampled),
        "truncated_by_1mb": False,
        "partial_window": bool(partial),
        "covered_start_ts": covered_start,
        "covered_end_ts": covered_end,
        "next_token": None,
        "agg": meta,
    }


def _agg_from_raw(device_id: str, t_start: int, t_end: int, max_points: int, tz_min: int,
                  caller_is_demo: bool, context: Any) -> Dict[str, Any]:
    """Período curto: leitura bruta; se passar de `max_points`, agrupa com média, mínima e máxima."""
    key_condition = Key("device_id").eq(device_id) & Key("timestamp").between(t_start, t_end)
    t0 = time.perf_counter()
    raw_items, lek, pages, _ = _query_dynamodb_window(
        key_condition=key_condition,
        target_items_limit=MAX_CHART_RAW_SCAN_ITEMS,
        allow_multi_page=True,
        context=context,
        chart_flags_projection=True,
    )
    dynamo_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    raw_count = len(raw_items)
    covered_end = int(raw_items[0]["timestamp"]) if raw_items and "timestamp" in raw_items[0] else None
    covered_start = int(raw_items[-1]["timestamp"]) if raw_items and "timestamp" in raw_items[-1] else None
    bucket_s = 0
    items = raw_items
    if raw_count > max_points:
        bucket_s = _agg_choose_bucket(t_end - t_start, max_points, AGG_RAW_LADDER)
        acc: Dict[int, Dict[str, Any]] = {}
        for it in raw_items:
            _agg_add_raw(acc, it, bucket_s, tz_min * 60)
        items = _agg_items(device_id, acc)
    _log("INFO", "telemetry_agg_completed", agg_mode="raw", bucket_s=bucket_s, raw_scanned_count=raw_count,
         returned_count=len(items), pages_fetched=pages, dynamo_latency_ms=dynamo_ms,
         guest_projection=caller_is_demo)
    meta = {"mode": "raw", "bucket_s": bucket_s, "tz_min": tz_min}
    return _agg_response(items, raw_count, bucket_s > 0, lek is not None, covered_start, covered_end, meta,
                         caller_is_demo)


def _agg_from_rollup(device_id: str, t_start: int, t_end: int, max_points: int, tz_min: int,
                     caller_is_demo: bool, context: Any, now_epoch: int) -> Optional[Dict[str, Any]]:
    """
    Período longo: resumos de 15 min (1 item por dia) + os últimos minutos pela leitura bruta.
    Devolve None quando não há nenhum dia resumido no período (quem chama usa o caminho antigo).
    """
    first_slot = (t_start // AGG_RES_S) * AGG_RES_S
    t0 = time.perf_counter()
    day_items, partial = _query_rollup_days(device_id, _agg_day(first_slot), _agg_day(t_end), context)
    if not day_items:
        return None

    # intervalo de 15 min -> (leituras, {sensor: (n, soma, mín, máx)})
    slots: Dict[int, Tuple[int, Dict[str, Tuple[float, float, float, float]]]] = {}
    updated_at = 0
    days_ok = 0
    days_unreadable = 0
    for raw_day in day_items:
        decoded = _agg_decode_day(raw_day)
        if decoded is None:
            days_unreadable += 1
            continue
        days_ok += 1
        day_ts, payload = decoded
        try:
            updated_at = max(updated_at, int(float(raw_day.get("updated_at", {}).get("N", 0))))
        except (TypeError, ValueError):
            pass
        counts = payload["n"]
        blocks = payload.get("s") if isinstance(payload.get("s"), dict) else {}
        for i in range(AGG_SLOTS_PER_DAY):
            n_total = counts[i]
            if not isinstance(n_total, int) or n_total <= 0:
                continue
            ts = day_ts + i * AGG_RES_S
            if ts < first_slot or ts > t_end:
                continue
            per: Dict[str, Tuple[float, float, float, float]] = {}
            for name in AGG_SENSORS:
                blk = blocks.get(name)
                try:
                    cnt, avg, lo, hi = blk["n"][i], blk["avg"][i], blk["min"][i], blk["max"][i]
                    if cnt and cnt > 0 and avg is not None and lo is not None and hi is not None:
                        per[name] = (int(cnt), float(avg) * int(cnt), float(lo), float(hi))
                except (TypeError, KeyError, IndexError, ValueError):
                    continue
            slots[ts] = (n_total, per)
    if days_unreadable:
        # v5.33.0 (OBS-SKIP-01): dia de resumo ilegível não some em silêncio (aviso contável, 1 por pedido).
        _log("WARN", "telemetry_rollup_day_unreadable", days=days_unreadable, days_ok=days_ok)
    if days_ok == 0:
        return None

    # Fim do período perto de agora: os últimos intervalos saem da leitura bruta (resumo pode estar atrasado).
    tail_from = ((now_epoch - AGG_TAIL_SEC) // AGG_RES_S) * AGG_RES_S
    tail_count = 0
    if t_end >= tail_from:
        tail_start = max(tail_from, first_slot)
        tail_items, _lek, _pages, _ = _query_dynamodb_window(
            key_condition=Key("device_id").eq(device_id) & Key("timestamp").between(tail_start, t_end),
            target_items_limit=AGG_TAIL_MAX_ITEMS,
            allow_multi_page=True,
            context=context,
            chart_flags_projection=True,
        )
        tail_acc: Dict[int, Dict[str, Any]] = {}
        for it in tail_items:
            if _agg_add_raw(tail_acc, it, AGG_RES_S, 0):
                tail_count += 1
        for ts in [k for k in slots if k >= tail_start]:
            del slots[ts]
        for ts, b in tail_acc.items():
            slots[ts] = (b["n"], {name: (st[0], st[1], st[2], st[3]) for name, st in b["s"].items()})

    bucket_s = _agg_choose_bucket(t_end - first_slot + 1, max_points, AGG_ROLLUP_LADDER)
    acc: Dict[int, Dict[str, Any]] = {}
    raw_count = 0
    for ts, (n_total, per) in slots.items():
        raw_count += n_total
        _agg_merge(acc, _agg_bucket_start(ts, bucket_s, tz_min * 60), n_total, per)
    items = _agg_items(device_id, acc)
    covered_start = min(slots) if slots else None
    covered_end = min(t_end, max(slots) + AGG_RES_S - 1) if slots else None
    _log("INFO", "telemetry_agg_completed", agg_mode="rollup", bucket_s=bucket_s, rollup_days=days_ok,
         tail_raw=tail_count, raw_scanned_count=raw_count, returned_count=len(items),
         partial_window=partial or None, dynamo_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
         guest_projection=caller_is_demo)
    meta = {
        "mode": "rollup", "bucket_s": bucket_s, "res_s": AGG_RES_S, "days": days_ok, "tail_raw": tail_count,
        "rollup_updated_at": updated_at or None, "tz_min": tz_min,
    }
    return _agg_response(items, raw_count, True, partial, covered_start, covered_end, meta, caller_is_demo)


def _agg_query(device_id: str, t_start: int, t_end: int, max_points: int, tz_min: int,
               caller_is_demo: bool, context: Any) -> Optional[Dict[str, Any]]:
    """Resposta de `agg=auto`, ou None para seguir pelo caminho antigo (resumo indisponível)."""
    if (t_end - t_start) <= AGG_RAW_MAX_SPAN_SEC:
        return _agg_from_raw(device_id, t_start, t_end, max_points, tz_min, caller_is_demo, context)
    if not ROLLUP_TABLE:
        return None
    try:
        result = _agg_from_rollup(device_id, t_start, t_end, max_points, tz_min, caller_is_demo, context,
                                  int(time.time()))
    except Exception as err:
        # Tabela ausente, sem permissão, DynamoDB instável: o gráfico não pode parar por causa do resumo.
        _log("WARN", "telemetry_rollup_unavailable", error=type(err).__name__)
        return None
    if result is None:
        _log("INFO", "telemetry_rollup_empty_fallback_raw")
    return result



# =====================================================================================
# HANDLER PRINCIPAL DA LAMBDA
# =====================================================================================
def lambda_handler(event: Any, context: Any) -> Dict[str, Any]:
    """Orquestra a validação, verificação de propriedade e leitura de telemetria no DynamoDB."""
    request_id = getattr(context, "aws_request_id", "n/a")
    _current_request_id.set(request_id)
    _request_start_ns.set(time.perf_counter_ns())
    _current_user_id.set(None)
    _current_device_id.set(None)

    method = _get_http_method(event or {})
    if method == "OPTIONS":
        return build_response(200, {"ok": True}, event)

    params = (event or {}).get("queryStringParameters", {}) or {}

    device_id = params.get("device_id")
    if not device_id or not isinstance(device_id, str) or not device_id.strip():
        return build_response(400, {"error": "device_id obrigatório"}, event)
    device_id = device_id.strip()
    if not DEVICE_ID_RE.fullmatch(device_id):
        return build_response(400, {"error": "device_id inválido"}, event)
    _current_device_id.set(device_id)

    next_token = params.get("next_token")
    start_time_raw = params.get("start_time")
    end_time_raw = params.get("end_time")

    has_start = start_time_raw is not None and str(start_time_raw).strip() != ""
    has_end = end_time_raw is not None and str(end_time_raw).strip() != ""

    if has_start != has_end:
        return build_response(
            400,
            {"error": "Informe ambos start_time e end_time para consulta por janela temporal"},
            event,
        )

    has_time_window = bool(has_start and has_end)

    downsample_raw = params.get("downsample") or params.get("downsample_max_points")
    downsample_target: Optional[int] = None
    if downsample_raw is not None and str(downsample_raw).strip() != "":
        try:
            ds_val = _parse_int(downsample_raw, default=0)
            if ds_val < 1:
                return build_response(400, {"error": "downsample inválido"}, event)
            downsample_target = max(
                MIN_DOWNSAMPLE_POINTS, min(ds_val, MAX_DOWNSAMPLE_POINTS)
            )
        except Exception:
            return build_response(400, {"error": "downsample inválido"}, event)

    # v5.31.0 (DATA-01): `agg=auto` pede pontos resumidos (média, mínima e máxima por intervalo).
    agg_raw = params.get("agg")
    agg_mode = False
    agg_points = AGG_DEFAULT_POINTS
    agg_tz_min = 0
    if agg_raw is not None and str(agg_raw).strip() != "":
        if str(agg_raw).strip().lower() != "auto":
            return build_response(400, {"error": "agg inválido"}, event)
        if not has_time_window:
            return build_response(400, {"error": "agg exige start_time e end_time"}, event)
        if next_token:
            return build_response(400, {"error": "agg não aceita next_token"}, event)
        agg_mode = True
        if downsample_target is not None:
            agg_points = min(downsample_target, AGG_MAX_POINTS)
        tz_raw = params.get("tz")
        if tz_raw is not None and str(tz_raw).strip() != "":
            try:
                agg_tz_min = _parse_int(tz_raw, default=0)
            except Exception:
                return build_response(400, {"error": "tz inválido"}, event)
            if not (AGG_TZ_MIN_MINUTES <= agg_tz_min <= AGG_TZ_MAX_MINUTES) or agg_tz_min % 15 != 0:
                return build_response(400, {"error": "tz inválido"}, event)

    effective_max_limit = MAX_RANGE_LIMIT if has_time_window else MAX_LIMIT

    try:
        limit = _parse_int(params.get("limit"), default=50)
        if limit < 1:
            limit = 1
        if limit > effective_max_limit:
            limit = effective_max_limit
    except Exception:
        return build_response(400, {"error": "limit inválido"}, event)

    auth_ctx = _extract_auth_context(event or {})
    if auth_ctx.get("auth_mode") == "demo_pass_claim":
        return build_response(403, {"message": "Forbidden"}, event)

    user_uid = auth_ctx.get("user_uid") or ""
    if REQUIRE_AUTH and not user_uid:
        return build_response(401, {"message": "Unauthorized"}, event)

    caller_is_demo = auth_ctx.get("is_demo") == "true"

    # v5.30.0 (API-05): antes de qualquer leitura no Firestore (posse) ou no DynamoDB (telemetria).
    retry_after = _check_rate_limit(
        user_uid=user_uid,
        is_demo=caller_is_demo,
        demo_sid=auth_ctx.get("demo_sid", ""),
        has_time_window=has_time_window,
        limit=limit,
    )
    if retry_after is not None:
        return build_response(
            429,
            {
                "error": "Muitas consultas em pouco tempo. Aguarde alguns segundos e tente de novo.",
                "reason": "telemetry_rate_limited",
                "retry_after_sec": retry_after,
            },
            event,
            extra_headers={"Retry-After": str(retry_after), "Access-Control-Expose-Headers": "Retry-After"},
        )

    if ENFORCE_DEVICE_OWNERSHIP:
        if _get_firestore() is None:
            return _dependency_unavailable_response(event)

        try:
            ok = _assert_device_ownership(
                device_id=device_id,
                user_uid=user_uid,
                caller_demo_sid=auth_ctx.get("demo_sid", ""),
                caller_demo_device_id=auth_ctx.get("demo_device_id", ""),
                caller_is_demo_jwt=caller_is_demo,
            )
        except _OwnershipCheckUnavailable:
            # v5.33.0 (ERR-CLASS-01): o Firestore não respondeu; nada foi lido da telemetria.
            return _dependency_unavailable_response(event)
        if not ok:
            return build_response(403, {"message": "Forbidden"}, event)

    try:
        key_condition = Key("device_id").eq(device_id)
        t_start: Optional[int] = None
        t_end: Optional[int] = None

        if has_time_window:
            try:
                t_start = _parse_int(start_time_raw, default=0)
                t_end = _parse_int(end_time_raw, default=0)
            except Exception:
                return build_response(
                    400, {"error": "start_time ou end_time inválido"}, event
                )
            if t_start <= 0 or t_end <= 0:
                return build_response(
                    400, {"error": "start_time e end_time devem ser inteiros positivos"}, event
                )
            if t_start > t_end:
                t_start, t_end = t_end, t_start
            if agg_mode and (t_end - t_start) > MAX_AGG_WINDOW_SEC:
                return build_response(
                    400,
                    {"error": "A janela temporal solicitada excede o máximo permitido (%d dias)"
                              % (MAX_AGG_WINDOW_SEC // 86400)},
                    event,
                )
            if not agg_mode and (t_end - t_start) > MAX_TIME_WINDOW_SEC:
                return build_response(
                    400,
                    {"error": "A janela temporal solicitada excede o máximo permitido (90 dias)"},
                    event,
                )
            key_condition = key_condition & Key("timestamp").between(t_start, t_end)
        else:
            # v5.33.0 (SCH-FUTURE-TS-01): sem janela, a consulta devolve as leituras de MAIOR horário. Uma
            # leitura gravada com o relógio adiantado ficaria no topo e esconderia as boas; o teto tira
            # só o que está além da tolerância. A chave `timestamp` é numérica (o `between` acima já
            # consulta com inteiros).
            key_condition = key_condition & Key("timestamp").lte(int(time.time()) + int(MAX_FUTURE_CLOCK_SKEW_SEC))

        decoded_start_key: Optional[Dict[str, Any]] = None
        if next_token:
            try:
                decoded_start_key = _decode_next_token(
                    token=next_token,
                    expected_device_id=device_id,
                    expected_user_uid=user_uid,
                    expected_start_ts=t_start,
                    expected_end_ts=t_end,
                )
            except Exception as token_err:
                _log("WARN", "invalid_pagination_token", error=str(token_err))
                return build_response(
                    400, {"error": "Token inválido ou expirado"}, event
                )

        if agg_mode and t_start is not None and t_end is not None:
            agg_result = _agg_query(device_id, t_start, t_end, agg_points, agg_tz_min, caller_is_demo, context)
            if agg_result is not None:
                return build_response(200, agg_result, event)
            # Resumo indisponível: a resposta sai pelo caminho antigo (leitura bruta, 1 a cada N).
            if downsample_target is None:
                downsample_target = agg_points

        is_downsample_mode = bool(downsample_target is not None and has_time_window)
        scan_limit = (
            MAX_CHART_RAW_SCAN_ITEMS
            if is_downsample_mode
            else min(limit, MAX_RAW_SCAN_ITEMS)
        )
        allow_multi_page = has_time_window

        t0_dynamo = time.perf_counter()
        raw_items, lek, pages_fetched, truncated_by_1mb = _query_dynamodb_window(
            key_condition=key_condition,
            target_items_limit=scan_limit,
            exclusive_start_key=decoded_start_key,
            allow_multi_page=allow_multi_page,
            lightweight_chart_projection=is_downsample_mode,
            context=context,
        )
        dynamo_ms = round((time.perf_counter() - t0_dynamo) * 1000.0, 2)

        raw_count = len(raw_items)
        final_items = raw_items
        was_downsampled = False

        if downsample_target is not None and raw_count > downsample_target:
            final_items = _downsample_items_uniform(raw_items, downsample_target)
            was_downsampled = True

        # v5.30.0 (TEL-PROJ-01): convidado recebe só os campos que o site lê; titular, a linha inteira.
        if caller_is_demo:
            final_items = [_project_item_for_guest(it) for it in final_items]

        encoded_next_token: Optional[str] = None
        if lek and not is_downsample_mode:
            encoded_next_token = _encode_next_token(
                last_evaluated_key=lek,
                device_id=device_id,
                user_uid=user_uid,
                start_ts=t_start,
                end_ts=t_end,
            )

        covered_end_ts = int(raw_items[0]["timestamp"]) if raw_items and "timestamp" in raw_items[0] else None
        covered_start_ts = int(raw_items[-1]["timestamp"]) if raw_items and "timestamp" in raw_items[-1] else None

        _log(
            "INFO",
            "telemetry_query_completed",
            has_time_window=has_time_window,
            requested_limit=limit,
            downsample_target=downsample_target,
            lightweight_projection=is_downsample_mode,
            raw_scanned_count=raw_count,
            returned_count=len(final_items),
            was_downsampled=was_downsampled,
            guest_projection=caller_is_demo,
            pages_fetched=pages_fetched,
            dynamo_latency_ms=dynamo_ms,
        )

        result: Dict[str, Any] = {
            "data": final_items,
            "count": len(final_items),
            "raw_scanned_count": raw_count,
            "downsampled": was_downsampled,
            "truncated_by_1mb": truncated_by_1mb,
            "partial_window": bool(is_downsample_mode and lek is not None),
            "covered_start_ts": covered_start_ts,
            "covered_end_ts": covered_end_ts,
            "next_token": encoded_next_token,
        }

        return build_response(200, result, event)

    except Exception as e:
        if _is_dynamo_transient(e):
            # v5.33.0 (ERR-CLASS-01): limite ou instabilidade do DynamoDB = 503 + Retry-After, não 500.
            _log("WARN", "dynamo_query_throttled", error_type=type(e).__name__)
            return _dependency_unavailable_response(event)
        _log("ERROR", "dynamo_query_failed", error=str(e))
        return build_response(500, {"error": "Internal Server Error"}, event)


# =====================================================================================
# Aquecimento (EventBridge Scheduler a cada 5 min) — 2026-11-23
# So reage a {"agrosmart_warmup": true} no NIVEL MAIS ALTO do evento. Eventos do API
# Gateway trazem o corpo como texto em "body": a internet nao chega aqui, e este caminho
# nao executa comando nenhum (so devolve {"warmup": "ok"}).
# Tambem deixa pronto o cliente do Firestore, a parte mais lenta do inicio a frio.
# =====================================================================================
import time as _agrosmart_time

_agrosmart_handler_original = lambda_handler


def lambda_handler(event, context):  # noqa: F811
    if isinstance(event, dict) and event.get("agrosmart_warmup") is True:
        _t0 = _agrosmart_time.perf_counter()
        _estado = "ausente"
        for _nome in ("_get_firestore", "_get_firestore_client", "get_firestore_client", "_get_db"):
            _fn = globals().get(_nome)
            if callable(_fn):
                try:
                    _estado = "ok" if _fn() is not None else "sem_cliente"
                except Exception as _e:  # nunca falha o aquecimento
                    _estado = "erro:" + type(_e).__name__
                break
        return {"warmup": "ok", "firestore": _estado,
                "ms": int((_agrosmart_time.perf_counter() - _t0) * 1000)}
    return _agrosmart_handler_original(event, context)
