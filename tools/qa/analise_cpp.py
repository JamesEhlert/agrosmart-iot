#!/usr/bin/env python3
"""Analise estatica do C++ da estacao e do supervisor com o cppcheck (CI-04).

Procura defeito de verdade (variavel sem valor inicial, ponteiro nulo, indice fora do vetor, recurso que vaza), sem regra
de estilo. Usa o secrets.example.h no lugar do secrets.h, numa pasta temporaria: nenhuma credencial entra na analise.

  python3 -I tools/qa/analise_cpp.py            # na raiz do repositorio (publico ou privado)
Precisa do cppcheck instalado (apt install cppcheck).
"""
from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile

# (estacao, supervisor): o exportador muda as pastas de lugar no repositorio publico
LUGARES = (("firmware/station", "firmware/supervisor-c3"), ("firmware", "supervisor-c3"))


def pastas(raiz: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    for estacao, supervisor in LUGARES:
        if (raiz / estacao / "src").is_dir() and (raiz / supervisor / "src").is_dir():
            return raiz / estacao, raiz / supervisor
    raise SystemExit("REPROVADO: nao achei as pastas do firmware (rode na raiz do repositorio)")


def analisar(raiz: pathlib.Path) -> tuple[int, str]:
    """(codigo, relatorio). Codigo 0 = limpo, 1 = achou defeito ou nao conseguiu analisar."""
    estacao, supervisor = pastas(raiz)
    fontes = [estacao / "src", supervisor / "src"]
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(estacao / "include" / "secrets.example.h", pathlib.Path(tmp) / "secrets.h")
        r = subprocess.run(
            ["cppcheck", "-q", "-j2", "--language=c++", "--std=c++17", "--enable=warning,performance,portability",
             "--inline-suppr", "--error-exitcode=1", "--template={file}:{line}: {severity} {id}: {message}",
             "-DESP32", "-DARDUINO=10819", "-DCONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=1",
             "-I", tmp, "-I", str(estacao / "include"), "-I", str(supervisor / "include"),
             "-I", str(supervisor / "include" / "protocolo"), *map(str, fontes)],
            capture_output=True, text=True)
    return (1 if r.returncode else 0), (r.stdout + r.stderr).strip()


def main() -> int:
    if not shutil.which("cppcheck"):
        print("REPROVADO: cppcheck nao instalado")
        return 1
    codigo, texto = analisar(pathlib.Path.cwd())
    if texto:
        print(texto)
    print("REPROVADO: corrija, ou justifique na linha com // cppcheck-suppress <id>" if codigo
          else "CPPCHECK OK: nenhum defeito na estacao nem no supervisor")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
