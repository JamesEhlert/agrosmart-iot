"""
=====================================================================================
ARQUIVO: tests/test_sendcommand_v5_29_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-11-22T01:21:00Z (UTC)
PROPÓSITO: Testes unitários offline (pytest, sem rede) para AgroSmart_V5_SendCommand
           v5.29.0 cobrindo A1, A2, M1, M2 e B1.
=====================================================================================
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import types
from pathlib import Path
from typing import Any, Dict

import pytest


# =====================================================================================
# STUBS DE DEPENDÊNCIAS CLOUD (ANTES DO IMPORT DO MÓDULO)
# =====================================================================================
class _StubClientError(Exception):
    def __init__(self, error_response: Dict[str, Any], operation_name: str = "Op") -> None:
        super().__init__(str(error_response))
        self.response = error_response
        self.operation_name = operation_name


class _StubBotoConfig:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


class _StubAwsClient:
    def __init__(self, service_name: str) -> None:
        self.service_name = service_name

    def publish(self, **kwargs: Any) -> Dict[str, Any]:
        return {"ok": True}

    def update_item(self, **kwargs: Any) -> Dict[str, Any]:
        return {}

    def head_object(self, **kwargs: Any) -> Dict[str, Any]:
        return {"Metadata": {}, "ContentLength": 0}

    def generate_presigned_url(self, *args: Any, **kwargs: Any) -> str:
        return "https://example.invalid/firmware.bin"

    def get_parameter(self, **kwargs: Any) -> Dict[str, Any]:
        return {"Parameter": {"Value": "{}"}}


def _install_cloud_stubs() -> None:
    botocore_mod = types.ModuleType("botocore")
    botocore_cfg_mod = types.ModuleType("botocore.config")
    botocore_exc_mod = types.ModuleType("botocore.exceptions")
    botocore_cfg_mod.Config = _StubBotoConfig
    botocore_exc_mod.ClientError = _StubClientError
    botocore_mod.config = botocore_cfg_mod
    botocore_mod.exceptions = botocore_exc_mod

    boto3_mod = types.ModuleType("boto3")
    boto3_mod.client = lambda service_name, **kwargs: _StubAwsClient(service_name)

    fb_mod = types.ModuleType("firebase_admin")
    fb_auth_mod = types.ModuleType("firebase_admin.auth")
    fb_cred_mod = types.ModuleType("firebase_admin.credentials")
    fb_fs_mod = types.ModuleType("firebase_admin.firestore")
    fb_fs_mod.SERVER_TIMESTAMP = object()
    fb_fs_mod.client = lambda: None
    fb_mod._apps = []
    fb_mod.auth = fb_auth_mod
    fb_mod.credentials = fb_cred_mod
    fb_mod.firestore = fb_fs_mod

    google_mod = types.ModuleType("google")
    google_cloud_mod = types.ModuleType("google.cloud")
    gcf_fs_mod = types.ModuleType("google.cloud.firestore")
    gcf_fs_mod.DELETE_FIELD = object()
    gcf_fs_mod.transactional = lambda fn: fn
    google_cloud_mod.firestore = gcf_fs_mod
    google_mod.cloud = google_cloud_mod

    sys.modules["botocore"] = botocore_mod
    sys.modules["botocore.config"] = botocore_cfg_mod
    sys.modules["botocore.exceptions"] = botocore_exc_mod
    sys.modules["boto3"] = boto3_mod
    sys.modules["firebase_admin"] = fb_mod
    sys.modules["firebase_admin.auth"] = fb_auth_mod
    sys.modules["firebase_admin.credentials"] = fb_cred_mod
    sys.modules["firebase_admin.firestore"] = fb_fs_mod
    sys.modules["google"] = google_mod
    sys.modules["google.cloud"] = google_cloud_mod
    sys.modules["google.cloud.firestore"] = gcf_fs_mod


_install_cloud_stubs()

from _caminhos import lambda_path  # noqa: E402

_MODULE_PATH = lambda_path("AgroSmart_V5_SendCommand", "AgroSmart_V5_SendCommand.py")
_SPEC = importlib.util.spec_from_file_location("agrosmart_sendcommand_v5_29_0", _MODULE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
sc = importlib.util.module_from_spec(_SPEC)
sys.modules["agrosmart_sendcommand_v5_29_0"] = sc
_SPEC.loader.exec_module(sc)


# =====================================================================================
# A1 — PREFIXOS RESERVADOS, DERIVAÇÃO DO ID DEMO E AUTORIA
# =====================================================================================
@pytest.mark.parametrize(
    "bad_cmd_id",
    [
        "sched-abcdef1234567890",
        "SCHED-upper",
        "demo-123456",
        "DeMo-mixed",
        "man-0011223344556677",
        "MAN-UPPER",
        "ota-boot-123",
        "OTA-BOOT-xyz",
        "overflow-cmd",
        "OVERFLOW-test",
    ],
)
def test_a1_reserved_client_command_prefixes_rejected(bad_cmd_id: str) -> None:
    assert sc._has_reserved_client_cmd_prefix(bad_cmd_id) is True
    event = {
        "httpMethod": "POST",
        "headers": {},
        "requestContext": {
            "authorizer": {"uid": "owner-uid-1", "is_demo": "false", "auth_mode": "firebase_jwt"}
        },
    }
    body = {
        "device_id": "ESP32-AgroSmart-Station-V5",
        "action": "on",
        "duration": 60,
        "command_id": bad_cmd_id,
    }
    with pytest.raises(ValueError, match=r"command_id usa prefixo reservado pelo servidor\."):
        sc.validate_and_build_command(body, event)


@pytest.mark.parametrize(
    "allowed_cmd_id",
    [
        "app-1763700000000-123456",
        "cfg-1763700000000-654321",
        "ota-1763700000000-999999",
        "cmd-custom-01",
    ],
)
def test_a1_legitimate_client_prefixes_allowed(allowed_cmd_id: str) -> None:
    assert sc._has_reserved_client_cmd_prefix(allowed_cmd_id) is False


def test_a1_idempotency_key_still_generates_man_prefix_for_owner() -> None:
    event = {
        "httpMethod": "POST",
        "headers": {"Idempotency-Key": "client-retry-key-42"},
        "requestContext": {
            "authorizer": {"uid": "owner-uid-1", "is_demo": "false", "auth_mode": "firebase_jwt"}
        },
    }
    body = {"device_id": "ESP32-AgroSmart-Station-V5", "action": "on", "duration": 120}
    payload = sc.validate_and_build_command(body, event)
    assert payload["command_id"].startswith("man-")
    assert len(payload["command_id"]) <= 47
    assert re.fullmatch(r"^[A-Za-z0-9:_-]{1,47}$", payload["command_id"])


def test_a1_demo_command_id_deterministic_length_and_regex() -> None:
    sid = "dsid-0123456789abcdef01234567"
    dev = "ESP32-AgroSmart-Station-V5"
    client_key = "app-1763700000000-555555"

    derived_1 = sc._derive_demo_command_id(sid, dev, client_key)
    derived_2 = sc._derive_demo_command_id(sid, dev, client_key)
    derived_other_sid = sc._derive_demo_command_id("dsid-ffffffffffffffffffffffff", dev, client_key)

    assert derived_1 == derived_2
    assert derived_1 != derived_other_sid
    assert derived_1.startswith("demo-")
    assert len(derived_1) == 29
    assert len(derived_1) <= 47
    assert sc.COMMAND_ID_RE.fullmatch(derived_1) is not None

    event = {
        "httpMethod": "POST",
        "headers": {},
        "requestContext": {
            "authorizer": {
                "uid": "demo-uid-1",
                "is_demo": "true",
                "demo_sid": sid,
                "demo_device_id": dev,
                "auth_mode": "firebase_jwt",
            }
        },
    }
    body = {"device_id": dev, "action": "on", "duration": 60, "command_id": client_key}
    payload = sc.validate_and_build_command(body, event)
    assert payload["command_id"] == derived_1


def test_a1_command_authorship_checks() -> None:
    sid_a = "dsid-aaaaaaaaaaaaaaaaaaaaaaaa"
    sid_b = "dsid-bbbbbbbbbbbbbbbbbbbbbbbb"

    owner_doc = {"requested_by": sc._build_requested_by("owner-1", is_demo=False)}
    demo_doc = {"requested_by": sc._build_requested_by("demo-1", is_demo=True, demo_sid=sid_a)}
    legacy_doc = {"action": "on"}

    assert sc._is_same_command_author(owner_doc, "owner-1", False) is True
    assert sc._is_same_command_author(owner_doc, "owner-2", False) is False
    assert sc._is_same_command_author(owner_doc, "demo-1", True, sid_a) is False

    assert sc._is_same_command_author(demo_doc, "demo-1", True, sid_a) is True
    assert sc._is_same_command_author(demo_doc, "demo-1", True, sid_b) is False
    assert sc._is_same_command_author(demo_doc, "owner-1", False) is False

    # Documento legado sem requested_by deve retornar False (conflict_foreign)
    assert sc._is_same_command_author(legacy_doc, "owner-1", False) is False
    assert sc._is_same_command_author(legacy_doc, "demo-1", True, sid_a) is False


# =====================================================================================
# A2 — LIMITES DA SESSÃO DEMO (_evaluate_demo_on_limits)
# =====================================================================================
def test_a2_evaluate_demo_on_limits_duration_cooldown_quota_and_exact_boundaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sc, "DEMO_MAX_ON_DURATION_SEC", 300)
    monkeypatch.setattr(sc, "DEMO_ON_COOLDOWN_SEC", 60)
    monkeypatch.setattr(sc, "DEMO_MAX_ON_SECONDS_PER_SESSION", 1800)

    now = 1_800_000_000

    # Limite exato de duração (300 s permitido; 301 s bloqueado)
    assert sc._evaluate_demo_on_limits({}, 300, now) == (True, None, None)
    assert sc._evaluate_demo_on_limits({}, 301, now) == (False, "demo_duration_limit", None)

    # Cooldown: 59 s após último ON -> bloqueia com retry_after=1; 60 s exatos -> permitido
    auth_cd = {"demo_last_on_epoch": now - 59, "demo_on_seconds_used": 60}
    assert sc._evaluate_demo_on_limits(auth_cd, 60, now) == (False, "demo_cooldown", 1)

    auth_cd_exact = {"demo_last_on_epoch": now - 60, "demo_on_seconds_used": 60}
    assert sc._evaluate_demo_on_limits(auth_cd_exact, 60, now) == (True, None, None)

    # Cota por sessão: 1500 + 300 == 1800 -> permitido; 1501 + 300 == 1801 -> bloqueado
    auth_quota_exact = {"demo_last_on_epoch": now - 120, "demo_on_seconds_used": 1500}
    assert sc._evaluate_demo_on_limits(auth_quota_exact, 300, now) == (True, None, None)

    auth_quota_over = {"demo_last_on_epoch": now - 120, "demo_on_seconds_used": 1501}
    assert sc._evaluate_demo_on_limits(auth_quota_over, 300, now) == (
        False,
        "demo_quota_exhausted",
        None,
    )


# =====================================================================================
# M1 — LOCKOUT TEMPORÁRIO EM JANELA FIXA E RATE LIMIT ATÔMICO POR IP
# =====================================================================================
def test_m1_claim_lock_and_fixed_window_failure_transitions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sc, "DEMO_FAIL_WINDOW_SEC", 900)
    monkeypatch.setattr(sc, "MAX_DEMO_FAILED_ATTEMPTS", 30)
    monkeypatch.setattr(sc, "DEMO_LOCK_SEC", 600)

    t0 = 1_800_000_000

    # Primeira falha abre janela fixa em t0
    s1 = sc._next_claim_failure_state({}, t0)
    assert s1 == {
        "fail_window_start_epoch": t0,
        "failed_attempts": 1,
        "locked_until_epoch": 0,
        "last_failed_epoch": t0,
    }
    assert sc._evaluate_claim_lock(s1, t0) is False

    # Falha após 500 s dentro da janela fixa de 900 s mantém fail_window_start_epoch=t0
    s2 = sc._next_claim_failure_state(s1, t0 + 500)
    assert s2["fail_window_start_epoch"] == t0
    assert s2["failed_attempts"] == 2
    assert s2["locked_until_epoch"] == 0

    # Falha após 900 s exatos inicia nova janela fixa
    s_reset = sc._next_claim_failure_state(s2, t0 + 900)
    assert s_reset["fail_window_start_epoch"] == t0 + 900
    assert s_reset["failed_attempts"] == 1
    assert s_reset["locked_until_epoch"] == 0

    # 30ª falha dentro da janela fixa dispara lock de 600 s e zera contador (sem destruir passe)
    near_limit = {
        "fail_window_start_epoch": t0,
        "failed_attempts": 29,
        "locked_until_epoch": 0,
        "token_hash": "deadbeef" * 8,
    }
    locked_state = sc._next_claim_failure_state(near_limit, t0 + 100)
    assert locked_state == {
        "fail_window_start_epoch": 0,
        "failed_attempts": 0,
        "locked_until_epoch": t0 + 100 + 600,
        "last_failed_epoch": t0 + 100,
    }
    assert "token_hash" not in locked_state

    # Durante o lock (até locked_until - 1) -> True; na expiração exata (locked_until) -> False
    assert sc._evaluate_claim_lock(locked_state, t0 + 100) is True
    assert sc._evaluate_claim_lock(locked_state, t0 + 699) is True
    assert sc._evaluate_claim_lock(locked_state, t0 + 700) is False


def test_m1_consume_ip_claim_attempt_atomic_and_ram_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sc, "RATE_LIMIT_TABLE", "AgroSmart_RateLimit_V5")
    monkeypatch.setattr(sc, "MAX_IP_CLAIM_ATTEMPTS_PER_MIN", 2)
    sc._ip_claim_attempt_tracker.clear()

    calls = {"n": 0}

    class _FakeDdb:
        def update_item(self, **kwargs: Any) -> Dict[str, Any]:
            assert "ConditionExpression" in kwargs
            assert "attempt_count" in kwargs["UpdateExpression"]
            calls["n"] += 1
            if calls["n"] > 2:
                raise _StubClientError(
                    {"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem"
                )
            return {}

    monkeypatch.setattr(sc, "ddb_client", _FakeDdb())
    assert sc._consume_ip_claim_attempt("203.0.113.10") is True
    assert sc._consume_ip_claim_attempt("203.0.113.10") is True
    assert sc._consume_ip_claim_attempt("203.0.113.10") is False

    # Fallback para RAM em erro inesperado do DynamoDB
    class _FailingDdb:
        def update_item(self, **kwargs: Any) -> Dict[str, Any]:
            raise RuntimeError("ddb down")

    monkeypatch.setattr(sc, "ddb_client", _FailingDdb())
    sc._ip_claim_attempt_tracker.clear()
    assert sc._consume_ip_claim_attempt("203.0.113.20") is True
    assert sc._consume_ip_claim_attempt("203.0.113.20") is True
    assert sc._consume_ip_claim_attempt("203.0.113.20") is False


# =====================================================================================
# B1 — parse_json_body COM body=None EM EVENTO HTTP VS INVOCAÇÃO DIRETA
# =====================================================================================
def test_b1_parse_json_body_http_none_raises_and_direct_invocation_preserved() -> None:
    http_event_v1 = {"httpMethod": "POST", "body": None}
    http_event_v2 = {"requestContext": {"http": {"method": "POST"}}, "body": None}
    http_event_missing_body = {"httpMethod": "POST"}

    with pytest.raises(ValueError, match="Body vazio"):
        sc.parse_json_body(http_event_v1)

    with pytest.raises(ValueError, match="Body vazio"):
        sc.parse_json_body(http_event_v2)

    with pytest.raises(ValueError, match="Body vazio"):
        sc.parse_json_body(http_event_missing_body)

    direct_admin_event = {
        "admin_action": "publish_ota_release",
        "version": "5.23.2",
        "device_id": "ESP32-AgroSmart-Station-V5",
    }
    assert sc.parse_json_body(direct_admin_event) == direct_admin_event


# =====================================================================================
# M2 — REMOÇÃO DE "topics" NAS RESPOSTAS HTTP (SUCESSO E IDEMPOTENT)
# =====================================================================================
def test_m2_http_responses_omit_topics_and_keep_command_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    event = {
        "httpMethod": "POST",
        "headers": {"origin": "https://agrosmart-v5.web.app"},
        "requestContext": {
            "authorizer": {"uid": "owner-uid-1", "is_demo": "false", "auth_mode": "firebase_jwt"}
        },
        "body": json.dumps(
            {
                "device_id": "ESP32-AgroSmart-Station-V5",
                "action": "on",
                "duration": 60,
                "command_id": "app-1763700000000-111111",
            }
        ),
    }

    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", lambda topic, mqtt_json_str: 5.0)

    # 1. Sucesso (created)
    monkeypatch.setattr(
        sc,
        "_execute_atomic_command_reservation",
        lambda **kwargs: ("proceed", "created", None, 1_800_000_000, 1_800_000_120, None),
    )
    resp_ok = sc.lambda_handler(event, None)
    body_ok = json.loads(resp_ok["body"])
    assert resp_ok["statusCode"] == 200
    assert body_ok["command_id"] == "app-1763700000000-111111"
    assert "topics" not in body_ok

    # 2. Idempotent
    monkeypatch.setattr(
        sc,
        "_execute_atomic_command_reservation",
        lambda **kwargs: ("idempotent", "started", None, 1_800_000_000, 1_800_000_120, None),
    )
    resp_idem = sc.lambda_handler(event, None)
    body_idem = json.loads(resp_idem["body"])
    assert resp_idem["statusCode"] == 200
    assert body_idem["command_id"] == "app-1763700000000-111111"
    assert "topics" not in body_idem