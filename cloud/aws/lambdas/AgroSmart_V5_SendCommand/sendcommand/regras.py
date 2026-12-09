"""
AgroSmart V5 — SendCommand — `sendcommand/regras.py`

Regras puras de identidade e autoria (sem rede, sem estado global): rota de resgate,
*hash* da sessão do convidado, autoria de `command_id` e trava de tentativas de resgate.

CODE-01 onda (a), SendCommand v5.41.0 (2026-12-09): funções movidas, sem mudar uma linha, do arquivo único
`lambda_function.py` (v5.40.0). O módulo principal as reexporta com o mesmo nome, então quem as
chama (inclusive os testes) não muda. Regra deste pacote: nada aqui lê variável global do módulo
principal nem fala com a rede.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any, Optional


def _safe_demo_sid_prefix(demo_sid: Optional[str]) -> Optional[str]:
    """Retorna hash truncado (`h:<sha256[:8]>`) do `demo_sid` para correlação segura em log."""
    if not isinstance(demo_sid, str):
        return None
    clean = demo_sid.strip()
    if not clean:
        return None
    return "h:" + hashlib.sha256(clean.encode("utf-8")).hexdigest()[:8]


def _is_demo_claim_route(event: Any) -> bool:
    """
    Identifica requisições destinadas à rota dedicada `POST /demo/claim` por
    `event["resource"]` ou, na falta dele, por `event["requestContext"]["resourcePath"]`.
    """
    if not isinstance(event, dict):
        return False
    resource = event.get("resource")
    if isinstance(resource, str) and resource.strip():
        return resource.strip() == "/demo/claim"
    rc = event.get("requestContext")
    if isinstance(rc, dict):
        res_path = rc.get("resourcePath")
        if isinstance(res_path, str) and res_path.strip():
            return res_path.strip() == "/demo/claim"
    return False


def _safe_nonneg_int(raw_val: Any, default: int = 0) -> int:
    """Converte um valor armazenado em inteiro não-negativo de forma segura."""
    if raw_val is None or isinstance(raw_val, bool):
        return default
    try:
        val = int(raw_val)
        return val if val >= 0 else default
    except (TypeError, ValueError):
        return default


def _hash_demo_sid(demo_sid: str) -> str:
    """Retorna o resumo SHA-256 truncado (16 chars hex) do identificador de sessão Demo."""
    return hashlib.sha256(demo_sid.encode("utf-8")).hexdigest()[:16]


def _derive_demo_command_id(demo_sid: str, device_id: str, client_key: str) -> str:
    """
    Deriva determinística e exclusivamente no servidor o `command_id` para chamadas Demo:
    `demo-<sha256(demo_sid:device_id:client_key)[:24]>` (29 chars <= 47).
    """
    raw = f"{demo_sid}:{device_id}:{client_key}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()[:24]
    return f"demo-{digest}"


def _build_requested_by(
    user_id: Optional[str],
    is_demo: bool,
    demo_sid: str = "",
) -> Optional[dict[str, Any]]:
    """Constrói o objeto canônico `requested_by` gravado no documento do comando."""
    if not user_id:
        return None
    if is_demo:
        return {
            "user_id": user_id,
            "kind": "demo",
            "demo_sid_hash": _hash_demo_sid(demo_sid),
        }
    return {
        "user_id": user_id,
        "kind": "owner",
    }


def _is_same_command_author(
    existing_cmd: dict[str, Any],
    caller_uid: Optional[str],
    caller_is_demo: bool,
    caller_demo_sid: str = "",
) -> bool:
    """
    Verifica autoria de um comando já existente (A1):
      - Exige `requested_by` preenchido (legados sem `requested_by` falham de propósito);
      - Exige `requested_by.user_id == caller_uid`;
      - Para Demo, exige também que `requested_by.demo_sid_hash` coincida com o hash
        da sessão Demo atual;
      - Para Titular, impede colisão com comandos marcados como `kind == "demo"`.
    """
    if not isinstance(existing_cmd, dict) or not caller_uid:
        return False

    req_by = existing_cmd.get("requested_by")
    if not isinstance(req_by, dict):
        return False

    stored_uid = req_by.get("user_id")
    if not isinstance(stored_uid, str) or not stored_uid.strip():
        return False

    if not hmac.compare_digest(stored_uid.strip(), caller_uid.strip()):
        return False

    stored_kind = str(req_by.get("kind") or "").strip().lower()
    if caller_is_demo:
        if stored_kind and stored_kind != "demo":
            return False
        stored_sid_hash = req_by.get("demo_sid_hash")
        if (
            not isinstance(stored_sid_hash, str)
            or not stored_sid_hash.strip()
            or not caller_demo_sid
        ):
            return False
        expected_sid_hash = _hash_demo_sid(caller_demo_sid)
        return hmac.compare_digest(stored_sid_hash.strip().lower(), expected_sid_hash)

    if stored_kind == "demo":
        return False

    return True


def _evaluate_claim_lock(auth_data: dict[str, Any], now: int) -> bool:
    """Retorna True enquanto o passe estiver sob bloqueio temporário (`now < locked_until_epoch`)."""
    if not isinstance(auth_data, dict):
        return False
    locked_until = _safe_nonneg_int(auth_data.get("locked_until_epoch"), 0)
    return locked_until > 0 and now < locked_until
