"""
AgroSmart V5 — SendCommand — `sendcommand/requisicao.py`

Leitura do evento HTTP do API Gateway (método, cabeçalhos, IP de origem), *hashes* de
identificadores para limites e conversões de parâmetros. Sem rede, sem estado global.

CODE-01 onda (a), SendCommand v5.41.0 (2026-12-09): funções movidas, sem mudar uma linha, do arquivo único
`lambda_function.py` (v5.40.0). O módulo principal as reexporta com o mesmo nome, então quem as
chama (inclusive os testes) não muda. Regra deste pacote: nada aqui lê variável global do módulo
principal nem fala com a rede.

v5.43.0 (P-04): `_hash_ip` vira `_sha256_ip` (plano B) e entra `_hmac_ip`, que recebe a chave por parâmetro.
O `_hash_ip` passou para o arquivo principal, que é quem lê a chave do SSM.

v5.45.0 (ERR-LEAK-01): entra `_safe_error_code(exc)`, o código do erro que pode ir para o Firestore.
"""

from __future__ import annotations

import hashlib
import hmac
import math
from typing import Any


def _get_http_method(event: dict[str, Any]) -> str:
    """Extrai o método HTTP tanto de eventos REST API v1 quanto HTTP API v2."""
    if isinstance(event, dict) and "httpMethod" in event:
        return event["httpMethod"] or ""
    rc = (event or {}).get("requestContext", {}) if isinstance((event or {}).get("requestContext", {}), dict) else {}
    http = (rc.get("http", {}) if isinstance(rc, dict) else {}) or {}
    return http.get("method", "") or ""


def _get_headers(event: dict[str, Any]) -> dict[str, str]:
    """Normaliza todos os cabeçalhos HTTP para chaves em letras minúsculas."""
    headers = (event or {}).get("headers", {}) if isinstance(event, dict) else {}
    if not isinstance(headers, dict):
        return {}
    return {
        k.lower(): v
        for k, v in headers.items()
        if isinstance(k, str) and isinstance(v, str)
    }


def _extract_source_ip(event: dict[str, Any]) -> str:
    """
    Extrai o endereço IP do cliente exclusivamente do `requestContext` autoritativo
    do Amazon API Gateway (REST v1 `identity.sourceIp` ou HTTP v2 `http.sourceIp`).
    """
    if not isinstance(event, dict):
        return "unknown"
    rc = event.get("requestContext")
    if isinstance(rc, dict):
        ident = rc.get("identity")
        if isinstance(ident, dict) and isinstance(ident.get("sourceIp"), str):
            ip = ident["sourceIp"].strip()
            if ip:
                return ip
        http_blk = rc.get("http")
        if isinstance(http_blk, dict) and isinstance(http_blk.get("sourceIp"), str):
            ip = http_blk["sourceIp"].strip()
            if ip:
                return ip
    return "unknown"


def _sha256_ip(source_ip: str) -> str:
    """SHA-256 truncado do IP. Até a v5.42.0 era o pseudônimo do IP (`_hash_ip`); desde a v5.43.0 é só o
    plano B quando a chave do HMAC não está disponível. Sozinho é reversível: o IPv4 tem só 2^32 valores (P-04)."""
    return hashlib.sha256(source_ip.encode("utf-8")).hexdigest()[:24]


def _hmac_ip(source_ip: str, chave: bytes) -> str:
    """HMAC-SHA256 do IP com chave secreta, truncado em 24 hex como antes (P-04, v5.43.0). Sem a chave,
    ninguém refaz o pseudônimo de um IP: testar os 2^32 endereços não adianta."""
    return hmac.new(chave, source_ip.encode("utf-8"), hashlib.sha256).hexdigest()[:24]


def _safe_error_code(exc: BaseException) -> str:
    """Código curto e estável de uma exceção, seguro para gravar no Firestore (ERR-LEAK-01, v5.45.0).

    Nunca usa o texto da exceção: mensagens do boto3/botocore podem trazer o endereço do IoT Core,
    ARNs ou o número da conta, e o documento do comando é lido pelo site (inclusive pelo convidado).
    Devolve só o nome da classe e, num `ClientError`, o código da AWS: ex. `ClientError:ForbiddenException`
    ou `EndpointConnectionError`. O texto completo continua só no log (CloudWatch, 30 dias).
    """
    permitidos = "_.-"
    nome = type(exc).__name__ if isinstance(exc, BaseException) else ""
    nome = "".join(c for c in nome if c.isascii() and (c.isalnum() or c in permitidos))[:48] or "Erro"
    codigo = ""
    resposta = getattr(exc, "response", None)
    if isinstance(resposta, dict) and isinstance(resposta.get("Error"), dict):
        codigo = str(resposta["Error"].get("Code") or "")
    codigo = "".join(c for c in codigo if c.isascii() and (c.isalnum() or c in permitidos))[:48]
    return f"{nome}:{codigo}" if codigo else nome


def _publish_rejected_aws_codes() -> frozenset[str]:
    """v5.48.0 (CMD-PUBFAIL-LOCK-01): respostas em que a AWS RECUSOU o pedido de publicação, ou seja, o
    comando com certeza não saiu da nuvem. Erro interno e tempo esgotado ficam de fora (entrega incerta).
    Mesma lista do agendador 5.35.0 (modelo `iot-data` do botocore)."""
    return frozenset({
        "ForbiddenException",
        "AccessDeniedException",
        "UnauthorizedException",
        "InvalidRequestException",
        "MethodNotAllowedException",
        "ThrottlingException",
    })


def _publish_was_rejected(error_code: Any) -> bool:
    """True quando o código (de `_safe_error_code`, ex. `ClientError:ForbiddenException`) é uma recusa certa."""
    partes = str(error_code or "").split(":", 1)
    return len(partes) == 2 and partes[1] in _publish_rejected_aws_codes()


def _publish_error_is_transient(error_code: Any) -> bool:
    """v5.48.0 (ERR-CLASS-01): True quando o código de `_safe_error_code` indica falha passageira do IoT
    Core ou da rede (o cliente pode tentar de novo)."""
    partes = str(error_code or "").split(":", 1)
    if len(partes) == 2:
        return partes[1] in ("ThrottlingException", "InternalFailureException", "ServiceUnavailableException")
    return partes[0] in ("EndpointConnectionError", "ConnectTimeoutError", "ReadTimeoutError", "ConnectionClosedError")


def _is_dependency_error(exc: BaseException) -> bool:
    """v5.48.0 (ERR-CLASS-01): True quando a exceção veio do Firestore/Google (serviço fora, prazo, limite),
    não do nosso código. A conferência é pelo módulo e pelo nome da classe, sem importar a biblioteca aqui."""
    tipo = type(exc)
    modulo = str(getattr(tipo, "__module__", "") or "")
    return modulo.startswith(("google.", "grpc")) or tipo.__name__ in (
        "ServiceUnavailable", "DeadlineExceeded", "InternalServerError", "Aborted", "ResourceExhausted",
        "Unavailable", "RetryError", "GatewayTimeout", "BadGateway", "TooManyRequests", "Cancelled", "Unknown",
        "TransportError", "DefaultCredentialsError", "RefreshError",
    )


def _is_firestore_reserved_id(doc_id: Any) -> bool:
    """True para `__x__`: o Firestore reserva nomes de documento que começam e terminam com dois sublinhados."""
    texto = str(doc_id or "")
    return len(texto) >= 4 and texto.startswith("__") and texto.endswith("__")


def _hash_rate_subject(raw: str) -> str:
    """Identificador estável e curto para a chave do limite (nunca grava o UID por inteiro)."""
    return hashlib.sha256(str(raw).encode("utf-8")).hexdigest()[:16]


def _rate_limited_message(reason: str, retry_sec: int, is_demo: bool) -> str:
    if reason == "config_rate_limited":
        return (f"Muitos ajustes seguidos nesta estação. Aguarde {retry_sec} s para o próximo ajuste.")
    prefix = "Modo Usuário Teste: " if is_demo else ""
    return f"{prefix}Muitos pedidos em pouco tempo. Aguarde {retry_sec} s e tente de novo."


def parse_int(value: Any, default: int = 0) -> int:
    """Converte um valor para inteiro rejeitando booleanos ou decimais fracionários."""
    if value is None:
        return default
    if isinstance(value, bool):
        raise ValueError("Valor inválido (bool não permitido para inteiros)")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError("Valor decimal não permitido onde inteiro é esperado")
        return int(value)
    if isinstance(value, str):
        v = value.strip()
        if v == "":
            return default
        try:
            f_val = float(v)
            if not math.isfinite(f_val) or not f_val.is_integer():
                raise ValueError("Valor decimal não permitido onde inteiro é esperado")
            return int(f_val)
        except ValueError:
            pass
    raise ValueError("Valor inválido para número inteiro")


def _command_id_from_idempotency_key(device_id: str, key: str) -> str:
    """Gera um `command_id` determinístico a partir do cabeçalho `Idempotency-Key`."""
    raw = f"{device_id}:{key}".encode("utf-8")
    h = hashlib.sha1(raw).hexdigest()[:16]
    return f"man-{h}"
