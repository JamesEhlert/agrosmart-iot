#!/usr/bin/env python3
"""Testes das ferramentas de qualidade do CI (TA-86): piso de cobertura, tamanho de arquivo e vigia do site.

Rodar (na raiz do repositorio publico): python3 -B tools/qa/test_qa.py
O vigia e testado contra um servidor HTTP de mentira nesta maquina: nenhum pedido sai para a internet.
"""
import contextlib
import datetime
import http.server
import io
import json
import pathlib
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import analise_cpp as A  # noqa: E402
import calendario as K  # noqa: E402
import conferir_cobertura as C  # noqa: E402
import conferir_relogios as R  # noqa: E402
import custos as M  # noqa: E402
import rastreabilidade as B  # noqa: E402
import tamanho_arquivos as T  # noqa: E402
import vigia_site as V  # noqa: E402


@unittest.skipUnless(shutil.which("cppcheck"), "cppcheck nao instalado")
class AnaliseCpp(unittest.TestCase):
    def analisar(self, corpo: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            raiz = pathlib.Path(tmp)
            for pasta in ("firmware/include", "firmware/src", "supervisor-c3/src", "supervisor-c3/include"):
                (raiz / pasta).mkdir(parents=True)
            (raiz / "firmware/include/secrets.example.h").write_text("#define REDE \"exemplo\"\n")
            (raiz / "supervisor-c3/src/main.cpp").write_text("int main() { return 0; }\n")
            (raiz / "firmware/src/a.cpp").write_text('#include "secrets.h"\n#ifndef REDE\n#error sem segredo\n#endif\n' + corpo)
            return A.analisar(raiz)

    def test_codigo_limpo(self):
        self.assertEqual(self.analisar("int soma(int a, int b) { return a + b; }\n"), (0, ""))

    def test_defeito_plantado_reprova(self):
        for corpo, regra in (("int f() { int v[3] = {0}; return v[3]; }\n", "arrayIndexOutOfBounds"),
                             ("int f() { int x; return x; }\n", "uninitvar")):
            with self.subTest(regra=regra):
                codigo, texto = self.analisar(corpo)
                self.assertEqual(codigo, 1)
                self.assertIn(regra, texto)


class Cobertura(unittest.TestCase):
    LISTA = {"piso_de_arquivo_novo": 80, "arquivos": {"F/a.py": 70, "F/b.py": 50}}

    def test_mesmo_nome_no_publico_e_no_privado(self):
        self.assertEqual(C.chave("cloud/aws/lambdas/F/a.py"), C.chave("/x/backend/LambdasFuncs/F/a.py"))

    def test_acima_do_piso_passa(self):
        self.assertEqual(C.conferir({"F/a.py": 70.0, "F/b.py": 91.2}, self.LISTA)[1], [])

    def test_cair_reprova_mesmo_com_o_outro_subindo(self):
        problemas = C.conferir({"F/a.py": 69.9, "F/b.py": 100.0}, self.LISTA)[1]
        self.assertEqual(len(problemas), 1)
        self.assertIn("F/a.py", problemas[0])

    def test_arquivo_novo_tem_piso_proprio(self):
        self.assertEqual(len(C.conferir({"F/a.py": 70.0, "F/b.py": 50.0, "F/novo.py": 79.0}, self.LISTA)[1]), 1)

    def test_arquivo_que_sumiu_reprova(self):
        self.assertIn("nao apareceu", C.conferir({"F/a.py": 70.0}, self.LISTA)[1][0])

    def test_subir_nunca_desce(self):
        nova = C.subir({"F/a.py": 60.0, "F/b.py": 90.9}, self.LISTA)
        self.assertEqual(nova["arquivos"], {"F/a.py": 70, "F/b.py": 89})


class Tamanho(unittest.TestCase):
    LISTA = {"limite": 100, "excecoes": [{"arquivo": "velho.py", "teto": 300, "motivo": "x"}]}

    def test_casos(self):
        casos = [({"p/velho.py": 300, "p/novo.py": 100}, 0), ({"p/velho.py": 301}, 1), ({"p/velho.py": 200, "p/novo.py": 101}, 1),
                 ({"p/velho.py": 90}, 1), ({"p/novo.py": 10}, 1)]
        for tamanhos, esperado in casos:
            with self.subTest(tamanhos=tamanhos):
                self.assertEqual(len(T.conferir(tamanhos, self.LISTA)), esperado)


class Calendario(unittest.TestCase):
    def test_estados(self):
        hoje = datetime.date(2027, 1, 1)
        itens = [{"id": "a", "limite": "2027-05-02"}, {"id": "b", "limite": "2027-05-01"}, {"id": "c", "limite": "2027-01-01"},
                 {"id": "d", "limite": "2026-12-31"}, {"id": "e", "limite": "2020-01-01", "aceito": "ADR"}]
        self.assertEqual({i["id"]: estado for i, _d, estado in K.avaliar(itens, hoje)},
                         {"a": "ok", "b": "avisar", "c": "avisar", "d": "vencido", "e": "aceito"})

    def test_lista_de_verdade(self):
        itens = json.loads(K.LISTA.read_text(encoding="utf-8"))["itens"]
        for item in itens:
            datetime.date.fromisoformat(item["limite"])
            self.assertTrue(item["fonte"].startswith("https://") and item["acao"] and item["depois"], item["id"])
            if item.get("aceito"):
                self.assertTrue((K.LISTA.parents[2] / item["aceito"]).is_file(), item["aceito"])
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            self.assertEqual(K.main(["--hoje", "2030-01-01"]), 1)
        self.assertIn("::error::PY-313", saida.getvalue())


class Custos(unittest.TestCase):
    def test_documento_tem_as_tabelas_do_script(self):
        texto = M.DOC.read_text(encoding="utf-8")
        self.assertTrue(M.conferir(texto), "rode tools/qa/custos.py e cole em docs/operacao/custos.md")
        self.assertFalse(M.conferir(texto.replace("US$ por mês:**", "US$:**", 1)))
        self.assertFalse(M.conferir("sem as marcas"))

    def test_conta_feita_a_mao(self):
        """1 estacao, 30 s: 86.400 leituras no mes, 2 unidades por gravacao, mais 288 resumos por dia de 3 unidades."""
        uso = M.volumes(1, 30)
        self.assertEqual(uso["ddb_gravacao"], 86_400 * 2 + 288 * 30 * 3)
        self.assertEqual(uso["iot_minuto_conectado"], 43_200)
        partes = dict(M.custo(1, 30))
        self.assertEqual(partes["Lambda"], 0)  # cabe na parte gratuita
        self.assertAlmostEqual(partes["DynamoDB (cópia contínua, PITR)"], 86_400 * 30.4 / 30 * 12 * 1.2e-6 * 0.20, places=4)

    def test_mais_estacoes_nunca_custam_menos(self):
        for intervalo, _ in M.CENARIOS:
            totais = [sum(v for _, v in M.custo(n, intervalo)) for n in (1, 10, 100, 1000)]
            self.assertEqual(totais, sorted(totais))


class Relogios(unittest.TestCase):
    def test_le_as_tres_linguagens(self):
        self.assertEqual(R.valor('TTL = _env_int("TTL", 45, min_val=20)', "TTL"), 45)
        self.assertEqual(R.valor("static constexpr uint32_t A_MS = 6UL * 3600UL * 1000UL; // 6 h", "A_MS"), 21_600_000)
        self.assertEqual(R.valor("constexpr uint32_t K = 30UL;\nconstexpr uint32_t B_MS = (2UL * K + 15UL) * 1000UL;", "B_MS"), 75_000)
        self.assertEqual(R.valor("export const C_MS = 65 * 60_000;", "C_MS"), 3_900_000)
        for ruim in ("const D = f(1);", "const OUTRA = 1;"):
            with self.assertRaises(ValueError):
                R.valor(ruim, "D")

    def test_valor_diferente_e_linha_ilegivel_reprovam(self):
        with tempfile.TemporaryDirectory() as d:
            raiz = pathlib.Path(d)
            doc = raiz / R.DOCUMENTO
            doc.parent.mkdir(parents=True)
            (raiz / "a.ts").write_text("const X_MS = 20_000;\n", encoding="utf-8")
            base = "<!-- relogios:inicio -->\n| R | V | N | A |\n|---|---|---|---|\n{}\n<!-- relogios:fim -->\n"
            doc.write_text(base.format("| Espera | 20 s | `X_MS` | `a.ts` |"), encoding="utf-8")
            self.assertEqual(R.conferir(raiz), (1, []))
            doc.write_text(base.format("| Espera | 21 s | `X_MS` | `a.ts` |"), encoding="utf-8")
            self.assertEqual(len(R.conferir(raiz)[1]), 1)
            doc.write_text(base.format("| Espera | vinte | `X_MS` | `a.ts` |"), encoding="utf-8")
            with self.assertRaises(ValueError):
                R.conferir(raiz)


class Rastreabilidade(unittest.TestCase):
    def test_situacoes_e_problemas(self):
        linha = "| {} | Regra | Codigo | {} |"
        doc = "\n".join([linha.format("RN-001", "[`a`](../../t/a.py)"), linha.format("RN-002", "R03–R05. Firmware: lacuna"),
                         linha.format("RN-003", "Lacuna"), linha.format("RN-004", "confia"), linha.format("RN-001", "R09"),
                         linha.format("RN-005", "[`b`](../../t/sumiu.py)"), "| `campo` | 0 a 1 | RN-001 |"])
        situacao, problemas = B.analisar(doc, lambda a: a == "t/a.py", {3, 4, 5})
        self.assertEqual(situacao, {"RN-001": "provada", "RN-002": "em parte", "RN-003": "lacuna", "RN-004": "lacuna",
                                    "RN-005": "provada"})
        self.assertEqual(problemas, ["RN-004: sem teste e sem a palavra lacuna", "RN-001: numero repetido",
                                     "RN-001: o teste R09 das regras nao existe", "RN-005: o teste t/sumiu.py nao existe"])


CSP = ("default-src 'self'; script-src 'self'; connect-src 'self' https://abc123.execute-api.us-east-2.amazonaws.com "
       "https://api.open-meteo.com; frame-ancestors 'none';")
FIREBASE = {"hosting": {"headers": [
    {"source": "**", "headers": [{"key": "X-Frame-Options", "value": "DENY"},
                                 {"key": "Content-Security-Policy", "value": CSP.replace("abc123", "your-api-id")}]},
    {"source": "/assets/**", "headers": [{"key": "Cache-Control", "value": "immutable"}]}]}}


class Vigia(unittest.TestCase):
    """O site e de mentira; so a chamada a API (fora da maquina) e trocada, guardando o que foi pedido."""

    def setUp(self):
        teste = self
        self.versao, self.csp, self.xfo, self.pagina = "5.88.0", CSP, "DENY", b'<title>AgroSmart</title><div id="root"></div>'
        self.api_status = {"telemetry": 401, "command": 401}
        self.pedidos_api = []
        self.cors = "https://agrosmart.example"

        class Site(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                corpo = json.dumps({"version": teste.versao}).encode() if self.path.startswith("/version.json") else teste.pagina
                self.send_response(200)
                self.send_header("Content-Security-Policy", teste.csp)
                if teste.xfo:
                    self.send_header("X-Frame-Options", teste.xfo)
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.site = f"http://127.0.0.1:{self.srv.server_port}"
        verdadeira = V.buscar

        def buscar(url, dados=None, extras=None, metodo=None):
            if "execute-api" in url and metodo == "OPTIONS":
                return V.Resposta(200, {"Access-Control-Allow-Origin": extras["Origin"] if self.cors == "eco" else self.cors}, b"")
            if "execute-api" in url:
                self.pedidos_api.append((url, dados))
                return V.Resposta(self.api_status["command" if "/command" in url else "telemetry"], {}, b"")
            return verdadeira(url, dados)

        p = mock.patch.object(V, "buscar", buscar)
        p.start()
        self.addCleanup(p.stop)

    def falhas(self, versao="5.88.0"):
        resultado = V.rodar(self.site, versao, FIREBASE, pausa=0)
        self.assertNotIn("abc123", json.dumps(resultado), "o endereco da API apareceu no resultado")
        return {nome: detalhe for nome, ok, detalhe in resultado if not ok}

    def test_tudo_certo(self):
        self.assertEqual(self.falhas(), {})
        self.assertEqual(len(self.pedidos_api), 2)

    def test_versao_errada(self):
        self.versao = "5.87.0"
        self.assertEqual(list(self.falhas()), ["Versao no ar"])

    def test_pagina_que_nao_e_o_site(self):
        self.pagina = b"<h1>Site Not Found</h1>"
        self.assertEqual(list(self.falhas()), ["Pagina /sobre"])

    def test_cabecalho_que_sumiu_e_csp_afrouxado(self):
        self.xfo, self.csp = None, CSP.replace("script-src 'self'", "script-src 'self' 'unsafe-inline'")
        detalhe = self.falhas()["Cabecalhos de seguranca"]
        self.assertIn("X-Frame-Options nao chegou", detalhe)
        self.assertIn("CSP script-src diferente", detalhe)

    def test_hsts_igual_ou_mais_forte(self):
        prometido = "max-age=31536000; includeSubDomains; preload"
        for chegou, certo in (("max-age=31556926; includeSubDomains; preload", True), (prometido, True),
                              ("max-age=300; includeSubDomains; preload", False), ("max-age=31556926", False), ("", False)):
            with self.subTest(chegou=chegou):
                self.assertEqual(V.hsts_atende(prometido, chegou), certo)

    def test_api_aberta_reprova(self):
        for rota in ("telemetry", "command"):
            with self.subTest(rota=rota):
                self.api_status = {"telemetry": 401, "command": 401, rota: 200}
                self.assertEqual(list(self.falhas()), ["API fechada sem login"])

    def test_cors_aberto_reprova(self):
        for self.cors in ("*", "eco"):
            with self.subTest(cors=self.cors):
                self.assertEqual(list(self.falhas()), ["CORS so para o site"])

    def test_site_fora_do_ar_nao_imprime_endereco(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.assertEqual(len(self.falhas()), 5)


if __name__ == "__main__":
    unittest.main(verbosity=1)
