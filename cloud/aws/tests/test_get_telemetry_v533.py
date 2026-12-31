"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da GetTelemetry v5.33.0 (2026-12-25, pacote `tel`
da auditoria das Lambdas de 23/12). Cada grupo nasceu de uma prova da auditoria que reproduzia o defeito:

  - ERR-CLASS-01: Firestore fora na conferência da posse -> 503 + Retry-After (antes 403), para o titular e
    para o convidado, sem ler a telemetria; recusa de verdade continua 403; DynamoDB limitando -> 503
    (antes 500); erro nosso continua 500.
  - SCH-FUTURE-TS-01: a "última leitura" (sem período) consulta `timestamp <= agora + 60 s`; leitura com o
    relógio adiantado não esconde mais as boas. Consulta por período não muda.
  - OBS-SKIP-01: dia de resumo ilegível gera o aviso `telemetry_rollup_day_unreadable`, 1 por pedido.
  - CFG-INT-01: variável numérica inválida ou fora da faixa volta ao padrão, com aviso só com o nome.

Rodar (da raiz do repositório): python backend/tests/test_get_telemetry_v533.py
"""
import contextlib
import io
import json
import os
import re
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

import test_get_telemetry_v530 as base  # noqa: E402  (mesmos falsos e o mesmo carregador da Lambda)
import test_get_telemetry_v531 as agg   # noqa: E402  (resumos gravados pela própria TelemetryRollup)

DEVICE, T0 = base.DEVICE, base.T0
AGORA = T0 + 5            # o relógio falso do _Base


class _FirestoreFora:
    def collection(self, name):
        raise RuntimeError("503 DEADLINE_EXCEEDED simulado, com detalhe-interno-que-nao-pode-sair")


def _logs(texto):
    linhas = []
    for linha in texto.splitlines():
        try:
            linhas.append(json.loads(linha))
        except ValueError:
            pass
    return linhas


# ====================================================================================== ERR-CLASS-01
class TestErroDeDependencia(base._Base):
    def _confere_503(self, resp, corpo):
        self.assertEqual(resp["statusCode"], 503, corpo)
        self.assertEqual(corpo["reason"], "dependency_unavailable")
        self.assertEqual(resp["headers"]["Retry-After"], str(self.mod.DEPENDENCY_RETRY_AFTER_SEC))
        self.assertEqual(corpo["retry_after_sec"], self.mod.DEPENDENCY_RETRY_AFTER_SEC)
        self.assertIn("Retry-After", resp["headers"]["Access-Control-Expose-Headers"])
        self.assertNotIn("detalhe-interno", resp["body"])

    def test_titular_com_firestore_fora_recebe_503_e_nada_e_lido(self):
        self.mod._get_firestore = lambda: _FirestoreFora()
        resp, corpo = self.chamar(base._evento())
        self._confere_503(resp, corpo)
        self.assertEqual(self.table.calls, [])

    def test_convidado_com_firestore_fora_recebe_503(self):
        self.mod._get_firestore = lambda: _FirestoreFora()
        resp, corpo = self.chamar(base._evento(uid=base.UID_CONV, demo=True))
        self._confere_503(resp, corpo)
        self.assertEqual(self.table.calls, [])

    def test_sem_cliente_do_firestore_tambem_tem_retry_after(self):
        self.mod._get_firestore = lambda: None
        resp, corpo = self.chamar(base._evento())
        self._confere_503(resp, corpo)

    def test_recusa_de_verdade_continua_403(self):
        resp, _ = self.chamar(base._evento(uid=base.UID_OUTRO))
        self.assertEqual(resp["statusCode"], 403)
        resp, _ = self.chamar(base._evento(uid=base.UID_CONV, demo=True, sid="sessao-que-nao-existe"))
        self.assertEqual(resp["statusCode"], 403)
        self.assertEqual(self.table.calls, [])

    def test_estacao_que_nao_existe_continua_403(self):
        del self.db.docs["devices/" + DEVICE]
        resp, _ = self.chamar(base._evento())
        self.assertEqual(resp["statusCode"], 403)

    def test_falha_passageira_nao_fica_guardada(self):
        bom = self.db
        self.mod._get_firestore = lambda: _FirestoreFora()
        self.assertEqual(self.chamar(base._evento())[0]["statusCode"], 503)
        self.mod._get_firestore = lambda: bom
        resp, corpo = self.chamar(base._evento())
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(corpo["count"], 1)

    def test_dynamodb_limitando_recebe_503_com_aviso_e_sem_erro(self):
        for codigo in ("ProvisionedThroughputExceededException", "ThrottlingException", "RequestLimitExceeded",
                       "InternalServerError", "ServiceUnavailable"):
            class _Tabela:
                def query(self, _codigo=codigo, **k):
                    raise base._ClientError(_codigo, "texto-interno-que-nao-pode-sair")
            self.mod.table = _Tabela()
            resp, corpo = self.chamar(base._evento())
            self._confere_503(resp, corpo)
            linhas = _logs(self.ultimo_log)
            self.assertTrue([x for x in linhas if x["event_name"] == "dynamo_query_throttled"], codigo)
            self.assertFalse([x for x in linhas if x["level"] == "ERROR"], codigo)
            self.assertNotIn("texto-interno", self.ultimo_log)

    def test_erro_que_nao_e_passageiro_continua_500(self):
        class _Tabela:
            def query(self, **k):
                raise base._ClientError("ValidationException")
        self.mod.table = _Tabela()
        resp, corpo = self.chamar(base._evento())
        self.assertEqual(resp["statusCode"], 500)
        self.assertNotIn("Retry-After", resp["headers"])


# ====================================================================================== SCH-FUTURE-TS-01
class _TabelaComTeto:
    """`table.query` que entende `device_id = X AND timestamp <= teto` e o BETWEEN; mais novos primeiro."""

    def __init__(self, items):
        self.items, self.calls = list(items), []

    def query(self, **params):
        self.calls.append(params)
        cond = params["KeyConditionExpression"]
        itens = sorted(self.items, key=lambda i: -int(i["timestamp"]))
        if cond.desc and cond.desc[0] == "and":
            for parte in cond.desc[1:]:
                if parte.desc and parte.desc[0] == "lte":
                    itens = [i for i in itens if int(i["timestamp"]) <= int(parte.desc[1])]
                if parte.desc and parte.desc[0] == "between":
                    itens = [i for i in itens if int(parte.desc[1]) <= int(i["timestamp"]) <= int(parte.desc[2])]
        return {"Items": [json.loads(json.dumps(i)) for i in itens[: params.get("Limit", 50)]]}


def _teto(chamada):
    cond = chamada["KeyConditionExpression"]
    for parte in cond.desc[1:]:
        if parte.desc and parte.desc[0] == "lte":
            return int(parte.desc[1])
    return None


class TestUltimaLeituraSemFuturo(base._Base):
    def setUp(self):
        super().setUp()
        self.tabela = _TabelaComTeto([
            base._linha(AGORA + 86400, 99),      # relógio da estação adiantado 1 dia
            base._linha(AGORA + 61, 98),         # 1 s além da tolerância
            base._linha(AGORA + 60, 3),          # dentro da tolerância: vale
            base._linha(AGORA - 30, 2),
            base._linha(AGORA - 60, 1),
        ])
        self.mod.table = self.tabela

    def test_leitura_do_futuro_nao_esconde_as_boas(self):
        resp, corpo = self.chamar(base._evento(params={"limit": "1"}))
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual([i["timestamp"] for i in corpo["data"]], [AGORA + 60])
        self.assertEqual(_teto(self.tabela.calls[0]), AGORA + 60)

    def test_lista_curta_vem_sem_as_do_futuro(self):
        resp, corpo = self.chamar(base._evento(params={"limit": "10"}))
        self.assertEqual([i["timestamp"] for i in corpo["data"]], [AGORA + 60, AGORA - 30, AGORA - 60])

    def test_consulta_por_periodo_nao_ganha_teto(self):
        resp, corpo = self.chamar(base._evento(params={"start_time": str(AGORA - 3600), "end_time": str(AGORA),
                                                       "limit": "50"}))
        self.assertEqual(resp["statusCode"], 200)
        self.assertIsNone(_teto(self.tabela.calls[0]))
        self.assertEqual([i["timestamp"] for i in corpo["data"]], [AGORA - 30, AGORA - 60])

    def test_tolerancia_configuravel_e_zero_vale(self):
        self.mod.MAX_FUTURE_CLOCK_SKEW_SEC = 0
        resp, corpo = self.chamar(base._evento(params={"limit": "1"}))
        self.assertEqual([i["timestamp"] for i in corpo["data"]], [AGORA - 30])
        self.assertEqual(_teto(self.tabela.calls[0]), AGORA)

    def test_convidado_tambem(self):
        resp, corpo = self.chamar(base._evento(uid=base.UID_CONV, demo=True, params={"limit": "1"}))
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual([i["timestamp"] for i in corpo["data"]], [AGORA + 60])


# ====================================================================================== OBS-SKIP-01
class TestDiaDeResumoIlegivel(agg._BaseAgg):
    def test_um_dia_ilegivel_gera_um_aviso_com_a_contagem(self):
        self.usar(agg._serie(agg.AGORA - 3 * 86400, agg.AGORA - 86400, passo=900))
        self.ddb.rollup["15m#2026-12-15"]["slots_z"] = {"B": b"lixo"}
        resp, corpo = self.pedir(agg.AGORA - 3 * 86400, agg.AGORA - 86400)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(corpo["agg"]["mode"], "rollup")
        avisos = [x for x in _logs(self.ultimo_log) if x["event_name"] == "telemetry_rollup_day_unreadable"]
        self.assertEqual(len(avisos), 1)
        self.assertEqual(avisos[0]["level"], "WARN")
        self.assertEqual(avisos[0]["days"], 1)
        self.assertGreaterEqual(avisos[0]["days_ok"], 1)

    def test_todos_ilegiveis_avisa_e_a_resposta_sai_pelo_caminho_antigo(self):
        self.usar(agg._serie(agg.AGORA - 86400, agg.AGORA))
        for item in self.ddb.rollup.values():
            item["slots_z"] = {"B": b"isto nao e zlib"}
        resp, corpo = self.pedir(agg.AGORA - 86400, agg.AGORA)
        self.assertEqual(resp["statusCode"], 200)
        avisos = [x for x in _logs(self.ultimo_log) if x["event_name"] == "telemetry_rollup_day_unreadable"]
        self.assertEqual(len(avisos), 1)
        self.assertEqual(avisos[0]["days"], len(self.ddb.rollup))
        self.assertEqual(avisos[0]["days_ok"], 0)

    def test_resumo_integro_nao_avisa(self):
        self.usar(agg._serie(agg.AGORA - 3 * 86400, agg.AGORA - 86400, passo=900))
        self.pedir(agg.AGORA - 3 * 86400, agg.AGORA - 86400)
        self.assertNotIn("telemetry_rollup_day_unreadable", self.ultimo_log)


# ====================================================================================== CFG-INT-01
PADROES = {
    "MAX_LIMIT": 200, "MAX_RANGE_LIMIT": 3000, "MAX_RAW_SCAN_ITEMS": 3000, "MAX_CHART_RAW_SCAN_ITEMS": 6000,
    "MAX_INTERNAL_DYNAMO_PAGES": 6, "MAX_TIME_WINDOW_SEC": 90 * 86400, "MAX_QUERY_TIME_SEC": 2.5,
    "SAFE_REMAINING_TIME_MS": 1800, "OWNERSHIP_CACHE_TTL_SEC": 30, "DEMO_OWNERSHIP_CACHE_TTL_SEC": 0,
    "TOKEN_TTL_SEC": 3600, "MAX_FUTURE_CLOCK_SKEW_SEC": 60,
}


class TestVariaveisNumericas(unittest.TestCase):
    def test_sem_variavel_vale_o_padrao(self):
        mod = base._load({nome: None for nome in PADROES})
        for nome, padrao in PADROES.items():
            self.assertEqual(getattr(mod, nome), padrao, nome)

    def test_valor_invalido_nao_impede_a_funcao_de_carregar(self):
        for lixo in ("abc", "", "  ", "1e3", "0x10", "-1", "99999999999", "nan", "inf"):
            mod = base._load({nome: lixo for nome in PADROES})
            for nome, padrao in PADROES.items():
                self.assertEqual(getattr(mod, nome), padrao, "%s=%r" % (nome, lixo))
        # número com vírgula decimal só vale na única variável que é em segundos com fração
        mod = base._load({nome: "12.5" for nome in PADROES})
        for nome, padrao in PADROES.items():
            self.assertEqual(getattr(mod, nome), 12.5 if nome == "MAX_QUERY_TIME_SEC" else padrao, nome)

    def test_valor_dentro_da_faixa_vale(self):
        mod = base._load({"MAX_LIMIT": "50", "MAX_QUERY_TIME_SEC": "1.25", "OWNERSHIP_CACHE_TTL_SEC": "0",
                          "MAX_FUTURE_CLOCK_SKEW_SEC": " 120 ", "TOKEN_TTL_SEC": "86400"})
        self.assertEqual((mod.MAX_LIMIT, mod.MAX_QUERY_TIME_SEC, mod.OWNERSHIP_CACHE_TTL_SEC,
                          mod.MAX_FUTURE_CLOCK_SKEW_SEC, mod.TOKEN_TTL_SEC), (50, 1.25, 0, 120, 86400))
        self.assertIsInstance(mod.MAX_LIMIT, int)

    def test_aviso_traz_so_o_nome(self):
        mod = base._load()
        antes = os.environ.get("MAX_LIMIT")
        os.environ["MAX_LIMIT"] = "valor-secreto-que-nao-pode-sair"
        saida = io.StringIO()
        try:
            with contextlib.redirect_stdout(saida):
                valor = mod._env_number("MAX_LIMIT", 200, 1, 1000)
        finally:
            if antes is None:
                os.environ.pop("MAX_LIMIT", None)
            else:
                os.environ["MAX_LIMIT"] = antes
        self.assertEqual(valor, 200)
        linhas = _logs(saida.getvalue())
        self.assertEqual([(x["level"], x["event_name"], x["name"]) for x in linhas],
                         [("WARN", "config_env_invalid", "MAX_LIMIT")])
        self.assertNotIn("valor-secreto", saida.getvalue())

    def test_limite_acima_do_teto_nao_abre_a_consulta(self):
        mod = base._load({"MAX_RAW_SCAN_ITEMS": "20001", "MAX_TIME_WINDOW_SEC": str(367 * 86400)})
        self.assertEqual(mod.MAX_RAW_SCAN_ITEMS, 3000)
        self.assertEqual(mod.MAX_TIME_WINDOW_SEC, 90 * 86400)


class TestVersao(unittest.TestCase):
    def test_versao_do_log_igual_a_do_cabecalho(self):
        with open(os.path.join(base.RAIZ, base.TEL_REL), encoding="utf-8") as fh:
            fonte = fh.read()
        cabecalho = re.search(r"^VERSAO: (v\d+\.\d+\.\d+)", fonte, re.M)
        no_log = re.search(r'"fw_backend": "(v\d+\.\d+\.\d+)"', fonte)
        self.assertEqual(cabecalho.group(1), "v5.33.0")
        self.assertEqual(no_log.group(1), "v5.33.0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
