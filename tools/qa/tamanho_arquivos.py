#!/usr/bin/env python3
"""Teto de tamanho dos arquivos de codigo (QA-SIZE-01): arquivo novo acima do limite reprova.

Os que ja passavam do limite estao em tamanho_excecoes.json, cada um com o motivo e um teto proprio. A lista so encolhe:
quem crescer alem do teto reprova, e quem ja cabe no limite geral tem de sair da lista. Assim o arquivo grande vira
decisao escrita, e nao descuido.

  python3 -I tools/qa/tamanho_arquivos.py            # na raiz do repositorio (publico ou privado)
So a biblioteca padrao. Conta linhas de arquivos versionados no Git (ou de todos, fora do Git).
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

LISTA = pathlib.Path(__file__).with_name("tamanho_excecoes.json")
EXTENSOES = {".py", ".mjs", ".ts", ".tsx", ".cpp", ".h", ".c", ".sh", ".ps1"}
IGNORAR = ("flutter-app/", "node_modules/", ".pio/", "docs/historico/", "testes/")


def arquivos(raiz: pathlib.Path) -> list[str]:
    r = subprocess.run(["git", "-C", str(raiz), "ls-files", "-z"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout:
        nomes = [n for n in r.stdout.split("\0") if n]
    else:
        nomes = [p.relative_to(raiz).as_posix() for p in raiz.rglob("*") if p.is_file() and ".git" not in p.parts]
    return sorted(n for n in nomes if pathlib.PurePosixPath(n).suffix in EXTENSOES
                  and not any(n.startswith(i) or f"/{i}" in n for i in IGNORAR) and (raiz / n).is_file())


def linhas(caminho: pathlib.Path) -> int:
    with caminho.open("rb") as fh:
        return sum(1 for _ in fh)


def conferir(tamanhos: dict[str, int], lista: dict) -> list[str]:
    limite, excecoes = lista["limite"], {e["arquivo"]: e for e in lista["excecoes"]}
    problemas, usadas = [], set()
    for nome, n in tamanhos.items():
        # a excecao guarda so o nome do arquivo: a pasta muda entre o repositorio privado e o publico
        exc = excecoes.get(pathlib.PurePosixPath(nome).name)
        if exc:
            usadas.add(exc["arquivo"])
            if n > exc["teto"]:
                problemas.append(f"{nome}: {n} linhas, acima do teto proprio de {exc['teto']}")
            elif n <= limite:
                problemas.append(f"{nome}: {n} linhas, ja cabe no limite de {limite}; tire da lista de excecoes")
        elif n > limite:
            problemas.append(f"{nome}: {n} linhas, acima do limite de {limite}; divida ou registre a excecao com o motivo")
    problemas += [f"{a}: esta nas excecoes e nao existe mais" for a in sorted(set(excecoes) - usadas)]
    return problemas


def main() -> int:
    raiz = pathlib.Path.cwd()
    lista = json.loads(LISTA.read_text(encoding="utf-8"))
    tamanhos = {n: linhas(raiz / n) for n in arquivos(raiz)}
    problemas = conferir(tamanhos, lista)
    for p in problemas:
        print("PROBLEMA:", p)
    maiores = sorted(tamanhos.items(), key=lambda x: -x[1])[:8]
    print("| Maiores arquivos de codigo | Linhas |\n|---|---|")
    print("\n".join(f"| `{pathlib.PurePosixPath(n).name}` | {t} |" for n, t in maiores))
    print(f"{len(tamanhos)} arquivos conferidos; limite {lista['limite']} linhas; {len(lista['excecoes'])} excecoes")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
