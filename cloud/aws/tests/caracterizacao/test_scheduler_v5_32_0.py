"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_scheduler_v5_32_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-12-11T08:10:00Z (UTC)
PROPÓSITO: Scheduler_Logic v5.32.0 (SCH-DUR-S-01): duração da agenda em segundos (`duration_s`)
           com prioridade sobre `duration_minutes`, compatível com as agendas antigas e com o teto
           do convidado. Reaproveita o ambiente simulado da v5.28.0.
=====================================================================================
"""
from __future__ import annotations

from typing import Any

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


@pytest.mark.parametrize(
    "agenda, esperado",
    [
        ({"duration_minutes": 5}, 300),  # agenda antiga: só minutos
        ({"duration_minutes": 1, "duration_s": 30}, 30),
        ({"duration_minutes": 2, "duration_s": 90}, 90),
        ({"duration_minutes": 15, "duration_s": 900}, 900),
        ({"duration_minutes": 1, "duration_s": True}, 60),  # bool não vale como número
        ({"duration_minutes": 1, "duration_s": "30"}, 60),  # texto não vale
        ({"duration_minutes": 1, "duration_s": 30.5}, 60),  # fração não vale
        ({"duration_minutes": 1, "duration_s": 0}, 60),  # fora da faixa: cai nos minutos
        ({"duration_minutes": 15, "duration_s": 5000}, 900),  # acima do teto: minutos (já limitados)
        ({}, 300),  # sem nada: padrão de 5 min, como antes
    ],
)
def test_duracao_em_segundos_tem_prioridade_e_e_compativel(agenda: dict, esperado: int) -> None:
    assert sched._parse_schedule_duration_s(agenda) == esperado


def _com_segundos(dev: str, sid: str, segundos: Any, minutos: int, **extra: Any):
    docs = _schedule(dev, sid, "06:00", [SEG])
    docs[f"devices/{dev}/schedules/{sid}"].update({"duration_s": segundos, "duration_minutes": minutos, **extra})
    return docs


def test_rega_agendada_de_30_s_publica_30_s(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-s", -3), **_com_segundos("est-s", "agenda-30s", 30, 1)}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    amb.tick("2026-11-30T09:00:20")
    assert len(amb.published) == 1
    assert amb.published[0]["duration"] == 30
    cid = amb.published[0]["command_id"]
    assert amb.db.docs[f"devices/est-s/commands/{cid}"]["requested_duration"] == 30


def test_agenda_antiga_em_minutos_continua_igual(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-m", -3), **_schedule("est-m", "agenda-min", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    amb.tick("2026-11-30T09:00:20")
    assert amb.published[0]["duration"] == 60


def test_aquecimento_do_deploy_nao_roda_ciclo_nem_publica(monkeypatch: pytest.MonkeyPatch) -> None:
    """O teste de fumaça do deploy ({"agrosmart_warmup": true}) não pode regar nada."""
    docs = {**_station("est-w", -3), **_com_segundos("est-w", "agenda-w", 30, 1)}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    chamado = {"ciclo": 0}
    original = sched._agrosmart_handler_original

    def _espiao(event, context):
        chamado["ciclo"] += 1
        return original(event, context)

    monkeypatch.setattr(sched, "_agrosmart_handler_original", _espiao)
    monkeypatch.setattr(sched, "get_firestore_client", lambda: amb.db)
    r = sched.lambda_handler({"agrosmart_warmup": True}, None)
    assert r["warmup"] == "ok" and r["firestore"] == "ok" and r["version"] == "5.33.0"  # versão no ar (sobe a cada release)
    assert chamado["ciclo"] == 0
    assert amb.published == []
    # chave aninhada ou com valor que não é True não é aquecimento: segue para o ciclo normal
    sched.lambda_handler({"detail": {"agrosmart_warmup": True}}, None)
    assert chamado["ciclo"] == 1
