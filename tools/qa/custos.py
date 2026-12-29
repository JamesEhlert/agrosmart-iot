#!/usr/bin/env python3
"""Quanto custa rodar o AgroSmart por mes, com 1, 10 e 100 estacoes (DOC-COST-01).

As contas saem do codigo (quantas mensagens, gravacoes e chamadas cada estacao gera) vezes a tabela de precos dos
provedores. O documento docs/operacao/custos.md leva as tabelas geradas aqui; o CI reprova se alguem mudar um sem o outro.

  python3 -I tools/qa/custos.py             # imprime as tabelas
  python3 -I tools/qa/custos.py --conferir  # compara com o documento
So a biblioteca padrao.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

DOC = pathlib.Path(__file__).resolve().parents[2] / "docs" / "operacao" / "custos.md"
MARCAS = ("<!-- custos:inicio -->", "<!-- custos:fim -->")
DIAS = 30
GB = 1e9

# US$ por unidade. AWS: lista publica da regiao us-east-2, baixada em 28/12/2026. Firestore: pagina de precos do Google.
PRECO = {
    "iot_minuto_conectado": 0.08e-6, "iot_mensagem": 1.00e-6, "iot_regra": 0.15e-6, "iot_acao": 0.15e-6,
    "ddb_gravacao": 0.625e-6, "ddb_leitura": 0.125e-6, "ddb_gb": 0.25, "ddb_pitr_gb": 0.20,
    "lambda_pedido": 0.20e-6, "lambda_gb_s": 16.6667e-6, "api_pedido": 3.50e-6, "log_gb": 0.50,
    "fs_leitura": 0.03e-5, "fs_gravacao": 0.09e-5,
}
# Parte gratuita que nao vence com a idade da conta, por mes. O IoT Core so e gratis no 1o ano: conta como pago.
GRATIS = {"ddb_gb": 25, "lambda_pedido": 1e6, "lambda_gb_s": 400e3, "log_gb": 5,
          "fs_leitura": 50e3 * DIAS, "fs_gravacao": 20e3 * DIAS}

# Suposicoes de uso. Trocar um numero aqui e rodar de novo refaz a conta inteira.
COMANDOS_DIA = 6              # LIGAR e DESLIGAR por estacao, somando agendas e botao do site
SITE_HORAS_DIA = 1            # tempo com o Monitor aberto, por estacao
LEITURA_KB = 1.2              # uma leitura gravada; acima de 1 KB a gravacao conta dobrado
RESUMO_KB = 3                 # resumo do dia, regravado a cada lote
LOG_KB = 2                    # texto que cada execucao de Lambda deixa no log
MESES_GUARDADOS = 12          # leitura bruta nao expira: a conta cresce com a idade
# Memoria (GB) e duracao media (s) de cada funcao. A duracao e estimativa, nao medida.
FUNCAO = {"agendador": (1.0, 0.5), "presenca": (0.5, 0.3), "resumos": (0.25, 0.5), "ack": (0.5, 0.4),
          "api": (2.93, 0.25), "autorizador": (0.125, 0.1)}
# Trilha de auditoria (CloudTrail gravando no S3): medida na fatura de 12/2026. Nao depende do numero de estacoes.
AUDITORIA_US = 0.13
CENARIOS = ((30, "a cada 30 s (bancada)"), (900, "a cada 15 min (jardim)"))
FROTAS = (1, 10, 100)


def volumes(estacoes: int, intervalo_s: int) -> dict[str, float]:
    """Quanto cada recurso e usado num mes, antes de descontar a parte gratuita."""
    n = estacoes
    leituras = n * 86400 / intervalo_s * DIAS
    presencas = n * 288 * DIAS                       # sinal de vida a cada 5 min
    comandos = n * COMANDOS_DIA * DIAS
    acks = comandos * 2                              # "comecou" e "terminou"
    lotes = n * min(288, 86400 / intervalo_s) * DIAS  # resumo refeito no maximo a cada 5 min
    pedidos = n * SITE_HORAS_DIA * 120 * DIAS + comandos  # o Monitor consulta a cada 30 s
    minutos = 1440 * DIAS                            # o agendador roda uma vez por minuto, com 1 ou 100 estacoes
    varreduras = minutos / 5
    chamadas = {"agendador": minutos, "presenca": presencas, "resumos": lotes, "ack": acks,
                "api": pedidos, "autorizador": pedidos}
    guardado = n * 86400 / intervalo_s * 30.4 * MESES_GUARDADOS * LEITURA_KB * 1e3 / GB
    por_lote = max(1, 450 / intervalo_s) * LEITURA_KB / 8 + RESUMO_KB / 4  # releitura do intervalo de 15 min
    varridas = min(n, 25)                            # limite do agendador (UNACKED_MAX_DEVICES)
    return {
        "iot_minuto_conectado": n * 1440 * DIAS,
        "iot_mensagem": leituras + presencas + comandos + acks * 2,
        "iot_regra": leituras + presencas + acks,
        "iot_acao": leituras + presencas + acks,
        "ddb_gravacao": leituras * 2 + lotes * RESUMO_KB,
        "ddb_leitura": lotes * por_lote + pedidos * 2,
        "ddb_gb": guardado,
        "ddb_pitr_gb": guardado,
        "lambda_pedido": sum(chamadas.values()),
        "lambda_gb_s": sum(q * FUNCAO[f][0] * FUNCAO[f][1] for f, q in chamadas.items()),
        "api_pedido": pedidos,
        "log_gb": sum(chamadas.values()) * LOG_KB * 1e3 / GB,
        "fs_leitura": minutos * (2 + min(n, 200)) + varreduras * 3 * varridas + presencas * 3 + acks * 4,
        "fs_gravacao": presencas * 2 + acks * 3,
    }


GRUPOS = (
    ("IoT Core (conexão, mensagens e regras)", ("iot_minuto_conectado", "iot_mensagem", "iot_regra", "iot_acao")),
    ("DynamoDB (gravar, ler e guardar 12 meses)", ("ddb_gravacao", "ddb_leitura", "ddb_gb")),
    ("DynamoDB (cópia contínua, PITR)", ("ddb_pitr_gb",)),
    ("Lambda", ("lambda_pedido", "lambda_gb_s")),
    ("API Gateway", ("api_pedido",)),
    ("Logs do CloudWatch", ("log_gb",)),
    ("Firestore", ("fs_leitura", "fs_gravacao")),
)


def custo(estacoes: int, intervalo_s: int) -> list[tuple[str, float]]:
    uso = volumes(estacoes, intervalo_s)
    pago = {k: max(0.0, q - GRATIS.get(k, 0)) * PRECO[k] for k, q in uso.items()}
    return [(nome, sum(pago[k] for k in chaves)) for nome, chaves in GRUPOS] + [("S3 (trilha de auditoria)", AUDITORIA_US)]


def dolar(v: float) -> str:
    return "0" if v < 0.005 else f"{v:.2f}".replace(".", ",")


def tabelas() -> str:
    partes = []
    for intervalo, rotulo in CENARIOS:
        colunas = [custo(n, intervalo) for n in FROTAS]
        linhas = [f"**Leitura {rotulo}, US$ por mês:**", "",
                  "| Serviço | " + " | ".join(f"{n} estaç{'ão' if n == 1 else 'ões'}" for n in FROTAS) + " |",
                  "|---|" + "---:|" * len(FROTAS)]
        for i, (nome, _) in enumerate(colunas[0]):
            linhas.append(f"| {nome} | " + " | ".join(dolar(c[i][1]) for c in colunas) + " |")
        totais = [sum(v for _, v in c) for c in colunas]
        linhas.append("| **Total** | " + " | ".join(f"**{dolar(t)}**" for t in totais) + " |")
        linhas.append("| Por estação | " + " | ".join(dolar(t / n) for t, n in zip(totais, FROTAS)) + " |")
        partes.append("\n".join(linhas))
    return "\n\n".join(partes)


def conferir(texto: str) -> bool:
    inicio, fim = (texto.find(m) for m in MARCAS)
    return 0 <= inicio < fim and texto[inicio + len(MARCAS[0]):fim].strip() == tabelas()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--conferir", action="store_true")
    if not ap.parse_args(argv).conferir:
        print(tabelas())
        return 0
    if conferir(DOC.read_text(encoding="utf-8")):
        print("CUSTOS OK: o documento tem as tabelas geradas pelo script")
        return 0
    print("REPROVADO: docs/operacao/custos.md diferente do script. Rode tools/qa/custos.py e cole entre as marcas.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
