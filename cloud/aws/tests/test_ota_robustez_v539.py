"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) do pacote "OTA confiável" (2026-12-07):
  - SendCommand v5.39.0: `_ota_station_not_ready` (pedido OTA só para estação pronta);
  - Scheduler_Logic v5.30.0: `_ota_stale_reason` e `_mark_ota_stale` (OTA sem resposta).
As bibliotecas da AWS/Google são trocadas por imitações mínimas antes de importar as Lambdas.
Rodar (da raiz do repositório): python backend/tests/test_ota_robustez_v539.py
"""
import copy
import importlib.util
import os
import sys
import types
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# P-A (08/12): no repositorio publico a pasta das Lambdas se chama "lambdas" (cloud/aws/lambdas).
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


SERVER_TS = object()


def _transactional(fn):
    def run(transaction):
        return fn(transaction)
    return run


_stub("boto3", client=lambda *a, **k: _Any(), resource=lambda *a, **k: _Any())
_stub("boto3.dynamodb")
_stub("boto3.dynamodb.conditions", Key=_Any, Attr=_Any)
_stub("botocore")
_stub("botocore.config", Config=_Any)
_stub("botocore.exceptions", ClientError=type("ClientError", (Exception,), {}))
fs = _stub("google.cloud.firestore", Client=_Any, SERVER_TIMESTAMP=SERVER_TS, transactional=_transactional,
           Transaction=_Any, Increment=_Any, ArrayUnion=_Any, DELETE_FIELD=object(), Query=_Any)
gc = _stub("google.cloud", firestore=fs)
_stub("google", cloud=gc)
_stub("google.oauth2")
_stub("google.oauth2.service_account", Credentials=_Any)
sys.modules["google.oauth2"].service_account = sys.modules["google.oauth2.service_account"]


# pytz existe na Lambda, mas nem sempre no Python do PC: imitação com fuso fixo UTC-3
# (Brasil sem horário de verão desde 2019). Os testes de OTA não dependem do fuso.
try:
    import pytz  # noqa: F401
except ImportError:
    import datetime as _dt
    _stub("pytz", timezone=lambda name: _dt.timezone(_dt.timedelta(hours=-3), name), utc=_dt.timezone.utc)


def _load(nome, rel):
    spec = importlib.util.spec_from_file_location(nome, os.path.join(RAIZ, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SC = _load("sendcommand_v539", LAMBDAS_DIR + "/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py")
SCH = _load("scheduler_v530", LAMBDAS_DIR + "/AgroSmart_Scheduler_Logic/AgroSmart_Scheduler_Logic.py")

NOW = 1796662000


class _Ts:
    def __init__(self, epoch):
        self._e = epoch

    def timestamp(self):
        return float(self._e)

    def __eq__(self, other):
        return isinstance(other, _Ts) and other._e == self._e


class ProntidaoOta(unittest.TestCase):
    def conn(self, **kw):
        base = {"state": "online", "kind": "heartbeat", "updatedAt": _Ts(NOW - 60), "uptime_ms": 3_600_000}
        base.update(kw)
        return base

    def test_estavel_libera(self):
        self.assertIsNone(SC._ota_station_not_ready({"online": True}, self.conn(), NOW))

    def test_offline_recusa(self):
        self.assertEqual(SC._ota_station_not_ready({"online": False}, self.conn(), NOW)[0], "ota_station_offline")
        self.assertEqual(SC._ota_station_not_ready({}, self.conn(state="offline"), NOW)[0], "ota_station_offline")

    def test_caso_real_06_12_birth_recente_recusa(self):
        # 2o pedido de 06/12: 26 s depois do birth da estação (boot 2426)
        r = SC._ota_station_not_ready({"online": True}, self.conn(kind="birth", updatedAt=_Ts(NOW - 26), uptime_ms=4000), NOW)
        self.assertEqual(r[0], "ota_station_starting")
        self.assertTrue(1 <= r[1] <= 31)

    def test_birth_antigo_libera(self):
        self.assertIsNone(SC._ota_station_not_ready({"online": True}, self.conn(kind="birth", updatedAt=_Ts(NOW - 45)), NOW))

    def test_uptime_curto_recusa(self):
        r = SC._ota_station_not_ready({"online": True}, self.conn(updatedAt=_Ts(NOW - 3), uptime_ms=5000), NOW)
        self.assertEqual(r[0], "ota_station_starting")

    def test_campos_ausentes_nao_bloqueiam(self):
        self.assertIsNone(SC._ota_station_not_ready({}, {}, NOW))

    def test_chave_de_emergencia_desliga(self):
        g, u = SC.OTA_READY_BIRTH_GRACE_SEC, SC.OTA_READY_MIN_UPTIME_SEC
        try:
            SC.OTA_READY_BIRTH_GRACE_SEC = 0
            SC.OTA_READY_MIN_UPTIME_SEC = 0
            self.assertIsNone(SC._ota_station_not_ready({"online": False}, {"state": "offline"}, NOW))
        finally:
            SC.OTA_READY_BIRTH_GRACE_SEC, SC.OTA_READY_MIN_UPTIME_SEC = g, u


class OtaSemResposta(unittest.TestCase):
    def test_regras_de_prazo(self):
        r = SCH._ota_stale_reason
        self.assertEqual(r({"in_progress": True, "status": "pending", "started_epoch": NOW - 130}, NOW), "ota_not_delivered")
        self.assertIsNone(r({"in_progress": True, "status": "pending", "started_epoch": NOW - 60}, NOW))
        self.assertEqual(r({"in_progress": True, "status": "received", "updated_at": _Ts(NOW - 1000)}, NOW), "ota_no_ack_timeout")
        self.assertIsNone(r({"in_progress": True, "status": "started", "updated_at": _Ts(NOW - 600)}, NOW))
        self.assertIsNone(r({"in_progress": True, "awaiting_reboot": True, "status": "rebooting",
                             "updated_at": _Ts(NOW - 5000)}, NOW))
        self.assertIsNone(r({"in_progress": False, "status": "failed"}, NOW))
        self.assertIsNone(r({}, NOW))


# ---------- Firestore em memória (só o que _mark_ota_stale usa) ----------
class _Snap:
    def __init__(self, data):
        self._d = data
        self.exists = data is not None

    def to_dict(self):
        return copy.deepcopy(self._d) if self._d is not None else None


class _Ref:
    def __init__(self, db, path):
        self.db, self.path = db, path
        self.id = path.split("/")[-1]

    def collection(self, name):
        return _Col(self.db, self.path + "/" + name)

    def get(self, transaction=None):
        return _Snap(self.db.docs.get(self.path))


class _Col:
    def __init__(self, db, path):
        self.db, self.path = db, path

    def document(self, i):
        return _Ref(self.db, self.path + "/" + i)


def _merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v


class _Tx:
    def __init__(self, db):
        self.db = db

    def set(self, ref, data, merge=False):
        cur = self.db.docs.get(ref.path) if merge else None
        cur = copy.deepcopy(cur) if cur else {}
        _merge(cur, copy.deepcopy(data))
        self.db.docs[ref.path] = cur

    def update(self, ref, data):
        self.db.docs[ref.path].update(copy.deepcopy(data))


class _Db:
    def __init__(self, docs):
        self.docs = docs

    def transaction(self):
        return _Tx(self)


class MarcaOtaVencido(unittest.TestCase):
    def setUp(self):
        self.db = _Db({
            "devices/EST": {"ota_status": {"in_progress": True, "status": "pending", "last_command_id": "ota-1",
                                           "target_version": "5.29.0", "started_epoch": NOW - 300}},
            "devices/EST/commands/ota-1": {"last_status": "pending", "origin": "manual", "created_at": "t0"},
            "devices/EST/demo_view/current": {"ota_status": {"in_progress": True}},
        })
        self.ref = _Ref(self.db, "devices/EST")

    def test_marca_tudo_numa_transacao(self):
        self.assertEqual(SCH._mark_ota_stale(self.db, self.ref, NOW), "ota_not_delivered")
        ota = self.db.docs["devices/EST"]["ota_status"]
        self.assertEqual((ota["in_progress"], ota["status"], ota["reason"]), (False, "failed", "ota_not_delivered"))
        self.assertEqual(ota["target_version"], "5.29.0")          # merge: mantém o resto
        self.assertEqual(ota["last_command_id"], "ota-1")
        cmd = self.db.docs["devices/EST/commands/ota-1"]
        self.assertEqual(cmd["last_status"], "pending")             # ACK atrasado ainda corrige
        self.assertEqual(cmd["confirmation"], "timeout")
        hist = self.db.docs["devices/EST/history/cmd-ota-1"]
        self.assertEqual((hist["status"], hist["event_code"]), ("unconfirmed", "OTA_NO_ACK_TIMEOUT"))
        self.assertFalse(self.db.docs["devices/EST/demo_view/current"]["ota_status"]["in_progress"])

    def test_estado_mudou_antes_da_transacao_nao_grava(self):
        self.db.docs["devices/EST"]["ota_status"].update({"status": "received", "updated_at": _Ts(NOW - 5)})
        antes = copy.deepcopy(self.db.docs)
        self.assertIsNone(SCH._mark_ota_stale(self.db, self.ref, NOW))
        self.assertEqual(self.db.docs, antes)

    def test_historico_existente_nao_e_sobrescrito(self):
        self.db.docs["devices/EST/history/cmd-ota-1"] = {"status": "failed", "reason": "ota_low_heap"}
        SCH._mark_ota_stale(self.db, self.ref, NOW)
        self.assertEqual(self.db.docs["devices/EST/history/cmd-ota-1"]["reason"], "ota_low_heap")


if __name__ == "__main__":
    unittest.main(verbosity=2)
