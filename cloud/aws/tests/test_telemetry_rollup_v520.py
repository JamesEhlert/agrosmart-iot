"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS) da Lambda TelemetryRollup v5.2.0
(auditoria das Lambdas de 23/12/2026, pacote 3i do backlog; criado em 2026-12-25T04:09Z):

  ROLLUP-DECODE-01      resumo gravado ilegível = o dia inteiro é refeito (antes os outros intervalos sumiam);
  ROLLUP-NOOP-WRITE-01  lote repetido com o mesmo conteúdo não grava nada;
  ROLLUP-DROP-01        conferência do dia anterior, uma vez por dia e por estação, que conserta o lote perdido;
  OBS-SKIP-01           registro do Stream com chave inválida vira aviso contável.

Rodar (da raiz do repositório): python -B backend/tests/test_telemetry_rollup_v520.py
"""
import json
import os
import sys
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_telemetry_rollup_v500 as H  # noqa: E402  (mesmo DynamoDB falso e mesmas leituras de exemplo)

DEVICE, DIA, T0 = H.DEVICE, H.DIA, H.T0
ONTEM = DIA                      # 2026-12-15
HOJE_T0 = T0 + 86400             # 2026-12-16T00:00:00Z
HOJE = "2026-12-16"
MEIO_DIA = HOJE_T0 + 12 * 3600   # hora em que a conferência do dia anterior já pode rodar


class Base(H._Base):
    def relogio(self, agora):
        self.mod.time = H._Relogio(agora)

    def nomes(self, nivel=None):
        return [l["event_name"] for l in self.logs() if nivel is None or l["level"] == nivel]

    def log(self, nome):
        return [l for l in self.logs() if l["event_name"] == nome]

    def dia_cheio(self, base=T0, n=60, passo=900, soil=40):
        """`n` leituras, uma por intervalo de 15 min, e o resumo gravado delas."""
        self.ddb.add(*[H._bruta(base + i * passo, soil=soil) for i in range(n)])
        self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": self.mod.day_of_ts(base)})

    def estraga(self, dia=DIA, blob=b"isto nao e zlib"):
        item = self.ddb.rollup[(DEVICE, "15m#" + dia)]
        if blob is None:
            del item["slots_z"]
        else:
            item["slots_z"] = {"B": blob}

    def outro_formato(self, v=2, res=900):
        _item, p = self.resumo()
        p["v"], p["res"] = v, res
        return zlib.compress(json.dumps(p).encode("utf-8"))


# ====================================================================================== ROLLUP-DECODE-01
class TestResumoIlegivel(Base):
    def test_controle_resumo_bom_so_refaz_o_intervalo_tocado(self):
        self.dia_cheio()
        self.ddb.add(H._bruta(T0 + 5 * 900 + 30, soil=90))
        antes = self.ddb.n("query")
        self.chamar({"Records": [H._registro(T0 + 5 * 900 + 30)]})
        _item, p = self.resumo()
        self.assertEqual(sum(p["n"]), 61)
        self.assertEqual(self.ddb.n("query") - antes, 1)
        self.assertNotIn("rollup_item_unreadable_full_day_recompute", self.nomes())

    def test_bytes_corrompidos_refazem_o_dia_inteiro(self):
        self.dia_cheio()
        self.estraga()
        self.ddb.add(H._bruta(T0 + 5 * 900 + 30, soil=90))
        self.chamar({"Records": [H._registro(T0 + 5 * 900 + 30)]})
        _item, p = self.resumo()
        self.assertEqual(sum(p["n"]), 61, "as 60 leituras boas continuam no resumo")
        self.assertEqual(sum(1 for c in p["n"] if c > 0), 60)
        aviso = self.log("rollup_item_unreadable_full_day_recompute")
        self.assertEqual(len(aviso), 1)
        self.assertEqual((aviso[0]["level"], aviso[0]["day"]), ("WARN", DIA))

    def test_formato_de_outra_versao_refaz_o_dia_inteiro(self):
        for nome, blob in (("v", lambda s: s.outro_formato(v=2)), ("res", lambda s: s.outro_formato(res=300))):
            with self.subTest(campo=nome):
                self.setUp()
                self.dia_cheio()
                self.estraga(blob=blob(self))
                self.ddb.add(H._bruta(T0 + 5 * 900 + 30))
                self.chamar({"Records": [H._registro(T0 + 5 * 900 + 30)]})
                _item, p = self.resumo()
                self.assertEqual((p["v"], p["res"], sum(p["n"])), (1, 900, 61))

    def test_listas_de_tamanho_errado_refazem_o_dia_inteiro(self):
        self.dia_cheio()
        _item, p = self.resumo()
        p["n"] = p["n"][:10]
        self.estraga(blob=zlib.compress(json.dumps(p).encode("utf-8")))
        self.ddb.add(H._bruta(T0 + 5 * 900 + 30))
        self.chamar({"Records": [H._registro(T0 + 5 * 900 + 30)]})
        self.assertEqual(sum(self.resumo()[1]["n"]), 61)

    def test_item_sem_o_bloco_comprimido_refaz_o_dia_inteiro(self):
        self.dia_cheio()
        self.estraga(blob=None)
        self.ddb.add(H._bruta(T0 + 5 * 900 + 30))
        self.chamar({"Records": [H._registro(T0 + 5 * 900 + 30)]})
        self.assertEqual(sum(self.resumo()[1]["n"]), 61)

    def test_o_conserto_respeita_a_trava_e_sobe_o_rev(self):
        self.dia_cheio()
        rev_antes = int(self.resumo()[0]["rev"]["N"])
        self.estraga()
        self.ddb.add(H._bruta(T0 + 5 * 900 + 30))
        self.chamar({"Records": [H._registro(T0 + 5 * 900 + 30)]})
        self.assertEqual(int(self.resumo()[0]["rev"]["N"]), rev_antes + 1)
        ultimo = [c[1] for c in self.ddb.calls if c[0] == "put_item"][-1]
        self.assertEqual(ultimo["ExpressionAttributeValues"][":r"]["N"], str(rev_antes))

    def test_dia_ilegivel_sem_leitura_bruta_vira_resumo_vazio_legivel(self):
        self.dia_cheio()
        self.estraga()
        self.ddb.raw.clear()
        self.chamar({"Records": [H._registro(T0 + 5 * 900 + 30)]})
        item, p = self.resumo()
        self.assertEqual(sum(p["n"]), 0)
        self.assertEqual(item["raw_count"]["N"], "0")

    def test_backfill_conserta_o_item_ilegivel_mesmo_com_conteudo_igual(self):
        self.dia_cheio()
        self.estraga()
        r = self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA})
        self.assertTrue(r["done"])
        self.assertEqual(sum(self.resumo()[1]["n"]), 60)

    def test_verify_acusa_o_item_ilegivel_sem_gravar(self):
        self.dia_cheio()
        self.estraga()
        gravacoes = self.ddb.n("put_item")
        r = self.chamar({"agrosmart_rollup": "verify", "device_id": DEVICE, "day": DIA})
        self.assertIs(r["stored_readable"], False)
        self.assertIs(r["equal"], False)
        self.assertEqual(len(r["diff_slots"]), 60)
        self.assertEqual(self.ddb.n("put_item"), gravacoes)

    def test_verify_de_item_bom_diz_que_e_legivel(self):
        self.dia_cheio()
        r = self.chamar({"agrosmart_rollup": "verify", "device_id": DEVICE, "day": DIA})
        self.assertEqual((r["equal"], r["stored_readable"], r["closed_at"]), (True, True, None))

    def test_decode_antigo_continua_devolvendo_vazio_para_lixo(self):
        self.assertEqual(self.mod.decode_payload(b"lixo"), self.mod.empty_payload())
        self.assertEqual(self.mod.decode_payload_checked(b"lixo"), (self.mod.empty_payload(), False))
        bom = self.mod.encode_payload(self.mod.empty_payload())
        self.assertEqual(self.mod.decode_payload_checked(bom), (self.mod.empty_payload(), True))
        for ruim in (zlib.compress(b"[1,2]"), zlib.compress(b'"texto"'), zlib.compress(b'{"v":1,"res":900}'),
                     zlib.compress(b'{"v":1,"res":900,"n":[],"s":{}}'), None, 7):
            self.assertIs(self.mod.decode_payload_checked(ruim)[1], False)


# ====================================================================================== ROLLUP-NOOP-WRITE-01
class TestGravacaoRepetida(Base):
    def lote(self):
        base = T0 + 10 * 900
        self.ddb.add(*[H._bruta(base + i * 30, soil=50 + (i % 3)) for i in range(30)])
        return {"Records": [H._registro(base + i * 30) for i in range(30)]}

    def test_lote_identico_tres_vezes_grava_uma_vez_so(self):
        evento = self.lote()
        respostas = [self.chamar(evento) for _ in range(3)]
        self.assertEqual(self.ddb.n("put_item"), 1)
        self.assertEqual(self.resumo()[0]["rev"]["N"], "1")
        self.assertEqual([r["unchanged"] for r in respostas], [0, 1, 1])
        self.assertEqual([r["raw_items"] for r in respostas], [30, 30, 30])

    def test_o_log_do_lote_conta_os_dias_sem_mudanca(self):
        evento = self.lote()
        self.chamar(evento)
        self.chamar(evento)
        lotes = self.log("rollup_stream_batch")
        self.assertNotIn("days_unchanged", lotes[0])
        self.assertEqual(lotes[1]["days_unchanged"], 1)

    def test_leitura_nova_no_mesmo_intervalo_grava(self):
        evento = self.lote()
        self.chamar(evento)
        self.ddb.add(H._bruta(T0 + 10 * 900 + 899, soil=99))
        self.chamar({"Records": [H._registro(T0 + 10 * 900 + 899)]})
        self.assertEqual(self.resumo()[0]["rev"]["N"], "2")
        self.assertEqual(self.resumo()[1]["s"]["soil_moisture"]["max"][10], 99.0)

    def test_leitura_apagada_grava(self):
        evento = self.lote()
        self.chamar(evento)
        self.ddb.raw.clear()
        self.chamar(evento)
        self.assertEqual(self.resumo()[0]["rev"]["N"], "2")
        self.assertEqual(sum(self.resumo()[1]["n"]), 0)

    def test_backfill_repetido_nao_regrava(self):
        self.dia_cheio()
        self.assertEqual(self.ddb.n("put_item"), 1)
        r = self.chamar({"agrosmart_rollup": "backfill", "device_id": DEVICE, "from_day": DIA})
        self.assertEqual(self.ddb.n("put_item"), 1)
        self.assertEqual((r["days_done"], r["raw_items"], r["days_with_data"]), (1, 60, 1))

    def test_horario_de_atualizacao_nao_muda_sem_gravacao(self):
        evento = self.lote()
        self.chamar(evento)
        antes = self.resumo()[0]["updated_at"]["N"]
        self.relogio(H.AGORA + 500)
        self.chamar(evento)
        self.assertEqual(self.resumo()[0]["updated_at"]["N"], antes)


# ====================================================================================== ROLLUP-DROP-01
class TestConferenciaDoDiaAnterior(Base):
    def setUp(self):
        super().setUp()
        self.relogio(MEIO_DIA)
        self.mod._close_memo.clear()

    def lote_de_hoje(self, i=0):
        ts = HOJE_T0 + 3600 + i * 30
        self.ddb.add(H._bruta(ts))
        return {"Records": [H._registro(ts)]}

    def ontem_com_lote_perdido(self):
        """Ontem: 60 leituras resumidas e mais 8 que chegaram à tabela bruta mas cujo lote se perdeu."""
        self.relogio(MEIO_DIA - 86400)
        self.dia_cheio()
        self.relogio(MEIO_DIA)
        self.ddb.add(*[H._bruta(T0 + (70 + i) * 900, soil=77) for i in range(8)])

    def test_lote_perdido_de_ontem_e_consertado_no_primeiro_lote_de_hoje(self):
        self.ontem_com_lote_perdido()
        self.assertEqual(sum(self.resumo(ONTEM)[1]["n"]), 60)
        self.chamar(self.lote_de_hoje())
        item, p = self.resumo(ONTEM)
        self.assertEqual(sum(p["n"]), 68)
        self.assertEqual(item["closed_at"]["N"], str(MEIO_DIA))
        aviso = self.log("rollup_day_repaired")
        self.assertEqual(len(aviso), 1)
        self.assertEqual((aviso[0]["level"], aviso[0]["day"], aviso[0]["changed_slots"]), ("WARN", ONTEM, 8))
        self.assertEqual(self.log("rollup_stream_batch")[-1]["prev_day_check"], {"repaired": 1})

    def test_dia_inteiro_perdido_tambem_e_refeito(self):
        self.ddb.add(*[H._bruta(T0 + i * 900) for i in range(20)])
        self.chamar(self.lote_de_hoje())
        item, p = self.resumo(ONTEM)
        self.assertEqual(sum(p["n"]), 20)
        self.assertIn("closed_at", item)
        self.assertEqual(self.log("rollup_day_repaired")[0]["had_item"], False)

    def test_dia_certo_so_ganha_a_marca_sem_aviso(self):
        self.relogio(MEIO_DIA - 86400)
        self.dia_cheio()
        self.relogio(MEIO_DIA)
        self.chamar(self.lote_de_hoje())
        item, p = self.resumo(ONTEM)
        self.assertEqual((sum(p["n"]), item["closed_at"]["N"], item["rev"]["N"]), (60, str(MEIO_DIA), "2"))
        self.assertEqual(self.nomes("WARN"), [])
        self.assertEqual(len(self.log("rollup_day_closed")), 1)

    def test_segundo_lote_do_dia_nao_confere_de_novo(self):
        self.ontem_com_lote_perdido()
        self.chamar(self.lote_de_hoje(0))
        chamadas = len(self.ddb.calls)
        self.chamar(self.lote_de_hoje(1))
        novas = [c[0] for c in self.ddb.calls[chamadas:]]
        self.assertEqual(novas, ["query", "get_item", "put_item"], "só o trabalho do próprio lote")

    def test_ambiente_novo_le_a_marca_e_nao_recalcula(self):
        self.ontem_com_lote_perdido()
        self.chamar(self.lote_de_hoje(0))
        self.mod._close_memo.clear()            # como se a AWS tivesse criado outro ambiente de execução
        chamadas = len(self.ddb.calls)
        self.chamar(self.lote_de_hoje(1))
        novas = [c[0] for c in self.ddb.calls[chamadas:]]
        self.assertEqual(novas, ["query", "get_item", "put_item", "get_item"])
        self.assertEqual(self.resumo(ONTEM)[0]["rev"]["N"], "2")

    def test_antes_de_meia_hora_do_dia_nao_confere(self):
        self.ontem_com_lote_perdido()
        self.relogio(HOJE_T0 + 1799)
        ts = HOJE_T0 + 60
        self.ddb.add(H._bruta(ts))
        self.chamar({"Records": [H._registro(ts)]})
        self.assertEqual(sum(self.resumo(ONTEM)[1]["n"]), 60)
        self.assertNotIn("closed_at", self.resumo(ONTEM)[0])
        self.relogio(HOJE_T0 + 1800)
        self.chamar({"Records": [H._registro(ts)]})
        self.assertEqual(sum(self.resumo(ONTEM)[1]["n"]), 68)

    def test_sem_folga_de_tempo_deixa_para_o_proximo_lote(self):
        self.ontem_com_lote_perdido()
        self.chamar(self.lote_de_hoje(0), H._Ctx(restante_ms=29000))
        self.assertEqual(sum(self.resumo(ONTEM)[1]["n"]), 60)
        self.chamar(self.lote_de_hoje(1), H._Ctx(restante_ms=60000))
        self.assertEqual(sum(self.resumo(ONTEM)[1]["n"]), 68)

    def test_ontem_sem_leitura_e_sem_resumo_nao_cria_item(self):
        self.chamar(self.lote_de_hoje())
        self.assertNotIn((DEVICE, "15m#" + ONTEM), self.ddb.rollup)
        self.assertNotIn("rollup_day_repaired", self.nomes())
        chamadas = len(self.ddb.calls)
        self.chamar(self.lote_de_hoje(1))
        self.assertEqual([c[0] for c in self.ddb.calls[chamadas:]], ["query", "get_item", "put_item"])

    def test_falha_na_conferencia_nao_derruba_o_lote_e_espera_15_min(self):
        self.ontem_com_lote_perdido()
        original = self.mod.recompute

        def recompute(device_id, day, slots, now_epoch, close=False):
            if close:
                raise RuntimeError("falha simulada")
            return original(device_id, day, slots, now_epoch, close)

        self.mod.recompute = recompute
        r = self.chamar(self.lote_de_hoje(0))
        self.assertIs(r["ok"], True)
        falha = self.log("rollup_day_close_failed")
        self.assertEqual((len(falha), falha[0]["level"], falha[0]["error"]), (1, "WARN", "RuntimeError"))
        self.chamar(self.lote_de_hoje(1))
        self.assertEqual(len(self.log("rollup_day_close_failed")), 1, "dentro dos 15 min não tenta de novo")
        self.mod.recompute = original
        self.relogio(MEIO_DIA + 901)
        self.chamar(self.lote_de_hoje(2))
        self.assertEqual(sum(self.resumo(ONTEM)[1]["n"]), 68)

    def test_lote_com_falha_nao_faz_a_conferencia(self):
        self.ontem_com_lote_perdido()
        evento = self.lote_de_hoje()
        self.ddb.boom_query = True
        with self.assertRaises(RuntimeError):
            self.chamar(evento)
        self.assertEqual(sum(self.resumo(ONTEM)[1]["n"]), 60)
        self.assertEqual(self.mod._close_memo, {})

    def test_leitura_atrasada_em_dia_conferido_tira_a_marca_e_o_dia_e_conferido_de_novo(self):
        self.ontem_com_lote_perdido()
        self.chamar(self.lote_de_hoje(0))
        self.assertIn("closed_at", self.resumo(ONTEM)[0])
        atrasada = T0 + 90 * 900
        self.ddb.add(H._bruta(atrasada, soil=12))
        self.chamar({"Records": [H._registro(atrasada)]})
        self.assertNotIn("closed_at", self.resumo(ONTEM)[0])
        self.assertEqual(sum(self.resumo(ONTEM)[1]["n"]), 69)
        self.mod._close_memo.clear()
        self.chamar(self.lote_de_hoje(1))
        self.assertIn("closed_at", self.resumo(ONTEM)[0])
        self.assertEqual(len(self.log("rollup_day_repaired")), 1, "a segunda conferência não achou diferença")

    def test_lote_repetido_em_dia_conferido_mantem_a_marca(self):
        self.ontem_com_lote_perdido()
        self.chamar(self.lote_de_hoje(0))
        rev = self.resumo(ONTEM)[0]["rev"]["N"]
        self.chamar({"Records": [H._registro(T0 + 70 * 900)]})
        self.assertEqual(self.resumo(ONTEM)[0]["rev"]["N"], rev)
        self.assertIn("closed_at", self.resumo(ONTEM)[0])

    def test_item_ilegivel_de_ontem_e_refeito_na_conferencia(self):
        self.ontem_com_lote_perdido()
        self.estraga(ONTEM)
        self.chamar(self.lote_de_hoje())
        self.assertEqual(sum(self.resumo(ONTEM)[1]["n"]), 68)
        self.assertIn("rollup_item_unreadable_full_day_recompute", self.nomes("WARN"))
        self.assertNotIn("rollup_day_repaired", self.nomes())

    def test_cada_estacao_tem_a_sua_conferencia_e_ha_teto_por_lote(self):
        estacoes = ["ESTACAO_%02d" % i for i in range(7)]
        registros = []
        for dev in estacoes:
            self.ddb.add(H._bruta(T0 + 900, device=dev), H._bruta(HOJE_T0 + 3600, device=dev))
            registros.append(H._registro(HOJE_T0 + 3600, device=dev))
        self.chamar({"Records": registros})
        conferidas = [d for d in estacoes if (d, "15m#" + ONTEM) in self.ddb.rollup]
        self.assertEqual(conferidas, estacoes[:5])
        self.chamar({"Records": registros})
        conferidas = [d for d in estacoes if (d, "15m#" + ONTEM) in self.ddb.rollup]
        self.assertEqual(conferidas, estacoes)

    def test_a_conferencia_le_e_grava_so_as_tabelas_da_funcao(self):
        self.ontem_com_lote_perdido()
        self.chamar(self.lote_de_hoje())
        tabelas = {c[1].get("TableName") for c in self.ddb.calls}
        self.assertEqual(tabelas, {self.mod.RAW_TABLE, self.mod.ROLLUP_TABLE})
        self.assertEqual({c[0] for c in self.ddb.calls}, {"query", "get_item", "put_item"})

    def test_backfill_manual_nao_marca_o_dia(self):
        self.dia_cheio()
        self.assertNotIn("closed_at", self.resumo(ONTEM)[0])

    def test_memoria_das_conferencias_tem_teto(self):
        for i in range(self.mod.CLOSE_MEMO_MAX):
            self.mod._close_memo["E%d" % i] = (ONTEM, MEIO_DIA + 86400)
        self.chamar(self.lote_de_hoje())
        self.assertLessEqual(len(self.mod._close_memo), 1)


# ====================================================================================== OBS-SKIP-01 e versão
class TestAvisosEVersao(Base):
    def test_chave_invalida_vira_aviso_contavel(self):
        self.ddb.add(H._bruta(T0 + 900))
        evento = {"Records": [H._registro(T0 + 900), H._registro(5), H._registro(T0, device="a b"),
                              {"eventSource": "aws:dynamodb", "dynamodb": {}}]}
        r = self.chamar(evento)
        self.assertEqual((r["days"], r["skipped"]), (1, 3))
        aviso = self.log("rollup_stream_records_skipped")
        self.assertEqual(len(aviso), 1)
        self.assertEqual((aviso[0]["level"], aviso[0]["skipped"], aviso[0]["records"]), ("WARN", 3, 4))
        self.assertNotIn("a b", json.dumps(aviso))

    def test_lote_sem_chave_invalida_nao_avisa(self):
        self.ddb.add(H._bruta(T0 + 900))
        self.chamar({"Records": [H._registro(T0 + 900)]})
        self.assertEqual(self.nomes("WARN"), [])

    def test_versao_e_formato(self):
        self.assertEqual(self.mod.VERSAO, "v5.2.0")
        self.assertEqual(self.mod.ROLLUP_SCHEMA, 1)
        with open(os.path.join(H.RAIZ, H.ROLLUP_REL), encoding="utf-8") as fh:
            self.assertIn("VERSAO: v5.2.0", fh.read())

    def test_marca_de_conferido_fica_fora_do_bloco_que_a_leitura_usa(self):
        item = self.mod.build_item(DEVICE, DIA, self.mod.empty_payload(), 1, H.AGORA, closed_at=H.AGORA)
        self.assertEqual(item["closed_at"], {"N": str(H.AGORA)})
        bloco = json.loads(zlib.decompress(item["slots_z"]["B"]).decode("utf-8"))
        self.assertEqual(sorted(bloco), ["n", "res", "s", "v"])
        self.assertNotIn("closed_at", self.mod.build_item(DEVICE, DIA, self.mod.empty_payload(), 1, H.AGORA))


if __name__ == "__main__":
    unittest.main(verbosity=1)
