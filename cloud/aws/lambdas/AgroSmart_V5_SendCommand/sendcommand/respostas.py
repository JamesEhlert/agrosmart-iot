"""SendCommand, CODE-01 onda (b) (v5.42.0). Resposta HTTP: CORS por lista de origens, corpo JSON
padronizado e leitura do corpo do pedido (RN-010).

Cada função tem o MESMO corpo que tinha no arquivo principal até a v5.41.0. O que ela usava
do principal (configuração lida do ambiente, clientes da AWS, outras funções, o log) chega
como parâmetro só-nome (keyword-only), com o mesmo nome, passado pelo invólucro de mesmo
nome no principal. Assim este módulo não guarda estado, não lê o ambiente e não fala com a
rede, e os testes que trocam um nome no principal continuam valendo.
"""
from __future__ import annotations

import base64
import json
from typing import Any, Optional

from sendcommand.requisicao import _get_headers


def _resolve_cors_origin(
    event: Optional[dict[str, Any]] = None,
    *,
    ALLOWED_ORIGINS_RAW,
) -> Optional[str]:
    """
    Resolve o cabeçalho Access-Control-Allow-Origin com whitelist estrita (F3.4):
      - Se `Origin` estiver presente e constar na allowlist, devolve essa origem;
      - Se `Origin` estiver presente e NÃO constar na allowlist, retorna `None`;
      - Se não houver header `Origin`, devolve `allowed[0]`.
    """
    # CORS-01 (v5.44.0): o curinga "*" nunca é devolvido, mesmo se a configuração mudar em tempo de execução.
    allowed = [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",") if o.strip() and o.strip() != "*"]
    if not allowed:
        return None
    if not event:
        return allowed[0]
    req_origin = _get_headers(event).get("origin", "").strip()
    if not req_origin:
        return allowed[0]
    if req_origin in allowed:
        return req_origin
    return None


def _build_cors_headers(
    event: Optional[dict[str, Any]] = None,
    extra_headers: Optional[dict[str, str]] = None,
    *,
    _resolve_cors_origin,
) -> dict[str, str]:
    """Monta os cabeçalhos HTTP e CORS padronizados com base na allowlist."""
    cors_origin = _resolve_cors_origin(event)
    headers_out: dict[str, str] = {
        "Content-Type": "application/json",
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, Authorization, Idempotency-Key, X-Idempotency-Key, X-Firebase-AppCheck",
        "Access-Control-Expose-Headers": "Retry-After",
        "Vary": "Origin",
    }
    if cors_origin:
        headers_out["Access-Control-Allow-Origin"] = cors_origin
    if extra_headers:
        headers_out.update(extra_headers)
    return headers_out


def build_response(
    status_code: int,
    body: dict[str, Any],
    event: Optional[dict[str, Any]] = None,
    extra_headers: Optional[dict[str, str]] = None,
    *,
    _build_cors_headers,
    _log,
) -> dict[str, Any]:
    """Constrói resposta HTTP padronizada para o API Gateway com cabeçalhos CORS seguros."""
    if status_code >= 400 and isinstance(body, dict):
        if "message" in body and "error" not in body:
            body["error"] = body["message"]
        elif "error" in body and "message" not in body:
            body["message"] = body["error"]

    headers_out = _build_cors_headers(event, extra_headers)

    _log(
        "DEBUG",
        "http_response_built",
        status_code=status_code,
        cors_origin=headers_out.get("Access-Control-Allow-Origin"),
        response_keys=list(body.keys()) if isinstance(body, dict) else [],
    )

    return {
        "statusCode": status_code,
        "headers": headers_out,
        "body": json.dumps(body, ensure_ascii=False),
    }


def parse_json_body(event: dict[str, Any], *, MAX_BODY_BYTES) -> dict[str, Any]:
    """
    Decodifica e valida o corpo JSON da requisição HTTP com limite estrito de bytes UTF-8.
    Em eventos HTTP (`requestContext`, `httpMethod` ou `resource`), `body` ausente ou
    `None` lança `ValueError("Body vazio")` (B1). Invocações diretas (ex.: CloudShell)
    continuam retornando o dicionário do evento.
    """
    if not isinstance(event, dict):
        raise ValueError("Evento de entrada não é um dicionário")

    is_http_event = ("requestContext" in event) or ("httpMethod" in event) or ("resource" in event)

    if "body" not in event or event["body"] is None:
        if is_http_event:
            raise ValueError("Body vazio")
        return event

    raw = event["body"]
    if isinstance(raw, dict):
        return raw

    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Body vazio")

    if len(raw.encode("utf-8", errors="replace")) > MAX_BODY_BYTES * 2:
        raise ValueError(f"Payload excede o limite máximo permitido ({MAX_BODY_BYTES} bytes)")

    is_b64 = bool(event.get("isBase64Encoded") is True)
    if is_b64:
        try:
            decoded_bytes = base64.b64decode(raw)
        except Exception:
            raise ValueError("Falha ao decodificar Base64 do body")
        if len(decoded_bytes) > MAX_BODY_BYTES:
            raise ValueError(f"Payload excede o limite máximo permitido ({MAX_BODY_BYTES} bytes)")
        raw = decoded_bytes.decode("utf-8", errors="replace")
    else:
        if len(raw.encode("utf-8", errors="replace")) > MAX_BODY_BYTES:
            raise ValueError(f"Payload excede o limite máximo permitido ({MAX_BODY_BYTES} bytes)")

    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Body JSON deve ser um objeto")
        return parsed
    except json.JSONDecodeError:
        raise ValueError("Body não é um JSON válido")
    except RecursionError:
        # v5.48.0 (JSON-DEPTH-01): milhares de níveis de `[` ou `{` estouram a pilha do analisador.
        # É entrada inválida (400), não erro do servidor (500).
        raise ValueError("Body não é um JSON válido")
