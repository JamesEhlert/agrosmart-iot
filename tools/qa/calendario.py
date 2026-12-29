#!/usr/bin/env python3
"""Calendario de manutencao (MAINT-CAL-01): o que perde suporte, quando, e o que fazer.

O CI roda isto toda semana. Faltando 120 dias ou menos, avisa; passou da data sem estar aceito, reprova. Sem isto, a data
so aparece no dia em que um deploy e recusado.

  python3 -I tools/qa/calendario.py                    # tabela e avisos de hoje
  python3 -I tools/qa/calendario.py --hoje 2027-03-01  # como vai estar num dia futuro
So a biblioteca padrao.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys

LISTA = pathlib.Path(__file__).with_name("calendario.json")
AVISO_DIAS = 120


def avaliar(itens: list[dict], hoje: datetime.date) -> list[tuple[dict, int, str]]:
    """[(item, dias que faltam, estado)], do mais proximo ao mais distante. Estado: ok, avisar, vencido ou aceito."""
    saida = []
    for item in itens:
        dias = (datetime.date.fromisoformat(item["limite"]) - hoje).days
        if item.get("aceito"):
            estado = "aceito"
        elif dias < 0:
            estado = "vencido"
        else:
            estado = "avisar" if dias <= AVISO_DIAS else "ok"
        saida.append((item, dias, estado))
    return sorted(saida, key=lambda x: x[1])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--hoje", type=datetime.date.fromisoformat, default=datetime.datetime.now(datetime.timezone.utc).date())
    a = ap.parse_args(argv)
    avaliados = avaliar(json.loads(LISTA.read_text(encoding="utf-8"))["itens"], a.hoje)
    print("| Item | Limite | Faltam | Estado | O que fazer |\n|---|---|---|---|---|")
    for item, dias, estado in avaliados:
        faltam = f"{dias} dias" if dias >= 0 else f"passou ha {-dias} dias"
        print(f"| {item['o_que']} | {item['limite']} | {faltam} | {estado} | {item['acao']} |")
    for item, dias, estado in avaliados:
        if estado == "avisar":
            print(f"::warning::{item['id']}: {item['o_que']} vence em {dias} dias ({item['limite']}). {item['acao']}")
        elif estado == "vencido":
            print(f"::error::{item['id']}: {item['o_que']} venceu em {item['limite']}: {item['depois']}. {item['acao']}")
    return 1 if any(estado == "vencido" for _i, _d, estado in avaliados) else 0


if __name__ == "__main__":
    sys.exit(main())
