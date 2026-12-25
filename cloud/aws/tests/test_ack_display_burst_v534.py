"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da AckToFirestore v5.34.0 (ACK-04 / FW-BTN-2):
resumo da rajada do botao do display (firmware 5.30.4): `taps`, `taps_span_s`, `taps_ignored`.
- validacao estrita (tipos e faixas) so para eventos `disp` com action=display;
- campo invalido nao recusa o ACK (o evento nunca se perde);
- texto do historico com e sem rajada (sem rajada = igual a v5.33.0);
- fingerprint do event_id inalterado (ordem de implantacao nao importa);
- transacao inteira contra um Firestore falso: `local_burst` no comando e no historico.
Rodar (da raiz do repositorio): python -B backend/tests/test_ack_display_burst_v534.py
"""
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


SERVER_TS = "<SERVER_TIMESTAMP>"
DELETE = "<DELETE_FIELD>"
_stub("boto3", client=lambda *a, **k: _Any(), resource=lambda *a, **k: _Any())
_stub("botocore")
_stub("botocore.config", Config=_Any)
_stub("botocore.exceptions", ClientError=type("ClientError", (Exception,), {}))
gcf = _stub("google.cloud.firestore", transactional=lambda f: f, DELETE_FIELD=DELETE, SERVER_TIMESTAMP=SERVER_TS)
gc = _stub("google.cloud", firestore=gcf)
_stub("google", cloud=gc)
fa_fs = _stub("firebase_admin.firestore", SERVER_TIMESTAMP=SERVER_TS, client=lambda: None)
_stub("firebase_admin.credentials", Certificate=_Any)
_stub("firebase_admin", _apps={}, firestore=fa_fs, credentials=sys.modules["firebase_admin.credentials"],
      initialize_app=lambda *a, **k: None)

spec = importlib.util.spec_from_file_location(
    "ack_v534", os.path.join(RAIZ, LAMBDAS_DIR + "/AgroSmart_V5_AckToFirestore/AgroSmart_V5_AckToFirestore.py"))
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
        elif isinstance(v, dict) and isinstance(dst.get(k), dict):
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
CMD = "loc-9BC9FA5D07A6B5B2-17-disp"
EVT = "0123456789abcdef0123456789abcdef"


def _ack(**extra):
    a = {
        "mqtt_topic": f"agrosmart/v5/{DEV}/ack", "topic_device_id": DEV, "device_id": DEV,
        "ack_protocol": 1, "event_id": EVT, "command_id": CMD, "status": "done", "action": "display",
        "duration": 300, "ts": 1796700006, "reason": "display_on", "evidence": "controller_report",
        "sys": {"fw": "5.30.4", "part": "app0", "boot_id": "9BC9FA5D07A6B5B2", "session_seq": 3},
    }
    a.update(extra)
    return a


class _Ctx:
    aws_request_id = "req-teste"


class ParseBurstTests(unittest.TestCase):
    def test_valido(self):
        b, bad = AK._parse_local_burst({"taps": 12, "taps_span_s": 9, "taps_ignored": 3}, "disp", "display")
        self.assertFalse(bad)
        self.assertEqual(b, {"taps": 12, "span_s": 9, "ignored": 3})

    def test_ignorados_ausente_vale_zero(self):
        b, bad = AK._parse_local_burst({"taps": 1, "taps_span_s": 0}, "disp", "display")
        self.assertEqual((b, bad), ({"taps": 1, "span_s": 0, "ignored": 0}, False))

    def test_firmware_antigo_sem_campos(self):
        self.assertEqual(AK._parse_local_burst({"status": "done"}, "disp", "display"), (None, False))
        self.assertEqual(AK._parse_local_burst({}, None, "on"), (None, False))

    def test_tipos_e_faixas_invalidos(self):
        casos = [
            {"taps": True, "taps_span_s": 1},          # bool nao e numero
            {"taps": 2.0, "taps_span_s": 1},           # float
            {"taps": "12", "taps_span_s": 1},          # texto
            {"taps": 0, "taps_span_s": 1},             # zero trocas nao existe
            {"taps": 65536, "taps_span_s": 1},         # passa do uint16 do firmware
            {"taps": 3, "taps_span_s": -1},
            {"taps": 3},                               # falta o span
            {"taps": 3, "taps_span_s": 1, "taps_ignored": None},
            {"taps": 3, "taps_span_s": 1, "taps_ignored": 70000},
        ]
        for c in casos:
            with self.subTest(c=c):
                self.assertEqual(AK._parse_local_burst(c, "disp", "display"), (None, True))

    def test_so_display(self):
        self.assertEqual(AK._parse_local_burst({"taps": 2, "taps_span_s": 1}, "on", "on"), (None, True))
        self.assertEqual(AK._parse_local_burst({"taps": 2, "taps_span_s": 1}, None, "display"), (None, True))
        self.assertEqual(AK._parse_local_burst({"taps": 2, "taps_span_s": 1}, "disp", "off"), (None, True))


class HistoryMessageTests(unittest.TestCase):
    def msg(self, reason, dur, burst):
        return AK._build_local_history_message("disp", "done", "success", reason, None, dur, burst=burst)

    def test_sem_rajada_igual_a_v533(self):
        self.assertEqual(self.msg("display_on", 300, None), ("Display ligado pelo botão da estação (5 min)", "info"))
        self.assertEqual(self.msg("display_off", 0, None), ("Display desligado pelo botão da estação", "info"))
        self.assertEqual(self.msg("display_on", 300, {"taps": 1, "span_s": 0, "ignored": 0})[0],
                         "Display ligado pelo botão da estação (5 min)")

    def test_rajada(self):
        self.assertEqual(self.msg("display_on", 300, {"taps": 12, "span_s": 9, "ignored": 0})[0],
                         "Display ligado pelo botão da estação (5 min) · 12 apertos em 9 s")
        self.assertEqual(self.msg("display_off", 0, {"taps": 10, "span_s": 4, "ignored": 20})[0],
                         "Display desligado pelo botão da estação · 30 apertos em 4 s, 20 ignorados pela proteção do botão")
        self.assertEqual(self.msg("display_on", 0, {"taps": 1, "span_s": 0, "ignored": 1})[0],
                         "Display ligado pelo botão da estação · 2 apertos em menos de 1 s, 1 ignorado pela proteção do botão")


class FingerprintTests(unittest.TestCase):
    def test_campos_da_rajada_nao_mudam_o_fingerprint(self):
        self.assertEqual(AK._event_fingerprint(_ack()), AK._event_fingerprint(_ack(taps=12, taps_span_s=9, taps_ignored=3)))


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.db = _Db()
        # ack 5.38.0 (DEV-GHOST-01): a confirmação só é gravada para estação cadastrada.
        self.db.docs[f"devices/{DEV}"] = {"owner_uid": "owner-uid-1"}
        self.receipts = []
        self._orig = (AK._get_firestore, AK._receipt)
        AK._get_firestore = lambda: self.db
        AK._receipt = lambda *a, **k: self.receipts.append(a)

    def tearDown(self):
        AK._get_firestore, AK._receipt = self._orig

    def hist(self):
        return self.db.docs[f"devices/{DEV}/history/cmd-{CMD}"]

    def cmd(self):
        return self.db.docs[f"devices/{DEV}/commands/{CMD}"]

    def test_rajada_gravada_no_comando_e_no_historico(self):
        r = AK.lambda_handler(_ack(taps=12, taps_span_s=9, taps_ignored=3), _Ctx())
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(self.cmd()["local_burst"], {"taps": 12, "span_s": 9, "ignored": 3})
        h = self.hist()
        self.assertEqual(h["details"]["local_burst"], {"taps": 12, "span_s": 9, "ignored": 3})
        self.assertEqual(h["message"], "Display ligado pelo botão da estação (5 min) · 15 apertos em 9 s, 3 ignorados pela proteção do botão")
        self.assertEqual(h["type"], "local_action")
        self.assertEqual(self.receipts[-1][2:], (EVT, "committed"))

    def test_firmware_antigo_igual_a_v533(self):
        r = AK.lambda_handler(_ack(), _Ctx())
        self.assertTrue(r.get("ok"), r)
        self.assertNotIn("local_burst", self.cmd())
        self.assertNotIn("local_burst", self.hist()["details"])
        self.assertEqual(self.hist()["message"], "Display ligado pelo botão da estação (5 min)")

    def test_campo_invalido_nao_perde_o_evento(self):
        r = AK.lambda_handler(_ack(taps="muitos", taps_span_s=9), _Ctx())
        self.assertTrue(r.get("ok"), r)
        self.assertNotIn("local_burst", self.cmd())
        self.assertEqual(self.hist()["message"], "Display ligado pelo botão da estação (5 min)")
        self.assertEqual(self.receipts[-1][2:], (EVT, "committed"))   # a placa libera a vaga

    def test_reenvio_do_mesmo_evento_e_duplicado(self):
        AK.lambda_handler(_ack(taps=4, taps_span_s=2), _Ctx())
        n_docs = len(self.db.docs)
        AK.lambda_handler(_ack(taps=4, taps_span_s=2), _Ctx())
        self.assertEqual(len(self.db.docs), n_docs)
        self.assertEqual(len(self.receipts), 2)

    def test_taps_em_evento_que_nao_e_display_e_ignorado(self):
        a = _ack(command_id="loc-9BC9FA5D07A6B5B2-18-off", action="off", reason="local_button_stop",
                 duration=0, taps=3, taps_span_s=1)
        r = AK.lambda_handler(a, _Ctx())
        self.assertTrue(r.get("ok"), r)
        self.assertNotIn("local_burst", self.db.docs[f"devices/{DEV}/commands/loc-9BC9FA5D07A6B5B2-18-off"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
