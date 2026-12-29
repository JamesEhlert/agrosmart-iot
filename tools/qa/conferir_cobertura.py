#!/usr/bin/env python3
"""Piso de cobertura das Lambdas (CI-03, TA-10): cada arquivo tem um piso, e o piso so pode subir.

Le o relatorio JSON do coverage.py e compara a porcentagem (linhas + desvios) de cada arquivo com o piso
guardado em cobertura_minima.json. Reprova quando:
  - um arquivo ficou abaixo do piso dele;
  - um arquivo novo (sem piso) ficou abaixo do piso de arquivo novo;
  - um arquivo da lista sumiu do relatorio (renomeado ou apagado sem atualizar a lista).
Um numero unico para o projeto inteiro esconderia uma funcao sem teste atras das outras; por isso e por arquivo.

Uso (na raiz do repositorio):
  coverage run --branch --source=cloud/aws/lambdas -m unittest discover -s cloud/aws/tests -p 'test_*.py'
  coverage run -a --branch --source=cloud/aws/lambdas -m pytest -q cloud/aws/tests/caracterizacao
  coverage json -o cobertura.json
  python3 -I tools/qa/conferir_cobertura.py cobertura.json            # confere e imprime a tabela
  python3 -I tools/qa/conferir_cobertura.py cobertura.json --subir    # sobe os pisos (nunca desce)
So a biblioteca padrao.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys

LISTA = pathlib.Path(__file__).with_name("cobertura_minima.json")
MARCAS = ("cloud/aws/lambdas/", "backend/LambdasFuncs/")   # nome da pasta no publico e no privado


def chave(caminho: str) -> str:
    """Caminho relativo a pasta das Lambdas, igual nos dois repositorios."""
    limpo = caminho.replace("\\", "/")
    for marca in MARCAS:
        if marca in limpo:
            return limpo.split(marca, 1)[1]
    return limpo


def medir(relatorio: dict) -> dict[str, float]:
    medido = {}
    for caminho, dados in relatorio["files"].items():
        resumo = dados["summary"]
        if resumo["num_statements"] == 0:
            continue
        medido[chave(caminho)] = float(resumo["percent_covered"])
    return medido


def conferir(medido: dict[str, float], lista: dict) -> tuple[list[str], list[str]]:
    """Devolve (linhas da tabela, problemas)."""
    pisos, novo = lista["arquivos"], float(lista["piso_de_arquivo_novo"])
    linhas, problemas = [], []
    for arq in sorted(set(medido) | set(pisos)):
        nome = arq.rsplit("/", 1)[-1]
        if arq not in medido:
            problemas.append(f"{arq}: esta na lista e nao apareceu no relatorio (renomeado ou apagado?)")
            continue
        piso, origem = (float(pisos[arq]), "") if arq in pisos else (novo, " (novo)")
        ok = medido[arq] >= piso
        linhas.append(f"| `{nome}`{origem} | {medido[arq]:.1f} % | {piso:g} % | {'ok' if ok else 'ABAIXO'} |")
        if not ok:
            problemas.append(f"{arq}: {medido[arq]:.1f} % < piso de {piso:g} %")
    return linhas, problemas


def subir(medido: dict[str, float], lista: dict) -> dict:
    """Piso novo = medida arredondada para baixo menos 1 ponto; nunca desce o que ja existia."""
    novos = {}
    for arq, valor in sorted(medido.items()):
        novos[arq] = max(int(lista["arquivos"].get(arq, 0)), math.floor(valor) - 1, 0)
    return {**lista, "arquivos": novos}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("relatorio")
    ap.add_argument("--lista", default=str(LISTA))
    ap.add_argument("--subir", action="store_true")
    a = ap.parse_args(argv)
    medido = medir(json.loads(pathlib.Path(a.relatorio).read_text(encoding="utf-8")))
    if not medido:
        print("PARE: o relatorio nao tem nenhum arquivo medido")
        return 2
    caminho = pathlib.Path(a.lista)
    lista = json.loads(caminho.read_text(encoding="utf-8"))
    if a.subir:
        caminho.write_text(json.dumps(subir(medido, lista), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"pisos gravados: {len(medido)} arquivos")
        return 0
    linhas, problemas = conferir(medido, lista)
    print("| Arquivo | Cobertura | Piso | |\n|---|---|---|---|")
    print("\n".join(linhas))
    for p in problemas:
        print(f"PROBLEMA: {p}")
    print("COBERTURA OK" if not problemas else f"{len(problemas)} problema(s) de cobertura")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
