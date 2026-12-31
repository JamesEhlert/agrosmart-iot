"""
=====================================================================================
ARQUIVO: tests/test_scheduler_v5_28_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-11-30T23:30:00Z (UTC)
PROPÓSITO: Testes offline (pytest, sem rede e sem válvula) do Scheduler_Logic v5.28.0:
           agendas no horário local de cada estação (`settings.timezone_offset`).
           Relógio fixo + Firestore/IoT/telemetria/HTTP falsos; roda o ciclo inteiro
           (`lambda_handler`) e confere o que seria publicado.
=====================================================================================
"""

from __future__ import annotations

import copy
import datetime
import importlib.util
import io
import json
import re
import sys
import types
from typing import Any, Dict, List, Optional, Tuple

import pytest

UTC = datetime.timezone.utc


# =====================================================================================
# STUBS DE DEPENDÊNCIAS CLOUD (ANTES DO IMPORT DO MÓDULO)
# =====================================================================================
class _StubTimezone(datetime.tzinfo):
    """America/Sao_Paulo sem horário de verão (como desde 2019): UTC−3 fixo."""

    def utcoffset(self, dt: Optional[datetime.datetime]) -> datetime.timedelta:
        return datetime.timedelta(hours=-3)

    def tzname(self, dt: Optional[datetime.datetime]) -> str:
        return "America/Sao_Paulo"

    def dst(self, dt: Optional[datetime.datetime]) -> datetime.timedelta:
        return datetime.timedelta(0)


class _StubAny:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def Table(self, name: str) -> "_StubAny":
        return self


def _install_stubs() -> None:
    mods = {}
    for name in [
        "botocore", "botocore.config", "botocore.exceptions", "boto3", "boto3.dynamodb",
        "boto3.dynamodb.conditions", "pytz", "google", "google.cloud",
        "google.cloud.firestore", "google.oauth2", "google.oauth2.service_account",
    ]:
        mods[name] = types.ModuleType(name)
    mods["botocore.config"].Config = _StubAny
    mods["botocore.exceptions"].ClientError = Exception
    mods["boto3"].client = lambda *a, **k: _StubAny()
    mods["boto3"].resource = lambda *a, **k: _StubAny()
    mods["boto3.dynamodb.conditions"].Key = _StubAny
    mods["pytz"].timezone = lambda name: _StubTimezone()
    fs = mods["google.cloud.firestore"]
    fs.SERVER_TIMESTAMP = "__SERVER_TIMESTAMP__"
    fs.DELETE_FIELD = "__DELETE_FIELD__"
    fs.transactional = lambda fn: fn
    fs.Client = object
    fs.Transaction = object
    mods["google.cloud"].firestore = fs
    mods["google"].cloud = mods["google.cloud"]
    mods["google.oauth2.service_account"].Credentials = _StubAny
    mods["google.oauth2"].service_account = mods["google.oauth2.service_account"]
    mods["google"].oauth2 = mods["google.oauth2"]
    sys.modules.update(mods)


_install_stubs()

from _caminhos import lambda_path  # noqa: E402

_MODULE_PATH = lambda_path("AgroSmart_Scheduler_Logic", "AgroSmart_Scheduler_Logic.py")
_SPEC = importlib.util.spec_from_file_location("agrosmart_scheduler_v5_28_0", _MODULE_PATH)
assert _SPEC is not None and _SPEC.loader is not None
sched = importlib.util.module_from_spec(_SPEC)
sys.modules["agrosmart_scheduler_v5_28_0"] = sched
_SPEC.loader.exec_module(sched)


# =====================================================================================
# FIRESTORE FALSO EM MEMÓRIA (documentos, consultas collection_group e transações)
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


class _Snap:
    def __init__(self, ref: "_DocRef", data: Optional[Dict[str, Any]]) -> None:
        self.reference = ref
        self.id = ref.id
        self._data = copy.deepcopy(data) if data is not None else None

    @property
    def exists(self) -> bool:
        return self._data is not None

    def to_dict(self) -> Optional[Dict[str, Any]]:
        return copy.deepcopy(self._data) if self._data is not None else None


class _Tx:
    def __init__(self, db: "_FakeDb") -> None:
        self._db = db
        self.has_written = False

    def record_read(self, path: str) -> None:
        assert not self.has_written, f"leitura em {path} depois de escrita na transação"

    def set(self, ref: "_DocRef", data: Dict[str, Any], merge: bool = False) -> None:
        self.has_written = True
        ref.set(data, merge=merge)

    def update(self, ref: "_DocRef", data: Dict[str, Any]) -> None:
        self.set(ref, data, merge=True)


class _DocRef:
    def __init__(self, db: "_FakeDb", path: str) -> None:
        self._db = db
        self.path = path
        self.id = path.split("/")[-1]

    @property
    def parent(self) -> "_ColRef":
        return _ColRef(self._db, self.path.rsplit("/", 1)[0])

    def collection(self, name: str) -> "_ColRef":
        return _ColRef(self._db, f"{self.path}/{name}")

    def get(self, transaction: Optional[_Tx] = None) -> _Snap:
        if transaction is not None:
            transaction.record_read(self.path)
        return _Snap(self, self._db.docs.get(self.path))

    def set(self, data: Dict[str, Any], merge: bool = False) -> None:
        if merge and self.path in self._db.docs:
            self._db.docs[self.path] = _deep_merge(self._db.docs[self.path], data)
        else:
            self._db.docs[self.path] = copy.deepcopy(data)


class _ColRef:
    def __init__(self, db: "_FakeDb", path: str) -> None:
        self._db = db
        self.path = path

    @property
    def parent(self) -> Optional[_DocRef]:
        if "/" not in self.path:
            return None
        return _DocRef(self._db, self.path.rsplit("/", 1)[0])

    def document(self, doc_id: str) -> _DocRef:
        return _DocRef(self._db, f"{self.path}/{doc_id}")

    def select(self, fields: List[str]) -> "_Query":
        return _Query(self._db, kind="collection", name=self.path)


class _Query:
    def __init__(self, db: "_FakeDb", kind: str, name: str) -> None:
        self._db = db
        self.kind = kind
        self.name = name
        self.filters: List[Tuple[str, str, Any]] = []
        self.max_items: Optional[int] = None

    def where(self, field: str, op: str, value: Any) -> "_Query":
        self.filters.append((field, op, value))
        return self

    def limit(self, n: int) -> "_Query":
        self.max_items = n
        return self

    def _match(self, data: Dict[str, Any]) -> bool:
        for field, op, value in self.filters:
            cur = data.get(field)
            if op == "==" and cur != value:
                return False
            if op == "array_contains" and not (isinstance(cur, list) and value in cur):
                return False
            if op == "in" and cur not in value:
                return False
        return True

    def stream(self):
        if self.kind == "collection":
            if self._db.fail_devices_scan:
                raise RuntimeError("falha simulada ao listar devices")
            self._db.device_scans += 1
            paths = [p for p in sorted(self._db.docs) if p.count("/") == 1 and p.startswith(self.name + "/")]
        else:
            self._db.group_queries.append(copy.deepcopy(self.filters))
            paths = [
                p for p in sorted(self._db.docs)
                if p.count("/") >= 3 and p.split("/")[-2] == self.name and self._match(self._db.docs[p])
            ]
        if self.max_items is not None:
            paths = paths[: self.max_items]
        return iter([_Snap(_DocRef(self._db, p), self._db.docs[p]) for p in paths])


class _FakeDb:
    def __init__(self, docs: Dict[str, Dict[str, Any]]) -> None:
        self.docs = copy.deepcopy(docs)
        self.group_queries: List[List[Tuple[str, str, Any]]] = []
        self.device_scans = 0
        self.fail_devices_scan = False

    def collection(self, name: str) -> _ColRef:
        return _ColRef(self, name)

    def collection_group(self, name: str) -> _Query:
        return _Query(self, kind="group", name=name)

    def transaction(self) -> _Tx:
        return _Tx(self)


def _station(dev_id: str, tz_offset: Any = "__ausente__", **settings_extra: Any) -> Dict[str, Dict[str, Any]]:
    settings: Dict[str, Any] = {"target_soil_moisture": 60, "telemetry_interval_ms": 30000}
    if tz_offset != "__ausente__":
        settings["timezone_offset"] = tz_offset
    settings.update(settings_extra)
    return {
        f"devices/{dev_id}": {
            "owner_uid": "owner-uid-1",
            "settings": settings,
            "state": {"valve_open": False, "valve_pending": False},
            "ota_status": {"in_progress": False, "awaiting_reboot": False},
        },
        f"devices/{dev_id}/demo_view/current": {"device_id": dev_id, "state": {"valve_open": False}},
    }


def _schedule(dev_id: str, sched_id: str, hhmm: str, days: List[int]) -> Dict[str, Dict[str, Any]]:
    return {
        f"devices/{dev_id}/schedules/{sched_id}": {
            "label": f"Rega {hhmm}",
            "time": hhmm,
            "days": days,
            "duration_minutes": 1,
            "enabled": True,
        }
    }


# =====================================================================================
# AMBIENTE DO CICLO (relógio fixo, IoT/telemetria/histórico falsos)
# =====================================================================================
class _Ambiente:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, db: _FakeDb) -> None:
        self.mp = monkeypatch
        self.db = db
        self.published: List[Dict[str, Any]] = []
        self.history: List[Dict[str, Any]] = []
        self.logs: List[Dict[str, Any]] = []
        monkeypatch.setattr(sched, "get_firestore_client", lambda: db)
        monkeypatch.setattr(sched, "_expire_scheduled_confirmations", lambda d, e: 0)
        monkeypatch.setattr(sched, "_expire_unacked_manual_commands", lambda d, e, dry_run=False: (0, 0))
        # v5.36.0: a varredura de ocorrência perdida tem testes próprios (test_scheduler_v5_36_0.py)
        monkeypatch.setattr(sched, "_sweep_missed_occurrences", lambda *a, **k: (0, 0, []))
        monkeypatch.setattr(
            sched,
            "get_latest_telemetry_snapshot",
            lambda device_id, settings=None: (
                {"soil_moisture": 20.0, "rain_detected": False, "soil_fault": False}, 180
            ),
        )
        monkeypatch.setattr(sched, "publish_iot_command", lambda dev, payload: self.published.append(payload) or "ok")
        monkeypatch.setattr(sched, "_update_schedule_confirmation", lambda *a, **k: None)
        monkeypatch.setattr(sched, "save_history_log", lambda *a, **k: self.history.append({"args": a, **k}) or True)

    def tick(self, iso_utc: str) -> Dict[str, Any]:
        now = datetime.datetime.fromisoformat(iso_utc).replace(tzinfo=UTC)
        self.mp.setattr(sched, "_utcnow", lambda: now)
        self.mp.setattr(sched.time, "time", lambda: now.timestamp())
        buf = io.StringIO()
        old_stdout = sys.stdout
        sys.stdout = buf
        try:
            result = sched.lambda_handler({}, None)
        finally:
            sys.stdout = old_stdout
        for line in buf.getvalue().splitlines():
            try:
                self.logs.append(json.loads(line))
            except ValueError:
                pass
        return json.loads(result["body"])

    def published_ids(self) -> List[str]:
        return [p["schedule_id"] for p in self.published]


@pytest.fixture(autouse=True)
def _limpa_cache():
    sched._tz_offsets_cache["offsets"] = None
    sched._tz_offsets_cache["expires_mono"] = 0.0
    yield
    sched._tz_offsets_cache["offsets"] = None
    sched._tz_offsets_cache["expires_mono"] = 0.0


# 2026-11-30 é segunda-feira (day_flutter 1); 2026-11-29 é domingo (7).
SEG = 1
DOM = 7


# =====================================================================================
# FUNÇÕES PURAS
# =====================================================================================
def test_parse_tz_offset_aceita_so_inteiros_validos() -> None:
    assert sched._parse_tz_offset(-4, -3) == -4
    assert sched._parse_tz_offset(14, -3) == 14
    assert sched._parse_tz_offset(-12, -3) == -12
    assert sched._parse_tz_offset(-4.0, -3) == -4
    for invalido in [None, "-4", True, False, 3.5, 15, -13, float("nan"), {}, []]:
        assert sched._parse_tz_offset(invalido, -3) == -3, invalido


def test_default_offset_vem_do_tz_name_e_vale_menos_3() -> None:
    assert sched._default_tz_offset_hours(datetime.datetime(2026, 11, 30, 9, 0, tzinfo=UTC)) == -3


def test_local_slot_virada_de_dia_e_tolerancia() -> None:
    # 04:59Z de segunda = domingo 23:59 em UTC−5
    sl = sched._local_slot(datetime.datetime(2026, 11, 30, 4, 59, 30, tzinfo=UTC), -5)
    assert sl["day_flutter"] == DOM
    assert sl["candidate_times"] == ["23:59", "23:58"]
    # 05:00Z de segunda = segunda 00:00 em UTC−5: o minuto anterior é de outro dia (fica de fora)
    sl = sched._local_slot(datetime.datetime(2026, 11, 30, 5, 0, 10, tzinfo=UTC), -5)
    assert sl["day_flutter"] == SEG
    assert sl["candidate_times"] == ["00:00"]


def test_command_id_de_menos_3_igual_ao_da_v5_27_0() -> None:
    # Valor de referência gerado pela v5.27.0 implantada (pytz real, America/Sao_Paulo)
    # para a agenda "agenda-a" às 06:00 de 2026-11-30.
    now_local = sched._station_now(datetime.datetime(2026, 11, 30, 9, 0, tzinfo=UTC), -3)
    assert sched.build_command_id("agenda-a", now_local, "06:00") == "sched-bce8fd58ee21d9a5"


# =====================================================================================
# CICLO COMPLETO (lambda_handler)
# =====================================================================================
def test_estacao_menos_3_dispara_as_09z_com_id_da_v5_27_0(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-sp", -3), **_schedule("est-sp", "agenda-a", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    body = amb.tick("2026-11-30T09:00:20")
    assert body["executed"] == 1
    assert amb.published[0]["command_id"] == "sched-bce8fd58ee21d9a5"
    assert amb.published[0]["schedule_id"] == "agenda-a"


def test_estacao_menos_4_dispara_as_10z_e_nao_as_09z(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-ms", -4), **_schedule("est-ms", "agenda-ms", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    assert amb.tick("2026-11-30T09:00:20")["executed"] == 0
    assert amb.published == []
    assert amb.tick("2026-11-30T10:00:20")["executed"] == 1
    assert amb.published_ids() == ["agenda-ms"]


def test_duas_estacoes_mesmo_horario_local_cada_uma_no_seu_fuso(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {
        **_station("est-sp", -3), **_schedule("est-sp", "agenda-sp", "06:00", [SEG]),
        **_station("est-ms", -4), **_schedule("est-ms", "agenda-ms", "06:00", [SEG]),
    }
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    monkeypatch.setattr(sched, "LOG_LEVEL", "DEBUG")
    amb.tick("2026-11-30T09:00:20")
    assert amb.published_ids() == ["agenda-sp"]
    # Às 10:00Z o grupo −4 procura "06:00" e ACHA também a agenda da estação −3:
    # ela tem de ser recusada pela checagem do fuso da estação (sem rega duplicada).
    amb.tick("2026-11-30T10:00:20")
    assert amb.published_ids() == ["agenda-sp", "agenda-ms"]
    pulos = [l for l in amb.logs if l.get("event_name") == "schedule_skipped_other_tz_group"]
    # 09:00Z: o grupo −3 acha a agenda da estação −4 e recusa; 10:00Z: o inverso
    assert [(l["schedule_id"], l["tz_offset"], l["device_tz_offset"]) for l in pulos] == [
        ("agenda-ms", -3, -4),
        ("agenda-sp", -4, -3),
    ]


def test_duas_estacoes_no_mesmo_ciclo_em_fusos_diferentes(monkeypatch: pytest.MonkeyPatch) -> None:
    # 09:00Z = 06:00 em −3 e 05:00 em −4: as duas disparam no mesmo ciclo
    docs = {
        **_station("est-sp", -3), **_schedule("est-sp", "agenda-sp", "06:00", [SEG]),
        **_station("est-ms", -4), **_schedule("est-ms", "agenda-ms", "05:00", [SEG]),
    }
    db = _FakeDb(docs)
    amb = _Ambiente(monkeypatch, db)
    body = amb.tick("2026-11-30T09:00:20")
    assert body["executed"] == 2
    assert sorted(amb.published_ids()) == ["agenda-ms", "agenda-sp"]
    assert body["tz_groups"] == [-4, -3]
    consultados = sorted(tuple(next(v for f, o, v in q if f == "time")) for q in db.group_queries)
    assert consultados == [("05:00", "04:59"), ("06:00", "05:59")]


def test_virada_de_dia_domingo_23h59_em_menos_5(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-ac", -5), **_schedule("est-ac", "agenda-ac", "23:59", [DOM])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    # segunda 04:59Z = domingo 23:59 no Acre
    assert amb.tick("2026-11-30T04:59:15")["executed"] == 1
    cmd = amb.db.docs["devices/est-ac/commands/" + amb.published[0]["command_id"]]
    assert cmd["schedule"]["local_time"].startswith("2026-11-29T23:59")
    assert cmd["schedule"]["local_time"].endswith("-05:00")
    # o command_id usa a data LOCAL (domingo, 29/11)
    esperado = sched.build_command_id(
        "agenda-ac", datetime.datetime(2026, 11, 29, 23, 59, tzinfo=datetime.timezone(datetime.timedelta(hours=-5))), "23:59"
    )
    assert amb.published[0]["command_id"] == esperado


def test_minuto_de_tolerancia_dispara_uma_vez_so(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-ms", -4), **_schedule("est-ms", "agenda-ms", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    # o EventBridge "perdeu" o ciclo das 10:00Z; o das 10:01Z recupera a ocorrência
    assert amb.tick("2026-11-30T10:01:05")["executed"] == 1
    # ciclos repetidos não disparam de novo (mesmo command_id = idempotência)
    amb.tick("2026-11-30T10:01:40")
    amb.tick("2026-11-30T10:02:05")
    assert len(amb.published) == 1


def test_ciclo_repetido_no_mesmo_minuto_vira_duplicata(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-ms", -4), **_schedule("est-ms", "agenda-ms", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    amb.tick("2026-11-30T10:00:05")
    body = amb.tick("2026-11-30T10:00:50")
    assert body["executed"] == 0 and body["duplicates"] == 1
    assert len(amb.published) == 1


@pytest.mark.parametrize("valor", ["__ausente__", None, "-4", True, 3.5, 99])
def test_estacao_sem_fuso_valido_segue_menos_3(monkeypatch: pytest.MonkeyPatch, valor: Any) -> None:
    docs = {**_station("est-x", valor), **_schedule("est-x", "agenda-x", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    assert amb.tick("2026-11-30T10:00:20")["executed"] == 0  # não trata como −4
    assert amb.tick("2026-11-30T09:00:20")["executed"] == 1


def test_falha_ao_listar_estacoes_cai_no_grupo_padrao(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-sp", -3), **_schedule("est-sp", "agenda-sp", "06:00", [SEG])}
    db = _FakeDb(docs)
    db.fail_devices_scan = True
    amb = _Ambiente(monkeypatch, db)
    body = amb.tick("2026-11-30T09:00:20")
    assert body["executed"] == 1
    assert any(l.get("event_name") == "tz_offsets_discovery_failed" for l in amb.logs)
    tick = next(l for l in amb.logs if l.get("event_name") == "scheduler_tick")
    assert tick["tz_source"] == "fallback"


def test_cache_dos_fusos_evita_reler_estacoes(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-sp", -3)}
    db = _FakeDb(docs)
    amb = _Ambiente(monkeypatch, db)
    # v5.30.0: nos minutos múltiplos de 5 o agendador também varre as estações (comandos sem
    # confirmação e OTA parado). Este teste mede só o cache dos fusos, então usa minutos 1, 2 e 3.
    amb.tick("2026-11-30T09:01:20")
    amb.tick("2026-11-30T09:02:20")
    assert db.device_scans == 1  # o segundo ciclo (dentro de 60 s monotônicos) usa o cache
    monkeypatch.setattr(sched, "TZ_OFFSET_CACHE_TTL_SEC", 0)
    sched._tz_offsets_cache["expires_mono"] = 0.0
    amb.tick("2026-11-30T09:03:20")
    assert db.device_scans == 2


def test_fuso_alterado_entre_consulta_e_transacao_nao_dispara(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-ms", -3), **_schedule("est-ms", "agenda-ms", "06:00", [SEG])}
    db = _FakeDb(docs)
    monkeypatch.setattr(sched.time, "time", lambda: 1_800_000_000)
    dev = db.collection("devices").document("est-ms")
    status, detail, *_ = sched._atomic_reserve_and_create_scheduled_command(
        db=db,
        device_ref=dev,
        command_id="sched-teste-tz",
        duration_s=60,
        schedule_ref=dev.collection("schedules").document("agenda-ms"),
        schedule_label="Rega",
        now_local=sched._station_now(datetime.datetime(2026, 11, 30, 10, 0, tzinfo=UTC), -4),
        expected_sched_time="06:00",
        expected_day_flutter=SEG,
        expected_tz_offset=-4,
        default_tz_offset=-3,
    )
    assert (status, detail) == ("schedule_disabled_or_changed", "timezone_changed")
    assert "devices/est-ms/commands/sched-teste-tz" not in db.docs
    assert db.docs["devices/est-ms"]["state"] == {"valve_open": False, "valve_pending": False}


def test_logs_trazem_os_grupos_e_o_tz_offset(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-ms", -4), **_schedule("est-ms", "agenda-ms", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    amb.tick("2026-11-30T10:00:20")
    tick = next(l for l in amb.logs if l.get("event_name") == "scheduler_tick")
    # O contrato de fuso vale da v5.28.0 em diante: confere o formato, não uma versão fixa.
    assert re.fullmatch(r"v5\.(2[89]|[3-9]\d)\.\d+", tick["fw_backend"])
    assert tick["tz_groups"] == [
        {"tz_offset": -4, "now_local": "2026-11-30T06:00:20-04:00", "day_flutter": SEG,
         "candidate_times": ["06:00", "05:59"]}
    ]
    fim = next(l for l in amb.logs if l.get("event_name") == "scheduler_cycle_completed")
    assert fim["executed"] == 1 and "tz_offset" not in fim


# =====================================================================================
# PREVISÃO DE CHUVA EM UTC
# =====================================================================================
class _FakeResp:
    def __init__(self, payload: Dict[str, Any]) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeResp":
        return self

    def __exit__(self, *exc: Any) -> None:
        return None


def _previsao(monkeypatch: pytest.MonkeyPatch, probs_por_hora_utc: Dict[int, int]) -> List[str]:
    urls: List[str] = []
    times = [f"2026-11-30T{h:02d}:00" for h in range(24)] + [f"2026-12-01T{h:02d}:00" for h in range(24)]
    probs = [probs_por_hora_utc.get(i, 0) for i in range(48)]

    def fake_urlopen(req: Any, timeout: int = 5) -> _FakeResp:
        urls.append(req.full_url)
        return _FakeResp({"hourly": {"time": times, "precipitation_probability": probs}})

    monkeypatch.setattr(sched.urllib.request, "urlopen", fake_urlopen)
    sched._cycle_weather_cache.clear()
    return urls


def test_previsao_pede_gmt_e_compara_em_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    # Estação UTC−4, 06:00 local = 10:00Z. Chuva de 90% às 12:00Z (dentro da janela de 3 h).
    urls = _previsao(monkeypatch, {12: 90})
    agora = sched._station_now(datetime.datetime(2026, 11, 30, 10, 0, tzinfo=UTC), -4)
    pula, motivo = sched.check_rain_forecast(-20.0, -51.0, agora)
    assert pula is True and "90%" in motivo
    assert "timezone=" not in urls[0]  # sem timezone = GMT (padrão da Open-Meteo)


def test_previsao_ignora_chuva_fora_da_janela_em_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    # 90% às 06:00Z: na v5.27.0 (horários de Brasília × "agora" local −4 = 06:00) isso entraria
    # na janela por engano; em UTC está 4 h antes de 10:00Z e fica de fora.
    _previsao(monkeypatch, {6: 90, 11: 20})
    agora = sched._station_now(datetime.datetime(2026, 11, 30, 10, 0, tzinfo=UTC), -4)
    pula, motivo = sched.check_rain_forecast(-20.0, -51.0, agora)
    assert pula is False and "20%" in motivo


def test_chuva_prevista_bloqueia_a_agenda_no_ciclo(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {
        **_station("est-ms", -4, enable_weather_control=True, latitude=-20.0, longitude=-51.0),
        **_schedule("est-ms", "agenda-ms", "06:00", [SEG]),
    }
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    _previsao(monkeypatch, {11: 95})
    body = amb.tick("2026-11-30T10:00:20")
    assert body["executed"] == 0 and body["skipped"] == 1
    assert amb.published == []
    assert "95%" in amb.history[-1]["args"][4]
