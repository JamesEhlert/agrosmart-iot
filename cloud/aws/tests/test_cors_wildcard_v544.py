"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) do CORS-01 (2026-12-10):
SendCommand v5.44.0 e GetTelemetry v5.28.0 nunca aceitam o curinga "*" em ALLOWED_ORIGINS.
  - "*" sozinho (configuração errada) -> volta para a lista oficial (DEFAULT_ALLOWED_ORIGINS);
  - "*" no meio de uma lista -> o curinga é ignorado, o resto vale;
  - origem desconhecida continua sem Access-Control-Allow-Origin (igual à v5.43.0/v5.27.0);
  - configuração atual (lista restrita, sem "*") -> comportamento idêntico ao anterior;
  - mesmo trocando ALLOWED_ORIGINS_RAW para "*" em tempo de execução, nunca sai "*".
Rodar (da raiz do repositório): python backend/tests/test_cors_wildcard_v544.py
"""
import contextlib
import importlib.util
import io
import os
import sys
import types
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# No repositório público a pasta das Lambdas se chama "lambdas" (cloud/aws/lambdas).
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


class _ClientError(Exception):
    def __init__(self, code="X", msg=""):
        super().__init__(msg or code)
        self.response = {"Error": {"Code": code}}


_stub("boto3", client=lambda *a, **k: _Any(), resource=lambda *a, **k: _Any())
_stub("boto3.dynamodb")
_stub("boto3.dynamodb.conditions", Key=_Any, Attr=_Any)
_stub("botocore")
_stub("botocore.config", Config=_Any)
_stub("botocore.exceptions", ClientError=_ClientError)
fs = _stub("google.cloud.firestore", Client=_Any, SERVER_TIMESTAMP=object(), transactional=lambda f: f,
           Transaction=_Any, Increment=_Any, ArrayUnion=_Any, DELETE_FIELD=object(), Query=_Any)
gc = _stub("google.cloud", firestore=fs)
_stub("google", cloud=gc)
_stub("google.oauth2")
_stub("google.oauth2.service_account", Credentials=_Any)
sys.modules["google.oauth2"].service_account = sys.modules["google.oauth2.service_account"]
try:
    import pytz  # noqa: F401
except ImportError:
    import datetime as _dt
    _stub("pytz", timezone=lambda name: _dt.timezone(_dt.timedelta(hours=-3), name), utc=_dt.timezone.utc)

SC_REL = LAMBDAS_DIR + "/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py"
TEL_REL = LAMBDAS_DIR + "/AgroSmart_V5_GetTelemetry/AgroSmart_V5_GetTelemetry.py"
OFICIAL = "https://agrosmart-v5.web.app"
LOCAL = "http://localhost:5173"
_contador = [0]


def _load(rel, allowed_origins):
    """Carrega a Lambda do zero com ALLOWED_ORIGINS = allowed_origins (None = variável ausente)."""
    antes = os.environ.get("ALLOWED_ORIGINS")
    if allowed_origins is None:
        os.environ.pop("ALLOWED_ORIGINS", None)
    else:
        os.environ["ALLOWED_ORIGINS"] = allowed_origins
    saida = io.StringIO()
    try:
        _contador[0] += 1
        spec = importlib.util.spec_from_file_location("cors_v544_%d" % _contador[0], os.path.join(RAIZ, rel))
        mod = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(saida):
            spec.loader.exec_module(mod)
    finally:
        if antes is None:
            os.environ.pop("ALLOWED_ORIGINS", None)
        else:
            os.environ["ALLOWED_ORIGINS"] = antes
    return mod, saida.getvalue()


def _evento(origin=None):
    return {"headers": {"Origin": origin}} if origin else {"headers": {}}


class _Casos:
    REL = None
    # CORS-02 (SendCommand v5.46.0): sem ALLOWED_ORIGINS, o padrão tem só os domínios oficiais.
    # A GetTelemetry ainda leva localhost no padrão até o próximo deploy dela (API-05 + CORS-02).
    LOCAL_NO_PADRAO = True

    def test_curinga_sozinho_volta_para_lista_oficial(self):
        mod, log = _load(self.REL, "*")
        self.assertEqual(mod.ALLOWED_ORIGINS_RAW, mod.DEFAULT_ALLOWED_ORIGINS)
        self.assertIn("cors_wildcard_ignored", log)
        self.assertEqual(mod._resolve_cors_origin(_evento("https://site-malicioso.example")), None)
        self.assertEqual(mod._resolve_cors_origin(_evento(OFICIAL)), OFICIAL)
        self.assertEqual(mod._resolve_cors_origin(_evento()), OFICIAL)

    def test_curinga_no_meio_da_lista_e_ignorado(self):
        mod, log = _load(self.REL, " * , %s " % LOCAL)
        self.assertEqual(mod.ALLOWED_ORIGINS_RAW, LOCAL)
        self.assertIn("cors_wildcard_ignored", log)
        self.assertEqual(mod._resolve_cors_origin(_evento(LOCAL)), LOCAL)
        self.assertIsNone(mod._resolve_cors_origin(_evento(OFICIAL)))

    def test_log_nao_mostra_o_valor_configurado(self):
        _, log = _load(self.REL, "*,https://valor-que-nao-pode-aparecer.example")
        self.assertNotIn("valor-que-nao-pode-aparecer", log)

    def test_configuracao_atual_sem_mudanca(self):
        for valor in (None, "%s,%s" % (OFICIAL, LOCAL)):
            mod, log = _load(self.REL, valor)
            self.assertNotIn("cors_wildcard_ignored", log)
            self.assertEqual(mod._resolve_cors_origin(_evento(OFICIAL)), OFICIAL)
            if valor is None and not self.LOCAL_NO_PADRAO:
                self.assertIsNone(mod._resolve_cors_origin(_evento(LOCAL)))
            else:
                self.assertEqual(mod._resolve_cors_origin(_evento(LOCAL)), LOCAL)
            self.assertEqual(mod._resolve_cors_origin(_evento()), OFICIAL)
            self.assertEqual(mod._resolve_cors_origin(None), OFICIAL)
            self.assertIsNone(mod._resolve_cors_origin(_evento("https://site-malicioso.example")))

    def test_resposta_http_nunca_tem_curinga(self):
        mod, _ = _load(self.REL, None)
        mod.ALLOWED_ORIGINS_RAW = "*"  # troca em tempo de execução (defesa em profundidade)
        self.assertIsNone(mod._resolve_cors_origin(_evento("https://site-malicioso.example")))
        resp = mod.build_response(200, {"ok": True}, _evento("https://site-malicioso.example"))
        self.assertNotIn("Access-Control-Allow-Origin", resp["headers"])
        self.assertEqual(resp["headers"]["Vary"], "Origin")


class TestSendCommand(_Casos, unittest.TestCase):
    REL = SC_REL
    LOCAL_NO_PADRAO = False


class TestGetTelemetry(_Casos, unittest.TestCase):
    REL = TEL_REL


if __name__ == "__main__":
    unittest.main(verbosity=2)
