"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da GetTelemetry v5.31.0 (DATA-01, 2026-12-18):

  - sem `agg`, nada muda (a tabela de resumos nem é consultada);
  - `agg=auto` em período longo lê os resumos de 15 min (gravados aqui pela própria Lambda TelemetryRollup,
    para provar que quem grava e quem lê usam o mesmo formato) e só os últimos minutos da leitura bruta;
  - o intervalo é escolhido para caber no número de pontos pedido; média ponderada, mínima das mínimas e
    máxima das máximas; intervalos alinhados ao fuso da estação;
  - período curto (até 6 h) continua na leitura bruta, agora com média/mín/máx em vez de 1 a cada N;
  - resumo fora do ar, sem permissão, corrompido ou vazio: a resposta sai pelo caminho antigo;
  - entradas inválidas -> 400; outra conta -> 403 sem nenhuma leitura; convidado recebe os pontos projetados.

Rodar (da raiz do repositório): python backend/tests/test_get_telemetry_v531.py
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import unittest
from decimal import Decimal

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

import test_get_telemetry_v530 as base  # noqa: E402  (mesmos falsos e o mesmo carregador da Lambda)

RAIZ = base.RAIZ
ROLLUP_REL = base.LAMBDAS_DIR + "/AgroSmart_V5_TelemetryRollup/AgroSmart_V5_TelemetryRollup.py"
DEVICE = base.DEVICE
UID_DONO, UID_OUTRO, UID_CONV = base.UID_DONO, base.UID_OUTRO, base.UID_CONV
DIA0 = 1797292800          # 2026-12-15T00:00:00Z
AGORA = DIA0 + 2 * 86400 + 20 * 3600 + 7 * 60   # 2026-12-17T20:07:00Z


def _carregar_rollup():
    """A Lambda que GRAVA os resumos, carregada com os mesmos módulos falsos do boto3."""
    antes = {n: sys.modules.get(n) for n in base._MEUS_STUBS}
    sys.modules.update(base._MEUS_STUBS)
    try:
        spec = importlib.util.spec_from_file_location("rollup_para_v531", os.path.join(RAIZ, ROLLUP_REL))
        mod = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(mod)
    finally:
        for n, m in antes.items():
            if m is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = m
    return mod


ROLLUP = _carregar_rollup()


def _bruta(ts, soil=41.0, temp=27.5, hum=55.0, pres=1007.25, light=30, uv=1.5, soil_fault=False, aht_ok=True):
    """Leitura bruta como o `table.query` do boto3 devolve (números em Decimal)."""
    return {
        "device_id": DEVICE, "timestamp": Decimal(ts), "telemetry_seq": Decimal(ts % 100000),
        "sensors": {"soil_moisture": Decimal(str(soil)), "air_temp": Decimal(str(temp)),
                    "air_humidity": Decimal(str(hum)), "pressure_hpa": Decimal(str(pres)),
                    "light_level": Decimal(light), "rain_pct": Decimal(0), "uv_index": Decimal(str(uv)),
                    "soil_fault": soil_fault, "soil_raw": Decimal(2100)},
        "sys": {"aht_ok": aht_ok, "fw": "5.35.0", "heap": Decimal(44000), "heap_min": Decimal(23400), "boot_id": "b1"},
    }


class TabelaBruta:
    """`table.query` com a condição `device_id = X AND timestamp BETWEEN a AND b`, mais novos primeiro."""

    def __init__(self, items):
        self.items, self.calls = list(items), []

    @staticmethod
    def _faixa(cond):
        if cond.desc and cond.desc[0] == "and":
            for parte in cond.desc[1:]:
                if parte.desc and parte.desc[0] == "between":
                    return int(parte.desc[1]), int(parte.desc[2])
        return None

    def query(self, **params):
        self.calls.append(params)
        faixa = self._faixa(params["KeyConditionExpression"])
        itens = sorted(self.items, key=lambda i: -int(i["timestamp"]))
        if faixa:
            itens = [i for i in itens if faixa[0] <= int(i["timestamp"]) <= faixa[1]]
        return {"Items": itens[: params.get("Limit", 50)]}


class DdbComResumos(base.FakeDdb):
    """Limite de pedidos (UpdateItem) + Query da tabela de resumos (cliente de baixo nível)."""

    def __init__(self):
        super().__init__()
        self.rollup = {}       # bucket -> item
        self.consultas = []
        self.erro_query = None
        self.lek_sempre = False

    def query(self, **kw):
        self.consultas.append(kw)
        if self.erro_query:
            raise self.erro_query
        vals = kw["ExpressionAttributeValues"]
        a, b = vals[":a"]["S"], vals[":b"]["S"]
        itens = [self.rollup[k] for k in sorted(self.rollup, reverse=True) if a <= k <= b]
        resp = {"Items": itens}
        if self.lek_sempre:
            resp["LastEvaluatedKey"] = {"device_id": {"S": DEVICE}, "bucket": {"S": a}}
        return resp


def _gravar_resumos(ddb, brutas):
    """Resume as leituras com a função da Lambda TelemetryRollup e guarda os itens (1 por dia)."""
    baixo_nivel = []
    for it in brutas:
        s = it["sensors"]
        baixo_nivel.append({
            "timestamp": {"N": str(int(it["timestamp"]))},
            "sensors": {"M": {k: ({"BOOL": v} if isinstance(v, bool) else {"N": str(v)}) for k, v in s.items()}},
            "sys": {"M": {"aht_ok": {"BOOL": bool(it["sys"].get("aht_ok", True))}}},
        })
    dias = sorted({ROLLUP.day_of_ts(int(i["timestamp"]["N"])) for i in baixo_nivel})
    for dia in dias:
        payload = ROLLUP.empty_payload()
        ROLLUP.aggregate_into(payload, range(ROLLUP.SLOTS_PER_DAY), baixo_nivel, ROLLUP.day_start_ts(dia))
        item = ROLLUP.build_item(DEVICE, dia, payload, 1, AGORA - 120)
        ddb.rollup[item["bucket"]["S"]] = item


class _BaseAgg(base._Base):
    AGORA = AGORA

    def setUp(self):
        super().setUp()
        self.relogio.agora = float(self.AGORA)
        self.ddb = DdbComResumos()
        self.mod.ddb_client = self.ddb
        self.usar([])

    def usar(self, brutas, resumir=True):
        self.brutas = brutas
        self.table = TabelaBruta(brutas)
        self.mod.table = self.table
        self.ddb.rollup.clear()
        if resumir:
            _gravar_resumos(self.ddb, brutas)

    def pedir(self, ini, fim, uid=UID_DONO, demo=False, **extra):
        params = {"start_time": str(ini), "end_time": str(fim), "limit": "3000", "downsample": "240", "agg": "auto"}
        params.update(extra)
        params = {k: v for k, v in params.items() if v is not None}
        return self.chamar(base._evento(uid=uid, params=params, demo=demo))


def _serie(ini, fim, passo=30, soil=lambda ts: 40.0, **kw):
    return [_bruta(ts, soil=soil(ts), **kw) for ts in range(ini, fim, passo)]


# ====================================================================================== sem `agg`
class TestSemAggNadaMuda(_BaseAgg):
    def test_consulta_antiga_nao_toca_nos_resumos(self):
        self.usar(_serie(AGORA - 86400, AGORA))
        resp, corpo = self.pedir(AGORA - 86400, AGORA, agg=None, downsample="180")
        self.assertEqual(resp["statusCode"], 200)
        self.assertNotIn("agg", corpo)
        self.assertEqual(self.ddb.consultas, [])
        self.assertEqual(corpo["count"], 180)
        self.assertTrue(corpo["downsampled"])
        self.assertEqual(self.table.calls[0]["ProjectionExpression"], "device_id, #ts, #sensors")
        self.assertNotIn("agg", corpo["data"][0])

    def test_janela_de_91_dias_sem_agg_continua_recusada(self):
        resp, corpo = self.pedir(AGORA - 91 * 86400, AGORA, agg=None)
        self.assertEqual(resp["statusCode"], 400)
        self.assertIn("90 dias", corpo["error"])


# ====================================================================================== período longo
class TestResumos(_BaseAgg):
    def test_24h_le_dois_itens_de_resumo_e_so_o_fim_da_leitura_bruta(self):
        self.usar(_serie(AGORA - 2 * 86400, AGORA, soil=lambda ts: 40.0 + ((ts // 900) % 4)))
        resp, corpo = self.pedir(AGORA - 86400, AGORA, tz="-180")
        self.assertEqual(resp["statusCode"], 200)
        # 1 consulta aos resumos, pelos 2 dias UTC que o período toca
        self.assertEqual(len(self.ddb.consultas), 1)
        vals = self.ddb.consultas[0]["ExpressionAttributeValues"]
        self.assertEqual((vals[":d"]["S"], vals[":a"]["S"], vals[":b"]["S"]), (DEVICE, "15m#2026-12-16", "15m#2026-12-17"))
        self.assertEqual(self.ddb.consultas[0]["TableName"], "AgroTelemetryRollup_V5")
        # leitura bruta: só a cauda (do início do intervalo de 15 min de 30 min atrás até agora)
        self.assertEqual(len(self.table.calls), 1)
        cauda = TabelaBruta._faixa(self.table.calls[0]["KeyConditionExpression"])
        self.assertEqual(cauda, (((AGORA - 1800) // 900) * 900, AGORA))
        self.assertLessEqual(self.table.calls[0]["Limit"], 400)
        self.assertIn("#sy.aht_ok", self.table.calls[0]["ProjectionExpression"])
        # resposta
        self.assertEqual(corpo["agg"]["mode"], "rollup")
        self.assertEqual(corpo["agg"]["bucket_s"], 900)
        self.assertEqual(corpo["agg"]["days"], 2)
        self.assertEqual(corpo["agg"]["tz_min"], -180)
        self.assertEqual(corpo["count"], 97)            # 24 h + o intervalo onde o período começa
        self.assertTrue(corpo["downsampled"])
        self.assertFalse(corpo["partial_window"])
        self.assertIsNone(corpo["next_token"])
        primeiro_slot = ((AGORA - 86400) // 900) * 900
        self.assertEqual(corpo["raw_scanned_count"], (AGORA - primeiro_slot) // 30)
        self.assertEqual(corpo["covered_start_ts"], primeiro_slot)
        self.assertEqual(corpo["covered_end_ts"], AGORA)
        ts = [p["timestamp"] for p in corpo["data"]]
        self.assertEqual(ts, sorted(ts, reverse=True))  # mais novo primeiro, como a consulta antiga
        ponto = corpo["data"][10]                       # um intervalo fechado, vindo do resumo
        self.assertEqual(ponto["timestamp"] % 900, 0)
        esperado = 40.0 + ((ponto["timestamp"] // 900) % 4)
        self.assertEqual(ponto["sensors"]["soil_moisture"], esperado)
        self.assertEqual(ponto["agg"], {"n": 30, "min": dict(ponto["agg"]["min"]), "max": dict(ponto["agg"]["max"])})
        self.assertEqual(ponto["agg"]["min"]["soil_moisture"], esperado)
        self.assertEqual(ponto["sensors"]["air_temp"], 27.5)
        self.assertEqual(ponto["sensors"]["pressure_hpa"], 1007.25)
        self.assertEqual(ponto["sys"], {"aht_ok": True})
        self.assertNotIn("soil_fault", ponto["sensors"])
        self.assertEqual(ponto["device_id"], DEVICE)

    def test_fim_do_grafico_vem_da_leitura_bruta_mesmo_com_resumo_atrasado_ou_errado(self):
        brutas = _serie(AGORA - 86400, AGORA, soil=lambda ts: 50.0)
        self.usar(brutas, resumir=False)
        # o resumo parou 3 h atrás e, de quebra, tem um valor velho/errado na zona da cauda
        velhas = [b for b in brutas if int(b["timestamp"]) < AGORA - 3 * 3600]
        erradas = _serie(((AGORA - 1800) // 900) * 900, AGORA, soil=lambda ts: 99.0)
        _gravar_resumos(self.ddb, velhas + erradas)
        resp, corpo = self.pedir(AGORA - 86400, AGORA)
        self.assertEqual(resp["statusCode"], 200)
        mais_novo = corpo["data"][0]
        self.assertEqual(mais_novo["timestamp"], (AGORA // 900) * 900)
        self.assertEqual(mais_novo["sensors"]["soil_moisture"], 50)      # bruta, não o 99 do resumo
        self.assertEqual(mais_novo["agg"]["n"], (AGORA - mais_novo["timestamp"]) // 30)
        self.assertEqual(corpo["agg"]["tail_raw"], (AGORA - ((AGORA - 1800) // 900) * 900) // 30)
        self.assertTrue(all(p["sensors"]["soil_moisture"] == 50 for p in corpo["data"]))

    def test_periodo_que_termina_no_passado_nao_le_a_tabela_bruta(self):
        self.usar(_serie(AGORA - 3 * 86400, AGORA, passo=900))
        resp, corpo = self.pedir(AGORA - 3 * 86400, AGORA - 86400)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(self.table.calls, [])
        self.assertEqual(corpo["agg"]["tail_raw"], 0)
        self.assertEqual(corpo["agg"]["bucket_s"], 900)    # 2 dias / 15 min = 192 pontos <= 240

    def test_7_dias_viram_pontos_de_1_hora_com_media_ponderada(self):
        ini = DIA0 - 6 * 86400
        brutas = []
        # em cada hora: 1º intervalo com 30 leituras de 10; os outros 3 com 1 leitura de 50 cada
        for hora in range(ini, AGORA, 3600):
            brutas += [_bruta(hora + i * 30, soil=10.0) for i in range(30)]
            brutas += [_bruta(hora + q * 900 + 5, soil=50.0) for q in (1, 2, 3)]
        brutas = [b for b in brutas if int(b["timestamp"]) < AGORA]
        self.usar(brutas)
        fim = DIA0 + 86400 - 1      # termina no passado: tudo vem do resumo
        resp, corpo = self.pedir(fim - 7 * 86400 + 1, fim)
        self.assertEqual(corpo["agg"]["bucket_s"], 3600)
        self.assertEqual(corpo["count"], 168)
        p = corpo["data"][5]
        self.assertEqual(p["agg"]["n"], 33)
        self.assertEqual(p["sensors"]["soil_moisture"], round((30 * 10 + 3 * 50) / 33, 2))  # 13,64 e não 40
        self.assertEqual((p["agg"]["min"]["soil_moisture"], p["agg"]["max"]["soil_moisture"]), (10, 50))

    def test_intervalos_alinhados_ao_fuso_da_estacao(self):
        self.usar(_serie(DIA0 - 60 * 86400, DIA0, passo=900))
        resp, corpo = self.pedir(DIA0 - 60 * 86400, DIA0 - 1, tz="-180")
        self.assertEqual(corpo["agg"]["bucket_s"], 21600)   # 60 dias / 6 h = 240 pontos
        # 00h, 06h, 12h e 18h no relógio da estação (UTC-3) = 03h, 09h, 15h e 21h UTC
        self.assertTrue(all(p["timestamp"] % 21600 == 10800 for p in corpo["data"]))
        resp, corpo = self.pedir(DIA0 - 60 * 86400, DIA0 - 1)
        self.assertTrue(all(p["timestamp"] % 21600 == 0 for p in corpo["data"]))

    def test_um_ano_cabe_e_o_teto_de_pontos_e_respeitado(self):
        self.usar(_serie(AGORA - 365 * 86400, AGORA, passo=21600))
        resp, corpo = self.pedir(AGORA - 365 * 86400, AGORA, downsample="5000")
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(corpo["agg"]["bucket_s"], 86400)   # teto de 400 pontos: 365 dias / 1 dia
        self.assertLessEqual(corpo["count"], 400)
        self.assertGreaterEqual(corpo["count"], 365)
        resp, corpo = self.pedir(AGORA - 365 * 86400, AGORA, downsample="240")
        self.assertEqual(corpo["agg"]["bucket_s"], 172800)
        self.assertLessEqual(corpo["count"], 240)

    def test_sensor_sem_leitura_valida_no_intervalo(self):
        ini = DIA0 + 3600
        self.usar(
            _serie(ini, ini + 900, soil_fault=True)                       # solo em falha
            + _serie(ini + 900, ini + 1800, aht_ok=False)                 # sensor de ar em falha
            + _serie(ini + 1800, ini + 2700, pres=0)                      # barômetro sem leitura
        )
        resp, corpo = self.pedir(DIA0, DIA0 + 86400 - 1)
        pontos = {p["timestamp"]: p for p in corpo["data"]}
        solo, ar, baro = pontos[ini], pontos[ini + 900], pontos[ini + 1800]
        self.assertTrue(solo["sensors"]["soil_fault"])
        self.assertNotIn("soil_moisture", solo["sensors"])
        self.assertNotIn("soil_moisture", solo["agg"]["min"])
        self.assertEqual(solo["sys"], {"aht_ok": True})
        self.assertEqual(ar["sys"], {"aht_ok": False})
        self.assertNotIn("air_temp", ar["sensors"])
        self.assertNotIn("air_humidity", ar["sensors"])
        self.assertIn("soil_moisture", ar["sensors"])
        self.assertNotIn("pressure_hpa", baro["sensors"])
        self.assertEqual(baro["agg"]["n"], 30)

    def test_leitura_cortada_pelo_limite_de_paginas_avisa_periodo_parcial(self):
        self.usar(_serie(AGORA - 3 * 86400, AGORA - 86400, passo=900))
        self.mod.AGG_MAX_ROLLUP_PAGES = 1
        self.ddb.lek_sempre = True
        resp, corpo = self.pedir(AGORA - 3 * 86400, AGORA - 86400)
        self.assertEqual(len(self.ddb.consultas), 1)
        self.assertTrue(corpo["partial_window"])


# ====================================================================================== período curto
class TestPeriodoCurto(_BaseAgg):
    def test_6h_a_30s_agrupa_a_leitura_bruta_com_media_min_max(self):
        ini = AGORA - 6 * 3600
        self.usar(_serie(ini, AGORA, soil=lambda ts: 40.0 + ((ts // 30) % 4)))
        resp, corpo = self.pedir(ini, AGORA)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(self.ddb.consultas, [])                       # resumos nem são consultados
        self.assertEqual(corpo["agg"], {"mode": "raw", "bucket_s": 120, "tz_min": 0})
        self.assertEqual(corpo["raw_scanned_count"], 720)
        self.assertIn(corpo["count"], (180, 181))
        self.assertTrue(corpo["downsampled"])
        p = corpo["data"][3]
        self.assertEqual(p["agg"]["n"], 4)
        self.assertEqual(p["sensors"]["soil_moisture"], 41.5)
        self.assertEqual((p["agg"]["min"]["soil_moisture"], p["agg"]["max"]["soil_moisture"]), (40, 43))
        self.assertIn("#sy.soil_fault", self.table.calls[0]["ProjectionExpression"])

    def test_poucas_leituras_saem_como_estao(self):
        ini = AGORA - 6 * 3600
        self.usar(_serie(ini, AGORA, passo=900))                       # ritmo do jardim: 24 leituras
        resp, corpo = self.pedir(ini, AGORA)
        self.assertEqual(corpo["agg"]["bucket_s"], 0)
        self.assertEqual(corpo["count"], 24)
        self.assertFalse(corpo["downsampled"])
        self.assertNotIn("agg", corpo["data"][0])
        self.assertEqual(corpo["data"][0]["timestamp"], int(self.brutas[-1]["timestamp"]))


# ====================================================================================== resumo indisponível
class TestCaminhoAntigoQuandoOResumoFalha(_BaseAgg):
    def _antiga(self, corpo):
        self.assertNotIn("agg", corpo)
        self.assertEqual(corpo["count"], 240)
        self.assertNotIn("agg", corpo["data"][0])

    def test_sem_permissao_ou_tabela_ausente(self):
        self.usar(_serie(AGORA - 86400, AGORA))
        self.ddb.erro_query = base._ClientError("AccessDeniedException", "User: PAPEL-INTERNO-FALSO is not authorized")
        resp, corpo = self.pedir(AGORA - 86400, AGORA)
        self.assertEqual(resp["statusCode"], 200)
        self._antiga(corpo)
        linhas = [json.loads(l) for l in self.ultimo_log.splitlines() if "telemetry_rollup_unavailable" in l]
        self.assertEqual(len(linhas), 1)
        self.assertEqual(linhas[0]["level"], "WARN")
        self.assertEqual(linhas[0]["error"], "_ClientError")          # só o tipo: nada do texto do erro
        self.assertNotIn("PAPEL-INTERNO-FALSO", self.ultimo_log)
        self.assertNotIn("PAPEL-INTERNO-FALSO", json.dumps(corpo))

    def test_resumos_desligados_pela_variavel(self):
        self.usar(_serie(AGORA - 86400, AGORA))
        self.mod.ROLLUP_TABLE = ""
        resp, corpo = self.pedir(AGORA - 86400, AGORA)
        self._antiga(corpo)
        self.assertEqual(self.ddb.consultas, [])

    def test_nenhum_dia_resumido_no_periodo(self):
        self.usar(_serie(AGORA - 86400, AGORA), resumir=False)
        resp, corpo = self.pedir(AGORA - 86400, AGORA)
        self._antiga(corpo)
        self.assertIn("telemetry_rollup_empty_fallback_raw", self.ultimo_log)

    def test_resumo_corrompido_ou_de_formato_desconhecido_e_ignorado(self):
        self.usar(_serie(AGORA - 86400, AGORA))
        for item in self.ddb.rollup.values():
            item["slots_z"] = {"B": b"isto nao e zlib"}
        resp, corpo = self.pedir(AGORA - 86400, AGORA)
        self.assertEqual(resp["statusCode"], 200)
        self._antiga(corpo)

    def test_um_dia_corrompido_nao_derruba_os_outros(self):
        self.usar(_serie(AGORA - 3 * 86400, AGORA - 86400, passo=900))
        self.ddb.rollup["15m#2026-12-15"]["slots_z"] = {"B": b"lixo"}
        resp, corpo = self.pedir(AGORA - 3 * 86400, AGORA - 86400)
        self.assertEqual(corpo["agg"]["mode"], "rollup")
        self.assertTrue(all(ROLLUP.day_of_ts(p["timestamp"]) != "2026-12-15" for p in corpo["data"]))
        self.assertGreater(corpo["count"], 0)


# ====================================================================================== validação e segurança
class TestEntradasESeguranca(_BaseAgg):
    def test_parametros_invalidos_400(self):
        casos = [
            dict(agg="media"), dict(agg="AUTO "), dict(tz="7"), dict(tz="900"), dict(tz="-735"), dict(tz="abc"),
            dict(tz="1.5"), dict(next_token="x"),
        ]
        esperado_200 = {1}   # "AUTO " (maiúsculas/espaço) é aceito
        for i, extra in enumerate(casos):
            self.usar(_serie(AGORA - 7200, AGORA, passo=900))
            resp, _ = self.pedir(AGORA - 7200, AGORA, **extra)
            self.assertEqual(resp["statusCode"], 200 if i in esperado_200 else 400, extra)
        resp, corpo = self.chamar(base._evento(params={"agg": "auto"}))
        self.assertEqual(resp["statusCode"], 400)
        self.assertIn("start_time", corpo["error"])

    def test_janela_maxima_de_400_dias_com_agg(self):
        self.usar(_serie(AGORA - 200 * 86400, AGORA, passo=86400))
        resp, _ = self.pedir(AGORA - 200 * 86400, AGORA)
        self.assertEqual(resp["statusCode"], 200)
        resp, corpo = self.pedir(AGORA - 401 * 86400, AGORA)
        self.assertEqual(resp["statusCode"], 400)
        self.assertIn("400 dias", corpo["error"])

    def test_outra_conta_403_sem_nenhuma_leitura(self):
        self.usar(_serie(AGORA - 86400, AGORA, passo=900))
        resp, _ = self.pedir(AGORA - 86400, AGORA, uid=UID_OUTRO)
        self.assertEqual(resp["statusCode"], 403)
        self.assertEqual(self.table.calls, [])
        self.assertEqual(self.ddb.consultas, [])

    def test_convidado_com_sessao_vencida_403_sem_nenhuma_leitura(self):
        self.usar(_serie(AGORA - 86400, AGORA, passo=900))
        self.db = base.FakeFirestore(demo_exp=AGORA - 1)
        self.mod._get_firestore = lambda: self.db
        resp, _ = self.pedir(AGORA - 86400, AGORA, uid=UID_CONV, demo=True)
        self.assertEqual(resp["statusCode"], 403)
        self.assertEqual(self.table.calls, [])
        self.assertEqual(self.ddb.consultas, [])

    def test_convidado_recebe_os_pontos_pela_mesma_projecao(self):
        self.usar(_serie(AGORA - 86400, AGORA))
        self.db = base.FakeFirestore(demo_exp=AGORA + 3600)
        self.mod._get_firestore = lambda: self.db
        resp, corpo = self.pedir(AGORA - 86400, AGORA, uid=UID_CONV, demo=True)
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(corpo["agg"]["mode"], "rollup")
        m = self.mod
        for p in corpo["data"]:
            self.assertLessEqual(set(p), set(m.GUEST_TOP_FIELDS))
            self.assertLessEqual(set(p["sensors"]), set(m.GUEST_SENSOR_FIELDS))
            self.assertLessEqual(set(p["sys"]), set(m.GUEST_SYS_FIELDS))
            self.assertLessEqual(set(p["agg"]["min"]) | set(p["agg"]["max"]), set(m.GUEST_SENSOR_FIELDS))
        # período curto (leitura bruta sem agrupar): a linha do convidado também sai sem campos internos
        self.usar(_serie(AGORA - 3600, AGORA, passo=900))
        resp, corpo = self.pedir(AGORA - 3600, AGORA, uid=UID_CONV, demo=True)
        self.assertEqual(corpo["agg"]["bucket_s"], 0)
        self.assertNotIn("heap_min", corpo["data"][0].get("sys", {}))   # campo fora de GUEST_SYS_FIELDS
        self.assertIn("fw", corpo["data"][0]["sys"])

    def test_limite_de_pedidos_vem_antes_e_custa_5(self):
        self.usar(_serie(AGORA - 86400, AGORA, passo=900))
        for _ in range(24):                               # 24 x 5 = 120 por minuto (titular)
            resp, _c = self.pedir(AGORA - 86400, AGORA)
            self.assertEqual(resp["statusCode"], 200)
        consultas = len(self.ddb.consultas)
        resp, corpo = self.pedir(AGORA - 86400, AGORA)
        self.assertEqual(resp["statusCode"], 429)
        self.assertEqual(len(self.ddb.consultas), consultas)   # barrado antes de ler os resumos


# ====================================================================================== formato único
class TestMesmoFormatoNasDuasLambdas(_BaseAgg):
    def test_constantes_iguais(self):
        m = self.mod
        self.assertEqual(tuple(m.AGG_SENSORS), tuple(ROLLUP.SENSORS))
        self.assertEqual((m.AGG_SCHEMA, m.AGG_RES_S, m.AGG_SLOTS_PER_DAY, m.AGG_BUCKET_PREFIX),
                         (ROLLUP.ROLLUP_SCHEMA, ROLLUP.RES_S, ROLLUP.SLOTS_PER_DAY, ROLLUP.BUCKET_PREFIX))
        self.assertEqual((m.AGG_PRESSURE_MIN_HPA, m.AGG_PRESSURE_MAX_HPA),
                         (ROLLUP.PRESSURE_MIN_HPA, ROLLUP.PRESSURE_MAX_HPA))
        self.assertEqual(m.ROLLUP_TABLE, ROLLUP.ROLLUP_TABLE)
        self.assertLessEqual(set(m.AGG_SENSORS), set(m.GUEST_SENSOR_FIELDS))

    def test_mesmas_regras_de_validade(self):
        amostras = [
            {"sensors": {"soil_moisture": 41, "air_temp": 27.3, "air_humidity": 55, "pressure_hpa": 1007.2,
                         "light_level": 30, "rain_pct": 12.4, "uv_index": 1.5}, "sys": {"aht_ok": True}},
            {"sensors": {"soil_moisture": 41, "soil_fault": True, "air_temp": 20}, "sys": {}},
            {"sensors": {"soil_moisture": 141, "air_humidity": -4, "light_level": 300, "uv_index": -2}, "sys": {"soil_fault": 0}},
            {"sensors": {"air_temp": 20, "air_humidity": 50}, "sys": {"aht_ok": False}},
            {"sensors": {"air_temp": 20, "air_humidity": 50}, "sys": {"aht_ok": "false"}},
            {"sensors": {"pressure_hpa": 299.9}, "sys": {}},
            {"sensors": {"pressure_hpa": 1100}, "sys": {}},
            {"sensors": {"rain_raw": 2797}, "sys": {}},
            {"sensors": {"rain_raw": 100, "rain_pct": "37"}, "sys": {}},
            {"sensors": {"air_temp": "nan", "soil_moisture": None, "uv_index": True}, "sys": {}},
            {"sensors": "texto", "sys": None},
            {},
        ]
        for a in amostras:
            self.assertEqual(self.mod._agg_values(a), ROLLUP.extract_values(a), a)


if __name__ == "__main__":
    unittest.main(verbosity=1)
