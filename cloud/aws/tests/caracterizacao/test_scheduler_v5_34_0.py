"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_scheduler_v5_34_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-12-14T19:00:00Z (UTC)
PROPÓSITO: Scheduler_Logic v5.34.0 (pacote do agendador antes do jardim, teste TA-37):
           SCH-TARGET-01 (meta ausente = 60 %, igual ao site), SCH-TOCTOU-01 (meta e dono relidos
           na transação, reavaliação única), ERR-LEAK-01 (erro gravado só como código),
           WATER-AVOID-DUP-01 (água não usada soma uma vez mesmo com regravação) e SCH-01
           (limite de agendas por estação e duração mínima de 10 s). Reaproveita o ambiente
           simulado da v5.28.0 (Firestore, IoT e telemetria falsos; sem rede e sem válvula).
=====================================================================================
"""
from __future__ import annotations

from typing import Any, Dict, List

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
TICK = "2026-11-30T09:00:20"          # segunda-feira, 06:00:20 em UTC−3
CMD = "sched-ag-1-20261130-0600"     # id fixo só nos testes que chamam as funções diretamente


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


def _solo(monkeypatch: pytest.MonkeyPatch, umidade: float) -> None:
    leitura = {"soil_moisture": umidade, "rain_detected": False, "soil_fault": False}
    monkeypatch.setattr(sched, "get_latest_telemetry_snapshot", lambda device_id, settings=None: (leitura, 180))


def _sem_meta(dev: str) -> Dict[str, Dict[str, Any]]:
    docs = _station(dev, -3)
    del docs[f"devices/{dev}"]["settings"]["target_soil_moisture"]
    return docs


def _comandos(amb: _Ambiente, dev: str) -> List[Dict[str, Any]]:
    """Comandos gravados na estação (no ciclo o id é `sched-<hash>`, calculado pelo agendador)."""
    prefixo = f"devices/{dev}/commands/"
    return [d for p, d in amb.db.docs.items() if p.startswith(prefixo)]


def _eventos(amb: _Ambiente) -> List[str]:
    return [linha.get("event_name") for linha in amb.logs]


# ================================ SCH-TARGET-01 ================================
@pytest.mark.parametrize(
    "settings, esperado",
    [
        ({"target_soil_moisture": 45}, (45.0, "settings")),
        ({"target_soil_moisture": 0}, (0.0, "settings")),
        ({"target_soil_moisture": 100}, (100.0, "settings")),
        ({"target_soil_moisture": 140}, (100.0, "settings")),   # só admin grava; limitado como antes
        ({"target_soil_moisture": -5}, (0.0, "settings")),
        ({}, (60.0, "default")),                                 # ausente: igual ao site (antes 100)
        ({"target_soil_moisture": None}, (60.0, "default")),
        ({"target_soil_moisture": "45"}, (60.0, "default")),
        ({"target_soil_moisture": True}, (60.0, "default")),
        ({"target_soil_moisture": float("nan")}, (60.0, "default")),
        ({"target_soil_moisture": float("inf")}, (60.0, "default")),
        (None, (60.0, "default")),
    ],
)
def test_meta_resolvida(settings: Any, esperado: Any) -> None:
    assert sched._resolve_target_moisture(settings) == esperado


def test_padrao_igual_ao_do_site() -> None:
    assert sched.DEFAULT_TARGET_SOIL_MOISTURE == 60.0


def test_sem_meta_solo_a_65_nao_rega_mais(monkeypatch: pytest.MonkeyPatch) -> None:
    """Antes (meta 100) regava com o solo a 65 %, enquanto o site mostrava "Na meta de 60 %"."""
    amb = _Ambiente(monkeypatch, _FakeDb({**_sem_meta("est-a"), **_schedule("est-a", "ag-1", "06:00", [SEG])}))
    _solo(monkeypatch, 65.0)
    amb.tick(TICK)
    assert amb.published == []
    h = amb.history[-1]
    assert h["skip_code"] == "soil_wet"
    assert h["extra"]["target_moisture"] == 60.0
    assert h["extra"]["target_source"] == "default"
    assert "schedule_target_default_used" in _eventos(amb)


def test_sem_meta_solo_seco_continua_regando(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _Ambiente(monkeypatch, _FakeDb({**_sem_meta("est-b"), **_schedule("est-b", "ag-1", "06:00", [SEG])}))
    _solo(monkeypatch, 40.0)
    amb.tick(TICK)
    assert len(amb.published) == 1


def test_com_meta_nada_muda(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _Ambiente(monkeypatch, _FakeDb({**_station("est-c", -3), **_schedule("est-c", "ag-1", "06:00", [SEG])}))
    _solo(monkeypatch, 65.0)
    amb.tick(TICK)
    h = amb.history[-1]
    assert h["skip_code"] == "soil_wet" and "target_source" not in h["extra"]
    assert "schedule_target_default_used" not in _eventos(amb)


# ================================ SCH-TOCTOU-01 ================================
def _muda_no_meio(monkeypatch: pytest.MonkeyPatch, amb: _Ambiente, dev: str, mudancas: List[Dict[str, Any]]) -> List[int]:
    """Antes de cada reserva, aplica a próxima mudança no documento da estação (simula o titular)."""
    original = sched._atomic_reserve_and_create_scheduled_command
    chamadas = [0]

    def _espiao(**kw: Any):
        if chamadas[0] < len(mudancas):
            doc = amb.db.docs[f"devices/{dev}"]
            for campo, valor in mudancas[chamadas[0]].items():
                if campo == "target":
                    doc["settings"]["target_soil_moisture"] = valor
                else:
                    doc[campo] = valor
        chamadas[0] += 1
        return original(**kw)

    monkeypatch.setattr(sched, "_atomic_reserve_and_create_scheduled_command", _espiao)
    return chamadas


def test_meta_baixada_no_meio_vira_solo_umido(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _Ambiente(monkeypatch, _FakeDb({**_station("est-d", -3), **_schedule("est-d", "ag-1", "06:00", [SEG])}))
    _solo(monkeypatch, 50.0)                               # 50 < 60: ia regar
    chamadas = _muda_no_meio(monkeypatch, amb, "est-d", [{"target": 40}])
    amb.tick(TICK)
    assert amb.published == []
    assert chamadas[0] == 1                                # não reservou de novo
    h = amb.history[-1]
    assert h["skip_code"] == "soil_wet"
    assert h["extra"]["target_moisture"] == 40.0 and h["extra"]["target_changed_from"] == 60.0
    assert _comandos(amb, "est-d") == []
    assert "schedule_decision_reevaluated" in _eventos(amb)


def test_meta_subida_no_meio_rega_com_a_meta_nova(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _Ambiente(monkeypatch, _FakeDb({**_station("est-e", -3), **_schedule("est-e", "ag-1", "06:00", [SEG])}))
    _solo(monkeypatch, 50.0)
    chamadas = _muda_no_meio(monkeypatch, amb, "est-e", [{"target": 70}])
    amb.tick(TICK)
    assert chamadas[0] == 2
    assert len(amb.published) == 1


def test_meta_mudando_sem_parar_desiste_sem_regar(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _Ambiente(monkeypatch, _FakeDb({**_station("est-f", -3), **_schedule("est-f", "ag-1", "06:00", [SEG])}))
    _solo(monkeypatch, 50.0)
    _muda_no_meio(monkeypatch, amb, "est-f", [{"target": 70}, {"target": 80}])
    body = amb.tick(TICK)
    assert amb.published == []
    assert amb.history[-1]["skip_code"] == "settings_changed"
    assert body["skipped"] == 1 and body["errors"] == 0
    assert "schedule_decision_changed_twice" in _eventos(amb)


def test_dono_trocado_no_meio_aborta(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _Ambiente(monkeypatch, _FakeDb({**_station("est-g", -3), **_schedule("est-g", "ag-1", "06:00", [SEG])}))
    _solo(monkeypatch, 20.0)
    _muda_no_meio(monkeypatch, amb, "est-g", [{"owner_uid": "outro-dono"}])
    body = amb.tick(TICK)
    assert amb.published == []
    assert body["skipped"] == 1
    assert _comandos(amb, "est-g") == []
    assert "schedule_aborted_owner_changed" in _eventos(amb)


def test_transacao_direta_aceita_meta_padrao_igual() -> None:
    """Sem meta gravada, a decisão (60) e a transação (60) concordam: reserva normal."""
    docs = {**_sem_meta("est-h"), **_schedule("est-h", "ag-1", "06:00", [SEG])}
    db = _FakeDb(docs)
    dev = db.collection("devices").document("est-h")
    import datetime
    agora = datetime.datetime(2026, 11, 30, 6, 0, 20)
    r = sched._atomic_reserve_and_create_scheduled_command(
        db=db, device_ref=dev, command_id=CMD, duration_s=60,
        schedule_ref=dev.collection("schedules").document("ag-1"), schedule_label="Rega",
        now_local=agora, expected_sched_time="06:00", expected_day_flutter=SEG,
        expected_tz_offset=-3, default_tz_offset=-3,
        expected_target_moisture=60.0, expected_owner_uid="owner-uid-1",
    )
    assert r[0] == "created"


# ================================ ERR-LEAK-01 ================================
class _ErroAws(Exception):
    def __init__(self, msg: str, code: str) -> None:
        super().__init__(msg)
        self.response = {"Error": {"Code": code, "Message": msg}}


HOST_FALSO = "exemplo.iot.us-east-2." + "amazonaws.com"
CONTA_FALSA = "1234567" + "89012"


@pytest.mark.parametrize(
    "exc, esperado",
    [
        (_ErroAws(f"Could not connect to https://{HOST_FALSO}/topics/x", "ThrottlingException"),
         "_ErroAws:ThrottlingException"),
        (RuntimeError(f"falhou em {HOST_FALSO}"), "RuntimeError"),
        (_ErroAws("x", "Código com espaço/barra"), "_ErroAws:Cdigocomespaobarra"),
    ],
)
def test_codigo_seguro(exc: BaseException, esperado: str) -> None:
    codigo = sched._safe_error_code(exc)
    assert codigo == esperado
    assert "amazonaws" not in codigo and "http" not in codigo


def test_texto_do_log_mascarado() -> None:
    texto = (f'Could not connect to the endpoint URL: "https://{HOST_FALSO}/topics/agrosmart" '
             f"host {HOST_FALSO} arn:aws:iot:us-east-2:{CONTA_FALSA}:topic/x conta {CONTA_FALSA}")
    m = sched._mask_error_text(texto, 500)
    assert "amazonaws" not in m and CONTA_FALSA not in m and "arn:aws" not in m
    assert "<url>" in m and "<host-aws>" in m and "<arn>" in m


def test_falha_ao_publicar_grava_so_o_codigo(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _Ambiente(monkeypatch, _FakeDb({**_station("est-i", -3), **_schedule("est-i", "ag-1", "06:00", [SEG])}))

    def _falha(dev: str, payload: Dict[str, Any]) -> str:
        raise _ErroAws(f'Could not connect to the endpoint URL: "https://{HOST_FALSO}/topics/x"', "ServiceUnavailableException")

    monkeypatch.setattr(sched, "publish_iot_command", _falha)
    body = amb.tick(TICK)
    assert body["errors"] == 1
    (cmd,) = _comandos(amb, "est-i")
    assert cmd["last_status"] == "publish_failed"
    assert cmd["error"] == "_ErroAws:ServiceUnavailableException"
    linha = next(l for l in amb.logs if l.get("event_name") == "schedule_publish_error")
    assert "amazonaws" not in str(linha) and linha["error_code"] == "_ErroAws:ServiceUnavailableException"


# ============================== WATER-AVOID-DUP-01 ==============================
def _grava(db: _FakeDb, code: str) -> bool:
    agua = {"liters": 6.0, "calibration_id": CAL} if code != "telemetry_stale" else None
    return sched.save_history_log(
        db, "est-j", "skipped", "schedule", "Ignorado", CMD, "ag-1",
        schedule_label="Rega", extra={"soil_moisture": 80.0, "target_moisture": 60.0},
        skip_code=code, water=agua, water_day="2026-11-30",
    )


def _estacao_calibrada() -> Dict[str, Dict[str, Any]]:
    docs = _station("est-j", -3)
    docs["devices/est-j"]["water_config"] = {"flow_lpm": 6.0, "calibration_id": CAL}
    return docs


def test_umido_velho_umido_soma_uma_vez(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDb(_estacao_calibrada())
    chamadas: List[Any] = []
    monkeypatch.setattr(sched.firestore, "Increment", lambda v: chamadas.append(v) or _Inc(v))
    _grava(db, "soil_wet")
    _grava(db, "telemetry_stale")                     # reentrega do EventBridge com telemetria velha
    hist = db.docs[f"devices/est-j/history/cmd-{CMD}"]
    assert hist["extra"]["skip_code"] == "telemetry_stale"
    assert hist["water_avoided_counted"] is True       # a marca sobreviveu à regravação
    assert hist["water_avoided_counted_l"] == 6.0 and hist["water_avoided_counted_code"] == "soil_wet"
    _grava(db, "soil_wet")
    assert chamadas == [6.0, 1]                        # litros + contador, só na 1ª vez


def test_primeira_contagem_registra_litros_e_codigo() -> None:
    db = _FakeDb(_estacao_calibrada())
    _grava(db, "rain_sensor")
    hist = db.docs[f"devices/est-j/history/cmd-{CMD}"]
    assert hist["water_avoided_counted_l"] == 6.0 and hist["water_avoided_counted_code"] == "rain_sensor"


# ================================ SCH-01 ================================
@pytest.mark.parametrize(
    "agenda, esperado",
    [
        ({"duration_minutes": 1, "duration_s": 10}, 10),     # mínimo das regras
        ({"duration_minutes": 1, "duration_s": 9}, 60),      # abaixo das regras: cai nos minutos
        ({"duration_minutes": 2, "duration_s": 1}, 120),
        ({"duration_minutes": 15, "duration_s": 900}, 900),
    ],
)
def test_duracao_minima_igual_as_regras(agenda: Dict[str, Any], esperado: int) -> None:
    assert sched._parse_schedule_duration_s(agenda) == esperado


def _ids(n: int) -> List[str]:
    return [f"ag-{i:02d}" for i in range(n)]


def test_agenda_alem_do_limite_e_pulada(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-k", -3), **_schedule("est-k", "zz-ultima", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    monkeypatch.setattr(sched, "_list_device_schedule_ids", lambda ref, limit: (_ids(20) + ["zz-ultima"])[:limit])
    amb.tick(TICK)
    assert amb.published == []
    h = amb.history[-1]
    assert h["skip_code"] == "schedule_limit" and h["extra"]["max_schedules"] == 20
    assert "schedule_over_device_limit" in _eventos(amb)


def test_agenda_dentro_do_limite_rega(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-l", -3), **_schedule("est-l", "ag-00", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    monkeypatch.setattr(sched, "_list_device_schedule_ids", lambda ref, limit: _ids(25)[:limit])
    amb.tick(TICK)
    assert len(amb.published) == 1


def test_contagem_uma_vez_por_estacao_no_ciclo(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-m", -3), **_schedule("est-m", "ag-00", "06:00", [SEG]),
            **_schedule("est-m", "ag-01", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    leituras: List[int] = []
    monkeypatch.setattr(sched, "_list_device_schedule_ids", lambda ref, limit: leituras.append(limit) or _ids(2))
    amb.tick(TICK)
    assert leituras == [21]


def test_falha_na_contagem_nao_para_a_rega(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station("est-n", -3), **_schedule("est-n", "ag-1", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))

    def _quebra(ref: Any, limit: int) -> List[str]:
        raise RuntimeError("indisponível")

    monkeypatch.setattr(sched, "_list_device_schedule_ids", _quebra)
    amb.tick(TICK)
    assert len(amb.published) == 1
    assert "schedule_limit_count_failed" in _eventos(amb)


def test_versao_do_aquecimento() -> None:
    r = sched.lambda_handler({"agrosmart_warmup": True}, None)
    assert r["version"] == "5.35.0"  # sobe a cada release do agendador


# ================================ SCH-UNACK-01 ================================
class _FalhaIndice(Exception):
    """Como o Firestore responde a uma consulta sem o índice composto (FAILED_PRECONDITION)."""


class _Cmd:
    def __init__(self, cid: str, data: Dict[str, Any], marcas: List[str]) -> None:
        self.id = cid
        self._data = data
        self.reference = _CmdRef(cid, marcas)

    def to_dict(self) -> Dict[str, Any]:
        return dict(self._data)


class _CmdRef:
    def __init__(self, cid: str, marcas: List[str]) -> None:
        self.id = cid
        self.path = f"devices/est/commands/{cid}"
        self.marcas = marcas


class _ConsultaCmds:
    def __init__(self, docs: List[_Cmd], indice: bool, log: List[str]) -> None:
        self.docs, self.indice, self.log = docs, indice, log
        self.filtros: List[Any] = []
        self.ordem = None
        self.max = None
        self.depois = None

    def _copia(self) -> "_ConsultaCmds":
        c = _ConsultaCmds(self.docs, self.indice, self.log)
        c.filtros, c.ordem, c.max, c.depois = list(self.filtros), self.ordem, self.max, self.depois
        return c

    def where(self, campo: str, op: str, valor: Any) -> "_ConsultaCmds":
        c = self._copia()
        c.filtros.append((campo, op, valor))
        return c

    def order_by(self, campo: str, direction: str = "ASCENDING") -> "_ConsultaCmds":
        c = self._copia()
        c.ordem = (campo, direction)
        return c

    def limit(self, n: int) -> "_ConsultaCmds":
        c = self._copia()
        c.max = n
        return c

    def start_after(self, snap: _Cmd) -> "_ConsultaCmds":
        c = self._copia()
        c.depois = snap
        return c

    def stream(self):
        usa_faixa = any(op in (">=", "<=") for _, op, _ in self.filtros)
        if usa_faixa and not self.indice:
            raise _FalhaIndice("400 The query requires an index")
        self.log.append("janela" if usa_faixa else "antiga")
        out = []
        for d in self.docs:
            ok = True
            for campo, op, valor in self.filtros:
                v = d._data.get(campo)
                if op == "==" and v != valor:
                    ok = False
                if op == ">=" and not (isinstance(v, int) and v >= valor):
                    ok = False
                if op == "<=" and not (isinstance(v, int) and v <= valor):
                    ok = False
            if ok:
                out.append(d)
        if self.ordem:
            out.sort(key=lambda d: d._data[self.ordem[0]], reverse=self.ordem[1] == "DESCENDING")
        else:
            out.sort(key=lambda d: d.id)          # sem ordem: ID do documento (aleatório na vida real)
        if self.depois is not None:
            out = out[out.index(self.depois) + 1:]
        return iter(out[: self.max] if self.max else out)


class _Estacao:
    def __init__(self, docs: List[_Cmd], indice: bool, log: List[str]) -> None:
        self.reference = self
        self.id = "est"
        self.path = "devices/est"
        self._c = _ConsultaCmds(docs, indice, log)

    def collection(self, nome: str) -> _ConsultaCmds:
        assert nome == "commands"
        return self._c


class _DbUnack:
    def __init__(self, est: _Estacao) -> None:
        self.est = est

    def collection(self, nome: str):
        est = self.est

        class _Devs:
            def select(self, _f):
                return self

            def limit(self, _n):
                return self

            def stream(self):
                return iter([est])
        return _Devs()


AGORA = 1_797_300_000


def _pendentes(marcas: List[str]) -> List[_Cmd]:
    """Retrato da conferência de 14/12: 19 marcados antigos (IDs que vêm primeiro), 16 manuais antigos
    nunca marcados, 4 de agenda e 2 manuais novos (5 min) ainda sem marca."""
    docs: List[_Cmd] = []
    for n in range(19):
        docs.append(_Cmd(f"a{n:02d}", {"last_status": "pending", "requested_action": "on", "created_epoch": AGORA - 30 * 86400 + n,
                                       "confirmation_timeout_epoch": AGORA - 29 * 86400}, marcas))
    for n in range(16):
        docs.append(_Cmd(f"m{n:02d}", {"last_status": "pending", "requested_action": "off", "created_epoch": AGORA - 10 * 86400 + n}, marcas))
    for n in range(4):
        docs.append(_Cmd(f"s{n:02d}", {"last_status": "pending", "origin": "schedule", "requested_action": "on",
                                       "schedule_confirmation_due_epoch": 1, "created_epoch": AGORA - 5 * 86400}, marcas))
    for n in range(2):
        docs.append(_Cmd(f"z{n:02d}", {"last_status": "pending", "requested_action": "on", "created_epoch": AGORA - 300 + n}, marcas))
    return docs


def _roda(monkeypatch: pytest.MonkeyPatch, indice: bool, **kw: Any):
    marcas: List[str] = []
    log: List[str] = []
    db = _DbUnack(_Estacao(_pendentes(marcas), indice, log))
    monkeypatch.setattr(sched, "_mark_command_unconfirmed",
                        lambda d, ref, cutoff, now: ref.marcas.append(ref.id) or True)
    r = sched._expire_unacked_manual_commands(db, AGORA, **kw)
    return r, marcas, log


def test_consulta_antiga_reproduz_o_defeito(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sem o índice: os 19 marcados + 1 ocupam as 20 vagas; os 2 novos nunca são vistos."""
    (marcados, falhas), marcas, log = _roda(monkeypatch, indice=False)
    assert log == ["antiga"]
    assert "z00" not in marcas and "z01" not in marcas
    assert falhas == 0


def test_janela_marca_os_novos_mesmo_com_os_antigos_presos(monkeypatch: pytest.MonkeyPatch) -> None:
    (marcados, _), marcas, log = _roda(monkeypatch, indice=True)
    assert log == ["janela"]
    assert marcas == ["z01", "z00"]                # mais novo primeiro; antigos fora da janela de 6 h
    assert marcados == 2


def test_sem_indice_volta_ao_modo_antigo_com_aviso(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    _roda(monkeypatch, indice=False)
    assert "unacked_sweep_window_fallback" in capsys.readouterr().out


def test_marcacao_unica_dos_antigos_pagina_e_pula_os_ja_marcados(monkeypatch: pytest.MonkeyPatch) -> None:
    (marcados, _), marcas, log = _roda(
        monkeypatch, indice=True,
        lookback_sec=sched.UNACKED_BACKFILL_LOOKBACK_SEC, max_pages=sched.UNACKED_BACKFILL_MAX_PAGES)
    assert marcados == 18                          # 16 antigos + 2 novos; 19 já marcados e 4 de agenda ficam
    assert set(marcas) == {f"m{n:02d}" for n in range(16)} | {"z00", "z01"}
    assert log == ["janela", "janela", "janela"]   # 41 pendentes em páginas de 20


def test_diagnostico_da_marcacao_nao_grava(monkeypatch: pytest.MonkeyPatch) -> None:
    (contados, _), marcas, _ = _roda(monkeypatch, indice=True, dry_run=True,
                                     lookback_sec=sched.UNACKED_BACKFILL_LOOKBACK_SEC, max_pages=20)
    assert contados == 18 and marcas == []


def test_evento_de_marcacao_so_aceita_os_dois_modos(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas: List[Any] = []
    monkeypatch.setattr(sched, "get_firestore_client", lambda: object())
    monkeypatch.setattr(sched, "_expire_unacked_manual_commands",
                        lambda db, now, dry_run=False, **kw: chamadas.append((dry_run, kw)) or (3, 0))
    assert sched.lambda_handler({"agrosmart_unacked_backfill": "APAGAR"}, None)["backfill"] == "recusado"
    r = sched.lambda_handler({"agrosmart_unacked_backfill": "DIAGNOSTICO"}, None)
    assert r["unacked_candidates"] == 3 and chamadas[-1][0] is True
    r = sched.lambda_handler({"agrosmart_unacked_backfill": "CONFIRMO"}, None)
    assert r["marked"] == 3 and chamadas[-1][0] is False
    assert chamadas[-1][1]["lookback_sec"] == 90 * 86400
