#!/usr/bin/env python3
"""Testes do relatorio mensal das metas de servico (TA-88). Rodar: python3 -B tools/qa/test_slo_mensal.py

As duas nuvens sao de mentira e respondem no formato real. Nenhum pedido sai desta maquina.
Mudou o relatorio? `python3 -B tools/qa/test_slo_mensal.py --exemplo` atualiza o exemplo do documento.
"""
import contextlib
import io
import json
import os
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import slo_mensal as S  # noqa: E402

DOC = pathlib.Path(__file__).resolve().parents[2] / "docs" / "operacao" / "metas-de-servico.md"
MARCAS = ("<!-- exemplo:inicio -->\n", "<!-- exemplo:fim -->")
MES = "2026-11"
INI, FIM = S.faixa_do_mes(MES)
AGORA = FIM + 3600


def leitura(seq, ts, boot="A", valvula=0, resta=None, intervalo=30000):
    return {"seq": seq, "ts": ts, "boot": boot, "valvula": valvula, "resta_s": resta, "intervalo_ms": intervalo, "fila": 0}


def serie(n, inicio=INI, passo=30):
    return [leitura(100 + i, inicio + i * passo) for i in range(n)]


def comando(cid="c1", criado=INI + 100, acao="on", pedido=60, demora=1.0, aberta=60, **mais):
    c = {"command_id": cid, "origin": "manual", "requested_action": acao, "requested_duration": pedido,
         "created_at": float(criado), "created_epoch": int(criado), "last_status": "done"}
    if demora is not None:
        if acao == "on":
            c.update(started_at=criado + demora, finished_at=criado + demora + (aberta or 0),
                     water_start={"station_ts": int(criado + demora)}, water={"valve_open_s": aberta})
        else:
            c["finished_at"] = criado + demora
    c.update(mais)
    return {k: v for k, v in c.items() if v is not None}


def contar(*comandos, agora=AGORA):
    return S.analisar_comandos(comandos, INI, FIM, agora)


def partes(leituras=None, comandos=None, api=None):
    a = {"versao": S.VERSAO, "parte": "aws", "mes": MES, "estacao": "ESTACAO-1", "coletado": AGORA,
         "leituras": S.analisar_leituras(leituras if leituras is not None else serie(1000)),
         "api": api or {"pedidos": 1000, "erros": 0, "dias_ruins": {}}}
    g = {"versao": S.VERSAO, "parte": "google", "mes": MES, "estacao": "ESTACAO-1", "coletado": AGORA, "contato": AGORA - 120.0,
         "comandos": contar(*(comandos if comandos is not None else [comando(f"c{i}", INI + 1000 * i) for i in range(30)]))}
    return a, g


class Contas(unittest.TestCase):
    def test_mes(self):
        self.assertEqual((FIM - INI) // S.DIA, 30)
        self.assertEqual(S.hora(S.faixa_do_mes("2026-12")[1]), "2027-01-01 00:00:00Z")
        for ruim in ("2026-13", "2026-1", "26-01", "2026-12-01", "2026-12\n"):
            with self.subTest(mes=ruim), self.assertRaises(ValueError):
                S.faixa_do_mes(ruim)

    def test_orcamento_de_erro_no_limite(self):
        self.assertEqual(S.nota(396, 400, 99.0)["situacao"], "CUMPRIDA")
        self.assertEqual(S.nota(395, 400, 99.0)["situacao"], "NAO CUMPRIDA")
        self.assertEqual(S.nota(400, 400, 99.0)["permitidas"], 4)
        self.assertEqual(S.nota(999, 1000, 99.9)["situacao"], "CUMPRIDA")

    def test_nao_arredonda_para_100(self):
        self.assertEqual(S.nota(99999, 100000, 99.9)["pct"], 99.99)
        self.assertEqual(S.nota(57, 100, 99)["pct"], 57.0)

    def test_poucos_dados_nao_vira_porcentagem(self):
        self.assertEqual(S.nota(0, 0, 99)["situacao"], "POUCOS DADOS")
        self.assertIsNone(S.nota(18, 19, 99)["pct"])

    def test_percentil(self):
        self.assertEqual(S.percentil([3.0, 1.0, 2.0, 40.0], 50), 2.0)
        self.assertEqual(S.percentil([3.0, 1.0, 2.0, 40.0], 95), 40.0)
        self.assertIsNone(S.percentil([], 50))


class Leituras(unittest.TestCase):
    def test_sem_buraco(self):
        r = S.analisar_leituras(serie(100))
        self.assertEqual((r["gravadas"], r["faltando"], r["repetidas"], r["silencios"]), (100, 0, 0, []))

    def test_buraco_no_mesmo_boot(self):
        dados = [x for x in serie(100) if x["seq"] not in (150, 151)]
        r = S.analisar_leituras(dados)
        self.assertEqual(r["faltando"], 2)
        self.assertEqual(r["buracos"], [{"depois_de": INI + 49 * 30, "leituras": 2}])

    def test_pulo_do_reinicio(self):
        for pulados, faltando in ((10, 0), (11, 11)):
            with self.subTest(pulados=pulados):
                dados = [leitura(1, INI), leitura(2 + pulados, INI + 60, boot="B")]
                self.assertEqual(S.analisar_leituras(dados)["faltando"], faltando)

    def test_contagem_que_recomecou_nao_e_buraco(self):
        dados = [leitura(9000 + i, INI + i * 30) for i in range(3)] + [leitura(i, INI + 9000 + i * 30, "B") for i in range(3)]
        self.assertEqual(S.analisar_leituras(dados)["faltando"], 0)

    def test_repetida_e_fora_de_ordem(self):
        dados = serie(10)
        r = S.analisar_leituras([*reversed(dados), dados[3]])
        self.assertEqual((r["gravadas"], r["faltando"], r["repetidas"]), (10, 0, 1))

    def test_estacao_desligada_e_silencio_e_nao_perda(self):
        dados = [leitura(1, INI), leitura(2, INI + 7200, boot="B")]
        r = S.analisar_leituras(dados)
        self.assertEqual((r["faltando"], r["silencio_s"]), (0, 7200))
        com_15min = [leitura(1, INI, intervalo=900000), leitura(2, INI + 900, intervalo=900000)]
        self.assertEqual(S.analisar_leituras(com_15min)["silencios"], [])

    def test_uma_rega_longa_e_duas_regas_seguidas(self):
        uma = [leitura(i, INI + i * 30, valvula=1, resta=120 - i * 30) for i in range(4)]
        self.assertEqual([(a["de"], a["ate"]) for a in S.analisar_leituras(uma)["aberturas"]], [(INI, INI + 90)])
        duas = [leitura(1, INI, valvula=1, resta=20), leitura(2, INI + 30, valvula=1, resta=110)]
        self.assertEqual(len(S.analisar_leituras(duas)["aberturas"]), 2)

    def test_sem_nenhuma_leitura(self):
        r = S.analisar_leituras([])
        self.assertEqual((r["gravadas"], r["ultima"]), (0, None))


class Comandos(unittest.TestCase):
    def test_prazo(self):
        r = contar(comando("a", demora=5.0), comando("b", demora=5.1), comando("c", acao="off", demora=0.8))
        self.assertEqual((r["total"], r["no_prazo"], [f["command_id"] for f in r["falhas"]]), (3, 2, ["b"]))

    def test_nunca_confirmado_e_falha_mas_recente_espera(self):
        self.assertIsNone(contar(comando(demora=None, last_status="pending"))["falhas"][0]["demora_s"])
        r = contar(comando(demora=None), agora=INI + 100 + 60)
        self.assertEqual((r["total"], r["em_andamento"]), (0, 1))

    def test_recusa_da_estacao_e_confirmacao(self):
        r = contar(comando(demora=None, finished_at=INI + 101.0, last_status="failed", water={"valve_open_s": 0}))
        self.assertEqual((r["no_prazo"], r["intervalos"], r["valvula"]["sem_duracao_provada"]), (1, [], 0))

    def test_off_aceito_mas_nao_terminado_nao_e_confirmacao(self):
        self.assertEqual(contar(comando(acao="off", demora=None, started_at=INI + 101.0))["no_prazo"], 0)

    def test_fora_da_conta(self):
        r = contar(comando("ota", acao="ota", demora=300), comando("bot", origin="local_button"),
                   comando("velho", INI - 5), comando("novo", FIM + 5))
        self.assertEqual(r["total"], 0)
        self.assertEqual(len(r["intervalos"]), 3, "botao e comandos vizinhos do mes ainda explicam aberturas")

    def test_valvula_alem_do_pedido(self):
        for pedido, aberta, casos in ((60, 75, 0), (60, 76, 1), (900, 915, 0), (900, 916, 1), (5000, 1000, 1)):
            with self.subTest(pedido=pedido, aberta=aberta):
                self.assertEqual(len(contar(comando(pedido=pedido, aberta=aberta))["valvula"]["alem_do_pedido"]), casos)

    def test_comando_desconhecido_que_abriu(self):
        self.assertEqual(len(contar(comando(origin="unregistered"))["valvula"]["sem_dono"]), 1)

    def test_duracao_sem_prova_aparece(self):
        r = contar(comando(aberta=None))
        self.assertEqual(r["valvula"]["sem_duracao_provada"], 1)
        self.assertEqual(r["intervalos"], [[INI + 101, INI + 161]])


class Relatorio(unittest.TestCase):
    def test_mes_bom(self):
        texto, ok = S.montar(*partes())
        self.assertTrue(ok, texto)
        self.assertEqual(texto.count("✅ cumprida"), 4)
        self.assertNotIn("parcial", texto)

    def test_cada_meta_reprova_sozinha(self):
        lentos = [comando(f"c{i}", INI + 1000 * i, demora=9.0 if i == 7 else 1.0) for i in range(30)]
        casos = {
            "comando": partes(comandos=lentos),
            "leituras": partes(leituras=[x for x in serie(1000) if x["seq"] not in range(300, 310)]),
            "api": partes(api={"pedidos": 1000, "erros": 6, "dias_ruins": {"2026-11-03": 6}}),
        }
        for nome, p in casos.items():
            with self.subTest(meta=nome):
                texto, ok = S.montar(*p)
                self.assertFalse(ok)
                self.assertEqual(texto.count("❌ não cumprida"), 1, texto)

    def test_abertura_explicada_e_abertura_sem_registro(self):
        for quando, casos in ((INI + 100, 0), (INI + 500, 1)):
            dados = serie(1000)
            i = (quando - INI) // 30
            dados[i].update(valvula=1, resta_s=30)
            texto, ok = S.montar(*partes(leituras=dados, comandos=[comando(f"c{k}", INI + 100 + 1000 * k) for k in range(30)]))
            with self.subTest(quando=quando):
                self.assertEqual(ok, casos == 0, texto)
                self.assertIn(f"sem nenhum registro que explique: {casos}.", texto)

    def test_valvula_presa_aberta(self):
        """O comando pediu 60 s e nao ha duracao provada; a telemetria mostra 20 min aberta. Nao pode passar."""
        dados = serie(1000)
        for i in range(4, 45):
            dados[i].update(valvula=1, resta_s=max(0, 60 - (i - 4) * 30))
        texto, ok = S.montar(*partes(leituras=dados, comandos=[comando(aberta=None)]))
        self.assertFalse(ok)
        self.assertIn("1 pela telemetria", texto)
        self.assertRegex(texto, r"\| Segurança da válvula \| 0 casos \| 1 \|", "o mesmo caso nao pode contar duas vezes")

    def test_partes_que_nao_combinam(self):
        a, g = partes()
        for ruim in ((g, a), (a, {**g, "mes": "2026-10"}), (a, {**g, "estacao": "OUTRA"}), ({**a, "versao": 0}, g)):
            with self.assertRaises(ValueError):
                S.montar(*ruim)

    def test_mes_em_andamento_avisa(self):
        a, g = partes()
        self.assertIn("parcial", S.montar({**a, "coletado": FIM - 10}, g)[0])


class Nuvens(unittest.TestCase):
    ITEM = {"timestamp": {"N": str(INI + 5)}, "telemetry_seq": {"N": "7"}, "sys": {"M": {
        "boot_id": {"S": "B1"}, "valve_state": {"N": "1"}, "valve_remaining_s": {"N": "40"}, "tele_int_ms": {"N": "30000"},
        "pending_bytes": {"N": "0"}}}}

    def test_dynamo(self):
        pedidos = []

        def chamar(*args):
            pedidos.append(args)
            return {"Items": [self.ITEM] if len(pedidos) == 1 else []}

        r = list(S.ler_dynamo("E1", INI, FIM, chamar))
        self.assertEqual(r, [{"ts": INI + 5, "seq": 7, "boot": "B1", "valvula": 1, "resta_s": 40, "intervalo_ms": 30000, "fila": 0}])
        self.assertEqual(len(pedidos), 30)
        faixas = [json.loads(p[p.index("--expression-attribute-values") + 1]) for p in pedidos]
        self.assertEqual(int(faixas[0][":b"]["N"]) + 1, int(faixas[1][":a"]["N"]), "os dias nao se sobrepoem")
        self.assertEqual(S.leitura_do_dynamo({"timestamp": {"N": "5"}})["seq"], None)

    def chamar_api(self, *args):
        if args[1] == "get-rest-apis":
            return {"items": [{"id": "segredo1", "name": "outra"}, {"id": "segredo2", "name": "principal"}]}
        if args[1] == "get-stages":
            return {"item": [{"stageName": "prod" if args[-1] == "segredo2" else "dev"}]}
        self.assertIn("Name=ApiName,Value=principal", args)
        n = {"Count": 500, "5XXError": 2}[args[args.index("--metric-name") + 1]]
        return {"Datapoints": [{"Timestamp": "2026-11-02T00:00:00+00:00", "Sum": float(n)}]}

    def test_api_nao_deixa_escapar_o_endereco(self):
        r = S.ler_api(INI, FIM, "prod", self.chamar_api)
        self.assertEqual(r, {"pedidos": 500, "erros": 2, "dias_ruins": {"2026-11-02": 2}})
        self.assertNotIn("segredo", json.dumps(r))
        with self.assertRaises(RuntimeError):
            S.ler_api(INI, FIM, "inexistente", self.chamar_api)

    def test_valores_do_firestore(self):
        self.assertEqual(S.valor({"timestampValue": "2026-11-01T00:00:00Z"}), INI)
        self.assertAlmostEqual(S.valor({"timestampValue": "2026-11-01T00:00:01.5Z"}), INI + 1.5)
        self.assertAlmostEqual(S.valor({"timestampValue": "2026-11-01T00:00:01.123456789Z"}), INI + 1.123456, places=5)
        self.assertEqual(S.valor({"mapValue": {"fields": {"a": {"integerValue": "3"}}}}), {"a": 3})
        self.assertIsNone(S.valor({"nullValue": None}))

    def test_comandos_do_firestore(self):
        corpos = []

        def consultar(url, token, corpo=None):
            corpos.append(corpo)
            doc = {"document": {"fields": {"command_id": {"stringValue": "x"}, "created_epoch": {"integerValue": str(INI)}}}}
            return [doc, {"readTime": "t"}] if len(corpos) == 1 else [{"readTime": "t"}]

        self.assertEqual(list(S.ler_comandos("E1", INI, FIM, consultar, "t")), [{"command_id": "x", "created_epoch": INI}])
        self.assertEqual(len(corpos), 30)
        with mock.patch.object(S, "LIMITE_CONSULTA", 1), self.assertRaises(RuntimeError):
            corpos.clear()
            list(S.ler_comandos("E1", INI, FIM, consultar, "t"))

    def test_travas_contra_escrita(self):
        with mock.patch.object(S.subprocess, "run", side_effect=AssertionError("nao podia chamar")):
            for args in (("dynamodb", "delete-item"), ("dynamodb", "put-item"), ("lambda", "invoke")):
                with self.assertRaisesRegex(RuntimeError, "TRAVA"):
                    S.aws(*args)
        with mock.patch.object(S.urllib.request, "urlopen", side_effect=AssertionError("nao podia chamar")):
            for url in ("https://firestore.googleapis.com/v1/x:commit", "https://exemplo.invalid/:runQuery"):
                with self.assertRaisesRegex(RuntimeError, "TRAVA"):
                    S.consultar_firestore(url, "t", {})

    def test_erro_da_aws_mostra_so_o_codigo(self):
        falha = mock.Mock(returncode=254, stdout="", stderr="An error occurred (AccessDeniedException): DETALHE-INTERNO")
        with mock.patch.object(S.subprocess, "run", return_value=falha), self.assertRaises(RuntimeError) as e:
            S.aws("dynamodb", "query")
        self.assertIn("AccessDeniedException", str(e.exception))
        self.assertNotIn("DETALHE-INTERNO", str(e.exception))


class LinhaDeComando(unittest.TestCase):
    def rodar(self, *args):
        saida, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
            codigo = S.main(list(args))
        return codigo, saida.getvalue() + erro.getvalue()

    def test_do_comeco_ao_fim(self):
        with tempfile.TemporaryDirectory() as tmp:
            antes = os.getcwd()
            os.chdir(tmp)
            try:
                with mock.patch.object(S, "ler_dynamo", return_value=[]), \
                        mock.patch.object(S, "ler_api", return_value={"pedidos": 0, "erros": 0, "dias_ruins": {}}):
                    self.assertEqual(self.rodar("aws", "--mes", MES, "--estacao", "E1")[0], 0)
                with mock.patch.object(S, "ler_comandos", return_value=[]), mock.patch.object(S, "_token", return_value="t"), \
                        mock.patch.object(S, "ler_contato", return_value=None):
                    self.assertEqual(self.rodar("google", "--mes", MES, "--estacao", "E1")[0], 0)
                codigo, texto = self.rodar("juntar", f"slo_{MES}_aws.json", f"slo_{MES}_google.json")
                self.assertEqual(codigo, 0)
                self.assertEqual(texto.count("⚪ poucos dados"), 3)
                self.assertTrue(pathlib.Path(f"slo_{MES}.md").exists())
            finally:
                os.chdir(antes)

    def test_pedido_invalido_para(self):
        for args in (("aws", "--mes", "2026-13", "--estacao", "E1"), ("aws", "--mes", MES, "--estacao", "../x"),
                     ("google", "--mes", "2099-01", "--estacao", "E1"), ("juntar", "nao-existe.json", "nao-existe.json")):
            with self.subTest(args=args):
                codigo, texto = self.rodar(*args)
                self.assertEqual(codigo, 2)
                self.assertIn("PARADO", texto)


def exemplo() -> str:
    """Mes inventado, com um caso de cada tipo, para o documento."""
    dados = [x for x in serie(86400) if x["seq"] not in (40100, 40101)]
    comandos = [comando(f"exemplo-{i}", INI + 6000 * i, demora=1.0 + (i % 7) / 5) for i in range(400)]
    comandos[120] = comando("exemplo-120", INI + 720000, demora=None, last_status="pending")
    comandos[300] = comando("exemplo-300", INI + 1800000, demora=7.4)
    texto, _ = S.montar(*partes(dados, comandos, {"pedidos": 5210, "erros": 3, "dias_ruins": {"2026-11-09": 3}}))
    return "```markdown\n" + texto + "```\n"


class Documento(unittest.TestCase):
    def test_metas_iguais_no_documento_e_no_codigo(self):
        texto = DOC.read_text(encoding="utf-8")
        alvo = {m[0]: m[1] for m in re.findall(r"^\| (Comando confirmado|Leituras gravadas|API no ar) \| ([\d,]+) %", texto, re.M)}
        esperado = {"Comando confirmado": S.META_COMANDO_PCT, "Leituras gravadas": S.META_LEITURAS_PCT, "API no ar": S.META_API_PCT}
        self.assertEqual({k: float(v.replace(",", ".")) for k, v in alvo.items()}, esperado)
        self.assertIn(f"em até {S.COMANDO_PRAZO_S:.0f} s", texto)
        self.assertIn(f"de {S.TETO_VALVULA_S} s", texto)
        self.assertIn(f"menos de {S.MINIMO} eventos", texto)

    def test_exemplo_em_dia(self):
        bloco = DOC.read_text(encoding="utf-8").split(MARCAS[0])[1].split(MARCAS[1])[0]
        self.assertEqual(bloco, exemplo(), "rode tools/qa/test_slo_mensal.py --exemplo")


if __name__ == "__main__":
    if sys.argv[1:] == ["--exemplo"]:
        t = DOC.read_text(encoding="utf-8")
        DOC.write_text(t.split(MARCAS[0])[0] + MARCAS[0] + exemplo() + MARCAS[1] + t.split(MARCAS[1])[1], encoding="utf-8")
    else:
        unittest.main(verbosity=1)
