"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da PresenceToFirestore v5.31.0
(TA-79, pacote 3m do backlog; criado em 2026-12-28T04:15Z):

  OTA-STATUS-01  o resultado do OTA nao depende da ordem em que o ACK `done` e a presenca chegam:
                 a estacao `online` na versao alvo de um pedido aberto fecha o OTA ("em observacao"
                 ou "confirmado"); sem o campo `ota_pending_verify` vale "em observacao";
  PRES-NVS-01    depois de um reset da NVS aceito, evento atrasado do boot anterior e descartado.

O Firestore e o dicionario em memoria do test_presence_v530.py; nenhuma chamada sai da maquina.
Rodar (da raiz do repositorio): python -B backend/tests/test_presence_v531.py
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_presence_v530 as T  # noqa: E402  (Firestore falso, evento e classe Base)

PR = T.PR
DEV = T.DEV
AGORA = T.AGORA
VISAO = f"devices/{DEV}/demo_view/current"
HIST = f"devices/{DEV}/history/ota-boot-ota-1"


class BaseOta(T.Base):
    """Estacao no boot A (fw 5.35.1) com um OTA para a 5.35.3 no estado pedido."""

    def ota(self, **campos):
        st = {"status": "received", "awaiting_reboot": False, "in_progress": True,
              "target_version": "5.35.3", "previous_version": "5.35.1", "origin_boot_id": "BOOT-A",
              "last_command_id": "ota-1", "started_epoch": AGORA - 240, "expires_epoch": AGORA + 60}
        st.update(campos)
        self.boot_antigo(valve_open=False, current_command_id=None)
        self.doc()["ota_status"] = {k: v for k, v in st.items() if v is not ...}

    def ack_done_atrasado(self, boot="BOOT-B"):
        """O que a AckToFirestore grava quando o `done ota_rebooting` chega (mescla, como no Firestore)."""
        self.doc()["ota_status"].update({"status": "rebooting", "awaiting_reboot": True,
                                         "in_progress": False, "reason": "ota_rebooting",
                                         "origin_boot_id": boot})

    def st(self):
        return self.doc()["ota_status"]

    def nova(self, **campos):
        """Presenca do firmware novo (boot B, contador 21, fw 5.35.3)."""
        base = {"fw": "5.35.3", "part": "app1"}
        base.update(campos)
        return self.chama(**base)


# ---------------------------------------------------------------------------------------------
# OTA-STATUS-01: a ordem real de 11/12 (birth -> ack done -> heartbeat)
# ---------------------------------------------------------------------------------------------
class OrdemDoOtaDe1112(BaseOta):
    def test_birth_na_versao_alvo_com_o_pedido_em_received_vira_verificando(self):
        self.ota()
        r = self.nova(kind="birth", ota_pending_verify=True)
        self.assertEqual(r["ota_verification"], "verifying")
        self.assertEqual(self.st()["status"], "verifying")
        self.assertEqual(self.st()["verifying_boot_id"], "BOOT-B")
        self.assertIs(self.st()["in_progress"], False)
        self.assertEqual(self.db.docs[HIST]["reason"], "ota_observing")
        self.assertIn("ota_result_recovered_from_presence", self.nomes("INFO"))

    def test_sequencia_inteira_birth_depois_done_depois_aprovacao(self):
        self.ota()
        self.nova(kind="birth", ota_pending_verify=True)
        self.ack_done_atrasado()
        self.assertEqual(self.st()["status"], "rebooting")
        r = self.nova(kind="heartbeat", ota_pending_verify=True, uptime_ms=60000)
        self.assertEqual(r["ota_verification"], "verifying")
        r = self.nova(kind="heartbeat", ota_pending_verify=False, uptime_ms=95000)
        self.assertEqual(r["ota_verification"], "verified_online")
        self.assertEqual(self.st()["status"], "verified_online")
        self.assertEqual(self.st()["verified_fw"], "5.35.3")
        self.assertIs(self.st()["awaiting_reboot"], False)
        self.assertEqual(self.db.docs[HIST]["result"], "success")

    def test_estado_preso_em_rebooting_e_confirmado_pelo_heartbeat_da_aprovacao(self):
        # O que ficou no Firestore em 11/12 com a 5.30.0: birth ignorado, done virou rebooting.
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False, origin_boot_id="BOOT-B")
        self.doc()["connection"].update({"boot_id": "BOOT-B", "boot_count": 21, "session_seq": 1,
                                         "fw": "5.35.3"})
        r = self.nova(kind="heartbeat", ota_pending_verify=False, uptime_ms=95000)
        self.assertEqual(r["ota_verification"], "verified_online")
        self.assertEqual(self.st()["verified_boot_id"], "BOOT-B")
        self.assertIn("ota_result_recovered_from_presence", self.nomes("INFO"))

    def test_estado_preso_em_rebooting_vira_verificando_enquanto_a_estacao_observa(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False, origin_boot_id="BOOT-B")
        self.doc()["connection"].update({"boot_id": "BOOT-B", "boot_count": 21, "session_seq": 1})
        r = self.nova(kind="heartbeat", ota_pending_verify=True)
        self.assertEqual(r["ota_verification"], "verifying")
        self.assertEqual(self.st()["verifying_boot_id"], "BOOT-B")
        # o heartbeat seguinte, ainda em observacao, nao regrava nada do OTA
        self.logs.clear()
        r = self.nova(kind="heartbeat", ota_pending_verify=True, uptime_ms=70000)
        self.assertIsNone(r["ota_verification"])
        self.assertNotIn("ota_result_recovered_from_presence", self.nomes())

    def test_done_que_chega_depois_da_confirmacao_e_curado_no_heartbeat_seguinte(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False)
        self.nova(kind="birth", ota_pending_verify=False)
        self.assertEqual(self.st()["status"], "verified_online")
        self.ack_done_atrasado()
        r = self.nova(kind="heartbeat", ota_pending_verify=False, uptime_ms=120000)
        self.assertEqual(r["ota_verification"], "verified_online")
        self.assertEqual(self.st()["status"], "verified_online")

    def test_identificador_de_observacao_de_um_ota_antigo_nao_trava_a_confirmacao(self):
        # `ota_status` e gravado com mescla: o `verifying_boot_id` do OTA anterior continua la.
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False,
                 verifying_boot_id="BOOT-DE-OUTRO-OTA", verified_fw="5.31.0")
        self.doc()["connection"].update({"boot_id": "BOOT-B", "boot_count": 21, "session_seq": 1})
        r = self.nova(kind="heartbeat", ota_pending_verify=False)
        self.assertEqual(r["ota_verification"], "verified_online")
        self.assertEqual(self.st()["verified_fw"], "5.35.3")

    def test_done_perdido_de_vez_o_heartbeat_do_mesmo_boot_ainda_fecha(self):
        # birth e done perdidos; a presenca gravada ja e do boot novo (sem promocao a birth)
        self.ota(status="started")
        self.doc()["connection"].update({"boot_id": "BOOT-B", "boot_count": 21, "session_seq": 1})
        r = self.nova(kind="heartbeat", ota_pending_verify=False)
        self.assertEqual(r["ota_verification"], "verified_online")

    def test_pedido_em_pending_tambem_vale(self):
        self.ota(status="pending")
        r = self.nova(kind="birth", ota_pending_verify=True)
        self.assertEqual(r["ota_verification"], "verifying")

    def test_resultado_recuperado_chega_na_visao_do_convidado_sem_identificadores(self):
        self.ota()
        self.db.docs[VISAO] = {"online": True}
        self.nova(kind="birth", ota_pending_verify=True)
        self.assertEqual(self.db.docs[VISAO]["ota_status"]["status"], "verifying")
        self.assertNotIn("verifying_boot_id", self.db.docs[VISAO]["ota_status"])
        self.ack_done_atrasado()
        self.nova(kind="heartbeat", ota_pending_verify=False, uptime_ms=95000)
        self.assertEqual(self.db.docs[VISAO]["ota_status"]["status"], "verified_online")
        self.assertNotIn("verified_boot_id", self.db.docs[VISAO]["ota_status"])

    def test_log_da_recuperacao_so_leva_comando_tipo_estado_e_versao(self):
        self.ota()
        self.nova(kind="birth", ota_pending_verify=True, ip="127.0.0.1")
        campos = [f for (_lv, n, f) in self.logs if n == "ota_result_recovered_from_presence"][0]
        self.assertEqual(sorted(campos), ["command_id", "ota_status_cur", "presence_kind", "reported_fw"])
        self.assertEqual((campos["presence_kind"], campos["ota_status_cur"]), ("birth", "received"))


# ---------------------------------------------------------------------------------------------
# OTA-STATUS-01: o que NAO pode mudar
# ---------------------------------------------------------------------------------------------
class ProvaPositivaTemLimites(BaseOta):
    def test_ordem_normal_continua_igual_e_sem_log_de_recuperacao(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False)
        r = self.nova(kind="birth", ota_pending_verify=True)
        self.assertEqual(r["ota_verification"], "verifying")
        r = self.nova(kind="heartbeat", ota_pending_verify=False, uptime_ms=95000)
        self.assertEqual(r["ota_verification"], "verified_online")
        self.assertNotIn("ota_result_recovered_from_presence", self.nomes())

    def test_birth_na_versao_antiga_com_o_pedido_em_received_nao_vira_rollback(self):
        # e o boot do reinicio limpo (baixa sem MQTT): ainda esta na versao antiga
        self.ota()
        r = self.chama(kind="birth", fw="5.35.1")
        self.assertIsNone(r["ota_verification"])
        self.assertEqual(self.st()["status"], "received")
        self.assertNotIn(HIST, self.db.docs)

    def test_heartbeat_na_versao_antiga_com_o_pedido_em_rebooting_nao_mexe(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False, origin_boot_id="BOOT-B")
        self.doc()["connection"].update({"boot_id": "BOOT-B", "boot_count": 21, "session_seq": 1})
        r = self.chama(kind="heartbeat", fw="5.35.1", ota_pending_verify=False)
        self.assertIsNone(r["ota_verification"])
        self.assertEqual(self.st()["status"], "rebooting")

    def test_pedido_aberto_ha_mais_de_duas_horas_nao_e_fechado_pela_versao(self):
        self.ota(started_epoch=AGORA - 7201)
        r = self.nova(kind="birth", ota_pending_verify=False)
        self.assertIsNone(r["ota_verification"])
        self.assertEqual(self.st()["status"], "received")

    def test_no_limite_das_duas_horas_ainda_vale(self):
        self.ota(started_epoch=AGORA - 7200)
        r = self.nova(kind="birth", ota_pending_verify=False)
        self.assertEqual(r["ota_verification"], "verified_online")

    def test_pedido_sem_horario_de_inicio_nao_e_fechado_pela_versao(self):
        self.ota(started_epoch=...)
        r = self.nova(kind="birth", ota_pending_verify=False)
        self.assertIsNone(r["ota_verification"])

    def test_received_sem_in_progress_nao_e_pedido_aberto(self):
        self.ota(in_progress=False)
        r = self.nova(kind="birth", ota_pending_verify=False)
        self.assertIsNone(r["ota_verification"])

    def test_reinstalar_a_mesma_versao_nao_e_confirmado_pelo_heartbeat(self):
        self.ota(previous_version="5.35.3")
        self.doc()["connection"]["fw"] = "5.35.3"
        r = self.chama(kind="heartbeat", boot_id="BOOT-A", boot_count=20, session_seq=5, fw="5.35.3",
                       ota_pending_verify=False)
        self.assertIsNone(r["ota_verification"])
        self.assertEqual(self.st()["status"], "received")

    def test_estado_final_nunca_e_reaberto(self):
        for final in ("verified_online", "rolled_back", "failed"):
            with self.subTest(final=final):
                self.ota(status=final, in_progress=False, awaiting_reboot=False)
                self.doc()["connection"].update({"boot_id": "BOOT-B", "boot_count": 21, "session_seq": 1})
                r = self.nova(kind="heartbeat", ota_pending_verify=False)
                self.assertIsNone(r["ota_verification"])
                self.assertEqual(self.st()["status"], final)
                self.assertNotIn(HIST, self.db.docs)

    def test_offline_na_versao_alvo_nao_fecha_o_ota(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False)
        r = self.nova(state="offline", kind="lwt", boot_id="BOOT-A", boot_count=20, session_seq=5)
        self.assertIsNone(r["ota_verification"])
        self.assertEqual(self.st()["status"], "rebooting")

    def test_sem_ota_nenhum_a_presenca_nao_cria_ota_status(self):
        self.boot_antigo(valve_open=False, current_command_id=None)
        self.nova(kind="birth", ota_pending_verify=False)
        self.assertNotIn("ota_status", self.doc())

    def test_versao_com_v_na_frente_e_comparada_sem_o_v(self):
        self.ota(target_version="v5.35.3")
        r = self.nova(kind="birth", fw="V5.35.3", ota_pending_verify=True)
        self.assertEqual(r["ota_verification"], "verifying")

    def test_rollback_pelo_birth_de_outro_boot_continua_valendo(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False)
        r = self.chama(kind="birth", fw="5.35.1")
        self.assertEqual(r["ota_verification"], "rolled_back")

    def test_estado_gravado_com_tipos_estranhos_nao_derruba(self):
        self.ota(started_epoch="ontem", target_version=5353, previous_version=None)
        r = self.nova(kind="birth", ota_pending_verify=True)
        self.assertIs(r["ok"], True)
        self.doc()["ota_status"] = "texto"
        r = self.nova(kind="heartbeat", ota_pending_verify=False, uptime_ms=50000)
        self.assertIs(r["ok"], True)


class FuncaoDaProvaPositiva(unittest.TestCase):
    def prova(self, fw="5.35.3", agora=AGORA, **st):
        base = {"status": "received", "in_progress": True, "awaiting_reboot": False,
                "target_version": "5.35.3", "previous_version": "5.35.1", "started_epoch": AGORA - 60}
        base.update(st)
        return PR._ota_result_proven_by_fw(base, fw, agora)

    def test_tabela(self):
        casos = [
            ({}, True),
            ({"status": "pending"}, True),
            ({"status": "started"}, True),
            ({"status": "rebooting", "in_progress": False, "started_epoch": 0}, True),
            ({"status": "done", "awaiting_reboot": True, "in_progress": False}, True),
            ({"status": "verifying"}, False),
            ({"status": "verified_online"}, False),
            ({"status": "rolled_back", "awaiting_reboot": True}, False),
            ({"status": "failed"}, False),
            ({"status": "done", "in_progress": False}, False),
            ({"status": ""}, False),
            ({"target_version": ""}, False),
            ({"target_version": "5.35.4"}, False),
            ({"previous_version": "5.35.3"}, False),
            ({"in_progress": "true"}, False),
            ({"started_epoch": AGORA - 7201}, False),
            ({"started_epoch": -5}, False),
        ]
        for st, esperado in casos:
            with self.subTest(st=st):
                self.assertIs(self.prova(**st), esperado)

    def test_sem_versao_informada_ou_estado_que_nao_e_objeto(self):
        self.assertIs(self.prova(fw=""), False)
        self.assertIs(PR._ota_result_proven_by_fw(None, "5.35.3", AGORA), False)
        self.assertIs(PR._ota_result_proven_by_fw(["x"], "5.35.3", AGORA), False)


# ---------------------------------------------------------------------------------------------
# OTA-STATUS-01, nota L12: presenca sem o campo `ota_pending_verify`
# ---------------------------------------------------------------------------------------------
class SemOCampoDeObservacao(BaseOta):
    def test_birth_na_versao_alvo_sem_o_campo_fica_em_observacao(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False)
        r = self.nova(kind="birth")
        self.assertEqual(r["ota_verification"], "verifying")
        self.assertEqual(self.st()["status"], "verifying")

    def test_campo_que_nao_e_booleano_vale_como_ausente(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False)
        r = self.nova(kind="birth", ota_pending_verify="false")
        self.assertEqual(r["ota_verification"], "verifying")

    def test_so_o_falso_explicito_confirma(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False)
        self.nova(kind="birth")
        r = self.nova(kind="heartbeat", uptime_ms=60000)
        self.assertIsNone(r["ota_verification"])
        self.assertEqual(self.st()["status"], "verifying")
        r = self.nova(kind="heartbeat", ota_pending_verify=False, uptime_ms=95000)
        self.assertEqual(r["ota_verification"], "verified_online")

    def test_heartbeat_sem_o_campo_com_o_pedido_preso_fica_em_observacao(self):
        self.ota(status="rebooting", awaiting_reboot=True, in_progress=False, origin_boot_id="BOOT-B")
        self.doc()["connection"].update({"boot_id": "BOOT-B", "boot_count": 21, "session_seq": 1})
        r = self.nova(kind="heartbeat")
        self.assertEqual(r["ota_verification"], "verifying")


# ---------------------------------------------------------------------------------------------
# PRES-NVS-01
# ---------------------------------------------------------------------------------------------
class BootAposentado(T.Base):
    def reset_da_nvs(self):
        """Boot A (contador 20) online; a memoria e apagada e o boot N (contador 1) e aceito."""
        self.boot_antigo(valve_open=False, current_command_id=None)
        r = self.chama(kind="birth", boot_id="BOOT-N", boot_count=1, session_seq=1, epoch=AGORA)
        self.assertIs(r["stale_presence_ignored"], False)
        self.logs.clear()

    def conn(self):
        return self.doc()["connection"]

    def test_reset_aceito_guarda_o_boot_anterior(self):
        self.reset_da_nvs()
        self.assertEqual((self.conn()["retired_boot_id"], self.conn()["retired_boot_count"],
                          self.conn()["retired_boot_epoch"]), ("BOOT-A", 20, AGORA))
        self.assertEqual(self.conn()["boot_id"], "BOOT-N")

    def test_offline_atrasado_do_boot_anterior_e_descartado(self):
        self.reset_da_nvs()
        r = self.chama(state="offline", kind="lwt", boot_id="BOOT-A", boot_count=20, session_seq=5)
        self.assertIs(r["stale_presence_ignored"], True)
        self.assertIs(self.doc()["online"], True)
        self.assertEqual(self.conn()["boot_id"], "BOOT-N")
        motivo = [f["reason"] for (lv, n, f) in self.logs if n == "stale_presence_ignored"]
        self.assertEqual(motivo, ["retired_boot_id"])

    def test_online_atrasado_do_boot_anterior_tambem_e_descartado(self):
        self.reset_da_nvs()
        r = self.chama(kind="heartbeat", boot_id="BOOT-A", boot_count=20, session_seq=5)
        self.assertIs(r["stale_presence_ignored"], True)
        self.assertEqual(self.conn()["boot_count"], 1)

    def test_offline_do_proprio_boot_novo_continua_valendo(self):
        self.reset_da_nvs()
        r = self.chama(state="offline", kind="lwt", boot_id="BOOT-N", boot_count=1, session_seq=1)
        self.assertIs(r["stale_presence_ignored"], False)
        self.assertIs(self.doc()["online"], False)

    def test_boot_seguinte_e_aceito_e_o_aposentado_continua_barrado(self):
        self.reset_da_nvs()
        r = self.chama(kind="birth", boot_id="BOOT-O", boot_count=2, session_seq=1)
        self.assertIs(r["stale_presence_ignored"], False)
        self.assertEqual(self.conn()["boot_id"], "BOOT-O")
        self.assertEqual(self.conn()["retired_boot_id"], "BOOT-A")
        r = self.chama(state="offline", kind="lwt", boot_id="BOOT-A", boot_count=20, session_seq=5)
        self.assertIs(r["stale_presence_ignored"], True)
        self.assertIs(self.doc()["online"], True)

    def test_depois_de_seis_horas_o_boot_deixa_de_ser_aposentado(self):
        self.reset_da_nvs()
        PR.time.time = lambda: AGORA + 21601
        r = self.chama(state="offline", kind="lwt", boot_id="BOOT-A", boot_count=20, session_seq=5)
        self.assertIs(r["stale_presence_ignored"], False)

    def test_no_limite_das_seis_horas_ainda_e_barrado(self):
        self.reset_da_nvs()
        PR.time.time = lambda: AGORA + 21600
        r = self.chama(state="offline", kind="lwt", boot_id="BOOT-A", boot_count=20, session_seq=5)
        self.assertIs(r["stale_presence_ignored"], True)

    def test_evento_antigo_sem_boot_id_vale_pelo_contador_igual(self):
        self.reset_da_nvs()
        r = self.chama(state="offline", kind="lwt", boot_id=..., boot_count=20, session_seq=5)
        self.assertIs(r["stale_presence_ignored"], True)
        motivo = [f["reason"] for (lv, n, f) in self.logs if n == "stale_presence_ignored"]
        self.assertEqual(motivo, ["retired_boot_count_without_id(20)"])

    def test_evento_sem_boot_id_com_outro_contador_segue_a_regra_antiga(self):
        self.reset_da_nvs()
        r = self.chama(kind="heartbeat", boot_id=..., boot_count=21, session_seq=1)
        self.assertIs(r["stale_presence_ignored"], False)

    def test_outro_boot_com_o_contador_do_aposentado_nao_e_barrado(self):
        # 19 reinicios depois do reset, o contador chega a 20 com um boot_id novo: e boot de verdade
        self.reset_da_nvs()
        self.conn()["boot_count"] = 19
        r = self.chama(kind="birth", boot_id="BOOT-Z", boot_count=20, session_seq=1)
        self.assertIs(r["stale_presence_ignored"], False)
        self.assertEqual(self.conn()["boot_id"], "BOOT-Z")

    def test_boot_normal_com_contador_maior_nao_aposenta_ninguem(self):
        self.boot_antigo(valve_open=False, current_command_id=None)
        self.chama(kind="birth")
        self.assertNotIn("retired_boot_id", self.conn())

    def test_contador_menor_recusado_nao_aposenta_ninguem(self):
        self.boot_antigo(valve_open=False, current_command_id=None)
        r = self.chama(kind="birth", boot_id="BOOT-N", boot_count=1, epoch=AGORA - 5000)
        self.assertIs(r["stale_presence_ignored"], True)
        self.assertNotIn("retired_boot_id", self.conn())

    def test_campos_do_aposentado_nao_vao_para_a_visao_do_convidado(self):
        self.boot_antigo(valve_open=False, current_command_id=None)
        self.db.docs[VISAO] = {"online": True}
        self.chama(kind="birth", boot_id="BOOT-N", boot_count=1, session_seq=1, epoch=AGORA)
        self.assertIn("retired_boot_id", self.conn())
        visao = json.dumps(self.db.docs[VISAO], default=str)
        self.assertNotIn("retired", visao)
        self.assertNotIn("BOOT-A", visao)

    def test_campos_gravados_com_tipos_estranhos_nao_derrubam(self):
        self.reset_da_nvs()
        self.conn().update({"retired_boot_epoch": "ontem", "retired_boot_count": [1], "retired_boot_id": {"a": 1}})
        r = self.chama(kind="heartbeat", boot_id="BOOT-N", boot_count=1, session_seq=1)
        self.assertIs(r["ok"], True)
        self.assertIs(r["stale_presence_ignored"], False)

    def test_funcao_do_motivo(self):
        prev = {"retired_boot_id": "BOOT-A", "retired_boot_count": 20, "retired_boot_epoch": AGORA}
        f = PR._retired_boot_reason
        self.assertEqual(f(prev, {"boot_id": "BOOT-A"}, AGORA + 10), "retired_boot_id")
        self.assertEqual(f(prev, {"boot_id": "BOOT-X", "boot_count": 20}, AGORA + 10), "")
        self.assertEqual(f(prev, {"boot_count": 20}, AGORA + 10), "retired_boot_count_without_id(20)")
        self.assertEqual(f(prev, {"boot_count": 19}, AGORA + 10), "")
        self.assertEqual(f({}, {"boot_id": "BOOT-A"}, AGORA), "")
        self.assertEqual(f({"retired_boot_id": "BOOT-A"}, {"boot_id": "BOOT-A"}, AGORA), "")
        self.assertEqual(f(prev, {"boot_id": "BOOT-A"}, AGORA + 21601), "")


# ---------------------------------------------------------------------------------------------
# Variaveis novas e versao
# ---------------------------------------------------------------------------------------------
class VariaveisNovas(unittest.TestCase):
    def test_padroes(self):
        mod, linhas = T._carrega_com_ambiente()
        self.assertEqual((mod.OTA_RESULT_WINDOW_SEC, mod.RETIRED_BOOT_TTL_SEC), (7200, 21600))
        self.assertEqual(linhas, [])

    def test_valor_invalido_ou_fora_da_faixa_volta_ao_padrao_e_avisa_so_o_nome(self):
        mod, linhas = T._carrega_com_ambiente(OTA_RESULT_WINDOW_SEC="duas horas", RETIRED_BOOT_TTL_SEC="5")
        self.assertEqual((mod.OTA_RESULT_WINDOW_SEC, mod.RETIRED_BOOT_TTL_SEC), (7200, 21600))
        avisos = sorted((ln["name"], ln["problem"]) for ln in linhas if ln["event_name"] == "config_env_invalid")
        self.assertEqual(avisos, [("OTA_RESULT_WINDOW_SEC", "not_an_integer"),
                                  ("RETIRED_BOOT_TTL_SEC", "out_of_range")])
        self.assertNotIn("duas horas", json.dumps(linhas))

    def test_valor_bom_e_usado(self):
        mod, _ = T._carrega_com_ambiente(OTA_RESULT_WINDOW_SEC="900", RETIRED_BOOT_TTL_SEC="86400")
        self.assertEqual((mod.OTA_RESULT_WINDOW_SEC, mod.RETIRED_BOOT_TTL_SEC), (900, 86400))

    def test_versao(self):
        with open(T.H.spec.origin, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("VERSAO: v5.31.0", src)  # sobe a cada release
        self.assertIn("CHANGELOG v5.31.0", src)
        self.assertEqual(PR._handle_warmup()["version"], "5.31.0")


if __name__ == "__main__":
    unittest.main(verbosity=1)
