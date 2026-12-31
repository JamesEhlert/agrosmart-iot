"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da AckToFirestore v5.38.0
(auditoria das Lambdas de 23/12/2026):
- WATER-NOTOPEN-01: LIGAR recusado pela estação antes de abrir a válvula não conta água;
- TA-62: contrato firmware x nuvem. Todo `enqueueAck(..., "failed", "on" | actionLocal | nullptr, ...)`
  do firmware (recusa antes de abrir) precisa ser tratado como "não abriu" pela Lambda;
- DEV-GHOST-01: confirmação de estação sem cadastro não cria documento nenhum;
- ACK-STATUS-UNKNOWN-01: status desconhecido não é gravado por cima de `pending`;
- ACK-COLLISION-LOOP-01: mesmo `event_id` com outro conteúdo não lança exceção e recebe recibo;
- INPUT-TYPES-01: tipo e tamanho dos campos de texto, do horário e dos identificadores.
Reaproveita o Firestore falso de test_agua_ack_v536.py.
Rodar (da raiz do repositorio): python -B backend/tests/test_ack_robustez_v538.py
"""
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_agua_ack_v536 as base  # noqa: E402  (carrega a Lambda com os stubs)

AK = base.AK
DEV = base.DEV
BOOT = base.BOOT
T0 = base.T0

# (motivo, erro) que o firmware envia quando recusa um LIGAR antes de abrir a válvula.
RECUSAS_ANTES_DE_ABRIR = [
    ("command_expired", "ttl_exceeded"),
    ("superseded_by_off", "older_than_last_off"),
    ("valve_cooldown", "retry_after_s=12"),
    ("rate_limited", "retry_after_s=30"),
    ("clock_or_ttl_invalid", "valid_clock_and_ttl_required"),
    ("unknown_action", "unsupported_action"),
    ("invalid_payload", "missing_action"),
    ("rain_interlock", "raining_now"),
    ("ota_in_progress", "ota_busy"),
]


def _firmware_src() -> Path:
    """Pasta `src` do firmware da estação nos dois layouts (privado: firmware/src; público: firmware/station/src)."""
    aqui = Path(__file__).resolve()
    for raiz in aqui.parents:
        for rel in ("firmware/src", "firmware/station/src"):
            cand = raiz / rel
            if (cand / "core" / "command_parser.cpp").is_file():
                return cand
    raise FileNotFoundError("firmware da estacao nao encontrado (firmware/src ou firmware/station/src)")


_CALL_RE = re.compile(r"enqueueAck\(\s*([^;]*?)\)\s*;", re.S)
_WHY_RE = re.compile(r"const\s+char\*\s+why\s*=\s*[^;]*?\?\s*\"([a-z_0-9]+)\"\s*:\s*\"([a-z_0-9]+)\"\s*;")


def _split_args(texto: str):
    """Separa os argumentos de uma chamada C++ simples (sem vírgula dentro de texto ou de parênteses aninhados)."""
    args, nivel, atual, em_texto = [], 0, "", False
    for ch in texto:
        if ch == '"':
            em_texto = not em_texto
        if not em_texto:
            if ch == "(":
                nivel += 1
            elif ch == ")":
                nivel -= 1
            elif ch == "," and nivel == 0:
                args.append(atual.strip())
                atual = ""
                continue
        atual += ch
    if atual.strip():
        args.append(atual.strip())
    return args


def recusas_do_firmware():
    """Lê do firmware todos os `failed` de LIGAR mandados antes de a válvula abrir.

    Devolve [(arquivo:linha, motivo, erro)]. Argumento que não é texto fixo precisa ser `why` (com o
    ternário de dois textos logo acima) ou `wait` (`retry_after_s=N`); qualquer outra coisa reprova o
    teste, para a lista não ficar desatualizada em silêncio.
    """
    src = _firmware_src()
    achados = []
    for arq in (src / "core" / "command_parser.cpp", src / "services" / "local_controls.cpp"):
        texto = arq.read_text(encoding="utf-8")
        for m in _CALL_RE.finditer(texto):
            args = _split_args(m.group(1))
            if len(args) < 6 or args[1] != '"failed"':
                continue
            acao = args[2]
            if acao not in ('"on"', "actionLocal", "nullptr"):
                continue  # "off" = falha DEPOIS de abrir; "ota"/"config" não são rega
            if args[0] == '"overflow-cmd"':
                continue  # diagnóstico da estação, não é um comando de rega
            linha = texto.count("\n", 0, m.start()) + 1
            onde = f"{arq.name}:{linha}"
            motivo_arg, erro_arg = args[4], args[5]
            if motivo_arg.startswith('"'):
                motivos = [motivo_arg.strip('"')]
            elif motivo_arg == "why":
                antes = texto[max(0, m.start() - 900):m.start()]
                tern = _WHY_RE.findall(antes)
                if not tern:
                    raise AssertionError(f"{onde}: nao achei os textos de `why`; atualize o teste TA-62")
                motivos = list(tern[-1])
            else:
                raise AssertionError(f"{onde}: motivo `{motivo_arg}` nao reconhecido; atualize o teste TA-62")
            if erro_arg.startswith('"'):
                erro = erro_arg.strip('"')
            elif erro_arg == "wait":
                erro = "retry_after_s=7"
            else:
                raise AssertionError(f"{onde}: erro `{erro_arg}` nao reconhecido; atualize o teste TA-62")
            for motivo in motivos:
                achados.append((onde, motivo, erro))
    return achados


class ContratoFirmwareTests(unittest.TestCase):
    """TA-62: a Lambda conhece todas as recusas de LIGAR que o firmware manda antes de abrir a válvula."""

    def test_firmware_tem_as_recusas_esperadas(self):
        pares = {(m, e) for _, m, e in recusas_do_firmware()}
        self.assertGreaterEqual(len(pares), 15, pares)
        for par in [("command_expired", "ttl_exceeded"), ("superseded_by_off", "older_than_last_off"),
                    ("valve_cooldown", "retry_after_s=7"), ("rate_limited", "retry_after_s=7"),
                    ("clock_or_ttl_invalid", "valid_clock_and_ttl_required")]:
            self.assertIn(par, pares)

    def test_toda_recusa_do_firmware_e_nao_abriu(self):
        faltando = [
            f"{onde}: ({motivo}, {erro})"
            for onde, motivo, erro in recusas_do_firmware()
            if not AK._water_refused_before_opening(motivo, erro)
        ]
        self.assertEqual(faltando, [], "recusa do firmware que a AckToFirestore contaria como rega")


class HelperTests(unittest.TestCase):
    def calc(self, **kw):
        cfg = {"flow_lpm": 6.2, "calibration_id": base.CAL, "uncertainty_pct": 10, "provisional": False}
        dados = dict(status="failed", final_reason="valve_cooldown", error_value="retry_after_s=12",
                     water_start=None, terminal_ts=T0, terminal_boot=BOOT, station_open_s=None,
                     requested_duration=300, water_cfg=cfg, origin_class="manual")
        dados.update(kw)
        return AK._water_compute(**dados)

    def test_recusas_antes_de_abrir(self):
        for motivo, erro in RECUSAS_ANTES_DE_ABRIR:
            b = self.calc(final_reason=motivo, error_value=erro)
            self.assertEqual((b["valve_open_s"], b["duration_source"], b["liters_est"]), (0, "not_opened", 0.0),
                             (motivo, erro))
            self.assertIsNone(AK._water_daily_increment(b, base.gcf), (motivo, erro))

    def test_falha_depois_de_abrir_continua_desconhecida(self):
        # reset no meio da rega: o firmware manda a falha com ação "off" e estes textos
        b = self.calc(final_reason="execution_unknown_after_reset", error_value="legacy_recovery_no_terminal")
        self.assertEqual((b["valve_open_s"], b["duration_source"]), (None, "unknown"))
        self.assertIsNotNone(AK._water_daily_increment(b, base.gcf))

    def test_com_inicio_registrado_nunca_e_nao_abriu(self):
        b = self.calc(water_start={"station_ts": T0 - 40, "boot_id": BOOT})
        self.assertEqual((b["valve_open_s"], b["duration_source"]), (40, "station_clock"))

    def test_campo_de_texto(self):
        self.assertEqual(AK._clean_text_field("  ok  ", 200, "reason"), "ok")
        self.assertEqual(AK._clean_text_field(123, 200, "reason"), "123")
        self.assertEqual(AK._clean_text_field(1.5, 200, "reason"), "1.5")
        self.assertIsNone(AK._clean_text_field(True, 200, "reason"))
        self.assertIsNone(AK._clean_text_field({"a": 1}, 200, "reason"))
        self.assertIsNone(AK._clean_text_field(["a"], 200, "reason"))
        self.assertIsNone(AK._clean_text_field("   ", 200, "reason"))
        self.assertEqual(len(AK._clean_text_field("x" * 50000, 200, "reason")), 200)

    def test_identificador_de_comando(self):
        # o que a SendCommand aceita do cliente (`^[A-Za-z0-9:_-]{1,47}$`) continua valendo aqui
        for bom in ("cmd-1", "loc-9BC9FA5D07A6B5B2-18-off", "sched-abc_123", "overflow-cmd", "a", "A1.b:c",
                    "-x", "_x", ":x", "x" * 120):
            self.assertTrue(AK._valid_command_id(bom), bom)
        for ruim in ("", ".", "..", "__name__", "____", "a/b", "a b", "a\n", "x" * 121, None, 5):
            self.assertFalse(AK._valid_command_id(ruim), ruim)


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.db = base._Db()
        self.receipts = []
        self.logs = []
        self._orig = (AK._get_firestore, AK._receipt, AK._log)
        AK._get_firestore = lambda: self.db
        AK._receipt = lambda *a, **k: self.receipts.append(a)
        log_orig = AK._log

        def _log(level, event_name, **fields):
            self.logs.append((level, event_name, fields))
            return log_orig(level, event_name, **fields)
        AK._log = _log
        self.db.docs[f"devices/{DEV}"] = {
            "owner_uid": "owner-uid-1",
            "settings": {"timezone_offset": -3},
            "connection": {"boot_id": BOOT, "session_seq": 3},
            "water_config": {"flow_lpm": 6.2, "calibration_id": base.CAL, "uncertainty_pct": 10},
        }

    def tearDown(self):
        AK._get_firestore, AK._receipt, AK._log = self._orig

    def cmd_doc(self, cmd, **extra):
        d = {"requested_action": "on", "requested_duration": 300, "origin": "manual", "status": "pending",
             "created_epoch": T0 - 2, "requested_by": {"user_id": "u", "kind": "owner"}}
        d.update(extra)
        self.db.docs[f"devices/{DEV}/commands/{cmd}"] = d

    def cmd(self, cmd):
        return self.db.docs[f"devices/{DEV}/commands/{cmd}"]

    def agua_do_dia(self):
        return {k: v for k, v in self.db.docs.items() if "/water_daily/" in k}

    def eventos(self, nome):
        return [f for _, n, f in self.logs if n == nome]

    # ---------------- WATER-NOTOPEN-01 ----------------
    def test_ligar_recusado_sem_started_nao_conta_agua(self):
        for i, (motivo, erro) in enumerate(RECUSAS_ANTES_DE_ABRIR):
            cmd = f"cmd-recusa-{i}"
            self.cmd_doc(cmd)
            r = AK.lambda_handler(base._terminal(cmd, ts=T0, status="failed", reason=motivo, error=erro,
                                                 action="on", evt=f"{i:032x}"), base._Ctx())
            self.assertTrue(r.get("ok"), (motivo, r))
            w = self.cmd(cmd)["water"]
            self.assertEqual((w["valve_open_s"], w["duration_source"], w["liters_est"]), (0, "not_opened", 0.0),
                             (motivo, erro))
        self.assertEqual(self.agua_do_dia(), {}, "rega que nao abriu nao entra no total do dia")
        self.assertEqual(len(self.receipts), len(RECUSAS_ANTES_DE_ABRIR))

    def test_reset_no_meio_da_rega_continua_contando_sem_litros(self):
        self.cmd_doc("cmd-reset")
        AK.lambda_handler(base._terminal("cmd-reset", ts=T0, status="failed",
                                         reason="execution_unknown_after_reset",
                                         error="legacy_recovery_no_terminal", action="off"), base._Ctx())
        self.assertEqual(self.cmd("cmd-reset")["water"]["duration_source"], "unknown")
        dias = list(self.agua_do_dia().values())
        self.assertEqual(len(dias), 1)
        self.assertEqual((dias[0]["irrigations"], dias[0]["irrigations_without_liters"]), (1, 1))

    # ---------------- DEV-GHOST-01 ----------------
    def test_estacao_sem_cadastro_nao_ganha_documento(self):
        self.db.docs.clear()
        duravel = base._terminal("loc-9BC9FA5D07A6B5B2-18-off", status="done", reason="local_button_off")
        r = AK.lambda_handler(duravel, base._Ctx())
        self.assertEqual(r, {"ok": False, "error": "unknown_device"})
        self.assertEqual(self.db.docs, {}, "nenhum documento pode ser criado para estacao desconhecida")
        self.assertEqual([x[3] for x in self.receipts], ["conflict_recorded"], "o evento sai da fila da estacao")
        self.assertEqual(len(self.eventos("ack_unknown_device_ignored")), 1)

    def test_estacao_sem_cadastro_started_sem_recibo(self):
        self.db.docs.clear()
        r = AK.lambda_handler(base._started("cmd-fantasma-1"), base._Ctx())
        self.assertEqual(r, {"ok": False, "error": "unknown_device"})
        self.assertEqual(self.db.docs, {})
        self.assertEqual(self.receipts, [])

    # ---------------- ACK-STATUS-UNKNOWN-01 ----------------
    def test_status_desconhecido_nao_grava(self):
        self.cmd_doc("cmd-novo-status")
        antes = dict(self.cmd("cmd-novo-status"))
        a = base._started("cmd-novo-status")
        a["status"] = "progress"
        r = AK.lambda_handler(a, base._Ctx())
        self.assertEqual(r, {"ok": False, "error": "unknown_status"})
        self.assertEqual(self.cmd("cmd-novo-status"), antes)
        self.assertNotIn(f"devices/{DEV}/history/cmd-cmd-novo-status", self.db.docs)
        self.assertEqual(len(self.eventos("ack_unknown_status_ignored")), 1)

    def test_error_continua_valendo_como_failed(self):
        self.cmd_doc("cmd-erro", requested_action="config", requested_duration=0)
        a = base._started("cmd-erro")
        a.update(status="error", action="config", reason="nvs_write_error")
        self.assertTrue(AK.lambda_handler(a, base._Ctx()).get("ok"))
        self.assertEqual(self.cmd("cmd-erro")["status"], "failed")

    # ---------------- ACK-COLLISION-LOOP-01 ----------------
    def test_mesmo_event_id_com_outro_conteudo_nao_lanca(self):
        self.cmd_doc("cmd-col")
        AK.lambda_handler(base._started("cmd-col"), base._Ctx())
        self.assertTrue(AK.lambda_handler(base._terminal("cmd-col"), base._Ctx()).get("ok"))
        caminho_evt = f"devices/{DEV}/ack_events/0123456789abcdef0123456789abcdef"
        evento_antes = dict(self.db.docs[caminho_evt])
        comando_antes = dict(self.cmd("cmd-col"))
        agua_antes = {k: dict(v) for k, v in self.agua_do_dia().items()}
        outro = base._terminal("cmd-col", ts=T0 + 999, status="failed", reason="outro_conteudo")
        r = AK.lambda_handler(outro, base._Ctx())  # antes da 5.38.0: ValueError em toda tentativa
        self.assertTrue(r.get("ok"), r)
        self.assertTrue(r.get("terminal_conflict_ignored"))
        self.assertEqual(self.db.docs[caminho_evt], evento_antes)
        self.assertEqual(self.cmd("cmd-col"), comando_antes)
        self.assertEqual(self.agua_do_dia(), agua_antes)
        self.assertEqual([x[3] for x in self.receipts], ["committed", "conflict_recorded"])
        self.assertEqual(len(self.eventos("ack_event_id_collision")), 1)

    def test_repeticao_identica_continua_duplicate(self):
        self.cmd_doc("cmd-dup")
        AK.lambda_handler(base._started("cmd-dup"), base._Ctx())
        for _ in range(3):
            self.assertTrue(AK.lambda_handler(base._terminal("cmd-dup"), base._Ctx()).get("ok"))
        self.assertEqual([x[3] for x in self.receipts], ["committed", "duplicate", "duplicate"])
        self.assertEqual(self.eventos("ack_event_id_collision"), [])
        self.assertEqual(list(self.agua_do_dia().values())[0]["irrigations"], 1)

    # ---------------- INPUT-TYPES-01 ----------------
    def test_reason_numerico_e_texto_gigante(self):
        self.cmd_doc("cmd-num", requested_action="config", requested_duration=0)
        a = base._started("cmd-num")
        a.update(status="failed", action="config", reason=123, error="x" * 50000)
        self.assertTrue(AK.lambda_handler(a, base._Ctx()).get("ok"))  # antes: AttributeError
        maior = max(len(str(v)) for v in self.cmd("cmd-num").values())
        self.assertLessEqual(maior, 600, "nenhum campo do comando guarda o texto gigante")
        self.assertIn("123", str(self.cmd("cmd-num")))

    def test_reason_objeto_e_descartado(self):
        self.cmd_doc("cmd-obj", requested_action="config", requested_duration=0)
        a = base._started("cmd-obj")
        a.update(status="failed", action="config", reason={"a": 1}, error=["x"], ts="ontem")
        self.assertTrue(AK.lambda_handler(a, base._Ctx()).get("ok"))
        self.assertNotIn("device_ts", self.cmd("cmd-obj"))
        campos = sorted(f["field"] for f in self.eventos("ack_text_field_discarded"))
        self.assertEqual(campos, ["error", "reason", "ts"])

    def test_horario_decimal_inteiro_e_aceito(self):
        self.cmd_doc("cmd-ts", requested_action="config", requested_duration=0)
        a = base._started("cmd-ts")
        a.update(status="done", action="config", ts=float(T0))
        self.assertTrue(AK.lambda_handler(a, base._Ctx()).get("ok"))
        self.assertEqual(self.cmd("cmd-ts")["device_ts"], T0)
        self.assertIs(type(self.cmd("cmd-ts")["device_ts"]), int)
        for ruim in (float("inf"), float("nan"), 1.5, True):
            self.cmd_doc("cmd-ts2", requested_action="config", requested_duration=0)
            b = base._started("cmd-ts2")
            b.update(status="done", action="config", ts=ruim)
            self.assertTrue(AK.lambda_handler(b, base._Ctx()).get("ok"), ruim)
            self.assertNotIn("device_ts", self.cmd("cmd-ts2"), ruim)

    def test_identificador_invalido_e_recusado(self):
        for ruim in (".", "..", "__name__", "a/b", "a b"):
            a = base._started("cmd-x")
            a["command_id"] = ruim
            self.assertEqual(AK.lambda_handler(a, base._Ctx()), {"ok": False, "error": "missing_or_invalid_fields"})
        self.assertEqual(sorted(self.db.docs), [f"devices/{DEV}"])

    def test_versao_no_cabecalho_e_no_log(self):
        with open(AK.__file__, encoding="utf-8") as fonte:
            texto = fonte.read()
        # A versão exata é cobrada pelo teste da versão mais nova; aqui só que cabeçalho e log dizem o mesmo.
        versao = re.search(r"^VERSAO: (v5\.\d+\.\d+)", texto, re.M).group(1)
        self.assertGreaterEqual(tuple(int(n) for n in versao[1:].split(".")), (5, 38, 0))
        self.assertIn(f'"fw_backend": "{versao}"', texto)


if __name__ == "__main__":
    unittest.main()
