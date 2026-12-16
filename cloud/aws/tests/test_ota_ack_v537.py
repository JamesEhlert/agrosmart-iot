"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da AckToFirestore v5.37.0:
- ACK-OTA-SESSION-01: o `done ota_rebooting` (ou o `failed`) de um OTA vem do boot do reinício limpo,
  que a presença ainda não gravou; o `ota_status` agora avança quando o `command_id` é o do OTA ativo
  (TB-42 de 13/12: o site ficou na etapa 2 até a verificação). Nada muda para outro comando, OTA já
  terminado, ACK `started` de outro boot ou ACK sem `boot_id`.
- ACK-PROB-01: texto da volta automática por 3 travamentos (`probation_crash`).
- ACK-OTA-DIAG-01: causa real do OTA interrompido (erro da fw 5.33.2+).
Reaproveita o Firestore falso de test_agua_ack_v536.py.
Rodar (da raiz do repositorio): python -B backend/tests/test_ota_ack_v537.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_agua_ack_v536 as base  # noqa: E402  (carrega a Lambda com os stubs)

AK = base.AK
DEV = base.DEV
BOOT_A = base.BOOT                 # boot conhecido pela presença (antes do OTA)
BOOT_B = "19191D1EEB8FAB3D"        # boot do reinício limpo (baixa sem MQTT)
CMD = "ota-1797195903181-185084"
T0 = base.T0


def _ota_ack(status, boot, reason=None, error=None, evt="a" * 32, sess=1, ts=T0 + 450):
    a = {"mqtt_topic": f"agrosmart/v5/{DEV}/ack", "topic_device_id": DEV, "device_id": DEV,
         "ack_protocol": 1, "event_id": evt, "command_id": CMD, "status": status, "action": "ota",
         "duration": 0, "ts": ts, "evidence": "controller_report",
         "sys": {"fw": "5.33.0", "part": "app1", "boot_id": boot, "session_seq": sess}}
    if boot is None:
        a["sys"].pop("boot_id")
    if reason:
        a["reason"] = reason
    if error:
        a["error"] = error
    return a


class BridgeRuleTests(unittest.TestCase):
    ATIVO = {"last_command_id": CMD, "in_progress": True, "awaiting_reboot": False, "status": "started"}

    def test_regra(self):
        f = AK._ota_ack_bridges_session
        self.assertTrue(f(self.ATIVO, CMD, "done", BOOT_B))
        self.assertTrue(f(self.ATIVO, CMD, "failed", BOOT_B))
        self.assertFalse(f(self.ATIVO, CMD, "started", BOOT_B))
        self.assertFalse(f(self.ATIVO, CMD, "received", BOOT_B))
        self.assertFalse(f(self.ATIVO, "ota-outro", "done", BOOT_B))
        self.assertFalse(f(self.ATIVO, CMD, "done", ""))
        self.assertFalse(f(self.ATIVO, CMD, "done", None))
        self.assertFalse(f(dict(self.ATIVO, in_progress=False, awaiting_reboot=True), CMD, "done", BOOT_B))
        self.assertFalse(f(dict(self.ATIVO, in_progress="true"), CMD, "done", BOOT_B))
        self.assertFalse(f({}, CMD, "done", BOOT_B))
        self.assertFalse(f(None, CMD, "done", BOOT_B))
        self.assertFalse(f(dict(self.ATIVO, last_command_id=""), "", "done", BOOT_B))


class MessageTests(unittest.TestCase):
    def msg(self, result, reason, error=None):
        return AK._build_history_message_simple(result, "ota", 0, reason, error, "5.33.2")

    def test_probation_crash(self):
        m = self.msg("failure", "ota_rollback", "probation_crash")
        self.assertIn("travou 3 vezes nas 24 h de experiência", m)

    def test_interrompido_pela_causa_real(self):
        casos = {
            "interrupted_by_power_loss": "queda de energia",
            "interrupted_by_crash": "travamento da estação",
            "interrupted_by_software_reset": "reinício feito pela própria estação",
            "interrupted_by_external_reset": "reset externo",
            "interrupted_unknown_reset": "causa desconhecida",
        }
        for err, txt in casos.items():
            with self.subTest(err=err):
                m = self.msg("failure", "ota_power_loss", err)
                self.assertIn(txt, m)
                self.assertIn("partição anterior preservada", m)

    def test_firmware_antigo_mantem_o_texto(self):
        self.assertEqual(self.msg("failure", "ota_power_loss"),
                         "Atualização OTA interrompida por queda de energia (partição anterior preservada)")
        self.assertEqual(self.msg("failure", "ota_power_loss", "algo_novo"),
                         "Atualização OTA interrompida por queda de energia (partição anterior preservada)")


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.db = base._Db()
        self.receipts = []
        self._orig = (AK._get_firestore, AK._receipt)
        AK._get_firestore = lambda: self.db
        AK._receipt = lambda *a, **k: self.receipts.append(a)
        self.db.docs[f"devices/{DEV}"] = {
            "settings": {"timezone_offset": -3},
            "connection": {"boot_id": BOOT_A, "session_seq": 3},
            "ota_status": {"last_command_id": CMD, "in_progress": True, "awaiting_reboot": False,
                           "status": "started", "target_version": "5.33.2", "origin_boot_id": BOOT_A},
        }
        self.db.docs[f"devices/{DEV}/commands/{CMD}"] = {
            "requested_action": "ota", "requested_duration": 0, "origin": "manual", "status": "started",
            "created_epoch": T0 - 5, "requested_by": {"user_id": "u", "kind": "owner"},
        }

    def tearDown(self):
        AK._get_firestore, AK._receipt = self._orig

    def ota(self):
        return self.db.docs[f"devices/{DEV}"]["ota_status"]

    def run_ack(self, a):
        r = AK.lambda_handler(a, base._Ctx())
        self.assertTrue(r.get("ok"), r)
        return r

    def test_tb42_done_do_boot_limpo_avanca_o_card(self):
        self.run_ack(_ota_ack("done", BOOT_B, reason="ota_rebooting"))
        o = self.ota()
        self.assertEqual((o["status"], o["in_progress"], o["awaiting_reboot"]), ("rebooting", False, True))
        self.assertEqual(o["origin_boot_id"], BOOT_B)
        self.assertEqual(o["reason"], "ota_rebooting")
        self.assertEqual(self.db.docs[f"devices/{DEV}/commands/{CMD}"]["status"], "done")

    def test_reenvio_depois_do_reboot_nao_mexe(self):
        self.run_ack(_ota_ack("done", BOOT_B, reason="ota_rebooting"))
        antes = dict(self.ota())
        self.run_ack(_ota_ack("done", BOOT_B, reason="ota_rebooting"))  # recibo duplicado (como no log)
        self.assertEqual(self.ota(), antes)

    def test_falha_do_boot_novo_libera_o_ota_com_a_causa(self):
        self.run_ack(_ota_ack("failed", BOOT_B, reason="ota_power_loss", error="interrupted_by_crash"))
        o = self.ota()
        self.assertEqual((o["status"], o["in_progress"], o["awaiting_reboot"]), ("failed", False, False))
        self.assertEqual(o["error"], "interrupted_by_crash")
        hist = [d for p, d in self.db.docs.items() if p.startswith(f"devices/{DEV}/history/")]
        self.assertTrue(any("travamento da estação" in str(h.get("message")) for h in hist), hist)

    def test_outro_comando_de_outro_boot_nao_mexe(self):
        self.db.docs[f"devices/{DEV}"]["ota_status"]["last_command_id"] = "ota-outro"
        antes = dict(self.ota())
        self.run_ack(_ota_ack("done", BOOT_B, reason="ota_rebooting"))
        self.assertEqual(self.ota(), antes)

    def test_ota_ja_terminado_nao_mexe(self):
        self.db.docs[f"devices/{DEV}"]["ota_status"].update(in_progress=False, status="failed")
        antes = dict(self.ota())
        self.run_ack(_ota_ack("done", BOOT_B, reason="ota_rebooting"))
        self.assertEqual(self.ota(), antes)

    def test_sem_boot_id_nao_mexe(self):
        antes = dict(self.ota())
        self.run_ack(_ota_ack("done", None, reason="ota_rebooting"))
        self.assertEqual(self.ota(), antes)

    def test_mesma_sessao_continua_igual(self):
        self.run_ack(_ota_ack("done", BOOT_A, reason="ota_rebooting", sess=3))
        o = self.ota()
        self.assertEqual((o["status"], o["awaiting_reboot"]), ("rebooting", True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
