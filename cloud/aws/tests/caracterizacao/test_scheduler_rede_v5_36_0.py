"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_scheduler_rede_v5_36_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-12-28T04:50:00Z (UTC)
PROPÓSITO: Rede de proteção do Scheduler_Logic v5.36.0 (teste TA-94, achado SCH-REFAC-01).
           O `lambda_handler` do agendador tem 725 linhas e é o segundo candidato a refatoração,
           depois da transação das confirmações. Em 28/12 havia funções inteiras sem nenhum teste,
           porque o ambiente simulado da v5.28.0 as troca por funções vazias:
             * `_update_schedule_confirmation` (publicado / falha ao publicar / prazo vencido);
             * `_expire_scheduled_confirmations` (varredura do prazo de confirmação das agendas);
             * `_mark_command_unconfirmed` (comando manual "Sem confirmação");
             * `publish_iot_command` (envio do comando à estação);
             * a guarda das agendas do Usuário Teste dentro do ciclo.
           Estes testes NÃO mudam o comportamento: fixam o que a 5.36.0 faz, para que a
           refatoração possa provar que não mudou nada.
           Reaproveita o ambiente simulado da v5.28.0 (Firestore, IoT e telemetria falsos; sem rede
           e sem válvula).
=====================================================================================
"""
from __future__ import annotations

import datetime
import json
from typing import Any, Dict, List, Optional

import pytest

from test_regras_agendador import AGORA, EST, TICK, _limpa_caches  # noqa: F401 (fixture autouse)
from test_scheduler_v5_28_0 import SEG, UTC, _Ambiente, _FakeDb, _Query, _schedule, _station, sched

CONFIRMA_REAL = sched._update_schedule_confirmation
EXPIRA_REAL = sched._expire_scheduled_confirmations
PUBLICA_REAL = sched.publish_iot_command
GRAVA_REAL = sched.save_history_log
RESERVA_REAL = sched._atomic_reserve_and_create_scheduled_command
AGORA_EP = int(AGORA.timestamp())
TS = sched.firestore.SERVER_TIMESTAMP
APAGA = sched.firestore.DELETE_FIELD
CMD = "sched-agenda-a-1"
CAMINHO_CMD = f"devices/{EST}/commands/{CMD}"
CAMINHO_HIST = f"devices/{EST}/history/cmd-{CMD}"


# ------------------------------------ apoio ------------------------------------
@pytest.fixture
def consulta_com_menor_igual(monkeypatch: pytest.MonkeyPatch) -> None:
    """O Firestore falso da v5.28.0 não conhece `<=`; a varredura do prazo usa esse filtro."""
    original = _Query._match

    def _match(self: _Query, data: Dict[str, Any]) -> bool:
        resto = []
        for field, op, value in self.filters:
            if op == "<=":
                cur = data.get(field)
                if isinstance(cur, bool) or not isinstance(cur, (int, float)) or not cur <= value:
                    return False
            else:
                resto.append((field, op, value))
        guardado = self.filters
        self.filters = resto
        try:
            return original(self, data)
        finally:
            self.filters = guardado

    monkeypatch.setattr(_Query, "_match", _match)


def _cmd_de_agenda(**campos: Any) -> Dict[str, Any]:
    base = {"origin": "schedule", "status": "pending", "schedule_confirmation": "dispatching",
            "schedule_confirmation_due_epoch": AGORA_EP + 150, "requested_action": "on"}
    base.update(campos)
    return base


def _ref(db: _FakeDb, cmd: str = CMD, dev: str = EST):
    return db.collection("devices").document(dev).collection("commands").document(cmd)


def _confirma(cmd: Optional[Dict[str, Any]], outcome: str, agora: Optional[int] = None,
              extra: Optional[Dict[str, Dict[str, Any]]] = None) -> _FakeDb:
    docs: Dict[str, Dict[str, Any]] = dict(extra or {})
    if cmd is not None:
        docs[CAMINHO_CMD] = cmd
    db = _FakeDb(docs)
    CONFIRMA_REAL(db, _ref(db), outcome, agora)
    return db


def _logs(capsys: pytest.CaptureFixture) -> List[Dict[str, Any]]:
    out = []
    for linha in capsys.readouterr().out.splitlines():
        try:
            out.append(json.loads(linha))
        except ValueError:
            pass
    return out


def _eventos(amb: _Ambiente, nome: str) -> List[Dict[str, Any]]:
    return [reg for reg in amb.logs if reg.get("event_name") == nome]


def _amb(monkeypatch: pytest.MonkeyPatch, docs: Dict[str, Dict[str, Any]]) -> _Ambiente:
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    monkeypatch.setattr(sched, "save_history_log", GRAVA_REAL)
    return amb


def _hist(amb: _Ambiente, dev: str = EST) -> List[Dict[str, Any]]:
    pre = f"devices/{dev}/history/"
    return [d for p, d in sorted(amb.db.docs.items()) if p.startswith(pre)]


def _docs_basicos(**agenda: Any) -> Dict[str, Dict[str, Any]]:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-a", "06:00", [SEG])}
    docs[f"devices/{EST}/schedules/agenda-a"].update(agenda)
    return docs


# ======================== 1. confirmação da agenda: publicado / falha / prazo ========================
def test_publicado_marca_o_comando_e_o_historico() -> None:
    db = _confirma(_cmd_de_agenda(), "published")
    cmd = db.docs[CAMINHO_CMD]
    assert cmd["schedule_confirmation"] == "published" and cmd["updated_at"] == TS
    assert cmd["schedule_confirmation_due_epoch"] == AGORA_EP + 150, "o prazo continua valendo depois de publicar"
    assert db.docs[CAMINHO_HIST] == {
        "message": "Comando publicado; aguardando confirmação do controlador.", "updated_at": TS,
        "status": "pending", "schedule_confirmation": "published",
    }


def test_falha_ao_publicar_marca_o_comando_e_o_historico() -> None:
    db = _confirma(_cmd_de_agenda(status="publish_failed"), "publish_error")
    assert db.docs[CAMINHO_CMD]["schedule_confirmation"] == "publish_error"
    hist = db.docs[CAMINHO_HIST]
    assert hist["message"] == "Falha na publicação MQTT; entrega não confirmada."
    assert (hist["status"], hist["schedule_confirmation"]) == ("publish_failed", "publish_error")


def test_historico_que_ja_existe_e_mesclado() -> None:
    db = _confirma(_cmd_de_agenda(), "published",
                   extra={CAMINHO_HIST: {"schedule_id": "agenda-a", "type": "command_execution"}})
    hist = db.docs[CAMINHO_HIST]
    assert hist["schedule_id"] == "agenda-a" and hist["type"] == "command_execution"
    assert hist["schedule_confirmation"] == "published"


@pytest.mark.parametrize("nome,cmd", [
    ("a estação já confirmou o início", _cmd_de_agenda(status="started")),
    ("a estação já recebeu", _cmd_de_agenda(status="received")),
    ("já foi marcado como publicado", _cmd_de_agenda(schedule_confirmation="published")),
    ("o prazo já venceu", _cmd_de_agenda(schedule_confirmation="timeout")),
    ("comando manual", _cmd_de_agenda(origin="manual")),
    ("comando sem origem", {k: v for k, v in _cmd_de_agenda().items() if k != "origin"}),
    ("comando sem prazo", {k: v for k, v in _cmd_de_agenda().items() if k != "schedule_confirmation_due_epoch"}),
    ("o último status manda", _cmd_de_agenda(status="pending", last_status="started")),
])
@pytest.mark.parametrize("outcome", ["published", "publish_error"])
def test_publicacao_nao_mexe_quando_o_comando_ja_andou(nome: str, cmd: Dict[str, Any], outcome: str) -> None:
    db = _confirma(dict(cmd), outcome)
    assert db.docs[CAMINHO_CMD] == cmd, nome
    assert CAMINHO_HIST not in db.docs, nome


def test_comando_que_nao_existe_nao_cria_nada() -> None:
    for outcome, agora in (("published", None), ("publish_error", None), ("timeout", AGORA_EP)):
        db = _confirma(None, outcome, agora)
        assert db.docs == {}, outcome


def test_prazo_vencido_sem_nenhuma_confirmacao() -> None:
    db = _confirma(_cmd_de_agenda(schedule_confirmation="published", schedule_confirmation_due_epoch=AGORA_EP - 1),
                   "timeout", AGORA_EP)
    cmd = db.docs[CAMINHO_CMD]
    assert cmd["schedule_confirmation"] == "timeout" and cmd["updated_at"] == TS
    assert "schedule_confirmation_due_epoch" not in cmd, "o prazo sai para a varredura não achar de novo"
    assert cmd["status"] == "pending", "o status da estação não é inventado"
    assert db.docs[CAMINHO_HIST] == {
        "message": "Agendamento: prazo expirado; execução não confirmada.", "updated_at": TS,
        "status": "unconfirmed", "schedule_confirmation": "timeout",
    }


def test_prazo_vencido_com_inicio_confirmado() -> None:
    db = _confirma(_cmd_de_agenda(status="started", schedule_confirmation="published",
                                  schedule_confirmation_due_epoch=AGORA_EP), "timeout", AGORA_EP)
    assert db.docs[CAMINHO_CMD]["schedule_confirmation"] == "timeout"
    hist = db.docs[CAMINHO_HIST]
    assert hist["message"] == "Agendamento: início confirmado; término não confirmado no prazo."
    assert hist["status"] == "unconfirmed"


@pytest.mark.parametrize("status", ["pending", "publish_failed", "received", "started"])
@pytest.mark.parametrize("marca", ["dispatching", "published", "publish_error"])
def test_prazo_vencido_vale_para_qualquer_etapa_nao_final(status: str, marca: str) -> None:
    db = _confirma(_cmd_de_agenda(status=status, schedule_confirmation=marca,
                                  schedule_confirmation_due_epoch=AGORA_EP - 30), "timeout", AGORA_EP)
    assert db.docs[CAMINHO_CMD]["schedule_confirmation"] == "timeout"
    assert db.docs[CAMINHO_HIST]["status"] == "unconfirmed"


def test_prazo_que_ainda_nao_venceu_nao_mexe() -> None:
    cmd = _cmd_de_agenda(schedule_confirmation="published", schedule_confirmation_due_epoch=AGORA_EP + 1)
    db = _confirma(dict(cmd), "timeout", AGORA_EP)
    assert db.docs[CAMINHO_CMD] == cmd and CAMINHO_HIST not in db.docs


@pytest.mark.parametrize("final", ["done", "failed"])
def test_comando_ja_terminado_so_perde_o_prazo(final: str) -> None:
    cmd = _cmd_de_agenda(status=final, schedule_confirmation="published",
                         schedule_confirmation_due_epoch=AGORA_EP - 30)
    db = _confirma(dict(cmd), "timeout", AGORA_EP)
    esperado = {k: v for k, v in cmd.items() if k != "schedule_confirmation_due_epoch"}
    assert db.docs[CAMINHO_CMD] == esperado, "não vira 'sem confirmação' depois de terminar"
    assert CAMINHO_HIST not in db.docs
    # e a publicação atrasada não mexe em nada
    db = _confirma(dict(cmd), "published")
    assert db.docs[CAMINHO_CMD] == cmd and CAMINHO_HIST not in db.docs


# ======================== 2. varredura do prazo de confirmação das agendas ========================
def _varre(docs: Dict[str, Dict[str, Any]], agora: int = AGORA_EP) -> tuple:
    db = _FakeDb(docs)
    return db, EXPIRA_REAL(db, agora)


def test_varredura_marca_so_os_vencidos(consulta_com_menor_igual: None) -> None:
    docs = {
        f"devices/{EST}/commands/sched-vencido": _cmd_de_agenda(schedule_confirmation="published",
                                                               schedule_confirmation_due_epoch=AGORA_EP - 5),
        f"devices/{EST}/commands/sched-no-limite": _cmd_de_agenda(schedule_confirmation="published",
                                                                 schedule_confirmation_due_epoch=AGORA_EP),
        f"devices/{EST}/commands/sched-no-prazo": _cmd_de_agenda(schedule_confirmation="published",
                                                                schedule_confirmation_due_epoch=AGORA_EP + 5),
        f"devices/{EST}/commands/cmd-manual": {"origin": "manual", "status": "pending"},
        "devices/est-2/commands/sched-outra-estacao": _cmd_de_agenda(schedule_confirmation="published",
                                                                    schedule_confirmation_due_epoch=AGORA_EP - 900),
    }
    db, falhas = _varre(docs)
    assert falhas == 0
    marcados = sorted(p.split("/")[-1] for p, d in db.docs.items()
                      if "/commands/" in p and d.get("schedule_confirmation") == "timeout")
    assert marcados == ["sched-no-limite", "sched-outra-estacao", "sched-vencido"]
    assert db.docs[f"devices/{EST}/commands/sched-no-prazo"]["schedule_confirmation"] == "published"
    assert db.docs["devices/est-2/history/cmd-sched-outra-estacao"]["status"] == "unconfirmed"
    assert db.group_queries == [[("schedule_confirmation_due_epoch", "<=", AGORA_EP)]]


def test_varredura_segunda_passada_nao_acha_mais_nada(consulta_com_menor_igual: None) -> None:
    docs = {CAMINHO_CMD: _cmd_de_agenda(schedule_confirmation="published",
                                        schedule_confirmation_due_epoch=AGORA_EP - 5)}
    db, _ = _varre(docs)
    foto = json.dumps(db.docs, sort_keys=True, default=str)
    assert EXPIRA_REAL(db, AGORA_EP + 60) == 0
    assert json.dumps(db.docs, sort_keys=True, default=str) == foto


def test_varredura_no_maximo_50_por_ciclo(consulta_com_menor_igual: None) -> None:
    docs = {f"devices/{EST}/commands/sched-{i:03d}": _cmd_de_agenda(schedule_confirmation_due_epoch=AGORA_EP - 1)
            for i in range(60)}
    db, falhas = _varre(docs)
    assert falhas == 0
    assert sum(1 for p, d in db.docs.items()
               if "/commands/" in p and d.get("schedule_confirmation") == "timeout") == 50


def test_varredura_isola_o_erro_de_um_comando(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture,
                                              consulta_com_menor_igual: None) -> None:
    docs = {f"devices/{EST}/commands/sched-{n}": _cmd_de_agenda(schedule_confirmation_due_epoch=AGORA_EP - 1)
            for n in ("a", "b", "c")}

    def _confirma_com_defeito(db, cmd_ref, outcome, now_epoch=None):
        if cmd_ref.id == "sched-b":
            raise RuntimeError("falha simulada")
        return CONFIRMA_REAL(db, cmd_ref, outcome, now_epoch)

    monkeypatch.setattr(sched, "_update_schedule_confirmation", _confirma_com_defeito)
    db = _FakeDb(docs)
    assert EXPIRA_REAL(db, AGORA_EP) == 1
    assert db.docs[f"devices/{EST}/commands/sched-a"]["schedule_confirmation"] == "timeout"
    assert db.docs[f"devices/{EST}/commands/sched-c"]["schedule_confirmation"] == "timeout"
    assert db.docs[f"devices/{EST}/commands/sched-b"]["schedule_confirmation"] == "dispatching"
    (aviso,) = [reg for reg in _logs(capsys) if reg.get("event_name") == "schedule_confirmation_item_timeout_failed"]
    assert aviso["level"] == "WARN" and aviso["cmd_path"].endswith("/commands/sched-b")


def test_falha_da_varredura_inteira_conta_erro_mas_o_ciclo_segue(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())

    def _quebra(db, agora):
        raise RuntimeError("indice ausente")

    monkeypatch.setattr(sched, "_expire_scheduled_confirmations", _quebra)
    body = amb.tick(TICK)
    assert (body["executed"], body["errors"]) == (1, 1), "a rega do minuto não depende da varredura"
    (erro,) = _eventos(amb, "schedule_confirmation_sweep_failed")
    assert erro["level"] == "ERROR"
    assert _eventos(amb, "scheduler_cycle_had_errors")


def test_falha_da_varredura_dos_manuais_e_so_aviso(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())

    def _quebra(db, agora, dry_run=False):
        raise RuntimeError("x" * 500)

    monkeypatch.setattr(sched, "_expire_unacked_manual_commands", _quebra)
    body = amb.tick(TICK)
    assert (body["executed"], body["errors"]) == (1, 0)
    (aviso,) = _eventos(amb, "unacked_command_sweep_failed")
    assert aviso["level"] == "WARN" and len(aviso["error"]) == 200


# ======================== 3. comando manual "Sem confirmação" ========================
def _manual(**campos: Any) -> Dict[str, Any]:
    base = {"origin": "manual", "status": "pending", "requested_action": "on", "requested_duration": 120,
            "created_epoch": AGORA_EP - 400, "created_at": "criado-em", "device_id": EST}
    base.update(campos)
    return base


def _marca(cmd: Optional[Dict[str, Any]], extra: Optional[Dict[str, Dict[str, Any]]] = None,
           corte: int = AGORA_EP - 150) -> tuple:
    docs: Dict[str, Dict[str, Any]] = dict(extra or {})
    if cmd is not None:
        docs[CAMINHO_CMD] = cmd
    db = _FakeDb(docs)
    return db, sched._mark_command_unconfirmed(db, _ref(db), corte, AGORA_EP)


def test_manual_sem_resposta_vira_sem_confirmacao() -> None:
    db, marcou = _marca(_manual())
    assert marcou is True
    cmd = db.docs[CAMINHO_CMD]
    assert (cmd["confirmation"], cmd["confirmation_timeout_epoch"], cmd["updated_at"]) == ("timeout", AGORA_EP, TS)
    assert cmd["status"] == "pending", "o status da estação não é inventado"
    assert db.docs[CAMINHO_HIST] == {
        "device_id": EST, "command_id": CMD, "type": "command_execution", "source": "manual",
        "status": "unconfirmed", "reason": "no_ack_timeout",
        "message": ("Sem confirmação da estação: o comando expirou sem resposta. "
                    "Se a estação ainda confirmar, este registro será atualizado."),
        "details": {"requested": {"action": "on", "duration": 120}, "confirmation": "timeout"},
        "schema_version": 2, "event_code": "CMD_NO_ACK_TIMEOUT",
        "ui_hint": {"kind": "command", "severity": "warning"},
        "updated_at": TS, "timestamp": "criado-em",
    }


def test_manual_sem_campos_usa_o_caminho_e_a_hora_do_servidor() -> None:
    cmd = {"status": "PENDING ", "action": "OFF", "duration": "30", "created_epoch": AGORA_EP - 400}
    db, marcou = _marca(cmd)
    assert marcou is True
    hist = db.docs[CAMINHO_HIST]
    assert (hist["device_id"], hist["source"], hist["timestamp"]) == (EST, "manual", TS)
    assert hist["details"]["requested"] == {"action": "off", "duration": 30}


def test_historico_que_ja_existe_guarda_a_hora_original() -> None:
    db, marcou = _marca(_manual(), extra={CAMINHO_HIST: {"timestamp": "hora-original", "outro": 1}})
    assert marcou is True
    hist = db.docs[CAMINHO_HIST]
    assert (hist["timestamp"], hist["outro"], hist["status"]) == ("hora-original", 1, "unconfirmed")


@pytest.mark.parametrize("nome,cmd", [
    ("já começou", _manual(status="started")),
    ("o último status manda", _manual(status="pending", last_status="done")),
    ("é de agenda", _manual(origin="schedule")),
    ("tem prazo de agenda", _manual(schedule_confirmation_due_epoch=AGORA_EP - 1)),
    ("já foi marcado", _manual(confirmation_timeout_epoch=AGORA_EP - 60)),
    ("criado depois do corte", _manual(created_epoch=AGORA_EP - 149)),
    ("sem horário de criação", {k: v for k, v in _manual().items() if k != "created_epoch"}),
    ("horário de criação zero", _manual(created_epoch=0)),
    ("configuração", _manual(requested_action="config")),
    ("atualização de firmware", _manual(requested_action="ota")),
    ("sem ação", {k: v for k, v in _manual().items() if k != "requested_action"}),
])
def test_manual_que_nao_e_candidato_nao_e_marcado(nome: str, cmd: Dict[str, Any]) -> None:
    db, marcou = _marca(dict(cmd))
    assert marcou is False, nome
    assert db.docs[CAMINHO_CMD] == cmd and CAMINHO_HIST not in db.docs, nome
    assert sched._is_unacked_manual_candidate(cmd, AGORA_EP - 150) is False


def test_manual_criado_exatamente_no_corte_e_marcado() -> None:
    assert sched._is_unacked_manual_candidate(_manual(created_epoch=AGORA_EP - 150), AGORA_EP - 150) is True
    assert sched._is_unacked_manual_candidate(_manual(requested_action="off"), AGORA_EP - 150) is True
    for ruim in (None, "texto", [], 7):
        assert sched._is_unacked_manual_candidate(ruim, AGORA_EP) is False


def test_comando_que_sumiu_nao_e_marcado() -> None:
    db, marcou = _marca(None)
    assert marcou is False and db.docs == {}


# ======================== 4. envio do comando à estação ========================
class _ErroAws(Exception):
    def __init__(self, codigo: str) -> None:
        super().__init__(codigo)
        self.response = {"Error": {"Code": codigo}}


class _Iot:
    def __init__(self, erros: Optional[List[Exception]] = None) -> None:
        self.erros = list(erros or [])
        self.publicados: List[Dict[str, Any]] = []

    def publish(self, **kw: Any) -> None:
        self.publicados.append(kw)
        if self.erros:
            raise self.erros.pop(0)


@pytest.fixture
def iot(monkeypatch: pytest.MonkeyPatch):
    esperas: List[float] = []

    def _instala(erros: Optional[List[Exception]] = None) -> _Iot:
        cliente = _Iot(erros)
        monkeypatch.setattr(sched, "iot_client", cliente)
        monkeypatch.setattr(sched.time, "sleep", esperas.append)
        cliente.esperas = esperas  # type: ignore[attr-defined]
        return cliente

    return _instala


def test_envio_vai_para_o_topico_da_estacao_com_qos_1(iot) -> None:
    cliente = iot()
    payload = {"device_id": EST, "command_id": CMD, "action": "on", "duration": 60, "rótulo": "manhã"}
    topico = PUBLICA_REAL(EST, payload)
    assert topico == sched.build_device_command_topic(EST) == f"{sched.IOT_TOPIC_PREFIX}/{EST}/command"
    (pub,) = cliente.publicados
    assert (pub["topic"], pub["qos"]) == (topico, 1)
    assert "retain" not in pub, "comando nunca é retido no broker"
    assert pub["payload"] == json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    assert "manhã" in pub["payload"] and " " not in pub["payload"]
    assert cliente.esperas == []


@pytest.mark.parametrize("codigo", ["ThrottlingException", "InternalFailureException", "ServiceUnavailableException"])
def test_envio_repete_uma_vez_quando_a_aws_esta_ocupada(iot, codigo: str) -> None:
    cliente = iot([_ErroAws(codigo)])
    PUBLICA_REAL(EST, {"command_id": CMD})
    assert len(cliente.publicados) == 2 and cliente.publicados[0] == cliente.publicados[1]
    (espera,) = cliente.esperas
    assert 0.4 <= espera <= 0.8


def test_envio_com_outro_erro_ou_segunda_falha_devolve_o_erro(iot) -> None:
    cliente = iot([_ErroAws("ForbiddenException")])
    with pytest.raises(_ErroAws):
        PUBLICA_REAL(EST, {"command_id": CMD})
    assert len(cliente.publicados) == 1 and cliente.esperas == []
    cliente = iot([_ErroAws("ThrottlingException"), _ErroAws("ThrottlingException")])
    with pytest.raises(_ErroAws):
        PUBLICA_REAL(EST, {"command_id": CMD})
    assert len(cliente.publicados) == 2


def test_ciclo_com_falha_no_envio_registra_e_nao_conta_como_executado(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    chamadas: List[tuple] = []
    monkeypatch.setattr(sched, "_update_schedule_confirmation", lambda db, ref, outcome, *a: chamadas.append((ref.id, outcome)))

    def _falha(dev, payload):
        raise _ErroAws("ForbiddenException")

    monkeypatch.setattr(sched, "publish_iot_command", _falha)
    body = amb.tick(TICK)
    assert (body["executed"], body["errors"]) == (0, 1)
    (cmd_id, outcome), = chamadas
    assert outcome == "publish_error" and cmd_id.startswith("sched-")
    cmd = amb.db.docs[f"devices/{EST}/commands/{cmd_id}"]
    assert cmd["status"] == "publish_failed"
    estado = amb.db.docs[f"devices/{EST}"]["state"]
    assert estado["valve_pending"] is False and estado["valve_open"] is False, "a reserva é devolvida"
    (aviso,) = _eventos(amb, "schedule_publish_error")
    assert aviso["level"] == "WARN" and aviso["command_id"] == cmd_id


def test_ciclo_com_envio_ok_marca_publicado(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    monkeypatch.setattr(sched, "_update_schedule_confirmation", CONFIRMA_REAL)
    body = amb.tick(TICK)
    assert (body["executed"], body["errors"]) == (1, 0)
    (payload,) = amb.published
    cmd = amb.db.docs[f"devices/{EST}/commands/{payload['command_id']}"]
    assert cmd["schedule_confirmation"] == "published" and cmd["origin"] == "schedule"
    assert isinstance(cmd["schedule_confirmation_due_epoch"], int)
    hist = amb.db.docs[f"devices/{EST}/history/cmd-{payload['command_id']}"]
    assert hist["message"] == "Comando publicado; aguardando confirmação do controlador."
    assert set(payload) == {"device_id", "command_id", "action", "duration", "origin", "schedule_id",
                            "issued_at", "expires_at"}
    assert (payload["action"], payload["origin"], payload["duration"]) == ("on", "schedule", 60)
    assert payload["expires_at"] - payload["issued_at"] == sched.COMMAND_TTL_SECONDS


# ======================== 5. agendas do Usuário Teste (convidado) ========================
PASSE_OK = {"pass_claimed": True, "session_id": "sid-atual", "expires_epoch": AGORA_EP + 600}


@pytest.mark.parametrize("nome,agenda,passe,agora,vencida,motivo", [
    ("agenda do titular nunca vence", {"created_by_demo": False, "demo_session_id": "x"}, None, AGORA_EP, False, ""),
    ("marca que não é verdadeiro literal", {"created_by_demo": "true", "demo_session_id": "x"}, None, AGORA_EP,
     False, ""),
    ("agenda que não é objeto", "texto", PASSE_OK, AGORA_EP, False, ""),
    ("agenda antiga sem sessão", {"created_by_demo": True}, PASSE_OK, AGORA_EP, True,
     "agendamento demo legado sem vínculo de sessão (quarentena automática)"),
    ("sessão só com espaços", {"created_by_demo": True, "demo_session_id": "   "}, PASSE_OK, AGORA_EP, True,
     "agendamento demo legado sem vínculo de sessão (quarentena automática)"),
    ("sem passe na estação", {"created_by_demo": True, "demo_session_id": "sid-atual"}, None, AGORA_EP, True,
     "nenhuma sessão ativa de Usuário Teste registrada na estação"),
    ("passe vazio", {"created_by_demo": True, "demo_session_id": "sid-atual"}, {}, AGORA_EP, True,
     "nenhuma sessão ativa de Usuário Teste registrada na estação"),
    ("passe não reivindicado", {"created_by_demo": True, "demo_session_id": "sid-atual"},
     dict(PASSE_OK, pass_claimed=False), AGORA_EP, True,
     "passe temporário de Usuário Teste encerrado ou revogado pelo administrador"),
    ("reivindicado como texto", {"created_by_demo": True, "demo_session_id": "sid-atual"},
     dict(PASSE_OK, pass_claimed="true"), AGORA_EP, True,
     "passe temporário de Usuário Teste encerrado ou revogado pelo administrador"),
    ("passe sem sessão", {"created_by_demo": True, "demo_session_id": "sid-atual"},
     dict(PASSE_OK, session_id=""), AGORA_EP, True,
     "passe temporário de Usuário Teste encerrado ou revogado pelo administrador"),
    ("validade ilegível", {"created_by_demo": True, "demo_session_id": "sid-atual"},
     dict(PASSE_OK, expires_epoch="amanha"), AGORA_EP, True,
     "passe temporário de Usuário Teste encerrado ou revogado pelo administrador"),
    ("validade zero", {"created_by_demo": True, "demo_session_id": "sid-atual"},
     dict(PASSE_OK, expires_epoch=0), AGORA_EP, True,
     "passe temporário de Usuário Teste encerrado ou revogado pelo administrador"),
    ("venceu neste segundo", {"created_by_demo": True, "demo_session_id": "sid-atual"}, PASSE_OK,
     AGORA_EP + 600, True, "tempo do passe temporário de Usuário Teste expirado"),
    ("um segundo antes de vencer", {"created_by_demo": True, "demo_session_id": "sid-atual"}, PASSE_OK,
     AGORA_EP + 599, False, ""),
    ("sessão anterior", {"created_by_demo": True, "demo_session_id": "sid-velha"}, PASSE_OK, AGORA_EP, True,
     "agendamento pertence a uma sessão de Usuário Teste anterior já substituída"),
    ("sessão atual com espaços em volta", {"created_by_demo": True, "demo_session_id": " sid-atual "}, PASSE_OK,
     AGORA_EP, False, ""),
])
def test_regra_da_agenda_do_convidado(nome: str, agenda: Any, passe: Any, agora: int, vencida: bool,
                                      motivo: str) -> None:
    assert sched._is_demo_schedule_expired_or_revoked(agenda, passe, agora) == (vencida, motivo), nome


def test_identificador_da_sessao_do_convidado_nunca_vai_inteiro_para_o_log() -> None:
    h = sched._hash_demo_sid_for_log
    assert [h(v) for v in (None, "", "   ", 123, ["sid"])] == [None] * 5
    resumo = h("sid-atual")
    assert isinstance(resumo, str) and len(resumo) == 8 and int(resumo, 16) >= 0
    assert resumo == h("  sid-atual  ") and resumo != h("sid-velha") and "sid" not in resumo


def test_ciclo_pausa_a_agenda_do_convidado_sem_passe(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos(created_by_demo=True, demo_session_id="sid-velha"))
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    assert amb.db.docs[f"devices/{EST}/schedules/agenda-a"]["enabled"] is False, "a agenda é pausada"
    (reg,) = _hist(amb)
    assert reg["type"] == "skipped"
    assert reg["message"] == ("Ignorado e pausado: Agendamento de Usuário Teste encerrado "
                              "(nenhuma sessão ativa de Usuário Teste registrada na estação).")
    assert reg["extra"]["reason"] == "demo_pass_expired" and reg["extra"]["schedule_id"] == "agenda-a"
    assert "sid-velha" not in json.dumps(reg, default=str), "a sessão não vai para o histórico"
    (info,) = _eventos(amb, "demo_schedule_autopause_triggered")
    assert "sid-velha" not in json.dumps(info)
    assert not [p for p in amb.db.docs if "/commands/" in p], "nenhum comando é criado"


@pytest.mark.parametrize("passe,motivo", [
    (dict(PASSE_OK, session_id="sid-nova"), "agendamento pertence a uma sessão de Usuário Teste anterior já substituída"),
    (dict(PASSE_OK, expires_epoch=AGORA_EP - 1), "tempo do passe temporário de Usuário Teste expirado"),
    (dict(PASSE_OK, pass_claimed=False), "passe temporário de Usuário Teste encerrado ou revogado pelo administrador"),
])
def test_ciclo_pausa_a_agenda_do_convidado_com_passe_que_nao_vale(monkeypatch: pytest.MonkeyPatch,
                                                                 passe: Dict[str, Any], motivo: str) -> None:
    docs = _docs_basicos(created_by_demo=True, demo_session_id="sid-atual")
    docs[f"devices/{EST}/private/demo_auth"] = passe
    amb = _amb(monkeypatch, docs)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"]) == (0, 1) and amb.published == []
    assert amb.db.docs[f"devices/{EST}/schedules/agenda-a"]["enabled"] is False
    (reg,) = _hist(amb)
    assert reg["message"] == f"Ignorado e pausado: Agendamento de Usuário Teste encerrado ({motivo})."


def test_ciclo_le_o_passe_uma_vez_por_estacao(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_docs_basicos(created_by_demo=True, demo_session_id="sid-velha"),
            **_schedule(EST, "agenda-b", "06:00", [SEG])}
    docs[f"devices/{EST}/schedules/agenda-b"].update({"created_by_demo": True, "demo_session_id": "sid-velha"})
    amb = _amb(monkeypatch, docs)
    leituras: List[str] = []
    from test_scheduler_v5_28_0 import _DocRef
    original = _DocRef.get

    def _conta(self, transaction=None):
        if self.path.endswith("/private/demo_auth"):
            leituras.append(self.path)
        return original(self, transaction)

    monkeypatch.setattr(_DocRef, "get", _conta)
    body = amb.tick(TICK)
    assert body["skipped"] == 2 and len(leituras) == 1


def test_falha_ao_pausar_a_agenda_do_convidado_e_so_aviso(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos(created_by_demo=True, demo_session_id="sid-velha"))
    from test_scheduler_v5_28_0 import _DocRef
    original = _DocRef.set

    def _nao_grava(self, data, merge=False):
        if "/schedules/" in self.path:
            raise RuntimeError("sem permissao")
        return original(self, data, merge)

    monkeypatch.setattr(_DocRef, "set", _nao_grava)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    assert _eventos(amb, "demo_schedule_autopause_failed")[0]["level"] == "WARN"
    assert len(_hist(amb)) == 1, "o histórico é gravado mesmo sem conseguir pausar"


# ======================== 6. estação que não pode receber a agenda ========================
def test_agenda_de_estacao_sem_documento_conta_erro(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _schedule(EST, "agenda-a", "06:00", [SEG]))
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 0, 1) and amb.published == []
    assert _eventos(amb, "device_not_found")[0]["level"] == "WARN"
    assert sorted(amb.db.docs) == [f"devices/{EST}/schedules/agenda-a"], "nada é criado para a estação fantasma"


@pytest.mark.parametrize("dono", [None, "", "   "])
def test_agenda_de_estacao_sem_dono_e_pulada_sem_registro(monkeypatch: pytest.MonkeyPatch, dono: Any) -> None:
    docs = _docs_basicos()
    if dono is None:
        del docs[f"devices/{EST}"]["owner_uid"]
    else:
        docs[f"devices/{EST}"]["owner_uid"] = dono
    amb = _amb(monkeypatch, docs)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    assert _eventos(amb, "schedule_skipped_unowned_device")[0]["level"] == "WARN"
    assert _hist(amb) == [] and not [p for p in amb.db.docs if "/commands/" in p]


def test_dono_no_campo_antigo_tambem_vale(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = _docs_basicos()
    del docs[f"devices/{EST}"]["owner_uid"]
    docs[f"devices/{EST}"]["ownerUid"] = "owner-uid-1"
    amb = _amb(monkeypatch, docs)
    assert amb.tick(TICK)["executed"] == 1


def test_coordenadas_ilegiveis_nao_derrubam_a_agenda(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = _docs_basicos()
    docs[f"devices/{EST}"]["settings"].update({"latitude": "norte", "longitude": ["x"]})
    amb = _amb(monkeypatch, docs)
    body = amb.tick(TICK)
    assert (body["executed"], body["errors"]) == (1, 0)


# ======================== 7. o que o ciclo faz com cada resposta da reserva ========================
def _com_reserva(monkeypatch: pytest.MonkeyPatch, status: str, detalhe: Any = None,
                 docs: Optional[Dict[str, Dict[str, Any]]] = None) -> _Ambiente:
    amb = _amb(monkeypatch, docs or _docs_basicos())
    monkeypatch.setattr(sched, "_atomic_reserve_and_create_scheduled_command",
                        lambda *a, **k: (status, detalhe, 60, AGORA_EP, AGORA_EP + 120))
    return amb


@pytest.mark.parametrize("status,detalhe,evento,nivel", [
    ("schedule_disabled_or_changed", "disabled", "schedule_aborted_at_transaction", "INFO"),
    ("demo_schedule_expired", "tempo expirado", "schedule_aborted_at_transaction", "INFO"),
    ("already_blocked", "manual", "scheduled_occurrence_blocked", "INFO"),
    ("blocked_valve", "schedule", "scheduled_occurrence_blocked", "INFO"),
    ("owner_changed", None, "schedule_aborted_owner_changed", "WARN"),
    ("retry_expired", None, "schedule_retry_expired", "WARN"),
])
def test_reserva_recusada_pula_sem_enviar_e_sem_historico(monkeypatch: pytest.MonkeyPatch, status: str,
                                                          detalhe: Any, evento: str, nivel: str) -> None:
    amb = _com_reserva(monkeypatch, status, detalhe)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["duplicates"], body["errors"]) == (0, 1, 0, 0), status
    assert amb.published == [] and _hist(amb) == []
    (reg,) = _eventos(amb, evento)
    assert reg["level"] == nivel


def test_limite_do_convidado_avisa_sem_mostrar_a_sessao(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = _docs_basicos(created_by_demo=True, demo_session_id="sid-atual")
    docs[f"devices/{EST}/private/demo_auth"] = dict(PASSE_OK)
    amb = _com_reserva(monkeypatch, "demo_limit", "limite de 3 agendas", docs)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    (aviso,) = _eventos(amb, "demo_schedule_limit_rejected")
    assert aviso["level"] == "WARN"
    assert aviso["demo_sid_hash"] == sched._hash_demo_sid_for_log("sid-atual")
    assert "sid-atual" not in json.dumps(amb.logs)


def test_valvula_travada_na_transacao_vai_para_o_historico(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _com_reserva(monkeypatch, "locked", "manual")
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    (reg,) = _hist(amb)
    assert reg["message"] == "Ignorado (transação): Recurso ocupado por (manual)."
    assert reg["extra"]["locked_origin"] == "manual" and reg["extra"]["schedule_id"] == "agenda-a"


def test_duplicata_conta_como_duplicata(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _com_reserva(monkeypatch, "duplicate")
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["duplicates"], body["errors"]) == (0, 0, 1, 0)
    assert amb.published == [] and _eventos(amb, "duplicate_scheduled_command")


def test_resposta_desconhecida_da_reserva_conta_erro_e_nao_envia(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _com_reserva(monkeypatch, "resposta_que_nao_existe")
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 0, 1)
    assert amb.published == [], "na dúvida, não rega"


def test_no_minuto_de_tolerancia_agenda_ja_registrada_nao_repete(monkeypatch: pytest.MonkeyPatch) -> None:
    """06:01 olha a agenda das 06:00 de novo; se o histórico da ocorrência já existe, não faz nada."""
    docs = _docs_basicos()
    local = datetime.timezone(datetime.timedelta(hours=-3))
    cmd_id = sched.build_command_id("agenda-a", datetime.datetime(2026, 11, 30, tzinfo=local), "06:00")
    docs[f"devices/{EST}/history/cmd-{cmd_id}"] = {"type": "skipped", "message": "Ignorado: solo úmido"}
    amb = _amb(monkeypatch, docs)
    body = amb.tick("2026-11-30T09:01:20")
    assert (body["executed"], body["skipped"], body["duplicates"], body["errors"]) == (0, 0, 0, 0)
    assert amb.published == [] and not [p for p in amb.db.docs if "/commands/" in p]


# ======================== 8. chamadas manuais de contagem e erro fatal ========================
def test_contagem_de_atualizacao_parada_nao_grava(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = _docs_basicos()
    docs[f"devices/{EST}"]["ota_status"] = {"in_progress": True, "status": "pending", "last_command_id": "ota-1",
                                            "started_epoch": AGORA_EP - sched.OTA_NO_ACK_GRACE_SEC - 1}
    amb = _amb(monkeypatch, docs)
    antes = json.dumps(amb.db.docs, sort_keys=True, default=str)
    monkeypatch.setattr(sched.time, "time", lambda: float(AGORA_EP))
    monkeypatch.setattr(sched, "_utcnow", lambda: AGORA)
    resposta = sched.lambda_handler({"agrosmart_ota_stale_dryrun": True}, None)
    assert resposta == {"dry_run": True, "ota_stale_candidates": 1,
                        "grace_sec": sched.OTA_NO_ACK_GRACE_SEC, "active_timeout_sec": sched.OTA_ACTIVE_TIMEOUT_SEC}
    assert json.dumps(amb.db.docs, sort_keys=True, default=str) == antes and amb.published == []
    for chave in ("true", 1, None):
        assert "dry_run" not in sched.lambda_handler({"agrosmart_ota_stale_dryrun": chave}, None)


def test_contagem_de_manuais_sem_confirmacao_nao_grava(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    chamadas: List[Dict[str, Any]] = []
    monkeypatch.setattr(sched, "_expire_unacked_manual_commands",
                        lambda db, agora, dry_run=False, **k: chamadas.append({"dry_run": dry_run, **k}) or (3, 0))
    monkeypatch.setattr(sched.time, "time", lambda: float(AGORA_EP))
    monkeypatch.setattr(sched, "_utcnow", lambda: AGORA)
    resposta = sched.lambda_handler({"agrosmart_unacked_dryrun": True}, None)
    assert resposta["dry_run"] is True and resposta["unacked_candidates"] == 3
    assert resposta["grace_sec"] == sched.UNACKED_COMMAND_GRACE_SEC and isinstance(resposta["command_ids"], list)
    assert chamadas == [{"dry_run": True}] and amb.published == []


def test_marcacao_unica_dos_manuais_antigos_exige_a_palavra_certa(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    chamadas: List[Dict[str, Any]] = []
    monkeypatch.setattr(sched, "_expire_unacked_manual_commands",
                        lambda db, agora, dry_run=False, **k: chamadas.append({"dry_run": dry_run, **k}) or (2, 1))
    monkeypatch.setattr(sched.time, "time", lambda: float(AGORA_EP))
    monkeypatch.setattr(sched, "_utcnow", lambda: AGORA)
    for ruim in (True, "confirmo", "SIM", None, 1):
        assert sched.lambda_handler({"agrosmart_unacked_backfill": ruim}, None) == {
            "backfill": "recusado", "motivo": "use DIAGNOSTICO ou CONFIRMO"}
    assert chamadas == []
    diag = sched.lambda_handler({"agrosmart_unacked_backfill": "DIAGNOSTICO"}, None)
    assert (diag["backfill"], diag["unacked_candidates"], diag["failures"]) == ("DIAGNOSTICO", 2, 1)
    conf = sched.lambda_handler({"agrosmart_unacked_backfill": "CONFIRMO"}, None)
    assert (conf["backfill"], conf["marked"], conf["failures"], conf["command_ids"]) == ("CONFIRMO", 2, 1, None)
    assert [c["dry_run"] for c in chamadas] == [True, False]
    assert all(c["lookback_sec"] == sched.UNACKED_BACKFILL_LOOKBACK_SEC for c in chamadas)
    assert amb.published == []


def test_erro_fatal_do_ciclo_e_registrado_e_devolvido_para_a_aws(monkeypatch: pytest.MonkeyPatch,
                                                                capsys: pytest.CaptureFixture) -> None:
    def _sem_banco():
        raise RuntimeError("firestore fora do ar")

    monkeypatch.setattr(sched, "get_firestore_client", _sem_banco)
    monkeypatch.setattr(sched.time, "time", lambda: float(AGORA_EP))
    monkeypatch.setattr(sched, "_utcnow", lambda: AGORA)
    with pytest.raises(RuntimeError):
        sched.lambda_handler({}, None)
    (erro,) = [reg for reg in _logs(capsys) if reg.get("event_name") == "scheduler_critical_error"]
    assert erro["level"] == "ERROR" and erro["error_type"] == "RuntimeError"


# ======================== 9. trava da válvula e atualização parada (funções puras) ========================
AGORA_DT = AGORA


@pytest.mark.parametrize("nome,estado,ocupada", [
    ("estado que não é objeto", "texto", False),
    ("fechada e sem reserva", {"valve_open": False, "valve_pending": False}, False),
    ("reserva dentro do prazo", {"valve_pending": True, "current_command_id": "c",
                                 "reservation_expires_epoch": AGORA_EP + 1}, True),
    ("reserva vencendo neste segundo", {"valve_pending": True, "current_command_id": "c",
                                        "reservation_expires_epoch": AGORA_EP}, True),
    ("reserva vencida", {"valve_pending": True, "current_command_id": "c",
                         "reservation_expires_epoch": AGORA_EP - 1}, False),
    ("reserva sem dono não trava", {"valve_pending": True, "current_command_id": None,
                                    "reservation_expires_epoch": AGORA_EP + 500}, False),
    ("reserva antiga sem prazo, dentro do tempo máximo",
     {"valve_pending": True, "current_command_id": "c", "reserved_epoch": AGORA_EP - 1000}, True),
    ("reserva antiga sem prazo, além do tempo máximo",
     {"valve_pending": True, "current_command_id": "c", "reserved_epoch": AGORA_EP - 1036}, False),
    ("reserva sem prazo e sem horário", {"valve_pending": True, "current_command_id": "c"}, False),
    ("prazo que é verdadeiro/falso não vale", {"valve_pending": True, "current_command_id": "c",
                                               "reservation_expires_epoch": True}, False),
    ("aberta com fim no futuro", {"valve_open": True, "valve_ends_at": AGORA_DT + datetime.timedelta(seconds=30)}, True),
    ("aberta com fim há 15 s (tolerância)",
     {"valve_open": True, "valve_ends_at": AGORA_DT - datetime.timedelta(seconds=15)}, True),
    ("aberta com fim há 16 s", {"valve_open": True, "valve_ends_at": AGORA_DT - datetime.timedelta(seconds=16)}, False),
    ("aberta sem fim previsto", {"valve_open": True}, False),
    ("aberta com fim em texto", {"valve_open": True, "valve_ends_at": "2026-11-30T09:10:00Z"}, False),
    ("aberta com fim sem fuso (vale UTC)",
     {"valve_open": True, "valve_ends_at": (AGORA_DT + datetime.timedelta(seconds=30)).replace(tzinfo=None)}, True),
    ("aberta como texto não trava", {"valve_open": "true", "valve_ends_at": AGORA_DT + datetime.timedelta(hours=1)},
     False),
])
def test_quando_a_valvula_conta_como_ocupada(nome: str, estado: Any, ocupada: bool) -> None:
    assert (sched.COMMAND_TTL_SECONDS, sched.MAX_VALVE_DURATION_S, sched.STALE_LOCK_GRACE_SEC) == (120, 900, 15)
    assert sched._is_valve_lock_still_active(estado, AGORA_DT) is ocupada, nome


class _Carimbo:
    def __init__(self, valor: Any) -> None:
        self.valor = valor

    def timestamp(self) -> float:
        if isinstance(self.valor, Exception):
            raise self.valor
        return self.valor


def test_leitura_de_horario_do_firestore() -> None:
    e = sched._epoch_of
    assert [e(v) for v in (None, True, False, 0, -5, "123", [1])] == [None] * 7
    assert e(1800000000) == 1800000000.0 and e(12.5) == 12.5
    assert e(_Carimbo(1800000000.25)) == 1800000000.25
    assert e(_Carimbo(RuntimeError("x"))) is None
    assert e(AGORA_DT) == float(AGORA_EP)


@pytest.mark.parametrize("nome,ota,motivo", [
    ("não é objeto", "texto", None),
    ("não está em andamento", {"in_progress": False, "status": "pending", "started_epoch": 1}, None),
    ("esperando reinício é da função de presença", {"in_progress": True, "awaiting_reboot": True,
                                                    "status": "started", "started_epoch": 1}, None),
    ("pedido não entregue", {"in_progress": True, "status": "pending", "started_epoch": AGORA_EP - 121},
     "ota_not_delivered"),
    ("pedido no limite da espera", {"in_progress": True, "status": "pending", "started_epoch": AGORA_EP - 120}, None),
    ("pedido sem horário usa a última atualização", {"in_progress": True, "status": "pending",
                                                    "updated_at": AGORA_EP - 121}, "ota_not_delivered"),
    ("pedido sem horário nenhum", {"in_progress": True, "status": "pending"}, None),
    ("download sem sinal", {"in_progress": True, "status": "started", "updated_at": AGORA_EP - 901},
     "ota_no_ack_timeout"),
    ("download no limite", {"in_progress": True, "status": "started", "updated_at": AGORA_EP - 900}, None),
    ("recebido sem atualização usa o início", {"in_progress": True, "status": "received",
                                              "started_epoch": AGORA_EP - 901}, "ota_no_ack_timeout"),
    ("status vazio conta como em andamento", {"in_progress": True, "started_epoch": AGORA_EP - 901},
     "ota_no_ack_timeout"),
    ("status que o agendador não conhece", {"in_progress": True, "status": "verifying",
                                           "started_epoch": AGORA_EP - 99999}, None),
])
def test_quando_uma_atualizacao_de_firmware_conta_como_parada(nome: str, ota: Any, motivo: Optional[str]) -> None:
    assert (sched.OTA_NO_ACK_GRACE_SEC, sched.OTA_ACTIVE_TIMEOUT_SEC) == (120, 900)
    assert sched._ota_stale_reason(ota, AGORA_EP) == motivo, nome


def test_varredura_de_atualizacao_parada_conta_sem_gravar_e_isola_erro(monkeypatch: pytest.MonkeyPatch,
                                                                      capsys: pytest.CaptureFixture) -> None:
    parado = {"in_progress": True, "status": "pending", "last_command_id": "ota-1",
              "started_epoch": AGORA_EP - 500, "target_version": "5.35.4"}
    docs = {**_station(EST, -3), **_station("est-2", -3), **_station("est-3", -3)}
    docs[f"devices/{EST}"]["ota_status"] = dict(parado)
    docs["devices/est-2"]["ota_status"] = dict(parado, last_command_id="ota-2")
    db = _FakeDb(docs)
    antes = json.dumps(db.docs, sort_keys=True, default=str)
    assert sched._expire_stale_ota(db, AGORA_EP, dry_run=True) == (2, 0)
    assert json.dumps(db.docs, sort_keys=True, default=str) == antes
    marca_real = sched._mark_ota_stale

    def _marca(banco, dev_ref, agora):
        if dev_ref.id == "est-2":
            raise RuntimeError("falha simulada " + "x" * 400)
        return marca_real(banco, dev_ref, agora)

    monkeypatch.setattr(sched, "_mark_ota_stale", _marca)
    assert sched._expire_stale_ota(db, AGORA_EP) == (1, 1)
    ota = db.docs[f"devices/{EST}"]["ota_status"]
    assert (ota["in_progress"], ota["status"], ota["reason"], ota["error"]) == (
        False, "failed", "ota_not_delivered", "no_station_response")
    assert ota["target_version"] == "5.35.4", "a versão pedida continua no registro"
    assert db.docs[f"devices/{EST}/demo_view/current"]["ota_status"]["status"] == "failed"
    hist = db.docs[f"devices/{EST}/history/cmd-ota-1"]
    assert (hist["event_code"], hist["status"], hist["reason"]) == ("OTA_NO_ACK_TIMEOUT", "unconfirmed",
                                                                    "ota_not_delivered")
    assert hist["message"].startswith("Atualização não entregue")
    assert db.docs["devices/est-2"]["ota_status"]["in_progress"] is True, "a que falhou fica para a próxima passada"
    registros = _logs(capsys)
    (aviso,) = [reg for reg in registros if reg.get("event_name") == "ota_stale_mark_failed"]
    assert aviso["level"] == "WARN" and len(aviso["error"]) == 200
    (resumo,) = [reg for reg in registros if reg.get("event_name") == "ota_stale_sweep"]
    assert (resumo["marked"], resumo["failures"]) == (1, 1)


# ======================== 10. a agenda ou a estação mudam entre a decisão e a reserva ========================
def _muda_antes_da_reserva(monkeypatch: pytest.MonkeyPatch, amb: _Ambiente, mudanca) -> None:
    """Aplica `mudanca(docs, command_id)` logo antes da transação da reserva (que é a de verdade)."""
    def _reserva(db, device_ref, command_id, *a, **k):
        mudanca(amb.db.docs, command_id)
        return RESERVA_REAL(db, device_ref, command_id, *a, **k)

    monkeypatch.setattr(sched, "_atomic_reserve_and_create_scheduled_command", _reserva)


AGENDA = f"devices/{EST}/schedules/agenda-a"


@pytest.mark.parametrize("nome,mudanca,motivo", [
    ("agenda apagada", lambda docs, cmd: docs.pop(AGENDA), "deleted"),
    ("agenda pausada", lambda docs, cmd: docs[AGENDA].update({"enabled": False}), "disabled"),
    ("pausada com texto no lugar de falso", lambda docs, cmd: docs[AGENDA].update({"enabled": "true"}), "disabled"),
    ("horário trocado", lambda docs, cmd: docs[AGENDA].update({"time": "07:00"}), "reconfigured"),
    ("dia retirado", lambda docs, cmd: docs[AGENDA].update({"days": [2, 3]}), "reconfigured"),
    ("dias ilegíveis", lambda docs, cmd: docs[AGENDA].update({"days": "seg"}), "reconfigured"),
])
def test_agenda_mudou_durante_a_decisao_nao_rega(monkeypatch: pytest.MonkeyPatch, nome: str, mudanca,
                                                 motivo: str) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    _muda_antes_da_reserva(monkeypatch, amb, mudanca)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0), nome
    assert amb.published == [] and not [p for p in amb.db.docs if "/commands/" in p], nome
    (reg,) = _eventos(amb, "schedule_aborted_at_transaction")
    assert (reg["decision"], reg["reason"]) == ("schedule_disabled_or_changed", motivo)
    estado = amb.db.docs[f"devices/{EST}"]["state"]
    assert estado["valve_pending"] is False and estado["valve_open"] is False


def test_estacao_apagada_durante_a_decisao_conta_erro_e_nao_cria_nada(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    _muda_antes_da_reserva(monkeypatch, amb, lambda docs, cmd: docs.pop(f"devices/{EST}"))
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 0, 1)
    assert amb.published == [] and f"devices/{EST}" not in amb.db.docs, "a estação não é recriada sem dono"
    assert not [p for p in amb.db.docs if "/commands/" in p]


def test_ocorrencia_ja_registrada_como_pulada_nao_e_refeita(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    _muda_antes_da_reserva(
        monkeypatch, amb,
        lambda docs, cmd: docs.update({f"devices/{EST}/history/cmd-{cmd}": {"schedule_skip_final": True}}))
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    (reg,) = _eventos(amb, "scheduled_occurrence_blocked")
    assert reg["decision"] == "already_blocked"
    assert not [p for p in amb.db.docs if "/commands/" in p]


def test_atualizacao_de_firmware_que_comeca_durante_a_decisao_trava_a_rega(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    _muda_antes_da_reserva(
        monkeypatch, amb,
        lambda docs, cmd: docs[f"devices/{EST}"].update(
            {"ota_status": {"in_progress": True, "status": "started", "started_epoch": AGORA_EP - 5,
                            "updated_at": AGORA_EP - 5, "last_command_id": "ota-1"}}))
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    (reg,) = _hist(amb)
    assert reg["message"] == "Ignorado (transação): Recurso ocupado por (ota_in_progress)."
    assert reg["extra"]["locked_origin"] == "ota_in_progress"
    assert not [p for p in amb.db.docs if "/commands/" in p]


def test_rega_desta_mesma_ocorrencia_ja_aberta_conta_como_duplicata(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    _muda_antes_da_reserva(
        monkeypatch, amb,
        lambda docs, cmd: docs[f"devices/{EST}"].update(
            {"state": {"valve_open": True, "valve_pending": False, "current_command_id": cmd,
                       "valve_ends_at": datetime.datetime(2099, 1, 1, tzinfo=UTC)}}))
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["duplicates"], body["errors"]) == (0, 0, 1, 0)
    assert amb.published == [], "não manda LIGAR de novo para uma rega que já está aberta"


# ======================== 11. leitura do solo que não dá para usar ========================
from test_scheduler_v5_35_0 import LEITURA_REAL, _com_tabela, _leitura, _Tabela  # noqa: E402


def _leitura_com(solo: Any) -> Dict[str, Any]:
    item = _leitura(AGORA_EP - 20)
    item["sensors"]["soil_moisture"] = solo
    return item


@pytest.mark.parametrize("solo,evento", [
    (None, "soil_moisture_missing_field"),
    (True, "soil_moisture_missing_field"),
    (False, "soil_moisture_missing_field"),
    ("molhado", "soil_moisture_invalid_type"),
    ([20], "soil_moisture_invalid_type"),
])
def test_umidade_ausente_ou_ilegivel_nao_vira_numero(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture,
                                                     solo: Any, evento: str) -> None:
    tabela = _Tabela([_leitura_com(solo)])
    _com_tabela(monkeypatch, tabela)
    snap, idade = LEITURA_REAL(EST, {"telemetry_interval_ms": 30000})
    assert snap is None and idade == 180
    (aviso,) = [reg for reg in _logs(capsys) if reg.get("event_name") == evento]
    assert aviso["level"] == "WARN"
    # a segunda chamada do mesmo ciclo não consulta a tabela de novo
    consultas = len(tabela.consultas)
    assert LEITURA_REAL(EST, {"telemetry_interval_ms": 30000}) == (None, 180)
    assert len(tabela.consultas) == consultas


def test_tabela_fora_do_ar_devolve_sem_leitura(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    class _Quebrada:
        def query(self, **kw: Any) -> Dict[str, Any]:
            raise RuntimeError("dynamodb fora do ar")

    _com_tabela(monkeypatch, _Quebrada())  # type: ignore[arg-type]
    snap, idade = LEITURA_REAL(EST, {"telemetry_interval_ms": 30000})
    assert snap is None and idade > 0
    (aviso,) = [reg for reg in _logs(capsys) if reg.get("event_name") == "telemetry_read_failed"]
    assert aviso["level"] == "WARN" and aviso["error"].startswith("RuntimeError")


def test_ciclo_sem_leitura_do_solo_pula_a_agenda(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _amb(monkeypatch, _docs_basicos())
    monkeypatch.setattr(sched, "get_latest_telemetry_snapshot", lambda device_id, settings=None: (None, 180))
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (0, 1, 0) and amb.published == []
    (reg,) = _hist(amb)
    assert reg["type"] == "skipped" and reg["extra"]["skip_code"] == "telemetry_stale"


@pytest.mark.parametrize("bruto,esperado", [
    (1, 60), ("2", 120), ("2.9", 120), (15, 900), (20, 900), (None, 300), ("abc", 300), (float("nan"), 300),
    (float("inf"), 300), ([], 300),
    # Comportamento de hoje, anotado no SCH-REFAC-01: fração de minuto, zero ou negativo viram 1 segundo
    # (as regras do Firestore não deixam o site gravar esses valores).
    (0.5, 1), (0, 1), (-3, 1),
])
def test_duracao_da_agenda_em_minutos(bruto: Any, esperado: int) -> None:
    assert sched._parse_schedule_duration_s({"duration_minutes": bruto}) == esperado


@pytest.mark.parametrize("segundos,esperado", [
    (10, 10), (45, 45), (900, 900), (9, 60), (901, 60), (True, 60), ("45", 60), (45.0, 60), (None, 60),
])
def test_duracao_da_agenda_em_segundos_tem_prioridade_dentro_da_faixa(segundos: Any, esperado: int) -> None:
    assert sched._parse_schedule_duration_s({"duration_s": segundos, "duration_minutes": 1}) == esperado
