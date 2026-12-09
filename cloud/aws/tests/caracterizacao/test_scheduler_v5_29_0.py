"""
=====================================================================================
ARQUIVO: tests/test_scheduler_v5_29_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-12-01T04:00:00Z (UTC)
PROPÓSITO: Testes offline do Scheduler_Logic v5.29.0 (achados do E2E de fuso):
           `station_tz_offset` no histórico (rega e rega pulada), `schedule.tz_offset`
           no comando e o log INFO `schedule_dispatched`. Reaproveita o ambiente
           simulado da v5.28.0 (relógio fixo + Firestore/IoT/telemetria falsos).
=====================================================================================
"""
from __future__ import annotations

import re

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

SAVE_HISTORY_REAL = sched.save_history_log


def test_rega_grava_fuso_no_historico_e_no_comando(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-ms", -4), **_schedule("est-ms", "agenda-ms", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    amb.tick("2026-11-30T10:00:20")
    cid = amb.published[0]["command_id"]
    assert amb.db.docs[f"devices/est-ms/history/cmd-{cid}"]["station_tz_offset"] == -4
    assert amb.db.docs[f"devices/est-ms/commands/{cid}"]["schedule"]["tz_offset"] == -4


def test_rega_pulada_tambem_grava_o_fuso(monkeypatch: pytest.MonkeyPatch) -> None:
    # meta de 10 % com o solo em 20 %: a rega é pulada e o registro do pulo leva o fuso
    docs = {
        **_station("est-ac", -5, target_soil_moisture=10),
        **_schedule("est-ac", "agenda-ac", "05:00", [SEG]),
    }
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    monkeypatch.setattr(sched, "save_history_log", SAVE_HISTORY_REAL)
    body = amb.tick("2026-11-30T10:00:20")
    assert body["skipped"] == 1 and amb.published == []
    pulos = [d for p, d in amb.db.docs.items() if p.startswith("devices/est-ac/history/cmd-")]
    assert len(pulos) == 1
    assert pulos[0]["station_tz_offset"] == -5
    assert pulos[0]["schedule_id"] == "agenda-ac"


def test_log_schedule_dispatched_identifica_a_agenda(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-ms", -4), **_schedule("est-ms", "agenda-ms", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    amb.tick("2026-11-30T10:00:20")
    disp = [l for l in amb.logs if l.get("event_name") == "schedule_dispatched"]
    assert len(disp) == 1
    d = disp[0]
    # O log existe desde a v5.29.0: confere o formato da versão, não um número fixo.
    assert d["level"] == "INFO" and re.fullmatch(r"v5\.(29|[3-9]\d)\.\d+", d["fw_backend"])
    assert d["schedule_id"] == "agenda-ms" and d["device_id"] == "est-ms" and d["tz_offset"] == -4
    assert d["command_id"] == amb.published[0]["command_id"]
    assert d["local_time"].startswith("2026-11-30T06:00:20") and d["local_time"].endswith("-04:00")
    assert d["duration_s"] == 60


def test_sem_disparo_nao_ha_log_de_disparo(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-ms", -4), **_schedule("est-ms", "agenda-ms", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    amb.tick("2026-11-30T09:00:20")  # 05:00 em −4: nada dispara
    assert not [l for l in amb.logs if l.get("event_name") == "schedule_dispatched"]
