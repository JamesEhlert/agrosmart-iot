"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS) da quarentena de dados (DATA-QUAL-02, 2026-12-21).

O titular escolheu QUARENTENA (não apagar) para os períodos em que a leitura não era o clima do jardim (sensor do ar
com defeito, teste com ar quente, geladeira). Aqui se confere:
  - o bloco QUARENTENA é idêntico nos dois arquivos (TelemetryRollup e GetTelemetry; cada função é 1 arquivo só);
  - configuração errada (sem "Z", fim antes do início, grupo desconhecido, sem motivo) falha na importação;
  - o fim da janela não entra; grupos "ar" e "tudo";
  - o resumo de 15 min e os pontos da GetTelemetry tiram só os sensores marcados, só dentro da janela;
  - backfill de um dia com janela refaz o resumo sem os sensores marcados e sem tocar a leitura bruta.

Rodar (da raiz do repositório): python backend/tests/test_quarentena_dados.py
"""
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import test_telemetry_rollup_v500 as base  # noqa: E402
import test_telemetry_rollup_v510 as v510  # noqa: E402

T0, DIA, DEVICE = base.T0, base.DIA, base.DEVICE
PASTA = os.path.join(base.RAIZ, base.LAMBDAS_DIR)
COPIAS = [os.path.join(PASTA, d, d + ".py") for d in ("AgroSmart_V5_TelemetryRollup", "AgroSmart_V5_GetTelemetry")]
INI, FIM = b"# >>> QUARENTENA DE DADOS", b"# <<< QUARENTENA DE DADOS"
ISO_T0 = "2026-12-15T00:00:00Z"


def _iso(ts):
    import datetime as dt
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class TestConfiguracao(unittest.TestCase):
    def setUp(self):
        self.mod = base._load()
        self.q = self.mod

    @staticmethod
    def _ler(caminho):
        with open(caminho, "rb") as fh:
            txt = fh.read().replace(b"\r\n", b"\n")
        a, b = txt.index(INI), txt.index(FIM)
        return txt[a:b]

    def test_copias_identicas(self):
        a, b = (self._ler(p) for p in COPIAS)
        self.assertGreater(len(a), 500)
        self.assertEqual(a, b, "o bloco QUARENTENA divergiu entre a TelemetryRollup e a GetTelemetry")
        self.assertIsInstance(self.q.QUARENTENA_JANELAS, tuple)

    def test_periodos_do_raio_x_de_21_12(self):
        # Relatório do raio-X 21/12 18:30:06Z: umidade do sensor antigo até 08/12, geladeira 03/07, ar quente 05/11,
        # leitura corrompida 24/11. Fora das janelas nada sai; o fim não entra.
        cq = self.q.campos_em_quarentena
        ep = self.q._quarentena_epoch
        self.assertEqual(len(self.q.QUARENTENA_JANELAS), 6)  # 4 de 21/12 + 2 de 24/12
        self.assertEqual(cq(ep("2026-11-10T12:00:00Z")), frozenset({"air_humidity"}))  # 100 % o dia inteiro
        self.assertEqual(cq(ep("2026-03-06T00:00:00Z")), frozenset({"air_humidity"}))
        self.assertEqual(cq(ep("2026-12-09T00:00:00Z")), frozenset())                  # sensor novo: vale
        self.assertEqual(cq(ep("2026-12-15T12:00:00Z")), frozenset())
        self.assertEqual(cq(ep("2026-03-05T23:59:59Z")), frozenset())
        self.assertEqual(cq(ep("2026-07-03T10:00:00Z")), frozenset({"air_temp", "air_humidity"}))  # geladeira
        self.assertEqual(cq(ep("2026-11-05T16:00:00Z")), frozenset({"air_temp", "air_humidity"}))  # ar quente
        self.assertEqual(cq(ep("2026-11-05T16:45:00Z")), frozenset({"air_humidity"}))  # depois: só a umidade antiga
        self.assertEqual(cq(ep("2026-11-24T03:50:00Z")), frozenset({"air_temp", "air_humidity"}))
        self.assertEqual(cq(ep("2026-11-24T04:00:00Z")), frozenset({"air_humidity"}))
        for _ini, _fim, _grupos, motivo in self.q.QUARENTENA_TEXTO:
            self.assertGreaterEqual(len(motivo), 30)  # todo período diz por quê

    def test_periodos_do_raio_x_v2_de_24_12(self):
        # TB-62 (prints de 24/12): mínima −16,4 °C (05/11 08:15Z) e máxima 42,3 °C (09/12 18:45Z) nos cards de 1 ano.
        cq = self.q.campos_em_quarentena
        ep = self.q._quarentena_epoch
        AR = frozenset({"air_temp", "air_humidity"})
        self.assertEqual(cq(ep("2026-11-05T08:20:00Z")), AR)
        self.assertEqual(cq(ep("2026-11-05T09:14:59Z")), AR)
        self.assertEqual(cq(ep("2026-11-05T09:15:00Z")), frozenset({"air_humidity"}))  # fim não entra
        self.assertEqual(cq(ep("2026-11-05T08:14:59Z")), frozenset({"air_humidity"}))
        self.assertEqual(cq(ep("2026-12-09T18:45:00Z")), AR)
        self.assertEqual(cq(ep("2026-12-09T20:14:59Z")), AR)
        self.assertEqual(cq(ep("2026-12-09T20:15:00Z")), frozenset())                  # sensor novo: vale
        self.assertEqual(cq(ep("2026-12-09T18:14:59Z")), frozenset())
        self.assertEqual(cq(ep("2026-11-22T14:00:00Z")), frozenset({"air_humidity"}))  # 39,1 °C fica: sol da tarde

    def test_configuracao_errada_falha(self):
        ruins = [
            [("2026-06-02T10:00:00", "2026-06-02T11:00:00Z", ("ar",), "sem Z no início")],
            [("2026-06-02T11:00:00Z", "2026-06-02T10:00:00Z", ("ar",), "fim antes do início")],
            [("2026-06-02T10:00:00Z", "2026-06-02T11:00:00Z", ("vento",), "grupo que não existe")],
            [("2026-06-02T10:00:00Z", "2026-06-02T11:00:00Z", (), "nenhum grupo")],
            [("2026-06-02T10:00:00Z", "2026-06-02T11:00:00Z", ("ar",), "")],
        ]
        for r in ruins:
            with self.subTest(r[0][3] or "sem motivo"):
                with self.assertRaises(ValueError):
                    self.q.quarentena_compilar(r)

    def test_inicio_entra_fim_nao(self):
        j = self.q.quarentena_compilar([(ISO_T0, _iso(T0 + 3600), ("ar",), "teste com ar quente")])
        self.q.QUARENTENA_JANELAS = j
        self.addCleanup(setattr, self.q, "QUARENTENA_JANELAS", ())
        self.assertEqual(self.q.campos_em_quarentena(T0), {"air_temp", "air_humidity"})
        self.assertEqual(self.q.campos_em_quarentena(T0 + 3599), {"air_temp", "air_humidity"})
        self.assertEqual(self.q.campos_em_quarentena(T0 + 3600), frozenset())
        self.assertEqual(self.q.campos_em_quarentena(T0 - 1), frozenset())
        self.assertEqual(self.q.campos_em_quarentena(None), frozenset())
        self.assertEqual(self.q.campos_em_quarentena("lixo"), frozenset())

    def test_tudo_e_sobreposicao(self):
        self.q.QUARENTENA_JANELAS = self.q.quarentena_compilar([
            (ISO_T0, _iso(T0 + 7200), ("ar",), "sensor do ar com defeito"),
            (_iso(T0 + 3600), _iso(T0 + 5400), ("tudo",), "estação na bancada, teste"),
        ])
        self.addCleanup(setattr, self.q, "QUARENTENA_JANELAS", ())
        self.assertEqual(self.q.campos_em_quarentena(T0 + 4000), set(self.q.QUARENTENA_GRUPOS["tudo"]))
        self.assertEqual(len(self.q.QUARENTENA_GRUPOS["tudo"]), 7)


class TestNoResumo(base._Base):
    def setUp(self):
        super().setUp()
        q = self.mod
        q.QUARENTENA_JANELAS = q.quarentena_compilar([(_iso(T0 + 600), _iso(T0 + 1800), ("ar",), "teste com ar quente")])

    def test_so_o_ar_e_so_dentro_da_janela(self):
        dentro = self.mod.extract_values(base._bruta(T0 + 900, temp=60, hum=20))
        self.assertNotIn("air_temp", dentro)
        self.assertNotIn("air_humidity", dentro)
        self.assertIn("soil_moisture", dentro)
        self.assertIn("pressure_hpa", dentro)
        fora = self.mod.extract_values(base._bruta(T0 + 1800, temp=24, hum=60))
        self.assertEqual((fora["air_temp"], fora["air_humidity"]), (24.0, 60.0))

    def test_backfill_tira_o_periodo_e_nao_toca_a_bruta(self):
        for i in range(120):   # 1 h a cada 30 s; 10..30 min = ar quente de teste (60 C, plausível, mas não é o jardim)
            ts = T0 + i * 30
            quente = T0 + 600 <= ts < T0 + 1800
            self.ddb.add(base._bruta(ts, temp=60 if quente else 22, hum=20 if quente else 60))
        r = self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA, "to_day": DIA})
        self.assertTrue(r.get("ok"), r)
        _item, p = self.resumo()
        t = p["s"]["air_temp"]
        self.assertEqual(max(x for x in t["max"] if x is not None), 22)
        self.assertEqual(p["s"]["soil_moisture"]["n"][0] + p["s"]["soil_moisture"]["n"][1], 60)  # solo das 2 faixas inteiro
        self.assertEqual(t["n"][1], 0)                     # 15..30 min: só leitura em quarentena -> sem ar
        self.assertEqual(len(self.ddb.raw), 120)

    def test_getTelemetry_tira_o_mesmo_periodo(self):
        get = v510._carregar_get()
        get.QUARENTENA_JANELAS = self.mod.QUARENTENA_JANELAS
        bruta = base._bruta(T0 + 900, temp=60, hum=20)
        simples = v510._simples(bruta)
        self.assertEqual(get._agg_values(simples), self.mod.extract_values(bruta))
        self.assertNotIn("air_temp", get._agg_values(simples))


if __name__ == "__main__":
    unittest.main(verbosity=1)
