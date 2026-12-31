"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da PresenceToFirestore v5.30.0
(auditoria das Lambdas de 23/12/2026, pacote 3h do backlog; criado em 2026-12-25T04:03Z):

  DEV-GHOST-01        presenca de estacao nao cadastrada nao cria `devices/{id}`;
  PRES-BIRTH-LOST-01  o primeiro heartbeat de um boot novo vale como birth (valvula e pos-OTA);
  INPUT-TYPES-01      numeros e textos da estacao conferidos na entrada;
  CFG-INT-01          variaveis numericas invalidas nao impedem a funcao de carregar;
  TA-64               suite propria da Presence (origem confiavel, ordem das sessoes, visao do
                      convidado, pos-OTA pelo birth), que antes so tinha os 7 testes da disputa (PRES-01).

O Firestore e um dicionario em memoria; nenhuma chamada sai da maquina.
Rodar (da raiz do repositorio): python -B backend/tests/test_presence_v530.py
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_presence_v529 as H  # noqa: E402  (reaproveita os modulos falsos de boto3 e google)

PR = H.PR
DEV = "ESP32-AgroSmart-Station-V5"
NOVA = "ESP32-Nova-Estacao-02"
AGORA = 1798171200  # 2026-12-25T04:00:00Z


# ---------------------------------------------------------------------------------------------
# Firestore falso (dicionario em memoria)
# ---------------------------------------------------------------------------------------------
def _mescla(dst, src):
    for k, v in src.items():
        if isinstance(v, dict):
            if not isinstance(dst.get(k), dict):
                dst[k] = {}
            _mescla(dst[k], v)
        else:
            dst[k] = v


class _Snap:
    def __init__(self, dados):
        self._d = dados

    @property
    def exists(self):
        return self._d is not None

    def to_dict(self):
        return None if self._d is None else json.loads(json.dumps(self._d, default=str))


class _Ref:
    def __init__(self, db, caminho):
        self.db, self.path = db, caminho

    def collection(self, nome):
        return _Col(self.db, f"{self.path}/{nome}")

    def get(self, transaction=None):
        self.db.leituras.append(self.path)
        return _Snap(self.db.docs.get(self.path))


class _Col:
    def __init__(self, db, caminho):
        self.db, self.path = db, caminho

    def document(self, doc_id):
        return _Ref(self.db, f"{self.path}/{doc_id}")


class _Tx:
    def __init__(self, db):
        self.db = db

    def set(self, ref, dados, merge=False):
        self.db.gravacoes.append(ref.path)
        atual = self.db.docs.setdefault(ref.path, {}) if merge else {}
        _mescla(atual, dados)
        self.db.docs[ref.path] = atual


class _Db:
    def __init__(self):
        self.docs, self.leituras, self.gravacoes = {}, [], []

    def collection(self, nome):
        return _Col(self, nome)

    def transaction(self):
        return _Tx(self)


def evento(dev=DEV, **campos):
    e = {"topic_device_id": dev, "mqtt_topic": f"agrosmart/v5/{dev}/presence", "device_id": dev,
         "state": "online", "kind": "heartbeat", "fw": "5.35.1", "part": "app0", "boot_id": "BOOT-B",
         "boot_count": 21, "session_seq": 1, "uptime_ms": 40000, "epoch": AGORA}
    e.update(campos)
    return {k: v for k, v in e.items() if v is not ...}


class Base(unittest.TestCase):
    def setUp(self):
        self.db = _Db()
        self.logs = []
        self._orig = (PR._get_firestore_client, PR._log, PR.time.time)
        PR._get_firestore_client = lambda: self.db
        PR._log = lambda nivel, nome, **f: self.logs.append((nivel, nome, f))
        PR.time.time = lambda: AGORA

    def tearDown(self):
        PR._get_firestore_client, PR._log, PR.time.time = self._orig

    def chama(self, **campos):
        return PR.lambda_handler(evento(**campos), H._Ctx())

    def nomes(self, nivel=None):
        return [n for (lv, n, _f) in self.logs if nivel is None or lv == nivel]

    def cadastra(self, dev=DEV, **extra):
        doc = {"owner_uid": "dono-de-teste"}
        doc.update(extra)
        self.db.docs[f"devices/{dev}"] = doc
        return doc

    def boot_antigo(self, **estado):
        """Estacao cadastrada, online no boot A (contador 20), com o `state` pedido."""
        st = {"valve_open": True, "valve_pending": False, "current_command_id": "cmd-aberto",
              "valve_origin": "manual"}
        st.update(estado)
        return self.cadastra(online=True, state=st, connection={
            "state": "online", "kind": "heartbeat", "boot_id": "BOOT-A", "boot_count": 20,
            "session_seq": 5, "fw": "5.35.1", "device_epoch": AGORA - 600})

    def doc(self, dev=DEV):
        return self.db.docs[f"devices/{dev}"]


# ---------------------------------------------------------------------------------------------
# DEV-GHOST-01
# ---------------------------------------------------------------------------------------------
class EstacaoNaoCadastrada(Base):
    def test_birth_de_estacao_nao_cadastrada_nao_grava_nada(self):
        r = self.chama(dev=NOVA, kind="birth")
        self.assertEqual(self.db.docs, {})
        self.assertEqual(self.db.gravacoes, [])
        self.assertIs(r["ok"], False)
        self.assertEqual(r["error"], "unknown_device")
        self.assertIn("presence_unknown_device_ignored", self.nomes("WARN"))
        self.assertNotIn("presence_updated_transactional", self.nomes())

    def test_heartbeat_e_offline_de_estacao_nao_cadastrada_nao_gravam(self):
        self.chama(dev=NOVA, kind="heartbeat")
        self.chama(dev=NOVA, state="offline", kind="lwt")
        self.assertEqual(self.db.docs, {})
        self.assertEqual(self.nomes("WARN").count("presence_unknown_device_ignored"), 2)

    def test_so_o_documento_da_estacao_e_lido(self):
        self.chama(dev=NOVA, kind="birth")
        self.assertEqual(self.db.leituras, [f"devices/{NOVA}"])

    def test_estacao_nao_cadastrada_nao_atrapalha_a_cadastrada(self):
        self.cadastra()
        self.chama(dev=NOVA, kind="birth")
        self.assertNotIn(f"devices/{NOVA}", self.db.docs)
        self.assertEqual(self.doc(), {"owner_uid": "dono-de-teste"})

    def test_primeira_presenca_depois_do_cadastro_grava_e_preserva_o_dono(self):
        self.chama(dev=NOVA, kind="birth")
        self.cadastra(dev=NOVA)
        r = self.chama(dev=NOVA, kind="heartbeat")
        d = self.doc(NOVA)
        self.assertIs(r["ok"], True)
        self.assertEqual(d["owner_uid"], "dono-de-teste")
        self.assertIs(d["online"], True)
        self.assertEqual(d["connection"]["boot_id"], "BOOT-B")

    def test_aviso_nao_leva_dado_da_estacao_alem_do_estado_e_tipo(self):
        self.chama(dev=NOVA, kind="birth", ip="127.0.0.1")
        campos = [f for (_lv, n, f) in self.logs if n == "presence_unknown_device_ignored"][0]
        self.assertEqual(sorted(campos), ["incoming_kind", "incoming_state"])


# ---------------------------------------------------------------------------------------------
# PRES-BIRTH-LOST-01
# ---------------------------------------------------------------------------------------------
class BirthPerdidoValvula(Base):
    def test_controle_birth_do_boot_novo_fecha_a_valvula_na_nuvem(self):
        self.boot_antigo()
        self.chama(kind="birth")
        self.assertIs(self.doc()["state"]["valve_open"], False)
        self.assertNotIn("presence_birth_missed_heartbeat_promoted", self.nomes())

    def test_heartbeat_do_boot_novo_fecha_a_valvula_na_nuvem(self):
        self.boot_antigo()
        r = self.chama(kind="heartbeat")
        st = self.doc()["state"]
        self.assertIs(r["ok"], True)
        self.assertIs(st["valve_open"], False)
        self.assertIs(st["valve_pending"], False)
        self.assertIsNone(st["current_command_id"])
        self.assertEqual(st["confirmation_source"], "new_boot_safe_off")
        self.assertEqual(st["reconciled_command_id"], "cmd-aberto")
        self.assertIn("presence_birth_missed_heartbeat_promoted", self.nomes("WARN"))
        self.assertIn("stale_valve_healed_on_new_boot", self.nomes("INFO"))

    def test_cura_pelo_heartbeat_chega_na_visao_do_convidado(self):
        self.boot_antigo()
        self.db.docs[f"devices/{DEV}/demo_view/current"] = {"online": True, "state": {"valve_open": True}}
        self.chama(kind="heartbeat")
        self.assertIs(self.db.docs[f"devices/{DEV}/demo_view/current"]["state"]["valve_open"], False)

    def test_heartbeat_do_mesmo_boot_nao_mexe_na_valvula(self):
        self.boot_antigo()
        self.chama(kind="heartbeat", boot_id="BOOT-A", boot_count=20, session_seq=5)
        self.assertIs(self.doc()["state"]["valve_open"], True)
        self.assertNotIn("presence_birth_missed_heartbeat_promoted", self.nomes())

    def test_heartbeat_de_outro_boot_sem_contador_nao_mexe_na_valvula(self):
        self.boot_antigo()
        self.chama(kind="heartbeat", boot_count=...)
        self.assertEqual(self.doc()["connection"]["boot_id"], "BOOT-B")
        self.assertIs(self.doc()["state"]["valve_open"], True)

    def test_estado_gravado_sem_contador_nao_promove(self):
        self.boot_antigo()
        del self.doc()["connection"]["boot_count"]
        self.chama(kind="heartbeat")
        self.assertIs(self.doc()["state"]["valve_open"], True)

    def test_heartbeat_de_outro_boot_com_o_mesmo_contador_nao_mexe_na_valvula(self):
        self.boot_antigo()
        self.chama(kind="heartbeat", boot_count=20)
        self.assertIs(self.doc()["state"]["valve_open"], True)

    def test_heartbeat_atrasado_de_boot_velho_e_descartado(self):
        self.boot_antigo()
        r = self.chama(kind="heartbeat", boot_id="BOOT-VELHO", boot_count=19, epoch=AGORA - 5000)
        self.assertIs(r["stale_presence_ignored"], True)
        self.assertEqual(self.doc()["connection"]["boot_id"], "BOOT-A")
        self.assertIs(self.doc()["state"]["valve_open"], True)

    def test_offline_de_outro_boot_nunca_vale_como_birth(self):
        self.boot_antigo()
        self.chama(state="offline", kind="lwt")
        self.assertIs(self.doc()["state"]["valve_open"], True)
        self.assertIs(self.doc()["online"], False)

    def test_reserva_vencida_e_solta_pelo_heartbeat_do_boot_novo(self):
        self.boot_antigo(valve_open=False, valve_pending=True, current_command_id="cmd-pend",
                         reserved_epoch=AGORA - 900, reservation_expires_epoch=AGORA - 600)
        self.db.docs[f"devices/{DEV}/commands/cmd-pend"] = {"action": "on", "on_expires_epoch": AGORA - 700}
        self.chama(kind="heartbeat")
        st = self.doc()["state"]
        self.assertIs(st["valve_pending"], False)
        self.assertIsNone(st["current_command_id"])
        self.assertEqual(self.db.docs[f"devices/{DEV}/commands/cmd-pend"]["reservation_released_by_off_id"],
                         "new_boot_safe_off")
        self.assertIn("expired_pending_valve_healed_on_new_boot", self.nomes("INFO"))

    def test_reserva_ainda_valida_fica_como_esta(self):
        self.boot_antigo(valve_open=False, valve_pending=True, current_command_id="cmd-pend",
                         reserved_epoch=AGORA - 5, reservation_expires_epoch=AGORA + 60)
        self.db.docs[f"devices/{DEV}/commands/cmd-pend"] = {"action": "on", "on_expires_epoch": AGORA + 100}
        self.chama(kind="heartbeat")
        self.assertIs(self.doc()["state"]["valve_pending"], True)
        self.assertEqual(self.doc()["state"]["current_command_id"], "cmd-pend")

    def test_reserva_com_numeros_estranhos_no_estado_nao_derruba(self):
        self.boot_antigo(valve_open=False, valve_pending=True, current_command_id="cmd-pend",
                         reserved_epoch="ontem", reservation_expires_epoch=None)
        r = self.chama(kind="heartbeat")
        self.assertIs(r["ok"], True)
        self.assertIs(self.doc()["state"]["valve_pending"], True)


class BirthPerdidoOta(Base):
    def ota(self, **campos):
        st = {"status": "rebooting", "awaiting_reboot": True, "in_progress": True,
              "target_version": "5.35.3", "previous_version": "5.35.1", "origin_boot_id": "BOOT-A",
              "last_command_id": "ota-1", "started_epoch": AGORA - 100, "expires_epoch": AGORA + 200}
        st.update(campos)
        self.boot_antigo(valve_open=False, current_command_id=None)
        self.doc()["ota_status"] = st

    def test_heartbeat_do_boot_novo_em_observacao_vira_verificando(self):
        self.ota()
        r = self.chama(kind="heartbeat", fw="5.35.3", ota_pending_verify=True)
        self.assertEqual(r["ota_verification"], "verifying")
        self.assertEqual(self.doc()["ota_status"]["status"], "verifying")
        self.assertEqual(self.doc()["ota_status"]["verifying_boot_id"], "BOOT-B")
        self.assertIs(self.doc()["ota_status"]["awaiting_reboot"], False)

    def test_depois_o_mesmo_boot_confirma(self):
        self.ota()
        self.chama(kind="heartbeat", fw="5.35.3", ota_pending_verify=True)
        r = self.chama(kind="heartbeat", fw="5.35.3", ota_pending_verify=False, uptime_ms=140000)
        self.assertEqual(r["ota_verification"], "verified_online")
        self.assertEqual(self.doc()["ota_status"]["status"], "verified_online")
        hist = self.db.docs[f"devices/{DEV}/history/ota-boot-ota-1"]
        self.assertEqual(hist["result"], "success")

    def test_heartbeat_do_boot_novo_ja_aprovado_confirma_direto(self):
        self.ota()
        r = self.chama(kind="heartbeat", fw="5.35.3", ota_pending_verify=False)
        self.assertEqual(r["ota_verification"], "verified_online")
        self.assertEqual(self.doc()["ota_status"]["verified_boot_id"], "BOOT-B")

    def test_heartbeat_do_boot_novo_na_versao_antiga_registra_rollback(self):
        self.ota()
        r = self.chama(kind="heartbeat", fw="5.35.1")
        self.assertEqual(r["ota_verification"], "rolled_back")
        self.assertEqual(self.doc()["ota_status"]["status"], "rolled_back")
        hist = self.db.docs[f"devices/{DEV}/history/ota-boot-ota-1"]
        self.assertEqual(hist["reason"], "ota_rollback")

    def test_heartbeat_do_mesmo_boot_antes_de_reiniciar_nao_avalia_o_ota(self):
        self.ota(status="started", awaiting_reboot=False)
        r = self.chama(kind="heartbeat", boot_id="BOOT-A", boot_count=20, session_seq=5, fw="5.35.1")
        self.assertIsNone(r["ota_verification"])
        self.assertEqual(self.doc()["ota_status"]["status"], "started")

    def test_sem_ota_em_andamento_o_heartbeat_do_boot_novo_nao_cria_ota_status(self):
        self.boot_antigo(valve_open=False, current_command_id=None)
        r = self.chama(kind="heartbeat")
        self.assertIsNone(r["ota_verification"])
        self.assertNotIn("ota_status", self.doc())

    def test_controle_birth_continua_avaliando_o_ota(self):
        self.ota()
        r = self.chama(kind="birth", fw="5.35.3", ota_pending_verify=True)
        self.assertEqual(r["ota_verification"], "verifying")
        r = self.chama(kind="birth", boot_id="BOOT-C", boot_count=22, fw="5.35.1")
        self.assertEqual(r["ota_verification"], "rolled_back")

    def test_birth_de_reconexao_no_mesmo_boot_nao_vira_rollback(self):
        self.ota(status="started", awaiting_reboot=False)
        r = self.chama(kind="birth", boot_id="BOOT-A", boot_count=20, session_seq=6, fw="5.35.1")
        self.assertIsNone(r["ota_verification"])
        self.assertIn("ota_birth_same_boot_skipped_evaluation", self.nomes("INFO"))


# ---------------------------------------------------------------------------------------------
# INPUT-TYPES-01
# ---------------------------------------------------------------------------------------------
class EntradaDaEstacao(Base):
    def test_contador_infinito_nao_derruba_e_fica_de_fora(self):
        self.cadastra()
        r = self.chama(boot_count=float("inf"))
        self.assertIs(r["ok"], True)
        self.assertNotIn("boot_count", self.doc()["connection"])

    def test_numeros_que_nao_servem_ficam_de_fora(self):
        for ruim in (float("nan"), float("-inf"), -1, 1e300, 2 ** 70, True, "21", [21], {"n": 21}):
            with self.subTest(valor=repr(ruim)):
                _dev, conn = PR._normalize_presence(
                    evento(boot_count=ruim, session_seq=ruim, uptime_ms=ruim, epoch=ruim), DEV)
                for campo in ("boot_count", "session_seq", "uptime_ms", "device_epoch"):
                    self.assertNotIn(campo, conn)

    def test_numeros_bons_entram_como_inteiro(self):
        _dev, conn = PR._normalize_presence(evento(boot_count=21.0, uptime_ms=40000.9, epoch=AGORA), DEV)
        self.assertEqual((conn["boot_count"], conn["uptime_ms"], conn["device_epoch"]), (21, 40000, AGORA))
        self.assertIs(type(conn["boot_count"]), int)

    def test_texto_que_veio_como_objeto_fica_de_fora(self):
        _dev, conn = PR._normalize_presence(
            evento(fw={"a": 1}, part=["app0"], ip={"x": "y"}, boot_id=[1, 2], reset_reason=True), DEV)
        for campo in ("fw", "part", "ip", "boot_id", "reset_reason"):
            self.assertNotIn(campo, conn)

    def test_textos_sao_cortados(self):
        _dev, conn = PR._normalize_presence(
            evento(fw="f" * 500, part="p" * 500, ip="1" * 500, boot_id="b" * 500, reset_reason="r" * 500,
                   kind="K" * 500), DEV)
        self.assertEqual([len(conn[c]) for c in ("fw", "part", "ip", "boot_id", "reset_reason", "kind")],
                         [32, 16, 45, 32, 32, 24])
        self.assertEqual(conn["kind"], "k" * 24)

    def test_tipo_ausente_ou_estranho_vira_evt(self):
        for ruim in (None, "", "   ", {"a": 1}, ["birth"], True):
            with self.subTest(valor=repr(ruim)):
                _dev, conn = PR._normalize_presence(evento(kind=ruim), DEV)
                self.assertEqual(conn["kind"], "evt")

    def test_estado_invalido_e_cortado_na_resposta_e_no_log(self):
        self.cadastra()
        r = self.chama(state="x" * 5000)
        self.assertIs(r["ok"], False)
        self.assertLess(len(r["error"]), 120)
        erro = [f for (_lv, n, f) in self.logs if n == "presence_validation_failed"][0]["error"]
        self.assertLess(len(erro), 120)
        self.assertEqual(self.doc(), {"owner_uid": "dono-de-teste"})

    def test_estado_que_nao_e_texto_e_recusado(self):
        for ruim in (1, True, ["online"], {"state": "online"}, None):
            with self.subTest(valor=repr(ruim)):
                with self.assertRaises(ValueError):
                    PR._normalize_presence(evento(state=ruim), DEV)

    def test_estado_aceita_maiusculas_e_espacos(self):
        _dev, conn = PR._normalize_presence(evento(state="  ONLINE "), DEV)
        self.assertEqual(conn["state"], "online")

    def test_sinal_de_observacao_so_aceita_booleano(self):
        for ruim in ("true", 1, 0, None, [True]):
            _dev, conn = PR._normalize_presence(evento(ota_pending_verify=ruim), DEV)
            self.assertNotIn("ota_pending_verify", conn)
        _dev, conn = PR._normalize_presence(evento(ota_pending_verify=False), DEV)
        self.assertIs(conn["ota_pending_verify"], False)

    def test_estado_gravado_com_tipos_estranhos_nao_derruba_a_ordem(self):
        self.cadastra(online=True, connection={"state": "online", "boot_id": "BOOT-A", "boot_count": "vinte",
                                               "session_seq": None, "uptime_ms": [1], "device_epoch": "x"})
        r = self.chama(kind="heartbeat")
        self.assertIs(r["ok"], True)


# ---------------------------------------------------------------------------------------------
# CFG-INT-01
# ---------------------------------------------------------------------------------------------
def _carrega_com_ambiente(**env):
    """Carrega uma copia nova do modulo com as variaveis pedidas; devolve (modulo, linhas de log)."""
    antigo = {k: os.environ.get(k) for k in env}
    os.environ.update({k: v for k, v in env.items() if v is not None})
    saida = io.StringIO()
    try:
        spec = importlib.util.spec_from_file_location("presence_v530_cfg", H.spec.origin)
        mod = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(saida):
            spec.loader.exec_module(mod)
    finally:
        for k, v in antigo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    linhas = [json.loads(ln) for ln in saida.getvalue().splitlines() if ln.strip().startswith("{")]
    return mod, linhas


class VariaveisDeAmbiente(unittest.TestCase):
    def test_sem_variavel_vale_o_padrao_em_silencio(self):
        mod, linhas = _carrega_com_ambiente()
        self.assertEqual((mod.OTA_LOCK_TTL_SECONDS, mod.COMMAND_TTL_SECONDS, mod.MAX_CLOCK_SKEW_SEC),
                         (300, 120, 120))
        self.assertEqual(linhas, [])

    def test_valor_invalido_carrega_com_o_padrao_e_avisa_so_o_nome(self):
        mod, linhas = _carrega_com_ambiente(OTA_LOCK_TTL_SECONDS="trezentos", COMMAND_TTL_SECONDS="12.5",
                                            MAX_CLOCK_SKEW_SEC="1e3")
        self.assertEqual((mod.OTA_LOCK_TTL_SECONDS, mod.COMMAND_TTL_SECONDS, mod.MAX_CLOCK_SKEW_SEC),
                         (300, 120, 120))
        avisos = [ln for ln in linhas if ln["event_name"] == "config_env_invalid"]
        self.assertEqual(sorted(a["name"] for a in avisos),
                         ["COMMAND_TTL_SECONDS", "MAX_CLOCK_SKEW_SEC", "OTA_LOCK_TTL_SECONDS"])
        self.assertTrue(all(a["level"] == "WARN" for a in avisos))
        self.assertNotIn("trezentos", json.dumps(linhas))

    def test_valor_fora_da_faixa_volta_ao_padrao(self):
        mod, linhas = _carrega_com_ambiente(OTA_LOCK_TTL_SECONDS="5", COMMAND_TTL_SECONDS="999999",
                                            MAX_CLOCK_SKEW_SEC="-1")
        self.assertEqual((mod.OTA_LOCK_TTL_SECONDS, mod.COMMAND_TTL_SECONDS, mod.MAX_CLOCK_SKEW_SEC),
                         (300, 120, 120))
        self.assertEqual(len([ln for ln in linhas if ln.get("problem") == "out_of_range"]), 3)

    def test_valor_bom_e_usado(self):
        mod, linhas = _carrega_com_ambiente(OTA_LOCK_TTL_SECONDS=" 600 ", COMMAND_TTL_SECONDS="90",
                                            MAX_CLOCK_SKEW_SEC="0")
        self.assertEqual((mod.OTA_LOCK_TTL_SECONDS, mod.COMMAND_TTL_SECONDS, mod.MAX_CLOCK_SKEW_SEC),
                         (600, 90, 0))
        self.assertEqual(linhas, [])

    def test_variavel_vazia_vale_o_padrao_em_silencio(self):
        mod, linhas = _carrega_com_ambiente(OTA_LOCK_TTL_SECONDS="", COMMAND_TTL_SECONDS="   ")
        self.assertEqual((mod.OTA_LOCK_TTL_SECONDS, mod.COMMAND_TTL_SECONDS), (300, 120))
        self.assertEqual(linhas, [])

    def test_versao_no_log_e_no_cabecalho(self):
        with open(H.spec.origin, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn('"fw_backend": "v5.31.0"', src)  # sobe a cada release
        self.assertIn("VERSAO: v5.31.0", src)
        self.assertNotRegex(src, r"=\s*int\(os\.getenv\(")


# ---------------------------------------------------------------------------------------------
# TA-64: origem confiavel
# ---------------------------------------------------------------------------------------------
class OrigemConfiavel(Base):
    def recusa(self, ev, motivo):
        r = PR.lambda_handler(ev, H._Ctx())
        self.assertEqual(r, {"ok": False, "error": motivo})
        self.assertEqual(self.db.leituras, [])
        self.assertIn("presence_untrusted_origin_blocked", self.nomes("ERROR"))

    def test_evento_que_nao_e_objeto(self):
        self.recusa("texto", "invalid_event_envelope")
        self.recusa([evento()], "invalid_event_envelope")

    def test_sem_o_id_posto_pela_regra_do_iot(self):
        self.recusa(evento(topic_device_id=...), "missing_trusted_topic_device_id")
        self.recusa(evento(topic_device_id="   "), "missing_trusted_topic_device_id")
        self.recusa(evento(topic_device_id=123), "missing_trusted_topic_device_id")

    def test_id_com_formato_invalido(self):
        self.recusa(evento(topic_device_id="a/b", mqtt_topic=..., device_id=...), "invalid_device_id_format")
        self.recusa(evento(topic_device_id="x" * 121, mqtt_topic=..., device_id=...), "invalid_device_id_format")

    def test_topico_de_outra_estacao(self):
        self.recusa(evento(mqtt_topic=f"agrosmart/v5/{NOVA}/presence"), "mqtt_topic_mismatch")
        self.recusa(evento(mqtt_topic=f"agrosmart/v5/{DEV}/ack"), "mqtt_topic_mismatch")
        self.recusa(evento(mqtt_topic=""), "invalid_mqtt_topic")
        self.recusa(evento(mqtt_topic=7), "invalid_mqtt_topic")

    def test_id_do_corpo_diferente_do_topico(self):
        self.recusa(evento(device_id=NOVA), "device_id_topic_mismatch")
        self.recusa(evento(device_id=5), "device_id_topic_mismatch")

    def test_sem_topico_e_sem_id_no_corpo_ainda_vale_o_da_regra(self):
        self.cadastra()
        r = PR.lambda_handler(evento(mqtt_topic=..., device_id=...), H._Ctx())
        self.assertIs(r["ok"], True)
        self.assertEqual(r["device_id"], DEV)

    def test_envelope_alternativo_nao_e_aceito(self):
        self.recusa({"message": evento()}, "missing_trusted_topic_device_id")
        self.recusa({"payload": json.dumps(evento())}, "missing_trusted_topic_device_id")


# ---------------------------------------------------------------------------------------------
# TA-64: ordem das sessoes, visao do convidado e gravacao
# ---------------------------------------------------------------------------------------------
class OrdemEGravacao(Base):
    def online(self, **conn):
        c = {"state": "online", "kind": "birth", "boot_id": "BOOT-B", "boot_count": 21, "session_seq": 3,
             "fw": "5.35.1", "lastConnectAt": "t-conexao", "device_epoch": AGORA - 50}
        c.update(conn)
        return self.cadastra(online=True, connection=c)

    def test_sessao_mais_antiga_do_mesmo_boot_e_descartada(self):
        self.online()
        r = self.chama(state="offline", kind="lwt", session_seq=2)
        self.assertIs(r["stale_presence_ignored"], True)
        self.assertIs(self.doc()["online"], True)
        self.assertIn("stale_presence_ignored", self.nomes("WARN"))

    def test_offline_da_sessao_atual_e_aceito(self):
        self.online()
        r = self.chama(state="offline", kind="lwt", session_seq=3)
        self.assertIs(r["stale_presence_ignored"], False)
        self.assertIs(self.doc()["online"], False)
        self.assertEqual(self.doc()["connection_state"], "offline")
        self.assertNotIn("last_seen_at", self.doc())

    def test_online_repetido_de_sessao_ja_encerrada_nao_ressuscita(self):
        self.online()
        self.chama(state="offline", kind="lwt", session_seq=3)
        r = self.chama(kind="heartbeat", session_seq=3)
        self.assertIs(r["stale_presence_ignored"], True)
        self.assertIs(self.doc()["online"], False)

    def test_sessao_nova_do_mesmo_boot_volta_a_ficar_online(self):
        self.online()
        self.chama(state="offline", kind="lwt", session_seq=3)
        r = self.chama(kind="birth", session_seq=4)
        self.assertIs(r["stale_presence_ignored"], False)
        self.assertIs(self.doc()["online"], True)

    def test_heartbeat_da_mesma_sessao_preserva_o_horario_da_conexao(self):
        self.online()
        self.chama(kind="heartbeat", session_seq=3)
        self.assertEqual(self.doc()["connection"]["lastConnectAt"], "t-conexao")
        self.assertIn("last_seen_at", self.doc())

    def test_contador_menor_com_relogio_em_dia_e_boot_novo_e_aceito_como_memoria_apagada(self):
        self.online(boot_count=50)
        r = self.chama(kind="birth", boot_id="BOOT-NVS", boot_count=1, epoch=AGORA)
        self.assertIs(r["stale_presence_ignored"], False)
        self.assertEqual(self.doc()["connection"]["boot_count"], 1)
        self.assertIn("boot_count_reset_accepted", self.nomes("INFO"))

    def test_contador_menor_com_relogio_fora_e_descartado(self):
        self.online(boot_count=50)
        r = self.chama(kind="birth", boot_id="BOOT-NVS", boot_count=1, epoch=AGORA - 5000)
        self.assertIs(r["stale_presence_ignored"], True)

    def test_lwt_antigo_sem_numero_de_sessao_e_descartado_pelo_tempo_ligado(self):
        self.online(session_seq=None, uptime_ms=90000)
        r = self.chama(state="offline", kind="lwt", session_seq=..., uptime_ms=10000)
        self.assertIs(r["stale_presence_ignored"], True)

    def test_visao_do_convidado_nao_recebe_ip_nem_identificadores(self):
        self.online()
        self.db.docs[f"devices/{DEV}/demo_view/current"] = {"online": False}
        self.chama(kind="heartbeat", session_seq=3, ip="127.0.0.1")
        visao = self.db.docs[f"devices/{DEV}/demo_view/current"]
        self.assertIs(visao["online"], True)
        self.assertEqual(sorted(k for k in visao["connection"] if k != "updatedAt"),
                         ["boot_count", "fw", "kind", "part", "state"])
        self.assertEqual(self.doc()["connection"]["ip"], "127.0.0.1")

    def test_visao_do_convidado_nao_e_criada_se_nao_existe(self):
        self.online()
        self.chama(kind="heartbeat", session_seq=3)
        self.assertNotIn(f"devices/{DEV}/demo_view/current", self.db.docs)

    def test_log_de_sucesso_nao_leva_ip_nem_boot_id(self):
        self.online()
        self.chama(kind="heartbeat", session_seq=3, ip="127.0.0.1")
        campos = [f for (_lv, n, f) in self.logs if n == "presence_updated_transactional"][0]
        self.assertNotIn("ip", campos)
        self.assertNotIn("boot_id", campos)

    def test_erro_inesperado_sobe_para_a_aws_repetir(self):
        self.online()
        PR._get_firestore_client = lambda: (_ for _ in ()).throw(RuntimeError("fora"))
        with self.assertRaises(RuntimeError):
            self.chama(kind="heartbeat")
        self.assertIn("presence_handler_failed", self.nomes("ERROR"))


# ---------------------------------------------------------------------------------------------
# Aquecimento (usado pelo script de deploy)
# ---------------------------------------------------------------------------------------------
class Aquecimento(Base):
    def test_aquecimento_responde_sem_ler_nem_gravar(self):
        r = PR.lambda_handler({"agrosmart_warmup": True}, H._Ctx())
        self.assertEqual((r["warmup"], r["firestore"], r["version"]), ("ok", "ok", "5.31.0"))
        self.assertEqual((self.db.leituras, self.db.gravacoes, self.logs), ([], [], []))

    def test_aquecimento_nunca_falha_mesmo_sem_firestore(self):
        PR._get_firestore_client = lambda: (_ for _ in ()).throw(RuntimeError("fora"))
        r = PR.lambda_handler({"agrosmart_warmup": True}, H._Ctx())
        self.assertEqual((r["warmup"], r["firestore"]), ("ok", "erro:RuntimeError"))

    def test_estacao_nao_consegue_usar_o_aquecimento_para_pular_a_gravacao(self):
        self.cadastra()
        r = PR.lambda_handler(evento(agrosmart_warmup=True), H._Ctx())
        self.assertNotIn("warmup", r)
        self.assertIs(r["ok"], True)
        self.assertIs(self.doc()["online"], True)

    def test_so_o_booleano_verdadeiro_no_nivel_mais_alto_aquece(self):
        for ev in ({"agrosmart_warmup": "true"}, {"agrosmart_warmup": 1}, {"body": '{"agrosmart_warmup": true}'}):
            r = PR.lambda_handler(ev, H._Ctx())
            self.assertEqual(r, {"ok": False, "error": "missing_trusted_topic_device_id"})


if __name__ == "__main__":
    unittest.main(verbosity=1)
