"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_sendcommand_rede_v5_48_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA DE CRIACAO: 2026-12-28T05:00:00Z (UTC)
VERSAO: v5.48.0 (SendCommand) — rede de proteção (TA-95, achado CMD-TEST-GAP-01)
PROPÓSITO: Testes offline (pytest, sem rede) que NÃO mudam o comportamento: fixam o que a função de
comandos 5.48.0 faz hoje nos trechos que não tinham teste nenhum. A medição de 28/12 mostrou a função
com 69 % das linhas cobertas, e entre as descobertas estavam verificações de segurança inteiras:
  1. o convidado (Usuário Teste) mandando um comando com sessão VÁLIDA: passe vencido, sessão trocada,
     passe de outra estação, limites de duração, intervalo e cota, e o desconto da cota;
  2. usuário comum que não é o titular da estação (controle de acesso por objeto, "BOLA/IDOR": trocar
     o `device_id` do pedido não pode dar acesso à estação de outra pessoa);
  3. o mesmo `command_id` usado por outro autor ou com parâmetros diferentes (idempotência: repetir um
     pedido não pode abrir a válvula duas vezes, nem deixar alguém "pegar carona" no pedido de outro);
  4. gerar e revogar o passe do convidado (só o titular; o código nunca fica gravado em claro);
  5. a validação de cada campo do `config` (calibração do solo, display e botão da caixa);
  6. o envio MQTT com uma única repetição e a devolução da reserva da atualização de firmware.
A verificação do App Check (`_verify_app_check_token`) ficou de fora de propósito: está na fila para ser
removida do servidor (item 2 da fila do backlog), então não faz sentido fixar o comportamento dela.
Rodar (da raiz do repositório): python -m pytest backend/tests/caracterizacao/test_sendcommand_rede_v5_48_0.py
=====================================================================================
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import time
from typing import Any, Dict, List, Optional

import pytest

from test_regras_sendcommand import _db, _env, _off, _on  # noqa: E402
from test_sendcommand_v5_32_0 import (  # noqa: E402
    DEV_ID,
    OWNER_UID,
    SAMPLE_SHA,
    _FakeColRef,
    _FakeSnap,
    _make_ota_db,
    _make_signed_s3_object,
    _setup_ota_env,
    sc,
)
from test_sendcommand_v5_48_0 import _erro_aws, _logs, _publica_falhando  # noqa: E402

SID = "dsid-11223344556677889900aabb"
UID_CONVIDADO = "demo-uid-1"
UID_ESTRANHO = "outro-uid-9"
ESTACAO = f"devices/{DEV_ID}"
PASSE = f"{ESTACAO}/private/demo_auth"
VITRINE = f"{ESTACAO}/demo_view/current"
UTC = datetime.timezone.utc


# ------------------------------------- preparação -------------------------------------
def _evento(corpo: Any, *, uid: Optional[str] = OWNER_UID, convidado: bool = False, sid: str = SID,
            estacao_do_passe: str = DEV_ID, cabecalhos: Optional[Dict[str, str]] = None,
            recurso: str = "/command") -> Dict[str, Any]:
    """Pedido como o API Gateway entrega, com o que o autorizador põe no contexto."""
    autorizador: Dict[str, Any] = {"is_demo": "true" if convidado else "false", "auth_mode": "firebase_jwt"}
    if uid is not None:
        autorizador["uid"] = uid
    if convidado:
        autorizador["demo_sid"] = sid
        autorizador["demo_device_id"] = estacao_do_passe
    return {
        "httpMethod": "POST",
        "resource": recurso,
        "headers": {"origin": "https://agrosmart-v5.web.app", **(cabecalhos or {})},
        "requestContext": {"authorizer": autorizador},
        "body": corpo if isinstance(corpo, str) else json.dumps(corpo),
    }


def _pede(corpo: Any, **kw: Any) -> tuple[int, Dict[str, Any], Dict[str, Any]]:
    resp = sc.lambda_handler(_evento(corpo, **kw), None)
    return resp["statusCode"], json.loads(resp["body"] or "{}"), resp.get("headers") or {}


def _db_com_passe(**passe: Any):
    """Estação com um passe de convidado já resgatado (sessão `SID`), válido por 1 h."""
    db = _db()
    base = {"expires_epoch": int(time.time()) + 3600, "session_id": SID, "pass_claimed": True,
            "demo_on_seconds_used": 0, "demo_last_on_epoch": 0, "token_hash": "a" * 64}
    base.update(passe)
    db.docs[PASSE] = base
    return db


def _comandos(db) -> Dict[str, Dict[str, Any]]:
    return {p.rsplit("/", 1)[1]: d for p, d in db.docs.items() if "/commands/" in p}


def _estado(db) -> Dict[str, Any]:
    return dict(db.docs[ESTACAO].get("state") or {})


def _nada_aconteceu(db, published: List[Dict[str, Any]]) -> None:
    assert published == [], "nada pode ir para a estação"
    assert _comandos(db) == {}, "nenhum comando gravado"
    assert _estado(db) == {"valve_open": False, "valve_pending": False}, "a válvula não foi reservada"


# ========================== 1. convidado com sessão válida ==========================
def test_convidado_com_sessao_valida_liga_e_a_cota_e_descontada(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db_com_passe(demo_on_seconds_used=120)
    published = _env(monkeypatch, db)
    antes = int(time.time())
    status, body, _ = _pede(_on(60, command_id="meu-id-1"), uid=UID_CONVIDADO, convidado=True)
    assert status == 200, body
    (msg,) = published
    cmd_id = body["command_id"]
    assert cmd_id.startswith("demo-") and cmd_id != "meu-id-1", "o id do convidado é derivado no servidor"
    assert msg["payload"]["command_id"] == cmd_id and msg["payload"]["duration"] == 60
    assert "user_id" not in msg["payload"], "o UID nunca vai para a estação"
    cmd = _comandos(db)[cmd_id]
    assert cmd["requested_by"]["kind"] == "demo" and cmd["requested_by"]["user_id"] == UID_CONVIDADO
    assert cmd["requested_by"]["demo_sid_hash"] and SID not in json.dumps(cmd, default=str), \
        "a sessão do convidado fica só como resumo (hash), nunca inteira"
    passe = db.docs[PASSE]
    assert passe["demo_on_seconds_used"] == 180 and passe["demo_last_on_epoch"] >= antes
    assert _estado(db)["current_command_id"] == cmd_id and _estado(db)["valve_pending"] is True
    assert db.docs[VITRINE]["state"]["current_command_id"] == cmd_id, "a vitrine do convidado acompanha"


def test_mesmo_pedido_do_convidado_repetido_nao_gasta_a_cota_de_novo(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db_com_passe()
    published = _env(monkeypatch, db)
    primeiro = _pede(_on(60, command_id="toque-1"), uid=UID_CONVIDADO, convidado=True)
    segundo = _pede(_on(60, command_id="toque-1"), uid=UID_CONVIDADO, convidado=True)
    assert primeiro[0] == 200 and segundo[0] in (200, 202)
    assert primeiro[1]["command_id"] == segundo[1]["command_id"], "mesma sessão + mesma chave = mesmo id"
    assert len(published) == 1, "idempotência: o segundo pedido não abre a válvula de novo"
    assert db.docs[PASSE]["demo_on_seconds_used"] == 60


def test_duas_sessoes_com_a_mesma_chave_geram_ids_diferentes() -> None:
    a = sc._derive_demo_command_id(SID, DEV_ID, "toque-1")
    b = sc._derive_demo_command_id("dsid-outra-sessao-000000000000", DEV_ID, "toque-1")
    c = sc._derive_demo_command_id(SID, "ESP32-Outra-Estacao", "toque-1")
    assert len({a, b, c}) == 3 and all(x.startswith("demo-") and sc.COMMAND_ID_RE.match(x) for x in (a, b, c))
    assert a == sc._derive_demo_command_id(SID, DEV_ID, "toque-1")


@pytest.mark.parametrize("nome,passe", [
    ("venceu há um segundo", {"expires_epoch": int(time.time()) - 1}),
    ("validade zerada (passe revogado)", {"expires_epoch": 0}),
    ("validade ausente", {"expires_epoch": None}),
    ("validade ilegível", {"expires_epoch": "amanhã"}),
])
def test_passe_vencido_recusa_ligar_e_tambem_desligar(monkeypatch: pytest.MonkeyPatch, nome: str,
                                                      passe: Dict[str, Any]) -> None:
    db = _db_com_passe(**passe)
    published = _env(monkeypatch, db)
    for corpo in (_on(60), _off()):
        status, body, _ = _pede(corpo, uid=UID_CONVIDADO, convidado=True)
        assert status == 403 and body["message"].startswith("Sessão Expirada"), nome
    _nada_aconteceu(db, published)


@pytest.mark.parametrize("nome,passe,sid", [
    ("sessão do pedido diferente da gravada", {}, "dsid-ffffffffffffffffffffffff"),
    ("passe gerado de novo (sessão gravada vazia)", {"session_id": ""}, SID),
    ("passe ainda não resgatado", {"pass_claimed": False}, SID),
    ("resgatado com texto no lugar de verdadeiro", {"pass_claimed": "true"}, SID),
])
def test_sessao_que_nao_confere_e_recusada(monkeypatch: pytest.MonkeyPatch, nome: str, passe: Dict[str, Any],
                                           sid: str) -> None:
    db = _db_com_passe(**passe)
    published = _env(monkeypatch, db)
    for corpo in (_on(60), _off()):
        status, body, _ = _pede(corpo, uid=UID_CONVIDADO, convidado=True, sid=sid)
        assert status == 403 and body["message"].startswith("Sessão Inválida"), nome
    _nada_aconteceu(db, published)


def test_passe_de_outra_estacao_nao_vale_nesta(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db_com_passe()
    published = _env(monkeypatch, db)
    for dono_do_passe in ("ESP32-Outra-Estacao", ""):
        status, body, _ = _pede(_on(60), uid=UID_CONVIDADO, convidado=True, estacao_do_passe=dono_do_passe)
        assert status == 403 and body["message"].startswith("Sessão Inválida")
    _nada_aconteceu(db, published)


def test_convidado_sem_identificador_de_sessao_e_recusado_antes_de_tudo(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db_com_passe()
    published = _env(monkeypatch, db)
    status, _, _ = _pede(_on(60), uid=UID_CONVIDADO, convidado=True, sid="")
    assert status == 403
    _nada_aconteceu(db, published)


def test_convidado_nao_vira_titular_mesmo_com_o_uid_do_titular(monkeypatch: pytest.MonkeyPatch) -> None:
    """A marca de convidado manda: com ela, o UID igual ao do dono não libera `config`."""
    db = _db_com_passe()
    published = _env(monkeypatch, db)
    status, body, _ = _pede({"device_id": DEV_ID, "action": "config", "telemetry_interval_ms": 60000},
                            uid=OWNER_UID, convidado=True)
    assert status == 403 and "Apenas acionamento e parada" in body["message"]
    _nada_aconteceu(db, published)


# ---- limites do convidado dentro da transação ----
def test_convidado_duracao_acima_do_limite(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db_com_passe()
    published = _env(monkeypatch, db)
    logs = _logs(monkeypatch)
    status, body, _ = _pede(_on(sc.DEMO_MAX_ON_DURATION_SEC + 1), uid=UID_CONVIDADO, convidado=True)
    assert status == 403 and body["reason"] == "demo_duration_limit"
    _nada_aconteceu(db, published)
    assert db.docs[PASSE]["demo_on_seconds_used"] == 0
    (aviso,) = [linha for linha in logs if linha["event"] == "demo_limit_rejected"]
    assert aviso["level"] == "WARN" and SID not in json.dumps(aviso, default=str), "só o começo da sessão no log"
    # no limite exato passa
    assert _pede(_on(sc.DEMO_MAX_ON_DURATION_SEC), uid=UID_CONVIDADO, convidado=True)[0] == 200


def test_convidado_intervalo_entre_regas(monkeypatch: pytest.MonkeyPatch) -> None:
    agora = int(time.time())
    db = _db_com_passe(demo_last_on_epoch=agora - 10, demo_on_seconds_used=60)
    published = _env(monkeypatch, db)
    status, body, headers = _pede(_on(30), uid=UID_CONVIDADO, convidado=True)
    assert status == 429 and body["reason"] == "demo_cooldown"
    assert 1 <= body["retry_after_sec"] <= sc.DEMO_ON_COOLDOWN_SEC and headers["Retry-After"] == str(body["retry_after_sec"])
    _nada_aconteceu(db, published)
    assert db.docs[PASSE]["demo_on_seconds_used"] == 60 and db.docs[PASSE]["demo_last_on_epoch"] == agora - 10


def test_convidado_cota_da_sessao(monkeypatch: pytest.MonkeyPatch) -> None:
    usado = sc.DEMO_MAX_ON_SECONDS_PER_SESSION - 30
    db = _db_com_passe(demo_on_seconds_used=usado)
    published = _env(monkeypatch, db)
    status, body, _ = _pede(_on(31), uid=UID_CONVIDADO, convidado=True)
    assert status == 403 and body["reason"] == "demo_quota_exhausted"
    _nada_aconteceu(db, published)
    # o que cabe exatamente na cota passa, e a cota fica cheia
    assert _pede(_on(30), uid=UID_CONVIDADO, convidado=True)[0] == 200
    assert db.docs[PASSE]["demo_on_seconds_used"] == sc.DEMO_MAX_ON_SECONDS_PER_SESSION


def test_convidado_sempre_pode_desligar_mesmo_sem_cota_e_no_intervalo(monkeypatch: pytest.MonkeyPatch) -> None:
    agora = int(time.time())
    db = _db_com_passe(demo_on_seconds_used=sc.DEMO_MAX_ON_SECONDS_PER_SESSION, demo_last_on_epoch=agora - 1)
    published = _env(monkeypatch, db)
    status, body, _ = _pede(_off(), uid=UID_CONVIDADO, convidado=True)
    assert status == 200, body
    assert published[0]["payload"]["action"] == "off"
    assert db.docs[PASSE]["demo_on_seconds_used"] == sc.DEMO_MAX_ON_SECONDS_PER_SESSION, "desligar não gasta cota"
    assert db.docs[PASSE]["demo_last_on_epoch"] == agora - 1


# ========================== 2. quem não é o titular ==========================
@pytest.mark.parametrize("corpo", [
    _on(60), _off(), {"device_id": DEV_ID, "action": "config", "telemetry_interval_ms": 60000},
])
def test_usuario_que_nao_e_o_titular_nao_comanda_a_estacao(monkeypatch: pytest.MonkeyPatch, corpo) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    status, body, _ = _pede(dict(corpo), uid=UID_ESTRANHO)
    assert status == 403 and body["message"] == "Forbidden"
    _nada_aconteceu(db, published)


def test_estacao_que_nao_existe_responde_igual_a_estacao_de_outra_pessoa(monkeypatch: pytest.MonkeyPatch) -> None:
    """Quem tenta adivinhar `device_id` não descobre quais existem: a resposta é a mesma."""
    db = _db()
    published = _env(monkeypatch, db)
    de_outro = _pede(_on(60), uid=UID_ESTRANHO)
    inexistente = _pede({"device_id": "ESP32-Nao-Existe", "action": "on", "duration": 60}, uid=UID_ESTRANHO)
    assert de_outro[0] == inexistente[0] == 403 and de_outro[1] == inexistente[1]
    assert published == [] and "devices/ESP32-Nao-Existe" not in db.docs


def test_pedido_sem_usuario_e_401(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    for uid in (None, "", "user", "demo-pass-claim"):
        status, body, _ = _pede(_on(60), uid=uid)
        assert status == 401 and body["message"] == "Unauthorized", uid
    _nada_aconteceu(db, published)


def test_dono_gravado_no_campo_antigo_tambem_vale(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    dev = db.docs[ESTACAO]
    dev["ownerUid"] = dev.pop("owner_uid")
    published = _env(monkeypatch, db)
    assert _pede(_on(60))[0] == 200 and len(published) == 1
    assert _pede(_off(), uid=UID_ESTRANHO)[0] == 403


# ========================== 3. o mesmo command_id de novo ==========================
def _comando_existente(db, cmd_id: str, **campos: Any) -> None:
    base = {"device_id": DEV_ID, "command_id": cmd_id, "requested_action": "on", "requested_duration": 60,
            "action": "on", "duration": 60, "status": "pending", "last_status": "pending",
            "created_epoch": int(time.time()) - 2, "on_expires_epoch": int(time.time()) + 40,
            "requested_by": {"user_id": OWNER_UID, "kind": "owner"}}
    base.update(campos)
    db.docs[f"{ESTACAO}/commands/{cmd_id}"] = base


@pytest.mark.parametrize("nome,autor", [
    ("outro usuário", {"user_id": UID_ESTRANHO, "kind": "owner"}),
    ("comando antigo sem autor", None),
    ("autor sem UID", {"kind": "owner"}),
    ("comando de convidado com o mesmo UID", {"user_id": OWNER_UID, "kind": "demo", "demo_sid_hash": "abc"}),
])
def test_id_de_comando_de_outro_autor_e_conflito(monkeypatch: pytest.MonkeyPatch, nome: str, autor: Any) -> None:
    db = _db()
    _comando_existente(db, "cmd-ja-usado", requested_by=autor)
    antes = json.dumps(db.docs, sort_keys=True, default=str)
    published = _env(monkeypatch, db)
    logs = _logs(monkeypatch)
    status, body, _ = _pede(_on(60, command_id="cmd-ja-usado"))
    assert status == 409 and body["message"] == "Conflict: command_id já utilizado.", nome
    assert "existing_command" not in body, "não conta nada sobre o comando do outro"
    assert published == [] and json.dumps(db.docs, sort_keys=True, default=str) == antes
    assert [linha["event"] for linha in logs].count("command_id_foreign_author_conflict") == 1


def test_convidado_nao_reaproveita_comando_de_outra_sessao(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db_com_passe()
    published = _env(monkeypatch, db)
    cmd_id = sc._derive_demo_command_id(SID, DEV_ID, "toque-1")
    for autor in ({"user_id": UID_CONVIDADO, "kind": "demo", "demo_sid_hash": "0" * 16},
                  {"user_id": UID_CONVIDADO, "kind": "demo"},
                  {"user_id": UID_CONVIDADO, "kind": "owner", "demo_sid_hash": sc._hash_demo_sid(SID)}):
        _comando_existente(db, cmd_id, requested_by=autor)
        status, _, _ = _pede(_on(60, command_id="toque-1"), uid=UID_CONVIDADO, convidado=True)
        assert status == 409, autor
    assert published == [] and db.docs[PASSE]["demo_on_seconds_used"] == 0


@pytest.mark.parametrize("corpo,existente", [
    (_on(90, command_id="cmd-x"), "on:60"),
    (_off(command_id="cmd-x"), "on:60"),
])
def test_mesmo_id_com_acao_ou_duracao_diferente_e_conflito(monkeypatch: pytest.MonkeyPatch, corpo,
                                                          existente: str) -> None:
    db = _db()
    _comando_existente(db, "cmd-x")
    published = _env(monkeypatch, db)
    status, body, _ = _pede(dict(corpo))
    assert status == 409 and body["existing_command"] == existente
    assert published == []


def test_mesmo_id_de_config_com_valores_diferentes_e_conflito(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    cfg = {"device_id": DEV_ID, "action": "config", "command_id": "cfg-x"}
    assert _pede(dict(cfg, telemetry_interval_ms=60000))[0] == 200
    igual = _pede(dict(cfg, telemetry_interval_ms=60000))
    diferente = _pede(dict(cfg, telemetry_interval_ms=30000))
    outro_campo = _pede(dict(cfg, btn_irrig_min=5))
    assert igual[0] in (200, 202) and diferente[0] == 409 and outro_campo[0] == 409
    assert diferente[1]["existing_command"].startswith("config:")
    assert len(published) == 1


def test_ligar_que_um_desligar_ja_cancelou_nao_e_reenviado(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    _comando_existente(db, "cmd-cancelado", status="publish_failed", last_status="publish_failed",
                       reservation_released_by_off_id="off-1")
    published = _env(monkeypatch, db)
    status, body, _ = _pede(_on(60, command_id="cmd-cancelado"))
    assert status in (200, 202) and published == [], body
    assert _estado(db)["valve_pending"] is False


def test_reenvio_de_ligar_com_a_valvula_ja_aberta_por_ele_nao_publica(monkeypatch: pytest.MonkeyPatch) -> None:
    agora = datetime.datetime.now(UTC)
    db = _db(state={"valve_open": True, "valve_pending": False, "current_command_id": "cmd-aberto",
                    "valve_origin": "manual", "valve_ends_at": agora + datetime.timedelta(seconds=50)})
    _comando_existente(db, "cmd-aberto", status="publish_failed", last_status="publish_failed")
    published = _env(monkeypatch, db)
    status, _, _ = _pede(_on(60, command_id="cmd-aberto"))
    assert status in (200, 202) and published == []
    assert _estado(db)["valve_open"] is True, "o estado da rega em curso não é tocado"


def test_chave_de_idempotencia_no_cabecalho_gera_o_mesmo_id(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    a = _pede(_on(60), cabecalhos={"Idempotency-Key": "toque-abc"})
    b = _pede(_on(60), cabecalhos={"X-Idempotency-Key": "toque-abc"})
    assert a[0] == 200 and b[0] in (200, 202) and a[1]["command_id"] == b[1]["command_id"]
    assert len(published) == 1, "o segundo pedido com a mesma chave não abre a válvula de novo"
    assert sc.COMMAND_ID_RE.match(a[1]["command_id"]) and "toque-abc" not in a[1]["command_id"]


def test_id_do_corpo_tem_prioridade_sobre_a_chave_do_cabecalho(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db())
    status, body, _ = _pede(_on(60, command_id="cmd-do-corpo"), cabecalhos={"Idempotency-Key": "toque-abc"})
    assert status == 200 and body["command_id"] == "cmd-do-corpo" and len(published) == 1


def test_sem_id_e_sem_chave_o_servidor_inventa_um(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db())
    status, body, _ = _pede(_off())
    assert status == 200 and body["command_id"].startswith("cmd-") and len(body["command_id"]) == 28
    assert published[0]["payload"]["command_id"] == body["command_id"]


# ========================== 4. validação do pedido ==========================
@pytest.mark.parametrize("nome,corpo,trecho", [
    ("sem estação", {"action": "on", "duration": 60}, "device_id é obrigatório"),
    ("estação vazia", {"device_id": "  ", "action": "on", "duration": 60}, "device_id é obrigatório"),
    ("estação que não é texto", {"device_id": 123, "action": "on", "duration": 60}, "device_id é obrigatório"),
    ("estação com barra", {"device_id": "a/b", "action": "on", "duration": 60}, "device_id inválido"),
    ("estação com espaço no meio", {"device_id": "ESP32 x", "action": "on", "duration": 60}, "device_id inválido"),
    ("sem ação", {"device_id": DEV_ID}, "action é obrigatório"),
    ("duração negativa", {"device_id": DEV_ID, "action": "on", "duration": -1}, "não pode ser negativo"),
    ("duração acima do teto", {"device_id": DEV_ID, "action": "on", "duration": 901}, "acima do máximo"),
    ("ligar sem duração", {"device_id": DEV_ID, "action": "on"}, "pelo menos 1 segundo"),
    ("duração verdadeiro/falso", {"device_id": DEV_ID, "action": "on", "duration": True}, "bool"),
    ("duração com fração", {"device_id": DEV_ID, "action": "on", "duration": 1.5}, "decimal"),
    ("duração em texto com fração", {"device_id": DEV_ID, "action": "on", "duration": "1.5"}, "inteiro"),
    ("duração em texto qualquer", {"device_id": DEV_ID, "action": "on", "duration": "um minuto"}, "inteiro"),
    ("duração em lista", {"device_id": DEV_ID, "action": "on", "duration": [60]}, "inteiro"),
])
def test_pedido_invalido_e_400_e_nada_acontece(monkeypatch: pytest.MonkeyPatch, nome: str, corpo: Dict[str, Any],
                                               trecho: str) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    status, body, _ = _pede(corpo)
    assert status == 400 and trecho in body["message"], (nome, body)
    _nada_aconteceu(db, published)


@pytest.mark.parametrize("duracao,esperado", [(60, 60), ("60", 60), (" 45 ", 45), (60.0, 60), ("9e1", 90), (900, 900)])
def test_duracao_aceita_inteiro_tambem_em_texto(monkeypatch: pytest.MonkeyPatch, duracao: Any, esperado: int) -> None:
    published = _env(monkeypatch, _db())
    status, body, _ = _pede(_on(duracao))
    assert status == 200, body
    assert published[0]["payload"]["duration"] == esperado


def test_desligar_ignora_a_duracao_do_pedido(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db())
    assert _pede(_off(duration=300))[0] == 200
    assert published[0]["payload"]["duration"] == 0


def test_chave_de_idempotencia_grande_demais_e_400(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    status, body, _ = _pede(_on(60), cabecalhos={"Idempotency-Key": "k" * (sc.MAX_IDEMPOTENCY_KEY_LEN + 1)})
    assert status == 400 and "Idempotency-Key" in body["message"]
    _nada_aconteceu(db, published)
    assert _pede(_on(60), cabecalhos={"Idempotency-Key": "k" * sc.MAX_IDEMPOTENCY_KEY_LEN})[0] == 200


@pytest.mark.parametrize("nome,bruto,trecho", [
    ("lista no lugar de objeto", "[1, 2]", "objeto"),
    ("texto no lugar de objeto", '"on"', "objeto"),
    ("JSON quebrado", '{"device_id": ', "JSON válido"),
    ("corpo vazio", "   ", "vazio"),
])
def test_corpo_que_nao_e_um_objeto_json_e_400(monkeypatch: pytest.MonkeyPatch, nome: str, bruto: str,
                                              trecho: str) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    status, body, _ = _pede(bruto)
    assert status == 400 and trecho in body["message"], (nome, body)
    _nada_aconteceu(db, published)


def test_corpo_grande_demais_e_400_sem_ler_o_conteudo(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    grande = json.dumps({"device_id": DEV_ID, "action": "on", "duration": 60, "lixo": "x" * sc.MAX_BODY_BYTES})
    status, body, _ = _pede(grande)
    assert status == 400 and "limite máximo" in body["message"]
    _nada_aconteceu(db, published)


def test_corpo_em_base64_e_lido_e_o_invalido_e_400(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    ev = _evento(base64.b64encode(json.dumps(_on(30)).encode()).decode())
    ev["isBase64Encoded"] = True
    resp = sc.lambda_handler(ev, None)
    assert resp["statusCode"] == 200 and published[0]["payload"]["duration"] == 30
    grande = _evento(base64.b64encode(b"x" * (sc.MAX_BODY_BYTES + 1)).decode())
    grande["isBase64Encoded"] = True
    assert sc.lambda_handler(grande, None)["statusCode"] == 400
    assert len(published) == 1


# ---- config ----
CFG = {"device_id": DEV_ID, "action": "config"}


@pytest.mark.parametrize("nome,campos,trecho", [
    ("nenhum parâmetro", {}, "ao menos um parâmetro"),
    ("parâmetros nulos", {"telemetry_interval_ms": None, "soil_raw_dry": None}, "ao menos um parâmetro"),
    ("intervalo curto demais", {"telemetry_interval_ms": 9999}, "telemetry_interval_ms"),
    ("intervalo longo demais", {"telemetry_interval_ms": 3600001}, "telemetry_interval_ms"),
    ("intervalo verdadeiro/falso", {"telemetry_interval_ms": True}, "bool"),
    ("só o seco", {"soil_raw_dry": 3000}, "Informe ambos"),
    ("só o molhado", {"soil_raw_wet": 1200}, "Informe ambos"),
    ("seco abaixo da faixa", {"soil_raw_dry": 99, "soil_raw_wet": 100}, "Limites ADC"),
    ("seco acima da faixa", {"soil_raw_dry": 4081, "soil_raw_wet": 1200}, "Limites ADC"),
    ("molhado abaixo da faixa", {"soil_raw_dry": 3000, "soil_raw_wet": 99}, "Limites ADC"),
    ("molhado acima da faixa", {"soil_raw_dry": 4080, "soil_raw_wet": 4081}, "Limites ADC"),
    ("diferença pequena", {"soil_raw_dry": 1299, "soil_raw_wet": 1200}, "pelo menos 100 unidades"),
    ("seco menor que o molhado", {"soil_raw_dry": 1200, "soil_raw_wet": 3000}, "pelo menos 100 unidades"),
    ("modo do display desconhecido", {"display_mode": "piscar"}, "display_mode inválido"),
    ("modo do display que não é texto", {"display_mode": 1}, "display_mode inválido"),
    ("ligar o display sem minutos", {"display_mode": "on"}, "Informe display_minutes"),
    ("minutos verdadeiro/falso", {"display_mode": "on", "display_minutes": True}, "Informe display_minutes"),
    ("minutos zero", {"display_mode": "on", "display_minutes": 0}, "entre 1 e 120"),
    ("minutos demais", {"display_mode": "on", "display_minutes": 121}, "entre 1 e 120"),
    ("minutos com o display desligando", {"display_mode": "off", "display_minutes": 5}, "só vale com"),
    ("minutos sem modo", {"display_minutes": 5}, "exige display_mode"),
    ("botão verdadeiro/falso", {"btn_irrig_min": True}, "número de 1 a 15"),
    ("botão zero", {"btn_irrig_min": 0}, "entre 1 e 15"),
    ("botão acima do teto", {"btn_irrig_min": 16}, "entre 1 e 15"),
    ("display junto com intervalo", {"display_mode": "off", "telemetry_interval_ms": 60000}, "comandos separados"),
    ("botão junto com calibração", {"btn_irrig_min": 5, "soil_raw_dry": 3000, "soil_raw_wet": 1200}, "comandos separados"),
])
def test_config_invalido_e_400_e_nada_vai_para_a_estacao(monkeypatch: pytest.MonkeyPatch, nome: str,
                                                         campos: Dict[str, Any], trecho: str) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    status, body, _ = _pede({**CFG, **campos})
    assert status == 400 and trecho in body["message"], (nome, body)
    _nada_aconteceu(db, published)


@pytest.mark.parametrize("nome,campos,no_pedido", [
    ("intervalo mínimo", {"telemetry_interval_ms": 10000}, {"telemetry_interval_ms": 10000}),
    ("intervalo máximo em texto", {"telemetry_interval_ms": "3600000"}, {"telemetry_interval_ms": 3600000}),
    ("calibração na borda", {"soil_raw_dry": 4080, "soil_raw_wet": 100}, {"soil_raw_dry": 4080, "soil_raw_wet": 100}),
    ("calibração com a diferença mínima", {"soil_raw_dry": 1300, "soil_raw_wet": 1200},
     {"soil_raw_dry": 1300, "soil_raw_wet": 1200}),
    ("intervalo e calibração juntos", {"telemetry_interval_ms": 60000, "soil_raw_dry": 3000, "soil_raw_wet": 1200},
     {"telemetry_interval_ms": 60000, "soil_raw_dry": 3000, "soil_raw_wet": 1200}),
    ("display ligado por 1 min", {"display_mode": "on", "display_minutes": 1}, {"display_mode": "on", "display_minutes": 1}),
    ("display ligado por 120 min", {"display_mode": " ON ", "display_minutes": 120},
     {"display_mode": "on", "display_minutes": 120}),
    ("display desligado", {"display_mode": "off"}, {"display_mode": "off"}),
    ("display ligado por padrão", {"display_mode": "default_on"}, {"display_mode": "default_on"}),
    ("display desligado por padrão", {"display_mode": "default_off"}, {"display_mode": "default_off"}),
    ("botão de 1 min", {"btn_irrig_min": 1}, {"btn_irrig_min": 1}),
    ("botão de 15 min", {"btn_irrig_min": 15}, {"btn_irrig_min": 15}),
    ("display e botão juntos", {"display_mode": "off", "btn_irrig_min": 10}, {"display_mode": "off", "btn_irrig_min": 10}),
])
def test_config_valido_vai_para_a_estacao_so_com_os_campos_pedidos(monkeypatch: pytest.MonkeyPatch, nome: str,
                                                                  campos: Dict[str, Any],
                                                                  no_pedido: Dict[str, Any]) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    status, body, _ = _pede({**CFG, **campos, "duration": 600})
    assert status == 200, (nome, body)
    (msg,) = published
    carga = msg["payload"]
    assert carga["action"] == "config" and carga["duration"] == 0, "config nunca leva duração"
    extras = {k: v for k, v in carga.items()
              if k not in ("device_id", "action", "duration", "origin", "command_id", "issued_at", "expires_at")}
    assert extras == no_pedido, nome
    assert _estado(db) == {"valve_open": False, "valve_pending": False}, "config não reserva a válvula"
    (cmd,) = _comandos(db).values()
    assert {k: v for k, v in (cmd.get("config") or {}).items() if v is not None} == no_pedido


# ========================== 5. passe do convidado: gerar e revogar ==========================
class _Consulta:
    """`where(...).where(...).limit(n).stream()` do Firestore, o bastante para a pausa das agendas."""

    def __init__(self, col: _FakeColRef) -> None:
        self.col, self.filtros, self.teto = col, [], None

    def where(self, campo: str, op: str, valor: Any) -> "_Consulta":
        assert op == "=="
        self.filtros.append((campo, valor))
        return self

    def limit(self, n: int) -> "_Consulta":
        self.teto = n
        return self

    def stream(self) -> List[_FakeSnap]:
        achados = [s for s in self.col.stream()
                   if all((s.to_dict() or {}).get(c) == v for c, v in self.filtros)]
        return achados[: self.teto]


@pytest.fixture()
def com_consulta(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_FakeColRef, "where", lambda self, c, op, v: _Consulta(self).where(c, op, v), raising=False)


def _agendas(db) -> Dict[str, Dict[str, Any]]:
    return {p.rsplit("/", 1)[1]: d for p, d in db.docs.items() if "/schedules/" in p}


def _db_com_agendas():
    db = _db()
    db.docs[f"{ESTACAO}/schedules/do-dono"] = {"enabled": True, "time": "06:00"}
    db.docs[f"{ESTACAO}/schedules/convidado-ativa"] = {"enabled": True, "created_by_demo": True}
    db.docs[f"{ESTACAO}/schedules/convidado-pausada"] = {"enabled": False, "created_by_demo": True}
    return db


def test_titular_gera_o_passe_e_o_codigo_nunca_fica_gravado(monkeypatch: pytest.MonkeyPatch, com_consulta: None,
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    db = _db_com_agendas()
    db.docs[PASSE] = {"token_hash": "b" * 64, "session_id": SID, "pass_claimed": True, "failed_attempts": 4,
                      "locked_until_epoch": 9_999_999_999, "demo_on_seconds_used": 1700, "demo_last_on_epoch": 5,
                      "expires_epoch": 1}
    published = _env(monkeypatch, db)
    antes = int(time.time())
    capsys.readouterr()
    status, body, headers = _pede({"device_id": DEV_ID, "action": "generate_demo_pass", "duration_minutes": 30})
    saida = capsys.readouterr().out
    assert status == 200 and body["ok"] is True, body
    codigo = body["plain_code"]
    assert sc.DEMO_INVITE_PASS_RE.match(codigo) and body["token_hint"] == f"AGRO-****-{codigo[-4:]}"
    assert antes + 1800 <= body["expires_epoch"] <= int(time.time()) + 1800
    assert headers["Cache-Control"] == "no-store", "a resposta com o código não pode ficar em cache"
    passe = db.docs[PASSE]
    assert passe["token_hash"] == hashlib.sha256(codigo.encode()).hexdigest()
    assert codigo not in json.dumps(db.docs, default=str), "o código em claro não fica em documento nenhum"
    assert codigo not in saida, "nem no log"
    # o passe novo zera tudo do anterior: sessão, tentativas, bloqueio e cota
    assert (passe["session_id"], passe["pass_claimed"], passe["failed_attempts"], passe["locked_until_epoch"],
            passe["demo_on_seconds_used"], passe["demo_last_on_epoch"]) == ("", False, 0, 0, 0, 0)
    assert passe["expires_epoch"] == body["expires_epoch"] and passe["created_by_uid"] == OWNER_UID
    resumo = db.docs[ESTACAO]["demo_summary"]
    assert resumo["active"] is True and resumo["token_hint"] == body["token_hint"] and resumo["pass_claimed"] is False
    assert resumo["token_hash_prefix"] == "", "nem um pedaço do hash vai para o documento que o site lê"
    vitrine = db.docs[VITRINE]
    assert vitrine["settings"]["demo_expires_epoch"] == body["expires_epoch"]
    assert vitrine["settings"]["demo_pass_claimed"] is False
    assert "owner_uid" not in vitrine and OWNER_UID not in json.dumps(vitrine, default=str)
    # agendas ativas de convidados anteriores são pausadas; as do dono ficam
    assert body["old_demo_schedules_paused"] == 1
    assert {k: v["enabled"] for k, v in _agendas(db).items()} == {
        "do-dono": True, "convidado-ativa": False, "convidado-pausada": False}
    assert published == [], "gerar passe não manda nada para a estação"


def test_sessao_antiga_do_convidado_para_de_valer_quando_o_titular_gera_outro_passe(
        monkeypatch: pytest.MonkeyPatch, com_consulta: None) -> None:
    db = _db_com_passe()
    published = _env(monkeypatch, db)
    assert _pede({"device_id": DEV_ID, "action": "generate_demo_pass"})[0] == 200
    status, body, _ = _pede(_on(60), uid=UID_CONVIDADO, convidado=True)
    assert status == 403 and body["message"].startswith("Sessão Inválida")
    assert published == []


@pytest.mark.parametrize("minutos,ok", [
    (None, True), (5, True), (240, True), ("60", True), (4, False), (241, False), (0, False), (-5, False),
    (True, False), (1.5, False), ("uma hora", False),
])
def test_validade_do_passe_de_5_a_240_minutos_e_60_por_padrao(monkeypatch: pytest.MonkeyPatch, com_consulta: None,
                                                             minutos: Any, ok: bool) -> None:
    db = _db()
    _env(monkeypatch, db)
    corpo: Dict[str, Any] = {"device_id": DEV_ID, "action": "generate_demo_pass"}
    if minutos is not None:
        corpo["duration_minutes"] = minutos
    antes = int(time.time())
    status, body, headers = _pede(corpo)
    assert headers["Cache-Control"] == "no-store"
    if not ok:
        assert status == 400 and "duration_minutes" in body["message"] and PASSE not in db.docs
        return
    esperado = 60 if minutos is None else int(minutos)
    assert status == 200 and antes + esperado * 60 <= body["expires_epoch"] <= int(time.time()) + esperado * 60


@pytest.mark.parametrize("acao", ["generate_demo_pass", "revoke_demo_pass"])
def test_so_o_titular_gera_ou_revoga_o_passe(monkeypatch: pytest.MonkeyPatch, com_consulta: None, acao: str) -> None:
    db = _db_com_passe()
    antes = json.dumps(db.docs, sort_keys=True, default=str)
    published = _env(monkeypatch, db)
    corpo = {"device_id": DEV_ID, "action": acao, "duration_minutes": 30}
    de_outro = _pede(dict(corpo), uid=UID_ESTRANHO)
    do_convidado = _pede(dict(corpo), uid=UID_CONVIDADO, convidado=True)
    convidado_com_uid_do_dono = _pede(dict(corpo), uid=OWNER_UID, convidado=True)
    sem_usuario = _pede(dict(corpo), uid=None)
    for status, body, _headers in (de_outro, do_convidado, convidado_com_uid_do_dono):
        assert status == 403 and body["message"] == "Forbidden" and "plain_code" not in body
    assert sem_usuario[0] in (401, 403) and "plain_code" not in sem_usuario[1]
    assert json.dumps(db.docs, sort_keys=True, default=str) == antes, "nada gravado"
    assert published == []


@pytest.mark.parametrize("acao", ["generate_demo_pass", "revoke_demo_pass"])
def test_passe_pedido_invalido_estacao_inexistente_e_banco_fora(monkeypatch: pytest.MonkeyPatch, com_consulta: None,
                                                                acao: str) -> None:
    db = _db()
    _env(monkeypatch, db)
    for ruim in ("", "a/b", "x" * 200, None):
        status, body, headers = _pede({"device_id": ruim, "action": acao})
        assert status == 400 and headers["Cache-Control"] == "no-store", ruim
    # Comportamento de hoje, anotado no CMD-TEST-GAP-01: aqui a estação que não existe responde 404 e a de
    # outra pessoa 403 (no comando comum as duas respondem 403 igual).
    status, body, _ = _pede({"device_id": "ESP32-Nao-Existe", "action": acao})
    assert status == 404 and "devices/ESP32-Nao-Existe" not in db.docs
    monkeypatch.setattr(sc, "_get_firestore", lambda: None)
    status, body, headers = _pede({"device_id": DEV_ID, "action": acao})
    assert status == 503 and "plain_code" not in body and headers["Cache-Control"] == "no-store"


def test_titular_revoga_o_passe_e_o_convidado_perde_o_acesso_na_hora(monkeypatch: pytest.MonkeyPatch,
                                                                     com_consulta: None) -> None:
    db = _db_com_passe(token_hint="AGRO-****-ABCD", failed_attempts=2, demo_on_seconds_used=300)
    db.docs[ESTACAO]["demo_summary"] = {"active": True, "token_hint": "AGRO-****-ABCD", "pass_claimed": True,
                                        "expires_epoch": int(time.time()) + 3600}
    db.docs[VITRINE]["settings"] = {"demo_expires_epoch": int(time.time()) + 3600, "demo_pass_claimed": True,
                                    "device_name": "Horta"}
    db.docs[f"{ESTACAO}/schedules/convidado-ativa"] = {"enabled": True, "created_by_demo": True}
    published = _env(monkeypatch, db)
    assert _pede(_on(60), uid=UID_CONVIDADO, convidado=True)[0] == 200  # antes da revogação, o convidado liga

    status, body, headers = _pede({"device_id": DEV_ID, "action": "revoke_demo_pass"})
    assert status == 200 and body["ok"] is True and body["old_demo_schedules_paused"] == 1
    assert headers["Cache-Control"] == "no-store"
    passe = db.docs[PASSE]
    assert (passe["token_hash"], passe["token_hint"], passe["expires_epoch"], passe["session_id"],
            passe["pass_claimed"], passe["failed_attempts"], passe["demo_on_seconds_used"]) == ("", "", 0, "", False, 0, 0)
    assert passe["revoked_by_uid"] == OWNER_UID
    resumo = db.docs[ESTACAO]["demo_summary"]
    assert resumo["active"] is False and resumo["expires_epoch"] == 0 and resumo["token_hint"] == ""
    assert db.docs[VITRINE]["settings"] == {"demo_expires_epoch": 0, "demo_pass_claimed": False, "device_name": "Horta"}
    assert _agendas(db)["convidado-ativa"]["enabled"] is False

    # depois da revogação: nem ligar nem desligar
    enviados = len(published)
    for corpo in (_on(30), _off()):
        status, body, _ = _pede(corpo, uid=UID_CONVIDADO, convidado=True)
        assert status == 403 and body["message"].startswith("Sessão Expirada")
    assert len(published) == enviados


def test_revogar_sem_vitrine_nao_cria_a_vitrine(monkeypatch: pytest.MonkeyPatch, com_consulta: None) -> None:
    db = _db_com_passe()
    db.docs.pop(VITRINE)
    _env(monkeypatch, db)
    assert _pede({"device_id": DEV_ID, "action": "revoke_demo_pass"})[0] == 200
    assert VITRINE not in db.docs and db.docs[PASSE]["expires_epoch"] == 0


def test_falha_ao_pausar_as_agendas_nao_impede_gerar_nem_revogar(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sem a fixture da consulta, o `where` não existe no banco falso: é a falha da pausa."""
    db = _db_com_agendas()
    _env(monkeypatch, db)
    logs = _logs(monkeypatch)
    gerar = _pede({"device_id": DEV_ID, "action": "generate_demo_pass"})
    revogar = _pede({"device_id": DEV_ID, "action": "revoke_demo_pass"})
    assert gerar[0] == revogar[0] == 200 and gerar[1]["old_demo_schedules_paused"] == 0
    avisos = [linha for linha in logs if linha["event"] == "demo_schedules_quarantine_warn"]
    assert len(avisos) == 2 and all(a["level"] == "WARN" for a in avisos)
    assert _agendas(db)["convidado-ativa"]["enabled"] is True


def test_pausa_das_agendas_do_convidado_para_em_50(monkeypatch: pytest.MonkeyPatch, com_consulta: None) -> None:
    db = _db()
    for i in range(60):
        db.docs[f"{ESTACAO}/schedules/c{i:02d}"] = {"enabled": True, "created_by_demo": True}
    _env(monkeypatch, db)
    status, body, _ = _pede({"device_id": DEV_ID, "action": "revoke_demo_pass"})
    assert status == 200 and body["old_demo_schedules_paused"] == 50
    assert sum(1 for a in _agendas(db).values() if a["enabled"]) == 10


def test_codigo_do_passe_usa_o_alfabeto_sem_letras_que_confundem() -> None:
    vistos = set()
    for _ in range(200):
        codigo, dica = sc._generate_high_entropy_demo_code()
        assert sc.DEMO_INVITE_PASS_RE.match(codigo) and dica == f"AGRO-****-{codigo[-4:]}"
        assert set(codigo[5:9] + codigo[10:]) <= set(sc.DEMO_CODE_ALPHABET)
        vistos.add(codigo)
    assert len(vistos) == 200, "200 códigos seguidos sem repetição"


# ========================== 6. envio à estação ==========================
class _IotFalso:
    def __init__(self, erros: List[Optional[Exception]]) -> None:
        self.erros, self.chamadas = list(erros), []

    def publish(self, **kw: Any) -> Dict[str, Any]:
        self.chamadas.append(kw)
        erro = self.erros.pop(0) if self.erros else None
        if erro is not None:
            raise erro
        return {}


def _com_iot(monkeypatch: pytest.MonkeyPatch, erros: List[Optional[Exception]]) -> tuple[_IotFalso, List[float]]:
    iot = _IotFalso(erros)
    esperas: List[float] = []
    monkeypatch.setattr(sc, "iot_data", iot)
    monkeypatch.setattr(sc.time, "sleep", lambda s: esperas.append(float(s)))
    return iot, esperas


def test_envio_usa_qos_1_e_nao_repete_quando_da_certo(monkeypatch: pytest.MonkeyPatch) -> None:
    iot, esperas = _com_iot(monkeypatch, [None])
    ms = sc._publish_to_iot_with_retry("agrosmart/v5/x/command", '{"a":1}')
    assert iot.chamadas == [{"topic": "agrosmart/v5/x/command", "qos": 1, "payload": '{"a":1}'}]
    assert esperas == [] and isinstance(ms, float) and ms >= 0


@pytest.mark.parametrize("codigo", ["ThrottlingException", "InternalFailureException", "ServiceUnavailableException"])
def test_envio_repete_uma_vez_quando_a_aws_esta_ocupada(monkeypatch: pytest.MonkeyPatch, codigo: str) -> None:
    iot, esperas = _com_iot(monkeypatch, [_erro_aws(codigo), None])
    sc._publish_to_iot_with_retry("t", "{}")
    assert len(iot.chamadas) == 2 and iot.chamadas[0] == iot.chamadas[1]
    assert len(esperas) == 1 and 0.4 <= esperas[0] <= 0.8


def test_envio_que_falha_duas_vezes_devolve_o_erro_sem_terceira_tentativa(monkeypatch: pytest.MonkeyPatch) -> None:
    iot, esperas = _com_iot(monkeypatch, [_erro_aws("ThrottlingException"), _erro_aws("ThrottlingException"), None])
    with pytest.raises(sc.ClientError):
        sc._publish_to_iot_with_retry("t", "{}")
    assert len(iot.chamadas) == 2 and len(esperas) == 1


@pytest.mark.parametrize("codigo", ["ForbiddenException", "InvalidRequestException", "UnauthorizedException"])
def test_envio_recusado_pela_aws_nao_e_repetido(monkeypatch: pytest.MonkeyPatch, codigo: str) -> None:
    iot, esperas = _com_iot(monkeypatch, [_erro_aws(codigo), None])
    with pytest.raises(sc.ClientError):
        sc._publish_to_iot_with_retry("t", "{}")
    assert len(iot.chamadas) == 1 and esperas == []


def test_erro_que_nao_e_da_aws_sobe_sem_repeticao(monkeypatch: pytest.MonkeyPatch) -> None:
    iot, esperas = _com_iot(monkeypatch, [TimeoutError("rede"), None])
    with pytest.raises(TimeoutError):
        sc._publish_to_iot_with_retry("t", "{}")
    assert len(iot.chamadas) == 1 and esperas == []


# ---- atualização de firmware: a reserva volta quando o envio é recusado ----
def _ota_pronta(monkeypatch: pytest.MonkeyPatch):
    db = _make_ota_db(current_fw="5.23.2", available_ota={"version": "5.24.0", "sha256": SAMPLE_SHA})
    published = _setup_ota_env(monkeypatch, db, {"firmware/v5.24.0/firmware.bin": _make_signed_s3_object(version="5.24.0")})
    monkeypatch.setattr(sc, "_check_command_rate_limits", lambda *a, **k: None)
    return db, published


CORPO_OTA = {"device_id": DEV_ID, "action": "ota", "version": "5.24.0", "sha256": SAMPLE_SHA,
             "command_id": "ota-1763800000000-123456"}


def test_ota_com_envio_recusado_devolve_a_reserva_da_atualizacao(monkeypatch: pytest.MonkeyPatch) -> None:
    db, published = _ota_pronta(monkeypatch)
    monkeypatch.setattr(sc, "_publish_to_iot_with_retry", _publica_falhando(_erro_aws("ForbiddenException")))
    status, body, _ = _pede(dict(CORPO_OTA))
    assert status in (500, 503), body
    ota = db.docs[ESTACAO]["ota_status"]
    assert ota["in_progress"] is False and ota["awaiting_reboot"] is False
    assert db.docs[VITRINE]["ota_status"]["in_progress"] is False, "a vitrine do convidado também é limpa"
    cmd = _comandos(db)[CORPO_OTA["command_id"]]
    assert cmd["status"] == "publish_failed"
    assert "X-Amz" not in json.dumps(db.docs, default=str), "o endereço assinado do firmware nunca é gravado"
    # e o titular pode tentar de novo logo em seguida
    monkeypatch.setattr(sc, "_publish_to_iot_with_retry",
                        lambda topic, mqtt_json_str: (published.append(json.loads(mqtt_json_str)) or 1.0))
    assert _pede(dict(CORPO_OTA))[0] == 200 and len(published) == 1
    assert db.docs[ESTACAO]["ota_status"]["in_progress"] is True


def test_devolucao_da_reserva_do_ota_nao_mexe_em_outra_atualizacao(monkeypatch: pytest.MonkeyPatch) -> None:
    db, _ = _ota_pronta(monkeypatch)
    for nome, ota_status in (
        ("pedido de outro comando", {"in_progress": True, "status": "pending", "last_command_id": "ota-outro"}),
        ("a estação já respondeu", {"in_progress": True, "status": "started", "last_command_id": "ota-meu"}),
    ):
        db.docs[ESTACAO]["ota_status"] = dict(ota_status)
        db.docs[f"{ESTACAO}/commands/ota-meu"] = {"status": "pending", "last_status": "pending", "action": "ota"}
        sc._firestore_mark_publish_failed_and_rollback_lock(DEV_ID, "ota-meu", "ota", "Publish:ForbiddenException",
                                                            publish_rejected=True)
        assert db.docs[f"{ESTACAO}/commands/ota-meu"]["status"] == "publish_failed", nome
        assert db.docs[ESTACAO]["ota_status"] == ota_status, nome


@pytest.mark.parametrize("situacao", ["received", "started", "done", "failed"])
def test_falha_de_envio_nao_apaga_a_resposta_que_a_estacao_ja_deu(monkeypatch: pytest.MonkeyPatch,
                                                                  situacao: str) -> None:
    """Se a confirmação da estação chegou antes de a falha ser registrada, vale a confirmação."""
    reserva = {"valve_open": False, "valve_pending": True, "current_command_id": "cmd-1",
               "reservation_expires_epoch": int(time.time()) + 300}
    db = _db(state=dict(reserva))
    comando = {"status": situacao, "last_status": situacao, "action": "on"}
    db.docs[f"{ESTACAO}/commands/cmd-1"] = dict(comando)
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    sc._firestore_mark_publish_failed_and_rollback_lock(DEV_ID, "cmd-1", "on", "x", publish_rejected=True)
    assert db.docs[f"{ESTACAO}/commands/cmd-1"] == comando and _estado(db) == reserva


def test_devolucao_da_reserva_sem_banco_ou_sem_estacao_nao_quebra(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    db.docs.pop(ESTACAO)
    db.docs[f"{ESTACAO}/commands/cmd-1"] = {"status": "pending", "last_status": "pending", "action": "on"}
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    sc._firestore_mark_publish_failed_and_rollback_lock(DEV_ID, "cmd-1", "on", "x", publish_rejected=True)
    assert ESTACAO not in db.docs, "não recria a estação"
    assert db.docs[f"{ESTACAO}/commands/cmd-1"]["status"] == "publish_failed"
    sc._firestore_mark_publish_failed_and_rollback_lock(DEV_ID, "cmd-sem-registro", "on", "x", publish_rejected=True)
    assert f"{ESTACAO}/commands/cmd-sem-registro" not in db.docs, "não cria comando que não existia"
    monkeypatch.setattr(sc, "_get_firestore", lambda: None)
    sc._firestore_mark_publish_failed_and_rollback_lock(DEV_ID, "cmd-1", "on", "x", publish_rejected=True)


def test_falha_na_devolucao_da_reserva_vira_aviso_e_nao_erro(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    monkeypatch.setattr(db, "transaction", lambda: (_ for _ in ()).throw(RuntimeError("firestore fora do ar")))
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    logs = _logs(monkeypatch)
    sc._firestore_mark_publish_failed_and_rollback_lock(DEV_ID, "cmd-1", "on", "x", publish_rejected=True)
    (aviso,) = [linha for linha in logs if linha["event"] == "firestore_rollback_tx_error"]
    assert aviso["level"] == "WARN"


# ========================== 7. peças pequenas sem teste ==========================
@pytest.mark.parametrize("valor,esperado", [
    (None, 7), ("", 7), ("   ", 7), (0, 0), (-3, -3), (12, 12), (12.0, 12), ("12", 12), (" 12 ", 12), ("12.0", 12),
    ("1e3", 1000), ("-4", -4),
])
def test_parse_int_aceita(valor: Any, esperado: int) -> None:
    assert sc.parse_int(valor, default=7) == esperado


@pytest.mark.parametrize("valor", [True, False, 1.5, float("nan"), float("inf"), "1.5", "nan", "inf", "abc", "0x10",
                                   [1], {"a": 1}, b"12"])
def test_parse_int_recusa(valor: Any) -> None:
    with pytest.raises(ValueError):
        sc.parse_int(valor, default=7)


@pytest.mark.parametrize("estado,ativa", [
    ("texto", False),
    ({}, False),
    ({"valve_pending": True, "current_command_id": "c", "reservation_expires_epoch": "x"}, False),
    ({"valve_pending": True, "current_command_id": "c", "reservation_expires_epoch": True}, False),
    ({"valve_pending": True, "current_command_id": "c", "reserved_epoch": True}, False),
    ({"valve_pending": True, "current_command_id": "c", "reserved_epoch": 0}, False),
    # reserva pendente sem dono (sem `current_command_id`) não trava, mesmo com prazo no futuro
    ({"valve_pending": True, "reservation_expires_epoch": 9_999_999_999}, False),
    ({"valve_open": True, "valve_ends_at": "2026-01-01T00:00:00Z"}, False),
    ({"valve_open": True}, False),
])
def test_trava_da_valvula_com_estado_incompleto_nao_trava(estado: Any, ativa: bool) -> None:
    assert sc._is_valve_lock_still_active(estado, datetime.datetime.now(UTC)) is ativa


def test_reserva_pendente_antiga_sem_prazo_usa_a_hora_da_reserva() -> None:
    agora = datetime.datetime.now(UTC)
    limite = sc.COMMAND_TTL_SECONDS + sc.MAX_DURATION_SECONDS + sc.STALE_LOCK_GRACE_SEC
    recente = {"valve_pending": True, "current_command_id": "c", "reserved_epoch": agora.timestamp() - 10}
    velha = {"valve_pending": True, "current_command_id": "c", "reserved_epoch": agora.timestamp() - limite - 5}
    assert sc._is_valve_lock_still_active(recente, agora) is True
    assert sc._is_valve_lock_still_active(velha, agora) is False


def test_fim_da_rega_sem_fuso_e_lido_como_utc() -> None:
    agora = datetime.datetime.now(UTC)
    sem_fuso = (agora + datetime.timedelta(seconds=60)).replace(tzinfo=None)
    assert sc._is_valve_lock_still_active({"valve_open": True, "valve_ends_at": sem_fuso}, agora) is True
    passado = (agora - datetime.timedelta(seconds=sc.STALE_LOCK_GRACE_SEC + 5)).replace(tzinfo=None)
    assert sc._is_valve_lock_still_active({"valve_open": True, "valve_ends_at": passado}, agora) is False


@pytest.mark.parametrize("evento,ip", [
    ("texto", "unknown"),
    ({}, "unknown"),
    ({"requestContext": "x"}, "unknown"),
    ({"requestContext": {"identity": {"sourceIp": " 127.0.0.1 "}}}, "127.0.0.1"),
    ({"requestContext": {"http": {"sourceIp": "127.0.0.1"}}}, "127.0.0.1"),
    ({"requestContext": {"identity": {"sourceIp": ""}, "http": {"sourceIp": "0.0.0.1"}}}, "0.0.0.1"),
    ({"requestContext": {"http": {"sourceIp": 5}}}, "unknown"),
    # o cabeçalho que o cliente controla não é usado como endereço
    ({"headers": {"X-Forwarded-For": "0.0.0.9"}, "requestContext": {}}, "unknown"),
])
def test_endereco_de_origem_vem_so_do_api_gateway(evento: Any, ip: str) -> None:
    assert sc._extract_source_ip(evento) == ip


def test_metodo_http_nos_dois_formatos_de_evento() -> None:
    assert sc._get_http_method({"httpMethod": "POST"}) == "POST"
    assert sc._get_http_method({"httpMethod": None}) == ""
    assert sc._get_http_method({"requestContext": {"http": {"method": "OPTIONS"}}}) == "OPTIONS"
    assert sc._get_http_method({"requestContext": "x"}) == "" and sc._get_http_method({}) == ""


def test_cabecalhos_viram_minusculos_e_evento_estranho_nao_quebra() -> None:
    assert sc._get_headers({"headers": {"Idempotency-Key": "a", "ORIGIN": "b"}}) == {"idempotency-key": "a", "origin": "b"}
    assert sc._get_headers({"headers": "x"}) == {} and sc._get_headers("x") == {} and sc._get_headers({}) == {}


@pytest.mark.parametrize("bruto,esperado", [
    (None, 5), ("x", 5), (-1, 5), (0, 0), (9, 9), ("9", 9), (9.9, 9), ([], 5),
])
def test_inteiro_nao_negativo_com_padrao(bruto: Any, esperado: int) -> None:
    assert sc._safe_nonneg_int(bruto, 5) == esperado


def test_contexto_do_usuario_e_detalhes_de_autenticacao_com_evento_estranho() -> None:
    padrao = {"user_id": "", "auth_mode": "firebase_jwt", "demo_sid": "", "demo_device_id": "", "is_demo": "false"}
    assert sc._extract_auth_details("x") == padrao  # type: ignore[arg-type]
    assert sc._extract_auth_details({"requestContext": {"authorizer": "x"}}) == padrao
    assert sc._extract_user_context({"requestContext": {"authorizer": {"uid": " abc "}}}) == {"user_id": "abc"}
    assert sc._extract_user_context({"requestContext": {"authorizer": {"uid": "user"}}}) == {}
    # qualquer valor diferente de "true" em `is_demo` é titular; só o autorizador escreve esse campo
    assert sc._extract_auth_details({"requestContext": {"authorizer": {"is_demo": "TRUE"}}})["is_demo"] == "true"
    assert sc._extract_auth_details({"requestContext": {"authorizer": {"is_demo": "1"}}})["is_demo"] == "false"


# ========================== 8. resgate do passe: os finais que não tinham teste ==========================
from test_demo_passe_v546 import (  # noqa: E402  (outra cópia carregada da mesma função, com banco de pontos)
    NOW as AGORA_PASSE,
    VALID as CODIGO,
    _claim,
    claim_env,  # noqa: F401  (fixture: relógio parado, espera capturada, limite por IP aberto)
    sc as sc_passe,
)
from test_sendcommand_v5_31_0 import _make_claim_db  # noqa: E402


def _logs_passe(monkeypatch: pytest.MonkeyPatch) -> List[Dict[str, Any]]:
    linhas: List[Dict[str, Any]] = []
    original = sc_passe._log
    monkeypatch.setattr(sc_passe, "_log", lambda level, event_name, **f: (
        linhas.append({"level": level, "event": event_name, **f}), original(level, event_name, **f))[1])
    return linhas


def _db_do_passe(monkeypatch: pytest.MonkeyPatch, **passe: Any):
    db = _make_claim_db(dev_id=DEV_ID, valid_code=CODIGO, now=AGORA_PASSE)
    db.docs[PASSE].update(passe)
    monkeypatch.setattr(sc_passe, "_get_firestore", lambda: db)
    return db


@pytest.mark.parametrize("nome,motivo,arruma", [
    ("estação não existe", "device_not_found", lambda docs: docs.pop(ESTACAO)),
    ("estação sem passe", "no_active_pass", lambda docs: docs.pop(PASSE)),
    ("passe revogado (sem hash)", "no_active_pass", lambda docs: docs[PASSE].update({"token_hash": ""})),
    ("passe sem validade", "no_active_pass", lambda docs: docs[PASSE].update({"expires_epoch": 0})),
    ("passe vencido neste segundo", "expired", lambda docs: docs[PASSE].update({"expires_epoch": AGORA_PASSE})),
    ("passe já usado", "already_claimed", lambda docs: docs[PASSE].update({"pass_claimed": True, "session_id": "dsid-x"})),
])
def test_resgate_recusado_tem_sempre_a_mesma_resposta_para_o_anonimo(
        monkeypatch: pytest.MonkeyPatch, claim_env: List[float], nome: str, motivo: str, arruma) -> None:  # noqa: F811  (fixture importada acima)
    db = _db_do_passe(monkeypatch)
    arruma(db.docs)
    antes = json.dumps(db.docs, sort_keys=True, default=str)
    logs = _logs_passe(monkeypatch)
    resp = _claim(CODIGO)  # o código CERTO: a recusa não pode contar por quê
    body = json.loads(resp["body"])
    assert resp["statusCode"] == 403 and body["message"] == sc_passe._GENERIC_CLAIM_DENIED_MSG, nome
    assert set(body) <= {"message", "error"} and resp["headers"]["Cache-Control"] == "no-store"
    assert claim_env == [sc_passe.CLAIM_REJECTION_DELAY_SEC], "mesmo atraso de qualquer recusa"
    assert json.dumps(db.docs, sort_keys=True, default=str) == antes, "nada gravado"
    (aviso,) = [linha for linha in logs if linha["event"] == "demo_pass_claim_rejected"]
    assert aviso["reason"] == motivo and CODIGO not in json.dumps(aviso, default=str)


@pytest.mark.parametrize("codigo", ["", "AGRO-123", "agro 7k9m x4p2", "AGRO-7K9M-X4P2-EXTRA", "<script>"])
def test_codigo_fora_do_formato_e_400_com_o_mesmo_atraso_e_sem_ir_ao_banco(
        monkeypatch: pytest.MonkeyPatch, claim_env: List[float], codigo: str) -> None:  # noqa: F811  (fixture importada acima)
    monkeypatch.setattr(sc_passe, "_get_firestore", lambda: pytest.fail("não pode ler o banco"))
    resp = _claim(codigo)
    assert resp["statusCode"] == 400 and resp["headers"]["Cache-Control"] == "no-store"
    assert claim_env == [sc_passe.CLAIM_REJECTION_DELAY_SEC]


def test_resgate_sem_banco_e_503(monkeypatch: pytest.MonkeyPatch, claim_env: List[float]) -> None:  # noqa: F811  (fixture importada acima)
    monkeypatch.setattr(sc_passe, "_get_firestore", lambda: None)
    resp = _claim(CODIGO)
    assert resp["statusCode"] == 503 and resp["headers"]["Cache-Control"] == "no-store"
    assert "custom_token" not in resp["body"]


def test_falha_ao_emitir_a_sessao_devolve_o_passe_para_nova_tentativa(
        monkeypatch: pytest.MonkeyPatch, claim_env: List[float]) -> None:  # noqa: F811  (fixture importada acima)
    db = _db_do_passe(monkeypatch)
    db.docs[VITRINE] = {"device_id": DEV_ID, "settings": {"demo_pass_claimed": False}}
    logs = _logs_passe(monkeypatch)

    def _falha(uid: str, developer_claims: Any = None) -> bytes:
        raise RuntimeError("iam signBlob indisponível: detalhe interno que não pode vazar")

    emitir_de_verdade = sc_passe.fb_auth.create_custom_token
    monkeypatch.setattr(sc_passe.fb_auth, "create_custom_token", _falha)
    resp = _claim(CODIGO)
    body = json.loads(resp["body"])
    assert resp["statusCode"] == 503 and "detalhe interno" not in resp["body"] and "custom_token" not in body
    assert resp["headers"]["Cache-Control"] == "no-store"
    passe = db.docs[PASSE]
    assert passe["pass_claimed"] is False, "o passe volta a valer: o convidado não perde o código por falha nossa"
    assert db.docs[ESTACAO]["demo_summary"]["pass_claimed"] is False
    assert db.docs[VITRINE]["settings"]["demo_pass_claimed"] is False
    eventos = [linha["event"] for linha in logs]
    assert "demo_custom_token_creation_failed" in eventos and "demo_pass_claim_rolled_back_after_token_error" in eventos
    (erro,) = [linha for linha in logs if linha["event"] == "demo_custom_token_creation_failed"]
    assert erro["error_type"] == "RuntimeError" and "detalhe interno" not in json.dumps(erro, default=str)

    # a segunda tentativa, com o serviço de volta, entra com o MESMO código
    monkeypatch.setattr(sc_passe.fb_auth, "create_custom_token", emitir_de_verdade)
    assert _claim(CODIGO)["statusCode"] == 200 and db.docs[PASSE]["pass_claimed"] is True


def _refs_do_passe(db):
    estacao = db.collection("devices").document(DEV_ID)
    return dict(db=db, device_ref=estacao, demo_auth_ref=estacao.collection("private").document("demo_auth"),
                demo_view_ref=estacao.collection("demo_view").document("current"))


def test_devolucao_do_passe_nao_desfaz_o_resgate_de_outra_sessao(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db_do_passe(monkeypatch, pass_claimed=True, session_id="dsid-de-outra-pessoa")
    antes = json.dumps(db.docs, sort_keys=True, default=str)
    sc_passe._rollback_demo_claim_on_token_error(expected_session_id="dsid-a-que-falhou", **_refs_do_passe(db))
    assert json.dumps(db.docs, sort_keys=True, default=str) == antes
    db.docs.pop(PASSE)
    sc_passe._rollback_demo_claim_on_token_error(expected_session_id="dsid-a-que-falhou", **_refs_do_passe(db))
    assert PASSE not in db.docs, "não recria o passe"


def test_falha_na_devolucao_do_passe_vira_erro_no_log_sem_quebrar(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db_do_passe(monkeypatch, pass_claimed=True, session_id="dsid-a-que-falhou")
    logs = _logs_passe(monkeypatch)
    monkeypatch.setattr(db, "transaction", lambda: (_ for _ in ()).throw(RuntimeError("firestore fora do ar")))
    sc_passe._rollback_demo_claim_on_token_error(expected_session_id="dsid-a-que-falhou", **_refs_do_passe(db))
    (erro,) = [linha for linha in logs if linha["event"] == "demo_pass_claim_rollback_failed"]
    assert erro["level"] == "ERROR" and db.docs[PASSE]["pass_claimed"] is True


# ========================== 9. atualização de firmware: recusas sem teste ==========================
def test_ota_de_quem_nao_e_o_titular_e_403_sem_consultar_o_cofre(monkeypatch: pytest.MonkeyPatch) -> None:
    db, published = _ota_pronta(monkeypatch)
    monkeypatch.setattr(sc.s3_client, "head_object", lambda **k: pytest.fail("não pode ir ao S3"))
    de_outro = _pede(dict(CORPO_OTA), uid=UID_ESTRANHO)
    inexistente = _pede(dict(CORPO_OTA, device_id="ESP32-Nao-Existe"), uid=UID_ESTRANHO)
    assert de_outro[0] == inexistente[0] == 403 and de_outro[1] == inexistente[1]
    assert published == [] and db.docs[ESTACAO]["ota_status"]["in_progress"] is False


def test_ota_com_banco_falhando_na_conferencia_do_titular_e_503(monkeypatch: pytest.MonkeyPatch) -> None:
    db, published = _ota_pronta(monkeypatch)
    logs = _logs(monkeypatch)

    class _Quebrado:
        def collection(self, nome: str) -> Any:
            raise RuntimeError("firestore fora do ar: projeto interno")

    monkeypatch.setattr(sc, "_get_firestore", lambda: _Quebrado())
    status, body, _ = _pede(dict(CORPO_OTA))
    assert status == 503 and "projeto interno" not in json.dumps(body) and published == []
    (erro,) = [linha for linha in logs if linha["event"] == "ota_precheck_firestore_error"]
    assert erro["error_type"] == "RuntimeError" and "projeto interno" not in json.dumps(erro, default=str)
    monkeypatch.setattr(sc, "_get_firestore", lambda: None)
    assert _pede(dict(CORPO_OTA))[0] == 503


def test_ota_com_release_publicada_ilegivel_e_409(monkeypatch: pytest.MonkeyPatch) -> None:
    db, published = _ota_pronta(monkeypatch)
    db.docs[ESTACAO]["available_ota"] = {"version": "5.24", "sha256": SAMPLE_SHA}
    status, body, _ = _pede(dict(CORPO_OTA))
    assert status == 409 and "inválida" in body["message"] and published == []


@pytest.mark.parametrize("nome,corpo,trecho", [
    ("sem versão", {"version": None}, "obrigatório"),
    ("versão vazia", {"version": "  "}, "obrigatório"),
    ("sha256 curto", {"sha256": "abc"}, "sha256 inválido"),
    ("sha256 com letra fora do hexadecimal", {"sha256": "g" * 64}, "sha256 inválido"),
])
def test_ota_com_parametro_invalido_e_400(monkeypatch: pytest.MonkeyPatch, nome: str, corpo: Dict[str, Any],
                                          trecho: str) -> None:
    db, published = _ota_pronta(monkeypatch)
    status, body, _ = _pede({**CORPO_OTA, **corpo})
    assert status == 400 and trecho in body["message"], (nome, body)
    assert published == [] and db.docs[ESTACAO]["ota_status"]["in_progress"] is False


def test_ota_com_a_valvula_aberta_e_recusado_e_a_rega_continua(monkeypatch: pytest.MonkeyPatch) -> None:
    db, published = _ota_pronta(monkeypatch)
    agora = datetime.datetime.now(UTC)
    rega = {"valve_open": True, "valve_pending": False, "current_command_id": "cmd-rega", "valve_origin": "schedule",
            "valve_ends_at": agora + datetime.timedelta(seconds=300)}
    db.docs[ESTACAO]["state"] = dict(rega)
    status, body, _ = _pede(dict(CORPO_OTA))
    assert status == 409 and "irrigação ou reserva ativa" in body["message"], body
    assert published == [] and db.docs[ESTACAO]["state"] == rega
    assert db.docs[ESTACAO]["ota_status"]["in_progress"] is False


def test_ota_com_outra_atualizacao_em_andamento_e_recusado(monkeypatch: pytest.MonkeyPatch) -> None:
    db, published = _ota_pronta(monkeypatch)
    agora = int(time.time())
    em_curso = {"in_progress": True, "awaiting_reboot": False, "status": "pending", "last_command_id": "ota-outro",
                "started_epoch": agora - 30, "expires_epoch": agora + 600}
    db.docs[ESTACAO]["ota_status"] = dict(em_curso)
    status, body, _ = _pede(dict(CORPO_OTA))
    assert status == 409 and "em andamento" in body["message"], body
    assert published == [] and db.docs[ESTACAO]["ota_status"] == em_curso


@pytest.mark.parametrize("conexao,motivo", [
    ({"state": "offline", "fw": "5.23.2", "boot_id": "b1"}, "ota_station_offline"),
])
def test_ota_com_a_estacao_offline_pede_para_tentar_depois(monkeypatch: pytest.MonkeyPatch, conexao: Dict[str, Any],
                                                          motivo: str) -> None:
    db, published = _ota_pronta(monkeypatch)
    db.docs[ESTACAO]["connection"] = dict(conexao)
    status, body, headers = _pede(dict(CORPO_OTA))
    assert status == 409 and body["reason"] == motivo, body
    assert body["retry_after_sec"] >= 1 and headers["Retry-After"] == str(body["retry_after_sec"])
    assert published == [] and db.docs[ESTACAO]["ota_status"]["in_progress"] is False


@pytest.mark.parametrize("nome,arruma,trecho", [
    ("cofre não configurado", lambda mp, s3: mp.setattr(sc, "OTA_S3_BUCKET", ""), "não está configurado"),
    ("arquivo não publicado", lambda mp, s3: s3.objects.clear(), "ainda não foi publicado"),
    ("arquivo vazio", lambda mp, s3: next(iter(s3.objects.values())).update({"ContentLength": 0}), "vazio"),
])
def test_ota_com_problema_no_cofre_do_firmware_nao_reserva_nem_envia(monkeypatch: pytest.MonkeyPatch, nome: str,
                                                                    arruma, trecho: str) -> None:
    db, published = _ota_pronta(monkeypatch)
    arruma(monkeypatch, sc.s3_client)
    status, body, _ = _pede(dict(CORPO_OTA))
    assert status in (400, 409) and trecho in body["message"], (nome, status, body)
    assert published == [] and db.docs[ESTACAO]["ota_status"]["in_progress"] is False
    assert "amazonaws" not in json.dumps(body), "a resposta não mostra o endereço do cofre"


# ---- publicação da release pelo administrador (chamada direta, sem API) ----
@pytest.mark.parametrize("nome,evento,motivo", [
    ("sem estação", {"version": "5.24.0"}, "device_id_required"),
    ("para todas", {"version": "5.24.0", "device_id": "ALL"}, "device_id_required"),
    ("estação inválida", {"version": "5.24.0", "device_id": "a/b"}, "device_id_invalid"),
    ("estação que não existe", {"version": "5.24.0", "device_id": "ESP32-Nao-Existe"}, "device_not_found"),
])
def test_publicacao_de_release_recusada_diz_o_motivo_ao_administrador(monkeypatch: pytest.MonkeyPatch, nome: str,
                                                                    evento: Dict[str, Any], motivo: str) -> None:
    db, _ = _ota_pronta(monkeypatch)
    antes = json.dumps(db.docs, sort_keys=True, default=str)
    resp = sc.lambda_handler({"admin_action": "publish_ota_release", **evento}, None)
    assert resp["statusCode"] == 400 and resp["ok"] is False and resp["reason"] == motivo, (nome, resp)
    assert json.dumps(db.docs, sort_keys=True, default=str) == antes


def test_publicacao_de_release_para_estacao_sem_titular_e_recusada(monkeypatch: pytest.MonkeyPatch) -> None:
    db, _ = _ota_pronta(monkeypatch)
    db.docs[ESTACAO].pop("owner_uid")
    db.docs[ESTACAO].pop("available_ota")
    resp = sc.lambda_handler({"admin_action": "publish_ota_release", "version": "5.24.0", "device_id": DEV_ID}, None)
    assert resp["statusCode"] == 400 and resp["reason"] == "device_without_owner"
    assert "available_ota" not in db.docs[ESTACAO]


def test_publicacao_de_release_sem_banco_falha_sem_contar_detalhes(monkeypatch: pytest.MonkeyPatch) -> None:
    _ota_pronta(monkeypatch)
    monkeypatch.setattr(sc, "_get_firestore", lambda: None)
    resp = sc.lambda_handler({"admin_action": "publish_ota_release", "version": "5.24.0", "device_id": DEV_ID}, None)
    assert resp == {"statusCode": 400, "ok": False, "error": "Falha ao publicar release OTA."}


def test_pedido_pela_api_nunca_cai_na_publicacao_de_release(monkeypatch: pytest.MonkeyPatch) -> None:
    """`admin_action` no corpo de um pedido HTTP é só um campo a mais: a rota interna exige evento sem API."""
    db, published = _ota_pronta(monkeypatch)
    db.docs[ESTACAO].pop("available_ota")
    ev = _evento({"admin_action": "publish_ota_release", "version": "5.24.0", "device_id": DEV_ID})
    ev["admin_action"] = "publish_ota_release"
    ev["version"] = "5.24.0"
    ev["device_id"] = DEV_ID
    resp = sc.lambda_handler(ev, None)
    assert resp["statusCode"] == 400 and "available_ota" not in db.docs[ESTACAO] and published == []


# ========================== 10. limites em memória e coordenadas da vitrine ==========================
def test_limite_por_ip_em_memoria_quando_a_tabela_nao_esta_configurada(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sc, "RATE_LIMIT_TABLE", "")
    monkeypatch.setattr(sc, "_ip_claim_attempt_tracker", {})
    logs = _logs(monkeypatch)
    resultados = [sc._consume_ip_claim_attempt("127.0.0.1") for _ in range(sc.MAX_IP_CLAIM_ATTEMPTS_PER_MIN + 2)]
    assert resultados[: sc.MAX_IP_CLAIM_ATTEMPTS_PER_MIN] == [True] * sc.MAX_IP_CLAIM_ATTEMPTS_PER_MIN
    assert resultados[sc.MAX_IP_CLAIM_ATTEMPTS_PER_MIN:] == [False, False]
    assert sc._consume_ip_claim_attempt("0.0.0.1") is True, "outro endereço tem o próprio limite"
    avisos = [linha for linha in logs if linha["event"] == "demo_rate_limit_fallback_ram"]
    assert avisos and all("127.0.0.1" not in json.dumps(a, default=str) for a in avisos), "só o resumo do IP no log"


def test_limite_por_ip_cai_para_a_memoria_quando_o_dynamodb_falha(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Ddb:
        def update_item(self, **kw: Any) -> None:
            raise _erro_aws("ProvisionedThroughputExceededException", "UpdateItem")

    monkeypatch.setattr(sc, "RATE_LIMIT_TABLE", "AgroSmart_RateLimit_V5")
    monkeypatch.setattr(sc, "ddb_client", _Ddb())
    monkeypatch.setattr(sc, "_ip_claim_attempt_tracker", {})
    logs = _logs(monkeypatch)
    assert sc._consume_ip_claim_attempt("127.0.0.1") is True
    assert [linha["event"] for linha in logs].count("demo_rate_limit_fallback_ram") == 1


def test_memoria_do_limite_por_ip_nao_cresce_sem_fim(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sc, "RATE_LIMIT_TABLE", "")
    monkeypatch.setattr(sc, "MAX_TRACKED_IPS", 5)
    rastreio: Dict[str, List[float]] = {}
    monkeypatch.setattr(sc, "_ip_claim_attempt_tracker", rastreio)
    for i in range(40):
        assert sc._consume_ip_claim_attempt(f"0.0.0.{i}") is True
    assert len(rastreio) <= 5


@pytest.mark.parametrize("bruto,faixa,esperado", [
    (None, 90, 0.0), ("abc", 90, 0.0), (float("nan"), 90, 0.0), (float("inf"), 90, 0.0), (0, 90, 0.0), (0.0, 180, 0.0),
    (91, 90, 0.0), (-91, 90, 0.0), (181, 180, 0.0), (True, 90, None),
])
def test_coordenada_da_vitrine_invalida_vira_zero(bruto: Any, faixa: int, esperado: Optional[float]) -> None:
    valor = sc._coarsen_coordinate(bruto, -float(faixa), float(faixa))
    if esperado is None:
        assert isinstance(valor, float) and abs(valor) <= 1.0  # comportamento de hoje: verdadeiro vira 1.0
    else:
        assert valor == esperado


def test_coordenada_da_vitrine_e_arredondada_para_nao_mostrar_o_endereco() -> None:
    lat = sc._coarsen_coordinate(-12.3456789, -90.0, 90.0)
    assert lat != -12.3456789 and abs(lat - (-12.3456789)) < 1.0
    casas = len(str(abs(lat)).split(".")[1]) if "." in str(lat) else 0
    assert casas <= max(0, int(sc.DEMO_COORD_DECIMALS))
