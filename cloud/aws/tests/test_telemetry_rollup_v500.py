"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS) da Lambda TelemetryRollup v5.0.0 (DATA-01, 2026-12-18):

  - regras de validade iguais às do gráfico do site (solo em falha, AHT em falha, pressão fora da faixa,
    chuva calculada do `rain_raw`, limites 0..100);
  - resumo de 15 min: quantidade, média, mínima e máxima de cada sensor em cada intervalo;
  - gatilho do DynamoDB Streams: só os intervalos tocados são relidos; lote repetido dá o mesmo resultado
    (idempotência); leitura atrasada corrige só o intervalo dela; leitura apagada limpa o intervalo;
  - trava otimista (`rev`): duas execuções ao mesmo tempo não se atropelam;
  - chaves inválidas (estação com formato errado, relógio em 1970 ou no futuro) são descartadas sem leitura;
  - backfill retomável (`next_day`) e `verify` só leitura;
  - evento desconhecido (inclusive com cara de API Gateway) não lê nem grava nada.

Rodar (da raiz do repositório): python backend/tests/test_telemetry_rollup_v500.py
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import types
import unittest
import zlib

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# No repositório público a pasta das Lambdas se chama "lambdas" (cloud/aws/lambdas).
LAMBDAS_DIR = "LambdasFuncs" if os.path.isdir(os.path.join(RAIZ, "LambdasFuncs")) else "lambdas"
ROLLUP_REL = LAMBDAS_DIR + "/AgroSmart_V5_TelemetryRollup/AgroSmart_V5_TelemetryRollup.py"

DEVICE = "ESTACAO_TESTE_01"
DIA = "2026-12-15"
T0 = 1797292800  # 2026-12-15T00:00:00Z
AGORA = T0 + 2 * 86400


def _stub(name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


class _Any:
    def __init__(self, *a, **k):
        pass

    def __call__(self, *a, **k):
        return _Any()

    def __getattr__(self, name):
        return _Any()


class _ClientError(Exception):
    def __init__(self, code="X", msg=""):
        super().__init__(msg or code)
        self.response = {"Error": {"Code": code}}


_stub("boto3", client=lambda *a, **k: _Any(), resource=lambda *a, **k: _Any())
_stub("botocore")
_stub("botocore.config", Config=_Any)
_stub("botocore.exceptions", ClientError=_ClientError)
_MEUS_STUBS = {n: sys.modules[n] for n in ("boto3", "botocore", "botocore.config", "botocore.exceptions")}
_contador = [0]


def _load():
    saida = io.StringIO()
    stubs_antes = {n: sys.modules.get(n) for n in _MEUS_STUBS}
    sys.modules.update(_MEUS_STUBS)
    try:
        _contador[0] += 1
        spec = importlib.util.spec_from_file_location("rollup_v500_%d" % _contador[0], os.path.join(RAIZ, ROLLUP_REL))
        mod = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(saida):
            spec.loader.exec_module(mod)
    finally:
        for n, m in stubs_antes.items():
            if m is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = m
    return mod


def _bruta(ts, soil=41, temp=27.5, hum=55, pres=1007.25, light=30, rain_pct=0, uv=1.5, device=DEVICE,
           sensors_extra=None, sys_extra=None):
    """Leitura bruta no formato de baixo nível do DynamoDB (como a função recebe do Query)."""
    sensors = {
        "soil_moisture": {"N": str(soil)}, "air_temp": {"N": str(temp)}, "air_humidity": {"N": str(hum)},
        "pressure_hpa": {"N": str(pres)}, "light_level": {"N": str(light)}, "rain_pct": {"N": str(rain_pct)},
        "uv_index": {"N": str(uv)},
    }
    sensors.update(sensors_extra or {})
    sistema = {"aht_ok": {"BOOL": True}}
    sistema.update(sys_extra or {})
    return {"device_id": {"S": device}, "timestamp": {"N": str(ts)}, "sensors": {"M": sensors}, "sys": {"M": sistema}}


class FakeDdb:
    """Imita Query (BETWEEN + páginas), GetItem e PutItem condicional do cliente de baixo nível."""

    def __init__(self, page_size=10000):
        self.raw = {}       # (device, ts) -> item
        self.rollup = {}    # (device, bucket) -> item
        self.calls = []
        self.page_size = page_size
        self.conflitos = 0  # quantos PutItem seguintes perdem a corrida
        self.boom_query = False

    def add(self, *itens):
        for it in itens:
            self.raw[(it["device_id"]["S"], int(it["timestamp"]["N"]))] = it

    def query(self, **kw):
        self.calls.append(("query", kw))
        if self.boom_query:
            raise RuntimeError("falha de rede simulada")
        vals = kw["ExpressionAttributeValues"]
        dev, a, b = vals[":d"]["S"], int(vals[":a"]["N"]), int(vals[":b"]["N"])
        chaves = sorted((k for k in self.raw if k[0] == dev and a <= k[1] <= b),
                        reverse=not kw.get("ScanIndexForward", True))
        if kw.get("Limit"):
            return {"Items": [self.raw[k] for k in chaves[: int(kw["Limit"])]]}
        inicio = 0
        lek = kw.get("ExclusiveStartKey")
        if lek:
            inicio = chaves.index((dev, int(lek["timestamp"]["N"]))) + 1
        pagina = chaves[inicio: inicio + self.page_size]
        resp = {"Items": [self.raw[k] for k in pagina]}
        if inicio + self.page_size < len(chaves):
            resp["LastEvaluatedKey"] = {"device_id": {"S": dev}, "timestamp": {"N": str(pagina[-1][1])}}
        return resp

    def get_item(self, **kw):
        self.calls.append(("get_item", kw))
        key = (kw["Key"]["device_id"]["S"], kw["Key"]["bucket"]["S"])
        item = self.rollup.get(key)
        return {"Item": item} if item else {}

    def put_item(self, **kw):
        self.calls.append(("put_item", kw))
        item = kw["Item"]
        key = (item["device_id"]["S"], item["bucket"]["S"])
        atual = self.rollup.get(key)
        if self.conflitos > 0:
            self.conflitos -= 1
            raise _ClientError("ConditionalCheckFailedException")
        cond = kw.get("ConditionExpression", "")
        if "attribute_not_exists" in cond:
            if atual is not None:
                raise _ClientError("ConditionalCheckFailedException")
        else:
            esperado = kw["ExpressionAttributeValues"][":r"]["N"]
            if atual is None or atual["rev"]["N"] != esperado:
                raise _ClientError("ConditionalCheckFailedException")
        self.rollup[key] = item

    def n(self, nome):
        return sum(1 for c in self.calls if c[0] == nome)


def _registro(ts, device=DEVICE, nome="INSERT"):
    return {"eventSource": "aws:dynamodb", "eventName": nome,
            "dynamodb": {"Keys": {"device_id": {"S": device}, "timestamp": {"N": str(ts)}}}}


class _Ctx:
    def __init__(self, restante_ms=60000):
        self.restante = restante_ms

    def get_remaining_time_in_millis(self):
        return self.restante


class _Relogio:
    def __init__(self, agora):
        import time as _real
        self._real, self.agora = _real, float(agora)

    def time(self):
        return self.agora

    def __getattr__(self, name):
        return getattr(self._real, name)


class _Base(unittest.TestCase):
    def setUp(self):
        self.mod = _load()
        self.ddb = FakeDdb()
        self.mod.ddb = self.ddb
        self.mod.time = _Relogio(AGORA)
        self.saida = io.StringIO()

    def chamar(self, evento, ctx=None):
        with contextlib.redirect_stdout(self.saida):
            return self.mod.lambda_handler(evento, ctx or _Ctx())

    def resumo(self, dia=DIA, device=DEVICE):
        item = self.ddb.rollup[(device, "15m#" + dia)]
        return item, json.loads(zlib.decompress(item["slots_z"]["B"]).decode("utf-8"))

    def logs(self):
        return [json.loads(l) for l in self.saida.getvalue().splitlines() if l.strip().startswith("{")]


# ====================================================================================== regras de validade
class TestValoresValidos(_Base):
    def test_leitura_normal(self):
        v = self.mod.extract_values(_bruta(T0))
        self.assertEqual(v, {"soil_moisture": 41.0, "air_temp": 27.5, "air_humidity": 55.0, "pressure_hpa": 1007.25,
                             "light_level": 30.0, "rain_pct": 0.0, "uv_index": 1.5})

    def test_solo_em_falha_fica_fora(self):
        v = self.mod.extract_values(_bruta(T0, sensors_extra={"soil_fault": {"BOOL": True}}))
        self.assertNotIn("soil_moisture", v)
        v = self.mod.extract_values(_bruta(T0, sys_extra={"soil_fault": {"N": "1"}}))
        self.assertNotIn("soil_moisture", v)
        self.assertIn("air_temp", v)

    def test_aht_em_falha_tira_temperatura_e_umidade(self):
        v = self.mod.extract_values(_bruta(T0, sys_extra={"aht_ok": {"BOOL": False}}))
        self.assertNotIn("air_temp", v)
        self.assertNotIn("air_humidity", v)
        self.assertIn("soil_moisture", v)
        self.assertIn("pressure_hpa", v)

    def test_pressao_fora_da_faixa_fica_fora(self):
        self.assertNotIn("pressure_hpa", self.mod.extract_values(_bruta(T0, pres=0)))
        self.assertNotIn("pressure_hpa", self.mod.extract_values(_bruta(T0, pres=1200)))

    def test_chuva_calculada_do_rain_raw_como_no_site(self):
        item = _bruta(T0)
        del item["sensors"]["M"]["rain_pct"]
        item["sensors"]["M"]["rain_raw"] = {"N": "2797"}  # (4095-2797)*100/2595 = 50,02 -> 50
        self.assertEqual(self.mod.extract_values(item)["rain_pct"], 50.0)

    def test_limites_e_valores_estranhos(self):
        # v5.1.0 (DATA-QUAL-01): umidade -3 % agora é leitura impossível e tira o ar inteiro (antes virava 0 %);
        # os limites dos outros sensores seguem iguais. Casos novos em test_telemetry_rollup_v510.py.
        v = self.mod.extract_values(_bruta(T0, soil=140, hum=-3, light=250, uv=-1))
        self.assertEqual((v["soil_moisture"], v["light_level"], v["uv_index"]), (100.0, 100.0, 0.0))
        self.assertNotIn("air_humidity", v)
        self.assertNotIn("air_temp", v)
        item = _bruta(T0, sensors_extra={"air_temp": {"S": "nan"}, "soil_moisture": {"NULL": True}})
        v = self.mod.extract_values(item)
        self.assertNotIn("air_temp", v)
        self.assertNotIn("soil_moisture", v)

    def test_aceita_dicionario_comum(self):
        # v5.1.0: o firmware manda temperatura e umidade juntas; só uma delas = leitura estragada.
        v = self.mod.extract_values({"sensors": {"soil_moisture": 40, "air_temp": "21.5", "air_humidity": "60"},
                                     "sys": {"aht_ok": "true"}})
        self.assertEqual(v["soil_moisture"], 40.0)
        self.assertEqual(v["air_temp"], 21.5)
        self.assertEqual(self.mod.extract_values({"sensors": "x", "sys": None}), {})


# ====================================================================================== gatilho do stream
class TestStream(_Base):
    def test_trinta_leituras_viram_um_intervalo(self):
        # 15 min de leituras a cada 30 s no intervalo 4 (01:00 a 01:15 UTC): solo de 40 a 69
        base = T0 + 4 * 900
        self.ddb.add(*[_bruta(base + i * 30, soil=40 + i, temp=20 + i * 0.1) for i in range(30)])
        r = self.chamar({"Records": [_registro(base + i * 30) for i in range(30)]})
        self.assertEqual(r, {"ok": True, "days": 1, "raw_items": 30, "skipped": 0, "unchanged": 0})
        item, p = self.resumo()
        self.assertEqual(p["n"][4], 30)
        self.assertEqual(sum(p["n"]), 30)
        solo = p["s"]["soil_moisture"]
        self.assertEqual((solo["n"][4], solo["avg"][4], solo["min"][4], solo["max"][4]), (30, 54.5, 40, 69))
        self.assertAlmostEqual(p["s"]["air_temp"]["avg"][4], 21.45, places=2)
        self.assertIsNone(solo["avg"][3])
        # item legível: contadores e resumo do dia
        self.assertEqual(item["rev"]["N"], "1")
        self.assertEqual(item["raw_count"]["N"], "30")
        self.assertEqual(item["slots_with_data"]["N"], "1")
        self.assertEqual(item["day"]["S"], DIA)
        self.assertEqual(item["day_summary"]["M"]["soil_moisture"]["M"]["max"]["N"], "69")
        self.assertEqual(item["updated_at"]["N"], str(AGORA))
        # só o intervalo tocado foi lido (1 Query com a faixa exata)
        consultas = [c[1] for c in self.ddb.calls if c[0] == "query"]
        self.assertEqual(len(consultas), 1)
        vals = consultas[0]["ExpressionAttributeValues"]
        self.assertEqual((int(vals[":a"]["N"]), int(vals[":b"]["N"])), (base, base + 899))
        self.assertIn("ProjectionExpression", consultas[0])

    def test_lote_repetido_da_o_mesmo_resultado(self):
        base = T0 + 10 * 900
        self.ddb.add(*[_bruta(base + i * 30, soil=50 + (i % 3)) for i in range(30)])
        evento = {"Records": [_registro(base + i * 30) for i in range(30)]}
        self.chamar(evento)
        item1, p1 = self.resumo()
        self.chamar(evento)
        item2, p2 = self.resumo()
        self.assertEqual(p1, p2)
        # v5.2.0 (ROLLUP-NOOP-WRITE-01): conteúdo igual não é regravado (antes o `rev` subia para 2)
        self.assertEqual(item2["rev"]["N"], "1")
        self.assertEqual(item1["raw_count"], item2["raw_count"])

    def test_leitura_atrasada_corrige_so_o_intervalo_dela(self):
        self.ddb.add(_bruta(T0 + 5 * 900 + 10, soil=30), _bruta(T0 + 50 * 900 + 10, soil=60))
        self.chamar({"Records": [_registro(T0 + 5 * 900 + 10), _registro(T0 + 50 * 900 + 10)]})
        _, antes = self.resumo()
        # chega depois (fila do cartão) uma leitura antiga do intervalo 5
        self.ddb.add(_bruta(T0 + 5 * 900 + 400, soil=40))
        self.ddb.calls.clear()
        self.chamar({"Records": [_registro(T0 + 5 * 900 + 400)]})
        _, depois = self.resumo()
        self.assertEqual(depois["s"]["soil_moisture"]["avg"][5], 35.0)
        self.assertEqual(depois["n"][5], 2)
        self.assertEqual(depois["s"]["soil_moisture"]["avg"][50], antes["s"]["soil_moisture"]["avg"][50])
        self.assertEqual(self.ddb.n("query"), 1)

    def test_leitura_apagada_limpa_o_intervalo(self):
        ts = T0 + 7 * 900 + 5
        self.ddb.add(_bruta(ts, soil=33), _bruta(T0 + 8 * 900 + 5, soil=44))
        self.chamar({"Records": [_registro(ts), _registro(T0 + 8 * 900 + 5)]})
        del self.ddb.raw[(DEVICE, ts)]
        self.chamar({"Records": [_registro(ts, nome="REMOVE")]})
        item, p = self.resumo()
        self.assertEqual(p["n"][7], 0)
        self.assertIsNone(p["s"]["soil_moisture"]["avg"][7])
        self.assertEqual(p["n"][8], 1)
        self.assertEqual(item["raw_count"]["N"], "1")

    def test_dois_dias_e_duas_estacoes_viram_itens_separados(self):
        outra = "ESTACAO_TESTE_02"
        self.ddb.add(_bruta(T0 + 100), _bruta(T0 + 86400 + 100), _bruta(T0 + 100, device=outra, soil=77))
        r = self.chamar({"Records": [_registro(T0 + 100), _registro(T0 + 86400 + 100), _registro(T0 + 100, device=outra)]})
        self.assertEqual(r["days"], 3)
        self.assertEqual(sorted(self.ddb.rollup), [
            (DEVICE, "15m#2026-12-15"), (DEVICE, "15m#2026-12-16"), (outra, "15m#2026-12-15")])
        _, p = self.resumo(device=outra)
        self.assertEqual(p["s"]["soil_moisture"]["avg"][0], 77)

    def test_muitos_intervalos_recalcula_o_dia_inteiro_numa_consulta(self):
        self.ddb.add(*[_bruta(T0 + s * 900 + 1, soil=s) for s in range(0, 96, 2)])
        self.chamar({"Records": [_registro(T0 + s * 900 + 1) for s in range(0, 96, 2)]})
        self.assertEqual(self.ddb.n("query"), 1)
        _, p = self.resumo()
        self.assertEqual(sum(1 for c in p["n"] if c), 48)
        self.assertEqual(p["s"]["soil_moisture"]["avg"][94], 94)

    def test_consulta_paginada(self):
        self.ddb.page_size = 7
        base = T0 + 20 * 900
        self.ddb.add(*[_bruta(base + i * 30) for i in range(30)])
        self.chamar({"Records": [_registro(base)]})
        self.assertEqual(self.ddb.n("query"), 5)
        self.assertEqual(self.resumo()[1]["n"][20], 30)

    def test_chaves_invalidas_sao_descartadas_sem_leitura(self):
        ruins = [
            _registro(T0, device="../etc/passwd"),          # formato da estação
            _registro(86400),                                # relógio em 1970
            _registro(AGORA + 3 * 86400),                    # futuro
            {"eventSource": "aws:dynamodb", "dynamodb": {"Keys": {}}},
            {"eventSource": "aws:dynamodb", "dynamodb": {"Keys": {"device_id": {"S": DEVICE}, "timestamp": {"N": "abc"}}}},
        ]
        r = self.chamar({"Records": ruins})
        self.assertEqual(r, {"ok": True, "days": 0, "raw_items": 0, "skipped": 5, "unchanged": 0})
        self.assertEqual(self.ddb.calls, [])

    def test_corrida_na_gravacao_tenta_de_novo(self):
        self.ddb.add(_bruta(T0 + 30))
        self.ddb.conflitos = 2
        r = self.chamar({"Records": [_registro(T0 + 30)]})
        self.assertEqual(r["days"], 1)
        self.assertEqual(self.ddb.n("put_item"), 3)
        self.assertEqual(self.ddb.n("query"), 1)  # a leitura bruta não é repetida, só o item do resumo
        self.assertEqual(self.resumo()[1]["n"][0], 1)

    def test_corrida_sem_fim_devolve_erro_para_o_stream_reentregar(self):
        self.ddb.add(_bruta(T0 + 30))
        self.ddb.conflitos = 99
        with self.assertRaises(RuntimeError) as ctx:
            self.chamar({"Records": [_registro(T0 + 30)]})
        self.assertEqual(str(ctx.exception), "rollup_batch_failed")
        eventos = [l["event_name"] for l in self.logs()]
        self.assertIn("rollup_recompute_failed", eventos)

    def test_falha_de_leitura_devolve_erro_e_nao_grava(self):
        self.ddb.add(_bruta(T0 + 30))
        self.ddb.boom_query = True
        with self.assertRaises(RuntimeError):
            self.chamar({"Records": [_registro(T0 + 30)]})
        self.assertEqual(self.ddb.rollup, {})
        linha = [l for l in self.logs() if l["event_name"] == "rollup_recompute_failed"][0]
        self.assertEqual(linha["error"], "RuntimeError")  # só o tipo do erro, sem detalhe interno

    def test_sem_tempo_devolve_erro_sem_gravar_pela_metade(self):
        self.ddb.add(_bruta(T0 + 30))
        with self.assertRaises(RuntimeError):
            self.chamar({"Records": [_registro(T0 + 30)]}, _Ctx(restante_ms=1000))
        self.assertEqual(self.ddb.calls, [])

    def test_resumo_gravado_corrompido_e_refeito(self):
        self.ddb.rollup[(DEVICE, "15m#" + DIA)] = {
            "device_id": {"S": DEVICE}, "bucket": {"S": "15m#" + DIA}, "rev": {"N": "7"}, "slots_z": {"B": b"lixo"}}
        self.ddb.add(_bruta(T0 + 30, soil=12))
        self.chamar({"Records": [_registro(T0 + 30)]})
        item, p = self.resumo()
        self.assertEqual(item["rev"]["N"], "8")
        self.assertEqual(p["s"]["soil_moisture"]["avg"][0], 12)


# ====================================================================================== formato gravado
class TestFormato(_Base):
    def test_dia_cheio_a_30s_cabe_em_poucos_kb(self):
        self.ddb.add(*[_bruta(T0 + i * 30, soil=40 + (i % 17) * 0.37, temp=18 + (i % 600) * 0.011,
                              hum=50 + (i % 90) * 0.2, pres=1003 + (i % 700) * 0.01, light=(i % 100),
                              uv=(i % 11) * 0.3) for i in range(2880)])
        r = self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA})
        self.assertTrue(r["done"])
        item, p = self.resumo()
        self.assertEqual(item["raw_count"]["N"], "2880")
        self.assertEqual(item["slots_with_data"]["N"], "96")
        self.assertEqual(p["n"], [30] * 96)
        self.assertLess(len(item["slots_z"]["B"]), 8000)   # ~3 a 5 KB; 2.880 leituras brutas passam de 3 MB
        self.assertEqual((p["v"], p["res"]), (1, 900))
        self.assertEqual(sorted(p["s"]), sorted(self.mod.SENSORS))

    def test_sensor_ausente_nao_entra_no_resumo_do_dia(self):
        item = _bruta(T0 + 30)
        del item["sensors"]["M"]["pressure_hpa"]
        self.ddb.add(item)
        self.chamar({"Records": [_registro(T0 + 30)]})
        gravado, p = self.resumo()
        self.assertNotIn("pressure_hpa", gravado["day_summary"]["M"])
        self.assertEqual(p["s"]["pressure_hpa"]["n"][0], 0)
        self.assertEqual(p["n"][0], 1)


# ====================================================================================== backfill e verify
class TestManual(_Base):
    def _tres_dias(self):
        for d in range(3):
            self.ddb.add(*[_bruta(T0 + d * 86400 + i * 900 + 3, soil=40 + d) for i in range(96)])

    def test_backfill_completo_e_repetivel(self):
        self._tres_dias()
        ev = {"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": "2026-12-15", "to_day": "2026-12-17"}
        r = self.chamar(ev)
        self.assertEqual(r, {"ok": True, "mode": "backfill", "done": True, "next_day": None, "days_done": 3,
                             "days_with_data": 3, "raw_items": 288})
        p1 = self.resumo("2026-12-16")[1]
        self.chamar(ev)
        self.assertEqual(self.resumo("2026-12-16")[1], p1)
        self.assertEqual(p1["s"]["soil_moisture"]["avg"], [41] * 96)

    def test_backfill_para_quando_o_tempo_acaba_e_diz_onde_continuar(self):
        self._tres_dias()

        class _CtxCurto:
            def __init__(self):
                self.n = 0

            def get_remaining_time_in_millis(self):
                self.n += 1
                return 60000 if self.n <= 2 else 5000

        r = self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": "2026-12-15",
                         "to_day": "2026-12-17"}, _CtxCurto())
        self.assertFalse(r["done"])
        self.assertEqual((r["days_done"], r["next_day"]), (2, "2026-12-17"))

    def test_backfill_de_dia_sem_leitura_nao_cria_item_vazio(self):
        r = self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA})
        self.assertEqual((r["days_done"], r["days_with_data"]), (1, 0))
        self.assertEqual(self.ddb.rollup, {})
        self.assertEqual([c for c in self.ddb.calls if c[0] == "put_item"], [])

    def test_dia_que_ja_tinha_resumo_e_regravado_vazio_quando_a_leitura_some(self):
        self.ddb.add(_bruta(T0 + 5, soil=40))
        self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA})
        self.assertEqual(self.resumo()[0]["raw_count"]["N"], "1")
        self.ddb.raw.clear()
        self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA})
        self.assertEqual(self.resumo()[0]["raw_count"]["N"], "0")

    def test_bounds_devolve_o_primeiro_e_o_ultimo_dia_com_leitura(self):
        self.assertEqual(self.chamar({"agrosmart_rollup": "bounds", "device_id": DEVICE}),
                         {"ok": True, "mode": "bounds", "has_data": False, "first_day": None, "last_day": None})
        # relógio errado (1970) não conta como primeira leitura
        self.ddb.add(_bruta(1000, soil=1), _bruta(T0 + 5, soil=40), _bruta(T0 + 2 * 86400 + 5, soil=41))
        r = self.chamar({"agrosmart_rollup": "bounds", "device_id": DEVICE})
        self.assertEqual((r["has_data"], r["first_day"], r["last_day"]), (True, "2026-12-15", "2026-12-17"))
        self.assertEqual([c for c in self.ddb.calls if c[0] in ("put_item", "get_item")], [])
        self.assertEqual(self.chamar({"agrosmart_rollup": "bounds", "device_id": "a b"}),
                         {"ok": False, "error": "device_id inválido"})

    def test_entradas_invalidas_sao_recusadas_sem_tocar_no_banco(self):
        ruins = [
            {"device_id": "a b", "from_day": DIA},
            {"device_id": DEVICE, "from_day": "15/12/2026"},
            {"device_id": DEVICE, "from_day": "2026-13-45"},
            {"device_id": DEVICE, "from_day": "2026-12-17", "to_day": "2026-12-15"},
            {"device_id": DEVICE, "from_day": "2020-01-01", "to_day": "2026-12-15"},
            {"device_id": DEVICE},
            {"device_id": 5, "from_day": DIA},
        ]
        for extra in ruins:
            for modo in ("backfill", "verify"):
                r = self.chamar(dict({"agrosmart_rollup": modo}, **extra))
                self.assertFalse(r["ok"], extra)
        self.assertEqual(self.ddb.calls, [])

    def test_verify_igual_e_diferente_sem_gravar(self):
        self._tres_dias()
        self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA})
        gravacoes = self.ddb.n("put_item")
        r = self.chamar({"agrosmart_rollup": "verify", "device_id": DEVICE, "day": DIA})
        self.assertTrue(r["equal"])
        self.assertEqual((r["raw_items"], r["stored_raw_count"], r["diff_slots"]), (96, 96, []))
        self.assertEqual(r["day_summary"]["soil_moisture"], {"n": 96, "avg": 40.0, "min": 40.0, "max": 40.0})
        # a leitura bruta muda sem o resumo saber: o verify aponta o intervalo
        self.ddb.add(_bruta(T0 + 9 * 900 + 50, soil=90))
        r = self.chamar({"agrosmart_rollup": "verify", "device_id": DEVICE, "day": DIA})
        self.assertFalse(r["equal"])
        self.assertEqual(r["diff_slots"], [9])
        self.assertEqual(self.ddb.n("put_item"), gravacoes)


# ====================================================================================== eventos desconhecidos
class TestEventosDesconhecidos(_Base):
    def test_nada_e_lido_nem_gravado(self):
        eventos = [
            None, "texto", [], {},
            {"httpMethod": "GET", "queryStringParameters": {"agrosmart_rollup": "backfill", "device_id": DEVICE}},
            {"body": json.dumps({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA})},
            {"agrosmart_rollup": "apagar", "device_id": DEVICE, "from_day": DIA},
            {"Records": [{"eventSource": "aws:sqs", "body": "x"}]},
            {"Records": "x"},
        ]
        for ev in eventos:
            self.assertEqual(self.chamar(ev), {"ok": False, "ignored": True}, ev)
        self.assertEqual(self.ddb.calls, [])

    def test_o_codigo_nao_tem_operacao_de_apagar_nem_grava_na_tabela_bruta(self):
        with open(os.path.join(RAIZ, ROLLUP_REL), encoding="utf-8") as fh:
            fonte = fh.read()
        for proibido in ("delete_item", "batch_write_item", "update_item", "delete_table", "scan("):
            self.assertNotIn(proibido, fonte)
        # toda gravação aponta para a tabela de resumos
        self.assertEqual(fonte.count("ddb.put_item("), 2)
        self.assertEqual(fonte.count("ddb.put_item(TableName=ROLLUP_TABLE"), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
