#!/usr/bin/env python3
"""Rastreabilidade: cada regra de negocio (RN-xxx) aponta para um teste que existe, ou diz que e lacuna (DOC-TRACE-01).

Le docs/especificacao/regras-de-negocio.md. Reprova: numero repetido, regra sem prova e sem a palavra "lacuna", arquivo de
teste que nao existe, teste das regras do Firestore (Rnn) que nao existe e resumo do documento desatualizado.

  python3 -I tools/qa/rastreabilidade.py               # confere (na raiz do repositorio publico)
  python3 -I tools/qa/rastreabilidade.py --atualizar   # reescreve o resumo no documento
So a biblioteca padrao.
"""
from __future__ import annotations

import pathlib
import re
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
DOCUMENTO = "docs/especificacao/regras-de-negocio.md"
TESTES_DAS_REGRAS = "cloud/firebase/rules-tests/tests/firestore.rules.test.mjs"
RESUMO = re.compile(r"(<!-- rastreabilidade:inicio -->\n).*?(<!-- rastreabilidade:fim -->)", re.S)
CASO = re.compile(r"\bR(\d\d)(?:–R(\d\d))?\b")


def casos_citados(prova: str) -> set[int]:
    citados: set[int] = set()
    for primeiro, ultimo in CASO.findall(prova):
        citados.update(range(int(primeiro), int(ultimo or primeiro) + 1))
    return citados


def analisar(texto: str, existe, casos: set[int]) -> tuple[dict[str, str], list[str]]:
    """({regra: provada | em parte | lacuna}, problemas). `existe(caminho)` diz se o arquivo de teste esta no repositorio."""
    situacao: dict[str, str] = {}
    problemas = []
    for linha in texto.splitlines():
        if not re.match(r"\| RN-\d{3} \|", linha):
            continue
        colunas = [c.strip() for c in re.split(r"(?<!\\)\|", linha)[1:-1]]
        regra, prova = colunas[0], colunas[-1]
        if regra in situacao:
            problemas.append(f"{regra}: numero repetido")
        if len(colunas) != 4:
            problemas.append(f"{regra}: esperava 4 colunas, achei {len(colunas)}")
        arquivos = re.findall(r"\]\((?:\.\./)+([^)#]+)", prova)
        citados = casos_citados(prova)
        problemas += [f"{regra}: o teste {a} nao existe" for a in arquivos if not existe(a)]
        problemas += [f"{regra}: o teste R{n:02d} das regras nao existe" for n in sorted(citados - casos)]
        lacuna = "lacuna" in prova.lower()
        if arquivos or citados:
            situacao[regra] = "em parte" if lacuna else "provada"
        elif lacuna:
            situacao[regra] = "lacuna"
        else:
            problemas.append(f"{regra}: sem teste e sem a palavra lacuna")
            situacao[regra] = "lacuna"
    if not situacao:
        problemas.append("nenhuma regra encontrada")
    return situacao, problemas


def resumo(situacao: dict[str, str]) -> str:
    def lista(tipo: str) -> str:
        return ", ".join(r for r, t in situacao.items() if t == tipo) or "nenhuma"
    provadas = sum(1 for t in situacao.values() if t == "provada")
    return (f"**Onde estamos:** {len(situacao)} regras, **{provadas} com teste automatizado**.\n"
            f"Provadas em parte (falta o lado da estação): {lista('em parte')}.\nLacunas: {lista('lacuna')}.\n")


def main(argumentos: list[str]) -> int:
    caminho = RAIZ / DOCUMENTO
    texto = caminho.read_text(encoding="utf-8")
    casos = {int(n) for n in re.findall(r"\bR(\d\d)\b", (RAIZ / TESTES_DAS_REGRAS).read_text(encoding="utf-8"))}
    situacao, problemas = analisar(texto, lambda a: (RAIZ / a).is_file(), casos)
    certo = RESUMO.sub(lambda m: m[1] + resumo(situacao) + m[2], texto)
    if "--atualizar" in argumentos:
        caminho.write_text(certo, encoding="utf-8")
    elif certo != texto or not RESUMO.search(texto):
        problemas.append("o resumo do documento esta desatualizado: rode com --atualizar")
    for p in problemas:
        print(f"::error file={DOCUMENTO}::{p}")
    print(resumo(situacao), end="")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
