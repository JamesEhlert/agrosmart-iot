"""
=====================================================================================
ARQUIVO: tests/test_sendcommand_v5_31_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA DE CRIACAO: 2026-11-22T18:25:00Z (UTC)
ULTIMA ATT: 2026-11-22T18:25:00Z (UTC)
VERSAO: v5.31.0 (Testes Fase 1C — T1 a T9)
PROPÓSITO: Testes unitários offline (pytest, sem rede) para AgroSmart_V5_SendCommand
           v5.31.0 cobrindo rota dedicada POST /demo/claim, bloqueio genérico (sem
           reason/locked_until_epoch), flag LEGACY_CLAIM_ON_COMMAND, DEMO_AUTH_UID,
           erros sem e-mail, DEMO_COORD_DECIMALS, perfil users/{demo_uid} sem email
           e paridade de chaves entre rota nova e rota legada.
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
from typing import Any, Dict, List, Optional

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


def _load_sendcommand_module(module_name: str) -> Any:
    spec = importlib.util.spec_from_file_location(module_name, _MODULE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


sc = _load_sendcommand_module("agrosmart_sendcommand_v5_31_0")


# =====================================================================================
# FIRESTORE FAKE EM MEMÓRIA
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


class _FakeFirestore:
    def __init__(self, initial_docs: Dict[str, Dict[str, Any]]) -> None:
        self.docs: Dict[str, Dict[str, Any]] = copy.deepcopy(initial_docs)

    def collection(self, name: str) -> _FakeColRef:
        return _FakeColRef(self, name)

    def transaction(self) -> _FakeTransaction:
        return _FakeTransaction(self)


def _make_claim_db(
    *,
    dev_id: str,
    valid_code: str,
    now: int,
    locked_until_epoch: int = 0,
) -> _FakeFirestore:
    valid_hash = hashlib.sha256(valid_code.encode("utf-8")).hexdigest().lower()
    return _FakeFirestore(
        {
            f"devices/{dev_id}": {
                "owner_uid": "owner-uid-1",
                "settings": {"device_name": "Estação Demo", "latitude": -23.5689, "longitude": -46.6544},
                "demo_summary": {
                    "active": True,
                    "failed_attempts": 0,
                    "locked_brute_force": locked_until_epoch > now,
                    "locked_until_epoch": locked_until_epoch,
                },
            },
            f"devices/{dev_id}/private/demo_auth": {
                "token_hash": valid_hash,
                "token_hint": f"AGRO-****-{valid_code[-4:]}",
                "expires_epoch": now + 3600,
                "pass_claimed": False,
                "session_id": "",
                "fail_window_start_epoch": 0,
                "failed_attempts": 0,
                "locked_until_epoch": locked_until_epoch,
            },
        }
    )


def _demo_claim_event(
    body_obj: Dict[str, Any],
    *,
    use_resource_path_only: bool = False,
    headers: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    evt: Dict[str, Any] = {
        "httpMethod": "POST",
        "headers": {"origin": "https://agrosmart-v5.web.app", **(headers or {})},
        "requestContext": {
            "identity": {"sourceIp": "203.0.113.55"},
            "resourcePath": "/demo/claim",
        },
        "body": json.dumps(body_obj),
    }
    if not use_resource_path_only:
        evt["resource"] = "/demo/claim"
    return evt


def _parse_json_logs(stdout_text: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for line in stdout_text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


# =====================================================================================
# T1 & T2 — /demo/claim: PASSE ERRADO VS PASSE BLOQUEADO (RESPOSTA/ATRASO IDÊNTICOS)
# =====================================================================================
def test_t1_t2_demo_claim_wrong_and_locked_return_identical_403_and_delay_and_log_reason(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    now = 1_800_000_000
    dev_id = "ESP32-AgroSmart-Station-V5"
    valid_code = "AGRO-7K9M-X4P2"
    wrong_code = "AGRO-2222-3333"

    sleeps: List[float] = []
    monkeypatch.setattr(sc.time, "sleep", lambda s: sleeps.append(float(s)))
    monkeypatch.setattr(sc.time, "time", lambda: now)
    monkeypatch.setattr(sc, "_resolve_demo_uid_only", lambda: "demo-uid-1")
    monkeypatch.setattr(sc, "_consume_ip_claim_attempt", lambda ip: True)

    # T1: passe errado (via event["resource"] == "/demo/claim")
    db_wrong = _make_claim_db(dev_id=dev_id, valid_code=valid_code, now=now, locked_until_epoch=0)
    monkeypatch.setattr(sc, "_get_firestore", lambda: db_wrong)

    # Mesmo que um Authorization válido seja enviado, /demo/claim deve ignorá-lo e usar o corpo
    evt_wrong = _demo_claim_event(
        {"device_id": dev_id, "action": "claim_demo_pass", "demo_pass_token": wrong_code},
        headers={"Authorization": f"Bearer {valid_code}"},
    )
    resp_t1 = sc.lambda_handler(evt_wrong, None)
    body_t1 = json.loads(resp_t1["body"])
    capsys.readouterr()

    assert resp_t1["statusCode"] == 403
    assert resp_t1["headers"]["Cache-Control"] == "no-store"
    assert "reason" not in body_t1
    assert "locked_until_epoch" not in body_t1
    assert len(sleeps) == 1
    delay_t1 = sleeps[0]

    # T2: passe bloqueado (via requestContext.resourcePath sem event["resource"])
    # v5.46.0 (DEMO-LOCK-01): por padrão o código CERTO entra mesmo com o bloqueio (teste em
    # backend/tests/test_demo_passe_v546.py). Este teste guarda o comportamento antigo, que continua
    # disponível pela chave DEMO_LOCK_BLOCKS_VALID_CODE=true.
    monkeypatch.setattr(sc, "DEMO_LOCK_BLOCKS_VALID_CODE", True)
    db_locked = _make_claim_db(
        dev_id=dev_id, valid_code=valid_code, now=now, locked_until_epoch=now + 600
    )
    monkeypatch.setattr(sc, "_get_firestore", lambda: db_locked)

    evt_locked = _demo_claim_event(
        {"device_id": dev_id, "action": "claim_demo_pass", "demo_pass_token": valid_code},
        use_resource_path_only=True,
    )
    resp_t2 = sc.lambda_handler(evt_locked, None)
    body_t2 = json.loads(resp_t2["body"])
    out_t2 = capsys.readouterr().out

    assert resp_t2["statusCode"] == resp_t1["statusCode"] == 403
    assert resp_t2["headers"]["Cache-Control"] == "no-store"
    assert body_t2 == body_t1
    assert "reason" not in body_t2
    assert "locked_until_epoch" not in body_t2
    assert len(sleeps) == 2
    assert sleeps[1] == delay_t1 == sc.CLAIM_REJECTION_DELAY_SEC

    logs_t2 = _parse_json_logs(out_t2)
    lock_logs = [r for r in logs_t2 if r.get("event_name") == "demo_pass_temporarily_locked"]
    assert len(lock_logs) == 1
    assert lock_logs[0]["reason"] == "temporarily_locked"
    assert lock_logs[0]["locked_until_epoch"] == now + 600


# =====================================================================================
# T3 — /demo/claim COM action="on" -> 400 SEM IOT, SEM FIRESTORE, SEM RATE LIMIT
# =====================================================================================
def test_t3_demo_claim_rejects_non_claim_action_with_400_and_zero_side_effects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _must_not_run(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Não deveria acessar IoT, Firestore nem orçamento de IP!")

    monkeypatch.setattr(sc, "_get_firestore", _must_not_run)
    monkeypatch.setattr(sc, "_consume_ip_claim_attempt", _must_not_run)
    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", _must_not_run)

    evt = _demo_claim_event(
        {"device_id": "ESP32-AgroSmart-Station-V5", "action": "on", "duration": 60}
    )
    resp = sc.lambda_handler(evt, None)
    body = json.loads(resp["body"])

    assert resp["statusCode"] == 400
    assert body["message"] == "Requisição inválida."
    assert resp["headers"]["Cache-Control"] == "no-store"

    # OPTIONS em /demo/claim retorna 204 com cabeçalhos CORS
    opts_evt = {
        "httpMethod": "OPTIONS",
        "resource": "/demo/claim",
        "headers": {"origin": "https://agrosmart-v5.web.app"},
    }
    opts_resp = sc.lambda_handler(opts_evt, None)
    assert opts_resp["statusCode"] == 204
    assert opts_resp["headers"]["Access-Control-Allow-Origin"] == "https://agrosmart-v5.web.app"


# =====================================================================================
# T4 — /command LEGADO COM LEGACY_CLAIM_ON_COMMAND=false VS true
# =====================================================================================
def test_t4_legacy_claim_on_command_flag_false_blocks_without_firestore_and_true_works(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    now = 1_800_000_000
    dev_id = "ESP32-AgroSmart-Station-V5"
    valid_code = "AGRO-7K9M-X4P2"

    legacy_event = {
        "httpMethod": "POST",
        "resource": "/command",
        "headers": {
            "origin": "https://agrosmart-v5.web.app",
            "Authorization": f"Bearer {valid_code}",
        },
        "requestContext": {
            "identity": {"sourceIp": "203.0.113.77"},
            "authorizer": {"auth_mode": "demo_pass_claim"},
        },
        "body": json.dumps(
            {"device_id": dev_id, "action": "claim_demo_pass", "demo_pass_token": valid_code}
        ),
    }

    # 1) LEGACY_CLAIM_ON_COMMAND=false -> 403 genérico sem tocar no Firestore + log específico
    monkeypatch.setenv("LEGACY_CLAIM_ON_COMMAND", "  FALSE ")
    mod_off = _load_sendcommand_module("agrosmart_sendcommand_v5_31_0_legacy_off")
    assert mod_off.LEGACY_CLAIM_ON_COMMAND is False
    monkeypatch.setattr(mod_off.time, "sleep", lambda s: None)
    monkeypatch.setattr(
        mod_off,
        "_get_firestore",
        lambda: (_ for _ in ()).throw(AssertionError("Não deveria tocar no Firestore!")),
    )

    resp_off = mod_off.lambda_handler(legacy_event, None)
    body_off = json.loads(resp_off["body"])
    logs_off = _parse_json_logs(capsys.readouterr().out)

    assert resp_off["statusCode"] == 403
    assert body_off["message"] == mod_off._GENERIC_CLAIM_DENIED_MSG
    assert "reason" not in body_off
    assert any(r.get("event_name") == "demo_pass_claim_legacy_route_disabled" for r in logs_off)

    # 2) LEGACY_CLAIM_ON_COMMAND=true -> fluxo atual funciona normalmente
    monkeypatch.setenv("LEGACY_CLAIM_ON_COMMAND", "true")
    mod_on = _load_sendcommand_module("agrosmart_sendcommand_v5_31_0_legacy_on")
    assert mod_on.LEGACY_CLAIM_ON_COMMAND is True
    db_ok = _make_claim_db(dev_id=dev_id, valid_code=valid_code, now=now)
    monkeypatch.setattr(mod_on, "_get_firestore", lambda: db_ok)
    monkeypatch.setattr(mod_on, "_resolve_demo_uid_only", lambda: "demo-uid-1")
    monkeypatch.setattr(mod_on, "_consume_ip_claim_attempt", lambda ip: True)
    monkeypatch.setattr(mod_on.time, "time", lambda: now)

    resp_on = mod_on.lambda_handler(legacy_event, None)
    assert resp_on["statusCode"] == 200


# =====================================================================================
# T5 & T6 — DEMO_AUTH_UID (SEM get_user_by_email), FALLBACK COM AVISO ÚNICO E ERRO SEM @
# =====================================================================================
def test_t5_demo_auth_uid_skips_email_lookup_and_without_uid_refuses_once(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 1) Com DEMO_AUTH_UID válida -> chama apenas get_user(uid), nunca get_user_by_email
    monkeypatch.setenv("DEMO_AUTH_UID", "DemoUid1234567890")
    mod_uid = _load_sendcommand_module("agrosmart_sendcommand_v5_31_0_with_uid")

    get_user_calls: List[str] = []

    class _FakeAuthUid:
        def get_user(self, uid: str) -> Any:
            get_user_calls.append(uid)
            return types.SimpleNamespace(uid=uid, disabled=False)

        def get_user_by_email(self, email: str) -> Any:
            raise AssertionError("get_user_by_email nunca deve ser chamado quando DEMO_AUTH_UID está definida!")

    monkeypatch.setattr(mod_uid, "fb_auth", _FakeAuthUid())
    assert mod_uid._resolve_demo_uid_only() == "DemoUid1234567890"
    assert get_user_calls == ["DemoUid1234567890"]

    # 2) Sem DEMO_AUTH_UID -> desde a 5.40.0 (SC-01) NAO existe mais busca por e-mail: a conta Demo
    #    fica indisponivel (RuntimeError generico) e o erro demo_auth_uid_env_missing sai UMA UNICA VEZ.
    monkeypatch.delenv("DEMO_AUTH_UID", raising=False)
    mod_fb = _load_sendcommand_module("agrosmart_sendcommand_v5_31_0_fallback")

    class _FakeAuthSemEmail:
        def get_user(self, uid: str) -> Any:
            return types.SimpleNamespace(uid=uid, disabled=False)

        def get_user_by_email(self, email: str) -> Any:
            raise AssertionError("get_user_by_email nao existe mais desde a 5.40.0 (SC-01)")

    monkeypatch.setattr(mod_fb, "fb_auth", _FakeAuthSemEmail())
    capsys.readouterr()

    for _ in range(2):
        with pytest.raises(RuntimeError) as exc:
            mod_fb._resolve_demo_uid_only()
        assert str(exc.value) == mod_fb._GENERIC_DEMO_UNAVAILABLE_MSG

    out_fb = capsys.readouterr().out
    logs_fb = _parse_json_logs(out_fb)
    err_logs = [r for r in logs_fb if r.get("event_name") == "demo_auth_uid_env_missing"]
    assert len(err_logs) == 1 and err_logs[0]["level"] == "ERROR"
    assert "@" not in out_fb


def test_t6_demo_account_errors_never_contain_at_sign(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEMO_AUTH_UID", raising=False)
    monkeypatch.setenv("DEMO_PRIMARY_EMAIL", "secreto@example.invalid")
    mod = _load_sendcommand_module("agrosmart_sendcommand_v5_31_0_no_pii_err")

    class _DisabledAuth:
        def get_user(self, uid: str) -> Any:
            return types.SimpleNamespace(uid=uid, disabled=True)

        def get_user_by_email(self, email: str) -> Any:
            return types.SimpleNamespace(uid="uid-disabled", disabled=True)

    monkeypatch.setattr(mod, "fb_auth", _DisabledAuth())
    with pytest.raises(RuntimeError) as exc_info:
        mod._resolve_demo_uid_only()
    assert "@" not in str(exc_info.value)
    assert str(exc_info.value) == "Conta de demonstração indisponível."

    # Também na resposta HTTP 503 de /demo/claim
    monkeypatch.setattr(mod, "_get_firestore", lambda: _FakeFirestore({}))
    monkeypatch.setattr(mod, "_consume_ip_claim_attempt", lambda ip: True)
    evt = _demo_claim_event(
        {
            "device_id": "ESP32-AgroSmart-Station-V5",
            "action": "claim_demo_pass",
            "demo_pass_token": "AGRO-7K9M-X4P2",  # gitleaks:allow (passe ficticio de teste)
        }
    )
    resp = mod.lambda_handler(evt, None)
    assert resp["statusCode"] == 503
    assert "@" not in resp["body"]


# =====================================================================================
# T7 — DEMO_COORD_DECIMALS (PADRÃO 1; 0 E 3 RESPEITADOS; 9 E "abc" VOLTAM A 1)
# =====================================================================================
@pytest.mark.parametrize(
    ("env_val", "expected_decimals", "expected_lat"),
    [
        (None, 1, -23.6),
        ("0", 0, -24.0),
        ("3", 3, -23.569),
        ("9", 1, -23.6),
        ("abc", 1, -23.6),
    ],
)
def test_t7_demo_coord_decimals_defaults_and_bounds(
    monkeypatch: pytest.MonkeyPatch,
    env_val: Optional[str],
    expected_decimals: int,
    expected_lat: float,
) -> None:
    if env_val is None:
        monkeypatch.delenv("DEMO_COORD_DECIMALS", raising=False)
    else:
        monkeypatch.setenv("DEMO_COORD_DECIMALS", env_val)

    mod = _load_sendcommand_module(f"agrosmart_sendcommand_v5_31_0_coord_{env_val}")
    assert mod.DEMO_COORD_DECIMALS == expected_decimals
    assert mod._coarsen_coordinate(-23.5689, -90.0, 90.0) == expected_lat


# =====================================================================================
# T8 — users/{demo_uid} NOVO NASCE SEM CAMPO email
# =====================================================================================
def test_t8_sync_demo_user_profile_creates_without_email_field() -> None:
    db = _FakeFirestore({})
    sc._sync_demo_user_profile_after_claim(db, "demoUidNew1", "ESP32-AgroSmart-Station-V5")

    created_doc = db.docs["users/demoUidNew1"]
    assert "email" not in created_doc
    assert created_doc["uid"] == "demoUidNew1"
    assert created_doc["role"] == "recruiter"
    assert created_doc["my_devices"] == ["ESP32-AgroSmart-Station-V5"]

    # Documento existente sem email também não ganha o campo email
    db_existing = _FakeFirestore(
        {"users/demoUidExist": {"uid": "demoUidExist", "role": "recruiter", "my_devices": []}}
    )
    sc._sync_demo_user_profile_after_claim(db_existing, "demoUidExist", "ESP32-AgroSmart-Station-V5")
    assert "email" not in db_existing.docs["users/demoUidExist"]
    assert db_existing.docs["users/demoUidExist"]["my_devices"] == ["ESP32-AgroSmart-Station-V5"]


# =====================================================================================
# T9 — PARIDADE EXATA DE CHAVES ENTRE SUCESSO EM /demo/claim E /command LEGADO
# =====================================================================================
def test_t9_claim_success_keys_match_between_new_and_legacy_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1_800_000_000
    dev_id = "ESP32-AgroSmart-Station-V5"
    valid_code = "AGRO-7K9M-X4P2"

    monkeypatch.setenv("LEGACY_CLAIM_ON_COMMAND", "true")
    mod = _load_sendcommand_module("agrosmart_sendcommand_v5_31_0_parity")
    monkeypatch.setattr(mod, "_resolve_demo_uid_only", lambda: "demo-uid-1")
    monkeypatch.setattr(mod, "_consume_ip_claim_attempt", lambda ip: True)
    monkeypatch.setattr(mod.time, "time", lambda: now)

    # 1) Sucesso pela rota nova /demo/claim
    db_new = _make_claim_db(dev_id=dev_id, valid_code=valid_code, now=now)
    monkeypatch.setattr(mod, "_get_firestore", lambda: db_new)
    resp_new = mod.lambda_handler(
        _demo_claim_event(
            {"device_id": dev_id, "action": "claim_demo_pass", "demo_pass_token": valid_code}
        ),
        None,
    )
    body_new = json.loads(resp_new["body"])

    # 2) Sucesso pela rota antiga /command
    db_legacy = _make_claim_db(dev_id=dev_id, valid_code=valid_code, now=now)
    monkeypatch.setattr(mod, "_get_firestore", lambda: db_legacy)
    resp_legacy = mod.lambda_handler(
        {
            "httpMethod": "POST",
            "resource": "/command",
            "headers": {
                "origin": "https://agrosmart-v5.web.app",
                "Authorization": f"Bearer {valid_code}",
            },
            "requestContext": {
                "identity": {"sourceIp": "203.0.113.55"},
                "authorizer": {"auth_mode": "demo_pass_claim"},
            },
            "body": json.dumps(
                {"device_id": dev_id, "action": "claim_demo_pass", "demo_pass_token": valid_code}
            ),
        },
        None,
    )
    body_legacy = json.loads(resp_legacy["body"])

    assert resp_new["statusCode"] == 200
    assert resp_legacy["statusCode"] == 200
    assert set(body_new.keys()) == set(body_legacy.keys())
    assert body_new["ok"] is True
    assert body_new["device_id"] == dev_id
    assert body_new["expires_epoch"] == now + 3600
    assert body_new["custom_token"] == "stub-custom-token"
