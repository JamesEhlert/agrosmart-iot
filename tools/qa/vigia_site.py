#!/usr/bin/env python3
"""Vigia do que esta no ar (OBS-SITE-01): uma vez por dia o CI abre o site como um visitante e confere o basico.

Existe porque o projeto e uma vitrine: se o site cair ou sair uma versao errada, ninguem reclama, o visitante so fecha a
aba. Confere, sem conta nenhuma e sem mudar nada:
  1. /sobre responde 200 com a pagina do site;
  2. /version.json tem a mesma versao da ultima tag web-v publicada;
  3. os cabecalhos de seguranca que o firebase.json promete chegam mesmo ao navegador;
  4. a API recusa um pedido sem login com 401 (leituras e comandos). Sem token a recusa acontece no API Gateway, antes de
     qualquer funcao: nao gasta, nao acorda a estacao e nao dispara alarme;
  5. outro site nao ganha permissao de CORS para ler a API pelo navegador do visitante.
O endereco da API sai do CSP do proprio site e NUNCA e impresso.

  python3 -I tools/qa/vigia_site.py --site https://agrosmart-v5.web.app --versao 5.88.0 --firebase apps/web/firebase.json
So a biblioteca padrao. Saida 0 = tudo certo; 1 = algo errado (o CI manda e-mail); cada item e tentado 3 vezes.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

TENTATIVAS = 3
PAUSA_S = 15
AGENTE = "agrosmart-live-check/1.0"
ORIGEM_ESTRANHA = "https://origem-estranha.invalid"
API_NO_CSP = re.compile(r"https://[a-z0-9]+\.execute-api\.[a-z0-9-]+\.amazonaws\.com(?=[\s;/]|$)")


class Resposta:
    def __init__(self, status: int, cabecalhos: dict[str, str], corpo: bytes):
        self.status, self.cabecalhos, self.corpo = status, {k.lower(): v for k, v in cabecalhos.items()}, corpo


def buscar(url: str, dados: bytes | None = None, extras: dict[str, str] | None = None, metodo: str | None = None) -> Resposta:
    """GET, ou POST quando ha dados. Erro HTTP tambem e resposta; falha de rede vira ConnectionError sem o endereco."""
    pedido = urllib.request.Request(url, data=dados, method=metodo, headers={
        "User-Agent": AGENTE, "Cache-Control": "no-cache",
        **({"Content-Type": "application/json"} if dados is not None else {}), **(extras or {})})
    try:
        with urllib.request.urlopen(pedido, timeout=20) as r:
            return Resposta(r.status, dict(r.headers), r.read(2_000_000))
    except urllib.error.HTTPError as e:
        return Resposta(e.code, dict(e.headers), e.read(10_000))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ConnectionError(f"sem resposta ({type(e).__name__})") from None


def diretivas(csp: str) -> dict[str, set[str]]:
    partes = [p.split() for p in csp.split(";") if p.strip()]
    return {p[0].lower(): set(p[1:]) for p in partes}


def hsts_atende(prometido: str, chegou: str) -> bool:
    """O Google troca o HSTS dos enderecos .web.app pelo dele: vale qualquer valor igual ou mais forte que o prometido."""
    def partes(valor: str) -> tuple[int, set[str]]:
        itens = [p.strip().lower() for p in valor.split(";") if p.strip()]
        prazo = next((i.partition("=")[2].strip('"') for i in itens if i.startswith("max-age=")), "")
        return (int(prazo) if prazo.isdigit() else 0), {i for i in itens if "=" not in i}

    (quero, opcoes), (tenho, recebidas) = partes(prometido), partes(chegou)
    return tenho >= quero and opcoes <= recebidas


def conferir_pagina(site: str) -> str:
    r = buscar(f"{site}/sobre")
    if r.status != 200:
        raise AssertionError(f"/sobre respondeu {r.status}")
    if b'id="root"' not in r.corpo or b"AgroSmart" not in r.corpo:
        raise AssertionError("/sobre respondeu 200, mas nao e a pagina do site")
    return "200, pagina do site"


def conferir_versao(site: str, esperada: str) -> str:
    r = buscar(f"{site}/version.json?vigia={int(time.time())}")
    try:
        no_ar = json.loads(r.corpo)["version"]
    except (ValueError, KeyError, TypeError):
        raise AssertionError(f"/version.json nao tem a versao (status {r.status})") from None
    if no_ar != esperada:
        raise AssertionError(f"no ar esta a {no_ar}; a ultima tag publicada e web-v{esperada}")
    return no_ar


def conferir_cabecalhos(site: str, firebase: dict) -> str:
    prometidos = {h["key"]: h["value"] for regra in firebase["hosting"]["headers"] if regra["source"] == "**"
                  for h in regra["headers"]}
    recebidos = buscar(f"{site}/sobre").cabecalhos
    ruins = []
    for nome, valor in prometidos.items():
        chegou = recebidos.get(nome.lower())
        if chegou is None:
            ruins.append(f"{nome} nao chegou")
        elif nome.lower() == "content-security-policy":
            # connect-src leva o endereco da API, que no repositorio publico e um valor de exemplo: fica de fora
            quero, tenho = diretivas(valor), diretivas(chegou)
            ruins += [f"CSP {d} diferente" for d in quero if d != "connect-src" and quero[d] != tenho.get(d)]
        elif nome.lower() == "strict-transport-security":
            if not hsts_atende(valor, chegou):
                ruins.append(f"{nome} mais fraco que o do firebase.json")
        elif chegou.strip() != valor.strip():
            ruins.append(f"{nome} diferente do firebase.json")
    if ruins:
        raise AssertionError("; ".join(ruins))
    return f"{len(prometidos)} cabecalhos como o firebase.json promete"


def endereco_da_api(site: str) -> str:
    api = API_NO_CSP.search(buscar(f"{site}/sobre").cabecalhos.get("content-security-policy", ""))
    if api is None:
        raise AssertionError("o CSP do site nao tem o endereco da API")
    return api.group()


def conferir_api_fechada(site: str) -> str:
    api = endereco_da_api(site)
    leitura = buscar(api + "/prod/telemetry?device_id=vigia").status
    comando = buscar(api + "/prod/command", b"{}").status
    if (leitura, comando) != (401, 401):
        raise AssertionError(f"pedido sem login: leituras {leitura}, comandos {comando}; o certo e 401 nos dois")
    return "401 sem login, em leituras e em comandos"


def conferir_cors(site: str) -> str:
    """Pergunta que o navegador faz antes de um pedido entre sites (preflight), vinda de um site que nao e o nosso."""
    api = endereco_da_api(site)
    for rota, metodo in (("telemetry", "GET"), ("command", "POST")):
        r = buscar(f"{api}/prod/{rota}", metodo="OPTIONS",
                   extras={"Origin": ORIGEM_ESTRANHA, "Access-Control-Request-Method": metodo})
        if r.cabecalhos.get("access-control-allow-origin", "").strip() in ("*", ORIGEM_ESTRANHA):
            raise AssertionError(f"a rota {rota} da permissao de CORS a qualquer site")
    return "origem estranha sem permissao, em leituras e em comandos"


def rodar(site: str, versao: str, firebase: dict, pausa: float = PAUSA_S) -> list[tuple[str, bool, str]]:
    itens = [
        ("Pagina /sobre", lambda: conferir_pagina(site)),
        ("Versao no ar", lambda: conferir_versao(site, versao)),
        ("Cabecalhos de seguranca", lambda: conferir_cabecalhos(site, firebase)),
        ("API fechada sem login", lambda: conferir_api_fechada(site)),
        ("CORS so para o site", lambda: conferir_cors(site)),
    ]
    resultado = []
    for nome, conferir in itens:
        for tentativa in range(1, TENTATIVAS + 1):
            try:
                resultado.append((nome, True, conferir()))
                break
            except (AssertionError, ConnectionError) as e:
                if tentativa == TENTATIVAS:
                    resultado.append((nome, False, str(e)))
                else:
                    time.sleep(pausa)
    return resultado


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--site", required=True)
    ap.add_argument("--versao", required=True, help="versao da ultima tag web-v, sem o prefixo")
    ap.add_argument("--firebase", required=True, help="caminho do firebase.json publicado")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.versao):
        print("PARE: --versao precisa ser X.Y.Z")
        return 2
    firebase = json.loads(pathlib.Path(a.firebase).read_text(encoding="utf-8"))
    resultado = rodar(a.site.rstrip("/"), a.versao, firebase)
    print("| Item | Resultado | Detalhe |\n|---|---|---|")
    for nome, ok, detalhe in resultado:
        print(f"| {nome} | {'ok' if ok else 'FALHOU'} | {detalhe} |")
    return 0 if all(ok for _n, ok, _d in resultado) else 1


if __name__ == "__main__":
    sys.exit(main())
