"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_scheduler_v5_33_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-12-12T02:00:00Z (UTC)
PROPÓSITO: Scheduler_Logic v5.33.0 (WATER-04, docs/roadmap/consumo-de-agua.md): motivo do pulo em
           código estável (`extra.skip_code`) e água não usada pelas regras inteligentes, contada uma
           vez por ocorrência no total do dia. Reaproveita o ambiente simulado da v5.28.0.
=====================================================================================
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

from test_scheduler_v5_28_0 import (  # noqa: F401 (fixture autouse importada de propósito)
    SEG,
    _Ambiente,
    _FakeDb,
    _limpa_cache,
    _schedule,
    _station,
    sched,
)

CAL = "cal-20261220T0900Z"


class _Inc:
    def __init__(self, v: Any) -> None:
        self.v = v


class _Union:
    def __init__(self, values: Any) -> None:
        self.values = list(values)


@pytest.fixture(autouse=True)
def _sentinelas(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sched.firestore, "Increment", _Inc, raising=False)
    monkeypatch.setattr(sched.firestore, "ArrayUnion", _Union, raising=False)


def _estacao_calibrada(dev: str, flow: Any = 6.0, cal: str = CAL) -> Dict[str, Dict[str, Any]]:
    docs = _station(dev, -3)
    docs[f"devices/{dev}"]["water_config"] = {"flow_lpm": flow, "calibration_id": cal}
    return docs


def _telemetria(amb: _Ambiente, monkeypatch: pytest.MonkeyPatch, **valores: Any) -> None:
    base = {"soil_moisture": 20.0, "rain_detected": False, "soil_fault": False}
    base.update(valores)
    monkeypatch.setattr(sched, "get_latest_telemetry_snapshot", lambda device_id, settings=None: (base, 180))


# ------------------------------- funções puras -------------------------------
@pytest.mark.parametrize(
    "extra, conflito, esperado",
    [
        ({"reason": "demo_pass_expired"}, False, "demo_expired"),
        ({"reason": "demo_cooldown"}, True, "demo_limit"),
        ({"reason": "demo_quota_exhausted"}, True, "demo_limit"),
        ({"reason": "ota_in_progress"}, False, "ota_in_progress"),
        ({"locked_origin": "manual"}, False, "valve_busy"),
        ({}, True, "valve_busy"),
        ({"telemetry_max_age_sec": 180}, False, "telemetry_stale"),
        ({"soil_moisture": 70, "target_moisture": 60}, False, "soil_wet"),
        (None, False, "other"),
    ],
)
def test_codigo_inferido(extra: Any, conflito: bool, esperado: str) -> None:
    assert sched._infer_skip_code(extra, conflito) == esperado


def test_registro_sempre_tem_codigo_e_nao_altera_o_extra_original() -> None:
    extra = {"reason": "ota_in_progress"}
    rec = sched._schedule_skip_record("d", "skipped", "schedule", "msg", "c", "s", "L", {}, extra)
    assert rec["extra"]["skip_code"] == "ota_in_progress"
    assert "skip_code" not in extra
    rec2 = sched._schedule_skip_record("d", "skipped", "schedule", "msg", "c", "s", "L", {}, {"skip_code": "rain_sensor"})
    assert rec2["extra"]["skip_code"] == "rain_sensor"


@pytest.mark.parametrize(
    "cfg, dur, esperado",
    [
        ({"flow_lpm": 6.0, "calibration_id": CAL}, 300, {"liters": 30.0, "calibration_id": CAL}),
        ({"flow_lpm": 6.0, "calibration_id": CAL}, 45, {"liters": 4.5, "calibration_id": CAL}),
        (None, 300, None),
        ({"flow_lpm": 0, "calibration_id": CAL}, 300, None),
        ({"flow_lpm": 61, "calibration_id": CAL}, 300, None),
        ({"flow_lpm": True, "calibration_id": CAL}, 300, None),
        ({"flow_lpm": 6.0, "calibration_id": "qualquer"}, 300, None),
        ({"flow_lpm": 6.0, "calibration_id": CAL}, 0, None),
        ({"flow_lpm": 6.0, "calibration_id": CAL}, 5000, None),
    ],
)
def test_agua_evitada(cfg: Any, dur: Any, esperado: Any) -> None:
    dev = {} if cfg is None else {"water_config": cfg}
    assert sched._water_avoided(dev, dur) == esperado


# ------------------------------- ciclo completo -------------------------------
def test_solo_umido_registra_codigo_e_agua(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_estacao_calibrada("est-a"), **_schedule("est-a", "ag-1", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    _telemetria(amb, monkeypatch, soil_moisture=80.0)
    amb.tick("2026-11-30T09:00:20")
    assert amb.published == []
    h = amb.history[-1]
    assert h["skip_code"] == "soil_wet"
    assert h["water"] == {"liters": 6.0, "calibration_id": CAL}   # agenda de 1 min a 6 L/min
    assert h["water_day"] == "2026-11-30"


def test_chuva_no_sensor(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_estacao_calibrada("est-b"), **_schedule("est-b", "ag-1", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    _telemetria(amb, monkeypatch, rain_detected=True)
    amb.tick("2026-11-30T09:00:20")
    assert amb.history[-1]["skip_code"] == "rain_sensor"
    assert amb.history[-1]["water"]["liters"] == 6.0


def test_falha_do_solo_nao_e_agua_evitada(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_estacao_calibrada("est-c"), **_schedule("est-c", "ag-1", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    _telemetria(amb, monkeypatch, soil_fault=True)
    amb.tick("2026-11-30T09:00:20")
    assert amb.history[-1]["skip_code"] == "soil_fault"
    assert "water" not in amb.history[-1]


def test_agenda_em_segundos_usa_a_duracao_da_agenda(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_estacao_calibrada("est-d"), **_schedule("est-d", "ag-1", "06:00", [SEG])}
    docs["devices/est-d/schedules/ag-1"].update({"duration_s": 900, "duration_minutes": 15})
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    _telemetria(amb, monkeypatch, soil_moisture=80.0)
    amb.tick("2026-11-30T09:00:20")
    assert amb.history[-1]["water"]["liters"] == 90.0          # 15 min a 6 L/min


def test_rega_normal_sem_calibracao_continua_igual(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-e", -3), **_schedule("est-e", "ag-1", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    amb.tick("2026-11-30T09:00:20")
    assert len(amb.published) == 1


# ------------------------- gravação real (save_history_log) -------------------------
_AGUA = {"liters": 6.0, "calibration_id": CAL}


def _grava(db: _FakeDb, code: str = "soil_wet", water: Any = _AGUA) -> bool:
    return sched.save_history_log(
        db, "est-f", "skipped", "schedule", "Ignorado: Solo já húmido", "sched-ag-1-20261130-0600", "ag-1",
        schedule_label="Rega", extra={"soil_moisture": 80.0, "target_moisture": 60.0},
        skip_code=code, water=water, water_day="2026-11-30",
    )


def test_soma_uma_vez_por_ocorrencia() -> None:
    db = _FakeDb(_estacao_calibrada("est-f"))
    assert _grava(db) is True
    assert _grava(db) is True              # mesma ocorrência avaliada de novo
    hist = db.docs["devices/est-f/history/cmd-sched-ag-1-20261130-0600"]
    assert hist["extra"]["skip_code"] == "soil_wet"
    assert hist["extra"]["water_avoided_l"] == 6.0
    assert hist["extra"]["calibration_id"] == CAL
    assert hist["water_avoided_counted"] is True
    daily = db.docs["devices/est-f/water_daily/2026-11-30"]
    assert isinstance(daily["avoided_l"]["soil_wet"], _Inc) and daily["avoided_l"]["soil_wet"].v == 6.0
    assert daily["calibration_ids"].values == [CAL]
    # a 2ª chamada não gravou outro incremento: o documento do dia foi escrito uma vez só
    escritas = [p for p in db.docs if p.startswith("devices/est-f/water_daily/")]
    assert escritas == ["devices/est-f/water_daily/2026-11-30"]


def test_segunda_avaliacao_nao_incrementa(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDb(_estacao_calibrada("est-f"))
    chamadas = []
    original = sched.firestore.Increment
    monkeypatch.setattr(sched.firestore, "Increment", lambda v: chamadas.append(v) or original(v))
    _grava(db)
    _grava(db)
    assert chamadas == [6.0, 1]            # litros + contador, só na 1ª vez


def test_pulo_que_nao_e_inteligente_nao_toca_o_total() -> None:
    db = _FakeDb(_estacao_calibrada("est-f"))
    _grava(db, code="telemetry_stale")
    assert not any(p.startswith("devices/est-f/water_daily/") for p in db.docs)
    hist = db.docs["devices/est-f/history/cmd-sched-ag-1-20261130-0600"]
    assert hist["extra"]["skip_code"] == "telemetry_stale"
    assert "water_avoided_l" not in hist["extra"]


def test_comando_ja_criado_nao_vira_pulo() -> None:
    docs = _estacao_calibrada("est-f")
    docs["devices/est-f/commands/sched-ag-1-20261130-0600"] = {"status": "started"}
    db = _FakeDb(docs)
    assert _grava(db) is True
    assert not any(p.startswith("devices/est-f/water_daily/") for p in db.docs)
