"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS) da Lambda TelemetryRollup v5.1.0 e da GetTelemetry v5.32.0
(DATA-QUAL-01, 2026-12-21): leitura fisicamente impossível fica fora dos resumos e dos pontos resumidos.

Origem: os cards de mínima/máxima de 30 dias e 1 ano mostravam 0 %, 0,0 °C, 149,8 °C e −29,6 °C. O firmware
marcava como válidas leituras do AHT20 que falharam (0,0 °C e 0 %, FW-AHT-ZERO-01) e não conferia o CRC
(byte corrompido no fio = 149,8 °C). A leitura bruta continua gravada como chegou; só o dado derivado muda.

  - ar: temperatura fora de −20..70 °C ou umidade fora de (0, 100] % tira temperatura E umidade da leitura;
  - solo: `soil_raw` fora de 100..4080 (ADC no teto/chão) tira o solo; sem `soil_raw` (firmware antigo) vale;
  - o resto da leitura (pressão, luz, chuva, UV) continua entrando;
  - um intervalo de 15 min com uma leitura estragada no meio fica com a mínima, a média e a máxima das boas;
  - backfill de um dia antigo refaz o resumo sem os valores impossíveis (é assim que o histórico se corrige);
  - a GetTelemetry (`_agg_values`) aplica exatamente as mesmas regras (os dois arquivos não podem divergir).

Rodar (da raiz do repositório): python backend/tests/test_telemetry_rollup_v510.py
"""
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import test_telemetry_rollup_v500 as base  # noqa: E402  (mesmos stubs, banco falso e leitura bruta)

T0, DIA, DEVICE = base.T0, base.DIA, base.DEVICE


def _carregar_get():
    """A GetTelemetry com os mesmos módulos falsos (boto3, Firebase) do test_get_telemetry_v530.py, sem rede."""
    import test_get_telemetry_v530 as base_get
    return base_get._load()


def _simples(item):
    """Leitura bruta de baixo nível -> dicionário comum (formato que a GetTelemetry recebe do resource)."""
    def conv(v):
        (tipo, val), = v.items()
        if tipo == "M":
            return {k: conv(x) for k, x in val.items()}
        if tipo == "N":
            return float(val)
        if tipo == "BOOL":
            return bool(val)
        if tipo == "NULL":
            return None
        return val
    return {k: conv(v) for k, v in item.items()}


# Casos reais do DATA-QUAL-01 e vizinhos. (descrição, sensores_extra, espera_ar, espera_solo)
CASOS = [
    ("normal", {}, True, True),
    ("falha do AHT que virou 0,0 °C e 0 %", {"air_temp": {"N": "0"}, "air_humidity": {"N": "0"}}, False, True),
    ("0,0 °C com umidade real é possível", {"air_temp": {"N": "0"}, "air_humidity": {"N": "85"}}, True, True),
    ("149,8 °C (byte corrompido)", {"air_temp": {"N": "149.8"}, "air_humidity": {"N": "99.9"}}, False, True),
    ("-29,6 °C", {"air_temp": {"N": "-29.6"}, "air_humidity": {"N": "40"}}, False, True),
    ("limite frio -20 °C vale", {"air_temp": {"N": "-20"}}, True, True),
    ("limite quente 70 °C vale", {"air_temp": {"N": "70"}}, True, True),
    ("70,1 °C não vale", {"air_temp": {"N": "70.1"}}, False, True),
    ("umidade 0 %", {"air_humidity": {"N": "0"}}, False, True),
    ("umidade 100 % vale (orvalho)", {"air_humidity": {"N": "100"}}, True, True),
    ("umidade 100,5 %", {"air_humidity": {"N": "100.5"}}, False, True),
    ("só a temperatura chegou", {"air_humidity": {"NULL": True}}, False, True),
    ("solo com ADC no teto (fora da terra)", {"soil_raw": {"N": "4095"}, "soil_moisture": {"N": "0"}}, True, False),
    ("solo com ADC no chão (cabo solto)", {"soil_raw": {"N": "12"}, "soil_moisture": {"N": "100"}}, True, False),
    ("solo no limite 4080 vale", {"soil_raw": {"N": "4080"}}, True, True),
    ("solo no limite 100 vale", {"soil_raw": {"N": "100"}}, True, True),
    ("solo sem soil_raw (firmware antigo) vale", {}, True, True),
]


class TestPlausibilidade(base._Base):
    def test_casos_do_resumo(self):
        for desc, extra, ar, solo in CASOS:
            with self.subTest(desc):
                v = self.mod.extract_values(base._bruta(T0, sensors_extra=extra))
                self.assertEqual("air_temp" in v, ar)
                self.assertEqual("air_humidity" in v, ar)
                self.assertEqual("soil_moisture" in v, solo)
                for k in ("pressure_hpa", "light_level", "rain_pct", "uv_index"):
                    self.assertIn(k, v)

    def test_getTelemetry_aplica_as_mesmas_regras(self):
        get = _carregar_get()
        for desc, extra, _ar, _solo in CASOS:
            with self.subTest(desc):
                bruta = base._bruta(T0, sensors_extra=extra)
                self.assertEqual(get._agg_values(_simples(bruta)), self.mod.extract_values(bruta))
        self.assertEqual((get.AGG_AIR_TEMP_MIN_C, get.AGG_AIR_TEMP_MAX_C), (self.mod.AIR_TEMP_MIN_C, self.mod.AIR_TEMP_MAX_C))
        self.assertEqual((get.AGG_SOIL_RAW_MIN_VALID, get.AGG_SOIL_RAW_MAX_VALID),
                         (self.mod.SOIL_RAW_MIN_VALID, self.mod.SOIL_RAW_MAX_VALID))

    def test_versoes(self):
        self.assertEqual(self.mod.VERSAO, "v5.2.0")  # acompanha a função (testes da 5.2.0 em test_telemetry_rollup_v520.py)
        self.assertEqual(self.mod.ROLLUP_SCHEMA, 1)  # formato igual: a GetTelemetry 5.31.0 lê o resumo novo


class TestIntervaloComLeituraEstragada(base._Base):
    def _intervalo_com_falhas(self):
        # 30 leituras de 30 s no intervalo 0; temperatura 20..34,5 °C; 3 estragadas no meio.
        for i in range(30):
            extra = {"air_temp": {"N": str(20 + i * 0.5)}, "air_humidity": {"N": "60"}}
            if i == 5:
                extra = {"air_temp": {"N": "0"}, "air_humidity": {"N": "0"}}
            elif i == 12:
                extra = {"air_temp": {"N": "149.8"}, "air_humidity": {"N": "99.9"}}
            elif i == 20:
                extra = {"air_temp": {"N": "-29.6"}, "air_humidity": {"N": "60"}}
            self.ddb.add(base._bruta(T0 + i * 30, sensors_extra=extra))

    def test_minima_maxima_e_media_so_das_boas(self):
        self._intervalo_com_falhas()
        r = self.chamar({"Records": [base._registro(T0)]})
        self.assertTrue(r["ok"])
        _item, payload = self.resumo()
        t = payload["s"]["air_temp"]
        boas = [20 + i * 0.5 for i in range(30) if i not in (5, 12, 20)]
        self.assertEqual(t["n"][0], 27)
        self.assertAlmostEqual(t["min"][0], min(boas))
        self.assertAlmostEqual(t["max"][0], max(boas))
        self.assertAlmostEqual(t["avg"][0], sum(boas) / len(boas), places=2)
        self.assertEqual(payload["s"]["air_humidity"]["min"][0], 60)
        # o solo e a pressão das 30 leituras continuam todos no resumo
        self.assertEqual(payload["s"]["soil_moisture"]["n"][0], 30)

    def test_backfill_refaz_o_dia_antigo_sem_os_valores_impossiveis(self):
        self._intervalo_com_falhas()
        # Resumo "antigo" (como a 5.0.0 gravou): refeito pelo backfill do dia, que é como o histórico se corrige.
        r = self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA, "to_day": DIA})
        self.assertTrue(r.get("ok"), r)
        _item, payload = self.resumo()
        self.assertGreaterEqual(payload["s"]["air_temp"]["min"][0], 20)
        self.assertLessEqual(payload["s"]["air_temp"]["max"][0], 35)
        # a leitura bruta não foi tocada
        self.assertEqual(len(self.ddb.raw), 30)
        self.assertEqual(self.ddb.n("put_item"), 1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
