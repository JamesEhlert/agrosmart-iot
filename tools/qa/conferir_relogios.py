#!/usr/bin/env python3
"""Confere a tabela de relogios de docs/especificacao/maquinas-de-estado.md contra o codigo (DOC-CLOCKS-01).

Cada linha da tabela diz o valor em segundos, o nome da constante e o arquivo. O script acha a constante e compara. Entende
Python (`X = _env_int("X", 45, ...)`), C++ (`constexpr uint32_t X = 6UL * 3600UL * 1000UL;`, inclusive somando outras
constantes do mesmo arquivo) e TypeScript (`const X = 65 * 60_000;`). Nome terminado em _MS esta em milissegundos.

  python3 -I tools/qa/conferir_relogios.py     # na raiz do repositorio publico (ou da previa do exportador)
So a biblioteca padrao.
"""
from __future__ import annotations

import ast
import operator
import pathlib
import re
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
DOCUMENTO = "docs/especificacao/maquinas-de-estado.md"
LINHA = re.compile(r"^\|[^|]+\|\s*(\d+) s\s*\|\s*`(\w+)`\s*\|\s*`([^`]+)`\s*\|$", re.M)
OPERACOES = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


def ler_tabela(texto: str) -> list[tuple[int, str, str]]:
    bloco = texto.split("<!-- relogios:inicio -->", 1)[1].split("<!-- relogios:fim -->", 1)[0]
    linhas = [(int(v), nome, arquivo) for v, nome, arquivo in LINHA.findall(bloco)]
    esperadas = sum(1 for x in bloco.splitlines() if x.startswith("|")) - 2  # menos o cabecalho e a linha de tracos
    if not linhas or len(linhas) != esperadas:
        raise ValueError(f"a tabela tem {esperadas} linhas e so {len(linhas)} foram entendidas")
    return linhas


def valor(codigo: str, nome: str) -> int:
    """Valor inteiro da constante, na unidade em que o codigo a escreve."""
    achado = (re.search(rf'^{nome}\s*=\s*_env_int\(\s*"\w+"\s*,\s*([^,)]+)', codigo, re.M)
              or re.search(rf"\b(?:constexpr\s+\w+|const)\s+{nome}\s*=\s*([^;]+);", codigo))
    if not achado:
        raise ValueError(f"constante {nome} nao encontrada")
    expressao = re.sub(r"\b(\d[\d_]*)[uUlL]*\b", lambda m: m[1].replace("_", ""), achado[1]).strip()

    def calcular(no: ast.AST) -> int:
        if isinstance(no, ast.Expression):
            return calcular(no.body)
        if isinstance(no, ast.Constant) and isinstance(no.value, int):
            return no.value
        if isinstance(no, ast.Name):
            return valor(codigo, no.id)
        if isinstance(no, ast.BinOp) and type(no.op) in OPERACOES:
            return OPERACOES[type(no.op)](calcular(no.left), calcular(no.right))
        raise ValueError(f"{nome}: nao sei calcular {expressao!r}")

    return calcular(ast.parse(expressao, mode="eval"))


def conferir(raiz: pathlib.Path) -> tuple[int, list[str]]:
    linhas = ler_tabela((raiz / DOCUMENTO).read_text(encoding="utf-8"))
    problemas = []
    for documentado, nome, arquivo in linhas:
        try:
            no_codigo = valor((raiz / arquivo).read_text(encoding="utf-8"), nome)
        except (OSError, ValueError) as e:
            problemas.append(f"{nome} ({arquivo}): {e}")
            continue
        if no_codigo != documentado * (1000 if nome.endswith("_MS") else 1):
            problemas.append(f"{nome}: o documento diz {documentado} s e o codigo diz {no_codigo}"
                             f"{' ms' if nome.endswith('_MS') else ' s'} ({arquivo})")
    return len(linhas), problemas


def main() -> int:
    total, problemas = conferir(RAIZ)
    for p in problemas:
        print(f"::error file={DOCUMENTO}::{p}")
    print(f"{total} relogios conferidos, {len(problemas)} diferenca(s)")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
