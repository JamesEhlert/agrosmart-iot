"""Regras de negócio da SendCommand provadas por teste (TA-04, repositório 1.12.0).

Cada teste cita a regra de `docs/especificacao/regras-de-negocio.md` que ele prova. Usa os mesmos
falsos (Firestore em memória, publicação MQTT capturada) dos testes de caracterização da v5.32.0:
nada fala com a AWS, com o Firebase ou com a estação.

Regras: RN-001 (ações aceitas), RN-002 (duração 1–900 s), RN-004 (validade de 120 s), RN-005 (válvula
ocupada; DESLIGAR sempre aceito), RN-006 (anti-rajada por estação), RN-008 (OTA em andamento).
"""
from __future__ import annotations

import datetime
import json
import sys
import time
from typing import Any, Dict, List, Optional

import pytest

from test_sendcommand_v5_32_0 import (  # noqa: E402  (o módulo instala os falsos ao ser importado)
    DEV_ID,
    _demo_ota_event,
    _install_stubs as _instala_falsos_da_sendcommand,
    _load_sendcommand_module,
    _make_ota_db,
    _owner_ota_event,
    sc,
)


# ---------------------------------------------------------------------------------------------
# Preparação
# ---------------------------------------------------------------------------------------------
def _db(state: Optional[Dict[str, Any]] = None, ota_status: Optional[Dict[str, Any]] = None,
        cmd_guard: Optional[Dict[str, Any]] = None):
    db = _make_ota_db(current_fw="5.31.0")
    dev = db.docs[f"devices/{DEV_ID}"]
    if state is not None:
        dev["state"] = state
    if ota_status is not None:
        dev["ota_status"] = ota_status
    if cmd_guard is not None:
        dev["cmd_guard"] = cmd_guard
    return db


def _env(monkeypatch: pytest.MonkeyPatch, db) -> List[Dict[str, Any]]:
    """Liga o Firestore falso, captura as publicações MQTT e tira o limite por usuário (RN-007 tem teste próprio)."""
    published: List[Dict[str, Any]] = []
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    monkeypatch.setattr(sc, "_check_command_rate_limits", lambda *a, **k: None)
    monkeypatch.setattr(
        sc,
        "_publish_to_iot_with_retry",
        lambda topic, mqtt_json_str: (published.append({"topic": topic, "payload": json.loads(mqtt_json_str)}) or 4.2),
    )
    return published


def _recarrega(nome: str) -> Any:
    """Recarrega a SendCommand com os falsos DELA e devolve o sys.modules como estava (ver agendador)."""
    antes = dict(sys.modules)
    try:
        _instala_falsos_da_sendcommand()
        return _load_sendcommand_module(nome)
    finally:
        sys.modules.clear()
        sys.modules.update(antes)


def _call(body: Dict[str, Any], demo: bool = False) -> tuple[int, Dict[str, Any], Dict[str, Any]]:
    ev = _demo_ota_event(body) if demo else _owner_ota_event(body)
    resp = sc.lambda_handler(ev, None)
    return resp["statusCode"], json.loads(resp["body"]), resp.get("headers") or {}


def _on(duration: int = 60, **extra: Any) -> Dict[str, Any]:
    return {"device_id": DEV_ID, "action": "on", "duration": duration, **extra}


def _off(**extra: Any) -> Dict[str, Any]:
    return {"device_id": DEV_ID, "action": "off", **extra}


def _valvula_aberta_por(command_id: str, origem: str = "schedule", termina_em_s: int = 600) -> Dict[str, Any]:
    """Estado como a AckToFirestore grava no ACK `started` (valve_open + valve_ends_at)."""
    agora = datetime.datetime.now(datetime.timezone.utc)
    return {
        "valve_open": True,
        "valve_pending": False,
        "reservation_expires_epoch": 0,
        "confirmation_source": "controller_started_ack",
        "valve_origin": origem,
        "current_command_id": command_id,
        "valve_started_at": agora - datetime.timedelta(seconds=30),
        "valve_ends_at": agora + datetime.timedelta(seconds=termina_em_s),
    }


def _reserva_pendente_de(command_id: str, origem: str = "manual") -> Dict[str, Any]:
    """Estado logo depois de um LIGAR publicado e ainda não confirmado pela estação."""
    agora = int(time.time())
    return {
        "valve_open": False,
        "valve_pending": True,
        "reservation_expires_epoch": agora + 300,
        "valve_origin": origem,
        "current_command_id": command_id,
        "reserved_epoch": agora - 5,
    }


# ---------------------------------------------------------------------------------------------
# RN-001 — ações aceitas: on, off, config, ota; qualquer outra → 400
# ---------------------------------------------------------------------------------------------
def test_rn001_conjunto_de_acoes_e_exatamente_on_off_config_ota() -> None:
    assert sc.ALLOWED_ACTIONS == {"on", "off", "config", "ota"}
    # convidado: só a válvula (o resto é recusado antes; ver teste de 403)
    assert sc.DEMO_ALLOWED_ACTIONS == {"on", "off"}


@pytest.mark.parametrize("acao", ["open", "reboot", "ON ; rm", "", "delete_device"])
def test_rn001_acao_desconhecida_e_400_e_nada_e_publicado(monkeypatch: pytest.MonkeyPatch, acao: str) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    status, body, _ = _call({"device_id": DEV_ID, "action": acao, "duration": 60})
    assert status == 400
    assert published == []
    assert db.docs[f"devices/{DEV_ID}"]["state"]["valve_pending"] is False


def test_rn001_acao_e_normalizada_maiusculas_e_espacos(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db())
    status, _, _ = _call({"device_id": DEV_ID, "action": "  ON ", "duration": 30})
    assert status in (200, 202)
    assert published and published[0]["payload"]["action"] == "on"


def test_rn001_convidado_nao_pode_config_nem_ota(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db())
    for corpo in ({"device_id": DEV_ID, "action": "config", "telemetry_interval_ms": 60000},
                  {"device_id": DEV_ID, "action": "ota", "version": "5.32.0", "sha256": "a" * 64}):
        status, _, _ = _call(corpo, demo=True)
        assert status == 403
    assert published == []


# ---------------------------------------------------------------------------------------------
# RN-002 — duração de 1 a 900 s; DESLIGAR ignora a duração
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("duracao", [0, -1, 901, 3600])
def test_rn002_ligar_fora_de_1_a_900_s_e_400(monkeypatch: pytest.MonkeyPatch, duracao: int) -> None:
    published = _env(monkeypatch, _db())
    status, _, _ = _call(_on(duracao))
    assert status == 400
    assert published == []


@pytest.mark.parametrize("duracao", [1, 900])
def test_rn002_limites_1_e_900_s_sao_aceitos(monkeypatch: pytest.MonkeyPatch, duracao: int) -> None:
    published = _env(monkeypatch, _db())
    status, _, _ = _call(_on(duracao))
    assert status in (200, 202)
    assert published[0]["payload"]["duration"] == duracao


def test_rn002_desligar_sempre_vai_com_duracao_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db(state=_valvula_aberta_por("man-abc123")))
    status, _, _ = _call(_off(duration=500))
    assert status in (200, 202)
    assert published[0]["payload"]["duration"] == 0


def test_rn002_variavel_de_ambiente_nao_passa_do_teto_de_900_s(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mesmo que alguém configure MAX_DURATION_SECONDS=5000 na Lambda, o teto continua 900 s."""
    monkeypatch.setenv("MAX_DURATION_SECONDS", "5000")
    outro = _recarrega("agrosmart_sendcommand_rn002_env")
    assert outro.MAX_DURATION_SECONDS == 900


# ---------------------------------------------------------------------------------------------
# RN-004 — o comando vale por 120 s; o LIGAR, por 45 s (v5.47.0, CMD-TTL-ON-01)
# ---------------------------------------------------------------------------------------------
def test_rn004_ligar_publicado_vence_45_s_depois_de_emitido(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db())
    status, _, _ = _call(_on(60))
    assert status in (200, 202)
    p = published[0]["payload"]
    assert sc.COMMAND_TTL_SECONDS == 120
    assert sc.COMMAND_TTL_ON_SECONDS == 45
    assert p["expires_at"] - p["issued_at"] == 45


def test_rn004_validade_nunca_menor_que_10_s_mesmo_mal_configurada(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COMMAND_TTL_SECONDS", "1")
    outro = _recarrega("agrosmart_sendcommand_rn004_env")
    assert outro.COMMAND_TTL_SECONDS >= 10


# ---------------------------------------------------------------------------------------------
# RN-005 — válvula ocupada recusa LIGAR (409, diz quem usa); DESLIGAR é sempre aceito
# ---------------------------------------------------------------------------------------------
def test_rn005_ligar_com_valvula_aberta_por_agenda_e_409_com_quem_esta_usando(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db(state=_valvula_aberta_por("sched-xyz789", origem="schedule"))
    published = _env(monkeypatch, db)
    status, body, headers = _call(_on(60))
    assert status == 409
    assert body["locked_by"] == "schedule"
    assert "Retry-After" in headers
    assert published == []
    # a reserva de quem está usando continua intacta
    assert db.docs[f"devices/{DEV_ID}"]["state"]["current_command_id"] == "sched-xyz789"


def test_rn005_reserva_pendente_tambem_bloqueia_outro_ligar(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db(state=_reserva_pendente_de("man-primeiro1", origem="manual")))
    status, body, _ = _call(_on(60))
    assert status == 409
    assert body["locked_by"] == "manual"
    assert published == []


def test_rn005_trava_velha_nao_bloqueia_para_sempre(monkeypatch: pytest.MonkeyPatch) -> None:
    """Se a estação nunca mandou o fim, a trava expira (término + folga) e um novo LIGAR passa."""
    velho = _valvula_aberta_por("sched-antigo1", termina_em_s=-(sc.STALE_LOCK_GRACE_SEC + 60))
    published = _env(monkeypatch, _db(state=velho))
    status, _, _ = _call(_on(60))
    assert status in (200, 202)
    assert len(published) == 1


def test_rn005_desligar_com_valvula_ocupada_e_aceito_e_publicado(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db(state=_valvula_aberta_por("sched-xyz789", origem="schedule")))
    status, _, _ = _call(_off())
    assert status in (200, 202)
    assert len(published) == 1 and published[0]["payload"]["action"] == "off"


# ---------------------------------------------------------------------------------------------
# RN-006 — anti-rajada por estação: 6 LIGAR seguidos, depois 1 a cada 30 s; DESLIGAR nunca barrado
# ---------------------------------------------------------------------------------------------
def test_rn006_padroes_6_seguidos_e_recarga_de_30_s() -> None:
    assert sc.DEVICE_ON_BURST == 6
    assert sc.DEVICE_ON_REFILL_SEC == 30


def test_rn006_balde_libera_6_seguidos_recusa_o_7o_e_recarrega_em_30_s() -> None:
    agora_ms = 1_800_000_000_000
    guarda = None
    for i in range(6):
        ok, _, guarda = sc._evaluate_device_on_bucket(guarda, agora_ms + i * 1000)
        assert ok, f"o {i + 1}º LIGAR deveria passar"
    ok, retry, _ = sc._evaluate_device_on_bucket(guarda, agora_ms + 6000)
    assert not ok
    assert 1 <= retry <= 30
    ok, _, _ = sc._evaluate_device_on_bucket(guarda, agora_ms + 6000 + 30_000)
    assert ok, "depois de 30 s deve liberar mais 1"


def _guarda_esgotada() -> Dict[str, Any]:
    agora_ms = int(time.time() * 1000)
    guarda = None
    for i in range(6):
        _, _, guarda = sc._evaluate_device_on_bucket(guarda, agora_ms - 6000 + i * 1000)
    return guarda


def test_rn006_7o_ligar_e_429_com_retry_after_e_nada_e_publicado(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db(cmd_guard=_guarda_esgotada()))
    status, body, headers = _call(_on(60))
    assert status == 429
    assert body["reason"] == "device_rate_limited"
    assert int(headers["Retry-After"]) >= 1
    assert published == []


def test_rn006_desligar_passa_mesmo_com_o_balde_esgotado(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db(state=_valvula_aberta_por("man-abc123", origem="manual"),
                                      cmd_guard=_guarda_esgotada()))
    status, _, _ = _call(_off())
    assert status in (200, 202)
    assert published and published[0]["payload"]["action"] == "off"


# ---------------------------------------------------------------------------------------------
# RN-008 — com OTA em andamento, LIGAR é recusado
# ---------------------------------------------------------------------------------------------
def _ota_em_andamento() -> Dict[str, Any]:
    agora = int(time.time())
    return {
        "in_progress": True,
        "awaiting_reboot": False,
        "status": "downloading",
        "last_command_id": "ota-123abc",
        "started_epoch": agora - 20,
        "expires_epoch": agora + 600,
    }


def test_rn008_ligar_durante_ota_e_409_ota_in_progress(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db(ota_status=_ota_em_andamento()))
    status, body, _ = _call(_on(60))
    assert status == 409
    assert str(body["locked_by"]).startswith("ota_in_progress")
    assert published == []


def test_rn008_convidado_tambem_e_barrado_durante_ota(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db(ota_status=_ota_em_andamento()))
    status, _, _ = _call(_on(60), demo=True)
    assert status in (403, 409)
    assert published == []
