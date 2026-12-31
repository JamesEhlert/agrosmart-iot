"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da PresenceToFirestore v5.29.0 (PRES-01):
a transacao de presenca e repetida so em disputa do Firestore (409 Aborted), com limite e espera curta.
Rodar (da raiz do repositorio): python -B backend/tests/test_presence_v529.py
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


_stub("boto3", client=lambda *a, **k: _Any(), resource=lambda *a, **k: _Any())
_stub("botocore")
_stub("botocore.config", Config=_Any)
_stub("botocore.exceptions", ClientError=type("ClientError", (Exception,), {}))
fs = _stub("google.cloud.firestore", Client=_Any, SERVER_TIMESTAMP=object(), transactional=lambda f: f,
           Transaction=_Any, Increment=_Any, ArrayUnion=_Any, DELETE_FIELD=object(), Query=_Any)
gc = _stub("google.cloud", firestore=fs)
_stub("google", cloud=gc)
_stub("google.oauth2")
_stub("google.oauth2.service_account", Credentials=_Any)
sys.modules["google.oauth2"].service_account = sys.modules["google.oauth2.service_account"]

spec = importlib.util.spec_from_file_location(
    "presence_v529", os.path.join(RAIZ, LAMBDAS_DIR + "/AgroSmart_V5_PresenceToFirestore/AgroSmart_V5_PresenceToFirestore.py"))
PR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PR)


class Aborted(Exception):
    """Mesmo nome da excecao do google.api_core (409)."""


class _Ctx:
    aws_request_id = "req-teste"


class PresenceRetryTests(unittest.TestCase):
    def setUp(self):
        self.calls = 0
        self.sleeps = []
        self._orig = (PR._apply_presence_and_ota_audit_transactional, PR.time.sleep,
                      PR._extract_trusted_presence_origin, PR._normalize_presence, PR._get_firestore_client,
                      PR.PRES_TX_CONTENTION_RETRIES)
        PR.time.sleep = lambda s: self.sleeps.append(s)
        PR._extract_trusted_presence_origin = lambda ev: ("ESP32-AgroSmart-Station-V5", None)
        PR._normalize_presence = lambda ev, did: (did, {"state": "online", "kind": "birth", "session_seq": 1})
        PR._get_firestore_client = lambda: object()
        self.logs = []
        self._log_orig = PR._log
        PR._log = lambda level, name, **f: self.logs.append((level, name, f))

    def tearDown(self):
        (PR._apply_presence_and_ota_audit_transactional, PR.time.sleep, PR._extract_trusted_presence_origin,
         PR._normalize_presence, PR._get_firestore_client, PR.PRES_TX_CONTENTION_RETRIES) = self._orig
        PR._log = self._log_orig

    def _tx(self, fail_times, exc=None):
        def fn(**kw):
            self.calls += 1
            if self.calls <= fail_times:
                raise exc or Aborted("409 Aborted due to cross-transaction contention.")
            return ("verified_online", False)
        PR._apply_presence_and_ota_audit_transactional = fn

    def test_disputa_duas_vezes_grava_na_terceira(self):
        self._tx(2)
        r = PR.lambda_handler({}, _Ctx())
        self.assertTrue(r["ok"])
        self.assertEqual(self.calls, 3)
        self.assertEqual(len(self.sleeps), 2)
        self.assertTrue(all(0.05 <= s <= 0.40 for s in self.sleeps), self.sleeps)
        self.assertEqual(sum(1 for l in self.logs if l[1] == "presence_tx_contention_retry"), 2)
        self.assertFalse(any(l[0] == "ERROR" for l in self.logs))

    def test_sem_disputa_uma_chamada_so(self):
        self._tx(0)
        self.assertTrue(PR.lambda_handler({}, _Ctx())["ok"])
        self.assertEqual((self.calls, self.sleeps), (1, []))

    def test_disputa_que_nao_passa_sobe_o_erro_depois_do_limite(self):
        self._tx(99)
        with self.assertRaises(Aborted):
            PR.lambda_handler({}, _Ctx())
        self.assertEqual(self.calls, 1 + PR.PRES_TX_CONTENTION_RETRIES)
        self.assertTrue(any(l[1] == "presence_handler_failed" for l in self.logs))

    def test_outro_erro_nao_repete(self):
        self._tx(1, exc=ValueError("campo invalido"))
        with self.assertRaises(ValueError):
            PR.lambda_handler({}, _Ctx())
        self.assertEqual((self.calls, self.sleeps), (1, []))

    def test_codigo_409_sem_nome_aborted_tambem_e_disputa(self):
        class Conflito(Exception):
            code = 409
        self._tx(1, exc=Conflito("x"))
        self.assertTrue(PR.lambda_handler({}, _Ctx())["ok"])
        self.assertEqual(self.calls, 2)

    def test_chave_zero_desliga(self):
        PR.PRES_TX_CONTENTION_RETRIES = 0
        self._tx(1)
        with self.assertRaises(Aborted):
            PR.lambda_handler({}, _Ctx())
        self.assertEqual(self.calls, 1)

    def test_versao_no_log(self):
        # v5.29.1 (FW-09): textos com acento no historico do OTA. A versao do log acompanha a funcao
        # (5.31.0 desde 28/12/2026; os testes proprios estao em test_presence_v530.py e test_presence_v531.py).
        with open(spec.origin, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn('"fw_backend": "v5.31.0"', src)
        self.assertIn("Self-Test aprovado após observação de estabilidade", src)
        self.assertIn("iniciou; observação de estabilidade em andamento", src)
        self.assertNotIn("observacao de estabilidade", src.split('"""', 2)[2])  # fora do cabecalho


if __name__ == "__main__":
    unittest.main(verbosity=1)
