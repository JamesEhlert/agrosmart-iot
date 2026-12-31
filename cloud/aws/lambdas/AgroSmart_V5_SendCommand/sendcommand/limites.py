"""SendCommand, CODE-01 onda (b) (v5.42.0). Limites de pedidos: janelas por pessoa e por estação,
tentativas de resgate por IP, cotas do convidado e balde de LIGAR da estação (RN-006, RN-007,
RN-051, RN-052).

Cada função tem o MESMO corpo que tinha no arquivo principal até a v5.41.0. O que ela usava
do principal (configuração lida do ambiente, clientes da AWS, outras funções, o log) chega
como parâmetro só-nome (keyword-only), com o mesmo nome, passado pelo invólucro de mesmo
nome no principal. Assim este módulo não guarda estado, não lê o ambiente e não fala com a
rede, e os testes que trocam um nome no principal continuam valendo.
"""
from __future__ import annotations

import time
from typing import Any, Optional, Tuple

from sendcommand.regras import _safe_nonneg_int
from sendcommand.requisicao import _hash_rate_subject


def _evaluate_demo_on_limits(
    auth_data: dict[str, Any],
    duration: int,
    now_epoch: int,
    *,
    DEMO_MAX_ON_DURATION_SEC,
    DEMO_MAX_ON_SECONDS_PER_SESSION,
    DEMO_ON_COOLDOWN_SEC,
) -> Tuple[bool, Optional[str], Optional[int]]:
    """
    Avalia os limites físicos e de cota da sessão Demo para `action="on"` (A2).
    Retorna `(ok, reason, retry_after)`:
      - `demo_duration_limit`: duração excede `DEMO_MAX_ON_DURATION_SEC` (HTTP 403);
      - `demo_cooldown`: intervalo desde último ON menor que `DEMO_ON_COOLDOWN_SEC`
        (HTTP 429; padrão 60 s no código, em produção vale `DEMO_ON_COOLDOWN_SEC=15` via env);
      - `demo_quota_exhausted`: soma `demo_on_seconds_used + duration` excede
        `DEMO_MAX_ON_SECONDS_PER_SESSION` (HTTP 403).
    """
    safe_auth = auth_data if isinstance(auth_data, dict) else {}

    if duration > DEMO_MAX_ON_DURATION_SEC:
        return (False, "demo_duration_limit", None)

    last_on_epoch = _safe_nonneg_int(safe_auth.get("demo_last_on_epoch"), 0)
    if last_on_epoch > 0 and DEMO_ON_COOLDOWN_SEC > 0:
        unlock_epoch = last_on_epoch + DEMO_ON_COOLDOWN_SEC
        if now_epoch < unlock_epoch:
            retry_after = max(1, unlock_epoch - now_epoch)
            return (False, "demo_cooldown", retry_after)

    used_seconds = _safe_nonneg_int(safe_auth.get("demo_on_seconds_used"), 0)
    if (used_seconds + duration) > DEMO_MAX_ON_SECONDS_PER_SESSION:
        return (False, "demo_quota_exhausted", None)

    return (True, None, None)


def _evaluate_device_on_bucket(
    guard: Any,
    now_ms: int,
    burst: Optional[int] = None,
    refill_sec: Optional[int] = None,
    *,
    DEVICE_GUARD_MAX_SKEW_MS,
    DEVICE_ON_BURST,
    DEVICE_ON_REFILL_SEC,
) -> Tuple[bool, int, Optional[dict[str, Any]]]:
    """
    Balde de créditos (em ms) para LIGAR por estação (v5.37.0, Fase 4.0-E E1).
    Cada LIGAR custa `refill_ms`; o crédito recarrega 1 ms por ms até `burst * refill_ms`.
    Retorna `(ok, retry_after_sec, novo_guard)`; `novo_guard` só vem quando ok.
    Estado ausente, corrompido ou com relógio muito no futuro = balde cheio (fail-open
    controlado: o firmware 5.26.0 mantém o mesmo limite como segunda barreira).
    """
    b = DEVICE_ON_BURST if burst is None else int(burst)
    r = DEVICE_ON_REFILL_SEC if refill_sec is None else int(refill_sec)
    if b <= 0 or r <= 0:
        return (True, 0, None)
    refill_ms = r * 1000
    cap_ms = b * refill_ms
    g = guard if isinstance(guard, dict) else {}
    last_ms = _safe_nonneg_int(g.get("updated_ms"), 0)
    credit = _safe_nonneg_int(g.get("on_credit_ms"), cap_ms)
    if last_ms <= 0 or last_ms > now_ms + DEVICE_GUARD_MAX_SKEW_MS:
        credit = cap_ms
    else:
        credit = min(cap_ms, min(credit, cap_ms) + max(0, now_ms - last_ms))
    if credit < refill_ms:
        retry_sec = max(1, -(-(refill_ms - credit) // 1000))
        return (False, int(retry_sec), None)
    return (True, 0, {"on_credit_ms": int(credit - refill_ms), "updated_ms": int(now_ms), "schema": 1})


def _next_claim_failure_state(
    auth_data: dict[str, Any],
    now: int,
    *,
    DEMO_FAIL_WINDOW_SEC,
    DEMO_LOCK_SEC,
    MAX_DEMO_FAILED_ATTEMPTS,
) -> dict[str, Any]:
    """
    Calcula o próximo estado de falhas do resgate em janela FIXA (`DEMO_FAIL_WINDOW_SEC`),
    sem destruir o passe (M1b). Ao atingir `MAX_DEMO_FAILED_ATTEMPTS`, ativa
    `locked_until_epoch = now + DEMO_LOCK_SEC` e zera o contador de falhas.
    """
    safe_auth = auth_data if isinstance(auth_data, dict) else {}
    window_start = _safe_nonneg_int(safe_auth.get("fail_window_start_epoch"), 0)
    prev_attempts = _safe_nonneg_int(safe_auth.get("failed_attempts"), 0)

    within_fixed_window = window_start > 0 and (now - window_start) < DEMO_FAIL_WINDOW_SEC
    if within_fixed_window:
        effective_window_start = window_start
        next_attempts = prev_attempts + 1
    else:
        effective_window_start = now
        next_attempts = 1

    if next_attempts >= MAX_DEMO_FAILED_ATTEMPTS:
        return {
            "fail_window_start_epoch": 0,
            "failed_attempts": 0,
            "locked_until_epoch": now + DEMO_LOCK_SEC,
            "last_failed_epoch": now,
        }

    return {
        "fail_window_start_epoch": effective_window_start,
        "failed_attempts": next_attempts,
        "locked_until_epoch": 0,
        "last_failed_epoch": now,
    }


def _purge_expired_ip_trackers(now_m: float, *, _ip_claim_attempt_tracker) -> None:
    """Remove entradas de IPs com timestamps expirados (> 60 s da janela de IP) para evitar memory leak."""
    for ip_key in list(_ip_claim_attempt_tracker.keys()):
        valid_ts = [t for t in _ip_claim_attempt_tracker.get(ip_key, []) if (now_m - t) < 60.0]
        if valid_ts:
            _ip_claim_attempt_tracker[ip_key] = valid_ts
        else:
            _ip_claim_attempt_tracker.pop(ip_key, None)


def _consume_ram_ip_claim_attempt(
    ip_hash: str,
    *,
    MAX_IP_CLAIM_ATTEMPTS_PER_MIN,
    MAX_TRACKED_IPS,
    _ip_claim_attempt_tracker,
    _purge_expired_ip_trackers,
) -> bool:
    """Limitador local em RAM com janela deslizante de 60 s por minuto de IP (fallback do DynamoDB)."""
    now_m = time.monotonic()
    if len(_ip_claim_attempt_tracker) >= MAX_TRACKED_IPS:
        _purge_expired_ip_trackers(now_m)
    if len(_ip_claim_attempt_tracker) >= MAX_TRACKED_IPS and ip_hash not in _ip_claim_attempt_tracker:
        oldest_ip = next(iter(_ip_claim_attempt_tracker))
        _ip_claim_attempt_tracker.pop(oldest_ip, None)

    recent = [t for t in _ip_claim_attempt_tracker.get(ip_hash, []) if (now_m - t) < 60.0]
    if len(recent) >= MAX_IP_CLAIM_ATTEMPTS_PER_MIN:
        _ip_claim_attempt_tracker[ip_hash] = recent
        return False

    recent.append(now_m)
    _ip_claim_attempt_tracker[ip_hash] = recent
    return True


def _consume_ip_claim_attempt(
    source_ip: str,
    *,
    ClientError,
    MAX_IP_CLAIM_ATTEMPTS_PER_MIN,
    RATE_LIMIT_TABLE,
    _consume_ram_ip_claim_attempt,
    _hash_ip,
    _log,
    ddb_client,
) -> bool:
    """
    Consome atomicamente 1 tentativa do orçamento por minuto do IP no DynamoDB (M1a):
      - `UpdateItem` com `ConditionExpression` garantindo limite estrito sob concorrência;
      - `ConditionalCheckFailedException` -> `False` (orçamento esgotado -> HTTP 429);
      - Qualquer outro erro do DynamoDB (ou tabela não configurada) -> fallback para
        limitador deslizante em RAM (janela de 60 s por minuto de IP) com log `WARN`.
    """
    ip_hash = _hash_ip(source_ip)

    if not RATE_LIMIT_TABLE:
        _log("WARN", "demo_rate_limit_fallback_ram", reason="rate_limit_table_unconfigured", ip_hash=ip_hash)
        return _consume_ram_ip_claim_attempt(ip_hash)

    now_epoch = int(time.time())
    bucket = now_epoch // 60
    rl_key = f"claim_ip:{ip_hash}:{bucket}"
    ttl_epoch = (bucket + 2) * 60

    try:
        ddb_client.update_item(
            TableName=RATE_LIMIT_TABLE,
            Key={"rl_key": {"S": rl_key}},
            UpdateExpression=(
                "ADD attempt_count :one "
                "SET expires_at = if_not_exists(expires_at, :exp), last_attempt_epoch = :now"
            ),
            ConditionExpression="attribute_not_exists(attempt_count) OR attempt_count < :max",
            ExpressionAttributeValues={
                ":one": {"N": "1"},
                ":max": {"N": str(MAX_IP_CLAIM_ATTEMPTS_PER_MIN)},
                ":exp": {"N": str(ttl_epoch)},
                ":now": {"N": str(now_epoch)},
            },
        )
        return True
    except ClientError as exc:
        err_code = exc.response.get("Error", {}).get("Code", "")
        if err_code == "ConditionalCheckFailedException":
            return False
        _log(
            "WARN",
            "demo_rate_limit_fallback_ram",
            reason="dynamodb_client_error",
            error_code=err_code or "unknown",
            ip_hash=ip_hash,
        )
        return _consume_ram_ip_claim_attempt(ip_hash)
    except Exception as exc:
        _log(
            "WARN",
            "demo_rate_limit_fallback_ram",
            reason="dynamodb_unexpected_error",
            error_type=type(exc).__name__,
            ip_hash=ip_hash,
        )
        return _consume_ram_ip_claim_attempt(ip_hash)


def _rate_window(now_epoch: int, *, CMD_RATE_WINDOW_SEC) -> Tuple[int, int]:
    """Janela fixa de `CMD_RATE_WINDOW_SEC`: devolve (número da janela, segundos até a próxima)."""
    window = now_epoch // CMD_RATE_WINDOW_SEC
    retry_after = CMD_RATE_WINDOW_SEC - (now_epoch % CMD_RATE_WINDOW_SEC)
    return window, max(1, int(retry_after))


def _consume_ram_rate_window(
    rl_key: str,
    window: int,
    max_count: int,
    *,
    MAX_TRACKED_RATE_KEYS,
    _ram_rate_windows,
) -> bool:
    """Plano B em RAM (por container) para `_consume_rate_window` quando o DynamoDB falha."""
    if len(_ram_rate_windows) >= MAX_TRACKED_RATE_KEYS:
        for k in [k for k, v in _ram_rate_windows.items() if v[0] < window]:
            _ram_rate_windows.pop(k, None)
        while len(_ram_rate_windows) >= MAX_TRACKED_RATE_KEYS:
            _ram_rate_windows.pop(next(iter(_ram_rate_windows)), None)
    w, n = _ram_rate_windows.get(rl_key, (window, 0))
    if w != window:
        n = 0
    if n >= max_count:
        _ram_rate_windows[rl_key] = (window, n)
        return False
    _ram_rate_windows[rl_key] = (window, n + 1)
    return True


def _consume_rate_window(
    prefix: str,
    subject: str,
    max_count: int,
    now_epoch: int,
    *,
    CMD_RATE_WINDOW_SEC,
    ClientError,
    RATE_LIMIT_TABLE,
    _consume_ram_rate_window,
    _log,
    _rate_window,
    ddb_client,
) -> Tuple[bool, int]:
    """
    v5.40.0 (API-01 / API-04): consome 1 unidade da janela de 60 s de `prefix:subject`.
      - `UpdateItem` com `ConditionExpression` (atômico sob concorrência), TTL `expires_at`;
      - `ConditionalCheckFailedException` -> (False, segundos até a próxima janela);
      - outro erro do DynamoDB (ou tabela não configurada) -> limitador em RAM, log WARN.
    `max_count <= 0` desliga (sempre permite, sem tocar no DynamoDB).
    """
    window, retry_after = _rate_window(now_epoch)
    if max_count <= 0:
        return True, retry_after
    rl_key = f"{prefix}:{subject}:{window}"
    if not RATE_LIMIT_TABLE:
        _log("WARN", "cmd_rate_limit_fallback_ram", reason="rate_limit_table_unconfigured", kind=prefix)
        return _consume_ram_rate_window(rl_key, window, max_count), retry_after
    ttl_epoch = (window + 2) * CMD_RATE_WINDOW_SEC
    try:
        ddb_client.update_item(
            TableName=RATE_LIMIT_TABLE,
            Key={"rl_key": {"S": rl_key}},
            UpdateExpression=(
                "ADD attempt_count :one "
                "SET expires_at = if_not_exists(expires_at, :exp), last_attempt_epoch = :now"
            ),
            ConditionExpression="attribute_not_exists(attempt_count) OR attempt_count < :max",
            ExpressionAttributeValues={
                ":one": {"N": "1"},
                ":max": {"N": str(int(max_count))},
                ":exp": {"N": str(ttl_epoch)},
                ":now": {"N": str(int(now_epoch))},
            },
        )
        return True, retry_after
    except ClientError as exc:
        err_code = exc.response.get("Error", {}).get("Code", "") if hasattr(exc, "response") else ""
        if err_code == "ConditionalCheckFailedException":
            return False, retry_after
        _log("WARN", "cmd_rate_limit_fallback_ram", reason="dynamodb_client_error",
             error_code=err_code or "unknown", kind=prefix)
        return _consume_ram_rate_window(rl_key, window, max_count), retry_after
    except Exception as exc:
        _log("WARN", "cmd_rate_limit_fallback_ram", reason="dynamodb_unexpected_error",
             error_type=type(exc).__name__, kind=prefix)
        return _consume_ram_rate_window(rl_key, window, max_count), retry_after


def _user_command_limit(
    action: str,
    is_demo: bool,
    *,
    USER_CMD_PER_MIN_DEMO,
    USER_CMD_PER_MIN_OWNER,
    USER_OFF_FLOOD_FACTOR,
) -> int:
    """Teto da janela para este pedido. DESLIGAR só é barrado em inundação (fator × limite)."""
    base = USER_CMD_PER_MIN_DEMO if is_demo else USER_CMD_PER_MIN_OWNER
    if base <= 0:
        return 0
    if action == "off":
        return base * USER_OFF_FLOOD_FACTOR
    return base


def _check_command_rate_limits(
    user_id: str,
    device_id: str,
    action: str,
    is_demo: bool,
    now_epoch: Optional[int] = None,
    *,
    DEVICE_CONFIG_PER_MIN,
    _consume_rate_window,
    _user_command_limit,
) -> Optional[Tuple[str, int]]:
    """
    v5.40.0: aplica API-01 (por usuário) e API-04 (`config` por estação), nesta ordem.
    Devolve None se pode seguir, ou (reason, retry_after_sec) para responder HTTP 429.
    """
    now_epoch = int(time.time()) if now_epoch is None else int(now_epoch)
    user_max = _user_command_limit(action, is_demo)
    ok, retry_after = _consume_rate_window("cmd_user", _hash_rate_subject(user_id), user_max, now_epoch)
    if not ok:
        return "user_rate_limited", retry_after
    # v5.48.0 (CMD-CFG-RL-PREAUTH-01): o convidado nunca pode `config` (a transação recusa com 403), então
    # o pedido dele não gasta o limite da ESTAÇÃO; antes, 6 recusas dele deixavam o titular com 429.
    if action == "config" and not is_demo:
        ok, retry_after = _consume_rate_window("cfg_dev", device_id, DEVICE_CONFIG_PER_MIN, now_epoch)
        if not ok:
            return "config_rate_limited", retry_after
    return None
