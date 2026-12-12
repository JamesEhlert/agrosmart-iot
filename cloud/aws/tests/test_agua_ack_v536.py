"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da AckToFirestore v5.36.0
(WATER-02/03/05, docs/roadmap/consumo-de-agua.md): consumo de água estimado por rega.
- duração real pelo relógio da estação (`ts` do started e do terminal no mesmo boot_id);
- litros = vazão calibrada x duração; sem calibração ou sem duração confiável = None;
- total do dia (`water_daily`) idempotente: o mesmo ACK reenviado não soma de novo;
- dia no fuso da estação, pelo COMEÇO da rega; origem (agenda, manual, botão, emergência, convidado);
- campo futuro `valve_open_s` (FW-WATER-01) fora do fingerprint.
Rodar (da raiz do repositorio): python -B backend/tests/test_agua_ack_v536.py
"""
import importlib.util
import os
import sys
import types
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAMBDAS_DIR = "LambdasFuncs" if os.path.isdir(os.path.join(RAIZ, "LambdasFuncs")) else "lambdas"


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


class Increment:
    def __init__(self, v):
        self.v = v


class ArrayUnion:
    def __init__(self, values):
        self.values = list(values)


SERVER_TS = "<SERVER_TIMESTAMP>"
DELETE = "<DELETE_FIELD>"
_stub("boto3", client=lambda *a, **k: _Any(), resource=lambda *a, **k: _Any())
_stub("botocore")
_stub("botocore.config", Config=_Any)
_stub("botocore.exceptions", ClientError=type("ClientError", (Exception,), {}))
gcf = _stub("google.cloud.firestore", transactional=lambda f: f, DELETE_FIELD=DELETE, SERVER_TIMESTAMP=SERVER_TS,
            Increment=Increment, ArrayUnion=ArrayUnion)
gc = _stub("google.cloud", firestore=gcf)
_stub("google", cloud=gc)
fa_fs = _stub("firebase_admin.firestore", SERVER_TIMESTAMP=SERVER_TS, client=lambda: None)
_stub("firebase_admin.credentials", Certificate=_Any)
_stub("firebase_admin", _apps={}, firestore=fa_fs, credentials=sys.modules["firebase_admin.credentials"],
      initialize_app=lambda *a, **k: None)

spec = importlib.util.spec_from_file_location(
    "ack_v536", os.path.join(RAIZ, LAMBDAS_DIR + "/AgroSmart_V5_AckToFirestore/AgroSmart_V5_AckToFirestore.py"))
AK = importlib.util.module_from_spec(spec)
spec.loader.exec_module(AK)


# ------------------------------- Firestore falso -------------------------------
class _Snap:
    def __init__(self, ref, data):
        self.reference = ref
        self._d = data

    @property
    def exists(self):
        return self._d is not None

    def to_dict(self):
        return None if self._d is None else dict(self._d)


class _Ref:
    def __init__(self, db, path):
        self.db = db
        self.path = path

    def collection(self, name):
        return _Col(self.db, f"{self.path}/{name}")

    def get(self, transaction=None):
        return _Snap(self, self.db.docs.get(self.path))


class _Col:
    def __init__(self, db, path):
        self.db = db
        self.path = path

    def document(self, doc_id):
        return _Ref(self.db, f"{self.path}/{doc_id}")


def _merge(dst, src):
    for k, v in src.items():
        if v == DELETE:
            dst.pop(k, None)
        elif isinstance(v, Increment):
            dst[k] = round(dst.get(k, 0) + v.v, 6)
        elif isinstance(v, ArrayUnion):
            cur = list(dst.get(k, []))
            dst[k] = cur + [x for x in v.values if x not in cur]
        elif isinstance(v, dict):
            if not isinstance(dst.get(k), dict):
                dst[k] = {}
            _merge(dst[k], v)
        else:
            dst[k] = v


class _Tx:
    def __init__(self, db):
        self.db = db

    def get_all(self, refs):
        return [_Snap(r, self.db.docs.get(r.path)) for r in refs]

    def set(self, ref, data, merge=False):
        cur = self.db.docs.setdefault(ref.path, {}) if merge else {}
        _merge(cur, data)
        self.db.docs[ref.path] = cur

    def update(self, ref, data):
        self.set(ref, data, merge=True)


class _Db:
    def __init__(self):
        self.docs = {}

    def collection(self, name):
        return _Col(self, name)

    def transaction(self):
        return _Tx(self)


DEV = "ESP32-AgroSmart-Station-V5"
BOOT = "9BC9FA5D07A6B5B2"
T0 = 1_797_081_600            # 2026-12-12T13:20:00Z (10:20 em UTC-3)
CAL = "cal-20261220T0900Z"


class _Ctx:
    aws_request_id = "req-teste"


def _started(cmd, ts=T0, boot=BOOT, reason=None, duration=300):
    a = {"mqtt_topic": f"agrosmart/v5/{DEV}/ack", "topic_device_id": DEV, "device_id": DEV,
         "command_id": cmd, "status": "started", "action": "on", "duration": duration, "ts": ts,
         "sys": {"fw": "5.33.0", "part": "app0", "boot_id": boot, "session_seq": 3}}
    if reason:
        a["reason"] = reason
    return a


def _terminal(cmd, ts=T0 + 300, boot=BOOT, status="done", reason="duration_elapsed", error=None,
              evt="0123456789abcdef0123456789abcdef", action="off", **extra):
    a = {"mqtt_topic": f"agrosmart/v5/{DEV}/ack", "topic_device_id": DEV, "device_id": DEV,
         "ack_protocol": 1, "event_id": evt, "command_id": cmd, "status": status, "action": action,
         "duration": 0, "ts": ts, "reason": reason, "evidence": "controller_report",
         "sys": {"fw": "5.33.0", "part": "app0", "boot_id": boot, "session_seq": 3}}
    if error:
        a["error"] = error
    a.update(extra)
    return a


class HelperTests(unittest.TestCase):
    CFG = {"flow_lpm": 6.2, "calibration_id": CAL, "uncertainty_pct": 10, "provisional": False}

    def calc(self, **kw):
        base = dict(status="done", final_reason="duration_elapsed", error_value=None,
                    water_start={"station_ts": T0, "boot_id": BOOT}, terminal_ts=T0 + 300,
                    terminal_boot=BOOT, station_open_s=None, requested_duration=300,
                    water_cfg=self.CFG, origin_class="manual")
        base.update(kw)
        return AK._water_compute(**base)

    def test_relogio_da_estacao(self):
        b = self.calc()
        self.assertEqual((b["valve_open_s"], b["duration_source"], b["liters_est"]), (300, "station_clock", 31.0))

    def test_campo_do_firmware_tem_prioridade(self):
        b = self.calc(station_open_s=118)
        self.assertEqual((b["valve_open_s"], b["duration_source"], b["liters_est"]), (118, "station_monotonic", 12.2))

    def test_boot_diferente_nao_usa_horarios(self):
        b = self.calc(terminal_boot="AAAAAAAAAAAAAAAA", final_reason="execution_unknown_after_reset")
        self.assertEqual((b["valve_open_s"], b["duration_source"], b["liters_est"]), (None, "unknown", None))

    def test_relogio_voltou_cai_no_pedido(self):
        b = self.calc(terminal_ts=T0 - 5)
        self.assertEqual((b["valve_open_s"], b["duration_source"]), (300, "requested"))

    def test_relogio_voltou_sem_prazo_e_desconhecido(self):
        b = self.calc(terminal_ts=T0 - 5, final_reason="manual_off")
        self.assertEqual((b["valve_open_s"], b["duration_source"]), (None, "unknown"))

    def test_duracao_absurda_nao_vale(self):
        b = self.calc(terminal_ts=T0 + 3 * 3600, final_reason="manual_off")
        self.assertEqual(b["duration_source"], "unknown")
        # campo do firmware fora da faixa (ou bool) é ignorado: vale o relógio da estação
        self.assertEqual(self.calc(station_open_s=5000)["duration_source"], "station_clock")
        self.assertEqual(self.calc(station_open_s=True)["duration_source"], "station_clock")

    def test_relogio_sem_sincronia(self):
        b = self.calc(water_start={"station_ts": 0, "boot_id": BOOT}, terminal_ts=None, final_reason="rain_interlock")
        self.assertEqual(b["duration_source"], "unknown")

    def test_recusa_antes_de_abrir(self):
        b = self.calc(status="failed", final_reason="rain_interlock", error_value="raining_before_activation",
                      water_start=None)
        self.assertEqual((b["valve_open_s"], b["duration_source"], b["liters_est"]), (0, "not_opened", 0.0))
        self.assertIsNone(AK._water_daily_increment(b, gcf))

    def test_sem_calibracao(self):
        b = self.calc(water_cfg=None)
        self.assertEqual((b["valve_open_s"], b["liters_est"], b["flow_lpm"]), (300, None, None))

    def test_config_invalida(self):
        for cfg in ({"flow_lpm": 100, "calibration_id": CAL}, {"flow_lpm": 6.2, "calibration_id": "x"},
                    {"flow_lpm": True, "calibration_id": CAL}, {"flow_lpm": "6", "calibration_id": CAL}, "6.2"):
            with self.subTest(cfg=cfg):
                self.assertIsNone(AK._water_config({"water_config": cfg}))
        ok = AK._water_config({"water_config": {"flow_lpm": 6.234, "calibration_id": CAL, "provisional": True}})
        self.assertEqual(ok, {"flow_lpm": 6.23, "calibration_id": CAL, "uncertainty_pct": 10, "provisional": True})

    def test_dia_no_fuso_da_estacao(self):
        fim_do_dia = 1_797_129_480    # 2026-12-13T02:38:00Z = 12/12 23:38 em UTC-3
        self.assertEqual(AK._water_day_key(fim_do_dia, -3), "2026-12-12")
        self.assertEqual(AK._water_day_key(fim_do_dia, 0), "2026-12-13")
        self.assertEqual(AK._water_tz_offset({"settings": {"timezone_offset": 2.0}}), 2)
        self.assertEqual(AK._water_tz_offset({"settings": {"timezone_offset": 99}}), -3)
        self.assertEqual(AK._water_tz_offset({}), -3)

    def test_origem(self):
        self.assertEqual(AK._water_origin_class("local_button", {}, "offline_emergency"), "emergency")
        self.assertEqual(AK._water_origin_class("local_button", {}, None), "button")
        self.assertEqual(AK._water_origin_class("manual", {"requested_by": {"kind": "demo"}}, None), "guest")
        self.assertEqual(AK._water_origin_class("schedule", {"schedule": {"created_by_demo": True}}, None), "guest")
        self.assertEqual(AK._water_origin_class("schedule", {}, None), "schedule")
        self.assertEqual(AK._water_origin_class("manual", {"requested_by": {"kind": "owner"}}, None), "manual")
        self.assertEqual(AK._water_origin_class("unregistered", {}, None), "other")

    def test_fingerprint_ignora_valve_open_s(self):
        a = _terminal("cmd-1")
        self.assertEqual(AK._event_fingerprint(a), AK._event_fingerprint(dict(a, valve_open_s=300)))


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.db = _Db()
        self.receipts = []
        self._orig = (AK._get_firestore, AK._receipt)
        AK._get_firestore = lambda: self.db
        AK._receipt = lambda *a, **k: self.receipts.append(a)
        self.db.docs[f"devices/{DEV}"] = {
            "settings": {"timezone_offset": -3},
            "connection": {"boot_id": BOOT, "session_seq": 3},
            "water_config": {"flow_lpm": 6.2, "calibration_id": CAL, "uncertainty_pct": 10},
        }

    def tearDown(self):
        AK._get_firestore, AK._receipt = self._orig

    def cmd_doc(self, cmd, **extra):
        d = {"requested_action": "on", "requested_duration": 300, "origin": "manual", "status": "pending",
             "created_epoch": T0 - 2, "requested_by": {"user_id": "u", "kind": "owner"}}
        d.update(extra)
        self.db.docs[f"devices/{DEV}/commands/{cmd}"] = d

    def run_ack(self, a):
        r = AK.lambda_handler(a, _Ctx())
        self.assertTrue(r.get("ok"), r)
        return r

    def daily(self, day="2026-12-12"):
        return self.db.docs.get(f"devices/{DEV}/water_daily/{day}")

    def test_rega_manual_completa(self):
        self.cmd_doc("cmd-1")
        self.run_ack(_started("cmd-1"))
        self.assertEqual(self.db.docs[f"devices/{DEV}/commands/cmd-1"]["water_start"],
                         {"station_ts": T0, "boot_id": BOOT, "reason": None})
        self.run_ack(_terminal("cmd-1"))
        w = self.db.docs[f"devices/{DEV}/commands/cmd-1"]["water"]
        self.assertEqual((w["valve_open_s"], w["duration_source"], w["liters_est"], w["origin_class"]),
                         (300, "station_clock", 31.0, "manual"))
        self.assertNotIn("_start_epoch", w)
        self.assertEqual(self.db.docs[f"devices/{DEV}/history/cmd-cmd-1"]["water"]["liters_est"], 31.0)
        d = self.daily()
        self.assertEqual((d["liters_est_total"], d["irrigations"], d["open_seconds"], d["by_origin"]),
                         (31.0, 1, 300, {"manual": 31.0}))
        self.assertEqual(d["calibration_ids"], [CAL])

    def test_terminal_reenviado_nao_soma_duas_vezes(self):
        self.cmd_doc("cmd-1")
        self.run_ack(_started("cmd-1"))
        self.run_ack(_terminal("cmd-1"))
        self.run_ack(_terminal("cmd-1"))
        self.assertEqual(self.daily()["liters_est_total"], 31.0)
        self.assertEqual(self.daily()["irrigations"], 1)
        self.assertEqual([r[3] for r in self.receipts], ["committed", "duplicate"])

    def test_duas_regas_somam(self):
        for i, cmd in enumerate(("cmd-1", "cmd-2")):
            self.cmd_doc(cmd)
            self.run_ack(_started(cmd, ts=T0 + i * 1000))
            self.run_ack(_terminal(cmd, ts=T0 + i * 1000 + 120, reason="manual_off",
                                   evt=f"{i:032x}"))
        d = self.daily()
        self.assertEqual((d["liters_est_total"], d["irrigations"], d["open_seconds"]), (24.8, 2, 240))

    def test_terminal_atrasado_usa_o_relogio_da_estacao(self):
        # O terminal chega 3 h depois (fila offline), mas o `ts` dele é o da captura na estação.
        self.cmd_doc("cmd-1")
        self.run_ack(_started("cmd-1"))
        self.run_ack(_terminal("cmd-1", ts=T0 + 300))
        self.assertEqual(self.db.docs[f"devices/{DEV}/commands/cmd-1"]["water"]["valve_open_s"], 300)

    def test_reset_no_meio_fica_sem_litros(self):
        self.cmd_doc("cmd-1")
        self.run_ack(_started("cmd-1"))
        self.run_ack(_terminal("cmd-1", boot="AAAAAAAAAAAAAAAA", status="failed",
                               reason="execution_unknown_after_reset", error="legacy_recovery_no_terminal"))
        w = self.db.docs[f"devices/{DEV}/commands/cmd-1"]["water"]
        self.assertEqual((w["duration_source"], w["liters_est"]), ("unknown", None))
        d = self.daily()
        self.assertEqual((d["irrigations"], d["irrigations_without_liters"]), (1, 1))
        self.assertNotIn("liters_est_total", d)

    def test_recusa_antes_de_abrir_nao_cria_total(self):
        self.cmd_doc("cmd-1")
        self.run_ack(_terminal("cmd-1", status="failed", reason="rain_interlock",
                               error="raining_before_activation", action="on"))
        self.assertEqual(self.db.docs[f"devices/{DEV}/commands/cmd-1"]["water"]["duration_source"], "not_opened")
        self.assertIsNone(self.daily())

    def test_sem_calibracao_segue_normal(self):
        del self.db.docs[f"devices/{DEV}"]["water_config"]
        self.cmd_doc("cmd-1")
        self.run_ack(_started("cmd-1"))
        self.run_ack(_terminal("cmd-1"))
        w = self.db.docs[f"devices/{DEV}/commands/cmd-1"]["water"]
        self.assertEqual((w["valve_open_s"], w["liters_est"]), (300, None))
        self.assertEqual(self.db.docs[f"devices/{DEV}/commands/cmd-1"]["status"], "done")

    def test_rega_da_noite_conta_no_dia_em_que_comecou(self):
        start = 1_797_129_480                 # 12/12 23:38 em UTC-3
        self.cmd_doc("cmd-1")
        self.run_ack(_started("cmd-1", ts=start))
        self.run_ack(_terminal("cmd-1", ts=start + 900, reason="manual_off"))
        self.assertIsNotNone(self.daily("2026-12-12"))
        self.assertIsNone(self.daily("2026-12-13"))

    def test_emergencia_offline_pelo_botao(self):
        cmd = f"loc-{BOOT}-21-on"
        self.run_ack(_started(cmd, reason="offline_emergency"))
        self.run_ack(_terminal(cmd))
        w = self.db.docs[f"devices/{DEV}/commands/{cmd}"]["water"]
        self.assertEqual((w["origin_class"], w["liters_est"]), ("emergency", 31.0))
        self.assertEqual(self.daily()["by_origin"], {"emergency": 31.0})

    def test_convidado(self):
        self.cmd_doc("cmd-g", requested_by={"user_id": "g", "kind": "demo", "demo_sid_hash": "abc"})
        self.run_ack(_started("cmd-g"))
        self.run_ack(_terminal("cmd-g"))
        self.assertEqual(self.daily()["by_origin"], {"guest": 31.0})

    def test_firmware_futuro_manda_a_duracao(self):
        self.cmd_doc("cmd-1")
        self.run_ack(_terminal("cmd-1", valve_open_s=118, reason="manual_off"))
        w = self.db.docs[f"devices/{DEV}/commands/cmd-1"]["water"]
        self.assertEqual((w["duration_source"], w["valve_open_s"], w["liters_est"]), ("station_monotonic", 118, 12.2))

    def test_display_e_desligar_nao_geram_agua(self):
        self.cmd_doc("cmd-off", requested_action="off", requested_duration=0)
        self.run_ack(_terminal("cmd-off", reason="manual_off"))
        self.assertNotIn("water", self.db.docs[f"devices/{DEV}/commands/cmd-off"])
        disp = f"loc-{BOOT}-17-disp"
        self.run_ack(_terminal(disp, action="display", reason="display_on", evt="f" * 32))
        self.assertNotIn("water", self.db.docs[f"devices/{DEV}/commands/{disp}"])
        self.assertIsNone(self.daily())


if __name__ == "__main__":
    unittest.main(verbosity=2)
