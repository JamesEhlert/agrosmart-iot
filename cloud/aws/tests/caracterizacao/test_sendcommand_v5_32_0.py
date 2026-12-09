"""
=====================================================================================
ARQUIVO: tests/test_sendcommand_v5_32_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA DE CRIACAO: 2026-11-22T21:50:00Z (UTC)
ULTIMA ATT: 2026-11-22T21:50:00Z (UTC)
VERSAO: v5.32.0 (Testes Fase 3 / Parte A — T1 a T10)
PROPÓSITO: Testes unitários offline (pytest, sem rede) para AgroSmart_V5_SendCommand
           v5.32.0 cobrindo anti-downgrade, versão atual desconhecida, assinatura S3
           obrigatória (ECDSA P-256), validação de metadados/base64, bloqueio de
           s3_key e sha256 divergente, propagação sig/sig_alg no MQTT sem vazar
           X-Amz-Signature em logs, imutabilidade no publish interno, bloqueio Demo
           403 e verificação criptográfica server-side real com `cryptography`.
=====================================================================================
"""

from __future__ import annotations

import base64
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
        return "https://example.invalid/firmware.bin?X-Amz-Signature=stubsig"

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


def _load_sendcommand_module(module_name: str = "agrosmart_sendcommand_v5_32_0") -> Any:
    spec = importlib.util.spec_from_file_location(module_name, _MODULE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


sc = _load_sendcommand_module()


# =====================================================================================
# FIRESTORE E S3 FAKES EM MEMÓRIA
# =====================================================================================
def _deep_merge(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if v == sc.gcf_firestore.DELETE_FIELD:
            out.pop(k, None)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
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
            self._db.docs[doc_ref.path] = _deep_merge(self._db.docs[doc_ref.path], data)
        else:
            self._db.docs[doc_ref.path] = copy.deepcopy(data)

    def update(self, doc_ref: "_FakeDocRef", data: Dict[str, Any]) -> None:
        self.set(doc_ref, data, merge=True)

    # SendCommand 5.36.0+: as leituras da transacao vao em lote (transaction.get_all).
    def get_all(self, refs: List["_FakeDocRef"]) -> List[_FakeSnap]:
        return [r.get(transaction=self) for r in refs]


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
            self._db.docs[self.path] = _deep_merge(self._db.docs[self.path], data)
        else:
            self._db.docs[self.path] = copy.deepcopy(data)


class _FakeColRef:
    def __init__(self, db: "_FakeFirestore", path: str) -> None:
        self._db = db
        self.path = path

    def document(self, doc_id: str) -> _FakeDocRef:
        return _FakeDocRef(self._db, f"{self.path}/{doc_id}")

    def stream(self) -> List[_FakeSnap]:
        prefix = f"{self.path}/"
        snaps: List[_FakeSnap] = []
        for p, data in self._db.docs.items():
            if p.startswith(prefix) and "/" not in p[len(prefix):]:
                snaps.append(_FakeSnap(_FakeDocRef(self._db, p), data))
        return snaps


class _FakeFirestore:
    def __init__(self, initial_docs: Dict[str, Dict[str, Any]]) -> None:
        self.docs: Dict[str, Dict[str, Any]] = copy.deepcopy(initial_docs)

    def collection(self, name: str) -> _FakeColRef:
        return _FakeColRef(self, name)

    def transaction(self) -> _FakeTransaction:
        return _FakeTransaction(self)


class _FakeS3:
    def __init__(self, objects: Dict[str, Dict[str, Any]]) -> None:
        self.objects = objects
        self.head_calls: List[str] = []

    def head_object(self, Bucket: str, Key: str) -> Dict[str, Any]:
        self.head_calls.append(Key)
        if Key not in self.objects:
            raise KeyError(f"Missing S3 key: {Key}")
        return copy.deepcopy(self.objects[Key])

    def generate_presigned_url(
        self, ClientMethod: str, Params: Dict[str, Any], ExpiresIn: int = 600
    ) -> str:
        key = Params["Key"]
        return (
            f"https://agrosmart-v5-ota-firmware-example.s3.us-east-2.amazonaws.com/{key}"
            "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=SEGREDO_PRESIGNED_NAO_LOGAR"
        )


DEV_ID = "ESP32-AgroSmart-Station-V5"
OWNER_UID = "owner-uid-1"
SAMPLE_SHA = "a" * 64
SAMPLE_SHA_ALT = "b" * 64
SAMPLE_SIG_BYTES = b"\x30\x45" + (b"\x11" * 62)
SAMPLE_SIG_B64 = base64.b64encode(SAMPLE_SIG_BYTES).decode("ascii")
SAMPLE_SIZE = 987654


def _make_signed_s3_object(
    version: str = "5.24.0",
    sha256: str = SAMPLE_SHA,
    file_size: int = SAMPLE_SIZE,
    sig_b64: Optional[str] = SAMPLE_SIG_B64,
    sig_alg: Optional[str] = "ecdsa-p256-sha256-v1",
    fw_version: Optional[str] = None,
) -> Dict[str, Any]:
    meta: Dict[str, str] = {"sha256": sha256}
    if sig_b64 is not None:
        meta["signature"] = sig_b64
    if sig_alg is not None:
        meta["sig-alg"] = sig_alg
    meta["fw-version"] = version if fw_version is None else fw_version
    return {"ContentLength": file_size, "Metadata": meta}


def _make_ota_db(
    *,
    current_fw: Optional[str] = "5.23.2",
    available_ota: Optional[Dict[str, Any]] = None,
    include_demo_view: bool = True,
) -> _FakeFirestore:
    conn: Dict[str, Any] = {"state": "online", "boot_id": "boot-abc123"}
    if current_fw is not None:
        conn["fw"] = current_fw
    dev_doc: Dict[str, Any] = {
        "owner_uid": OWNER_UID,
        "connection": conn,
        "state": {"valve_open": False, "valve_pending": False},
        "ota_status": {"in_progress": False, "awaiting_reboot": False},
    }
    if available_ota is not None:
        dev_doc["available_ota"] = available_ota

    docs: Dict[str, Dict[str, Any]] = {f"devices/{DEV_ID}": dev_doc}
    if include_demo_view:
        docs[f"devices/{DEV_ID}/demo_view/current"] = {
            "device_id": DEV_ID,
            "state": {"valve_open": False, "valve_pending": False},
        }
    return _FakeFirestore(docs)


def _owner_ota_event(body_obj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "httpMethod": "POST",
        "resource": "/command",
        "headers": {"origin": "https://agrosmart-v5.web.app"},
        "requestContext": {
            "authorizer": {
                "uid": OWNER_UID,
                "is_demo": "false",
                "auth_mode": "firebase_jwt",
            }
        },
        "body": json.dumps(body_obj),
    }


def _demo_ota_event(body_obj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "httpMethod": "POST",
        "resource": "/command",
        "headers": {"origin": "https://agrosmart-v5.web.app"},
        "requestContext": {
            "authorizer": {
                "uid": "demo-uid-1",
                "is_demo": "true",
                "demo_sid": "dsid-11223344556677889900aabb",
                "demo_device_id": DEV_ID,
                "auth_mode": "firebase_jwt",
            }
        },
        "body": json.dumps(body_obj),
    }


def _setup_ota_env(
    monkeypatch: pytest.MonkeyPatch,
    db: _FakeFirestore,
    s3_objects: Dict[str, Dict[str, Any]],
    *,
    require_sig: bool = True,
    pubkey_b64: str = "",
) -> List[Dict[str, Any]]:
    published: List[Dict[str, Any]] = []
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    monkeypatch.setattr(sc, "OTA_S3_BUCKET", "agrosmart-v5-ota-firmware-example")
    monkeypatch.setattr(sc, "OTA_REQUIRE_SIGNATURE", require_sig)
    monkeypatch.setattr(sc, "OTA_SIGNING_PUBKEY_PEM_B64", pubkey_b64)
    monkeypatch.setattr(sc, "s3_client", _FakeS3(s3_objects))
    monkeypatch.setattr(
        sc,
        "_publish_to_iot_with_retry",
        lambda topic, mqtt_json_str: (published.append({"topic": topic, "payload": json.loads(mqtt_json_str)}) or 4.2),
    )
    return published


# =====================================================================================
# T1 — DOWNGRADE (ALVO < FW ATUAL) -> 409 E NENHUM PUBLISH MQTT
# =====================================================================================
def test_t1_ota_downgrade_blocked_returns_409_and_no_mqtt_publish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _make_ota_db(
        current_fw="5.24.0",
        available_ota={"version": "5.23.2", "sha256": SAMPLE_SHA},
    )
    published = _setup_ota_env(
        monkeypatch,
        db,
        {"firmware/v5.23.2/firmware.bin": _make_signed_s3_object(version="5.23.2")},
    )

    resp = sc.lambda_handler(
        _owner_ota_event({"device_id": DEV_ID, "action": "ota", "version": "5.23.2", "sha256": SAMPLE_SHA}),
        None,
    )
    body = json.loads(resp["body"])

    assert resp["statusCode"] == 409
    assert body["reason"] == "ota_downgrade_blocked"
    assert published == []
    assert db.docs[f"devices/{DEV_ID}"]["ota_status"]["in_progress"] is False


# =====================================================================================
# T2 — MESMA VERSÃO -> 409 ota_same_version
# =====================================================================================
def test_t2_ota_same_version_returns_409_ota_same_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _make_ota_db(
        current_fw="5.24.0",
        available_ota={"version": "5.24.0", "sha256": SAMPLE_SHA},
    )
    published = _setup_ota_env(
        monkeypatch,
        db,
        {"firmware/v5.24.0/firmware.bin": _make_signed_s3_object(version="5.24.0")},
    )

    resp = sc.lambda_handler(
        _owner_ota_event({"device_id": DEV_ID, "action": "ota", "version": "5.24.0", "sha256": SAMPLE_SHA}),
        None,
    )
    body = json.loads(resp["body"])

    assert resp["statusCode"] == 409
    assert body["reason"] == "ota_same_version"
    assert published == []


# =====================================================================================
# T3 — FW ATUAL DESCONHECIDO -> 409
# =====================================================================================
@pytest.mark.parametrize("bad_fw", [None, "", "5.23.2-beta.1", "desconhecido"])
def test_t3_ota_unknown_current_fw_returns_409(
    monkeypatch: pytest.MonkeyPatch,
    bad_fw: Optional[str],
) -> None:
    db = _make_ota_db(
        current_fw=bad_fw,
        available_ota={"version": "5.24.0", "sha256": SAMPLE_SHA},
    )
    published = _setup_ota_env(
        monkeypatch,
        db,
        {"firmware/v5.24.0/firmware.bin": _make_signed_s3_object(version="5.24.0")},
    )

    resp = sc.lambda_handler(
        _owner_ota_event({"device_id": DEV_ID, "action": "ota", "version": "5.24.0", "sha256": SAMPLE_SHA}),
        None,
    )
    body = json.loads(resp["body"])

    assert resp["statusCode"] == 409
    assert body["reason"] == "ota_current_version_unknown"
    assert published == []


# =====================================================================================
# T4 — RELEASE SEM SIGNATURE COM OTA_REQUIRE_SIGNATURE=True -> ERRO E ZERO PUBLISH
# =====================================================================================
def test_t4_ota_missing_signature_rejected_when_required(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _make_ota_db(
        current_fw="5.23.2",
        available_ota={"version": "5.24.0", "sha256": SAMPLE_SHA},
    )
    published = _setup_ota_env(
        monkeypatch,
        db,
        {"firmware/v5.24.0/firmware.bin": _make_signed_s3_object(version="5.24.0", sig_b64=None)},
        require_sig=True,
    )

    resp = sc.lambda_handler(
        _owner_ota_event({"device_id": DEV_ID, "action": "ota", "version": "5.24.0", "sha256": SAMPLE_SHA}),
        None,
    )
    body = json.loads(resp["body"])

    assert resp["statusCode"] == 400
    assert "Release sem assinatura válida" in body["message"]
    assert published == []


# =====================================================================================
# T5 — SIG-ALG ERRADO / FW-VERSION DIVERGENTE / BASE64 INVÁLIDO / PRÉ-RELEASE -> ERRO
# =====================================================================================
@pytest.mark.parametrize(
    "s3_obj",
    [
        _make_signed_s3_object(version="5.24.0", sig_alg="rsa-2048-v1"),
        _make_signed_s3_object(version="5.24.0", fw_version="5.23.9"),
        _make_signed_s3_object(version="5.24.0", sig_b64="!!!nao-e-base64!!!"),
        _make_signed_s3_object(version="5.24.0", sig_b64=base64.b64encode(b"curto").decode("ascii")),
        _make_signed_s3_object(version="5.24.0", sig_b64=base64.b64encode(b"x" * 73).decode("ascii")),
    ],
)
def test_t5_ota_invalid_signature_metadata_rejected(
    monkeypatch: pytest.MonkeyPatch,
    s3_obj: Dict[str, Any],
) -> None:
    db = _make_ota_db(
        current_fw="5.23.2",
        available_ota={"version": "5.24.0", "sha256": SAMPLE_SHA},
    )
    published = _setup_ota_env(
        monkeypatch,
        db,
        {"firmware/v5.24.0/firmware.bin": s3_obj},
        require_sig=True,
    )

    resp = sc.lambda_handler(
        _owner_ota_event({"device_id": DEV_ID, "action": "ota", "version": "5.24.0", "sha256": SAMPLE_SHA}),
        None,
    )
    body = json.loads(resp["body"])

    assert resp["statusCode"] == 400
    assert "Release sem assinatura válida" in body["message"]
    assert published == []


def test_t5_prerelease_version_rejected_by_strict_semver() -> None:
    assert sc._parse_semver_strict("5.24.0") == (5, 24, 0)
    assert sc._parse_semver_strict("v5.24.10") == (5, 24, 10)
    assert sc._parse_semver_strict("5.24.0-rc1") is None
    assert sc._parse_semver_strict("5.24") is None
    with pytest.raises(ValueError, match="pré-releases"):
        sc._validate_ota_params_syntax("5.24.0-alpha.1")


# =====================================================================================
# T6 — BODY COM s3_key -> 400; sha256 DIVERGENTE DE available_ota -> 409
# =====================================================================================
def test_t6_ota_body_s3_key_400_and_sha_mismatch_409_and_no_release_409(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _make_ota_db(
        current_fw="5.23.2",
        available_ota={"version": "5.24.0", "sha256": SAMPLE_SHA},
    )
    published = _setup_ota_env(
        monkeypatch,
        db,
        {"firmware/v5.24.0/firmware.bin": _make_signed_s3_object(version="5.24.0")},
    )

    # 1) s3_key no body HTTP -> 400
    resp_s3 = sc.lambda_handler(
        _owner_ota_event(
            {
                "device_id": DEV_ID,
                "action": "ota",
                "version": "5.24.0",
                "sha256": SAMPLE_SHA,
                "s3_key": "firmware/v5.24.0/firmware.bin",
            }
        ),
        None,
    )
    assert resp_s3["statusCode"] == 400
    assert "s3_key" in json.loads(resp_s3["body"])["message"]

    # 2) sha256 divergente de available_ota -> 409
    resp_sha = sc.lambda_handler(
        _owner_ota_event(
            {
                "device_id": DEV_ID,
                "action": "ota",
                "version": "5.24.0",
                "sha256": SAMPLE_SHA_ALT,
            }
        ),
        None,
    )
    assert resp_sha["statusCode"] == 409

    # 3) versão diferente da available_ota -> 409
    resp_ver = sc.lambda_handler(
        _owner_ota_event({"device_id": DEV_ID, "action": "ota", "version": "5.25.0"}),
        None,
    )
    assert resp_ver["statusCode"] == 409

    # 4) sem available_ota publicada -> 409
    db_empty = _make_ota_db(current_fw="5.23.2", available_ota=None)
    monkeypatch.setattr(sc, "_get_firestore", lambda: db_empty)
    resp_empty = sc.lambda_handler(
        _owner_ota_event({"device_id": DEV_ID, "action": "ota", "version": "5.24.0"}),
        None,
    )
    assert resp_empty["statusCode"] == 409
    assert "Nenhuma release publicada" in json.loads(resp_empty["body"])["message"]
    assert published == []


# =====================================================================================
# T7 — CAMINHO FELIZ: PAYLOAD MQTT COM sig + sig_alg E LOGS SEM X-Amz-Signature
# =====================================================================================
def test_t7_ota_happy_path_mqtt_has_sig_and_logs_never_leak_presigned_url(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db = _make_ota_db(
        current_fw="5.23.2",
        available_ota={"version": "5.24.0", "sha256": SAMPLE_SHA},
    )
    published = _setup_ota_env(
        monkeypatch,
        db,
        {"firmware/v5.24.0/firmware.bin": _make_signed_s3_object(version="5.24.0")},
        require_sig=True,
    )
    monkeypatch.setattr(sc, "LOG_LEVEL", "DEBUG")

    capsys.readouterr()
    resp = sc.lambda_handler(
        _owner_ota_event(
            {
                "device_id": DEV_ID,
                "action": "ota",
                "version": "5.24.0",
                "sha256": SAMPLE_SHA,
                "command_id": "ota-1763800000000-123456",
            }
        ),
        None,
    )
    logs_out = capsys.readouterr().out
    body = json.loads(resp["body"])

    assert resp["statusCode"] == 200
    assert body["version"] == "5.24.0"
    assert body["sha256"] == SAMPLE_SHA
    assert len(published) == 1

    mqtt_payload = published[0]["payload"]
    assert mqtt_payload["action"] == "ota"
    assert mqtt_payload["version"] == "5.24.0"
    assert mqtt_payload["sha256"] == SAMPLE_SHA
    assert mqtt_payload["file_size"] == SAMPLE_SIZE
    assert mqtt_payload["sig"] == SAMPLE_SIG_B64
    assert mqtt_payload["sig_alg"] == "ecdsa-p256-sha256-v1"
    assert "X-Amz-Signature=" in mqtt_payload["ota_url"]
    assert "s3_key" not in mqtt_payload
    assert "user_id" not in mqtt_payload

    assert "X-Amz-Signature" not in logs_out
    assert "SEGREDO_PRESIGNED_NAO_LOGAR" not in logs_out
    assert SAMPLE_SIG_B64 not in logs_out

    # Idempotência por mesmo command_id continua funcionando sem republicar
    resp_idem = sc.lambda_handler(
        _owner_ota_event(
            {
                "device_id": DEV_ID,
                "action": "ota",
                "version": "5.24.0",
                "sha256": SAMPLE_SHA,
                "command_id": "ota-1763800000000-123456",
            }
        ),
        None,
    )
    assert resp_idem["statusCode"] == 200
    assert len(published) == 1


# =====================================================================================
# T8 — PUBLISH INTERNO: IMUTABILIDADE, IDEMPOTÊNCIA E ZERO SIGNATURE NO DEMO_VIEW
# =====================================================================================
def test_t8_internal_publish_ota_release_immutability_and_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _make_ota_db(current_fw="5.23.2", available_ota=None, include_demo_view=True)
    _setup_ota_env(
        monkeypatch,
        db,
        {
            "firmware/v5.24.0/firmware.bin": _make_signed_s3_object(version="5.24.0", sha256=SAMPLE_SHA),
            "firmware/v5.23.9/firmware.bin": _make_signed_s3_object(version="5.23.9", sha256=SAMPLE_SHA),
        },
        require_sig=True,
    )

    # 1) Publicação inicial da 5.24.0 -> sucesso
    res_first = sc.lambda_handler(
        {"admin_action": "publish_ota_release", "version": "5.24.0", "device_id": DEV_ID},
        None,
    )
    assert res_first["statusCode"] == 200
    avail_doc = db.docs[f"devices/{DEV_ID}"]["available_ota"]
    demo_avail_doc = db.docs[f"devices/{DEV_ID}/demo_view/current"]["available_ota"]
    assert avail_doc["version"] == "5.24.0"
    assert avail_doc["sig_alg"] == "ecdsa-p256-sha256-v1"
    assert avail_doc["signed"] is True
    assert "signature" not in avail_doc
    assert "sig" not in avail_doc
    assert demo_avail_doc["sig_alg"] == "ecdsa-p256-sha256-v1"
    assert demo_avail_doc["signed"] is True
    assert "signature" not in demo_avail_doc
    assert "sig" not in demo_avail_doc

    # 2) Versão menor que a publicada (5.23.9 < 5.24.0) -> recusa
    res_lower = sc.lambda_handler(
        {"admin_action": "publish_ota_release", "version": "5.23.9", "device_id": DEV_ID},
        None,
    )
    assert res_lower["statusCode"] == 400
    assert res_lower["ok"] is False

    # 3) Mesma versão + mesmo sha256 -> ok (idempotente)
    res_same_ok = sc.lambda_handler(
        {"admin_action": "publish_ota_release", "version": "5.24.0", "device_id": DEV_ID},
        None,
    )
    assert res_same_ok["statusCode"] == 200

    # 4) Mesma versão + sha256 diferente -> recusa ("gere uma versão nova")
    monkeypatch.setattr(
        sc,
        "s3_client",
        _FakeS3(
            {
                "firmware/v5.24.0/firmware.bin": _make_signed_s3_object(
                    version="5.24.0", sha256=SAMPLE_SHA_ALT
                )
            }
        ),
    )
    with pytest.raises(ValueError, match="gere uma versão nova"):
        sc._handle_internal_publish_ota_release(
            {"admin_action": "publish_ota_release", "version": "5.24.0", "device_id": DEV_ID}
        )


# =====================================================================================
# T9 — DEMO CONTINUA RECEBENDO 403 GENÉRICO EM action="ota"
# =====================================================================================
def test_t9_demo_user_still_receives_403_on_ota(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _make_ota_db(
        current_fw="5.23.2",
        available_ota={"version": "5.24.0", "sha256": SAMPLE_SHA},
    )
    published = _setup_ota_env(
        monkeypatch,
        db,
        {"firmware/v5.24.0/firmware.bin": _make_signed_s3_object(version="5.24.0")},
    )

    resp = sc.lambda_handler(
        _demo_ota_event(
            {
                "device_id": DEV_ID,
                "action": "ota",
                "version": "5.24.0",
                "sha256": SAMPLE_SHA,
            }
        ),
        None,
    )
    assert resp["statusCode"] == 403
    assert published == []


# =====================================================================================
# T10 — VERIFICAÇÃO SERVER-SIDE ECDSA P-256 REAL (CHAVE EFÊMERA COM cryptography)
# =====================================================================================
def test_t10_server_side_ecdsa_p256_verification_valid_and_tampered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    priv_key = ec.generate_private_key(ec.SECP256R1())
    pub_pem = priv_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    pub_pem_b64 = base64.b64encode(pub_pem).decode("ascii")

    version = "5.24.0"
    sha_hex = SAMPLE_SHA
    file_size = SAMPLE_SIZE
    contract_msg = f"agrosmart-ota-v1|agrosmart-v5-station|{version}|{sha_hex}|{file_size}".encode("ascii")

    valid_der_sig = priv_key.sign(contract_msg, ec.ECDSA(hashes.SHA256()))
    valid_sig_b64 = base64.b64encode(valid_der_sig).decode("ascii")

    tampered_bytes = bytearray(valid_der_sig)
    tampered_bytes[-1] ^= 0x01
    tampered_sig_b64 = base64.b64encode(bytes(tampered_bytes)).decode("ascii")

    db = _make_ota_db(current_fw="5.23.2")

    # 1) Assinatura válida -> passa
    _setup_ota_env(
        monkeypatch,
        db,
        {
            "firmware/v5.24.0/firmware.bin": _make_signed_s3_object(
                version=version,
                sha256=sha_hex,
                file_size=file_size,
                sig_b64=valid_sig_b64,
            )
        },
        require_sig=True,
        pubkey_b64=pub_pem_b64,
    )
    resolved = sc._resolve_ota_artifact(version=version, sha256_override=sha_hex)
    assert resolved["sig"] == valid_sig_b64
    assert resolved["sig_alg"] == "ecdsa-p256-sha256-v1"

    # 2) Assinatura adulterada -> recusa com ValueError genérico
    monkeypatch.setattr(
        sc,
        "s3_client",
        _FakeS3(
            {
                "firmware/v5.24.0/firmware.bin": _make_signed_s3_object(
                    version=version,
                    sha256=sha_hex,
                    file_size=file_size,
                    sig_b64=tampered_sig_b64,
                )
            }
        ),
    )
    with pytest.raises(ValueError, match="Release sem assinatura válida"):
        sc._resolve_ota_artifact(version=version, sha256_override=sha_hex)

    # 3) Chave pública malformada -> ValueError
    monkeypatch.setattr(sc, "OTA_SIGNING_PUBKEY_PEM_B64", "chave-invalida!!!")
    with pytest.raises(ValueError, match="Chave pública"):
        sc._resolve_ota_artifact(version=version, sha256_override=sha_hex)
