#!/usr/bin/env python3
"""Relatorio mensal das metas de servico (OBS-SLO-01). So le: nada e gravado, alterado ou apagado nas nuvens.

Os dados moram em duas nuvens, entao o mesmo arquivo roda em dois lugares e as partes sao juntadas depois:

  AWS CloudShell       python3 -I slo_mensal.py aws    --mes 2026-12 --estacao <id da estacao>
  Google Cloud Shell   python3 -I slo_mensal.py google --mes 2026-12 --estacao <id da estacao>
  Qualquer computador  python3 -I slo_mensal.py juntar slo_2026-12_aws.json slo_2026-12_google.json

Cada parte grava um .json na pasta atual. O `juntar` escreve o relatorio em Markdown e sai com 1 se alguma meta nao
foi cumprida. Nenhum dos arquivos leva UID, e-mail, endereco da API ou numero da conta.
As metas e o que cada numero nao enxerga estao em docs/operacao/metas-de-servico.md. So a biblioteca padrao.
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any, Callable, Iterable, Iterator, Optional

VERSAO = 1
UTC = datetime.timezone.utc
DIA = 86400

# Metas. Mudar aqui exige mudar docs/operacao/metas-de-servico.md (o teste compara os dois).
META_COMANDO_PCT, COMANDO_PRAZO_S = 99.0, 5.0
META_LEITURAS_PCT = 99.9
META_API_PCT = 99.5
MINIMO = 20                 # com menos eventos que isso a porcentagem nao diz nada

TETO_VALVULA_S = 900        # o firmware fecha a valvula neste tempo, aconteca o que acontecer
FOLGA_FECHAR_S = 15         # arredondamento do relogio e tempo de fechar
FOLGA_CRUZAR_S = 60         # diferenca aceita entre a leitura e o registro do comando
PULO_NO_REINICIO = 11       # o contador e salvo a cada 10 leituras: ate 10 numeros pulados num reinicio nao sao perda
EM_ANDAMENTO_S = 120        # comando mais novo que isto ainda pode ser respondido
CAUDA_S = 3 * DIA           # evento feito sem internet chega depois do fim do mes

TABELA = "AgroTelemetryData_V5"
PROJETO = "agrosmart-v5"
REGIAO = "us-east-2"
LIMITE_CONSULTA = 2000      # comandos por dia; atingir o limite e erro, nunca corte calado


# ------------------------------------------------------------------ tempo e contas
def faixa_do_mes(mes: str) -> tuple[int, int]:
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", mes):
        raise ValueError("mes invalido: use AAAA-MM")
    ano, m = int(mes[:4]), int(mes[5:])
    ini = datetime.datetime(ano, m, 1, tzinfo=UTC)
    fim = datetime.datetime(ano + m // 12, m % 12 + 1, 1, tzinfo=UTC)
    return int(ini.timestamp()), int(fim.timestamp())


def hora(epoch: Optional[float]) -> str:
    return "sem dado" if epoch is None else datetime.datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%d %H:%M:%SZ")


def dias(ini: int, fim: int) -> Iterator[tuple[int, int]]:
    while ini < fim:
        yield ini, min(ini + DIA, fim)
        ini += DIA


def percentil(valores: list[float], p: float) -> Optional[float]:
    """Menor valor que cobre p% da lista. Nada de media: ela esconde os piores casos."""
    v = sorted(valores)
    return v[max(0, math.ceil(p / 100 * len(v)) - 1)] if v else None


def nota(bons: int, total: int, meta: float) -> dict[str, Any]:
    """Compara com a meta e diz quantas falhas o mes ainda aguentava (o orcamento de erro)."""
    ruins = total - bons
    if total < MINIMO:
        return {"bons": bons, "total": total, "pct": None, "permitidas": None, "situacao": "POUCOS DADOS"}
    permitidas = math.floor(round(total * (100 - meta) / 100, 6))
    # Trunca em vez de arredondar: 99,996 % nao pode aparecer como 100 %.
    return {"bons": bons, "total": total, "pct": bons * 10000 // total / 100, "permitidas": permitidas,
            "situacao": "CUMPRIDA" if ruins <= permitidas else "NAO CUMPRIDA"}


def _inteiro(x: Any) -> Optional[int]:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return int(x)


# ------------------------------------------------------------------ leituras (AWS)
def analisar_leituras(leituras: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Conta buracos no numero de serie e monta as aberturas da valvula vistas pela telemetria."""
    linhas = sorted((r for r in leituras if r.get("ts") is not None), key=lambda r: (r["ts"], r.get("seq") or 0))
    vistos: set[int] = set()
    for r in linhas:
        if r.get("seq") is not None:
            vistos.add(r["seq"])
    faltando, buracos = 0, []
    silencio_s, silencios = 0, []
    aberturas: list[dict[str, Any]] = []
    ant: Optional[dict[str, Any]] = None
    com_seq = sorted((r for r in linhas if r.get("seq") is not None), key=lambda r: r["seq"])
    for a, b in zip(com_seq, com_seq[1:]):
        pulo = b["seq"] - a["seq"] - 1
        outra_contagem = b["ts"] < a["ts"] - 3600  # a memoria foi apagada e a contagem recomecou: nao e buraco
        if pulo > 0 and not outra_contagem and not (a.get("boot") != b.get("boot") and pulo < PULO_NO_REINICIO):
            faltando += pulo
            buracos.append({"depois_de": a["ts"], "leituras": pulo})
    for r in linhas:
        if ant is not None:
            passo = r["ts"] - ant["ts"]
            esperado = max((ant.get("intervalo_ms") or 30000) / 1000, 10)
            if passo > 3 * esperado:
                silencio_s += passo
                silencios.append({"de": ant["ts"], "ate": r["ts"]})
        if r.get("valvula") == 1:
            u = aberturas[-1] if aberturas else None
            resta = r.get("resta_s")
            mesma = False
            if u and u["boot"] == r.get("boot") and u["_ultima"] is ant and resta is not None and u["resta_s"] is not None:
                # A contagem regressiva separa uma rega longa de duas regas seguidas.
                mesma = abs(resta - max(0, u["resta_s"] - (r["ts"] - u["ate"]))) <= 5
            if u and mesma:
                u.update(ate=r["ts"], resta_s=resta, leituras=u["leituras"] + 1, _ultima=r)
            else:
                aberturas.append({"de": r["ts"], "ate": r["ts"], "resta_s": resta, "leituras": 1,
                                  "boot": r.get("boot"), "_ultima": r})
        ant = r
    for u in aberturas:
        del u["_ultima"]
    return {
        "gravadas": len(vistos), "faltando": faltando,
        "repetidas": sum(1 for r in linhas if r.get("seq") is not None) - len(vistos),
        "sem_numero": sum(1 for r in linhas if r.get("seq") is None),
        "buracos": sorted(buracos, key=lambda b: -b["leituras"])[:10],
        "silencio_s": silencio_s, "silencios": sorted(silencios, key=lambda s: s["de"] - s["ate"])[:10],
        "aberturas": aberturas,
        "ultima": {"ts": ant["ts"], "fila_bytes": ant.get("fila")} if ant else None,
    }


def _n(v: Any) -> Optional[int]:
    try:
        return int(float(v["N"]))
    except (KeyError, TypeError, ValueError):
        return None


def leitura_do_dynamo(item: dict[str, Any]) -> dict[str, Any]:
    s = (item.get("sys") or {}).get("M") or {}
    return {"ts": _n(item.get("timestamp")), "seq": _n(item.get("telemetry_seq")), "boot": (s.get("boot_id") or {}).get("S"),
            "valvula": _n(s.get("valve_state")), "resta_s": _n(s.get("valve_remaining_s")),
            "intervalo_ms": _n(s.get("tele_int_ms")), "fila": _n(s.get("pending_bytes"))}


LEITURAS_AWS = {("dynamodb", "query"), ("apigateway", "get-rest-apis"), ("apigateway", "get-stages"),
                ("cloudwatch", "get-metric-statistics")}


def aws(*args: str) -> Any:
    """Chama a AWS CLI. So as consultas da lista acima passam."""
    if args[:2] not in LEITURAS_AWS:
        raise RuntimeError(f"TRAVA: {' '.join(args[:2])} nao e uma consulta permitida")
    r = subprocess.run(["aws", *args, "--region", REGIAO, "--output", "json"], capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        # A mensagem da AWS traz ARN e numero da conta: mostra so o codigo do erro.
        codigo = re.search(r"\((\w+)\)", r.stderr or "")
        raise RuntimeError(f"a AWS recusou {' '.join(args[:2])}: {codigo.group(1) if codigo else 'erro sem codigo'}")
    return json.loads(r.stdout or "{}")


def ler_dynamo(estacao: str, ini: int, fim: int, chamar: Callable[..., Any] = aws) -> Iterator[dict[str, Any]]:
    nomes = {"#t": "timestamp", "#s": "sys", "#b": "boot_id", "#v": "valve_state", "#r": "valve_remaining_s",
             "#i": "tele_int_ms", "#p": "pending_bytes"}
    for a, b in dias(ini, fim):
        r = chamar("dynamodb", "query", "--table-name", TABELA,
                   "--key-condition-expression", "device_id = :d AND #t BETWEEN :a AND :b",
                   "--projection-expression", "#t, telemetry_seq, #s.#b, #s.#v, #s.#r, #s.#i, #s.#p",
                   "--expression-attribute-names", json.dumps(nomes),
                   "--expression-attribute-values",
                   json.dumps({":d": {"S": estacao}, ":a": {"N": str(a)}, ":b": {"N": str(b - 1)}}))
        yield from (leitura_do_dynamo(i) for i in r.get("Items", []))


def ler_api(ini: int, fim: int, estagio: str, chamar: Callable[..., Any] = aws) -> dict[str, Any]:
    """Pedidos e erros 5XX por dia. Procura a API pelo estagio; o nome e o endereco dela nao saem daqui."""
    achadas = [a for a in chamar("apigateway", "get-rest-apis").get("items", [])
               if any(s.get("stageName") == estagio
                      for s in chamar("apigateway", "get-stages", "--rest-api-id", a["id"]).get("item", []))]
    if len(achadas) != 1:
        raise RuntimeError(f"esperava 1 API com o estagio {estagio}, achei {len(achadas)}")

    def soma(metrica: str) -> dict[str, int]:
        r = chamar("cloudwatch", "get-metric-statistics", "--namespace", "AWS/ApiGateway", "--metric-name", metrica,
                   "--dimensions", f"Name=ApiName,Value={achadas[0]['name']}", f"Name=Stage,Value={estagio}",
                   "--start-time", hora(ini).replace(" ", "T"), "--end-time", hora(fim).replace(" ", "T"),
                   "--period", str(DIA), "--statistics", "Sum")
        return {p["Timestamp"][:10]: int(p["Sum"]) for p in r.get("Datapoints", [])}

    pedidos, erros = soma("Count"), soma("5XXError")
    return {"pedidos": sum(pedidos.values()), "erros": sum(erros.values()),
            "dias_ruins": {d: n for d, n in sorted(erros.items()) if n}}


# ------------------------------------------------------------------ comandos (Google)
def valor(v: Any) -> Any:
    """Valor do formato REST do Firestore para Python."""
    if not isinstance(v, dict) or not v:
        return None
    tipo, x = next(iter(v.items()))
    if tipo == "integerValue":
        return int(x)
    if tipo == "timestampValue":
        texto = re.sub(r"(\.\d{1,6})\d*", r"\1", x).replace("Z", "+00:00")
        return datetime.datetime.fromisoformat(re.sub(r"\.(\d+)", lambda m: "." + m.group(1).ljust(6, "0"), texto)).timestamp()
    if tipo == "mapValue":
        return {k: valor(y) for k, y in (x.get("fields") or {}).items()}
    return None if tipo == "nullValue" else x


def analisar_comandos(docs: Iterable[dict[str, Any]], ini: int, fim: int, agora: int) -> dict[str, Any]:
    tempos: list[float] = []
    falhas: list[dict[str, Any]] = []
    total = andamento = sem_prova = 0
    intervalos: list[list[float]] = []
    alem, sem_dono = [], []
    for c in docs:
        cid = str(c.get("command_id") or "?")
        acao = str(c.get("requested_action") or c.get("action") or "")
        origem = str(c.get("origin") or "manual")
        criado = c.get("created_at") if isinstance(c.get("created_at"), float) else c.get("created_epoch")
        no_mes = criado is not None and ini <= criado < fim

        # Confirmado = a estacao disse o que aconteceu. LIGAR: abriu ou recusou. Os outros: terminou.
        campos = ("started_at", "finished_at") if acao == "on" else ("finished_at",)
        respostas = [c[k] for k in campos if isinstance(c.get(k), float)]
        if no_mes and origem in ("manual", "schedule") and acao != "ota":
            if not respostas and agora - criado < EM_ANDAMENTO_S:
                andamento += 1
            else:
                total += 1
                demora = max(0.0, min(respostas) - criado) if respostas else None
                if demora is not None:
                    tempos.append(demora)
                if demora is None or demora > COMANDO_PRAZO_S:
                    falhas.append({"command_id": cid, "criado": criado, "acao": acao, "origem": origem,
                                   "demora_s": None if demora is None else round(demora, 1),
                                   "estado": str(c.get("last_status") or c.get("status") or "?")})
        if acao != "on":
            continue

        agua = c.get("water") if isinstance(c.get("water"), dict) else {}
        aberta = _inteiro(agua.get("valve_open_s"))
        comeco = c.get("water_start") if isinstance(c.get("water_start"), dict) else {}
        pedido = _inteiro(c.get("requested_duration"))
        abriu = bool(comeco) or bool(aberta) or isinstance(c.get("started_at"), float)
        ts0 = _inteiro(comeco.get("station_ts"))
        fim_estacao = _inteiro(c.get("device_ts"))
        if ts0 is None and fim_estacao and aberta is not None:
            ts0 = fim_estacao - aberta
        if ts0 is None:
            ts0 = _inteiro(criado)
        if ts0 is not None and abriu:
            # Sem a duracao provada, cobre so o que foi pedido: o que passar disso tem de aparecer.
            intervalos.append([ts0, ts0 + (aberta if aberta is not None else min(pedido or 0, TETO_VALVULA_S))])
        if not no_mes or not abriu:
            continue
        if origem == "unregistered":
            sem_dono.append({"command_id": cid, "quando": ts0})
        terminou = isinstance(c.get("finished_at"), float)
        if aberta is None:
            sem_prova += terminou
        elif aberta > min(pedido or TETO_VALVULA_S, TETO_VALVULA_S) + FOLGA_FECHAR_S:
            alem.append({"command_id": cid, "quando": ts0, "pedido_s": pedido, "aberta_s": aberta})
    return {"total": total, "no_prazo": total - len(falhas), "em_andamento": andamento,
            "p50_s": percentil(tempos, 50), "p95_s": percentil(tempos, 95), "falhas": falhas,
            "valvula": {"alem_do_pedido": alem, "sem_dono": sem_dono, "sem_duracao_provada": sem_prova},
            "intervalos": sorted(intervalos)}


CAMPOS_COMANDO = ("command_id", "origin", "requested_action", "action", "requested_duration", "created_at", "created_epoch",
                  "started_at", "finished_at", "status", "last_status", "device_ts", "water_start", "water.valve_open_s")


def consultar_firestore(url: str, token: str, corpo: Optional[dict[str, Any]] = None) -> Any:
    """GET, ou POST so para :runQuery, que e consulta. Qualquer outro pedido para aqui."""
    if not url.startswith("https://firestore.googleapis.com/") or (corpo is not None and not url.endswith(":runQuery")):
        raise RuntimeError("TRAVA: este script so consulta o Firestore")
    pedido = urllib.request.Request(url, data=json.dumps(corpo).encode() if corpo is not None else None,
                                    headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=60) as r:  # noqa: S310 (endereco fixo, conferido acima)
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"o Firestore recusou a consulta (HTTP {e.code})") from None


def ler_comandos(estacao: str, ini: int, fim: int, consultar: Callable[..., Any], token: str) -> Iterator[dict[str, Any]]:
    raiz = f"https://firestore.googleapis.com/v1/projects/{PROJETO}/databases/(default)/documents/devices/{estacao}"

    def limite(op: str, epoch: int) -> dict[str, Any]:
        return {"fieldFilter": {"field": {"fieldPath": "created_epoch"}, "op": op, "value": {"integerValue": str(epoch)}}}

    for a, b in dias(ini, fim):
        r = consultar(raiz + ":runQuery", token, {"structuredQuery": {
            "from": [{"collectionId": "commands"}], "limit": LIMITE_CONSULTA,
            "select": {"fields": [{"fieldPath": c} for c in CAMPOS_COMANDO]},
            "where": {"compositeFilter": {"op": "AND", "filters": [limite("GREATER_THAN_OR_EQUAL", a), limite("LESS_THAN", b)]}},
        }})
        docs = [x["document"] for x in r if "document" in x]
        if len(docs) >= LIMITE_CONSULTA:
            raise RuntimeError(f"mais de {LIMITE_CONSULTA} comandos em {hora(a)[:10]}: aumente LIMITE_CONSULTA")
        yield from ({k: valor(v) for k, v in (d.get("fields") or {}).items()} for d in docs)


def ler_contato(estacao: str, consultar: Callable[..., Any], token: str) -> Optional[float]:
    d = consultar(f"https://firestore.googleapis.com/v1/projects/{PROJETO}/databases/(default)/documents/devices/{estacao}"
                  "?mask.fieldPaths=last_seen_at", token)
    return valor((d.get("fields") or {}).get("last_seen_at"))


# ------------------------------------------------------------------ relatorio
def descobertas(aberturas: list[dict[str, Any]], intervalos: list[list[float]]) -> list[dict[str, Any]]:
    """Aberturas que a telemetria viu e nenhum comando, agenda, botao ou rega de emergencia explica por inteiro."""
    return [a for a in aberturas
            if not any(i - FOLGA_CRUZAR_S <= a["de"] and a["ate"] <= f + FOLGA_CRUZAR_S for i, f in intervalos)]


def _pct(x: Optional[float]) -> str:
    return "sem conta" if x is None else f"{x:.2f} %".replace(".", ",")


def _s(x: Optional[float]) -> str:
    return "sem dado" if x is None else f"{x:.1f} s".replace(".", ",")


def _idade(ref: Optional[float], agora: float) -> str:
    if ref is None:
        return "sem dado"
    m = max(0, int(agora - ref)) // 60
    return f"{m} min" if m < 120 else f"{m // 60} h" if m < 2880 else f"{m // 1440} dias"


SITUACAO = {"CUMPRIDA": "✅ cumprida", "NAO CUMPRIDA": "❌ não cumprida", "POUCOS DADOS": "⚪ poucos dados"}


def montar(a: dict[str, Any], g: dict[str, Any]) -> tuple[str, bool]:
    if a.get("parte") != "aws" or g.get("parte") != "google":
        raise ValueError("preciso de uma parte da AWS e uma do Google")
    if any(p.get("versao") != VERSAO for p in (a, g)):
        raise ValueError("parte gerada por outra versao deste script: colete de novo")
    if (a["mes"], a["estacao"]) != (g["mes"], g["estacao"]):
        raise ValueError("as duas partes sao de meses ou estacoes diferentes")
    lei, api, com = a["leituras"], a["api"], g["comandos"]
    val = com["valvula"]
    n_com = nota(com["no_prazo"], com["total"], META_COMANDO_PCT)
    n_lei = nota(lei["gravadas"], lei["gravadas"] + lei["faltando"], META_LEITURAS_PCT)
    n_api = nota(api["pedidos"] - api["erros"], api["pedidos"], META_API_PCT)

    longas = [x for x in lei["aberturas"] if x["ate"] - x["de"] > TETO_VALVULA_S + FOLGA_FECHAR_S]
    soltas = descobertas(lei["aberturas"], com["intervalos"])
    violacoes = len(val["alem_do_pedido"]) + len(val["sem_dono"]) + len(longas) + len([s for s in soltas if s not in longas])
    ok = violacoes == 0 and all(n["situacao"] != "NAO CUMPRIDA" for n in (n_com, n_lei, n_api))

    def linha(nome: str, n: dict[str, Any], meta: float) -> str:
        gasto = "não se aplica" if n["permitidas"] is None else f"{n['total'] - n['bons']} de {n['permitidas']}"
        return f"| {nome} | {_pct(meta)} | {_pct(n['pct'])} | {gasto} | {SITUACAO[n['situacao']]} |"

    parcial = min(a["coletado"], g["coletado"]) < faixa_do_mes(a["mes"])[1]
    L = [f"# Metas de serviço: {a['mes']}", "",
         f"Estação `{a['estacao']}`. Coleta: AWS {hora(a['coletado'])}, Google {hora(g['coletado'])}."
         + (" **Mês ainda em andamento: o resultado é parcial.**" if parcial else ""), "",
         "| Meta | Alvo | Resultado | Falhas usadas do que o mês permitia | Situação |", "|---|---|---|---|---|",
         linha(f"Comando confirmado em até {COMANDO_PRAZO_S:.0f} s", n_com, META_COMANDO_PCT),
         linha("Leituras gravadas, sem buraco", n_lei, META_LEITURAS_PCT),
         linha("API respondeu sem erro do servidor", n_api, META_API_PCT),
         f"| Segurança da válvula | 0 casos | {violacoes} | nenhuma é permitida | "
         f"{SITUACAO['CUMPRIDA' if violacoes == 0 else 'NAO CUMPRIDA']} |", "",
         "## Segurança da válvula", "",
         f"- Ficou aberta além do pedido ou do teto de {TETO_VALVULA_S} s: "
         f"{len(val['alem_do_pedido'])} pelo registro do comando, {len(longas)} pela telemetria.",
         f"- Abriu com um comando que o sistema não criou: {len(val['sem_dono'])}.",
         f"- Aberta na telemetria sem nenhum registro que explique: {len(soltas)}.",
         f"- Regas terminadas sem duração provada: {val['sem_duracao_provada']}. "
         "Não contam como violação, mas também não provam que correu bem."]
    L += [f"  - `{x['command_id']}` em {hora(x['quando'])}: pediu {x['pedido_s']} s, ficou {x['aberta_s']} s"
          for x in val["alem_do_pedido"]]
    L += [f"  - `{x['command_id']}` em {hora(x['quando'])}: comando desconhecido" for x in val["sem_dono"]]
    L += [f"  - telemetria de {hora(x['de'])} a {hora(x['ate'])}: "
          + ("acima do teto" if x in longas else "sem registro") for x in lei["aberturas"] if x in longas or x in soltas]

    L += ["", "## Comandos", "",
          f"Metade foi confirmada em até {_s(com['p50_s'])}; 95 % em até {_s(com['p95_s'])}. "
          f"Atualizações de firmware ficam fora desta conta. Em andamento na coleta: {com['em_andamento']}."]
    if com["falhas"]:
        L += ["", "| Criado (UTC) | Comando | Ação | Origem | Confirmação | Estado |", "|---|---|---|---|---|---|"]
        L += [f"| {hora(f['criado'])} | `{f['command_id']}` | {f['acao']} | {f['origem']} | "
              f"{'nunca' if f['demora_s'] is None else _s(f['demora_s'])} | {f['estado']} |" for f in com["falhas"][:20]]
        if len(com["falhas"]) > 20:
            L.append(f"\nMais {len(com['falhas']) - 20} no arquivo da parte do Google.")

    L += ["", "## Leituras", "",
          f"{lei['gravadas']} gravadas, {lei['faltando']} faltando, {lei['repetidas']} repetidas, {lei['sem_numero']} sem número de série."]
    L += [f"- faltam {b['leituras']} depois de {hora(b['depois_de'])}" for b in lei["buracos"]]
    if lei["silencios"]:
        L += ["", f"Tempo sem nenhuma leitura: {lei['silencio_s'] / 3600:.1f} h ".replace(".", ",")
              + "(estação desligada ou parada; não entra na meta porque ali não houve leitura para perder)."]
        L += [f"- de {hora(s['de'])} a {hora(s['ate'])}" for s in lei["silencios"]]

    L += ["", "## API", "", f"{api['pedidos']} pedidos, {api['erros']} com erro do servidor (5XX)."]
    L += [f"- {d}: {n}" for d, n in api["dias_ruins"].items()]

    ult = lei["ultima"] or {}
    fila = ult.get("fila_bytes")
    L += ["", "## Idade dos dados na hora da coleta", "",
          f"- Último contato da estação: {_idade(g.get('contato'), g['coletado'])}",
          f"- Leitura mais nova gravada no mês: {_idade(ult.get('ts'), min(a['coletado'], faixa_do_mes(a['mes'])[1]))} "
          "antes do fim da janela",
          f"- Fila guardada no cartão, segundo essa leitura: {'sem dado' if fila is None else f'{fila} bytes'}", ""]
    return "\n".join(L), ok


# ------------------------------------------------------------------ linha de comando
def _token() -> str:
    r = subprocess.run(["gcloud", "auth", "print-access-token"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError("sem login no gcloud: rode 'gcloud auth login' no Cloud Shell")
    return r.stdout.strip()


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Relatorio mensal das metas de servico (so leitura)")
    sub = ap.add_subparsers(dest="parte", required=True)
    for nome in ("aws", "google"):
        p = sub.add_parser(nome)
        p.add_argument("--mes", required=True, help="AAAA-MM")
        p.add_argument("--estacao", required=True)
        if nome == "aws":
            p.add_argument("--estagio", default="prod")
    j = sub.add_parser("juntar")
    j.add_argument("arquivo_aws", type=pathlib.Path)
    j.add_argument("arquivo_google", type=pathlib.Path)
    a = ap.parse_args(argv)
    try:
        if a.parte == "juntar":
            aws_, google = (json.loads(p.read_text(encoding="utf-8")) for p in (a.arquivo_aws, a.arquivo_google))
            texto, ok = montar(aws_, google)
            saida = pathlib.Path(f"slo_{aws_['mes']}.md")
            saida.write_text(texto, encoding="utf-8")
            print(texto)
            print(f"Relatorio: {saida.resolve()}")
            return 0 if ok else 1

        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", a.estacao) or a.estacao in (".", ".."):
            raise ValueError("estacao invalida")
        ini, fim = faixa_do_mes(a.mes)
        agora = int(datetime.datetime.now(UTC).timestamp())
        if ini > agora:
            raise ValueError("esse mes ainda nao comecou")
        parte: dict[str, Any] = {"versao": VERSAO, "parte": a.parte, "mes": a.mes, "estacao": a.estacao, "coletado": agora}
        if a.parte == "aws":
            parte["leituras"] = analisar_leituras(ler_dynamo(a.estacao, ini, min(fim, agora)))
            parte["api"] = ler_api(ini, min(fim, agora), a.estagio)
        else:
            token = _token()
            docs = ler_comandos(a.estacao, ini, min(fim + CAUDA_S, agora), consultar_firestore, token)
            parte["comandos"] = analisar_comandos(docs, ini, fim, agora)
            parte["contato"] = ler_contato(a.estacao, consultar_firestore, token)
        saida = pathlib.Path(f"slo_{a.mes}_{a.parte}.json")
        saida.write_text(json.dumps(parte, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Parte pronta: {saida.resolve()}")
        return 0
    except (RuntimeError, ValueError, KeyError, OSError, subprocess.TimeoutExpired) as e:
        print(f"PARADO: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
