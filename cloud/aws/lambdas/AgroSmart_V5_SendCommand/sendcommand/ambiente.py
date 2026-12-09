"""
AgroSmart V5 — SendCommand — `sendcommand/ambiente.py`

Leitura defensiva de variáveis de ambiente (inteiros com faixa e flags booleanas).

CODE-01 onda (a), SendCommand v5.41.0 (2026-12-09): funções movidas, sem mudar uma linha, do arquivo único
`lambda_function.py` (v5.40.0). O módulo principal as reexporta com o mesmo nome, então quem as
chama (inclusive os testes) não muda. Regra deste pacote: nada aqui lê variável global do módulo
principal nem fala com a rede.
"""

from __future__ import annotations

import os
from typing import Optional


def _env_int(
    name: str,
    default: int,
    *,
    min_val: Optional[int] = None,
    max_val: Optional[int] = None,
    clamp_max: bool = True,
) -> int:
    """
    Lê variável de ambiente inteira com fallback seguro para valores inválidos ou abaixo
    de `min_val`. Acima de `max_val`, prende em `max_val` quando `clamp_max=True` ou
    retorna `default` quando `clamp_max=False`.
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        parsed = int(raw.strip())
    except (TypeError, ValueError):
        return default
    if min_val is not None and parsed < min_val:
        return default
    if max_val is not None and parsed > max_val:
        return max_val if clamp_max else default
    return parsed


def _env_flag_default_true(name: str) -> bool:
    """
    Lê flag booleana de transição com padrão `True`: apenas `"false"` (case-insensitive,
    ignorando espaços) desliga; qualquer outro valor mantém ligado.
    """
    raw = os.getenv(name)
    if raw is None:
        return True
    return raw.strip().lower() != "false"


def _env_bool_default_true(name: str) -> bool:
    """Lê flag booleana defensiva com padrão `True`; aceita "false", "0" ou "no" para desligar."""
    raw = os.getenv(name)
    if raw is None:
        return True
    return raw.strip().lower() not in ("false", "0", "no")
