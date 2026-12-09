"""Acha o arquivo de uma Lambda nos dois layouts do projeto (privado e publico).

Privado: <raiz>/backend/LambdasFuncs/<Lambda>/<arquivo>.py
Publico: <raiz>/cloud/aws/lambdas/<Lambda>/<arquivo>.py
Os testes desta pasta ficam em backend/tests/caracterizacao (privado) ou
cloud/aws/tests/caracterizacao (publico); sobe as pastas ate achar.
"""
from pathlib import Path


def lambda_path(pasta: str, arquivo: str) -> Path:
    aqui = Path(__file__).resolve()
    for base in aqui.parents:
        for nome in ("LambdasFuncs", "lambdas"):
            candidato = base / nome / pasta / arquivo
            if candidato.is_file():
                return candidato
    raise FileNotFoundError(f"Lambda nao encontrada: {pasta}/{arquivo}")
