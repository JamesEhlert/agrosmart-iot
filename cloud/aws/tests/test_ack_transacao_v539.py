"""
AgroSmart V5 - testes de caracterização (unittest, sem rede e sem AWS/Google) da transação da
AckToFirestore v5.39.0.

Por que existe (TA-93, 28/12): a transação `_tx_unified` tem 932 linhas e é a próxima candidata a refatoração.
Em 28/12 os testes passavam por 75 % das linhas dela, e os trechos sem nenhum teste eram justamente os que
decidem se a válvula aparece aberta ou fechada e se um comando estranho vira alerta:

  * comando que o servidor não registrou (alerta de segurança e limite por hora);
  * DESLIGAR que libera a reserva de um LIGAR que nunca chegou a abrir a válvula;
  * DESLIGAR que fecha (ou não fecha) a trava da válvula;
  * confirmação de início e de fim de uma agenda;
  * configuração confirmada pela estação (`reported_config`).

Estes testes NÃO mudam o comportamento: fixam o que a v5.39.0 faz hoje, para que a refatoração possa provar
que não mudou nada. Quando o comportamento de hoje é discutível, o teste diz isso no nome ou no comentário.

Reaproveita o Firestore falso de test_agua_ack_v536.py. Os textos do Histórico ficam em test_ack_textos_v539.py.
Rodar (da raiz do repositorio): python -B backend/tests/test_ack_transacao_v539.py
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
SESSAO = 4
EVT = "0123456789abcdef0123456789abcdef"
UTC = datetime.timezone.utc
RESERVADO_EM = datetime.datetime(2026, 12, 28, 4, 0, 0, tzinfo=UTC)
PREFIXO = AK._UNREGISTERED_ALERT_PREFIX


def _ack(cmd, status, action, sess=SESSAO, boot=BOOT, ts=None, duravel=False, evt=EVT, sys_extra=None, **extra):
    a = {"mqtt_topic": f"agrosmart/v5/{DEV}/ack", "topic_device_id": DEV, "device_id": DEV,
         "command_id": cmd, "status": status, "action": action,
         "sys": {"fw": "5.35.3", "part": "app0", "boot_id": boot, "session_seq": sess}}
    if sys_extra:
        a["sys"].update(sys_extra)
    if ts is not None:
        a["ts"] = ts
    if duravel:
        a.update({"ack_protocol": 1, "event_id": evt, "evidence": "controller_report"})
    a.update(extra)
    return a


class _Caso(unittest.TestCase):
    """Estação cadastrada, online na sessão 4 do boot BOOT, válvula fechada e sem reserva."""

    def setUp(self):
        self.logs = []
        self.recibos = []
        self._orig = (AK._get_firestore, AK._receipt, AK._log)
        AK._get_firestore = lambda: self.db
        AK._receipt = lambda dev, cmd, evt, res: self.recibos.append((cmd, evt, res))
        log_orig = AK._log

        def _log(level, event_name, **fields):
            self.logs.append((level, event_name, fields))
            return log_orig(level, event_name, **fields)
        AK._log = _log
        self.reiniciar()

    def reiniciar(self):
        """Começa um caso novo dentro do mesmo teste (usado nos subTest), sem remendar a Lambda de novo."""
        self.db = base._Db()
        self.logs.clear()
        self.recibos.clear()
        self.agora = int(time.time())
        self.estacao()

    def tearDown(self):
        AK._get_firestore, AK._receipt, AK._log = self._orig

    # ---------------------------------------------------------------- montagem
    def estacao(self, estado=None, conexao=None, **extra):
        doc = {
            "owner_uid": "owner-uid-1",
            "settings": {"timezone_offset": -3},
            "connection": {"boot_id": BOOT, "session_seq": SESSAO, "state": "online"},
            "state": {"valve_open": False, "valve_pending": False, "current_command_id": None,
                      "reserved_epoch": 0, "reservation_expires_epoch": 0},
        }
        if estado is not None:
            doc["state"] = estado
        if conexao is not None:
            doc["connection"] = conexao
        doc.update(extra)
        self.db.docs[f"devices/{DEV}"] = doc

    def comando(self, cmd, **campos):
        self.db.docs[f"devices/{DEV}/commands/{cmd}"] = dict(campos)

    # ---------------------------------------------------------------- leitura
    def dev(self):
        return self.db.docs[f"devices/{DEV}"]

    def estado(self):
        return self.dev()["state"]

    def cmd(self, cmd):
        return self.db.docs.get(f"devices/{DEV}/commands/{cmd}")

    def hist(self, cmd):
        return self.db.docs.get(f"devices/{DEV}/history/cmd-{cmd}")

    def evento(self, evt=EVT):
        return self.db.docs.get(f"devices/{DEV}/ack_events/{evt}")

    def eventos(self, nome):
        return [f for _, n, f in self.logs if n == nome]

    def nivel(self, nome):
        return [lv for lv, n, _ in self.logs if n == nome]

    def enviar(self, ack):
        return AK.lambda_handler(ack, base._Ctx())

    def assert_fechada_pelo_ack(self, reconciliado=None):
        e = self.estado()
        self.assertIs(e["valve_open"], False)
        self.assertIs(e["valve_pending"], False)
        self.assertIsNone(e["current_command_id"])
        self.assertEqual(e["reserved_epoch"], 0)
        self.assertEqual(e["reservation_expires_epoch"], 0)
        self.assertEqual(e["confirmation_source"], "controller_terminal_ack")
        self.assertEqual(e["execution_evidence"], "controller_report")
        if reconciliado:
            self.assertEqual(e["reconciled_command_id"], reconciliado)
        else:
            self.assertIsNone(e.get("reconciled_command_id"))


# =====================================================================================================
# 1. Comando que o servidor não registrou
# =====================================================================================================
class ComandoNaoRegistrado(_Caso):
    """A estação confirma um comando que não existe em `commands/`: vira alerta de segurança no Histórico."""

    def test_started_vira_alerta_e_o_estado_acompanha_a_valvula(self):
        r = self.enviar(_ack("intruso-1", "started", "on", ts=self.agora, duration=60))
        self.assertIs(r["ok"], True)
        c = self.cmd("intruso-1")
        self.assertIs(c["unregistered"], True)
        self.assertIs(c["registered_by_server"], False)
        self.assertEqual(c["origin"], "unregistered")
        self.assertEqual((c["status"], c["requested_action"], c["requested_duration"]), ("started", "on", 60))
        h = self.hist("intruso-1")
        self.assertEqual(h["type"], "security_alert")
        self.assertEqual(h["source"], "unregistered")
        self.assertEqual(h["event_code"], "CMD_UNREGISTERED")
        self.assertEqual(h["ui_hint"], {"kind": "security", "severity": "warning"})
        self.assertEqual(h["message"], PREFIXO + "execução iniciada pela estação")
        self.assertIs(h["details"]["unregistered"], True)
        cont = self.dev()["security"]["unregistered_ack"]
        self.assertEqual((cont["count"], cont["last_command_id"]), (1, "intruso-1"))
        self.assertLessEqual(abs(cont["window_start_epoch"] - self.agora), 2)
        # A estação abriu a válvula de verdade: o estado mostra, com a origem "unregistered".
        e = self.estado()
        self.assertIs(e["valve_open"], True)
        self.assertEqual((e["valve_origin"], e["current_command_id"]), ("unregistered", "intruso-1"))
        aviso = self.eventos("ack_unregistered_command")
        self.assertEqual(len(aviso), 1)
        self.assertEqual((aviso[0]["count"], aviso[0]["limited"]), (1, False))
        self.assertEqual(self.nivel("ack_unregistered_command"), ["WARN"])
        self.assertEqual(self.eventos("ack_unregistered_rate_limited"), [])

    def test_fim_do_mesmo_comando_fecha_e_conta_dois(self):
        self.enviar(_ack("intruso-1", "started", "on", ts=self.agora, duration=60))
        r = self.enviar(_ack("intruso-1", "done", "off", ts=self.agora + 60, reason="duration_elapsed",
                             duration=0))
        self.assertIs(r["ok"], True)
        self.assertEqual(self.dev()["security"]["unregistered_ack"]["count"], 2)
        h = self.hist("intruso-1")
        self.assertTrue(h["message"].startswith(PREFIXO))
        self.assertNotEqual(h["message"], PREFIXO + "execução iniciada pela estação")
        self.assertEqual((h["status"], h["event_code"]), ("done", "CMD_UNREGISTERED"))
        self.assert_fechada_pelo_ack()

    def test_started_de_outro_boot_alerta_mas_nao_abre(self):
        self.enviar(_ack("intruso-2", "started", "on", boot=OUTRO_BOOT, sess=1, ts=self.agora, duration=60))
        self.assertEqual(self.hist("intruso-2")["event_code"], "CMD_UNREGISTERED")
        self.assertIs(self.estado()["valve_open"], False)
        self.assertIsNone(self.estado()["current_command_id"])

    def test_no_limite_para_de_gravar_e_avisa_uma_vez(self):
        limite = AK.UNREGISTERED_ACK_MAX_PER_WINDOW
        self.estacao(security={"unregistered_ack": {"window_start_epoch": self.agora - 10, "count": limite}})
        r = self.enviar(_ack("intruso-3", "received", "on", ts=self.agora))
        self.assertIs(r["ok"], True)
        self.assertIsNone(self.cmd("intruso-3"))
        self.assertIsNone(self.hist("intruso-3"))
        cont = self.dev()["security"]["unregistered_ack"]
        self.assertEqual((cont["count"], cont["window_start_epoch"]), (limite + 1, self.agora - 10))
        self.assertEqual(self.eventos("ack_unregistered_command")[0]["limited"], True)
        estouro = self.eventos("ack_unregistered_rate_limited")
        self.assertEqual(len(estouro), 1)
        self.assertEqual((estouro[0]["count"], estouro[0]["limit"]), (limite + 1, limite))
        self.assertEqual(self.nivel("ack_unregistered_rate_limited"), ["ERROR"])
        # O seguinte continua sem gravar, mas o aviso de estouro não se repete.
        self.logs.clear()
        self.enviar(_ack("intruso-4", "received", "on", ts=self.agora))
        self.assertIsNone(self.cmd("intruso-4"))
        self.assertEqual(self.dev()["security"]["unregistered_ack"]["count"], limite + 2)
        self.assertEqual(self.eventos("ack_unregistered_rate_limited"), [])
        self.assertEqual(self.eventos("ack_unregistered_command")[0]["limited"], True)

    def test_o_ultimo_dentro_do_limite_ainda_e_gravado(self):
        limite = AK.UNREGISTERED_ACK_MAX_PER_WINDOW
        self.estacao(security={"unregistered_ack": {"window_start_epoch": self.agora - 10, "count": limite - 1}})
        self.enviar(_ack("intruso-3", "received", "on", ts=self.agora))
        self.assertIsNotNone(self.cmd("intruso-3"))
        self.assertIsNotNone(self.hist("intruso-3"))
        self.assertEqual(self.dev()["security"]["unregistered_ack"]["count"], limite)
        self.assertEqual(self.eventos("ack_unregistered_command")[0]["limited"], False)
        self.assertEqual(self.eventos("ack_unregistered_rate_limited"), [])

    def test_evento_duravel_acima_do_limite_nao_e_guardado_mas_recebe_recibo(self):
        """Comportamento de hoje: acima do limite nada é guardado, e a estação recebe o recibo mesmo assim
        (sem o recibo ela reenviaria para sempre)."""
        limite = AK.UNREGISTERED_ACK_MAX_PER_WINDOW
        self.estacao(security={"unregistered_ack": {"window_start_epoch": self.agora - 10, "count": limite}})
        r = self.enviar(_ack("intruso-5", "done", "off", ts=self.agora, duravel=True, reason="manual_off",
                             duration=0))
        self.assertIs(r["ok"], True)
        self.assertIsNone(self.evento())
        self.assertIsNone(self.cmd("intruso-5"))
        self.assertEqual(self.recibos, [("intruso-5", EVT, "committed")])

    def test_janela_vencida_recomeca_a_contagem(self):
        janela = AK.UNREGISTERED_ACK_WINDOW_S
        self.estacao(security={"unregistered_ack": {"window_start_epoch": self.agora - janela - 5, "count": 500}})
        self.enviar(_ack("intruso-6", "received", "on", ts=self.agora))
        cont = self.dev()["security"]["unregistered_ack"]
        self.assertEqual(cont["count"], 1)
        self.assertLessEqual(abs(cont["window_start_epoch"] - self.agora), 2)
        self.assertIsNotNone(self.cmd("intruso-6"))
        self.assertEqual(self.eventos("ack_unregistered_command")[0]["limited"], False)

    def test_contador_com_tipo_estranho_conta_do_zero(self):
        for ruim in ("texto", ["lista"], {"unregistered_ack": "texto"}, {"unregistered_ack": [1, 2]},
                     {"unregistered_ack": {"window_start_epoch": "abc", "count": "xyz"}},
                     {"unregistered_ack": {"window_start_epoch": self.agora + 999, "count": 7}}):
            with self.subTest(security=ruim):
                self.reiniciar()
                self.estacao(security=ruim)
                r = self.enviar(_ack("intruso-7", "received", "on", ts=self.agora))
                self.assertIs(r["ok"], True)
                self.assertEqual(self.dev()["security"]["unregistered_ack"]["count"], 1)

    def test_comando_ja_marcado_continua_no_caminho_do_alerta(self):
        self.comando("intruso-8", unregistered=True, status="started", requested_action="on",
                     requested_duration=60, origin="unregistered")
        self.enviar(_ack("intruso-8", "failed", "off", ts=self.agora, reason="valve_fault", error="valve_fault",
                         duration=0))
        self.assertEqual(self.hist("intruso-8")["event_code"], "CMD_UNREGISTERED")
        self.assertEqual(self.dev()["security"]["unregistered_ack"]["count"], 1)

    def test_repeticao_do_mesmo_status_nao_conta_de_novo(self):
        self.enviar(_ack("intruso-9", "received", "on", ts=self.agora))
        self.logs.clear()
        self.enviar(_ack("intruso-9", "received", "on", ts=self.agora))
        self.assertEqual(self.dev()["security"]["unregistered_ack"]["count"], 1)
        self.assertEqual(self.eventos("ack_unregistered_command"), [])
        self.assertEqual(len(self.eventos("ack_canonical_preserved")), 1)

    def test_diagnostico_da_estacao_nao_e_alerta(self):
        """`overflow-cmd` é o aviso da própria estação de que a fila de confirmações transbordou."""
        r = self.enviar(_ack("overflow-cmd", "failed", "on", ts=self.agora, reason="ack_queue_overflow",
                             error="ack_queue_overflow"))
        self.assertIs(r["ok"], True)
        self.assertNotIn("security", self.dev())
        self.assertNotIn("unregistered", self.cmd("overflow-cmd"))
        h = self.hist("overflow-cmd")
        self.assertEqual((h["event_code"], h["type"], h["source"]), ("CMD_EXEC_FINISHED", "command_execution", "device"))
        self.assertEqual(self.eventos("ack_unregistered_command"), [])

    def test_botao_da_caixa_nao_e_alerta(self):
        cmd = f"loc-{BOOT}-21-off"
        r = self.enviar(_ack(cmd, "done", "off", ts=self.agora, reason="local_button_stop", duration=0))
        self.assertIs(r["ok"], True)
        self.assertNotIn("unregistered", self.cmd(cmd))
        self.assertNotIn("unregistered_ack", self.dev().get("security", {}))
        self.assertEqual(self.eventos("ack_unregistered_command"), [])


# =====================================================================================================
# 2. DESLIGAR que libera a reserva de um LIGAR que não abriu a válvula
# =====================================================================================================
class DesligarLiberaReservaPendente(_Caso):
    """`already_off` com prova forte libera a reserva; qualquer dúvida deixa a reserva como está."""

    def cena(self, on_status="pending", on_expira=-60, off_criado=-30, alvo="cmd-on", alvo_reservado_em=RESERVADO_EM,
             com_alvo=True, on_existe=True, on_extra=None, conexao=None, com_expira=True):
        self.estacao(
            estado={"valve_open": False, "valve_pending": True, "current_command_id": "cmd-on",
                    "reserved_at": RESERVADO_EM, "reserved_epoch": self.agora - 120,
                    "reservation_expires_epoch": self.agora + on_expira},
            conexao=conexao,
        )
        if on_existe:
            on = {"requested_action": "on", "requested_duration": 300, "status": on_status,
                  "created_epoch": self.agora - 120, "valve_reservation_schema": 1, "origin": "manual"}
            if com_expira:
                on["on_expires_epoch"] = self.agora + on_expira
            on.update(on_extra or {})
            self.comando("cmd-on", **on)
        off = {"requested_action": "off", "status": "pending", "created_epoch": self.agora + off_criado,
               "origin": "manual"}
        if com_alvo:
            off["off_pending_target"] = {"command_id": alvo, "reserved_at": alvo_reservado_em}
        self.comando("cmd-off", **off)

    def desligar(self, ts=-5, **kw):
        base_kw = dict(ts=self.agora + ts if ts is not None else None, duravel=True, reason="already_off",
                       duration=0)
        base_kw.update(kw)
        return self.enviar(_ack("cmd-off", "done", "off", **base_kw))

    def decisao(self):
        aud = self.eventos("pending_off_reconcile_audit")
        self.assertLessEqual(len(aud), 1)
        return aud[0]["decision"] if aud else None

    def test_prova_completa_libera_a_reserva(self):
        self.cena()
        r = self.desligar()
        self.assertIs(r["ok"], True)
        self.assertEqual(self.decisao(), "pending_reservation_released")
        aud = self.eventos("pending_off_reconcile_audit")[0]
        self.assertEqual((aud["on_command_id"], aud["off_command_id"]), ("cmd-on", "cmd-off"))
        self.assertEqual(self.nivel("pending_off_reconcile_audit"), ["INFO"])
        on = self.cmd("cmd-on")
        self.assertEqual(on["reservation_released_by_off_id"], "cmd-off")
        self.assertEqual(on["reservation_released_at"], base.SERVER_TS)
        self.assertEqual(on["status"], "pending")  # o LIGAR não é marcado como executado
        self.assertEqual(self.cmd("cmd-off")["released_pending_command_id"], "cmd-on")
        self.assert_fechada_pelo_ack(reconciliado="cmd-on")
        self.assertEqual(self.recibos, [("cmd-off", EVT, "committed")])
        # DESLIGAR com `already_off` não gera linha própria no Histórico.
        self.assertIsNone(self.hist("cmd-off"))

    def test_o_ligar_ja_recebido_pela_estacao_tambem_e_liberado(self):
        for st in ("publish_failed", "received"):
            with self.subTest(status_do_ligar=st):
                self.reiniciar()
                self.cena(on_status=st)
                self.desligar()
                self.assertEqual(self.decisao(), "pending_reservation_released")

    def test_cada_duvida_deixa_a_reserva_como_esta(self):
        casos = [
            ("desligar criado antes de o ligar vencer", dict(off_criado=-50), {}, "off_before_on_expiry"),
            ("confirmacao de outra sessao", {}, dict(sess=SESSAO - 1), "presence_session_mismatch"),
            ("confirmacao de outro boot", {}, dict(boot=OUTRO_BOOT), "presence_session_mismatch"),
            ("estacao marcada offline", dict(conexao={"boot_id": BOOT, "session_seq": SESSAO,
                                                       "state": "offline"}), {}, "presence_session_mismatch"),
            ("desligar sem o alvo da reserva", dict(com_alvo=False), {}, "missing_off_pending_target"),
            ("alvo e outro comando", dict(alvo="cmd-velho"), {}, "pending_owner_changed"),
            ("alvo de outra geracao da reserva",
             dict(alvo_reservado_em=RESERVADO_EM - datetime.timedelta(minutes=5)), {}, "pending_owner_changed"),
            ("confirmacao velha demais", {}, dict(ts=-200), "ack_timestamp_invalid"),
            ("relogio da estacao adiantado demais", {}, dict(ts=60), "ack_timestamp_invalid"),
            ("confirmacao sem horario", {}, dict(ts=None), "ack_timestamp_invalid"),
            ("ligar ja comecou", dict(on_status="started"), {}, "reconcile_condition_not_met"),
            ("ligar ja liberado por outro desligar",
             dict(on_extra={"reservation_released_by_off_id": "cmd-off-0"}), {}, "reconcile_condition_not_met"),
            ("ligar sem documento", dict(on_existe=False), {}, "reconcile_condition_not_met"),
            ("reserva antiga, sem a validade gravada", dict(com_expira=False), {}, "reconcile_condition_not_met"),
        ]
        for nome, cena_kw, ack_kw, esperado in casos:
            with self.subTest(caso=nome):
                self.reiniciar()
                self.cena(**cena_kw)
                r = self.desligar(**ack_kw)
                self.assertIs(r["ok"], True)
                self.assertEqual(self.decisao(), esperado)
                e = self.estado()
                self.assertIs(e["valve_pending"], True)
                self.assertEqual(e["current_command_id"], "cmd-on")
                self.assertEqual(e["reserved_epoch"], self.agora - 120)
                self.assertNotIn("confirmation_source", e)
                on = self.cmd("cmd-on")
                if on is not None:
                    self.assertNotEqual(on.get("reservation_released_by_off_id"), "cmd-off")
                self.assertNotIn("released_pending_command_id", self.cmd("cmd-off"))
                self.assertEqual(self.cmd("cmd-off")["status"], "done")

    def test_confirmacao_que_a_estacao_nao_guarda_em_disco_nao_libera(self):
        """Sem `event_id` (confirmação não durável) a reconciliação nem é tentada."""
        self.cena()
        self.enviar(_ack("cmd-off", "done", "off", ts=self.agora - 5, reason="already_off", duration=0))
        self.assertIsNone(self.decisao())
        self.assertIs(self.estado()["valve_pending"], True)
        self.assertNotIn("reservation_released_by_off_id", self.cmd("cmd-on"))

    def test_prova_que_nao_veio_do_controlador_nao_libera(self):
        self.cena()
        self.desligar(evidence="inferred_by_cloud")
        self.assertIsNone(self.decisao())
        self.assertIs(self.estado()["valve_pending"], True)

    def test_outro_motivo_nao_libera(self):
        self.cena()
        self.desligar(reason="duration_elapsed")
        self.assertIsNone(self.decisao())
        self.assertIs(self.estado()["valve_pending"], True)

    def test_desligar_falhou_nao_libera(self):
        self.cena()
        self.enviar(_ack("cmd-off", "failed", "off", ts=self.agora - 5, duravel=True, reason="already_off",
                         error="valve_fault", duration=0))
        self.assertIsNone(self.decisao())
        self.assertIs(self.estado()["valve_pending"], True)

    def test_sem_reserva_pendente_nao_ha_o_que_auditar(self):
        self.cena()
        self.dev()["state"].update({"valve_pending": False, "current_command_id": None, "reserved_epoch": 0})
        self.desligar()
        self.assertIsNone(self.decisao())


class DesligarCancelaOLigarPendente(_Caso):
    """A estação diz qual LIGAR ela cancelou (`interrupted_cmd_id`): só vale da sessão atual e online."""

    def cena(self, on_status="pending", on_existe=True, on_extra=None, conexao=None):
        self.estacao(
            estado={"valve_open": False, "valve_pending": True, "current_command_id": "cmd-on",
                    "reserved_at": RESERVADO_EM, "reserved_epoch": self.agora - 20,
                    "reservation_expires_epoch": self.agora + 40},
            conexao=conexao,
        )
        if on_existe:
            on = {"requested_action": "on", "requested_duration": 300, "status": on_status,
                  "created_epoch": self.agora - 20, "valve_reservation_schema": 1, "origin": "manual"}
            on.update(on_extra or {})
            self.comando("cmd-on", **on)
        self.comando("cmd-off", requested_action="off", status="pending", created_epoch=self.agora - 5,
                     origin="manual")

    def desligar(self, reason="manual_off", interrompido="cmd-on", **kw):
        return self.enviar(_ack("cmd-off", "done", "off", ts=self.agora - 2, duravel=True, reason=reason,
                                duration=0, interrupted_cmd_id=interrompido, **kw))

    def decisao(self):
        aud = self.eventos("pending_off_reconcile_audit")
        self.assertLessEqual(len(aud), 1)
        return aud[0]["decision"] if aud else None

    def test_cancelamento_explicito_libera(self):
        for motivo in ("manual_off", "manual_stop", "already_off"):
            with self.subTest(motivo=motivo):
                self.reiniciar()
                self.cena()
                r = self.desligar(reason=motivo)
                self.assertIs(r["ok"], True)
                self.assertEqual(self.decisao(), "explicit_cancel_released")
                self.assertEqual(self.cmd("cmd-on")["reservation_released_by_off_id"], "cmd-off")
                c = self.cmd("cmd-off")
                self.assertEqual((c["released_pending_command_id"], c["interrupted_cmd_id"]), ("cmd-on", "cmd-on"))
                self.assert_fechada_pelo_ack(reconciliado="cmd-on")

    def test_ligar_ja_recebido_tambem_e_cancelado(self):
        self.cena(on_status="received")
        self.desligar()
        self.assertEqual(self.decisao(), "explicit_cancel_released")

    def test_de_outra_sessao_nao_libera(self):
        for nome, cena_kw, ack_kw in (
            ("outra sessao", {}, dict(sess=SESSAO + 1)),
            ("outro boot", {}, dict(boot=OUTRO_BOOT)),
            ("estacao offline", dict(conexao={"boot_id": BOOT, "session_seq": SESSAO, "state": "offline"}), {}),
        ):
            with self.subTest(caso=nome):
                self.reiniciar()
                self.cena(**cena_kw)
                self.desligar(**ack_kw)
                self.assertEqual(self.decisao(), "presence_session_mismatch")
                self.assertIs(self.estado()["valve_pending"], True)
                self.assertEqual(self.estado()["current_command_id"], "cmd-on")
                self.assertNotIn("reservation_released_by_off_id", self.cmd("cmd-on"))

    def test_alvo_que_nao_esta_mais_pendente_nao_e_liberado(self):
        for nome, cena_kw in (
            ("ligar ja comecou", dict(on_status="started")),
            ("ligar ja terminou", dict(on_status="done")),
            ("ligar ja liberado", dict(on_extra={"reservation_released_by_off_id": "cmd-off-0"})),
            ("ligar sem documento", dict(on_existe=False)),
            ("alvo e um desligar", dict(on_extra={"requested_action": "off"})),
        ):
            with self.subTest(caso=nome):
                self.reiniciar()
                self.cena(**cena_kw)
                self.desligar()
                self.assertEqual(self.decisao(), "explicit_cancel_target_ineligible")
                self.assertIs(self.estado()["valve_pending"], True)
                self.assertEqual(self.estado()["current_command_id"], "cmd-on")
                self.assertNotIn("released_pending_command_id", self.cmd("cmd-off"))

    def test_interrompido_que_nao_e_o_dono_da_reserva_nao_libera(self):
        self.cena()
        self.desligar(interrompido="cmd-outro")
        self.assertIsNone(self.decisao())
        self.assertIs(self.estado()["valve_pending"], True)
        self.assertEqual(self.cmd("cmd-off")["interrupted_cmd_id"], "cmd-outro")

    def test_identificador_invalido_no_interrompido_e_descartado(self):
        self.cena()
        self.desligar(interrompido="cmd/../on")
        self.assertIsNone(self.decisao())
        self.assertNotIn("interrupted_cmd_id", self.cmd("cmd-off"))
        self.assertEqual(self.eventos("ack_text_field_discarded")[0]["field"], "interrupted_cmd_id")


# =====================================================================================================
# 3. DESLIGAR e a trava da válvula aberta
# =====================================================================================================
class DesligarEATravaDaValvula(_Caso):
    """Quando um DESLIGAR confirmado pode marcar a válvula como fechada."""

    def aberta(self, dono="cmd-on", reservado=-100):
        self.estacao(estado={"valve_open": True, "valve_pending": False, "current_command_id": dono,
                             "reserved_epoch": self.agora + reservado, "reservation_expires_epoch": 0,
                             "valve_origin": "manual"})
        self.comando("cmd-on", requested_action="on", requested_duration=300, status="started",
                     created_epoch=self.agora + reservado, valve_reservation_schema=1, origin="manual")

    def off(self, criado=-5, **campos):
        self.comando("cmd-off", requested_action="off", status="pending", created_epoch=self.agora + criado,
                     origin="manual", **campos)

    def desligar(self, status="done", **kw):
        base_kw = dict(ts=self.agora - 1, reason="manual_off", duration=0)
        base_kw.update(kw)
        return self.enviar(_ack("cmd-off", status, "off", **base_kw))

    def assert_continua_aberta(self):
        e = self.estado()
        self.assertIs(e["valve_open"], True)
        self.assertEqual(e["current_command_id"], "cmd-on")
        self.assertNotIn("confirmation_source", e)

    def test_interrompeu_a_rega_atual_na_sessao_atual_fecha(self):
        self.aberta()
        self.off()
        self.desligar(interrupted_cmd_id="cmd-on")
        self.assert_fechada_pelo_ack()

    def test_interrompeu_a_rega_atual_de_outra_sessao_nao_fecha(self):
        self.aberta()
        self.off()
        self.desligar(interrupted_cmd_id="cmd-on", sess=SESSAO - 1)
        self.assert_continua_aberta()

    def test_interrompeu_outra_rega_nao_fecha_a_atual(self):
        self.aberta()
        self.off()
        self.desligar(interrupted_cmd_id="cmd-antigo")
        self.assert_continua_aberta()

    def test_sem_dizer_o_que_interrompeu_fecha_se_o_desligar_e_mais_novo_que_a_reserva(self):
        self.aberta(reservado=-100)
        self.off(criado=-5)
        self.desligar()
        self.assert_fechada_pelo_ack()

    def test_desligar_mais_antigo_que_a_reserva_nao_fecha_a_rega_nova(self):
        """Um DESLIGAR atrasado, pedido antes da rega atual, não pode marcar a rega atual como fechada."""
        self.aberta(reservado=-100)
        self.off(criado=-200)
        self.desligar()
        self.assert_continua_aberta()
        self.off(criado=-100)  # criado no mesmo segundo da reserva: também não fecha
        self.cmd("cmd-off")["status"] = "pending"
        self.desligar()
        self.assert_continua_aberta()

    def test_sem_dizer_o_que_interrompeu_de_outra_sessao_nao_fecha(self):
        self.aberta()
        self.off()
        self.desligar(sess=SESSAO + 1)
        self.assert_continua_aberta()

    def test_reserva_sem_horario_nao_fecha(self):
        """Estado antigo, sem `reserved_epoch`: sem saber quem veio antes, a trava fica."""
        self.aberta()
        self.dev()["state"]["reserved_epoch"] = 0
        self.off()
        self.desligar()
        self.assert_continua_aberta()

    def test_desligar_que_falhou_nao_fecha(self):
        self.aberta()
        self.off()
        self.desligar(status="failed", error="valve_fault", interrupted_cmd_id="cmd-on")
        self.assert_continua_aberta()

    def test_sem_trava_nenhuma_o_desligar_da_sessao_atual_grava_fechada(self):
        self.off()
        self.desligar()
        self.assert_fechada_pelo_ack()

    def test_sem_trava_nenhuma_o_desligar_de_outra_sessao_nao_mexe_no_estado(self):
        self.off()
        antes = dict(self.estado())
        self.desligar(boot=OUTRO_BOOT)
        self.assertEqual(self.estado(), antes)

    def test_fim_do_proprio_ligar_fecha_mesmo_de_outra_sessao(self):
        """O dono da trava fecha por conta própria: o fim da rega não depende da sessão."""
        self.aberta()
        self.enviar(_ack("cmd-on", "done", "off", ts=self.agora, reason="duration_elapsed", duration=0,
                         boot=OUTRO_BOOT, sess=1))
        self.assert_fechada_pelo_ack()

    def test_ligar_recusado_porque_ja_havia_rega_nao_fecha_a_rega_em_curso(self):
        self.aberta()
        self.cmd("cmd-on")["status"] = "pending"
        self.enviar(_ack("cmd-on", "failed", "on", ts=self.agora, reason="valve_already_open",
                         error="valve_busy", duration=0))
        self.assert_continua_aberta()

    def test_fim_de_um_ligar_que_nao_e_o_dono_nao_fecha(self):
        self.aberta()
        self.comando("cmd-on-2", requested_action="on", requested_duration=60, status="started",
                     created_epoch=self.agora - 300, origin="manual")
        self.enviar(_ack("cmd-on-2", "done", "off", ts=self.agora, reason="duration_elapsed", duration=0))
        self.assert_continua_aberta()

    def test_fechada_por_seguranca_no_boot_novo_so_recebe_a_prova(self):
        """Depois de um boot novo a nuvem fecha por segurança e espera a confirmação final do LIGAR."""
        self.estacao(estado={"valve_open": False, "valve_pending": False, "current_command_id": None,
                             "reserved_epoch": 0, "reservation_expires_epoch": 0,
                             "confirmation_source": "new_boot_safe_off",
                             "execution_evidence": "awaiting_terminal_ack", "reconciled_command_id": "cmd-on"})
        self.comando("cmd-on", requested_action="on", requested_duration=300, status="started",
                     created_epoch=self.agora - 400, valve_reservation_schema=1, origin="manual")
        self.enviar(_ack("cmd-on", "done", "off", ts=self.agora, duravel=True, reason="power_loss", duration=0))
        e = self.estado()
        self.assertEqual(e["execution_evidence"], "controller_report")
        self.assertEqual(e["confirmation_source"], "new_boot_safe_off")
        self.assertEqual(e["reconciled_command_id"], "cmd-on")
        self.assertIs(e["valve_open"], False)

    def test_prova_do_boot_novo_de_outro_comando_nao_e_aceita(self):
        self.estacao(estado={"valve_open": False, "valve_pending": False, "current_command_id": None,
                             "reserved_epoch": 0, "reservation_expires_epoch": 0,
                             "confirmation_source": "new_boot_safe_off",
                             "execution_evidence": "awaiting_terminal_ack", "reconciled_command_id": "cmd-outro"})
        self.comando("cmd-on", requested_action="on", requested_duration=300, status="started",
                     created_epoch=self.agora - 400, valve_reservation_schema=1, origin="manual")
        self.enviar(_ack("cmd-on", "done", "off", ts=self.agora, duravel=True, reason="power_loss", duration=0))
        self.assertEqual(self.estado()["execution_evidence"], "awaiting_terminal_ack")

    def test_visao_do_convidado_recebe_o_mesmo_estado(self):
        self.aberta()
        self.off()
        self.db.docs[f"devices/{DEV}/demo_view/current"] = {"state": {"valve_open": True}}
        self.desligar(interrupted_cmd_id="cmd-on")
        v = self.db.docs[f"devices/{DEV}/demo_view/current"]
        self.assertIs(v["state"]["valve_open"], False)
        self.assertEqual(v["state"]["confirmation_source"], "controller_terminal_ack")
        self.assertEqual(v["updated_at"], base.SERVER_TS)

    def test_sem_visao_do_convidado_nada_e_criado(self):
        self.aberta()
        self.off()
        self.desligar(interrupted_cmd_id="cmd-on")
        self.assertNotIn(f"devices/{DEV}/demo_view/current", self.db.docs)


# =====================================================================================================
# 4. Confirmação de uma agenda
# =====================================================================================================
class ConfirmacaoDaAgenda(_Caso):
    """O agendador marca o comando com `schedule_confirmation`; a confirmação da estação fecha o ciclo."""

    def agenda(self, confirmacao="pending"):
        self.estacao(estado={"valve_open": False, "valve_pending": True, "current_command_id": "sched-s1-1",
                             "reserved_epoch": self.agora - 10, "reservation_expires_epoch": self.agora + 110,
                             "valve_origin": "schedule"})
        self.comando("sched-s1-1", requested_action="on", requested_duration=300, status="pending",
                     created_epoch=self.agora - 10, valve_reservation_schema=1, origin="schedule",
                     schedule={"id": "s1", "label": "Manhã"}, schedule_confirmation=confirmacao,
                     schedule_confirmation_due_epoch=self.agora + 110)
        self.db.docs[f"devices/{DEV}/history/cmd-sched-s1-1"] = {"status": "sent", "message": "Agenda enviada."}

    def test_inicio_confirmado_no_prazo(self):
        self.agenda()
        self.enviar(_ack("sched-s1-1", "started", "on", ts=self.agora, duration=300))
        h = self.hist("sched-s1-1")
        self.assertEqual(h["status"], "started")
        self.assertEqual(h["message"], "Início da irrigação confirmado pelo controlador.")
        self.assertEqual(h["updated_at"], base.SERVER_TS)
        # Só o fim fecha o ciclo: no início o marcador do comando fica como estava.
        self.assertEqual(self.cmd("sched-s1-1")["schedule_confirmation"], "pending")
        self.assertIn("schedule_confirmation_due_epoch", self.cmd("sched-s1-1"))
        self.assertIs(self.estado()["valve_open"], True)
        self.assertEqual(self.estado()["valve_origin"], "schedule")

    def test_inicio_confirmado_depois_do_prazo(self):
        self.agenda(confirmacao="timeout")
        self.enviar(_ack("sched-s1-1", "started", "on", ts=self.agora, duration=300))
        h = self.hist("sched-s1-1")
        self.assertEqual(h["status"], "unconfirmed")
        self.assertEqual(h["message"], "Início confirmado após o prazo; término ainda não confirmado.")

    def test_fim_confirmado_no_prazo(self):
        self.agenda()
        self.enviar(_ack("sched-s1-1", "started", "on", ts=self.agora, duration=300))
        self.enviar(_ack("sched-s1-1", "done", "off", ts=self.agora + 300, reason="duration_elapsed",
                         duration=0))
        c = self.cmd("sched-s1-1")
        self.assertEqual(c["schedule_confirmation"], "terminal")
        self.assertIs(c["schedule_confirmation_late"], False)
        self.assertNotIn("schedule_confirmation_due_epoch", c)
        h = self.hist("sched-s1-1")
        self.assertEqual((h["schedule_confirmation"], h["schedule_confirmation_late"]), ("terminal", False))
        self.assertEqual((h["schedule_id"], h["schedule_label"]), ("s1", "Manhã"))
        self.assertEqual((h["status"], h["result"]), ("done", "success"))

    def test_fim_confirmado_depois_do_prazo_fica_marcado_como_atrasado(self):
        self.agenda(confirmacao="timeout")
        self.enviar(_ack("sched-s1-1", "failed", "on", ts=self.agora, reason="raining_now", error="raining_now",
                         duration=0))
        c = self.cmd("sched-s1-1")
        self.assertEqual((c["schedule_confirmation"], c["schedule_confirmation_late"]), ("terminal", True))
        h = self.hist("sched-s1-1")
        self.assertEqual((h["schedule_confirmation"], h["schedule_confirmation_late"]), ("terminal", True))

    def test_agenda_sem_nome_e_sem_id(self):
        self.agenda()
        self.cmd("sched-s1-1")["schedule"] = {"label": ""}
        self.enviar(_ack("sched-s1-1", "done", "off", ts=self.agora, reason="duration_elapsed", duration=0))
        h = self.hist("sched-s1-1")
        self.assertNotIn("schedule_id", h)
        self.assertEqual(h["schedule_label"], "")

    def test_comando_manual_nao_ganha_marcas_de_agenda(self):
        self.comando("cmd-1", requested_action="on", requested_duration=60, status="started",
                     created_epoch=self.agora - 60, origin="manual")
        self.enviar(_ack("cmd-1", "done", "off", ts=self.agora, reason="duration_elapsed", duration=0))
        for doc in (self.cmd("cmd-1"), self.hist("cmd-1")):
            self.assertNotIn("schedule_confirmation", doc)
            self.assertNotIn("schedule_id", doc)

    def test_origem_deduzida_do_identificador_quando_o_comando_nao_diz(self):
        """Comando antigo sem `origin`: `sched-` no começo do identificador vale como agenda."""
        self.comando("sched-x-9", requested_action="on", requested_duration=60, status="pending",
                     created_epoch=self.agora - 5)
        self.comando("cmd-x-9", requested_action="on", requested_duration=60, status="pending",
                     created_epoch=self.agora - 5)
        self.enviar(_ack("sched-x-9", "started", "on", ts=self.agora, duration=60))
        self.assertEqual(self.estado()["valve_origin"], "schedule")
        self.reiniciar()
        self.comando("cmd-x-9", requested_action="on", requested_duration=60, status="pending",
                     created_epoch=self.agora - 5)
        self.enviar(_ack("cmd-x-9", "started", "on", ts=self.agora, duration=60))
        self.assertEqual(self.estado()["valve_origin"], "manual")


# =====================================================================================================
# 5. Configuração confirmada pela estação
# =====================================================================================================
class ConfiguracaoConfirmada(_Caso):
    """`reported_config` só é gravado com a confirmação fresca, da sessão atual, do próprio comando."""

    VALORES = {"tele_int_ms": 900000, "soil_dry": 3000, "soil_wet": 1200}

    def config(self, cmd="cfg-1", criado=-10):
        self.comando(cmd, requested_action="config", status="pending", created_epoch=self.agora + criado,
                     origin="manual", config={"telemetry_interval_ms": 900000})

    def confirmar(self, cmd="cfg-1", status="done", reason="config_updated", valores=None, **kw):
        return self.enviar(_ack(cmd, status, "config", ts=self.agora, reason=reason,
                                sys_extra=self.VALORES if valores is None else valores, **kw))

    def test_confirmacao_fresca_grava_o_que_a_estacao_aplicou(self):
        self.config()
        r = self.confirmar()
        self.assertIs(r["ok"], True)
        self.assertEqual(self.dev()["reported_config"], {
            "telemetry_interval_ms": 900000, "soil_raw_dry": 3000, "soil_raw_wet": 1200,
            "command_id": "cfg-1", "command_created_epoch": self.agora - 10,
            "confirmed_at": base.SERVER_TS, "boot_id": BOOT, "session_seq": SESSAO,
        })

    def test_nao_grava_quando_falta_uma_das_condicoes(self):
        casos = [
            ("outra sessao", {}, dict(sess=SESSAO + 1)),
            ("outro boot", {}, dict(boot=OUTRO_BOOT)),
            ("comando com mais de 2 minutos", dict(criado=-121), {}),
            ("comando com horario no futuro", dict(criado=30), {}),
            ("motivo diferente", {}, dict(reason="config_unchanged")),
            ("confirmacao de falha", {}, dict(status="failed", error="invalid_config")),
            ("so recebido", {}, dict(status="received")),
            ("estacao nao informou os valores", {}, dict(valores={})),
            ("valores fora da faixa", {}, dict(valores={"tele_int_ms": 9999, "soil_dry": 99, "soil_wet": 4081})),
        ]
        for nome, cfg_kw, ack_kw in casos:
            with self.subTest(caso=nome):
                self.reiniciar()
                self.config(**cfg_kw)
                r = self.confirmar(**ack_kw)
                self.assertIs(r["ok"], True)
                self.assertNotIn("reported_config", self.dev())

    def test_valor_fora_da_faixa_fica_de_fora_e_os_outros_entram(self):
        self.config()
        self.confirmar(valores={"tele_int_ms": 3600001, "soil_dry": 4080, "soil_wet": 100})
        rc = self.dev()["reported_config"]
        self.assertNotIn("telemetry_interval_ms", rc)
        self.assertEqual((rc["soil_raw_dry"], rc["soil_raw_wet"]), (4080, 100))

    def test_limites_da_faixa(self):
        self.config()
        self.confirmar(valores={"tele_int_ms": 10000, "soil_dry": 100, "soil_wet": 4080})
        rc = self.dev()["reported_config"]
        self.assertEqual((rc["telemetry_interval_ms"], rc["soil_raw_dry"], rc["soil_raw_wet"]), (10000, 100, 4080))

    def test_valor_em_texto_e_convertido_e_texto_sem_numero_e_ignorado(self):
        self.config()
        r = self.confirmar(valores={"tele_int_ms": "900000", "soil_dry": "abc", "soil_wet": None})
        self.assertIs(r["ok"], True)
        rc = self.dev()["reported_config"]
        self.assertEqual(rc["telemetry_interval_ms"], 900000)
        self.assertNotIn("soil_raw_dry", rc)
        self.assertNotIn("soil_raw_wet", rc)

    def test_confirmacao_de_comando_mais_antigo_nao_passa_por_cima_do_mais_novo(self):
        self.config(criado=-10)
        self.dev()["reported_config"] = {"telemetry_interval_ms": 60000, "command_id": "cfg-2",
                                         "command_created_epoch": self.agora - 5}
        self.confirmar()
        self.assertEqual(self.dev()["reported_config"]["command_id"], "cfg-2")
        self.assertEqual(self.dev()["reported_config"]["telemetry_interval_ms"], 60000)

    def test_comando_mais_novo_substitui_o_registro_anterior(self):
        self.config(criado=-10)
        self.dev()["reported_config"] = {"telemetry_interval_ms": 60000, "command_id": "cfg-0",
                                         "command_created_epoch": self.agora - 500}
        self.confirmar()
        rc = self.dev()["reported_config"]
        self.assertEqual((rc["command_id"], rc["telemetry_interval_ms"]), ("cfg-1", 900000))

    def test_ligar_com_os_mesmos_campos_no_sys_nao_grava_configuracao(self):
        self.comando("cmd-1", requested_action="on", requested_duration=60, status="started",
                     created_epoch=self.agora - 10, origin="manual")
        self.enviar(_ack("cmd-1", "done", "off", ts=self.agora, reason="config_updated", duration=0,
                         sys_extra=self.VALORES))
        self.assertNotIn("reported_config", self.dev())


# =====================================================================================================
# 6. Campos do comando e casos de borda
# =====================================================================================================
class CamposDoComando(_Caso):
    def ligar(self, cmd="cmd-1", status="pending", **campos):
        self.estacao(estado={"valve_open": False, "valve_pending": True, "current_command_id": cmd,
                             "reserved_epoch": self.agora - 5, "reservation_expires_epoch": self.agora + 55})
        self.comando(cmd, requested_action="on", requested_duration=120, status=status,
                     created_epoch=self.agora - 5, valve_reservation_schema=1, origin="manual", **campos)

    def test_recebido_grava_o_horario_uma_vez(self):
        self.ligar()
        self.enviar(_ack("cmd-1", "received", "on", ts=self.agora))
        c = self.cmd("cmd-1")
        self.assertEqual((c["status"], c["last_status"], c["received_at"]), ("received", "received", base.SERVER_TS))
        self.assertEqual(c["status_ts"], {"received": base.SERVER_TS})
        self.assertIsNone(self.hist("cmd-1"))
        # `received` não mexe na válvula: a reserva continua pendente.
        self.assertIs(self.estado()["valve_pending"], True)
        self.assertIs(self.estado()["valve_open"], False)

    def test_recebido_repetido_e_ignorado(self):
        self.ligar()
        self.enviar(_ack("cmd-1", "received", "on", ts=self.agora))
        self.cmd("cmd-1")["received_at"] = "primeira"
        r = self.enviar(_ack("cmd-1", "received", "on", ts=self.agora + 1))
        self.assertIs(r["out_of_order_ignored"], True)  # repetição conta como "ignorada"
        self.assertIs(r["terminal_conflict_ignored"], False)
        self.assertEqual(self.cmd("cmd-1")["received_at"], "primeira")
        self.assertEqual(self.cmd("cmd-1")["device_ts"], self.agora)
        self.assertEqual(self.eventos("ack_canonical_preserved")[0]["canonical_status"], "received")

    def test_recebido_depois_de_comecar_nao_volta_o_status(self):
        self.ligar()
        self.enviar(_ack("cmd-1", "started", "on", ts=self.agora, duration=120))
        r = self.enviar(_ack("cmd-1", "received", "on", ts=self.agora))
        self.assertIs(r["out_of_order_ignored"], True)
        self.assertEqual(self.cmd("cmd-1")["status"], "started")
        self.assertIs(self.estado()["valve_open"], True)

    def test_motivo_timeout_de_rega_concluida_vira_duracao_cumprida(self):
        self.ligar(status="started")
        self.enviar(_ack("cmd-1", "done", "off", ts=self.agora, reason="Timeout", duration=0))
        c = self.cmd("cmd-1")
        self.assertEqual((c["reason"], c["reason_raw"]), ("duration_elapsed", "Timeout"))
        self.assertEqual(self.hist("cmd-1")["details"]["reason_raw"], "Timeout")
        self.assertEqual(self.hist("cmd-1")["reason"], "duration_elapsed")

    def test_motivo_com_maiuscula_e_guardado_em_minuscula_com_o_original(self):
        self.ligar(status="started")
        self.enviar(_ack("cmd-1", "done", "off", ts=self.agora, reason="Manual_Off", duration=0))
        c = self.cmd("cmd-1")
        self.assertEqual((c["reason"], c["reason_raw"]), ("manual_off", "Manual_Off"))

    def test_motivo_ja_em_minuscula_nao_guarda_copia(self):
        self.ligar(status="started")
        self.enviar(_ack("cmd-1", "done", "off", ts=self.agora, reason="manual_off", duration=0))
        self.assertNotIn("reason_raw", self.cmd("cmd-1"))
        self.assertNotIn("reason_raw", self.hist("cmd-1")["details"])

    def test_primeira_confirmacao_completa_acao_e_duracao_que_faltam(self):
        self.comando("cmd-2", status="pending", created_epoch=self.agora - 5, origin="manual")
        self.enviar(_ack("cmd-2", "received", "on", ts=self.agora, duration=45))
        c = self.cmd("cmd-2")
        self.assertEqual((c["requested_action"], c["requested_duration"]), ("on", 45))

    def test_confirmacao_nao_troca_acao_e_duracao_pedidas(self):
        self.ligar()
        self.enviar(_ack("cmd-1", "started", "on", ts=self.agora, duration=999))
        c = self.cmd("cmd-1")
        self.assertEqual((c["requested_action"], c["requested_duration"], c["duration"]), ("on", 120, 999))

    def test_erro_no_calculo_da_agua_nao_derruba_a_confirmacao(self):
        self.ligar(status="started")
        original = AK._water_compute

        def _quebra(**kw):
            raise ZeroDivisionError("vazao zero")
        AK._water_compute = _quebra
        try:
            r = self.enviar(_ack("cmd-1", "done", "off", ts=self.agora, reason="duration_elapsed", duration=0))
        finally:
            AK._water_compute = original
        self.assertIs(r["ok"], True)
        self.assertNotIn("water", self.cmd("cmd-1"))
        self.assertNotIn("water", self.hist("cmd-1"))
        self.assertEqual(self.cmd("cmd-1")["status"], "done")
        self.assertIs(self.estado()["valve_open"], False)
        aviso = self.eventos("water_compute_failed")
        self.assertEqual(len(aviso), 1)
        self.assertIn("vazao zero", aviso[0]["error"])
        self.assertEqual(self.nivel("water_compute_failed"), ["WARN"])

    def test_leitura_em_lote_vazia_cai_para_a_leitura_um_a_um(self):
        """Se a leitura em lote não devolver um documento, a transação lê cada um por conta própria."""
        self.ligar()
        tx_original = self.db.transaction

        def _transacao():
            tx = tx_original()
            tx.get_all = lambda refs: []
            return tx
        self.db.transaction = _transacao
        r = self.enviar(_ack("cmd-1", "done", "off", ts=self.agora, duravel=True, reason="duration_elapsed",
                             duration=0))
        self.assertIs(r["ok"], True)
        self.assertEqual(self.cmd("cmd-1")["status"], "done")
        self.assertEqual(self.evento()["command_id"], "cmd-1")
        self.assert_fechada_pelo_ack()


class LimiteDosBotoesDaCaixa(_Caso):
    def botao(self, n):
        return f"loc-{BOOT}-{n}-off"

    def apertar(self, n):
        return self.enviar(_ack(self.botao(n), "done", "off", ts=self.agora, reason="local_button_stop", duration=0))

    def test_conta_dentro_da_janela(self):
        self.estacao(security={"local_events": {"window_start_epoch": self.agora - 100, "count": 5}})
        self.apertar(30)
        cont = self.dev()["security"]["local_events"]
        self.assertEqual((cont["count"], cont["window_start_epoch"], cont["last_command_id"]),
                         (6, self.agora - 100, self.botao(30)))
        self.assertIsNotNone(self.cmd(self.botao(30)))

    def test_no_limite_para_de_gravar_e_avisa_uma_vez(self):
        limite = AK.LOCAL_EVENT_MAX_PER_WINDOW
        self.estacao(security={"local_events": {"window_start_epoch": self.agora - 100, "count": limite}})
        r = self.apertar(31)
        self.assertIs(r["ok"], True)
        self.assertIsNone(self.cmd(self.botao(31)))
        self.assertIsNone(self.hist(self.botao(31)))
        self.assertEqual(self.dev()["security"]["local_events"]["count"], limite + 1)
        estouro = self.eventos("ack_local_events_rate_limited")
        self.assertEqual(len(estouro), 1)
        self.assertEqual((estouro[0]["count"], estouro[0]["limit"]), (limite + 1, limite))
        self.assertEqual(self.nivel("ack_local_events_rate_limited"), ["ERROR"])
        self.assertEqual(self.eventos("ack_unregistered_command"), [])
        self.logs.clear()
        self.apertar(32)
        self.assertIsNone(self.cmd(self.botao(32)))
        self.assertEqual(self.dev()["security"]["local_events"]["count"], limite + 2)
        self.assertEqual(self.eventos("ack_local_events_rate_limited"), [])

    def test_o_ultimo_dentro_do_limite_ainda_e_gravado(self):
        limite = AK.LOCAL_EVENT_MAX_PER_WINDOW
        self.estacao(security={"local_events": {"window_start_epoch": self.agora - 100, "count": limite - 1}})
        self.apertar(34)
        self.assertIsNotNone(self.cmd(self.botao(34)))
        self.assertEqual(self.dev()["security"]["local_events"]["count"], limite)
        self.assertEqual(self.eventos("ack_local_events_rate_limited"), [])

    def test_janela_vencida_recomeca(self):
        janela = AK.LOCAL_EVENT_WINDOW_S
        self.estacao(security={"local_events": {"window_start_epoch": self.agora - janela - 1, "count": 9999}})
        self.apertar(33)
        self.assertEqual(self.dev()["security"]["local_events"]["count"], 1)
        self.assertIsNotNone(self.cmd(self.botao(33)))


# =====================================================================================================
# 7. Atualização de firmware (OTA): casos de borda do `ota_status`
# =====================================================================================================
class OtaCasosDeBorda(_Caso):
    def ota(self, cmd="ota-1", status="started", ota_status=None):
        self.comando(cmd, requested_action="ota", status=status, created_epoch=self.agora - 60, origin="manual",
                     ota={"target_version": "5.35.4"})
        if ota_status is not None:
            self.dev()["ota_status"] = ota_status

    def test_confirmacao_de_outro_ota_nao_mexe_no_que_esta_em_andamento(self):
        ativo = {"last_command_id": "ota-ativo", "in_progress": True, "status": "started",
                 "target_version": "5.35.5"}
        self.ota(cmd="ota-velho", status="pending", ota_status=dict(ativo))
        r = self.enviar(_ack("ota-velho", "received", "ota", ts=self.agora))
        self.assertIs(r["ok"], True)
        self.assertEqual(self.dev()["ota_status"], ativo)
        aviso = self.eventos("ota_status_update_skipped_other_active")
        self.assertEqual(len(aviso), 1)
        self.assertEqual((aviso[0]["incoming_ota_cmd_id"], aviso[0]["active_ota_cmd_id"]),
                         ("ota-velho", "ota-ativo"))
        self.assertEqual(self.nivel("ota_status_update_skipped_other_active"), ["WARN"])
        # O comando em si é atualizado: só o estado da estação fica protegido.
        self.assertEqual(self.cmd("ota-velho")["status"], "received")

    def test_outro_ota_que_espera_o_reinicio_tambem_protege(self):
        ativo = {"last_command_id": "ota-ativo", "in_progress": False, "awaiting_reboot": True,
                 "status": "rebooting"}
        self.ota(cmd="ota-velho", status="pending", ota_status=dict(ativo))
        self.enviar(_ack("ota-velho", "failed", "ota", ts=self.agora, reason="ota_http_failed",
                         error="http_404"))
        self.assertEqual(self.dev()["ota_status"], ativo)

    def test_outro_ota_ja_terminado_nao_protege(self):
        self.ota(cmd="ota-2", status="pending",
                 ota_status={"last_command_id": "ota-1", "in_progress": False, "awaiting_reboot": False,
                             "status": "verified_online"})
        self.enviar(_ack("ota-2", "received", "ota", ts=self.agora))
        o = self.dev()["ota_status"]
        self.assertEqual((o["last_command_id"], o["status"], o["in_progress"]), ("ota-2", "received", True))

    def test_gravado_com_sucesso_vira_reiniciando(self):
        self.ota()
        self.enviar(_ack("ota-1", "done", "ota", ts=self.agora, reason="ota_rebooting"))
        o = self.dev()["ota_status"]
        self.assertEqual((o["status"], o["awaiting_reboot"], o["in_progress"]), ("rebooting", True, False))
        self.assertEqual((o["target_version"], o["origin_boot_id"], o["reason"]),
                         ("5.35.4", BOOT, "ota_rebooting"))
        self.assertEqual(o["flashed_at"], base.SERVER_TS)

    def test_mesma_versao_nao_espera_reinicio(self):
        self.ota()
        self.enviar(_ack("ota-1", "done", "ota", ts=self.agora, reason="ota_same_version"))
        o = self.dev()["ota_status"]
        self.assertEqual((o["status"], o["awaiting_reboot"], o["in_progress"]), ("done", False, False))

    def test_volta_automatica_depois_do_gravado(self):
        """`failed` com `ota_rollback` depois de `done` é a única troca de final aceita."""
        self.ota(status="done", ota_status={"last_command_id": "ota-1", "in_progress": False,
                                            "awaiting_reboot": True, "status": "rebooting"})
        r = self.enviar(_ack("ota-1", "failed", "ota", ts=self.agora, reason="ota_rollback",
                             error="selftest_timeout"))
        self.assertIs(r["terminal_conflict_ignored"], False)
        o = self.dev()["ota_status"]
        self.assertEqual((o["status"], o["awaiting_reboot"], o["error"]), ("rolled_back", False, "selftest_timeout"))
        self.assertEqual(self.cmd("ota-1")["status"], "failed")

    def test_gravado_que_chega_depois_da_volta_recoloca_reiniciando_ACK_OTA_LATE_DONE_01(self):
        """Comportamento de HOJE, registrado como achado ACK-OTA-LATE-DONE-01 (vai mudar na correção):
        a primeira confirmação `done` que a nuvem grava chega depois de a função de presença já ter marcado
        `rolled_back`, e o estado volta para `rebooting`. Um `done` repetido não entra aqui: ele é barrado
        como repetição (teste seguinte)."""
        self.ota(status="started", ota_status={"last_command_id": "ota-1", "in_progress": False,
                                               "awaiting_reboot": False, "status": "rolled_back",
                                               "target_version": "5.35.4"})
        self.enviar(_ack("ota-1", "done", "ota", ts=self.agora, reason="ota_rebooting"))
        o = self.dev()["ota_status"]
        self.assertEqual((o["status"], o["awaiting_reboot"]), ("rebooting", True))

    def test_gravado_repetido_nao_mexe_no_estado(self):
        final = {"last_command_id": "ota-1", "in_progress": False, "awaiting_reboot": False,
                 "status": "verified_online"}
        self.ota(status="done", ota_status=dict(final))
        self.cmd("ota-1")["reason"] = "ota_rebooting"
        r = self.enviar(_ack("ota-1", "done", "ota", ts=self.agora, reason="ota_rebooting"))
        self.assertIs(r["out_of_order_ignored"], True)
        self.assertEqual(self.dev()["ota_status"], final)

    def test_configuracao_com_registro_anterior_estranho_nao_derruba(self):
        """`reported_config.command_created_epoch` que não é número conta como zero."""
        self.comando("cfg-9", requested_action="config", status="pending", created_epoch=self.agora - 10,
                     origin="manual")
        self.dev()["reported_config"] = {"command_id": "cfg-0", "command_created_epoch": "ontem"}
        r = self.enviar(_ack("cfg-9", "done", "config", ts=self.agora, reason="config_updated",
                             sys_extra={"tele_int_ms": 60000}))
        self.assertIs(r["ok"], True)
        # Comportamento de hoje: com o registro anterior ilegível, a comparação vira 0 >= 0 e o novo entra,
        # mas com `command_created_epoch` 0.
        rc = self.dev()["reported_config"]
        self.assertEqual((rc["command_id"], rc["telemetry_interval_ms"], rc["command_created_epoch"]),
                         ("cfg-9", 60000, 0))


# =====================================================================================================
# 8. Porta de entrada: origem confiável e recusas antes de gravar
# =====================================================================================================
class PortaDeEntrada(_Caso):
    def assert_nada_gravado(self):
        self.assertEqual(sorted(self.db.docs), [f"devices/{DEV}"])
        self.assertEqual(self.recibos, [])

    def test_origem_que_nao_e_a_regra_do_iot_e_barrada(self):
        bom = _ack("cmd-1", "received", "on", ts=1)
        casos = [
            ("envelope que nao e objeto", ["lista"], "invalid_event_envelope"),
            ("sem topico", {k: v for k, v in bom.items() if k != "mqtt_topic"}, "missing_trusted_mqtt_topic"),
            ("topico vazio", dict(bom, mqtt_topic="   "), "missing_trusted_mqtt_topic"),
            ("topico que nao e texto", dict(bom, mqtt_topic=123), "missing_trusted_mqtt_topic"),
            ("topico de telemetria", dict(bom, mqtt_topic=f"agrosmart/v5/{DEV}/telemetry"),
             "invalid_ack_topic_pattern"),
            ("outro prefixo", dict(bom, mqtt_topic=f"outro/v5/{DEV}/ack"), "invalid_ack_topic_pattern"),
            ("nivel a mais", dict(bom, mqtt_topic=f"agrosmart/v5/{DEV}/x/ack"), "invalid_ack_topic_pattern"),
            ("coringa no lugar da estacao", dict(bom, mqtt_topic="agrosmart/v5/+/ack"),
             "invalid_ack_topic_pattern"),
            ("regra diz outra estacao", dict(bom, topic_device_id="ESP32-Outra"), "topic_device_id_mismatch"),
            ("regra manda numero", dict(bom, topic_device_id=7), "topic_device_id_mismatch"),
            ("corpo diz outra estacao", dict(bom, device_id="ESP32-Outra"), "device_id_topic_mismatch"),
            ("corpo manda lista", dict(bom, device_id=[DEV]), "device_id_topic_mismatch"),
        ]
        for nome, evento, esperado in casos:
            with self.subTest(caso=nome):
                self.reiniciar()
                r = self.enviar(evento)
                self.assertEqual(r, {"ok": False, "error": esperado})
                self.assert_nada_gravado()
                bloqueio = self.eventos("ack_untrusted_origin_blocked")
                self.assertEqual(len(bloqueio), 1)
                self.assertEqual(bloqueio[0]["reason"], esperado)
                self.assertEqual(self.nivel("ack_untrusted_origin_blocked"), ["ERROR"])

    def test_topico_com_barras_sobrando_e_aceito(self):
        r = self.enviar(dict(_ack("cmd-1", "received", "on", ts=1), mqtt_topic=f"/agrosmart/v5/{DEV}/ack/ "))
        self.assertIs(r["ok"], True)
        self.assertEqual(r["mqtt_topic"], f"agrosmart/v5/{DEV}/ack")

    def test_sem_os_campos_da_regra_vale_o_topico(self):
        """`topic_device_id` e `device_id` são conferidos quando vêm; sem eles, a estação é a do tópico."""
        a = _ack("cmd-1", "received", "on", ts=1)
        del a["topic_device_id"], a["device_id"]
        r = self.enviar(a)
        self.assertEqual((r["ok"], r["device_id"]), (True, DEV))

    def test_identificador_do_comando_invalido(self):
        for ruim in ("", "   ", "a/b", "..", ".", "__nome__", "x" * 121, "com espaço", "cmd\n1"):
            with self.subTest(command_id=ruim):
                self.reiniciar()
                r = self.enviar(_ack(ruim, "received", "on", ts=1))
                self.assertEqual(r, {"ok": False, "error": "missing_or_invalid_fields"})
                self.assert_nada_gravado()

    def test_status_ausente_ou_desconhecido(self):
        r = self.enviar(_ack("cmd-1", "", "on", ts=1))
        self.assertEqual(r, {"ok": False, "error": "missing_or_invalid_fields"})
        r = self.enviar(_ack("cmd-1", "paused", "on", ts=1))
        self.assertEqual(r, {"ok": False, "error": "unknown_status"})
        self.assert_nada_gravado()

    def test_status_error_vale_como_failed(self):
        self.comando("cmd-1", requested_action="on", requested_duration=60, status="pending",
                     created_epoch=self.agora - 5, origin="manual")
        r = self.enviar(_ack("cmd-1", " ERROR ", "on", ts=self.agora, reason="valve_busy", error="valve_busy"))
        self.assertEqual((r["ok"], r["status"]), (True, "failed"))
        self.assertEqual(self.cmd("cmd-1")["status"], "failed")

    def test_evento_de_botao_com_nome_fora_do_formato(self):
        for ruim in ("loc-123-1-on", f"loc-{BOOT}-1-abrir", f"loc-{BOOT.lower()}-1-on", f"LOC-{BOOT}-1-on",
                     f"loc-{BOOT}-12345678901-on", "loc-"):
            with self.subTest(command_id=ruim):
                self.reiniciar()
                r = self.enviar(_ack(ruim, "done", "off", ts=1))
                self.assertEqual(r, {"ok": False, "error": "invalid_local_event_id"})
                self.assert_nada_gravado()
                self.assertEqual(self.nivel("local_event_id_rejected"), ["WARN"])

    def test_evento_de_botao_com_acao_que_nao_e_dele(self):
        for cmd, acao in ((f"loc-{BOOT}-1-off", "on"), (f"loc-{BOOT}-1-disp", "on"), (f"loc-{BOOT}-1-on", "ota"),
                          (f"loc-{BOOT}-1-off", None), (f"loc-{BOOT}-1-disp", "config")):
            with self.subTest(command_id=cmd, action=acao):
                self.reiniciar()
                r = self.enviar(_ack(cmd, "done", acao, ts=1))
                self.assertEqual(r, {"ok": False, "error": "invalid_local_event_action"})
                self.assert_nada_gravado()
                self.assertEqual(self.nivel("local_event_action_rejected"), ["WARN"])

    def test_confirmacao_duravel_mal_formada(self):
        bom = _ack("cmd-1", "done", "off", ts=1, duravel=True)
        casos = [
            ("protocolo 2", dict(bom, ack_protocol=2)),
            ("protocolo em texto", dict(bom, ack_protocol="1")),
            ("sem protocolo", {k: v for k, v in bom.items() if k != "ack_protocol"}),
            ("sem event_id", {k: v for k, v in bom.items() if k != "event_id"}),
            ("event_id curto", dict(bom, event_id="abc123")),
            ("event_id com letra fora do hexadecimal", dict(bom, event_id="g" * 32)),
            ("event_id com 33 caracteres", dict(bom, event_id="a" * 33)),
            ("status que nao e final", dict(bom, status="started")),
        ]
        for nome, evento in casos:
            with self.subTest(caso=nome):
                self.reiniciar()
                r = self.enviar(evento)
                self.assertEqual(r, {"ok": False, "error": "invalid_durable_ack"})
                self.assert_nada_gravado()
                self.assertEqual(self.nivel("invalid_durable_ack_rejected"), ["WARN"])

    def test_event_id_em_maiusculas_e_aceito(self):
        self.comando("cmd-1", requested_action="off", status="pending", created_epoch=self.agora - 5,
                     origin="manual")
        r = self.enviar(_ack("cmd-1", "done", "off", ts=self.agora, duravel=True, evt="ABCDEF0123456789" * 2,
                             reason="manual_off"))
        self.assertIs(r["ok"], True)
        self.assertEqual(self.recibos, [("cmd-1", "ABCDEF0123456789" * 2, "committed")])

    def test_sem_firestore_a_funcao_falha_para_a_aws_tentar_de_novo(self):
        AK._get_firestore = lambda: None
        with self.assertRaises(RuntimeError):
            self.enviar(_ack("cmd-1", "received", "on", ts=1))
        self.assertEqual(self.nivel("firestore_unavailable_ack_failed"), ["ERROR"])
        self.assertEqual(self.recibos, [])

    def test_resultado_segue_o_erro_e_o_campo_ok(self):
        """`done` com `error` ou com `ok: false` é gravado como falha."""
        for extra, esperado in ((dict(), "success"), (dict(error="valve_fault"), "failed"),
                                (dict(ok=False), "failed"), (dict(ok=True), "success")):
            with self.subTest(extra=extra):
                self.reiniciar()
                self.comando("cmd-1", requested_action="off", status="pending", created_epoch=self.agora - 5,
                             origin="manual")
                self.enviar(_ack("cmd-1", "done", "off", ts=self.agora, reason="sem_motivo_conhecido", **extra))
                self.assertEqual(self.cmd("cmd-1")["result"], esperado)
                self.assertEqual(self.hist("cmd-1")["result"], esperado)


# =====================================================================================================
# 9. Disputa de transação e recibo
# =====================================================================================================
class Aborted(Exception):
    """Mesmo nome da exceção de disputa do Firestore."""


class DisputaERecibo(_Caso):
    def setUp(self):
        super().setUp()
        self._sleep = AK.time.sleep
        self.esperas = []
        AK.time.sleep = lambda s: self.esperas.append(s)
        self._tx = AK._process_ack_unified_transaction

    def tearDown(self):
        AK.time.sleep = self._sleep
        AK._process_ack_unified_transaction = self._tx
        super().tearDown()

    def falhar(self, vezes, exc):
        original = self._tx
        estado = {"n": 0}

        def _tx(**kw):
            estado["n"] += 1
            if estado["n"] <= vezes:
                raise exc
            return original(**kw)
        AK._process_ack_unified_transaction = _tx
        return estado

    def test_disputa_e_repetida_ate_dar_certo(self):
        self.comando("cmd-1", requested_action="on", requested_duration=60, status="pending",
                     created_epoch=self.agora - 5, origin="manual")
        estado = self.falhar(2, Aborted("disputa"))
        r = self.enviar(_ack("cmd-1", "received", "on", ts=self.agora))
        self.assertIs(r["ok"], True)
        self.assertEqual(estado["n"], 3)
        self.assertEqual([f["attempt"] for f in self.eventos("ack_tx_contention_retry")], [1, 2])
        self.assertEqual(len(self.esperas), 2)
        self.assertTrue(all(0 < e <= 1.5 for e in self.esperas), self.esperas)
        self.assertEqual(self.cmd("cmd-1")["status"], "received")

    def test_disputa_que_nao_passa_desiste_e_devolve_o_erro(self):
        limite = AK.ACK_TX_CONTENTION_RETRIES
        estado = self.falhar(99, Aborted("disputa"))
        with self.assertRaises(Aborted):
            self.enviar(_ack("cmd-1", "received", "on", ts=self.agora))
        self.assertEqual(estado["n"], limite + 1)
        self.assertEqual(len(self.eventos("ack_tx_contention_retry")), limite)

    def test_outro_erro_nao_e_repetido(self):
        estado = self.falhar(99, ValueError("dado ruim"))
        with self.assertRaises(ValueError):
            self.enviar(_ack("cmd-1", "received", "on", ts=self.agora))
        self.assertEqual(estado["n"], 1)
        self.assertEqual(self.eventos("ack_tx_contention_retry"), [])

    def test_o_que_conta_como_disputa(self):
        class Conflict(Exception):
            pass

        class ComCodigo(Exception):
            def __init__(self, code):
                super().__init__("x")
                self.code = code

        class Enum409:
            value = 409

        self.assertTrue(AK._is_contention_error(Aborted("x")))
        self.assertTrue(AK._is_contention_error(Conflict("x")))
        self.assertTrue(AK._is_contention_error(ComCodigo(409)))
        self.assertTrue(AK._is_contention_error(ComCodigo(Enum409())))
        self.assertTrue(AK._is_contention_error(RuntimeError("Too much CONTENTION on these documents")))
        self.assertFalse(AK._is_contention_error(ComCodigo(500)))
        self.assertFalse(AK._is_contention_error(RuntimeError("timeout")))

    # ---------------------------------------------------------------- recibo de verdade
    class _Iot:
        def __init__(self, erros=()):
            self.erros = list(erros)
            self.publicados = []

        def publish(self, **kw):
            self.publicados.append(kw)
            if self.erros:
                raise self.erros.pop(0)

    def _erro_aws(self, codigo):
        e = AK.ClientError("x")
        e.response = {"Error": {"Code": codigo}}
        return e

    def recibo(self, iot):
        orig = AK._get_iot_data_client
        AK._get_iot_data_client = lambda: iot
        try:
            self._orig[1](DEV, "cmd-1", EVT, "committed")
        finally:
            AK._get_iot_data_client = orig

    def test_recibo_vai_para_o_topico_proprio_da_estacao(self):
        import json
        iot = self._Iot()
        self.recibo(iot)
        self.assertEqual(len(iot.publicados), 1)
        p = iot.publicados[0]
        self.assertEqual((p["topic"], p["qos"], p["retain"]), (f"agrosmart/v5/{DEV}/ack_receipt", 1, False))
        self.assertEqual(json.loads(p["payload"].decode("utf-8")), {
            "action": "ack_receipt", "ack_protocol": 1, "device_id": DEV, "command_id": "cmd-1",
            "event_id": EVT, "disposition": "committed"})
        self.assertEqual(len(self.eventos("ack_receipt_published")), 1)

    def test_recibo_e_repetido_uma_vez_quando_a_aws_esta_ocupada(self):
        for codigo in ("ThrottlingException", "InternalFailureException", "ServiceUnavailableException"):
            with self.subTest(codigo=codigo):
                self.esperas.clear()
                iot = self._Iot([self._erro_aws(codigo)])
                self.recibo(iot)
                self.assertEqual(len(iot.publicados), 2)
                self.assertEqual(iot.publicados[0], iot.publicados[1])
                self.assertEqual(len(self.esperas), 1)
                self.assertTrue(0.3 <= self.esperas[0] <= 0.7, self.esperas)

    def test_recibo_com_outro_erro_ou_segunda_falha_devolve_o_erro(self):
        iot = self._Iot([self._erro_aws("ForbiddenException")])
        with self.assertRaises(AK.ClientError):
            self.recibo(iot)
        self.assertEqual(len(iot.publicados), 1)
        iot = self._Iot([self._erro_aws("ThrottlingException"), self._erro_aws("ThrottlingException")])
        with self.assertRaises(AK.ClientError):
            self.recibo(iot)
        self.assertEqual(len(iot.publicados), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
