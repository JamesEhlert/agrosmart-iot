"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_sendcommand_v5_47_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA DE CRIACAO: 2026-12-16T06:00:00Z (UTC)
VERSAO: v5.47.0 (SendCommand) — achados do TB-46 (OTA 5.33.3 → 5.34.0, 16/12)
PROPÓSITO: Testes offline (pytest, sem rede) de:
  - CMD-TTL-ON-01: LIGAR vale 45 s (faixa 20..120); DESLIGAR e config continuam com 120 s;
  - CMD-ON-OFFLINE-01: LIGAR novo com a estação offline = 409 `station_offline`, nada publicado e
    nada reservado; DESLIGAR passa sempre; campo ausente não bloqueia; `ON_REQUIRES_ONLINE=false`
    volta ao comportamento antigo;
  - OTA-LOCK-TTL-01: com o download confirmado (`status=started`) a trava vale até
    `started_epoch + 900 s`, igual ao prazo do site (`OTA_PHASE_TIMEOUT_MS`) e acima do prazo de
    download do firmware (`OTA_RESUME_BUDGET_MS`) + reinício limpo; pedido sem resposta segue em 5 min.
Rodar (da raiz do repositório): python -m pytest backend/tests/caracterizacao/test_sendcommand_v5_47_0.py
=====================================================================================
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Dict

import pytest

from test_regras_sendcommand import _call, _db, _env, _off, _on, _recarrega  # noqa: E402
from test_sendcommand_v5_32_0 import DEV_ID, sc  # noqa: E402



def _acha(*rels: str) -> Path:
    """Acha o arquivo no layout do privado ou do público (apps/web, firmware/station)."""
    for base in Path(__file__).resolve().parents:
        for rel in rels:
            p = base / rel
            if p.is_file():
                return p
    pytest.skip(f"{rels[0]} não encontrado neste layout")
CLEAN_BOOT_E_HANDSHAKE_S = 60  # mesmo valor de test_ota_url_ttl_v5461.py


def _offline(db, *, online_flag: bool = True, state_flag: bool = False):
    dev = db.docs[f"devices/{DEV_ID}"]
    if online_flag:
        dev["online"] = False
    if state_flag:
        dev["connection"]["state"] = "offline"
    return db


# ---------------------------------------------------------------------------------------------
# CMD-TTL-ON-01
# ---------------------------------------------------------------------------------------------
def test_ligar_vale_45_s_e_desligar_120_s(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db())
    status, _, _ = _call(_on(60))
    assert status in (200, 202)
    p_on = published[-1]["payload"]
    assert p_on["action"] == "on"
    assert p_on["expires_at"] - p_on["issued_at"] == 45
    status, _, _ = _call(_off())
    assert status in (200, 202)
    p_off = published[-1]["payload"]
    assert p_off["action"] == "off"
    assert p_off["expires_at"] - p_off["issued_at"] == 120


@pytest.mark.parametrize("valor,esperado", [("5", 45), ("30", 30), ("500", 120), ("abc", 45)])
def test_validade_do_ligar_abaixo_de_20_volta_a_45_e_acima_de_120_prende(monkeypatch: pytest.MonkeyPatch, valor: str, esperado: int) -> None:
    monkeypatch.setenv("COMMAND_TTL_ON_SECONDS", valor)
    outro = _recarrega(f"agrosmart_sendcommand_v5470_ttl_{abs(hash(valor))}")
    assert outro.COMMAND_TTL_ON_SECONDS == esperado
    assert outro.COMMAND_TTL_SECONDS == 120


# ---------------------------------------------------------------------------------------------
# CMD-ON-OFFLINE-01
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("online_flag,state_flag", [(True, False), (False, True), (True, True)])
def test_ligar_com_estacao_offline_e_409_sem_publicar_nem_reservar(
    monkeypatch: pytest.MonkeyPatch, online_flag: bool, state_flag: bool
) -> None:
    db = _offline(_db(), online_flag=online_flag, state_flag=state_flag)
    published = _env(monkeypatch, db)
    status, body, headers = _call(_on(60))
    assert status == 409
    assert body["reason"] == "station_offline"
    assert "offline" in body["message"]
    assert headers.get("Retry-After") == "30"
    assert published == []
    state = db.docs[f"devices/{DEV_ID}"]["state"]
    assert state.get("valve_pending") is not True
    assert state.get("valve_open") is not True


def test_convidado_tambem_recebe_409_com_estacao_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _offline(_db()))
    status, _, _ = _call(_on(60), demo=True)
    assert status in (403, 409)
    assert published == []


def test_desligar_passa_mesmo_com_estacao_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _offline(_db(), state_flag=True))
    status, _, _ = _call(_off())
    assert status in (200, 202)
    assert published and published[0]["payload"]["action"] == "off"


def test_sem_campo_de_presenca_nao_bloqueia(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    db.docs[f"devices/{DEV_ID}"].pop("online", None)
    db.docs[f"devices/{DEV_ID}"]["connection"].pop("state", None)
    published = _env(monkeypatch, db)
    status, _, _ = _call(_on(60))
    assert status in (200, 202)
    assert published and published[0]["payload"]["action"] == "on"


def test_interruptor_on_requires_online_false_volta_ao_antigo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sc, "ON_REQUIRES_ONLINE", False)
    published = _env(monkeypatch, _offline(_db()))
    status, _, _ = _call(_on(60))
    assert status in (200, 202)
    assert published and published[0]["payload"]["action"] == "on"


# ---------------------------------------------------------------------------------------------
# OTA-LOCK-TTL-01
# ---------------------------------------------------------------------------------------------
def _ota(status: str, idade_s: int) -> Dict[str, Any]:
    agora = int(time.time())
    return {
        "in_progress": True,
        "awaiting_reboot": False,
        "status": status,
        "last_command_id": "ota-123abc",
        "started_epoch": agora - idade_s,
        "expires_epoch": agora - idade_s + 300,  # a SendCommand grava started + OTA_LOCK_TTL_SECONDS
    }


def test_download_confirmado_trava_ligar_ate_15_min(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db(ota_status=_ota("started", 600)))  # 10 min: passou dos 5 min antigos
    status, body, _ = _call(_on(60))
    assert status == 409
    assert str(body["locked_by"]).startswith("ota_in_progress")
    assert published == []


def test_download_confirmado_solta_depois_de_15_min(monkeypatch: pytest.MonkeyPatch) -> None:
    published = _env(monkeypatch, _db(ota_status=_ota("started", 905)))
    status, _, _ = _call(_on(60))
    assert status in (200, 202)
    assert published and published[0]["payload"]["action"] == "on"


@pytest.mark.parametrize("etapa", ["pending", "received"])
def test_pedido_sem_resposta_continua_soltando_em_5_min(monkeypatch: pytest.MonkeyPatch, etapa: str) -> None:
    published = _env(monkeypatch, _db(ota_status=_ota(etapa, 400)))
    status, _, _ = _call(_on(60))
    assert status in (200, 202)
    assert published


def test_contrato_trava_do_download_com_site_e_firmware() -> None:
    site = _acha("web-app/src/features/firmware-update/model/otaLiveness.ts", "apps/web/src/features/firmware-update/model/otaLiveness.ts").read_text(encoding="utf-8")
    m = re.search(r"OTA_PHASE_TIMEOUT_MS\s*=\s*(\d+)\s*\*\s*60_000", site)
    assert m, "OTA_PHASE_TIMEOUT_MS não encontrado no site"
    assert sc.OTA_DOWNLOAD_LOCK_SECONDS == int(m.group(1)) * 60
    fw = _acha("firmware/include/config/app_config.h", "firmware/station/include/config/app_config.h").read_text(encoding="utf-8")
    b = re.search(r"OTA_RESUME_BUDGET_MS\s*=\s*(\d+)UL", fw)
    assert b, "OTA_RESUME_BUDGET_MS não encontrado no firmware"
    assert sc.OTA_DOWNLOAD_LOCK_SECONDS >= int(b.group(1)) // 1000 + CLEAN_BOOT_E_HANDSHAKE_S
    assert sc.OTA_DOWNLOAD_LOCK_SECONDS <= sc.OTA_PRESIGNED_URL_TTL_SEC


# ---------------------------------------------------------------------------------------------
# CMD-RETRY-EXP-01 (TA-36): reenvio do MESMO command_id de um LIGAR só dentro da validade original
# ---------------------------------------------------------------------------------------------
CMD_REPETIDO = "app-1797500000000-424242"


def _envelhece(db, idade_s: int, *, status: str = "pending", com_validade: bool = True) -> None:
    """Faz o LIGAR já gravado parecer emitido há `idade_s` segundos (mesmo efeito de um relógio falso)."""
    doc = db.docs[f"devices/{DEV_ID}/commands/{CMD_REPETIDO}"]
    agora = int(time.time())
    doc["created_epoch"] = agora - idade_s
    if com_validade:
        doc["on_expires_epoch"] = agora - idade_s + sc.COMMAND_TTL_ON_SECONDS
    else:
        doc.pop("on_expires_epoch", None)
    doc["status"] = doc["last_status"] = status


def _primeiro_ligar(monkeypatch: pytest.MonkeyPatch):
    db = _db()
    published = _env(monkeypatch, db)
    status, _, _ = _call(_on(60, command_id=CMD_REPETIDO))
    assert status in (200, 202)
    assert f"devices/{DEV_ID}/commands/{CMD_REPETIDO}" in db.docs
    return db, published


def test_ligar_repetido_antes_de_30_s_e_idempotente(monkeypatch: pytest.MonkeyPatch) -> None:
    db, published = _primeiro_ligar(monkeypatch)
    _envelhece(db, 10)
    status, body, _ = _call(_on(60, command_id=CMD_REPETIDO))
    assert status == 200 and "idempotent" in body["message"]
    assert len(published) == 1


def test_ligar_repetido_dentro_da_validade_herda_emissao_e_validade(monkeypatch: pytest.MonkeyPatch) -> None:
    db, published = _primeiro_ligar(monkeypatch)
    _envelhece(db, 31)
    doc = db.docs[f"devices/{DEV_ID}/commands/{CMD_REPETIDO}"]
    criado, vence = doc["created_epoch"], doc["on_expires_epoch"]
    status, _, _ = _call(_on(60, command_id=CMD_REPETIDO))
    assert status in (200, 202)
    assert len(published) == 2
    p = published[-1]["payload"]
    assert p["issued_at"] == criado and p["expires_at"] == vence  # não renova
    assert doc["on_expires_epoch"] == vence


@pytest.mark.parametrize("idade_s", [45, 46, 121, 122, 600])  # 45 = limite exato (vence em agora)
@pytest.mark.parametrize("status_antigo", ["pending", "publish_failed"])
def test_ligar_repetido_vencido_e_409_sem_publicar_nem_renovar(
    monkeypatch: pytest.MonkeyPatch, idade_s: int, status_antigo: str
) -> None:
    db, published = _primeiro_ligar(monkeypatch)
    _envelhece(db, idade_s, status=status_antigo)
    doc = db.docs[f"devices/{DEV_ID}/commands/{CMD_REPETIDO}"]
    antes = dict(doc)
    status, body, _ = _call(_on(60, command_id=CMD_REPETIDO))
    assert status == 409
    assert body["reason"] == "command_expired"
    assert len(published) == 1  # só o envio original
    assert doc == antes  # nada renovado, retry_count igual


def test_ligar_repetido_de_documento_antigo_sem_validade_usa_emissao_mais_45_s(monkeypatch: pytest.MonkeyPatch) -> None:
    db, published = _primeiro_ligar(monkeypatch)
    _envelhece(db, 50, com_validade=False)
    status, body, _ = _call(_on(60, command_id=CMD_REPETIDO))
    assert status == 409 and body["reason"] == "command_expired"
    assert len(published) == 1


def test_desligar_repetido_continua_aceito_depois_da_validade(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _db()
    published = _env(monkeypatch, db)
    cid = "app-1797500000000-777777"
    status, _, _ = _call(_off(command_id=cid))
    assert status in (200, 202)
    doc = db.docs[f"devices/{DEV_ID}/commands/{cid}"]
    doc["created_epoch"] = int(time.time()) - 600
    doc["status"] = doc["last_status"] = "publish_failed"
    status, _, _ = _call(_off(command_id=cid))
    assert status in (200, 202)
    assert len(published) == 2 and published[-1]["payload"]["action"] == "off"
