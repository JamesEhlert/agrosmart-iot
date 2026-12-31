"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_sendcommand_v5_48_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA DE CRIACAO: 2026-12-25T03:52:00Z (UTC)
VERSAO: v5.48.0 (SendCommand) — pacote `cmd` da auditoria das Lambdas de 23/12
PROPÓSITO: Testes offline (pytest, sem rede). Cada teste nasceu de uma prova da auditoria que reproduzia o
defeito na 5.47.0 e agora afirma o comportamento corrigido:
  - CMD-CFG-RL-PREAUTH-01: `config` recusado do convidado não gasta o limite de ajustes da estação;
  - ERR-CLASS-01: sem Firestore (cliente ausente ou falha na transação) = 503 + Retry-After, nunca 403/500;
    publicação que o IoT Core não aceitou agora = 503 + Retry-After;
  - CMD-PUBFAIL-LOCK-01: publicação recusada pela AWS solta a reserva; entrega incerta mantém;
  - JSON-DEPTH-01: corpo com milhares de níveis = 400, sem log de erro;
  - DEMO-CLAIM-SLEEP-01: resgate com `device_id` inválido gasta o limite por IP;
  - INPUT-TYPES-01: `command_id` no formato `__x__` = 400.
Rodar (da raiz do repositório): python -m pytest backend/tests/caracterizacao/test_sendcommand_v5_48_0.py
=====================================================================================
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List

import pytest

from _caminhos import lambda_path  # noqa: E402
from test_regras_sendcommand import _call, _db, _env, _off, _on  # noqa: E402
from test_sendcommand_v5_32_0 import DEV_ID, _owner_ota_event, sc  # noqa: E402


class _DdbFalso:
    """UpdateItem com a mesma condição da Lambda: conta por chave e recusa ao chegar em `:max`."""

    def __init__(self) -> None:
        self.n: Dict[str, int] = {}

    def update_item(self, **kw: Any) -> None:
        chave = kw["Key"]["rl_key"]["S"]
        maximo = int(kw["ExpressionAttributeValues"][":max"]["N"])
        if self.n.get(chave, 0) >= maximo:
            raise _erro_aws("ConditionalCheckFailedException", "UpdateItem")
        self.n[chave] = self.n.get(chave, 0) + 1


def _erro_aws(code: str, op: str = "Publish") -> Exception:
    try:
        return sc.ClientError({"Error": {"Code": code, "Message": "x"}}, op)
    except TypeError:
        e = sc.ClientError(code)
        e.response = {"Error": {"Code": code}}
        return e


def _publica_ok(published: List[Dict[str, Any]]):
    return lambda topic, mqtt_json_str: (published.append({"topic": topic, "payload": json.loads(mqtt_json_str)}) or 4.2)


def _publica_falhando(exc: Exception):
    def _falha(topic: str, mqtt_json_str: str) -> float:
        raise exc
    return _falha


def _logs(monkeypatch: pytest.MonkeyPatch) -> List[Dict[str, Any]]:
    linhas: List[Dict[str, Any]] = []
    original = sc._log
    monkeypatch.setattr(sc, "_log", lambda level, event_name, **f: (linhas.append({"level": level, "event": event_name, **f}),
                                                                   original(level, event_name, **f))[1])
    return linhas


def _estado(db) -> Dict[str, Any]:
    return dict(db.docs[f"devices/{DEV_ID}"].get("state") or {})


# ---------------------------------------------------------------------------------------------
# CMD-CFG-RL-PREAUTH-01
# ---------------------------------------------------------------------------------------------
def _limite_real(monkeypatch: pytest.MonkeyPatch, db) -> tuple[List[Dict[str, Any]], _DdbFalso]:
    published = _env(monkeypatch, db)
    monkeypatch.undo()  # volta o limite REAL (o _env tira)
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", _publica_ok(published))
    ddb = _DdbFalso()
    monkeypatch.setattr(sc, "ddb_client", ddb)
    return published, ddb


def test_config_recusado_do_convidado_nao_gasta_o_limite_da_estacao(monkeypatch: pytest.MonkeyPatch) -> None:
    published, ddb = _limite_real(monkeypatch, _db())
    cfg = {"device_id": DEV_ID, "action": "config", "telemetry_interval_ms": 60000}
    do_convidado = [_call(dict(cfg, command_id=f"cfgdemo{i}"), demo=True)[0] for i in range(6)]
    assert do_convidado == [403] * 6
    assert not [k for k in ddb.n if k.startswith("cfg_dev")], "o convidado não pode gastar o limite da estação"
    status, body, _ = _call(dict(cfg, command_id="cfg-do-titular"))
    assert status == 200, body
    assert len(published) == 1 and published[0]["payload"]["action"] == "config"
    assert sum(v for k, v in ddb.n.items() if k.startswith("cfg_dev")) == 1


def test_limite_de_ajustes_da_estacao_continua_valendo_para_o_titular(monkeypatch: pytest.MonkeyPatch) -> None:
    _, ddb = _limite_real(monkeypatch, _db())
    monkeypatch.setattr(sc, "DEVICE_CONFIG_PER_MIN", 2)
    cfg = {"device_id": DEV_ID, "action": "config", "telemetry_interval_ms": 60000}
    respostas = [_call(dict(cfg, command_id=f"cfg-titular-{i}"))[0] for i in range(3)]
    assert respostas[:2] == [200, 200] and respostas[2] == 429
    status, body, headers = _call(dict(cfg, command_id="cfg-titular-9"))
    assert status == 429 and body["reason"] == "config_rate_limited" and "Retry-After" in headers


def test_convidado_continua_com_o_limite_por_pessoa(monkeypatch: pytest.MonkeyPatch) -> None:
    _, ddb = _limite_real(monkeypatch, _db())
    monkeypatch.setattr(sc, "USER_CMD_PER_MIN_DEMO", 2)
    cfg = {"device_id": DEV_ID, "action": "config", "telemetry_interval_ms": 60000}
    respostas = [_call(dict(cfg, command_id=f"cfgdemo{i}"), demo=True) for i in range(3)]
    assert [r[0] for r in respostas] == [403, 403, 429]
    assert respostas[2][1]["reason"] == "user_rate_limited"


# ---------------------------------------------------------------------------------------------
# ERR-CLASS-01
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("corpo", [
    _off(),
    _on(60),
    {"device_id": DEV_ID, "action": "config", "telemetry_interval_ms": 60000},
])
def test_sem_cliente_do_firestore_responde_503_com_retry_after(monkeypatch: pytest.MonkeyPatch, corpo) -> None:
    published = _env(monkeypatch, _db())
    monkeypatch.setattr(sc, "_get_firestore", lambda: None)
    status, body, headers = _call(dict(corpo))
    assert status == 503, body
    assert body["reason"] == "dependency_unavailable"
    assert headers.get("Retry-After") == str(sc.DEPENDENCY_RETRY_AFTER_SEC) == str(body["retry_after_sec"])
    assert published == []


class ServiceUnavailable(Exception):
    """Mesmo nome da classe do google.api_core que o Firestore levanta quando está fora."""


def _transacao_que_falha(monkeypatch: pytest.MonkeyPatch, db, exc: Exception) -> None:
    class _Tx:
        def __getattr__(self, nome: str) -> Any:
            raise exc
    monkeypatch.setattr(db, "transaction", lambda: _Tx())


def test_firestore_fora_na_transacao_responde_503_e_nao_publica(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    linhas = _logs(monkeypatch)
    _transacao_que_falha(monkeypatch, db, ServiceUnavailable("503 The service is currently unavailable"))
    for corpo in (_off(), _on(60, command_id="cmd-fs-fora")):
        status, body, headers = _call(corpo)
        assert status == 503, body
        assert body["reason"] == "dependency_unavailable" and headers.get("Retry-After")
    assert published == []
    erros = [linha for linha in linhas if linha["event"] == "command_reservation_dependency_error"]
    assert len(erros) == 2 and erros[0]["error_code"] == "ServiceUnavailable"
    assert "unavailable" not in json.dumps(erros).lower().replace("serviceunavailable", "")


def test_erro_do_nosso_codigo_na_reserva_continua_500(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    _transacao_que_falha(monkeypatch, db, KeyError("campo"))
    status, body, headers = _call(_off())
    assert status == 500 and "Retry-After" not in headers
    assert published == []


@pytest.mark.parametrize("exc,transiente", [
    ("ThrottlingException", True),
    ("InternalFailureException", True),
    ("ServiceUnavailableException", True),
    ("ForbiddenException", False),
])
def test_publicacao_que_o_iot_nao_aceitou_agora_responde_503(monkeypatch: pytest.MonkeyPatch, exc, transiente) -> None:
    db = _db()
    _env(monkeypatch, db)
    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", _publica_falhando(_erro_aws(exc)))
    status, body, headers = _call(_on(60, command_id=f"cmd-pub-{exc[:6].lower()}"))
    if transiente:
        assert status == 503 and body["reason"] == "dependency_unavailable" and headers.get("Retry-After")
    else:
        assert status == 500 and "Retry-After" not in headers


# ---------------------------------------------------------------------------------------------
# CMD-PUBFAIL-LOCK-01
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("codigo", sorted(["ForbiddenException", "AccessDeniedException", "UnauthorizedException",
                                           "InvalidRequestException", "MethodNotAllowedException", "ThrottlingException"]))
def test_publicacao_recusada_solta_a_reserva_e_o_proximo_ligar_passa(monkeypatch: pytest.MonkeyPatch, codigo) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", _publica_falhando(_erro_aws(codigo)))
    status, _, _ = _call(_on(900, command_id="cmd-recusado-1"))
    assert status in (500, 503)
    cmd = db.docs[f"devices/{DEV_ID}/commands/cmd-recusado-1"]
    assert cmd["status"] == "publish_failed"
    assert cmd["error"]["message"].endswith(f":{codigo}") and " " not in cmd["error"]["message"]
    st = _estado(db)
    assert st["valve_pending"] is False and st["valve_open"] is False
    assert st["current_command_id"] is None and st["reservation_expires_epoch"] == 0
    assert st["confirmation_source"] == "publish_rejected" and st["execution_evidence"] == "not_published"

    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", _publica_ok(published))
    status2, body2, _ = _call(_on(60, command_id="cmd-novo-2"))
    assert status2 == 200, body2
    assert [p["payload"]["command_id"] for p in published] == ["cmd-novo-2"]
    assert _estado(db)["current_command_id"] == "cmd-novo-2"


@pytest.mark.parametrize("exc", [
    "InternalFailureException",
    "ServiceUnavailableException",
    TimeoutError("sem resposta"),
])
def test_entrega_incerta_mantem_a_reserva(monkeypatch: pytest.MonkeyPatch, exc) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    erro = _erro_aws(exc) if isinstance(exc, str) else exc
    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", _publica_falhando(erro))
    _call(_on(900, command_id="cmd-incerto-1"))
    assert db.docs[f"devices/{DEV_ID}/commands/cmd-incerto-1"]["status"] == "publish_failed"
    st = _estado(db)
    assert st["valve_pending"] is True and st["current_command_id"] == "cmd-incerto-1"

    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", _publica_ok(published))
    status2, body2, headers2 = _call(_on(60, command_id="cmd-outro-2"))
    assert status2 == 409 and headers2.get("Retry-After"), body2
    assert published == []
    # o reenvio do MESMO comando, dentro da validade, republica (CMD-RETRY-EXP-01)
    status3, body3, _ = _call(_on(900, command_id="cmd-incerto-1"))
    assert status3 == 200, body3
    assert [p["payload"]["command_id"] for p in published] == ["cmd-incerto-1"]


def test_recusa_nao_mexe_em_valvula_que_ja_abriu(monkeypatch: pytest.MonkeyPatch) -> None:
    """Corrida improvável: o ACK `started` chegou antes do registro da falha. A válvula aberta manda."""
    db = _db()
    _env(monkeypatch, db)

    def _falha_depois_de_abrir(topic: str, mqtt_json_str: str) -> float:
        # o que a AckToFirestore grava no ACK `started`: estado da válvula e status do comando, juntos
        db.docs[f"devices/{DEV_ID}"]["state"].update({"valve_open": True, "valve_pending": False})
        db.docs[f"devices/{DEV_ID}/commands/cmd-corrida-1"].update({"status": "started", "last_status": "started"})
        raise _erro_aws("ForbiddenException")
    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", _falha_depois_de_abrir)
    _call(_on(60, command_id="cmd-corrida-1"))
    st = _estado(db)
    assert st["valve_open"] is True and st["current_command_id"] == "cmd-corrida-1"
    assert db.docs[f"devices/{DEV_ID}/commands/cmd-corrida-1"]["status"] == "started"


def test_classificacao_dos_codigos() -> None:
    assert sc._publish_was_rejected("ClientError:ForbiddenException")
    assert not sc._publish_was_rejected("ClientError:InternalFailureException")
    assert not sc._publish_was_rejected("ForbiddenException")       # sem a classe na frente não é código da AWS
    assert not sc._publish_was_rejected(None)
    assert sc._publish_error_is_transient("ClientError:ThrottlingException")
    assert sc._publish_error_is_transient("EndpointConnectionError")
    assert not sc._publish_error_is_transient("ClientError:ForbiddenException")
    assert not sc._publish_error_is_transient("KeyError")
    assert sc._is_dependency_error(ServiceUnavailable("x"))
    assert not sc._is_dependency_error(KeyError("x")) and not sc._is_dependency_error(ValueError("x"))
    fora = type("PermissionDenied", (Exception,), {"__module__": "google.api_core.exceptions"})
    assert sc._is_dependency_error(fora("x"))


def test_lista_de_recusa_igual_a_do_agendador() -> None:
    fonte = lambda_path("AgroSmart_Scheduler_Logic", "AgroSmart_Scheduler_Logic.py").read_text(encoding="utf-8")
    bloco = re.search(r"_PUBLISH_REJECTED_AWS_CODES = frozenset\(\{(.*?)\}\)", fonte, re.S)
    assert bloco, "lista do agendador não encontrada"
    do_agendador = set(re.findall(r'"(\w+Exception)"', bloco.group(1)))
    import sendcommand.requisicao as requisicao
    assert do_agendador == set(requisicao._publish_rejected_aws_codes())


# ---------------------------------------------------------------------------------------------
# JSON-DEPTH-01
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("rota", [None, "/demo/claim"])
def test_json_muito_aninhado_responde_400_sem_log_de_erro(monkeypatch: pytest.MonkeyPatch, rota) -> None:
    _env(monkeypatch, _db())
    linhas = _logs(monkeypatch)
    ev = _owner_ota_event({})
    ev["body"] = '{"a":' + "[" * 6000 + "]" * 6000 + "}"
    assert len(ev["body"]) < 16384
    if rota:
        ev["resource"] = rota
    resp = sc.lambda_handler(ev, None)
    assert resp["statusCode"] == 400, resp["body"][:80]
    assert "JSON" in json.loads(resp["body"])["message"]
    assert not [linha for linha in linhas if linha["level"] == "ERROR"]


# ---------------------------------------------------------------------------------------------
# DEMO-CLAIM-SLEEP-01
# ---------------------------------------------------------------------------------------------
def _evento_resgate(device_id: str) -> Dict[str, Any]:
    ev = _owner_ota_event({"action": "claim_demo_pass", "device_id": device_id, "demo_pass_token": "AGRO-AAAA-BBBB"})
    ev["resource"] = "/demo/claim"
    ev["requestContext"] = {"identity": {"sourceIp": "127.0.0.1"}}
    return ev


def test_resgate_com_device_id_invalido_gasta_o_limite_por_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    _env(monkeypatch, _db())
    dormidas: List[float] = []
    consumos: List[str] = []
    monkeypatch.setattr(sc.time, "sleep", lambda s: dormidas.append(s))
    monkeypatch.setattr(sc, "APPCHECK_MODE", "off")
    orcamento = {"resta": 6}

    def _consome(ip: str) -> bool:
        consumos.append(ip)
        orcamento["resta"] -= 1
        return orcamento["resta"] >= 0
    monkeypatch.setattr(sc, "_consume_ip_claim_attempt", _consome)
    respostas = [sc.lambda_handler(_evento_resgate("id invalido!"), None) for _ in range(50)]
    codigos = [r["statusCode"] for r in respostas]
    assert len(consumos) == 50, "todo pedido anônimo gasta o limite por IP, válido ou não"
    assert codigos[:6] == [400] * 6 and set(codigos[6:]) == {429}
    assert (respostas[-1].get("headers") or {}).get("Retry-After") == "60"
    assert (respostas[0].get("headers") or {}).get("Cache-Control") == "no-store"


# ---------------------------------------------------------------------------------------------
# INPUT-TYPES-01 (nome reservado pelo Firestore) e versão no log
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("command_id", ["__x__", "____", "__cmd-1__"])
def test_command_id_reservado_pelo_firestore_responde_400(monkeypatch: pytest.MonkeyPatch, command_id) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    status, body, _ = _call(_on(60, command_id=command_id))
    assert status == 400 and "command_id" in body["message"]
    assert published == [] and f"devices/{DEV_ID}/commands/{command_id}" not in db.docs


@pytest.mark.parametrize("command_id", ["_x_", "__x", "x__", "a__b__c"])
def test_command_id_com_sublinhado_comum_continua_valendo(monkeypatch: pytest.MonkeyPatch, command_id) -> None:
    published = _env(monkeypatch, _db())
    status, body, _ = _call(_on(60, command_id=command_id))
    assert status == 200, body
    assert published[-1]["payload"]["command_id"] == command_id


def test_versao_do_log_igual_a_do_cabecalho() -> None:
    fonte = lambda_path("AgroSmart_V5_SendCommand", "AgroSmart_V5_SendCommand.py").read_text(encoding="utf-8")
    cabecalho = re.search(r"^VERSAO: (v\d+\.\d+\.\d+)", fonte, re.M)
    no_log = re.search(r'"fw_backend": "(v\d+\.\d+\.\d+)"', fonte)
    assert cabecalho and no_log
    assert cabecalho.group(1) == no_log.group(1) == "v5.48.0"
