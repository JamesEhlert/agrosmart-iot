"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_scheduler_v5_36_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-12-25T05:50:00Z (UTC)
PROPÓSITO: Scheduler_Logic v5.36.0 (fila da auditoria das Lambdas de 23/12, teste TA-72):
           SCH-OVERLAP-RUN-01 (o histórico diz QUAL agenda ocupava a válvula),
           SCH-ITEM-NOHIST-01 parte b (ocorrência que o agendador não chegou a processar fica
           registrada como "não executada", sem regar atrasado) e, desde 26/12,
           OTA-LOCK-TTL-01 no agendador (trava de 15 min com o download do OTA em andamento,
           igual à SendCommand; teste de contrato entre as duas funções).
           Reaproveita o ambiente simulado da v5.28.0 (Firestore, IoT e telemetria falsos; sem rede
           e sem válvula). O histórico aqui é gravado pela função de verdade no Firestore falso.
=====================================================================================
"""
from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional

import pytest

from test_regras_agendador import AGORA, EST, TICK, _limpa_caches  # noqa: F401 (fixture autouse)
from test_scheduler_v5_28_0 import (
    DOM,
    SEG,
    UTC,
    _Ambiente,
    _DocRef,
    _FakeDb,
    _Snap,
    _schedule,
    _station,
    sched,
)

GRAVA_REAL = sched.save_history_log
VARRE_REAL = sched._sweep_missed_occurrences
AGORA_EP = int(AGORA.timestamp())
LOCAL = datetime.timezone(datetime.timedelta(hours=-3))
HOJE = datetime.datetime(2026, 11, 30, tzinfo=LOCAL)       # segunda-feira na estação
# a transação da reserva e o gravador do histórico usam o relógio de verdade: fim da rega bem no futuro
FIM_DA_REGA = datetime.datetime(2099, 1, 1, tzinfo=UTC)
TICK_0601 = "2026-11-30T09:01:20"
TICK_0605 = "2026-11-30T09:05:20"


# ------------------------------------ apoio ------------------------------------
def _amb(monkeypatch: pytest.MonkeyPatch, docs: Dict[str, Dict[str, Any]], varredura: bool = False) -> _Ambiente:
    """Ambiente do ciclo com o histórico de verdade; a varredura só entra quando o teste pede."""
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    monkeypatch.setattr(sched, "save_history_log", GRAVA_REAL)
    if varredura:
        monkeypatch.setattr(sched, "_sweep_missed_occurrences", VARRE_REAL)
    return amb


def _hist(amb: _Ambiente, dev: str = EST) -> List[Dict[str, Any]]:
    pre = f"devices/{dev}/history/"
    return [d for p, d in sorted(amb.db.docs.items()) if p.startswith(pre)]


def _id(sched_id: str, hhmm: str, dia: datetime.datetime = HOJE) -> str:
    return sched.build_command_id(sched_id, dia, hhmm)


def _ocupada_por(origem: str, cmd: str = "sched-quem-ocupa") -> Dict[str, Any]:
    return {"valve_open": True, "valve_pending": False, "valve_origin": origem, "current_command_id": cmd,
            "valve_ends_at": FIM_DA_REGA}


def _comando_de_agenda(dev: str, cmd: str, sched_id: str, label: Any) -> Dict[str, Dict[str, Any]]:
    return {f"devices/{dev}/commands/{cmd}": {
        "origin": "schedule", "status": "started", "last_status": "started",
        "schedule": {"id": sched_id, "label": label, "path": f"devices/{dev}/schedules/{sched_id}"},
    }}


def _eventos(amb: _Ambiente, nome: str) -> List[Dict[str, Any]]:
    return [l for l in amb.logs if l.get("event_name") == nome]


# ================================ SCH-OVERLAP-RUN-01 ================================
def test_agenda_pulada_por_outra_agenda_diz_qual(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-b", "06:00", [SEG]),
            **_comando_de_agenda(EST, "sched-quem-ocupa", "agenda-a", "Horta da manhã")}
    docs[f"devices/{EST}"]["state"] = _ocupada_por("schedule")
    amb = _amb(monkeypatch, docs)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    (reg,) = _hist(amb)
    assert reg["type"] == "skipped" and reg["schedule_skip_final"] is True
    assert reg["message"] == 'Ignorado: a válvula estava em uso pela agenda "Horta da manhã".'
    extra = reg["extra"]
    assert extra["skip_code"] == "schedule_overlap", "antes da 5.36.0: valve_busy, sem dizer quem ocupava"
    assert extra["blocking_schedule_id"] == "agenda-a" and extra["blocking_schedule_label"] == "Horta da manhã"
    assert extra["blocking_command_id"] == "sched-quem-ocupa" and extra["locked_origin"] == "schedule"
    assert extra["schedule_id"] == "agenda-b" and reg["schedule_id"] == "agenda-b"


@pytest.mark.parametrize("origem", ["manual", "button", "emergency", ""])
def test_valvula_ocupada_por_outra_origem_nao_muda(monkeypatch: pytest.MonkeyPatch, origem: str) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-b", "06:00", [SEG]),
            **_comando_de_agenda(EST, "sched-quem-ocupa", "agenda-a", "Horta")}
    docs[f"devices/{EST}"]["state"] = _ocupada_por(origem, "cmd-manual")
    amb = _amb(monkeypatch, docs)
    amb.tick(TICK)
    (reg,) = _hist(amb)
    esperado = origem or "manual"
    assert reg["message"] == f"Ignorado: Válvula já se encontra aberta noutra operação ({esperado})."
    assert reg["extra"]["skip_code"] == "valve_busy" and reg["extra"]["locked_origin"] == esperado
    assert not [k for k in reg["extra"] if k.startswith("blocking_")]


@pytest.mark.parametrize("comando", [
    None,                                                     # o comando que ocupa não existe mais
    {"origin": "schedule"},                                   # sem o bloco `schedule`
    {"origin": "schedule", "schedule": "agenda-a"},           # bloco em formato estranho
    {"origin": "schedule", "schedule": {"id": "", "label": "   "}},
])
def test_sem_o_nome_o_registro_sai_assim_mesmo(monkeypatch: pytest.MonkeyPatch, comando: Optional[Dict[str, Any]]) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-b", "06:00", [SEG])}
    if comando is not None:
        docs[f"devices/{EST}/commands/sched-quem-ocupa"] = comando
    docs[f"devices/{EST}"]["state"] = _ocupada_por("schedule")
    amb = _amb(monkeypatch, docs)
    amb.tick(TICK)
    (reg,) = _hist(amb)
    assert reg["message"] == "Ignorado: a válvula estava em uso por outra agenda."
    assert reg["extra"]["skip_code"] == "schedule_overlap"
    assert "blocking_schedule_label" not in reg["extra"] and "blocking_schedule_id" not in reg["extra"]


def test_falha_ao_ler_quem_ocupa_nao_muda_a_decisao(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-b", "06:00", [SEG]),
            **_comando_de_agenda(EST, "sched-quem-ocupa", "agenda-a", "Horta")}
    docs[f"devices/{EST}"]["state"] = _ocupada_por("schedule")
    amb = _amb(monkeypatch, docs)
    get_real = _DocRef.get

    def get_que_falha(self: _DocRef, transaction: Any = None) -> _Snap:
        if self.path.endswith("/commands/sched-quem-ocupa"):
            raise RuntimeError("firestore fora em https://exemplo.invalid/x")
        return get_real(self, transaction)

    monkeypatch.setattr(_DocRef, "get", get_que_falha)
    body = amb.tick(TICK)
    assert (body["skipped"], body["errors"]) == (1, 0) and amb.published == []
    (reg,) = _hist(amb)
    assert reg["extra"]["skip_code"] == "schedule_overlap" and "outra agenda" in reg["message"]
    (aviso,) = _eventos(amb, "overlap_holder_read_failed")
    assert aviso["error_code"] == "RuntimeError" and "exemplo.invalid" not in str(aviso)


def test_nome_com_aspas_e_comprido_e_cortado_como_nos_outros_registros(monkeypatch: pytest.MonkeyPatch) -> None:
    nome = '  Canteiro "A" ' + "x" * 200
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-b", "06:00", [SEG]),
            **_comando_de_agenda(EST, "sched-quem-ocupa", "agenda-a", nome)}
    docs[f"devices/{EST}"]["state"] = _ocupada_por("schedule")
    amb = _amb(monkeypatch, docs)
    amb.tick(TICK)
    (reg,) = _hist(amb)
    rotulo = reg["extra"]["blocking_schedule_label"]
    assert len(rotulo) == 80 and rotulo.startswith('Canteiro "A" x')
    assert reg["message"] == f'Ignorado: a válvula estava em uso pela agenda "{rotulo}".'


def test_duas_agendas_no_mesmo_minuto_a_segunda_cita_a_primeira(monkeypatch: pytest.MonkeyPatch) -> None:
    """O cruzamento de verdade: as duas disparam no mesmo ciclo; a 1ª reserva a válvula. A reserva é
    conferida com o relógio de verdade, então este ciclo roda "agora" (instante fixo, lido uma vez)."""
    agora = datetime.datetime.now(UTC).replace(microsecond=0)
    local = agora.astimezone(LOCAL)
    hhmm, dia = local.strftime("%H:%M"), local.weekday() + 1
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-a", hhmm, [dia]), **_schedule(EST, "agenda-b", hhmm, [dia])}
    docs[f"devices/{EST}/schedules/agenda-a"]["label"] = "Horta da manhã"
    amb = _amb(monkeypatch, docs)
    body = amb.tick(agora.replace(tzinfo=None).isoformat())
    assert (body["executed"], body["skipped"], body["errors"]) == (1, 1, 0)
    assert amb.published_ids() == ["agenda-a"], "a válvula continua protegida: só uma rega"
    pulada = amb.db.docs[f"devices/{EST}/history/cmd-{_id('agenda-b', hhmm, local)}"]
    assert pulada["extra"]["skip_code"] == "schedule_overlap"
    assert pulada["extra"]["blocking_schedule_id"] == "agenda-a"
    assert pulada["extra"]["blocking_command_id"] == _id("agenda-a", hhmm, local)
    assert pulada["message"] == 'Ignorado: a válvula estava em uso pela agenda "Horta da manhã".'


def test_ramo_da_transacao_le_antes_de_escrever() -> None:
    """A estação fica ocupada entre a conferência do ciclo e a reserva: o registro sai da transação.
    O Firestore falso reprova leitura depois de escrita, como o de verdade."""
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-b", "06:00", [SEG]),
            **_comando_de_agenda(EST, "sched-quem-ocupa", "agenda-a", "Horta")}
    docs[f"devices/{EST}"]["state"] = _ocupada_por("schedule")
    db = _FakeDb(docs)
    dev = db.collection("devices").document(EST)
    cid = _id("agenda-b", "06:00")
    r = sched._atomic_reserve_and_create_scheduled_command(
        db, dev, cid, 60, dev.collection("schedules").document("agenda-b"), "Rega 06:00",
        HOJE.replace(hour=6), "06:00", SEG, expected_tz_offset=-3, default_tz_offset=-3,
    )
    assert r[0] == "blocked_valve" and r[1] == "schedule"
    reg = db.docs[f"devices/{EST}/history/cmd-{cid}"]
    assert reg["extra"]["skip_code"] == "schedule_overlap" and reg["extra"]["blocking_schedule_id"] == "agenda-a"
    assert reg["message"] == 'Ignorado: a válvula estava em uso pela agenda "Horta".'
    assert f"devices/{EST}/commands/{cid}" not in db.docs


def test_ocupacao_que_nao_e_de_agenda_nao_le_nada() -> None:
    class _Proibido:
        def collection(self, nome: str) -> Any:
            raise AssertionError("não deveria ler comando nenhum")

    assert sched._valve_holder_schedule(_Proibido(), {"valve_origin": "manual", "current_command_id": "x"}) is None
    assert sched._valve_holder_schedule(_Proibido(), None) is None
    sem_id = sched._valve_holder_schedule(_Proibido(), {"valve_origin": "schedule"})
    assert sem_id == {"blocking_command_id": None, "blocking_schedule_id": None, "blocking_schedule_label": None}


# ============================ SCH-ITEM-NOHIST-01, parte b ============================
def _perdida(monkeypatch: pytest.MonkeyPatch, hhmm: str = "05:40", **extra_docs: Dict[str, Any]) -> _Ambiente:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-p", hhmm, [SEG]), **extra_docs}
    return _amb(monkeypatch, docs, varredura=True)


def test_ocorrencia_sem_rastro_vira_registro_e_nao_rega(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _perdida(monkeypatch)
    body = amb.tick(TICK)
    assert amb.published == [], "a varredura nunca rega atrasado"
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 0, 0)
    cid = _id("agenda-p", "05:40")
    reg = amb.db.docs[f"devices/{EST}/history/cmd-{cid}"]
    assert reg["type"] == "skipped" and reg["source"] == "schedule" and reg["command_id"] == cid
    assert reg["message"] == "Não executada: o agendador ficou sem rodar no horário desta agenda (05:40)."
    assert reg["schedule_id"] == "agenda-p" and reg["schedule_label"] == "Rega 05:40"
    assert reg["station_tz_offset"] == -3 and "schedule_skip_final" not in reg
    assert reg["extra"] == {"schedule_id": "agenda-p", "scheduled_time": "05:40", "scheduled_date": "2026-11-30",
                            "detected_after_min": 20, "skip_code": "missed_tick"}
    (aviso,) = _eventos(amb, "schedule_occurrence_missed")
    assert aviso["level"] == "WARN" and aviso["command_id"] == cid and aviso["detected_after_min"] == 20
    (resumo,) = _eventos(amb, "missed_occurrence_sweep")
    assert (resumo["found"], resumo["recorded"]) == (1, 1)
    assert f"devices/{EST}/commands/{cid}" not in amb.db.docs


@pytest.mark.parametrize("hhmm,esperado", [
    ("05:59", False),   # 1 min: ainda é do ciclo normal (minuto de tolerância)
    ("05:58", False),   # 2 min: folga para um ciclo lento
    ("05:57", True),    # 3 min: primeira que a varredura olha
    ("05:00", True),    # 60 min: última da janela
    ("04:59", False),   # 61 min: fora da janela
    ("06:10", False),   # ainda vai acontecer
])
def test_janela_da_varredura(monkeypatch: pytest.MonkeyPatch, hhmm: str, esperado: bool) -> None:
    amb = _perdida(monkeypatch, hhmm)
    amb.tick(TICK)
    perdidas = [r for r in _hist(amb) if (r.get("extra") or {}).get("skip_code") == "missed_tick"]
    assert bool(perdidas) is esperado
    if hhmm == "05:59":
        assert amb.published_ids() == ["agenda-p"], "1 minuto de atraso continua sendo rega (tolerância do ciclo)"


def test_ocorrencia_com_registro_ou_comando_nao_e_perdida(monkeypatch: pytest.MonkeyPatch) -> None:
    cid = _id("agenda-p", "05:40")
    com_hist = _perdida(monkeypatch, **{f"devices/{EST}/history/cmd-{cid}": {"type": "skipped", "message": "solo úmido"}})
    com_hist.tick(TICK)
    assert [r["message"] for r in _hist(com_hist)] == ["solo úmido"]
    com_cmd = _perdida(monkeypatch, **{f"devices/{EST}/commands/{cid}": {"status": "done"}})
    com_cmd.tick(TICK)
    assert _hist(com_cmd) == []
    assert _eventos(com_hist, "schedule_occurrence_missed") == _eventos(com_cmd, "schedule_occurrence_missed") == []


def test_repetir_a_varredura_nao_duplica(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _perdida(monkeypatch)
    amb.tick(TICK)
    antes = dict(amb.db.docs)
    amb.tick(TICK_0605)
    assert amb.db.docs == antes and len(_eventos(amb, "schedule_occurrence_missed")) == 1


@pytest.mark.parametrize("alterada_min_depois,esperado", [(-1, True), (0, False), (7, False)])
def test_agenda_alterada_depois_do_horario_fica_de_fora(
    monkeypatch: pytest.MonkeyPatch, alterada_min_depois: int, esperado: bool,
) -> None:
    """Criar às 06:00 uma agenda para as 05:40 não pode virar "não executada"."""
    amb = _perdida(monkeypatch)
    ocorrencia = HOJE.replace(hour=5, minute=40).astimezone(UTC)
    alterada = {f"devices/{EST}/schedules/agenda-p": ocorrencia + datetime.timedelta(minutes=alterada_min_depois)}
    monkeypatch.setattr(_Snap, "update_time", property(lambda self: alterada.get(self.reference.path)), raising=False)
    amb.tick(TICK)
    assert bool(_hist(amb)) is esperado


def test_horario_de_alteracao_sem_fuso_vale_como_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _perdida(monkeypatch)
    depois = (HOJE.replace(hour=5, minute=45).astimezone(UTC)).replace(tzinfo=None)
    monkeypatch.setattr(_Snap, "update_time", property(lambda self: depois), raising=False)
    amb.tick(TICK)
    assert _hist(amb) == []


@pytest.mark.parametrize("caso", ["outro_fuso", "sem_dono", "sem_estacao", "desativada", "outro_dia"])
def test_quem_o_ciclo_normal_tambem_nao_atenderia(monkeypatch: pytest.MonkeyPatch, caso: str) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-p", "05:40", [SEG])}
    if caso == "outro_fuso":
        # estação a UTC−5 com agenda "05:40": às 09:00 UTC lá são 04:00, a ocorrência ainda não chegou
        docs.update(_station("est-oeste", -5))
        docs.update(_schedule("est-oeste", "agenda-o", "05:40", [SEG]))
        del docs[f"devices/{EST}/schedules/agenda-p"]
    elif caso == "sem_dono":
        docs[f"devices/{EST}"].pop("owner_uid")
    elif caso == "sem_estacao":
        del docs[f"devices/{EST}"]
    elif caso == "desativada":
        docs[f"devices/{EST}/schedules/agenda-p"]["enabled"] = False
    else:
        docs[f"devices/{EST}/schedules/agenda-p"]["days"] = [DOM]
    amb = _amb(monkeypatch, docs, varredura=True)
    body = amb.tick(TICK)
    assert body["errors"] == 0
    assert not [p for p in amb.db.docs if "/history/" in p]
    assert _eventos(amb, "schedule_occurrence_missed") == []


def test_virada_do_dia_usa_a_data_de_ontem(monkeypatch: pytest.MonkeyPatch) -> None:
    """00:05 de terça na estação: a agenda das 23:50 de SEGUNDA perdida é de ontem (data e dia da semana)."""
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-seg", "23:50", [SEG]),
            **_schedule(EST, "agenda-ter", "23:50", [2])}
    amb = _amb(monkeypatch, docs, varredura=True)
    amb.tick("2026-12-01T03:05:20")
    cid = _id("agenda-seg", "23:50", HOJE)
    assert [p for p in amb.db.docs if "/history/" in p] == [f"devices/{EST}/history/cmd-{cid}"]
    reg = amb.db.docs[f"devices/{EST}/history/cmd-{cid}"]
    assert reg["extra"]["scheduled_date"] == "2026-11-30" and reg["extra"]["detected_after_min"] == 15


def test_consultas_respeitam_o_limite_do_firestore(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _perdida(monkeypatch)
    amb.tick(TICK)
    listas = [v for consulta in amb.db.group_queries for (campo, op, v) in consulta if op == "in"]
    varredura = [v for v in listas if len(v) > 2]
    assert varredura and all(len(v) <= 30 for v in varredura)
    minutos = [m for v in varredura for m in v]
    assert len(minutos) == len(set(minutos)) == 58 and "05:57" in minutos and "05:00" in minutos
    assert "05:58" not in minutos and "04:59" not in minutos


def test_varredura_so_a_cada_cinco_minutos_e_depois_das_agendas(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-p", "05:40", [SEG]),
            **_schedule(EST, "agenda-agora", "06:00", [SEG])}
    amb = _amb(monkeypatch, docs)
    chamadas: List[int] = []

    def espia(*a: Any, **k: Any):
        chamadas.append(len(amb.published))
        return VARRE_REAL(*a, **k)

    monkeypatch.setattr(sched, "_sweep_missed_occurrences", espia)
    amb.tick(TICK_0601)
    assert chamadas == [], "06:01 não é minuto de varredura"
    amb.tick(TICK)
    assert chamadas == [1], "a rega do minuto sai antes da varredura"
    assert amb.published_ids() == ["agenda-agora"]
    assert f"devices/{EST}/history/cmd-{_id('agenda-p', '05:40')}" in amb.db.docs


def test_falha_na_varredura_nao_derruba_o_ciclo(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-agora", "06:00", [SEG])}
    amb = _amb(monkeypatch, docs)

    def quebra(*a: Any, **k: Any):
        raise RuntimeError("consulta falhou em https://exemplo.invalid/y")

    monkeypatch.setattr(sched, "_sweep_missed_occurrences", quebra)
    body = amb.tick(TICK)
    assert (body["executed"], body["errors"]) == (1, 0)
    (aviso,) = _eventos(amb, "missed_occurrence_sweep_failed")
    assert aviso["error_code"] == "RuntimeError" and "exemplo.invalid" not in str(aviso)


def test_um_registro_que_falha_nao_trava_os_outros(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-1", "05:40", [SEG]), **_schedule(EST, "agenda-2", "05:41", [SEG])}
    amb = _amb(monkeypatch, docs, varredura=True)
    ruim = _id("agenda-1", "05:40")

    def grava(*a: Any, **k: Any) -> bool:
        if k.get("command_id") == ruim:
            raise RuntimeError("gravação recusada")
        return GRAVA_REAL(*a, **k)

    monkeypatch.setattr(sched, "save_history_log", grava)
    amb.tick(TICK)
    assert [p.rsplit("/", 1)[1] for p in amb.db.docs if "/history/" in p] == [f"cmd-{_id('agenda-2', '05:41')}"]
    assert _eventos(amb, "missed_occurrence_record_failed")[0]["command_id"] == ruim
    (resumo,) = _eventos(amb, "missed_occurrence_sweep")
    assert (resumo["found"], resumo["recorded"]) == (2, 1)


def test_teto_de_registros_por_varredura(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3)}
    for n in range(25):
        docs.update(_schedule(EST, f"agenda-{n:02d}", f"05:{10 + n:02d}", [SEG]))
    amb = _amb(monkeypatch, docs, varredura=True)
    amb.tick(TICK)
    assert len(_hist(amb)) == 20 == sched.MISSED_SWEEP_MAX_RECORDS
    amb.tick(TICK_0605)
    assert len(_hist(amb)) == 25, "o resto entra na varredura seguinte"


def test_sem_tempo_de_execucao_a_varredura_para(monkeypatch: pytest.MonkeyPatch) -> None:
    class _SemTempo:
        def get_remaining_time_in_millis(self) -> int:
            return 1

    db = _FakeDb({**_station(EST, -3), **_schedule(EST, "agenda-p", "05:40", [SEG])})
    slots = [sched._local_slot(AGORA, -3)]
    assert sched._sweep_missed_occurrences(db, slots, -3, _SemTempo()) == (0, 0, [])
    assert not [p for p in db.docs if "/history/" in p]


def test_contagem_sem_gravar_pela_invocacao_manual(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _perdida(monkeypatch)
    antes = dict(amb.db.docs)
    agora = AGORA
    monkeypatch.setattr(sched, "_utcnow", lambda: agora)
    monkeypatch.setattr(sched.time, "time", lambda: agora.timestamp())
    r = sched.lambda_handler({"agrosmart_missed_dryrun": True}, None)
    assert r == {"dry_run": True, "missed_candidates": 1, "command_ids": [_id("agenda-p", "05:40")],
                 "min_age_min": 3, "window_min": 60}
    assert amb.db.docs == antes and amb.published == []
    for chave in ("true", 1, "sim", None):
        assert "dry_run" not in sched.lambda_handler({"agrosmart_missed_dryrun": chave}, None)


def test_agenda_do_convidado_perdida_tambem_fica_registrada(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-demo", "05:40", [SEG])}
    docs[f"devices/{EST}/schedules/agenda-demo"].update({"created_by_demo": True, "demo_session_id": "sid-1"})
    amb = _amb(monkeypatch, docs, varredura=True)
    amb.tick(TICK)
    (reg,) = _hist(amb)
    assert reg["extra"]["skip_code"] == "missed_tick" and "sid-1" not in str(reg)


# ================================ versão ================================
def test_versao_e_codigos_novos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sched, "get_firestore_client", lambda: object())
    assert sched.lambda_handler({"agrosmart_warmup": True}, None)["version"] == "5.36.0"
    assert (sched.OVERLAP_SKIP_CODE, sched.MISSED_SKIP_CODE) == ("schedule_overlap", "missed_tick")
    assert sched.MISSED_SKIP_CODE not in sched.WATER_AVOIDED_CODES, "ocorrência perdida não conta como água economizada"
    assert sched.MISSED_SWEEP_MIN_AGE_MIN >= 3 and sched._FIRESTORE_IN_MAX == 30


# ============================ OTA-LOCK-TTL-01 (parte do agendador) ============================
def _ota(status: str, iniciado_ha_s: int, **extra: Any) -> Dict[str, Any]:
    """OTA pedido há `iniciado_ha_s` segundos; `expires_epoch` como a SendCommand grava (início + 300 s)."""
    base = {"in_progress": True, "awaiting_reboot": False, "status": status, "last_command_id": "ota-1",
            "started_epoch": AGORA_EP - iniciado_ha_s, "expires_epoch": AGORA_EP - iniciado_ha_s + 300}
    base.update(extra)
    return base


@pytest.mark.parametrize("ota,esperado", [
    (_ota("started", 30), True),
    (_ota("started", 301), True),      # antes da 5.36.0: False (a trava soltava em 5 min)
    (_ota("started", 600), True),
    (_ota("started", 900), True),
    (_ota("started", 901), False),     # 15 min: igual ao site e à validade do link
    (_ota("STARTED ", 600), True),
    (_ota("requested", 300), True),
    (_ota("requested", 301), False),   # pedido sem resposta da estação continua soltando em 5 min
    (_ota("received", 600), False),
    (_ota("started", 600, in_progress=False, awaiting_reboot=True), True),
    (_ota("started", 600, in_progress=False), False),
    (_ota("started", 600, started_epoch=0), False),   # sem o início, vale só o `expires_epoch`
    (_ota("started", 600, expires_epoch=0), True),
    ({"in_progress": True, "status": "started"}, False),
    (None, False),
])
def test_trava_do_ota_com_download_em_andamento(ota: Any, esperado: bool) -> None:
    assert sched._is_ota_lock_still_active(ota, AGORA_EP) is esperado


def test_trava_do_ota_igual_a_da_funcao_de_comandos() -> None:
    """Contrato agendador × SendCommand: mesma variável, mesmo padrão, mesma faixa e mesma decisão."""
    from test_sendcommand_v5_32_0 import sc  # carregada pelos testes da SendCommand (sem rede)

    assert sched.OTA_DOWNLOAD_LOCK_SECONDS == sc.OTA_DOWNLOAD_LOCK_SECONDS == 900
    assert sched.OTA_LOCK_TTL_SECONDS == sc.OTA_LOCK_TTL_SECONDS == 300
    linha = '_env_int("OTA_DOWNLOAD_LOCK_SECONDS", 900, min_val=300, max_val=1800)'
    from _caminhos import lambda_path
    for pasta, arquivo in (("AgroSmart_Scheduler_Logic", "AgroSmart_Scheduler_Logic.py"),
                           ("AgroSmart_V5_SendCommand", "AgroSmart_V5_SendCommand.py")):
        assert linha in lambda_path(pasta, arquivo).read_text(encoding="utf-8"), pasta
    for status in ("started", "requested", "received", "downloading", "rebooting", ""):
        for idade in (0, 299, 300, 301, 600, 899, 900, 901, 2000):
            for extra in ({}, {"expires_epoch": 0}, {"started_epoch": 0}, {"in_progress": False},
                          {"in_progress": False, "awaiting_reboot": True}):
                caso = _ota(status, idade, **extra)
                assert sched._is_ota_lock_still_active(caso, AGORA_EP) == sc._is_ota_lock_still_active(caso, AGORA_EP), caso


def test_agenda_no_meio_do_download_e_pulada_com_o_motivo_certo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Download confirmado há 10 min: antes a rega era enviada (a estação recusava); agora é pulada."""
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-ota", "06:00", [SEG])}
    docs[f"devices/{EST}"]["ota_status"] = _ota("started", 600)
    amb = _amb(monkeypatch, docs)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    (reg,) = _hist(amb)
    assert reg["type"] == "skipped" and reg["extra"]["skip_code"] == "ota_in_progress"
    assert amb.db.docs[f"devices/{EST}"]["state"] == {"valve_open": False, "valve_pending": False}, "nenhuma reserva"
    assert not [p for p in amb.db.docs if "/commands/" in p], "nenhum comando criado"


def test_ota_que_passou_dos_quinze_minutos_nao_segura_a_agenda(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-ota", "06:00", [SEG])}
    docs[f"devices/{EST}"]["ota_status"] = _ota("started", 901)
    amb = _amb(monkeypatch, docs)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"]) == (1, 0) and amb.published_ids() == ["agenda-ota"]
