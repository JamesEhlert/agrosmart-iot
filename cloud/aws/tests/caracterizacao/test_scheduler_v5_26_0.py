"""
=====================================================================================
ARQUIVO: tests/test_scheduler_v5_26_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-11-22T04:15:00Z (UTC)
PROPÓSITO: Testes unitários offline (pytest, sem rede) para AgroSmart_Scheduler_Logic
           v5.26.0 com Firestore simulado em memória (validando leituras-antes-escritas,
           teto de 300s, cooldown, cota unificada, retry de publish_failed, isolamento
           do titular e expiração de sessão Demo).
=====================================================================================
"""

from __future__ import annotations

import copy
import datetime
import importlib.util
import sys
import types
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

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


class _StubTable:
    def query(self, **kwargs: Any) -> Dict[str, Any]:
        return {"Items": []}


class _StubDynamoResource:
    def Table(self, name: str) -> _StubTable:
        return _StubTable()


class _StubAwsClient:
    def __init__(self, service_name: str) -> None:
        self.service_name = service_name

    def publish(self, **kwargs: Any) -> Dict[str, Any]:
        return {"ok": True}

    def get_parameter(self, **kwargs: Any) -> Dict[str, Any]:
        return {"Parameter": {"Value": "{}"}}


class _StubTimezone(datetime.tzinfo):
    def utcoffset(self, dt: Optional[datetime.datetime]) -> datetime.timedelta:
        return datetime.timedelta(hours=-3)

    def tzname(self, dt: Optional[datetime.datetime]) -> str:
        return "America/Sao_Paulo"

    def dst(self, dt: Optional[datetime.datetime]) -> datetime.timedelta:
        return datetime.timedelta(0)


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
    boto3_mod.resource = lambda service_name, **kwargs: _StubDynamoResource()

    dynamo_mod = types.ModuleType("boto3.dynamodb")
    dynamo_cond_mod = types.ModuleType("boto3.dynamodb.conditions")

    class _StubKey:
        def __init__(self, name: str) -> None:
            self.name = name

        def eq(self, value: Any) -> Tuple[str, Any]:
            return (self.name, value)

    dynamo_cond_mod.Key = _StubKey
    dynamo_mod.conditions = dynamo_cond_mod

    pytz_mod = types.ModuleType("pytz")
    pytz_mod.timezone = lambda name: _StubTimezone()

    google_mod = types.ModuleType("google")
    google_cloud_mod = types.ModuleType("google.cloud")
    gcf_fs_mod = types.ModuleType("google.cloud.firestore")
    gcf_fs_mod.SERVER_TIMESTAMP = "__SERVER_TIMESTAMP__"
    gcf_fs_mod.DELETE_FIELD = "__DELETE_FIELD__"
    gcf_fs_mod.transactional = lambda fn: fn
    gcf_fs_mod.Client = object
    gcf_fs_mod.Transaction = object
    google_cloud_mod.firestore = gcf_fs_mod
    google_mod.cloud = google_cloud_mod

    google_oauth2_mod = types.ModuleType("google.oauth2")
    google_sa_mod = types.ModuleType("google.oauth2.service_account")
    google_sa_mod.Credentials = type(
        "Credentials",
        (),
        {"from_service_account_info": staticmethod(lambda info: info)},
    )
    google_oauth2_mod.service_account = google_sa_mod
    google_mod.oauth2 = google_oauth2_mod

    sys.modules["botocore"] = botocore_mod
    sys.modules["botocore.config"] = botocore_cfg_mod
    sys.modules["botocore.exceptions"] = botocore_exc_mod
    sys.modules["boto3"] = boto3_mod
    sys.modules["boto3.dynamodb"] = dynamo_mod
    sys.modules["boto3.dynamodb.conditions"] = dynamo_cond_mod
    sys.modules["pytz"] = pytz_mod
    sys.modules["google"] = google_mod
    sys.modules["google.cloud"] = google_cloud_mod
    sys.modules["google.cloud.firestore"] = gcf_fs_mod
    sys.modules["google.oauth2"] = google_oauth2_mod
    sys.modules["google.oauth2.service_account"] = google_sa_mod


_install_stubs()

from _caminhos import lambda_path  # noqa: E402

_MODULE_PATH = lambda_path("AgroSmart_Scheduler_Logic", "AgroSmart_Scheduler_Logic.py")
_SPEC = importlib.util.spec_from_file_location("agrosmart_scheduler_v5_26_0", _MODULE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
sched = importlib.util.module_from_spec(_SPEC)
sys.modules["agrosmart_scheduler_v5_26_0"] = sched
_SPEC.loader.exec_module(sched)


# =====================================================================================
# FIRESTORE FAKE EM MEMÓRIA COM AUDITORIA DE LEITURAS/ESCRITAS EM TRANSAÇÃO
# =====================================================================================
def _deep_merge(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if v == sched.firestore.DELETE_FIELD:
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
        self.has_written = False
        self.reads: List[str] = []
        self.writes: List[str] = []

    def record_read(self, path: str) -> None:
        if self.has_written:
            raise AssertionError(
                f"Violação Firestore: leitura em '{path}' após uma escrita na transação!"
            )
        self.reads.append(path)
        self._db.tx_reads.append(path)

    def set(self, doc_ref: "_FakeDocRef", data: Dict[str, Any], merge: bool = False) -> None:
        self.has_written = True
        self.writes.append(doc_ref.path)
        self._db.tx_writes.append(doc_ref.path)
        if merge and doc_ref.path in self._db.docs:
            self._db.docs[doc_ref.path] = _deep_merge(self._db.docs[doc_ref.path], data)
        else:
            self._db.docs[doc_ref.path] = copy.deepcopy(data)

    def update(self, doc_ref: "_FakeDocRef", data: Dict[str, Any]) -> None:
        self.set(doc_ref, data, merge=True)


class _FakeDocRef:
    def __init__(self, db: "_FakeFirestore", path: str, parent: Optional["_FakeColRef"] = None) -> None:
        self._db = db
        self.path = path
        self.id = path.split("/")[-1]
        self.parent = parent

    def collection(self, name: str) -> "_FakeColRef":
        return _FakeColRef(self._db, f"{self.path}/{name}", parent=self)

    def get(self, transaction: Optional[_FakeTransaction] = None) -> _FakeSnap:
        if transaction is not None:
            transaction.record_read(self.path)
        return _FakeSnap(self, self._db.docs.get(self.path))

    def set(self, data: Dict[str, Any], merge: bool = False) -> None:
        if merge and self.path in self._db.docs:
            self._db.docs[self.path] = _deep_merge(self._db.docs[self.path], data)
        else:
            self._db.docs[self.path] = copy.deepcopy(data)


class _FakeColRef:
    def __init__(self, db: "_FakeFirestore", path: str, parent: Optional[_FakeDocRef] = None) -> None:
        self._db = db
        self.path = path
        self.parent = parent

    def document(self, doc_id: str) -> _FakeDocRef:
        return _FakeDocRef(self._db, f"{self.path}/{doc_id}", parent=self)


class _FakeFirestore:
    def __init__(self, initial_docs: Dict[str, Dict[str, Any]]) -> None:
        self.docs: Dict[str, Dict[str, Any]] = copy.deepcopy(initial_docs)
        self.tx_reads: List[str] = []
        self.tx_writes: List[str] = []

    def collection(self, name: str) -> _FakeColRef:
        return _FakeColRef(self, name, parent=None)

    def transaction(self) -> _FakeTransaction:
        return _FakeTransaction(self)


def _base_docs(
    *,
    now_epoch: int,
    schedule_id: str,
    schedule_doc: Dict[str, Any],
    demo_auth: Optional[Dict[str, Any]] = None,
    extra_docs: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Dict[str, Any]]:
    dev_id = "ESP32-AgroSmart-Station-V5"
    docs: Dict[str, Dict[str, Any]] = {
        f"devices/{dev_id}": {
            "owner_uid": "owner-uid-1",
            "settings": {"target_soil_moisture": 60, "telemetry_interval_ms": 30000},
            "state": {"valve_open": False, "valve_pending": False},
            "ota_status": {"in_progress": False, "awaiting_reboot": False},
        },
        f"devices/{dev_id}/demo_view/current": {
            "device_id": dev_id,
            "state": {"valve_open": False, "valve_pending": False},
        },
        f"devices/{dev_id}/schedules/{schedule_id}": schedule_doc,
    }
    if demo_auth is not None:
        docs[f"devices/{dev_id}/private/demo_auth"] = demo_auth
    if extra_docs:
        docs.update(extra_docs)
    return docs


# =====================================================================================
# TESTES DA FASE 1B (SCHEDULER v5.26.0)
# =====================================================================================
def test_env_int_invalid_never_breaks_and_respects_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_SCHED_INT", "nao-e-numero")
    assert sched._env_int("TEST_SCHED_INT", 300, min_val=1, max_val=900) == 300

    monkeypatch.setenv("TEST_SCHED_INT", "9999")
    assert sched._env_int("TEST_SCHED_INT", 300, min_val=1, max_val=900) == 300

    monkeypatch.setenv("TEST_SCHED_INT", "0")
    assert sched._env_int("TEST_SCHED_INT", 300, min_val=1, max_val=900) == 300

    monkeypatch.setenv("TEST_SCHED_INT", "180")
    assert sched._env_int("TEST_SCHED_INT", 300, min_val=1, max_val=900) == 180


def test_evaluate_demo_schedule_limits_pure_edge_cases() -> None:
    now = 1_800_000_000

    # Valores ausentes, negativos ou de tipo inválido valem 0
    assert sched._evaluate_demo_schedule_limits(
        {"demo_last_on_epoch": -50, "demo_on_seconds_used": "invalido"},
        300,
        now,
    ) == (True, None, None)

    # Cooldown ativo (< 60s)
    assert sched._evaluate_demo_schedule_limits(
        {"demo_last_on_epoch": now - 45, "demo_on_seconds_used": 300},
        300,
        now,
    ) == (False, "demo_cooldown", 15)

    # Cooldown exato (60s) liberado
    assert sched._evaluate_demo_schedule_limits(
        {"demo_last_on_epoch": now - 60, "demo_on_seconds_used": 300},
        300,
        now,
    ) == (True, None, None)

    # Cota exata (1500 + 300 = 1800) permitida; 1700 + 300 bloqueada
    assert sched._evaluate_demo_schedule_limits(
        {"demo_last_on_epoch": now - 120, "demo_on_seconds_used": 1500},
        300,
        now,
    ) == (True, None, None)
    assert sched._evaluate_demo_schedule_limits(
        {"demo_last_on_epoch": now - 120, "demo_on_seconds_used": 1700},
        300,
        now,
    ) == (False, "demo_quota_exhausted", None)


def test_demo_schedule_15min_is_capped_to_300s_and_charges_300s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(sched.time, "time", lambda: now)

    sid = "dsid-111122223333444455556666"
    dev_id = "ESP32-AgroSmart-Station-V5"
    sched_id = f"demo-{sid}-0"

    db = _FakeFirestore(
        _base_docs(
            now_epoch=now,
            schedule_id=sched_id,
            schedule_doc={
                "label": "Agenda Demo 15 min legada",
                "time": "08:00",
                "days": [1, 2, 3, 4, 5],
                "duration_minutes": 15,
                "enabled": True,
                "created_by_demo": True,
                "demo_session_id": sid,
            },
            demo_auth={
                "pass_claimed": True,
                "session_id": sid,
                "expires_epoch": now + 3600,
                "demo_on_seconds_used": 0,
                "demo_last_on_epoch": 0,
            },
        )
    )

    device_ref = db.collection("devices").document(dev_id)
    schedule_ref = device_ref.collection("schedules").document(sched_id)
    now_local = datetime.datetime(2026, 11, 23, 8, 0, tzinfo=_StubTimezone())

    status, detail, eff_dur, issued, expires = sched._atomic_reserve_and_create_scheduled_command(
        db=db,
        device_ref=device_ref,
        command_id="sched-demo-cap-1",
        duration_s=900,
        schedule_ref=schedule_ref,
        schedule_label="Agenda Demo 15 min legada",
        now_local=now_local,
        expected_sched_time="08:00",
        expected_day_flutter=1,
    )

    assert status == "created"
    assert detail is None
    assert eff_dur == 300
    assert issued == now
    assert expires == now + sched.COMMAND_TTL_SECONDS

    cmd_doc = db.docs[f"devices/{dev_id}/commands/sched-demo-cap-1"]
    assert cmd_doc["duration"] == 300
    assert cmd_doc["requested_duration"] == 300

    auth_after = db.docs[f"devices/{dev_id}/private/demo_auth"]
    assert auth_after["demo_on_seconds_used"] == 300
    assert auth_after["demo_last_on_epoch"] == now


def test_demo_schedule_cooldown_returns_demo_limit_and_preserves_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(sched.time, "time", lambda: now)

    sid = "dsid-111122223333444455556666"
    dev_id = "ESP32-AgroSmart-Station-V5"
    sched_id = f"demo-{sid}-1"

    db = _FakeFirestore(
        _base_docs(
            now_epoch=now,
            schedule_id=sched_id,
            schedule_doc={
                "label": "Segunda Agenda Demo",
                "time": "08:01",
                "days": [1],
                "duration_minutes": 5,
                "enabled": True,
                "created_by_demo": True,
                "demo_session_id": sid,
            },
            demo_auth={
                "pass_claimed": True,
                "session_id": sid,
                "expires_epoch": now + 3600,
                "demo_on_seconds_used": 300,
                "demo_last_on_epoch": now - 30,
            },
        )
    )

    state_before = copy.deepcopy(db.docs[f"devices/{dev_id}"]["state"])
    device_ref = db.collection("devices").document(dev_id)
    schedule_ref = device_ref.collection("schedules").document(sched_id)
    now_local = datetime.datetime(2026, 11, 23, 8, 1, tzinfo=_StubTimezone())

    status, detail, eff_dur, _, _ = sched._atomic_reserve_and_create_scheduled_command(
        db=db,
        device_ref=device_ref,
        command_id="sched-demo-cd-1",
        duration_s=300,
        schedule_ref=schedule_ref,
        schedule_label="Segunda Agenda Demo",
        now_local=now_local,
        expected_sched_time="08:01",
        expected_day_flutter=1,
    )

    assert status == "demo_limit"
    assert detail == "demo_cooldown"
    assert eff_dur == 300
    assert db.docs[f"devices/{dev_id}"]["state"] == state_before
    assert db.docs[f"devices/{dev_id}/schedules/{sched_id}"]["enabled"] is True
    assert db.docs[f"devices/{dev_id}/private/demo_auth"]["demo_on_seconds_used"] == 300
    assert f"devices/{dev_id}/commands/sched-demo-cd-1" not in db.docs

    hist = db.docs[f"devices/{dev_id}/history/cmd-sched-demo-cd-1"]
    assert hist["type"] == "skipped"
    assert hist["schedule_skip_final"] is True
    assert hist["extra"]["reason"] == "demo_cooldown"
    assert "aguarde 30s" in hist["message"]


def test_demo_schedule_quota_1700_plus_300_returns_demo_quota_exhausted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(sched.time, "time", lambda: now)

    sid = "dsid-111122223333444455556666"
    dev_id = "ESP32-AgroSmart-Station-V5"
    sched_id = f"demo-{sid}-2"

    db = _FakeFirestore(
        _base_docs(
            now_epoch=now,
            schedule_id=sched_id,
            schedule_doc={
                "label": "Agenda Cota Excedida",
                "time": "09:00",
                "days": [1],
                "duration_minutes": 5,
                "enabled": True,
                "created_by_demo": True,
                "demo_session_id": sid,
            },
            demo_auth={
                "pass_claimed": True,
                "session_id": sid,
                "expires_epoch": now + 3600,
                "demo_on_seconds_used": 1700,
                "demo_last_on_epoch": now - 300,
            },
        )
    )

    state_before = copy.deepcopy(db.docs[f"devices/{dev_id}"]["state"])
    device_ref = db.collection("devices").document(dev_id)
    schedule_ref = device_ref.collection("schedules").document(sched_id)
    now_local = datetime.datetime(2026, 11, 23, 9, 0, tzinfo=_StubTimezone())

    status, detail, _, _, _ = sched._atomic_reserve_and_create_scheduled_command(
        db=db,
        device_ref=device_ref,
        command_id="sched-demo-quota-1",
        duration_s=300,
        schedule_ref=schedule_ref,
        schedule_label="Agenda Cota Excedida",
        now_local=now_local,
        expected_sched_time="09:00",
        expected_day_flutter=1,
    )

    assert status == "demo_limit"
    assert detail == "demo_quota_exhausted"
    assert db.docs[f"devices/{dev_id}"]["state"] == state_before
    assert db.docs[f"devices/{dev_id}/private/demo_auth"]["demo_on_seconds_used"] == 1700
    hist = db.docs[f"devices/{dev_id}/history/cmd-sched-demo-quota-1"]
    assert hist["extra"]["reason"] == "demo_quota_exhausted"
    assert hist["schedule_skip_final"] is True


def test_demo_schedule_publish_failed_retry_does_not_charge_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(sched.time, "time", lambda: now)

    sid = "dsid-111122223333444455556666"
    dev_id = "ESP32-AgroSmart-Station-V5"
    sched_id = f"demo-{sid}-3"
    cmd_id = "sched-demo-retry-1"

    db = _FakeFirestore(
        _base_docs(
            now_epoch=now,
            schedule_id=sched_id,
            schedule_doc={
                "label": "Agenda Demo Retry",
                "time": "08:00",
                "days": [1],
                "duration_minutes": 5,
                "enabled": True,
                "created_by_demo": True,
                "demo_session_id": sid,
            },
            demo_auth={
                "pass_claimed": True,
                "session_id": sid,
                "expires_epoch": now + 3600,
                "demo_on_seconds_used": 1800,
                "demo_last_on_epoch": now - 10,
            },
            extra_docs={
                f"devices/{dev_id}/commands/{cmd_id}": {
                    "device_id": dev_id,
                    "command_id": cmd_id,
                    "status": "publish_failed",
                    "last_status": "publish_failed",
                    "requested_duration": 300,
                    "created_epoch": now - 10,
                    "on_expires_epoch": now + 110,
                    "retry_count": 0,
                }
            },
        )
    )

    device_ref = db.collection("devices").document(dev_id)
    schedule_ref = device_ref.collection("schedules").document(sched_id)
    now_local = datetime.datetime(2026, 11, 23, 8, 1, tzinfo=_StubTimezone())

    status, detail, eff_dur, _, _ = sched._atomic_reserve_and_create_scheduled_command(
        db=db,
        device_ref=device_ref,
        command_id=cmd_id,
        duration_s=300,
        schedule_ref=schedule_ref,
        schedule_label="Agenda Demo Retry",
        now_local=now_local,
        expected_sched_time="08:00",
        expected_day_flutter=1,
    )

    assert status == "created"
    assert detail is None
    assert eff_dur == 300
    assert db.docs[f"devices/{dev_id}/commands/{cmd_id}"]["retry_count"] == 1
    assert db.docs[f"devices/{dev_id}/private/demo_auth"]["demo_on_seconds_used"] == 1800
    assert f"devices/{dev_id}/private/demo_auth" not in db.tx_writes


def test_owner_schedule_neither_reads_nor_modifies_demo_counters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(sched.time, "time", lambda: now)

    dev_id = "ESP32-AgroSmart-Station-V5"
    sched_id = "owner-sched-1"
    demo_auth_path = f"devices/{dev_id}/private/demo_auth"

    db = _FakeFirestore(
        _base_docs(
            now_epoch=now,
            schedule_id=sched_id,
            schedule_doc={
                "label": "Rega Titular 15 min",
                "time": "06:00",
                "days": [1, 3, 5],
                "duration_minutes": 15,
                "enabled": True,
                "created_by_demo": False,
            },
            demo_auth={
                "pass_claimed": True,
                "session_id": "dsid-aaaaaaaaaaaaaaaaaaaaaaaa",
                "expires_epoch": now + 3600,
                "demo_on_seconds_used": 1800,
                "demo_last_on_epoch": now - 5,
            },
        )
    )

    auth_before = copy.deepcopy(db.docs[demo_auth_path])
    device_ref = db.collection("devices").document(dev_id)
    schedule_ref = device_ref.collection("schedules").document(sched_id)
    now_local = datetime.datetime(2026, 11, 23, 6, 0, tzinfo=_StubTimezone())

    status, detail, eff_dur, _, _ = sched._atomic_reserve_and_create_scheduled_command(
        db=db,
        device_ref=device_ref,
        command_id="sched-owner-1",
        duration_s=900,
        schedule_ref=schedule_ref,
        schedule_label="Rega Titular 15 min",
        now_local=now_local,
        expected_sched_time="06:00",
        expected_day_flutter=1,
    )

    assert status == "created"
    assert detail is None
    assert eff_dur == 900
    assert demo_auth_path not in db.tx_reads
    assert demo_auth_path not in db.tx_writes
    assert db.docs[demo_auth_path] == auth_before


def test_expired_demo_session_still_pauses_schedule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(sched.time, "time", lambda: now)

    sid = "dsid-111122223333444455556666"
    dev_id = "ESP32-AgroSmart-Station-V5"
    sched_id = f"demo-{sid}-4"

    db = _FakeFirestore(
        _base_docs(
            now_epoch=now,
            schedule_id=sched_id,
            schedule_doc={
                "label": "Agenda Demo Expirada",
                "time": "10:00",
                "days": [1],
                "duration_minutes": 5,
                "enabled": True,
                "created_by_demo": True,
                "demo_session_id": sid,
            },
            demo_auth={
                "pass_claimed": True,
                "session_id": sid,
                "expires_epoch": now,  # corte inclusivo: now >= expires_epoch => expirado
                "demo_on_seconds_used": 0,
                "demo_last_on_epoch": 0,
            },
        )
    )

    device_ref = db.collection("devices").document(dev_id)
    schedule_ref = device_ref.collection("schedules").document(sched_id)
    now_local = datetime.datetime(2026, 11, 23, 10, 0, tzinfo=_StubTimezone())

    status, detail, _, _, _ = sched._atomic_reserve_and_create_scheduled_command(
        db=db,
        device_ref=device_ref,
        command_id="sched-demo-exp-1",
        duration_s=300,
        schedule_ref=schedule_ref,
        schedule_label="Agenda Demo Expirada",
        now_local=now_local,
        expected_sched_time="10:00",
        expected_day_flutter=1,
    )

    assert status == "demo_schedule_expired"
    assert "expirado" in (detail or "")
    assert db.docs[f"devices/{dev_id}/schedules/{sched_id}"]["enabled"] is False
    assert f"devices/{dev_id}/commands/sched-demo-exp-1" not in db.docs
