"""SendCommand, CODE-01 onda (b) (v5.42.0). Regras do comando que não falam com a nuvem: prefixos
reservados, conflito de idempotência, trava da válvula, tópicos MQTT e código do passe (RN-003,
RN-005, RN-050).

Cada função tem o MESMO corpo que tinha no arquivo principal até a v5.41.0. O que ela usava
do principal (configuração lida do ambiente, clientes da AWS, outras funções, o log) chega
como parâmetro só-nome (keyword-only), com o mesmo nome, passado pelo invólucro de mesmo
nome no principal. Assim este módulo não guarda estado, não lê o ambiente e não fala com a
rede, e os testes que trocam um nome no principal continuam valendo.
"""
from __future__ import annotations

import datetime
import secrets
from typing import Any, Optional, Tuple


def _has_reserved_client_cmd_prefix(command_id: str, *, RESERVED_CLIENT_CMD_PREFIXES) -> bool:
    """Retorna True se o `command_id` do cliente usar algum prefixo reservado (case-insensitive)."""
    if not isinstance(command_id, str):
        return False
    lowered = command_id.strip().lower()
    return any(lowered.startswith(prefix) for prefix in RESERVED_CLIENT_CMD_PREFIXES)


def _has_idempotency_metadata_conflict(
    action: str,
    existing_cmd: dict[str, Any],
    config_metadata: Optional[dict[str, Any]],
    ota_metadata: Optional[dict[str, Any]],
    *,
    CONFIG_METADATA_KEYS,
) -> Optional[str]:
    """
    Verifica se uma repetição com o mesmo `command_id` alterou os parâmetros de
    `config` (intervalo/limites ADC) ou `ota` (versão/s3_key/sha256).
    """
    if action == "config":
        existing_cfg = existing_cmd.get("config") or {}
        incoming_cfg = config_metadata or {}
        for k in CONFIG_METADATA_KEYS:
            if existing_cfg.get(k) != incoming_cfg.get(k):
                return f"config:{existing_cfg}!={incoming_cfg}"

    elif action == "ota":
        existing_ota = existing_cmd.get("ota") or {}
        incoming_ota = ota_metadata or {}
        for k in ("target_version", "s3_key", "sha256"):
            ex_val = existing_ota.get(k)
            in_val = incoming_ota.get(k)
            if ex_val and in_val and str(ex_val).strip() != str(in_val).strip():
                return f"ota:{existing_ota.get('target_version')}!={incoming_ota.get('target_version')}"

    return None


def _is_valve_lock_still_active(
    state: dict[str, Any],
    now_utc: datetime.datetime,
    *,
    COMMAND_TTL_SECONDS,
    MAX_DURATION_SECONDS,
    STALE_LOCK_GRACE_SEC,
) -> bool:
    """
    A reserva pendente e a abertura confirmada bloqueiam novos comandos ON.
    Caso `reservation_expires_epoch` esteja ausente/inválido num registro legado,
    aplica fallback seguro a partir de `reserved_epoch` para impedir bloqueio infinito.
    """
    if not isinstance(state, dict):
        return False

    now_ts = now_utc.timestamp()

    if state.get("valve_pending") is True and state.get("current_command_id"):
        deadline = state.get("reservation_expires_epoch")
        if isinstance(deadline, (int, float)) and not isinstance(deadline, bool) and deadline > 0:
            return now_ts <= float(deadline)

        reserved_ep = state.get("reserved_epoch")
        if isinstance(reserved_ep, (int, float)) and not isinstance(reserved_ep, bool) and reserved_ep > 0:
            fallback_deadline = (
                float(reserved_ep)
                + COMMAND_TTL_SECONDS
                + MAX_DURATION_SECONDS
                + STALE_LOCK_GRACE_SEC
            )
            return now_ts <= fallback_deadline

        return False

    if state.get("valve_open") is not True:
        return False

    ends_at = state.get("valve_ends_at")
    if not isinstance(ends_at, datetime.datetime):
        return False

    if ends_at.tzinfo is None:
        ends_at = ends_at.replace(tzinfo=datetime.timezone.utc)

    if now_utc > (ends_at + datetime.timedelta(seconds=STALE_LOCK_GRACE_SEC)):
        return False

    return True


def build_topics(device_id: str, *, IOT_TOPIC_PREFIX) -> dict[str, str]:
    """Gera os tópicos MQTT de comando e ACK específicos do dispositivo (uso interno)."""
    base = IOT_TOPIC_PREFIX
    return {
        "command_topic": f"{base}/{device_id}/command",
        "ack_topic": f"{base}/{device_id}/ack",
    }


def _generate_high_entropy_demo_code(*, DEMO_CODE_ALPHABET) -> Tuple[str, str]:
    """Gera código criptograficamente seguro (`AGRO-XXXX-XXXX`) via módulo `secrets`."""
    part1 = "".join(secrets.choice(DEMO_CODE_ALPHABET) for _ in range(4))
    part2 = "".join(secrets.choice(DEMO_CODE_ALPHABET) for _ in range(4))
    return f"AGRO-{part1}-{part2}", f"AGRO-****-{part2}"
