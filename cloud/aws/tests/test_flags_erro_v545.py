"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da auditoria de segurança de 10/12/2026:

FLAG-01 (SendCommand v5.45.0 e GetTelemetry v5.29.0): `REQUIRE_AUTH` e `ENFORCE_DEVICE_OWNERSHIP` são
fail-closed. Só o valor explícito "false" desliga; ausente, "true", "1", "yes", "TRUE " ou erro de
digitação mantêm a conferência de posse ligada. Desligada de propósito, sai o WARN `security_flag_disabled`.

ERR-LEAK-01 (SendCommand v5.45.0): `_safe_error_code` devolve só a classe e o código da AWS, nunca o texto
da exceção (que pode trazer o endereço do IoT Core); e o handler grava esse código no Firestore.

Rodar (da raiz do repositório): python backend/tests/test_flags_erro_v545.py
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

SC_REL = LAMBDAS_DIR + "/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py"
TEL_REL = LAMBDAS_DIR + "/AgroSmart_V5_GetTelemetry/AgroSmart_V5_GetTelemetry.py"
FLAGS = ("REQUIRE_AUTH", "ENFORCE_DEVICE_OWNERSHIP")
_contador = [0]
# Marcador no lugar do endereço interno que um erro real do botocore traria: nunca pode chegar ao Firestore.
ENDPOINT_FALSO = "ENDERECO-INTERNO-FALSO/topics/agrosmart%2Fv5%2Festacao%2Fcmd"


def _load(rel, valores):
    """Carrega a Lambda do zero com as flags em `valores` (None = variável ausente)."""
    antes = {k: os.environ.get(k) for k in FLAGS}
    for k in FLAGS:
        v = valores.get(k)
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    saida = io.StringIO()
    try:
        _contador[0] += 1
        spec = importlib.util.spec_from_file_location("flags_v545_%d" % _contador[0], os.path.join(RAIZ, rel))
        mod = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(saida):
            spec.loader.exec_module(mod)
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return mod, saida.getvalue()


class _CasosFlags:
    REL = None

    def test_ausente_fica_ligado_sem_aviso(self):
        mod, log = _load(self.REL, {})
        self.assertTrue(mod.REQUIRE_AUTH)
        self.assertTrue(mod.ENFORCE_DEVICE_OWNERSHIP)
        self.assertNotIn("security_flag_disabled", log)

    def test_valores_que_antes_desligavam_agora_mantem_ligado(self):
        for valor in ("true", "TRUE", " true ", "1", "yes", "on", "ture", ""):
            with self.subTest(valor=valor):
                mod, log = _load(self.REL, {k: valor for k in FLAGS})
                self.assertTrue(mod.REQUIRE_AUTH)
                self.assertTrue(mod.ENFORCE_DEVICE_OWNERSHIP)
                self.assertNotIn("security_flag_disabled", log)

    def test_so_false_explicito_desliga_e_avisa(self):
        for valor in ("false", "FALSE", " False "):
            with self.subTest(valor=valor):
                mod, log = _load(self.REL, {"ENFORCE_DEVICE_OWNERSHIP": valor})
                self.assertFalse(mod.ENFORCE_DEVICE_OWNERSHIP)
                self.assertTrue(mod.REQUIRE_AUTH)
                self.assertIn("security_flag_disabled", log)
                self.assertIn("ENFORCE_DEVICE_OWNERSHIP", log)


class TestFlagsSendCommand(_CasosFlags, unittest.TestCase):
    REL = SC_REL


class TestFlagsGetTelemetry(_CasosFlags, unittest.TestCase):
    REL = TEL_REL


class TestSafeErrorCode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod, _ = _load(SC_REL, {})

    def test_client_error_vira_classe_mais_codigo(self):
        erro = _ClientError("ForbiddenException", "User: PAPEL-INTERNO-FALSO is not authorized")
        codigo = self.mod._safe_error_code(erro)
        self.assertEqual(codigo, "_ClientError:ForbiddenException")
        self.assertNotIn("PAPEL-INTERNO", codigo)

    def test_texto_da_excecao_nunca_aparece(self):
        class EndpointConnectionError(Exception):
            pass

        codigo = self.mod._safe_error_code(EndpointConnectionError('Could not connect to "%s"' % ENDPOINT_FALSO))
        self.assertEqual(codigo, "EndpointConnectionError")
        self.assertNotIn("ENDERECO-INTERNO", codigo)

    def test_codigo_estranho_e_limpo_e_curto(self):
        erro = _ClientError("<script>x</script>" + "A" * 200)
        codigo = self.mod._safe_error_code(erro)
        self.assertNotIn("<", codigo)
        self.assertLessEqual(len(codigo), 97)

    def test_mesmo_objeto_no_principal_e_no_pacote(self):
        from sendcommand import requisicao  # o principal coloca a pasta da Lambda no sys.path
        self.assertIs(self.mod._safe_error_code, requisicao._safe_error_code)


class TestHandlerGravaSoOCodigo(unittest.TestCase):
    """Falha inesperada DEPOIS da publicação: o Firestore recebe o código, o log fica com o texto."""

    def test_publicacao_com_erro_grava_codigo_sem_endpoint(self):
        mod, _ = _load(SC_REL, {})
        gravado = []

        class EndpointConnectionError(Exception):
            pass

        def _reserva(**kw):
            now = 1_800_000_000
            return ("created", None, None, now, now + 120, None)

        def _publica(topic, mqtt_json_str):
            raise EndpointConnectionError('Could not connect to the endpoint URL: "%s"' % ENDPOINT_FALSO)

        mod._extract_auth_details = lambda event: {
            "user_id": "uid-titular-teste", "auth_mode": "firebase_jwt", "demo_sid": "",
            "demo_device_id": "", "is_demo": "false",
        }
        mod._check_command_rate_limits = lambda *a, **k: None
        mod._execute_atomic_command_reservation = _reserva
        mod._publish_to_iot_with_retry = _publica
        soltou = []
        mod._firestore_mark_publish_failed_and_rollback_lock = (
            lambda d, c, a, msg, publish_rejected=False: (gravado.append(msg), soltou.append(publish_rejected)))

        evento = {
            "httpMethod": "POST",
            "resource": "/command",
            "headers": {"Origin": "https://agrosmart-v5.web.app"},
            "requestContext": {"authorizer": {}},
            "body": '{"device_id": "ESTACAO-TESTE", "action": "off"}',
        }
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            resp = mod.lambda_handler(evento, types.SimpleNamespace(aws_request_id="req-teste"))

        # v5.48.0 (ERR-CLASS-01): falha de rede ao publicar é passageira = 503 + Retry-After (antes 500).
        self.assertEqual(resp["statusCode"], 503)
        self.assertTrue(resp["headers"].get("Retry-After"))
        self.assertNotIn("ENDERECO-INTERNO", resp["body"])
        self.assertEqual(gravado, ["EndpointConnectionError"])
        # v5.48.0 (CMD-PUBFAIL-LOCK-01): entrega incerta não solta a reserva.
        self.assertEqual(soltou, [False])
        # O texto completo continua no log interno, para diagnóstico.
        self.assertIn("send_command_internal_error", saida.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
