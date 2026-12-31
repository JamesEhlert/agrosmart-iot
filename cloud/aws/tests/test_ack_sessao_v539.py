"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da AckToFirestore v5.39.0.

ACK-DOTKEY-01: o horário de cada etapa vai para o mapa `status_ts`, não para um campo com ponto no nome.

ACK-START-SESSION-01 (WEB-LATE-ON-PEND-01 de 16/12): o `started` de um LIGAR que chega de OUTRA sessão MQTT
do MESMO boot (a estação reconectou entre o comando e a confirmação) passa a marcar a válvula como aberta.
Antes o comando ficava `started` e o estado ficava em "reserva pendente" até o fim da rega.

Reaproveita o Firestore falso de test_agua_ack_v536.py.
Rodar (da raiz do repositorio): python -B backend/tests/test_ack_sessao_v539.py
"""
import datetime
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_agua_ack_v536 as base  # noqa: E402  (carrega a Lambda com os stubs)

AK = base.AK
DEV = base.DEV
BOOT = base.BOOT
OUTRO_BOOT = "0011223344556677"
SESSAO_GRAVADA = 4


def _started(cmd, ts, sess, boot=BOOT, duration=300):
    a = {"mqtt_topic": f"agrosmart/v5/{DEV}/ack", "topic_device_id": DEV, "device_id": DEV,
         "command_id": cmd, "status": "started", "action": "on", "duration": duration,
         "sys": {"fw": "5.35.3", "part": "app0", "boot_id": boot, "session_seq": sess}}
    if ts is not None:
        a["ts"] = ts
    return a


class PonteTests(unittest.TestCase):
    """A regra pura: quando um `started` de outra sessão ainda vale."""

    AGORA = 1_800_000_000

    def ponte(self, **kw):
        base_kw = dict(ack_boot=BOOT, dev_boot=BOOT, ack_sess=3, ts_unix=self.AGORA - 19,
                       duration_seconds=300, now_epoch=self.AGORA)
        base_kw.update(kw)
        return AK._started_ack_bridge(**base_kw)

    def test_mesmo_boot_rega_em_curso(self):
        self.assertEqual(self.ponte(), (self.AGORA - 19 + 300, "ok"))

    def test_outro_boot_nunca(self):
        self.assertEqual(self.ponte(ack_boot=OUTRO_BOOT), (None, "other_boot"))
        self.assertEqual(self.ponte(ack_boot=""), (None, "other_boot"))
        self.assertEqual(self.ponte(ack_boot=None, dev_boot=None), (None, "other_boot"))
        self.assertEqual(self.ponte(dev_boot=""), (None, "other_boot"))

    def test_sem_sessao(self):
        for ruim in (0, -1, None, "3", True):
            self.assertEqual(self.ponte(ack_sess=ruim), (None, "no_session"), ruim)

    def test_sem_horario_da_estacao(self):
        for ruim in (None, 0, -5, "1800000000", 1.5, True):
            self.assertEqual(self.ponte(ts_unix=ruim), (None, "no_device_ts"), ruim)

    def test_sem_duracao(self):
        for ruim in (None, 0, -1, "300", True):
            self.assertEqual(self.ponte(duration_seconds=ruim), (None, "no_duration"), ruim)

    def test_relogio_da_estacao_adiantado(self):
        self.assertEqual(self.ponte(ts_unix=self.AGORA + 120)[1], "ok")
        self.assertEqual(self.ponte(ts_unix=self.AGORA + 121), (None, "device_ts_in_future"))

    def test_rega_que_ja_deveria_ter_acabado(self):
        self.assertEqual(self.ponte(ts_unix=self.AGORA - 300), (None, "already_over"))
        self.assertEqual(self.ponte(ts_unix=self.AGORA - 299)[1], "ok")
        self.assertEqual(self.ponte(ts_unix=self.AGORA - 86_400), (None, "already_over"))

    def test_duracao_absurda_fica_no_teto_fisico(self):
        fim, motivo = self.ponte(duration_seconds=10_000_000)
        self.assertEqual((fim, motivo), (self.AGORA - 19 + 960, "ok"))


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.db = base._Db()
        self.logs = []
        self._orig = (AK._get_firestore, AK._receipt, AK._log)
        AK._get_firestore = lambda: self.db
        AK._receipt = lambda *a, **k: None
        log_orig = AK._log

        def _log(level, event_name, **fields):
            self.logs.append((level, event_name, fields))
            return log_orig(level, event_name, **fields)
        AK._log = _log
        self.agora = int(time.time())

    def tearDown(self):
        AK._get_firestore, AK._receipt, AK._log = self._orig

    def estacao(self, cmd="cmd-1", pendente=True, dono="cmd-1", boot=BOOT):
        estado = {"valve_open": False, "valve_pending": pendente, "current_command_id": dono,
                  "reserved_epoch": self.agora - 25, "reservation_expires_epoch": self.agora + 35,
                  "valve_origin": "manual"}
        self.db.docs[f"devices/{DEV}"] = {
            "owner_uid": "owner-uid-1",
            "settings": {"timezone_offset": -3},
            "connection": {"boot_id": boot, "session_seq": SESSAO_GRAVADA, "state": "online"},
            "state": estado,
        }
        self.db.docs[f"devices/{DEV}/commands/{cmd}"] = {
            "requested_action": "on", "requested_duration": 300, "origin": "manual", "status": "pending",
            "created_epoch": self.agora - 25, "valve_reservation_schema": 1,
            "requested_by": {"user_id": "u", "kind": "owner"},
        }

    def estado(self):
        return self.db.docs[f"devices/{DEV}"]["state"]

    def cmd(self, cmd="cmd-1"):
        return self.db.docs[f"devices/{DEV}/commands/{cmd}"]

    def eventos(self, nome):
        return [f for _, n, f in self.logs if n == nome]

    def assert_aberta(self, ts):
        e = self.estado()
        self.assertIs(e["valve_open"], True)
        self.assertIs(e["valve_pending"], False)
        self.assertEqual(e["current_command_id"], "cmd-1")
        self.assertEqual(e["confirmation_source"], "controller_started_ack")
        self.assertEqual(e["reservation_expires_epoch"], 0)
        self.assertEqual(e["valve_ends_at"],
                         datetime.datetime.fromtimestamp(ts + 300, datetime.timezone.utc))

    def assert_pendente(self):
        e = self.estado()
        self.assertIs(e["valve_open"], False)
        self.assertIs(e["valve_pending"], True)
        self.assertEqual(e["current_command_id"], "cmd-1")

    # ---------------- o caso de 16/12 ----------------
    def test_started_guardado_na_fila_e_reenviado_na_sessao_seguinte(self):
        """(a) A estação abriu na sessão 3, o MQTT caiu, a presença gravou a sessão 4 e o `started` chega 19 s depois."""
        self.estacao()
        ts = self.agora - 19
        r = AK.lambda_handler(_started("cmd-1", ts, sess=3), base._Ctx())
        self.assertTrue(r.get("ok"), r)
        self.assert_aberta(ts)
        self.assertEqual(self.cmd()["last_status"], "started")
        ponte = self.eventos("started_ack_session_bridged")
        self.assertEqual(len(ponte), 1)
        self.assertEqual((ponte[0]["ack_session_seq"], ponte[0]["device_session_seq"]), (3, SESSAO_GRAVADA))
        self.assertGreaterEqual(ponte[0]["late_s"], 19)
        self.assertEqual([lv for lv, n, _ in self.logs if n == "started_ack_session_bridged"], ["INFO"])

    def test_started_de_sessao_mais_nova_que_a_presenca_gravada(self):
        """(b) O comando chegou logo depois da reconexão e o `started` saiu antes de a presença nova ser gravada."""
        self.estacao()
        ts = self.agora - 2
        AK.lambda_handler(_started("cmd-1", ts, sess=5), base._Ctx())
        self.assert_aberta(ts)

    def test_visao_do_convidado_recebe_o_mesmo_estado(self):
        self.estacao()
        visao = f"devices/{DEV}/demo_view/current"
        self.db.docs[visao] = {"state": {"valve_open": False, "valve_pending": True}}
        ts = self.agora - 19
        AK.lambda_handler(_started("cmd-1", ts, sess=3), base._Ctx())
        self.assertIs(self.db.docs[visao]["state"]["valve_open"], True)
        self.assertIs(self.db.docs[visao]["state"]["valve_pending"], False)

    # ---------------- o que continua sem valer ----------------
    def test_started_de_outro_boot_nao_abre(self):
        self.estacao()
        AK.lambda_handler(_started("cmd-1", self.agora - 19, sess=3, boot=OUTRO_BOOT), base._Ctx())
        self.assert_pendente()
        self.assertEqual(self.cmd()["last_status"], "started", "o comando continua registrando a confirmação")
        ign = self.eventos("started_ack_other_session_ignored")
        self.assertEqual([e["reason"] for e in ign], ["other_boot"])
        self.assertEqual(self.eventos("started_ack_session_bridged"), [])

    def test_started_sem_horario_da_estacao_nao_abre(self):
        self.estacao()
        AK.lambda_handler(_started("cmd-1", None, sess=3), base._Ctx())
        self.assert_pendente()
        self.assertEqual([e["reason"] for e in self.eventos("started_ack_other_session_ignored")], ["no_device_ts"])

    def test_started_de_rega_que_ja_deveria_ter_acabado_nao_abre(self):
        self.estacao()
        AK.lambda_handler(_started("cmd-1", self.agora - 400, sess=3), base._Ctx())
        self.assert_pendente()
        self.assertEqual([e["reason"] for e in self.eventos("started_ack_other_session_ignored")], ["already_over"])

    def test_started_com_relogio_no_futuro_nao_abre(self):
        self.estacao()
        AK.lambda_handler(_started("cmd-1", self.agora + 3600, sess=3), base._Ctx())
        self.assert_pendente()
        self.assertEqual([e["reason"] for e in self.eventos("started_ack_other_session_ignored")],
                         ["device_ts_in_future"])

    def test_started_de_comando_que_nao_e_o_dono_da_reserva_nao_mexe(self):
        self.estacao(dono="cmd-outro")
        self.db.docs[f"devices/{DEV}/commands/cmd-outro"] = dict(self.cmd())
        AK.lambda_handler(_started("cmd-1", self.agora - 19, sess=3), base._Ctx())
        e = self.estado()
        self.assertEqual((e["valve_open"], e["valve_pending"], e["current_command_id"]), (False, True, "cmd-outro"))
        self.assertEqual(self.eventos("started_ack_session_bridged"), [])
        self.assertEqual(self.eventos("started_ack_other_session_ignored"), [])

    def test_started_depois_do_done_nao_reabre(self):
        """O `done` é durável e pode chegar antes do `started` atrasado: a tela não volta a 'aberta'."""
        self.estacao()
        ts = self.agora - 19
        AK.lambda_handler(base._terminal("cmd-1", ts=ts + 10, status="done", reason="manual_stop"), base._Ctx())
        self.assertIs(self.estado()["valve_open"], False)
        self.assertIsNone(self.estado()["current_command_id"])
        AK.lambda_handler(_started("cmd-1", ts, sess=3), base._Ctx())
        self.assertIs(self.estado()["valve_open"], False)
        self.assertIs(self.estado()["valve_pending"], False)
        self.assertEqual(self.eventos("started_ack_session_bridged"), [])

    # ---------------- o que já funcionava ----------------
    def test_mesma_sessao_continua_valendo_sem_ponte(self):
        self.estacao()
        antes = datetime.datetime.now(datetime.timezone.utc)
        AK.lambda_handler(_started("cmd-1", self.agora - 1, sess=SESSAO_GRAVADA), base._Ctx())
        e = self.estado()
        self.assertIs(e["valve_open"], True)
        self.assertIs(e["valve_pending"], False)
        self.assertGreaterEqual(e["valve_ends_at"], antes + datetime.timedelta(seconds=299))
        self.assertEqual(self.eventos("started_ack_session_bridged"), [])
        self.assertEqual(self.eventos("started_ack_other_session_ignored"), [])

    def test_done_depois_da_ponte_fecha_o_estado(self):
        self.estacao()
        ts = self.agora - 19
        AK.lambda_handler(_started("cmd-1", ts, sess=3), base._Ctx())
        self.assert_aberta(ts)
        AK.lambda_handler(base._terminal("cmd-1", ts=ts + 300, status="done", reason="duration_elapsed"),
                          base._Ctx())
        e = self.estado()
        self.assertEqual((e["valve_open"], e["valve_pending"], e["current_command_id"]), (False, False, None))

    def test_comando_sem_reserva_de_outra_sessao_do_mesmo_boot(self):
        """Comando antigo (sem `valve_reservation_schema`) com o estado livre: a mesma ponte vale."""
        self.estacao(pendente=False, dono=None)
        del self.db.docs[f"devices/{DEV}/commands/cmd-1"]["valve_reservation_schema"]
        ts = self.agora - 5
        AK.lambda_handler(_started("cmd-1", ts, sess=3), base._Ctx())
        self.assert_aberta(ts)

    # ---------------- ACK-DOTKEY-01 ----------------
    def test_horario_de_cada_etapa_vai_para_o_mapa(self):
        self.estacao()
        ts = self.agora - 1
        AK.lambda_handler(_started("cmd-1", ts, sess=SESSAO_GRAVADA), base._Ctx())
        AK.lambda_handler(base._terminal("cmd-1", ts=ts + 300, status="done", reason="duration_elapsed"),
                          base._Ctx())
        cmd = self.cmd()
        self.assertEqual(sorted(cmd["status_ts"]), ["done", "started"])
        self.assertEqual([k for k in cmd if "." in k], [], "nenhum campo com ponto no nome")

    def test_campo_antigo_com_ponto_evita_gravar_de_novo(self):
        """Comando que já tem o campo antigo `status_ts.started`: a repetição do `started` não cria o mapa."""
        self.estacao()
        self.cmd()["status_ts.started"] = "antigo"
        AK.lambda_handler(_started("cmd-1", self.agora - 1, sess=SESSAO_GRAVADA), base._Ctx())
        self.assertNotIn("status_ts", self.cmd())
        self.assertEqual(self.cmd()["status_ts.started"], "antigo")

    def test_mapa_existente_nao_e_regravado(self):
        self.estacao()
        self.cmd()["status_ts"] = {"started": "primeiro"}
        AK.lambda_handler(_started("cmd-1", self.agora - 1, sess=SESSAO_GRAVADA), base._Ctx())
        self.assertEqual(self.cmd()["status_ts"], {"started": "primeiro"})

    def test_versao(self):
        with open(AK.__file__, encoding="utf-8") as fonte:
            texto = fonte.read()
        self.assertIn("VERSAO: v5.39.0", texto)
        self.assertIn('"fw_backend": "v5.39.0"', texto)


if __name__ == "__main__":
    unittest.main()
