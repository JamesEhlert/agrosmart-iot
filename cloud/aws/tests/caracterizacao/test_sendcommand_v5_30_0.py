"""
=====================================================================================
ARQUIVO: tests/test_sendcommand_v5_30_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA DE CRIACAO: 2026-11-22T04:37:00Z (UTC)
ULTIMA ATT: 2026-11-22T18:25:00Z (UTC)
VERSAO: v5.31.0 (Ajuste intencional Fase 1C — bloqueio generico para anonimo)
PROPÓSITO: Testes unitários offline (pytest, sem rede) para AgroSmart_V5_SendCommand:
           códigos reason/retry_after_sec nos limites Demo, locked_until_epoch
           espelhado em demo_summary (somente titular), teto de DEMO_MAX_PASS_MINUTES
           em 1440 e hash seguro em _safe_demo_sid_prefix.
CHANGELOG:
- v5.31.0 (Fase 1C — Risco 4): Ajustado o teste de bloqueio do resgate para validar
  que o HTTP 403 anônimo omite `reason` e `locked_until_epoch`, mantendo intactas as
  asserções de espelhamento e zeragem de `demo_summary.locked_until_epoch` no Firestore.
=====================================================================================
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
import types
from pathlib import Path
from typing import Any, Dict, Optional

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


def _install_stubs() -> None:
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
    fb_auth_mod.create_custom_token = lambda uid, developer_claims=None: b"stub-custom-token"
    fb_cred_mod = types.ModuleType("firebase_admin.credentials")
    fb_fs_mod = types.ModuleType("firebase_admin.firestore")
    fb_fs_mod.SERVER_TIMESTAMP = "__SERVER_TIMESTAMP__"
    fb_fs_mod.client = lambda: None
    fb_mod._apps = []
    fb_mod.auth = fb_auth_mod
    fb_mod.credentials = fb_cred_mod
    fb_mod.firestore = fb_fs_mod

    google_mod = types.ModuleType("google")
    google_cloud_mod = types.ModuleType("google.cloud")
    gcf_fs_mod = types.ModuleType("google.cloud.firestore")
    gcf_fs_mod.DELETE_FIELD = "__DELETE_FIELD__"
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


_install_stubs()

from _caminhos import lambda_path  # noqa: E402

_MODULE_PATH = lambda_path("AgroSmart_V5_SendCommand", "AgroSmart_V5_SendCommand.py")


def _load_sendcommand_module(module_name: str = "agrosmart_sendcommand_v5_30_0") -> Any:
    spec = importlib.util.spec_from_file_location(module_name, _MODULE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


sc = _load_sendcommand_module()


# =====================================================================================
# FIRESTORE FAKE EM MEMÓRIA (SUPORTA NOTAÇÃO PONTUADA EM transaction.update)
# =====================================================================================
def _apply_dotted_update(target: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(target)
    for k, v in patch.items():
        if "." in k:
            parts = k.split(".")
            cur = out
            for part in parts[:-1]:
                if not isinstance(cur.get(part), dict):
                    cur[part] = {}
                cur = cur[part]
            if v == sc.gcf_firestore.DELETE_FIELD:
                cur.pop(parts[-1], None)
            else:
                cur[parts[-1]] = copy.deepcopy(v)
        else:
            if v == sc.gcf_firestore.DELETE_FIELD:
                out.pop(k, None)
            else:
                out[k] = copy.deepcopy(v)
    return out


class _FakeSnap:
    def __init__(self, ref: "_FakeDocRef", data: Optional[Dict[str, Any]]) -> None:
        self.reference = ref
        self.id = ref.id
        self._data = copy.deepcopy(data) if data is not None else None

    @property
    def exists(self) -> bool:
        return self._data is not None

    def to_dict(self) -> Optional[Dict[str, Any]]:
        return copy.deepcopy(self._data) if self._data is not None else None


class _FakeTransaction:
    def __init__(self, db: "_FakeFirestore") -> None:
        self._db = db

    def set(self, doc_ref: "_FakeDocRef", data: Dict[str, Any], merge: bool = False) -> None:
        if merge and doc_ref.path in self._db.docs:
            self._db.docs[doc_ref.path] = _apply_dotted_update(self._db.docs[doc_ref.path], data)
        else:
            self._db.docs[doc_ref.path] = copy.deepcopy(data)

    def update(self, doc_ref: "_FakeDocRef", data: Dict[str, Any]) -> None:
        base = self._db.docs.get(doc_ref.path, {})
        self._db.docs[doc_ref.path] = _apply_dotted_update(base, data)


class _FakeQuery:
    def where(self, *args: Any, **kwargs: Any) -> "_FakeQuery":
        return self

    def limit(self, n: int) -> "_FakeQuery":
        return self

    def stream(self) -> list:
        return []


class _FakeDocRef:
    def __init__(self, db: "_FakeFirestore", path: str) -> None:
        self._db = db
        self.path = path
        self.id = path.split("/")[-1]

    def collection(self, name: str) -> "_FakeColRef":
        return _FakeColRef(self._db, f"{self.path}/{name}")

    def get(self, transaction: Optional[_FakeTransaction] = None) -> _FakeSnap:
        return _FakeSnap(self, self._db.docs.get(self.path))

    def set(self, data: Dict[str, Any], merge: bool = False) -> None:
        if merge and self.path in self._db.docs:
            self._db.docs[self.path] = _apply_dotted_update(self._db.docs[self.path], data)
        else:
            self._db.docs[self.path] = copy.deepcopy(data)


class _FakeColRef:
    def __init__(self, db: "_FakeFirestore", path: str) -> None:
        self._db = db
        self.path = path

    def document(self, doc_id: str) -> _FakeDocRef:
        return _FakeDocRef(self._db, f"{self.path}/{doc_id}")

    def where(self, *args: Any, **kwargs: Any) -> _FakeQuery:
        return _FakeQuery()


class _FakeFirestore:
    def __init__(self, initial_docs: Dict[str, Dict[str, Any]]) -> None:
        self.docs: Dict[str, Dict[str, Any]] = copy.deepcopy(initial_docs)

    def collection(self, name: str) -> _FakeColRef:
        return _FakeColRef(self, name)

    def transaction(self) -> _FakeTransaction:
        return _FakeTransaction(self)


def _demo_command_event(duration: int) -> Dict[str, Any]:
    return {
        "httpMethod": "POST",
        "headers": {"origin": "https://agrosmart-v5.web.app"},
        "requestContext": {
            "authorizer": {
                "uid": "demo-uid-1",
                "is_demo": "true",
                "demo_sid": "dsid-11223344556677889900aabb",
                "demo_device_id": "ESP32-AgroSmart-Station-V5",
                "auth_mode": "firebase_jwt",
            }
        },
        "body": json.dumps(
            {
                "device_id": "ESP32-AgroSmart-Station-V5",
                "action": "on",
                "duration": duration,
                "command_id": "app-1763700000000-123456",
            }
        ),
    }


# =====================================================================================
# TESTES DA FASE 1B (SENDCOMMAND v5.30.0 — ALINHADOS À v5.31.0 NO RISCO 4)
# =====================================================================================
def test_429_demo_cooldown_includes_reason_and_retry_after_sec(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sc,
        "_execute_atomic_command_reservation",
        lambda **kwargs: ("demo_cooldown", "demo_cooldown", None, 1_800_000_000, 1_800_000_120, 42),
    )
    resp = sc.lambda_handler(_demo_command_event(120), None)
    body = json.loads(resp["body"])

    assert resp["statusCode"] == 429
    assert resp["headers"]["Retry-After"] == "42"
    assert body["reason"] == "demo_cooldown"
    assert body["retry_after_sec"] == 42
    assert "42s" in body["message"]


def test_403_demo_duration_and_quota_include_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sc,
        "_execute_atomic_command_reservation",
        lambda **kwargs: ("demo_duration_limit", "demo_duration_limit", None, 1_800_000_000, 1_800_000_120, None),
    )
    resp_dur = sc.lambda_handler(_demo_command_event(600), None)
    body_dur = json.loads(resp_dur["body"])
    assert resp_dur["statusCode"] == 403
    assert body_dur["reason"] == "demo_duration_limit"

    monkeypatch.setattr(
        sc,
        "_execute_atomic_command_reservation",
        lambda **kwargs: ("demo_quota_exhausted", "demo_quota_exhausted", None, 1_800_000_000, 1_800_000_120, None),
    )
    resp_quota = sc.lambda_handler(_demo_command_event(300), None)
    body_quota = json.loads(resp_quota["body"])
    assert resp_quota["statusCode"] == 403
    assert body_quota["reason"] == "demo_quota_exhausted"


def test_demo_summary_locked_until_epoch_mirrored_on_lock_and_zeroed_on_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1_800_000_000
    dev_id = "ESP32-AgroSmart-Station-V5"
    valid_code = "AGRO-7K9M-X4P2"
    valid_hash = hashlib.sha256(valid_code.encode("utf-8")).hexdigest().lower()

    db = _FakeFirestore(
        {
            f"devices/{dev_id}": {
                "owner_uid": "owner-uid-1",
                "settings": {"device_name": "Estação Teste"},
                "demo_summary": {
                    "active": True,
                    "failed_attempts": 29,
                    "locked_brute_force": False,
                    "locked_until_epoch": 0,
                },
            },
            f"devices/{dev_id}/private/demo_auth": {
                "token_hash": valid_hash,
                "token_hint": "AGRO-****-X4P2",
                "expires_epoch": now + 3600,
                "pass_claimed": False,
                "session_id": "",
                "fail_window_start_epoch": now - 60,
                "failed_attempts": 29,
                "locked_until_epoch": 0,
            },
        }
    )

    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    monkeypatch.setattr(sc, "_resolve_demo_uid_only", lambda: "demo-uid-1")
    monkeypatch.setattr(sc, "_consume_ip_claim_attempt", lambda ip: True)
    monkeypatch.setattr(sc.time, "sleep", lambda s: None)
    monkeypatch.setattr(sc.time, "time", lambda: now)

    claim_event_wrong = {
        "httpMethod": "POST",
        "headers": {"origin": "https://agrosmart-v5.web.app"},
        "requestContext": {
            "identity": {"sourceIp": "203.0.113.5"},
            "authorizer": {"auth_mode": "demo_pass_claim"},
        },
        "body": json.dumps(
            {"device_id": dev_id, "action": "claim_demo_pass", "demo_pass_token": "AGRO-2222-3333"}
        ),
    }

    # 30ª falha -> dispara lock temporário, espelha em demo_summary (titular) e responde 403 genérico (v5.31.0)
    resp_lock = sc.lambda_handler(claim_event_wrong, None)
    body_lock = json.loads(resp_lock["body"])
    expected_lock_until = now + sc.DEMO_LOCK_SEC

    assert resp_lock["statusCode"] == 403
    assert "reason" not in body_lock
    assert "locked_until_epoch" not in body_lock
    assert db.docs[f"devices/{dev_id}"]["demo_summary"]["locked_until_epoch"] == expected_lock_until
    assert db.docs[f"devices/{dev_id}"]["demo_summary"]["locked_brute_force"] is True

    # Tentativa durante o lock -> continua 403 estritamente genérico (sem vazar estado interno)
    resp_still_locked = sc.lambda_handler(claim_event_wrong, None)
    body_still_locked = json.loads(resp_still_locked["body"])
    assert resp_still_locked["statusCode"] == 403
    assert "reason" not in body_still_locked
    assert "locked_until_epoch" not in body_still_locked

    # Após expirar o lock, resgate com código certo -> HTTP 200 e zera locked_until_epoch
    monkeypatch.setattr(sc.time, "time", lambda: expected_lock_until + 5)
    claim_event_ok = copy.deepcopy(claim_event_wrong)
    claim_event_ok["body"] = json.dumps(
        {"device_id": dev_id, "action": "claim_demo_pass", "demo_pass_token": valid_code}
    )

    resp_ok = sc.lambda_handler(claim_event_ok, None)
    assert resp_ok["statusCode"] == 200
    summary_after = db.docs[f"devices/{dev_id}"]["demo_summary"]
    assert summary_after["locked_until_epoch"] == 0
    assert summary_after["locked_brute_force"] is False
    assert summary_after["failed_attempts"] == 0


def test_demo_max_pass_minutes_clamped_to_1440(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_MAX_PASS_MINUTES", "5000")
    reloaded = _load_sendcommand_module("agrosmart_sendcommand_v5_30_0_clamped")
    assert reloaded.DEMO_MAX_PASS_MINUTES == 1440

    monkeypatch.setenv("DEMO_MAX_PASS_MINUTES", "1440")
    reloaded_exact = _load_sendcommand_module("agrosmart_sendcommand_v5_30_0_exact")
    assert reloaded_exact.DEMO_MAX_PASS_MINUTES == 1440


def test_safe_demo_sid_prefix_uses_hash_and_never_leaks_original_sid() -> None:
    sid_a = "dsid-111122223333444455556666"
    sid_b = "dsid-999988887777666655554444"

    h_a = sc._safe_demo_sid_prefix(sid_a)
    h_b = sc._safe_demo_sid_prefix(sid_b)

    assert h_a is not None
    assert h_b is not None
    assert h_a == "h:" + hashlib.sha256(sid_a.encode("utf-8")).hexdigest()[:8]
    assert h_a != h_b
    assert "dsid" not in h_a
    assert sid_a not in h_a
    assert sid_a[:6] not in h_a
    assert sc._safe_demo_sid_prefix("") is None
    assert sc._safe_demo_sid_prefix(None) is None
