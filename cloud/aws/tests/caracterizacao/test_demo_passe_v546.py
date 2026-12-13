"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_demo_passe_v546.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA DE CRIACAO: 2026-12-12T20:00:00Z (UTC)
VERSAO: v5.46.0 (SendCommand) — blindar o passe do convidado (auditoria de segurança de 10/12)
PROPÓSITO: Testes offline (pytest, sem rede) de:
  - DEMO-LOCK-01: o código CERTO entra mesmo com o passe "travado"; o errado continua recusado
    com o 403 genérico, sem gravar nada; o bloqueio vira sinal `demo_pass_bruteforce_signal`;
    a chave DEMO_LOCK_BLOCKS_VALID_CODE=true volta ao comportamento antigo.
  - DEMO-ACCT-01 (camada 2): conta Demo apagada é recriada com o mesmo UID (1 vez a cada 10 min);
    falha ao recriar -> indisponível sem detalhe; conta desativada continua recusada; e-mail,
    telefone ou provedor vinculado só geram um aviso com os NOMES dos provedores.
  - LOG-MIN-01: nenhuma linha de log leva o UID inteiro (nem dentro de um texto de erro).
  - CORS-02: a lista padrão de origens não tem `localhost`.
Reaproveita o Firestore falso e os eventos de `test_sendcommand_v5_31_0.py`.
Rodar (da raiz do repositório): python -m pytest backend/tests/caracterizacao/test_demo_passe_v546.py
=====================================================================================
"""

from __future__ import annotations

import json
import types
from typing import Any, List

import pytest

from test_sendcommand_v5_31_0 import (  # noqa: E402 (instala os falsos de boto3/firebase ao importar)
    _demo_claim_event,
    _load_sendcommand_module,
    _make_claim_db,
    _parse_json_logs,
)

sc = _load_sendcommand_module("agrosmart_sendcommand_v5_46_0")

NOW = 1_800_000_000
DEV_ID = "ESP32-AgroSmart-Station-V5"
VALID = "AGRO-7K9M-X4P2"
WRONG = "AGRO-2222-3333"
DEMO_UID = "DemoUid1234567890abcdefXYZ12"  # 28 caracteres, como um UID do Firebase (exemplo)


@pytest.fixture()
def claim_env(monkeypatch: pytest.MonkeyPatch) -> List[float]:
    sleeps: List[float] = []
    monkeypatch.setattr(sc.time, "sleep", lambda s: sleeps.append(float(s)))
    monkeypatch.setattr(sc.time, "time", lambda: NOW)
    monkeypatch.setattr(sc, "_resolve_demo_uid_only", lambda: "demo-uid-1")
    monkeypatch.setattr(sc, "_consume_ip_claim_attempt", lambda ip: True)
    monkeypatch.setattr(sc, "DEMO_LOCK_BLOCKS_VALID_CODE", False)
    return sleeps


def _claim(code: str) -> dict:
    return sc.lambda_handler(
        _demo_claim_event({"device_id": DEV_ID, "action": "claim_demo_pass", "demo_pass_token": code}), None
    )


# =====================================================================================
# DEMO-LOCK-01
# =====================================================================================
def test_codigo_certo_entra_com_o_passe_travado_e_zera_o_bloqueio(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], claim_env: List[float]
) -> None:
    db = _make_claim_db(dev_id=DEV_ID, valid_code=VALID, now=NOW, locked_until_epoch=NOW + 600)
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    capsys.readouterr()

    resp = _claim(VALID)
    out = capsys.readouterr().out

    assert resp["statusCode"] == 200
    assert claim_env == []  # sucesso não espera o atraso das recusas
    auth = db.docs[f"devices/{DEV_ID}/private/demo_auth"]
    assert auth["pass_claimed"] is True
    assert auth["locked_until_epoch"] == 0 and auth["failed_attempts"] == 0
    summary = db.docs[f"devices/{DEV_ID}"]["demo_summary"]
    assert summary["locked_until_epoch"] == 0 and summary["locked_brute_force"] is False

    sinais = [r for r in _parse_json_logs(out) if r.get("event_name") == "demo_pass_bruteforce_signal"]
    assert len(sinais) == 1
    assert sinais[0]["reason"] == "valid_code_during_lock"
    assert sinais[0]["level"] == "WARN"
    assert VALID not in out  # o código nunca vai para o log


def test_codigo_errado_com_o_passe_travado_continua_403_generico_sem_gravar(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], claim_env: List[float]
) -> None:
    db = _make_claim_db(dev_id=DEV_ID, valid_code=VALID, now=NOW, locked_until_epoch=NOW + 600)
    antes = json.dumps(db.docs, sort_keys=True, default=str)
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)

    resp_lock = _claim(WRONG)
    body = json.loads(resp_lock["body"])

    assert resp_lock["statusCode"] == 403
    assert body["message"] == sc._GENERIC_CLAIM_DENIED_MSG
    assert "reason" not in body and "locked_until_epoch" not in body
    assert resp_lock["headers"]["Cache-Control"] == "no-store"
    assert claim_env == [sc.CLAIM_REJECTION_DELAY_SEC]
    assert json.dumps(db.docs, sort_keys=True, default=str) == antes  # nada gravado durante o bloqueio

    # Mesma resposta de um código errado sem bloqueio (o anônimo não distingue os casos)
    db2 = _make_claim_db(dev_id=DEV_ID, valid_code=VALID, now=NOW, locked_until_epoch=0)
    monkeypatch.setattr(sc, "_get_firestore", lambda: db2)
    resp_sem_lock = _claim(WRONG)
    assert resp_sem_lock["statusCode"] == 403
    assert json.loads(resp_sem_lock["body"]) == body


def test_trigesima_falha_trava_e_emite_o_sinal_mas_o_codigo_certo_ainda_entra(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], claim_env: List[float]
) -> None:
    db = _make_claim_db(dev_id=DEV_ID, valid_code=VALID, now=NOW, locked_until_epoch=0)
    db.docs[f"devices/{DEV_ID}/private/demo_auth"].update(
        {"failed_attempts": sc.MAX_DEMO_FAILED_ATTEMPTS - 1, "fail_window_start_epoch": NOW - 60}
    )
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    capsys.readouterr()

    resp = _claim(WRONG)
    out = capsys.readouterr().out
    assert resp["statusCode"] == 403
    assert "locked_until_epoch" not in json.loads(resp["body"])
    assert db.docs[f"devices/{DEV_ID}"]["demo_summary"]["locked_until_epoch"] == NOW + sc.DEMO_LOCK_SEC
    sinais = [r for r in _parse_json_logs(out) if r.get("event_name") == "demo_pass_bruteforce_signal"]
    assert [s["reason"] for s in sinais] == ["lock_started"]

    # O recrutador digita o código certo logo depois do ataque: entra
    assert _claim(VALID)["statusCode"] == 200


def test_chave_antiga_volta_a_recusar_o_codigo_certo_durante_o_bloqueio(
    monkeypatch: pytest.MonkeyPatch, claim_env: List[float]
) -> None:
    monkeypatch.setattr(sc, "DEMO_LOCK_BLOCKS_VALID_CODE", True)
    db = _make_claim_db(dev_id=DEV_ID, valid_code=VALID, now=NOW, locked_until_epoch=NOW + 600)
    monkeypatch.setattr(sc, "_get_firestore", lambda: db)
    resp = _claim(VALID)
    assert resp["statusCode"] == 403
    assert db.docs[f"devices/{DEV_ID}/private/demo_auth"]["pass_claimed"] is False


def test_chave_do_ambiente_so_liga_com_true(monkeypatch: pytest.MonkeyPatch) -> None:
    for valor, esperado in ((None, False), ("false", False), ("1", False), ("yes", False), ("true", True), (" TRUE ", True)):
        if valor is None:
            monkeypatch.delenv("DEMO_LOCK_BLOCKS_VALID_CODE", raising=False)
        else:
            monkeypatch.setenv("DEMO_LOCK_BLOCKS_VALID_CODE", valor)
        mod = _load_sendcommand_module(f"agrosmart_sendcommand_v5_46_0_flag_{esperado}_{abs(hash(valor))}")
        assert mod.DEMO_LOCK_BLOCKS_VALID_CODE is esperado, valor


# =====================================================================================
# DEMO-ACCT-01 (camada 2)
# =====================================================================================
class UserNotFoundError(Exception):
    """Mesmo nome da exceção do firebase_admin."""


class _FakeAuth:
    def __init__(self, *, existe: bool = False, falha_criar: bool = False, disabled: bool = False,
                 email: Any = None, providers: Any = ()) -> None:
        self.existe = existe
        self.falha_criar = falha_criar
        self.disabled = disabled
        self.email = email
        self.providers = list(providers)
        self.criados: List[str] = []

    def get_user(self, uid: str) -> Any:
        if not self.existe:
            raise UserNotFoundError(f"No user record found for the provided user ID: {uid}.")
        return types.SimpleNamespace(
            uid=uid, disabled=self.disabled, email=self.email, phone_number=None,
            provider_data=[types.SimpleNamespace(provider_id=p, email=self.email) for p in self.providers],
        )

    def create_user(self, uid: str = "", **kwargs: Any) -> Any:
        assert kwargs == {}, "a conta Demo nasce sem e-mail, senha nem nome"
        if self.falha_criar:
            raise RuntimeError(f"falha ao criar {uid}")
        self.criados.append(uid)
        self.existe = True
        return types.SimpleNamespace(uid=uid)


@pytest.fixture()
def demo_mod(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("DEMO_AUTH_UID", DEMO_UID)
    return _load_sendcommand_module("agrosmart_sendcommand_v5_46_0_conta")


def test_conta_demo_apagada_e_recriada_com_o_mesmo_uid(
    demo_mod: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = _FakeAuth(existe=False)
    monkeypatch.setattr(demo_mod, "fb_auth", fake)
    capsys.readouterr()

    assert demo_mod._resolve_demo_uid_only() == DEMO_UID
    out = capsys.readouterr().out
    assert fake.criados == [DEMO_UID]
    logs = _parse_json_logs(out)
    rec = [r for r in logs if r.get("event_name") == "demo_account_recreated"]
    assert len(rec) == 1 and rec[0]["level"] == "ERROR" and rec[0]["demo_uid8"] == DEMO_UID[:8]
    assert DEMO_UID not in out
    # Depois de recriada, o próximo resgate só consulta (não recria de novo)
    assert demo_mod._resolve_demo_uid_only() == DEMO_UID
    assert fake.criados == [DEMO_UID]


def test_recriacao_tem_limite_de_uma_a_cada_10_min(
    demo_mod: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    relogio = {"t": 1000.0}
    monkeypatch.setattr(demo_mod.time, "monotonic", lambda: relogio["t"])
    fake = _FakeAuth(existe=False)
    monkeypatch.setattr(demo_mod, "fb_auth", fake)
    assert demo_mod._resolve_demo_uid_only() == DEMO_UID

    fake.existe = False  # apagaram de novo logo em seguida
    relogio["t"] += 60
    with pytest.raises(RuntimeError) as exc:
        demo_mod._resolve_demo_uid_only()
    assert str(exc.value) == demo_mod._GENERIC_DEMO_UNAVAILABLE_MSG
    assert fake.criados == [DEMO_UID]
    assert "demo_account_recreate_throttled" in capsys.readouterr().out

    relogio["t"] += demo_mod.DEMO_ACCOUNT_RECREATE_MIN_INTERVAL_SEC
    assert demo_mod._resolve_demo_uid_only() == DEMO_UID
    assert fake.criados == [DEMO_UID, DEMO_UID]


def test_falha_ao_recriar_responde_indisponivel_sem_detalhe(
    demo_mod: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(demo_mod, "fb_auth", _FakeAuth(existe=False, falha_criar=True))
    capsys.readouterr()
    with pytest.raises(RuntimeError) as exc:
        demo_mod._resolve_demo_uid_only()
    assert str(exc.value) == demo_mod._GENERIC_DEMO_UNAVAILABLE_MSG
    out = capsys.readouterr().out
    falhas = [r for r in _parse_json_logs(out) if r.get("event_name") == "demo_account_recreate_failed"]
    assert len(falhas) == 1 and falhas[0]["error_type"] == "RuntimeError"
    assert DEMO_UID not in out


def test_conta_desativada_pelo_titular_continua_recusada_e_nao_e_recriada(
    demo_mod: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _FakeAuth(existe=True, disabled=True)
    monkeypatch.setattr(demo_mod, "fb_auth", fake)
    with pytest.raises(RuntimeError):
        demo_mod._resolve_demo_uid_only()
    assert fake.criados == []


def test_outro_erro_do_firebase_nao_recria(demo_mod: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    class _Fora:
        def get_user(self, uid: str) -> Any:
            raise TimeoutError("rede")

        def create_user(self, **kwargs: Any) -> Any:
            raise AssertionError("não pode recriar quando o Firebase só está fora do ar")

    monkeypatch.setattr(demo_mod, "fb_auth", _Fora())
    with pytest.raises(RuntimeError):
        demo_mod._resolve_demo_uid_only()


def test_conta_com_email_ou_provedor_vinculado_gera_um_aviso_so_com_os_nomes(
    demo_mod: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    email = "estranho@example.invalid"
    monkeypatch.setattr(demo_mod, "fb_auth", _FakeAuth(existe=True, email=email, providers=["google.com", "password"]))
    capsys.readouterr()
    for _ in range(3):
        assert demo_mod._resolve_demo_uid_only() == DEMO_UID
    out = capsys.readouterr().out
    avisos = [r for r in _parse_json_logs(out) if r.get("event_name") == "demo_account_sign_in_methods"]
    assert len(avisos) == 1  # 1 vez por container
    assert avisos[0]["providers"] == ["google.com", "password"]
    assert avisos[0]["has_email"] is True and avisos[0]["has_phone"] is False
    assert email not in out and "@" not in out


def test_conta_limpa_nao_gera_aviso(demo_mod: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(demo_mod, "fb_auth", _FakeAuth(existe=True))
    capsys.readouterr()
    assert demo_mod._resolve_demo_uid_only() == DEMO_UID
    assert "demo_account_sign_in_methods" not in capsys.readouterr().out


# =====================================================================================
# LOG-MIN-01 e CORS-02
# =====================================================================================
def test_log_nunca_leva_o_uid_inteiro(capsys: pytest.CaptureFixture[str]) -> None:
    uid = "OwnerUidExemplo0123456789abc"  # 28 caracteres (exemplo)
    token = sc._current_user_id.set(uid)
    try:
        capsys.readouterr()
        sc._log("WARN", "teste_log_min", error=f"404 users/{uid} not found")
        sc._log("INFO", "teste_log_min_demo", demo_uid=uid)
        sc._log("INFO", "teste_log_min_explicito", user_id=uid)
        out = capsys.readouterr().out
    finally:
        sc._current_user_id.reset(token)

    assert uid not in out
    logs = _parse_json_logs(out)
    assert len(logs) == 3
    for r in logs:
        assert r["uid8"] == uid[:8]
        assert r["uid_hash"] == sc._uid_hash(uid) and len(r["uid_hash"]) == 12
        assert "user_id" not in r
    assert logs[0]["error"] == f"404 users/<{uid[:8]}…> not found"
    assert logs[1]["demo_uid8"] == uid[:8] and "demo_uid" not in logs[1]


def test_log_sem_usuario_nao_inventa_campos(capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    sc._log("INFO", "teste_sem_usuario", reason="x")
    rec = _parse_json_logs(capsys.readouterr().out)[0]
    assert "uid8" not in rec and "uid_hash" not in rec


def test_cors_padrao_sem_localhost() -> None:
    origens = [o.strip() for o in sc.DEFAULT_ALLOWED_ORIGINS.split(",")]
    assert origens == ["https://agrosmart-v5.web.app", "https://agrosmart-v5.firebaseapp.com"]
    assert not any("localhost" in o or "127.0.0.1" in o for o in origens)
