"""
=====================================================================================
ARQUIVO: backend/LambdasFuncs/AgroSmart_V5_PresenceToFirestore/AgroSmart_V5_PresenceToFirestore.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca (Fase 1 & 3 — F1.2, F3.1, F3.3)
DATA DE CRIACAO: 2026-02-18 06:30
ULTIMA ATT: 2026-12-28T04:10:00Z (UTC)
VERSAO: v5.31.0 (fim do OTA que ficava preso em "reiniciando"; offline atrasado depois de apagar a memoria)
=====================================================================================
PROPÓSITO ARQUITETURAL:
Função AWS Lambda acionada pela IoT Rule `AgroSmart_V5_PresenceToFirestore` sempre que
uma estação ESP32 publica no tópico MQTT `agrosmart/v5/+/presence`.

CHANGELOG v5.31.0 (2026-12-28) - OTA-STATUS-01 e PRES-NVS-01:
- OTA-STATUS-01: o resultado do OTA nao depende mais da ORDEM em que o ACK `done` e a presenca chegam.
  Caso real (OTA de 11/12): a estacao nao conseguiu mandar o `done` antes de reiniciar; o `birth` do
  firmware novo chegou com `ota_status.status="received"` e foi ignorado; o `done` chegou depois e
  virou `rebooting`; o `heartbeat` da aprovacao so aceitava `verifying`. O estado ficava em
  "reiniciando" ate vencer e o site dizia "instalada por outro meio". Agora vale a PROVA POSITIVA:
  presenca `online` (birth ou heartbeat) com `fw` igual a `target_version` enquanto o pedido esta
  aberto (`rebooting`/`awaiting_reboot`, ou `pending`/`received`/`started` com `in_progress` e ate
  `OTA_RESULT_WINDOW_SEC` = 2 h do pedido) grava `verifying` (em observacao) ou `verified_online`
  (aprovado). Log INFO `ota_result_recovered_from_presence`. Essa prova so CONFIRMA: nunca gera
  `rolled_back` (o rollback continua so pelo `birth` de outro boot, nas condicoes de antes). Pedido
  de reinstalar a mesma versao (`previous_version == target_version`) fica de fora.
- OTA-STATUS-01 (nota L12 da auditoria de 13/12): presenca com a versao alvo e SEM o campo
  `ota_pending_verify` passa a valer como "em observacao" (`verifying`), nao como "aprovado". So o
  `ota_pending_verify=false` explicito confirma. O firmware manda o campo desde a 5.25.1.
- PRES-NVS-01: depois de aceitar um boot com contador MENOR (memoria da estacao apagada na bancada,
  log `boot_count_reset_accepted`), o boot anterior fica "aposentado" por `RETIRED_BOOT_TTL_SEC`
  (6 h): `connection.retired_boot_id`, `retired_boot_count`, `retired_boot_epoch`. Evento atrasado
  dele (ex.: o `offline` do boot velho, que tem contador MAIOR que o novo) e descartado com o aviso
  `stale_presence_ignored` (motivo `retired_boot...`), em vez de marcar a estacao offline ate o
  proximo heartbeat. Os tres campos nao vao para a visao do convidado.
- `OTA_RESULT_WINDOW_SEC` e `RETIRED_BOOT_TTL_SEC` seguem a regra da 5.30.0 (valor invalido = padrao
  + aviso `config_env_invalid`). Nada muda no OTA que chega na ordem normal nem na presenca comum.

CHANGELOG v5.30.0 (2026-12-25) - auditoria das Lambdas de 23/12:
- DEV-GHOST-01 (metade da Presence): presenca de uma estacao AINDA NAO CADASTRADA (documento
  `devices/{id}` inexistente) nao grava mais nada. Antes o `set(..., merge=True)` criava o documento
  sem `owner_uid`, e as regras do Firestore so deixam cadastrar se o documento nao existir: ligar a
  estacao nova antes de cadastrar no site travava o cadastro. Agora sai o aviso
  `presence_unknown_device_ignored` e a resposta `{"ok": False, "error": "unknown_device"}`; a
  primeira presenca depois do cadastro grava normalmente. Mesmo criterio da AckToFirestore 5.38.0.
- PRES-BIRTH-LOST-01: o primeiro `heartbeat` de um boot novo (outro `boot_id` e `boot_count` MAIOR
  que o gravado) passa a valer como `birth`: fecha na nuvem a valvula que ficou "aberta" do boot
  anterior e avalia o pos-OTA (verificando / confirmado / rollback). Antes, se o `birth` se perdia,
  so o `online` era curado. Sai o aviso `presence_birth_missed_heartbeat_promoted`. Sem os dois
  contadores (firmware antigo) ou com contador menor/igual, nada muda (um heartbeat atrasado de um
  boot velho nunca fecha a valvula do boot atual).
- INPUT-TYPES-01 (metade da Presence): numeros da estacao (`boot_count`, `session_seq`, `uptime_ms`,
  `epoch`) so entram se forem finitos e couberem na faixa (infinito gerava `OverflowError` e a AWS
  repetia a chamada); textos (`fw`, `part`, `ip`, `boot_id`, `reset_reason`, `kind`) so entram se
  forem texto ou numero (objeto/lista viram ausente); o estado invalido e cortado em 24 caracteres
  na mensagem de erro.
- CFG-INT-01 (metade da Presence): `OTA_LOCK_TTL_SECONDS`, `COMMAND_TTL_SECONDS` e
  `MAX_CLOCK_SKEW_SEC` eram lidas com `int()` direto: um valor invalido impedia a funcao de carregar.
  Agora valor invalido ou fora da faixa volta ao padrao com o aviso `config_env_invalid` (so o nome).
- Aquecimento (`{"agrosmart_warmup": true}` no nivel mais alto, como nas outras funcoes): deixa o
  cliente do Firestore pronto e devolve `{"warmup": "ok", "firestore": ..., "version": ...}` sem ler
  nem gravar nada. So vale para evento SEM `topic_device_id` (o que vem da regra do IoT sempre traz
  esse campo, entao uma estacao nao consegue usar o aquecimento para pular a gravacao). E o que o
  script de deploy chama para saber que a funcao nova carrega.
- Comportamento com a estacao cadastrada e mensagens bem formadas: identico ao da 5.29.1.

CHANGELOG v5.29.1 (2026-12-08) - FW-09:
- Dois textos do historico do OTA estavam sem acentos: "Self-Test aprovado apos observacao de
  estabilidade" e "Firmware vX iniciou; observacao de estabilidade em andamento". Agora com
  "após" e "observação". So o texto muda; o documento `history/ota-boot-{cmd}` e a logica sao os mesmos
  (o `transaction.set` com o mesmo id regrava a mensagem identica numa repeticao).

CHANGELOG v5.29.0 (2026-12-07) - PRES-01:
- Caso real: 4 erros em 7 dias (01/12, 05/12, 06/12, 07/12 15:40:50Z), todos
  `409 Aborted due to cross-transaction contention`: a presenca chega junto com um ACK ou com
  o Scheduler mexendo no mesmo `devices/{id}` (ex.: OTA = ACK received/started + presenca no
  mesmo segundo). A AWS repetia a chamada sozinha ~1 min depois (presenca atrasada) e o
  alarme `AgroSmart-Erros-AgroSmart_V5_PresenceToFirestore` mandava e-mail.
- `_apply_presence_with_contention_retry`: repete a transacao INTEIRA so em disputa
  (Aborted/Conflict/409), ate `PRES_TX_CONTENTION_RETRIES` (3) vezes com espera curta e
  aleatoria (120/240/480 ms, +-50%), log WARN `presence_tx_contention_retry`. Mesma estrategia
  da AckToFirestore v5.32.0 (ACK-01: 0 erros desde 24/11). Seguro repetir: a transacao rele o
  documento a cada tentativa e a regra de presenca velha (`_is_incoming_presence_stale`) continua
  valendo. Outros erros sobem como antes. `PRES_TX_CONTENTION_RETRIES=0` desliga.

CHANGELOG v5.28.0 (2026-11-23) - Fase 3C, item 2:
- Le o campo `ota_pending_verify` da presenca (firmware >= 5.25.1).
- `birth` com a versao alvo e `ota_pending_verify=true` -> `ota_status.status="verifying"`
  (antes: `verified_online` imediato, durante os 90 s em que a placa ainda pode fazer rollback).
- Presenca seguinte do MESMO boot com `ota_pending_verify=false` -> `verified_online`.
- `birth` de outro boot com versao diferente durante `verifying` -> `rolled_back` (fluxo existente).
- Firmware sem o campo (< 5.25.1) mantem o comportamento anterior (verifica no `birth`).

CHANGELOG v5.27.0 (2026-11-21):
- F1.2 (Privacidade Demo): Espelha atualizações transacionais de presença, cura de
  válvula (`new_boot_safe_off`) e verificação pós-OTA para `devices/{id}/demo_view/current`
  (quando existente), omitindo `ip`, `boot_id`, `session_seq`, `device_epoch` e
  `verified_boot_id`.
- F3.1 (Confiança Estrita na Origem):
  * Aceita exclusivamente o envelope canônico da IoT Rule
    `AgroSmart_V5_PresenceToFirestore` (sem envelopes alternativos `message`/`payload`/`data`).
  * Exige `topic_device_id` na raiz do evento (e valida `mqtt_topic` contra
    `{IOT_TOPIC_PREFIX}/{device_id}/presence` quando presente), bloqueando divergências
    com `device_id` do payload.
- F3.3 (Higiene de Produção):
  * Alinha `LOG_LEVEL` default para `"INFO"` e remove instanciação ociosa de
    `boto3.client("secretsmanager")` em `_load_firebase_service_account()`.
=====================================================================================
"""

import base64
import contextvars
import datetime
import json
import os
import random
import re
import time
from typing import Any, Dict, Optional, Tuple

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


from botocore.config import Config as BotoConfig
from google.cloud import firestore
from google.oauth2 import service_account

AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
IOT_TOPIC_PREFIX = os.getenv("IOT_TOPIC_PREFIX", "agrosmart/v5").strip().strip("/")
FIREBASE_SA_SECRET_ARN = (
    os.getenv("FIREBASE_SA_SECRET_ARN", "").strip()
    or os.getenv("GCP_SECRET_ARN", "").strip()
)
# v5.30.0 (CFG-INT-01): OTA_LOCK_TTL_SECONDS, COMMAND_TTL_SECONDS e MAX_CLOCK_SKEW_SEC sao lidas logo
# depois do `_log`, por `_env_int_range` (valor invalido ou fora da faixa = padrao + aviso).

# v5.30.0 (INPUT-TYPES-01): teto dos numeros vindos da estacao (2^53 = maior inteiro exato num double)
_MAX_DEVICE_INT = 9_007_199_254_740_992

_ALLOWED_STATES = {"online", "offline"}
_DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")
_PRESENCE_TOPIC_RE = re.compile(
    rf"^{re.escape(IOT_TOPIC_PREFIX)}/([A-Za-z0-9_.:-]{{1,120}})/presence$"
)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
_LOG_RANK = {"DEBUG": 10, "INFO": 20, "WARN": 30, "WARNING": 30, "ERROR": 40}

_current_request_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "request_id", default=None
)
_request_start_ns: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "request_start_ns", default=None
)
_current_device_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "device_id", default=None
)

_DEFAULT_BOTO_CONFIG = BotoConfig(
    connect_timeout=5,
    read_timeout=5,
    retries={"max_attempts": 3, "mode": "standard"},
)

_firestore_client: Optional[firestore.Client] = None

# v5.30.0 (DEV-GHOST-01): marca devolvida pela transacao quando a estacao nao esta cadastrada
_UNKNOWN_DEVICE = "unknown_device"


def _log(level: str, event_name: str, **fields: Any) -> None:
    lvl_upper = level.upper()
    if _LOG_RANK.get(lvl_upper, 20) < _LOG_RANK.get(LOG_LEVEL, 20):
        return

    rid = _current_request_id.get()
    if rid and "request_id" not in fields:
        fields["request_id"] = rid

    did = _current_device_id.get()
    if did and "device_id" not in fields:
        fields["device_id"] = did

    start_ns = _request_start_ns.get()
    elapsed_ms: Optional[float] = None
    if start_ns is not None:
        elapsed_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000.0, 2)

    payload = {
        "level": lvl_upper,
        "component": "PresenceToFirestore",
        "fw_backend": "v5.31.0",
        "event_name": event_name,
        "elapsed_ms": elapsed_ms,
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        **{k: v for k, v in fields.items() if v is not None},
    }
    print(json.dumps(payload, ensure_ascii=False, default=str))


def _env_int_range(name: str, default: int, min_value: int, max_value: int) -> int:
    """v5.30.0 (CFG-INT-01): inteiro do ambiente dentro da faixa.

    Variavel ausente ou vazia = padrao, em silencio. Valor que nao e inteiro ou esta fora da faixa =
    padrao + aviso `config_env_invalid` com o NOME da variavel (nunca o valor). A funcao sempre carrega.
    """
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        _log("WARN", "config_env_invalid", name=name, problem="not_an_integer")
        return default
    if value < min_value or value > max_value:
        _log("WARN", "config_env_invalid", name=name, problem="out_of_range")
        return default
    return value


OTA_LOCK_TTL_SECONDS = _env_int_range("OTA_LOCK_TTL_SECONDS", 300, 60, 3600)
COMMAND_TTL_SECONDS = _env_int_range("COMMAND_TTL_SECONDS", 120, 30, 600)
MAX_CLOCK_SKEW_SEC = _env_int_range("MAX_CLOCK_SKEW_SEC", 120, 0, 3600)
# v5.31.0 (OTA-STATUS-01): por quanto tempo depois do pedido a estacao na versao alvo ainda prova o OTA
OTA_RESULT_WINDOW_SEC = _env_int_range("OTA_RESULT_WINDOW_SEC", 7200, 900, 86400)
# v5.31.0 (PRES-NVS-01): por quanto tempo o boot anterior a um reset da NVS fica "aposentado"
RETIRED_BOOT_TTL_SEC = _env_int_range("RETIRED_BOOT_TTL_SEC", 21600, 600, 86400)


def _device_int(value: Any) -> Optional[int]:
    """v5.30.0 (INPUT-TYPES-01): numero da estacao -> inteiro >= 0, ou None se nao servir.

    Recusa booleano, texto, NaN, infinito, negativo e o que passa de 2^53.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return None
    if value < 0 or value > _MAX_DEVICE_INT:
        return None
    return int(value)


def _device_text(value: Any, max_len: int) -> Optional[str]:
    """v5.30.0 (INPUT-TYPES-01): texto da estacao cortado em `max_len`; objeto, lista e booleano = None."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    text = str(value).strip()[:max_len]
    return text or None


def _stored_int(value: Any) -> int:
    """Inteiro ja gravado no Firestore (0 se ausente ou estranho); nunca levanta excecao."""
    parsed = _device_int(value)
    return parsed if parsed is not None else 0


def _load_firebase_service_account() -> Dict[str, Any]:
    if FIREBASE_SA_SECRET_ARN:
        resp = _agro_fetch_secret_or_ssm(FIREBASE_SA_SECRET_ARN, AWS_REGION, _DEFAULT_BOTO_CONFIG)
        if "SecretString" in resp and resp["SecretString"]:
            return json.loads(resp["SecretString"])
        if "SecretBinary" in resp and resp["SecretBinary"]:
            raw = base64.b64decode(resp["SecretBinary"]).decode("utf-8", errors="replace")
            return json.loads(raw)
        raise RuntimeError("AWS SSM Parameter Store retornou um segredo vazio.")

    sa_json = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    if sa_json:
        return json.loads(sa_json)

    raise RuntimeError("FIREBASE_SA_SECRET_ARN não configurado nas variáveis de ambiente da Lambda.")


def _get_firestore_client() -> firestore.Client:
    global _firestore_client
    if _firestore_client is not None:
        return _firestore_client

    sa_info = _load_firebase_service_account()
    creds = service_account.Credentials.from_service_account_info(sa_info)
    project_id = sa_info.get("project_id")
    _firestore_client = firestore.Client(credentials=creds, project=project_id)
    _log("INFO", "firestore_connect_ok", project_id=project_id)
    return _firestore_client


def _safe_get(d: Dict[str, Any], key: str, default: Any = None) -> Any:
    v = d.get(key, default)
    return v if v is not None else default


def _extract_trusted_presence_origin(event: Any) -> Tuple[Optional[str], Optional[str]]:
    """
    Valida estritamente o envelope canônico enviado pela IoT Rule
    `AgroSmart_V5_PresenceToFirestore` (F3.1):
      - Exige `event` como dicionário na raiz (sem wrappers alternativos);
      - Exige `topic_device_id` injetado pela rule via `topic(3)`;
      - Se `mqtt_topic` estiver presente, exige correspondência exata com
        `{IOT_TOPIC_PREFIX}/{topic_device_id}/presence`;
      - Se `device_id` estiver presente no payload, exige igualdade exata.
    Retorna `(device_id, error_code)`.
    """
    if not isinstance(event, dict):
        return None, "invalid_event_envelope"

    topic_dev_id = event.get("topic_device_id")
    if not isinstance(topic_dev_id, str) or not topic_dev_id.strip():
        return None, "missing_trusted_topic_device_id"
    topic_dev_id = topic_dev_id.strip()

    if not _DEVICE_ID_RE.fullmatch(topic_dev_id):
        return None, "invalid_device_id_format"

    mqtt_topic = event.get("mqtt_topic")
    if mqtt_topic is not None:
        if not isinstance(mqtt_topic, str) or not mqtt_topic.strip():
            return None, "invalid_mqtt_topic"
        clean_topic = mqtt_topic.strip().strip("/")
        m = _PRESENCE_TOPIC_RE.fullmatch(clean_topic)
        if not m or m.group(1) != topic_dev_id:
            return None, "mqtt_topic_mismatch"

    payload_dev_id = event.get("device_id")
    if payload_dev_id is not None:
        if not isinstance(payload_dev_id, str) or payload_dev_id.strip() != topic_dev_id:
            return None, "device_id_topic_mismatch"

    return topic_dev_id, None


def _normalize_presence(
    payload: Dict[str, Any], trusted_device_id: str
) -> Tuple[str, Dict[str, Any]]:
    # v5.30.0 (INPUT-TYPES-01): estado so como texto, e cortado na mensagem de erro
    raw_state = _safe_get(payload, "state", "")
    state = raw_state.lower().strip() if isinstance(raw_state, str) else ""
    if not state or state not in _ALLOWED_STATES:
        shown = _device_text(raw_state, 24) or ""
        raise ValueError(f"Estado de presença inválido: '{shown}' (esperado 'online' ou 'offline')")

    kind = (_device_text(_safe_get(payload, "kind", "evt"), 24) or "evt").lower()

    fw = _safe_get(payload, "fw", None)
    part = _safe_get(payload, "part", None)
    ip = _safe_get(payload, "ip", None)
    boot_id = _safe_get(payload, "boot_id", None)
    boot_count = _safe_get(payload, "boot_count", None)
    session_seq = _safe_get(payload, "session_seq", None)
    reset_reason = _safe_get(payload, "reset_reason", None)
    uptime_ms = _safe_get(payload, "uptime_ms", None)
    epoch = _safe_get(payload, "epoch", None)
    # v5.28.0: so aceita booleano verdadeiro (nunca string/numero) para o sinal de observacao OTA
    pending_raw = payload.get("ota_pending_verify") if isinstance(payload, dict) else None
    ota_pending_verify = pending_raw if isinstance(pending_raw, bool) else None

    conn: Dict[str, Any] = {
        "state": state,
        "kind": kind,
        "fw": _device_text(fw, 32),
        "part": _device_text(part, 16),
        "ip": _device_text(ip, 45),
        "boot_id": _device_text(boot_id, 32),
        "boot_count": _device_int(boot_count),
        "session_seq": _device_int(session_seq),
        "reset_reason": _device_text(reset_reason, 32),
        "uptime_ms": _device_int(uptime_ms),
        "device_epoch": _device_int(epoch),
        "ota_pending_verify": ota_pending_verify,
        "updatedAt": firestore.SERVER_TIMESTAMP,
    }

    if state == "online":
        conn["lastConnectAt"] = firestore.SERVER_TIMESTAMP
    elif state == "offline":
        conn["lastDisconnectAt"] = firestore.SERVER_TIMESTAMP

    conn_filtered = {k: v for k, v in conn.items() if v is not None and v != ""}
    return trusted_device_id, conn_filtered


def _sanitize_connection_for_demo_view(conn: Dict[str, Any], now_server: Any) -> Dict[str, Any]:
    """
    Filtra apenas campos não sensíveis de `connection` para `demo_view/current` (F1.2):
    omite `ip`, `boot_id`, `session_seq`, `uptime_ms` e `device_epoch`.
    """
    safe: Dict[str, Any] = {"updatedAt": now_server}
    for k in ("state", "kind", "fw", "part", "boot_count", "reset_reason"):
        if conn.get(k) is not None:
            safe[k] = conn[k]
    return safe


def _retired_boot_reason(
    prev_conn: Dict[str, Any], incoming_conn: Dict[str, Any], now_epoch: int
) -> str:
    """
    v5.31.0 (PRES-NVS-01): o evento recebido e do boot "aposentado" por um reset da NVS?

    Depois que a memoria da estacao e apagada (bancada), o contador de boots recomeca em 1 e o boot
    anterior (contador alto) passa na regra "contador maior = mais novo". Por `RETIRED_BOOT_TTL_SEC`
    o `boot_id` dele fica guardado em `connection.retired_boot_id`: qualquer evento dele e velho.
    Sem `boot_id` no evento (firmware muito antigo), vale o contador exatamente igual ao aposentado.
    Devolve o motivo (texto) ou "" se o evento nao e do boot aposentado.
    """
    retired_epoch = _stored_int(prev_conn.get("retired_boot_epoch"))
    if retired_epoch <= 0 or now_epoch - retired_epoch > RETIRED_BOOT_TTL_SEC:
        return ""
    retired_id = str(prev_conn.get("retired_boot_id") or "").strip()
    retired_cnt = _stored_int(prev_conn.get("retired_boot_count"))
    inc_boot_id = str(incoming_conn.get("boot_id") or "").strip()
    inc_boot_cnt = _stored_int(incoming_conn.get("boot_count"))
    if inc_boot_id:
        return "retired_boot_id" if retired_id and inc_boot_id == retired_id else ""
    if retired_cnt > 0 and inc_boot_cnt == retired_cnt:
        return f"retired_boot_count_without_id({inc_boot_cnt})"
    return ""


def _ota_result_proven_by_fw(ota_status: Any, reported_fw: str, now_epoch: int) -> bool:
    """
    v5.31.0 (OTA-STATUS-01): a estacao esta `online` na versao alvo de um OTA ainda aberto?

    E prova positiva de que o firmware novo subiu, qualquer que seja a ordem em que o ACK `done` e a
    presenca chegaram. Vale com o pedido em `rebooting`/`awaiting_reboot` (a estacao avisou que gravou)
    ou em `pending`/`received`/`started` com `in_progress` e ate `OTA_RESULT_WINDOW_SEC` do pedido
    (o `done` se perdeu ou ainda nao chegou). Nunca vale para estado final, para `verifying` (ja em
    observacao) nem para pedido de reinstalar a mesma versao. So serve para CONFIRMAR, nunca para
    declarar rollback.
    """
    if not isinstance(ota_status, dict) or not reported_fw:
        return False
    target_ver = str(ota_status.get("target_version") or "").strip().lstrip("vV")
    prev_ver = str(ota_status.get("previous_version") or "").strip().lstrip("vV")
    if not target_ver or reported_fw != target_ver or prev_ver == target_ver:
        return False
    status_cur = str(ota_status.get("status") or "").lower()
    if status_cur in ("verified_online", "rolled_back", "failed", "verifying"):
        return False
    if ota_status.get("awaiting_reboot") is True or status_cur == "rebooting":
        return True
    if ota_status.get("in_progress") is True and status_cur in ("pending", "received", "started"):
        started_ep = _stored_int(ota_status.get("started_epoch"))
        return started_ep > 0 and now_epoch - started_ep <= OTA_RESULT_WINDOW_SEC
    return False


def _is_incoming_presence_stale(
    prev_online: bool,
    prev_conn: Dict[str, Any],
    incoming_conn: Dict[str, Any],
    now_epoch: Optional[int] = None,
) -> Tuple[bool, str]:
    """
    Ordena eventos de presença estritamente por geração de boot (`boot_count` / `boot_id`)
    e geração de sessão MQTT (`session_seq`):
      - Se o evento recebido pertence a um `boot_count` menor, é descartado, EXCETO quando
        há evidência comprovada de reset de NVS na bancada (`state == "online"`,
        `kind in ("birth", "heartbeat")`, `boot_id` novo e `device_epoch` sincronizado com
        o servidor UTC e estritamente mais recente que `prev_conn.device_epoch`).
      - Se pertence ao mesmo `boot_id`:
        * Se `inc_sess_seq < prev_sess_seq`, é de uma sessão anterior -> descartado;
        * Se `inc_sess_seq == prev_sess_seq`:
          - Um `offline` (`lwt` / `ota_reboot`) é o encerramento legítimo dessa sessão -> ACEITO;
          - Um `online` (`heartbeat` / `birth`) que chegue DEPOIS que essa mesma sessão já foi
            encerrada (`prev_online == False`) não pode ressuscitar a sessão encerrada -> descartado.
    """
    inc_state = incoming_conn.get("state")
    inc_kind = incoming_conn.get("kind")

    prev_boot_id = str(prev_conn.get("boot_id") or "").strip()
    inc_boot_id = str(incoming_conn.get("boot_id") or "").strip()

    prev_boot_cnt = _stored_int(prev_conn.get("boot_count"))
    inc_boot_cnt = _stored_int(incoming_conn.get("boot_count"))

    prev_sess_seq = _stored_int(prev_conn.get("session_seq"))
    inc_sess_seq = _stored_int(incoming_conn.get("session_seq"))

    # v5.31.0 (PRES-NVS-01): evento do boot aposentado por um reset da NVS e sempre velho
    retired_reason = _retired_boot_reason(
        prev_conn, incoming_conn, now_epoch if now_epoch is not None else int(time.time())
    )
    if retired_reason:
        return True, retired_reason

    if inc_boot_cnt > 0 and prev_boot_cnt > 0 and inc_boot_cnt < prev_boot_cnt:
        now_ep = now_epoch if now_epoch is not None else int(time.time())
        inc_epoch = _stored_int(incoming_conn.get("device_epoch"))
        prev_epoch = _stored_int(prev_conn.get("device_epoch"))
        is_fresh_nvs_reset = (
            inc_state == "online"
            and inc_kind in ("birth", "heartbeat")
            and bool(inc_boot_id)
            and inc_boot_id != prev_boot_id
            and inc_epoch > 0
            and abs(now_ep - inc_epoch) <= MAX_CLOCK_SKEW_SEC
            and inc_epoch > prev_epoch
        )
        if is_fresh_nvs_reset:
            _log(
                "INFO",
                "boot_count_reset_accepted",
                prev_boot_count=prev_boot_cnt,
                new_boot_count=inc_boot_cnt,
                prev_boot_id=prev_boot_id,
                new_boot_id=inc_boot_id,
                device_epoch=inc_epoch,
            )
        else:
            return True, f"boot_count_older({inc_boot_cnt}<{prev_boot_cnt})"

    if prev_boot_id and inc_boot_id and prev_boot_id == inc_boot_id:
        if inc_sess_seq > 0 and prev_sess_seq > 0:
            if inc_sess_seq < prev_sess_seq:
                return True, f"session_seq_older({inc_sess_seq}<{prev_sess_seq})"
            if (
                inc_sess_seq == prev_sess_seq
                and inc_state == "online"
                and not prev_online
                and prev_conn.get("state") == "offline"
            ):
                return True, f"online_replay_for_closed_session({inc_sess_seq})"
            return False, ""

        prev_uptime = _stored_int(prev_conn.get("uptime_ms"))
        inc_uptime = _stored_int(incoming_conn.get("uptime_ms"))
        if inc_state == "offline" and inc_kind == "lwt" and prev_online and prev_conn.get("kind") == "birth":
            if inc_uptime > 0 and prev_uptime > 0 and inc_uptime < prev_uptime:
                return True, f"legacy_lwt_uptime_older({inc_uptime}<{prev_uptime})"

    return False, ""


def _apply_presence_and_ota_audit_transactional(
    db: firestore.Client,
    device_id: str,
    connection: Dict[str, Any],
) -> Tuple[Optional[str], bool]:
    now_server = firestore.SERVER_TIMESTAMP
    now_epoch = int(time.time())
    doc_ref = db.collection("devices").document(device_id)
    demo_view_ref = doc_ref.collection("demo_view").document("current")
    state = connection.get("state")
    kind = connection.get("kind")
    online_bool: Optional[bool] = (
        True if state == "online" else False if state == "offline" else None
    )

    @firestore.transactional
    def _tx_presence(transaction: firestore.Transaction) -> Tuple[Optional[str], bool]:
        snap = doc_ref.get(transaction=transaction)
        if not snap.exists:
            # v5.30.0 (DEV-GHOST-01): estacao ainda nao cadastrada. Nada e gravado: criar
            # `devices/{id}` aqui (sem dono) travava o cadastro pelo site.
            _log(
                "WARN",
                "presence_unknown_device_ignored",
                incoming_state=state,
                incoming_kind=kind,
            )
            return _UNKNOWN_DEVICE, False
        demo_view_snap = demo_view_ref.get(transaction=transaction)
        dev_data = snap.to_dict() if snap.exists else {}
        prev_online = bool((dev_data or {}).get("online") is True)
        prev_conn = (dev_data or {}).get("connection") or {}
        cur_state = (dev_data or {}).get("state") or {}

        is_stale, stale_reason = _is_incoming_presence_stale(
            prev_online=prev_online,
            prev_conn=prev_conn,
            incoming_conn=connection,
            now_epoch=now_epoch,
        )
        if is_stale:
            _log(
                "WARN",
                "stale_presence_ignored",
                reason=stale_reason,
                incoming_state=state,
                incoming_kind=kind,
                incoming_session_seq=connection.get("session_seq"),
                prev_session_seq=prev_conn.get("session_seq"),
            )
            return None, True

        prev_boot_id = str(prev_conn.get("boot_id") or "").strip()
        new_boot_id = str(connection.get("boot_id") or "").strip()
        prev_sess_seq = _stored_int(prev_conn.get("session_seq"))
        new_sess_seq = _stored_int(connection.get("session_seq"))
        prev_boot_cnt = _stored_int(prev_conn.get("boot_count"))
        new_boot_cnt = _stored_int(connection.get("boot_count"))

        # v5.30.0 (PRES-BIRTH-LOST-01): o primeiro heartbeat de um boot NOVO vale como birth.
        # Exige outro boot_id E contador de boots maior que o gravado: um heartbeat atrasado de um
        # boot velho (contador menor ou ausente) nunca fecha a valvula nem mexe no OTA do boot atual.
        birth_missed = bool(
            state == "online"
            and kind == "heartbeat"
            and new_boot_id
            and prev_boot_id
            and new_boot_id != prev_boot_id
            and prev_boot_cnt > 0
            and new_boot_cnt > prev_boot_cnt
        )
        acts_as_birth = bool(state == "online" and (kind == "birth" or birth_missed))
        if birth_missed:
            _log(
                "WARN",
                "presence_birth_missed_heartbeat_promoted",
                prev_boot_id=prev_boot_id,
                new_boot_id=new_boot_id,
                prev_boot_count=prev_boot_cnt,
                new_boot_count=new_boot_cnt,
            )

        # Leitura antecipada do comando pendente (se necessário) antes de qualquer escrita na transação
        pending_cmd_ref = None
        pending_cmd_data: Dict[str, Any] = {}
        cur_cmd_id = cur_state.get("current_command_id")
        if (
            acts_as_birth
            and cur_state.get("valve_pending") is True
            and isinstance(cur_cmd_id, str)
            and cur_cmd_id
        ):
            pending_cmd_ref = doc_ref.collection("commands").document(cur_cmd_id)
            pending_cmd_snap = pending_cmd_ref.get(transaction=transaction)
            if pending_cmd_snap.exists:
                pending_cmd_data = pending_cmd_snap.to_dict() or {}

        # Preserva lastConnectAt em heartbeats da mesma sessão já online
        conn_to_write = dict(connection)

        is_same_online_session_heartbeat = (
            state == "online"
            and kind == "heartbeat"
            and prev_online
            and bool(new_boot_id)
            and new_boot_id == prev_boot_id
            and (new_sess_seq == 0 or prev_sess_seq == 0 or new_sess_seq == prev_sess_seq)
        )
        if is_same_online_session_heartbeat and prev_conn.get("lastConnectAt") is not None:
            conn_to_write["lastConnectAt"] = prev_conn["lastConnectAt"]

        # v5.31.0 (PRES-NVS-01): contador MENOR que passou pela regra de ordem = reset da NVS aceito.
        # O boot anterior fica aposentado: o `offline` atrasado dele nao derruba o boot novo.
        if prev_boot_id and new_boot_id != prev_boot_id and 0 < new_boot_cnt < prev_boot_cnt:
            conn_to_write["retired_boot_id"] = prev_boot_id
            conn_to_write["retired_boot_count"] = prev_boot_cnt
            conn_to_write["retired_boot_epoch"] = now_epoch

        update_doc: Dict[str, Any] = {
            "connection": conn_to_write,
            "connection_state": state,
            "updated_at": now_server,
        }
        demo_view_updates: Dict[str, Any] = {
            "connection": _sanitize_connection_for_demo_view(conn_to_write, now_server),
            "connection_state": state,
            "updated_at": now_server,
        }
        if online_bool is not None:
            update_doc["online"] = online_bool
            demo_view_updates["online"] = online_bool
        if state == "online":
            update_doc["last_seen_at"] = now_server
            demo_view_updates["last_seen_at"] = now_server

        if acts_as_birth:
            if new_boot_id and prev_boot_id and new_boot_id != prev_boot_id:
                if cur_state.get("valve_open") is True:
                    healed_state = {
                        "valve_open": False,
                        "valve_pending": False,
                        "reservation_expires_epoch": 0,
                        "valve_origin": None,
                        "current_command_id": None,
                        "reserved_epoch": 0,
                        "valve_ends_at": now_server,
                        "confirmation_source": "new_boot_safe_off",
                        "execution_evidence": "awaiting_terminal_ack",
                        "reconciled_command_id": cur_cmd_id,
                    }
                    update_doc["state"] = healed_state
                    demo_view_updates["state"] = healed_state
                    _log(
                        "INFO",
                        "stale_valve_healed_on_new_boot",
                        prev_boot_id=prev_boot_id,
                        new_boot_id=new_boot_id,
                        reconciled_command_id=cur_cmd_id,
                    )
                elif cur_state.get("valve_pending") is True:
                    reserved_ep = _stored_int(cur_state.get("reserved_epoch"))
                    res_exp_ep = _stored_int(cur_state.get("reservation_expires_epoch"))
                    on_exp_ep = _stored_int(pending_cmd_data.get("on_expires_epoch")) or (
                        reserved_ep + COMMAND_TTL_SECONDS if reserved_ep > 0 else 0
                    )
                    if (on_exp_ep > 0 and now_epoch > on_exp_ep) or (res_exp_ep > 0 and now_epoch > res_exp_ep):
                        healed_pending_state = {
                            "valve_open": False,
                            "valve_pending": False,
                            "reservation_expires_epoch": 0,
                            "valve_origin": None,
                            "current_command_id": None,
                            "reserved_epoch": 0,
                            "valve_ends_at": now_server,
                            "confirmation_source": "new_boot_safe_off",
                            "execution_evidence": "awaiting_terminal_ack",
                            "reconciled_command_id": cur_cmd_id,
                        }
                        update_doc["state"] = healed_pending_state
                        demo_view_updates["state"] = healed_pending_state
                        if pending_cmd_ref is not None and pending_cmd_data:
                            transaction.set(
                                pending_cmd_ref,
                                {
                                    "reservation_released_by_off_id": "new_boot_safe_off",
                                    "reservation_released_at": now_server,
                                },
                                merge=True,
                            )
                        _log(
                            "INFO",
                            "expired_pending_valve_healed_on_new_boot",
                            prev_boot_id=prev_boot_id,
                            new_boot_id=new_boot_id,
                            reconciled_command_id=cur_cmd_id,
                        )

        ota_result_status: Optional[str] = None
        reported_fw = str(connection.get("fw") or "").strip().lstrip("vV")

        def _mark_ota_observing(history_ref: Any, cmd_id: str, prev_ver: str) -> None:
            """Firmware novo no ar, particao ainda em observacao: `ota_status.status = "verifying"`."""
            transaction.set(
                history_ref,
                {
                    "type": "ota_verification",
                    "source": "system",
                    "device_id": device_id,
                    "command_id": cmd_id,
                    "status": "started",
                    "result": "pending",
                    "reason": "ota_observing",
                    "message": f"Firmware v{reported_fw} iniciou; observação de estabilidade em andamento",
                    "timestamp": now_server,
                    "updated_at": now_server,
                    "details": {
                        "fw": reported_fw,
                        "part": connection.get("part"),
                        "previous_fw": prev_ver,
                        "boot_id": connection.get("boot_id"),
                        "boot_count": connection.get("boot_count"),
                        "reset_reason": connection.get("reset_reason"),
                    },
                },
                merge=True,
            )
            update_doc["ota_status"] = {
                "in_progress": False,
                "awaiting_reboot": False,
                "status": "verifying",
                "reason": "ota_observing",
                "verifying_fw": reported_fw,
                "verifying_boot_id": connection.get("boot_id"),
                "verifying_since": now_server,
                "updated_at": now_server,
            }
            demo_view_updates["ota_status"] = {
                "in_progress": False,
                "awaiting_reboot": False,
                "status": "verifying",
                "reason": "ota_observing",
                "verifying_fw": reported_fw,
                "updated_at": now_server,
            }

        # Avalia pós-OTA estritamente em eventos 'birth' (nunca em 'heartbeat' pré-reboot).
        # v5.30.0 (PRES-BIRTH-LOST-01): o primeiro heartbeat de um boot novo tambem conta (birth perdido).
        if acts_as_birth and reported_fw and snap.exists:
            ota_status = (dev_data or {}).get("ota_status")
            if not isinstance(ota_status, dict):  # v5.31.0: campo estranho no documento nao derruba
                ota_status = {}
            awaiting = bool(ota_status.get("awaiting_reboot") is True)
            in_prog = bool(ota_status.get("in_progress") is True)
            status_cur = str(ota_status.get("status") or "").lower()
            target_ver = str(ota_status.get("target_version") or "").strip().lstrip("vV")
            prev_ver = str(ota_status.get("previous_version") or "").strip().lstrip("vV")
            ota_origin_boot_id = str(ota_status.get("origin_boot_id") or "").strip()
            cmd_id = str(ota_status.get("last_command_id") or "ota-boot")
            expires_ep = _stored_int(ota_status.get("expires_epoch"))
            started_ep = _stored_int(ota_status.get("started_epoch"))
            deadline_ep = expires_ep if expires_ep > 0 else (started_ep + OTA_LOCK_TTL_SECONDS)

            evaluated_by_state = bool(
                target_ver
                and (
                    awaiting
                    or status_cur == "rebooting"
                    or status_cur == "verifying"
                    or (status_cur == "started" and in_prog and now_epoch <= deadline_ep)
                )
            )
            # v5.31.0 (OTA-STATUS-01): estacao ja na versao alvo de um pedido aberto e prova positiva,
            # mesmo que o ACK `done` nao tenha chegado (estado ainda `received`/`pending`).
            proven_by_fw = _ota_result_proven_by_fw(ota_status, reported_fw, now_epoch)
            should_evaluate_ota = bool(evaluated_by_state or proven_by_fw)
            if proven_by_fw and not evaluated_by_state:
                _log(
                    "INFO",
                    "ota_result_recovered_from_presence",
                    command_id=cmd_id,
                    presence_kind=kind,
                    ota_status_cur=status_cur,
                    reported_fw=reported_fw,
                )

            if should_evaluate_ota:
                history_ref = doc_ref.collection("history").document(f"ota-boot-{cmd_id}")
                if reported_fw == target_ver and connection.get("ota_pending_verify") is not False:
                    # v5.28.0: firmware novo subiu, mas a particao ainda esta em observacao (reversivel).
                    # v5.31.0 (OTA-STATUS-01, nota L12): sem o campo tambem e "em observacao"; so o
                    # `ota_pending_verify=false` explicito confirma.
                    _mark_ota_observing(history_ref, cmd_id, prev_ver)
                    ota_result_status = "verifying"
                elif reported_fw == target_ver:
                    msg = f"Boot confirmado no novo firmware v{reported_fw} (Self-Test aprovado)"
                    transaction.set(
                        history_ref,
                        {
                            "type": "ota_verification",
                            "source": "system",
                            "device_id": device_id,
                            "command_id": cmd_id,
                            "status": "done",
                            "result": "success",
                            "reason": "ota_updated",
                            "message": msg,
                            "timestamp": now_server,
                            "updated_at": now_server,
                            "details": {
                                "fw": reported_fw,
                                "part": connection.get("part"),
                                "previous_fw": prev_ver,
                                "boot_id": connection.get("boot_id"),
                                "boot_count": connection.get("boot_count"),
                                "reset_reason": connection.get("reset_reason"),
                            },
                        },
                        merge=True,
                    )
                    update_doc["ota_status"] = {
                        "in_progress": False,
                        "awaiting_reboot": False,
                        "status": "verified_online",
                        "reason": "ota_updated",
                        "verified_fw": reported_fw,
                        "verified_boot_id": connection.get("boot_id"),
                        "verified_at": now_server,
                        "updated_at": now_server,
                    }
                    demo_view_updates["ota_status"] = {
                        "in_progress": False,
                        "awaiting_reboot": False,
                        "status": "verified_online",
                        "reason": "ota_updated",
                        "verified_fw": reported_fw,
                        "updated_at": now_server,
                    }
                    ota_result_status = "verified_online"
                else:
                    # Proteção contra falso rollback (OTA-1): reconexão MQTT no mesmo boot
                    is_same_boot_reconnect = bool(
                        new_boot_id
                        and (
                            (ota_origin_boot_id and new_boot_id == ota_origin_boot_id)
                            or (prev_boot_id and new_boot_id == prev_boot_id)
                        )
                    )
                    if is_same_boot_reconnect:
                        _log(
                            "INFO",
                            "ota_birth_same_boot_skipped_evaluation",
                            command_id=cmd_id,
                            boot_id=new_boot_id,
                            session_seq=new_sess_seq,
                            reported_fw=reported_fw,
                            target_fw=target_ver,
                            ota_status_cur=status_cur,
                        )
                    else:
                        msg = (
                            f"Alerta de Auto-Rollback: a estação reiniciou na versão v{reported_fw} "
                            f"(falha ao validar v{target_ver})"
                        )
                        transaction.set(
                            history_ref,
                            {
                                "type": "error",
                                "source": "system",
                                "device_id": device_id,
                                "command_id": cmd_id,
                                "status": "failed",
                                "result": "failed",
                                "reason": "ota_rollback",
                                "message": msg,
                                "timestamp": now_server,
                                "updated_at": now_server,
                                "details": {
                                    "fw_after_boot": reported_fw,
                                    "part": connection.get("part"),
                                    "failed_target_fw": target_ver,
                                    "boot_id": connection.get("boot_id"),
                                    "reset_reason": connection.get("reset_reason"),
                                },
                            },
                            merge=True,
                        )
                        update_doc["ota_status"] = {
                            "in_progress": False,
                            "awaiting_reboot": False,
                            "status": "rolled_back",
                            "reason": "ota_rollback",
                            "verified_fw": reported_fw,
                            "updated_at": now_server,
                        }
                        demo_view_updates["ota_status"] = {
                            "in_progress": False,
                            "awaiting_reboot": False,
                            "status": "rolled_back",
                            "reason": "ota_rollback",
                            "verified_fw": reported_fw,
                            "updated_at": now_server,
                        }
                        ota_result_status = "rolled_back"

        # v5.28.0: promocao "verifying" -> "verified_online" quando o MESMO boot avisa que a
        # particao foi aprovada (presenca nao-birth com ota_pending_verify=false).
        # v5.31.0 (OTA-STATUS-01): a presenca nao-birth na versao alvo de um pedido ainda aberto
        # (o `done` chegou depois do `birth`, ou se perdeu) tambem fecha o OTA: "em observacao"
        # enquanto a estacao nao aprova, "confirmado" quando ela manda ota_pending_verify=false.
        elif state == "online" and not acts_as_birth and reported_fw and snap.exists:
            ota_status = (dev_data or {}).get("ota_status")
            if not isinstance(ota_status, dict):  # v5.31.0: campo estranho no documento nao derruba
                ota_status = {}
            status_cur = str(ota_status.get("status") or "").lower()
            target_ver = str(ota_status.get("target_version") or "").strip().lstrip("vV")
            prev_ver = str(ota_status.get("previous_version") or "").strip().lstrip("vV")
            verifying_boot = str(ota_status.get("verifying_boot_id") or "").strip()
            cmd_id = str(ota_status.get("last_command_id") or "ota-boot")
            pending_flag = connection.get("ota_pending_verify")
            proven_by_fw = _ota_result_proven_by_fw(ota_status, reported_fw, now_epoch)
            if proven_by_fw:
                _log(
                    "INFO",
                    "ota_result_recovered_from_presence",
                    command_id=cmd_id,
                    presence_kind=kind,
                    ota_status_cur=status_cur,
                    reported_fw=reported_fw,
                )
            if proven_by_fw and pending_flag is not False:
                _mark_ota_observing(
                    doc_ref.collection("history").document(f"ota-boot-{cmd_id}"), cmd_id, prev_ver
                )
                ota_result_status = "verifying"
            elif (
                pending_flag is False
                and target_ver
                and reported_fw == target_ver
                and status_cur not in ("verified_online", "rolled_back", "failed")
                and (
                    proven_by_fw
                    or (
                        (status_cur == "verifying" or bool(verifying_boot))
                        and (not verifying_boot or verifying_boot == new_boot_id)
                    )
                )
            ):
                history_ref = doc_ref.collection("history").document(f"ota-boot-{cmd_id}")
                msg = (
                    f"Boot confirmado no novo firmware v{reported_fw} "
                    f"(Self-Test aprovado após observação de estabilidade)"
                )
                transaction.set(
                    history_ref,
                    {
                        "type": "ota_verification",
                        "source": "system",
                        "device_id": device_id,
                        "command_id": cmd_id,
                        "status": "done",
                        "result": "success",
                        "reason": "ota_updated",
                        "message": msg,
                        "timestamp": now_server,
                        "updated_at": now_server,
                        "details": {
                            "fw": reported_fw,
                            "part": connection.get("part"),
                            "previous_fw": prev_ver,
                            "boot_id": connection.get("boot_id"),
                            "boot_count": connection.get("boot_count"),
                            "uptime_ms": connection.get("uptime_ms"),
                        },
                    },
                    merge=True,
                )
                update_doc["ota_status"] = {
                    "in_progress": False,
                    "awaiting_reboot": False,
                    "status": "verified_online",
                    "reason": "ota_updated",
                    "verified_fw": reported_fw,
                    "verified_boot_id": connection.get("boot_id"),
                    "verified_at": now_server,
                    "updated_at": now_server,
                }
                demo_view_updates["ota_status"] = {
                    "in_progress": False,
                    "awaiting_reboot": False,
                    "status": "verified_online",
                    "reason": "ota_updated",
                    "verified_fw": reported_fw,
                    "updated_at": now_server,
                }
                ota_result_status = "verified_online"

        transaction.set(doc_ref, update_doc, merge=True)
        if demo_view_snap.exists:
            transaction.set(demo_view_ref, demo_view_updates, merge=True)
        return ota_result_status, False

    tx = db.transaction()
    return _tx_presence(tx)


def _env_int(name: str, default: int, min_value: int = 0) -> int:
    try:
        return max(min_value, int(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


# v5.29.0 (PRES-01): novas tentativas da transacao em disputa (0 desliga)
PRES_TX_CONTENTION_RETRIES = _env_int("PRES_TX_CONTENTION_RETRIES", 3, min_value=0)


def _is_contention_error(exc: BaseException) -> bool:
    """PRES-01: erro de disputa de transacao do Firestore (Aborted/Conflict, HTTP 409)."""
    if type(exc).__name__ in ("Aborted", "Conflict"):
        return True
    code = getattr(exc, "code", None)
    if getattr(code, "value", code) == 409:
        return True
    return "contention" in str(exc).lower()


def _apply_presence_with_contention_retry(**kwargs: Any) -> Tuple[Optional[str], bool]:
    """PRES-01: repete a transacao inteira so em disputa (409), com espera curta e aleatoria."""
    attempt = 0
    while True:
        try:
            return _apply_presence_and_ota_audit_transactional(**kwargs)
        except Exception as exc:
            if not _is_contention_error(exc) or attempt >= PRES_TX_CONTENTION_RETRIES:
                raise
            delay = min(1.0, 0.12 * (2 ** attempt)) * (0.5 + random.random())
            attempt += 1
            _log("WARN", "presence_tx_contention_retry", attempt=attempt,
                 delay_ms=int(delay * 1000), error_type=type(exc).__name__)
            time.sleep(delay)


def _handle_warmup() -> Dict[str, Any]:
    """v5.30.0: aquecimento. Deixa o cliente do Firestore pronto; nao le nem grava documento nenhum."""
    t0 = time.perf_counter()
    try:
        fs_state = "ok" if _get_firestore_client() is not None else "sem_cliente"
    except Exception as exc:  # nunca falha o aquecimento
        fs_state = "erro:" + type(exc).__name__
    return {
        "warmup": "ok",
        "firestore": fs_state,
        "version": "5.31.0",
        "ms": int((time.perf_counter() - t0) * 1000),
    }


def lambda_handler(event: Any, context: Any) -> Dict[str, Any]:
    request_id = getattr(context, "aws_request_id", "n/a")
    _current_request_id.set(request_id)
    _request_start_ns.set(time.perf_counter_ns())
    _current_device_id.set(None)

    # v5.30.0: aquecimento so para evento que NAO veio da regra do IoT (sem `topic_device_id`)
    if isinstance(event, dict) and event.get("agrosmart_warmup") is True and "topic_device_id" not in event:
        return _handle_warmup()

    try:
        trusted_device_id, origin_err = _extract_trusted_presence_origin(event)
        if origin_err or not trusted_device_id:
            _log(
                "ERROR",
                "presence_untrusted_origin_blocked",
                reason=origin_err or "invalid_origin",
                event_keys=sorted(event.keys())[:20] if isinstance(event, dict) else [],
            )
            return {"ok": False, "error": origin_err or "invalid_origin"}

        _current_device_id.set(trusted_device_id)

        try:
            device_id, connection = _normalize_presence(event, trusted_device_id)
        except ValueError as val_err:
            _log("ERROR", "presence_validation_failed", error=str(val_err))
            return {"ok": False, "error": str(val_err)}

        state = connection.get("state")
        if not state:
            _log("WARN", "presence_missing_state")
            return {"ok": False, "error": "missing_state"}

        db = _get_firestore_client()
        t0_tx = time.perf_counter()
        ota_post_boot_status, stale_ignored = _apply_presence_with_contention_retry(
            db=db,
            device_id=device_id,
            connection=connection,
        )
        tx_ms = round((time.perf_counter() - t0_tx) * 1000.0, 2)

        if ota_post_boot_status == _UNKNOWN_DEVICE:
            # v5.30.0 (DEV-GHOST-01): nada foi gravado; o aviso ja saiu dentro da transacao.
            return {
                "ok": False,
                "error": _UNKNOWN_DEVICE,
                "device_id": device_id,
                "state": state,
                "request_id": request_id,
            }

        _log(
            "INFO",
            "presence_updated_transactional",
            state=state,
            kind=connection.get("kind"),
            fw=connection.get("fw"),
            part=connection.get("part"),
            boot_count=connection.get("boot_count"),
            session_seq=connection.get("session_seq"),
            stale_presence_ignored=stale_ignored,
            ota_post_boot_status=ota_post_boot_status,
            tx_latency_ms=tx_ms,
        )

        return {
            "ok": True,
            "device_id": device_id,
            "state": state,
            "kind": connection.get("kind"),
            "fw": connection.get("fw"),
            "part": connection.get("part"),
            "stale_presence_ignored": stale_ignored,
            "ota_verification": ota_post_boot_status,
            "request_id": request_id,
        }

    except Exception as e:
        _log("ERROR", "presence_handler_failed", error_type=type(e).__name__, error=str(e))
        raise