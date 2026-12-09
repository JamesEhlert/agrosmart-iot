"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) do SendCommand v5.40.0 (2026-12-08):
  - API-01: limite de pedidos por usuário (titular 30/min, Usuário Teste 12/min por sessão);
    DESLIGAR só é barrado em inundação (3x o limite);
  - API-04: teto de ajustes `config` por estação (6/min);
  - recusa HTTP 429 antes de qualquer acesso ao Firestore/MQTT;
  - plano B em RAM quando o DynamoDB falha; limite 0 desliga;
  - SC-01: a conta Demo é resolvida só por DEMO_AUTH_UID (sem busca por e-mail).
Rodar (da raiz do repositório): python backend/tests/test_rate_limit_v540.py
"""
import importlib.util
import json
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


def _load(nome, rel):
    spec = importlib.util.spec_from_file_location(nome, os.path.join(RAIZ, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SC = _load("sendcommand_v540", LAMBDAS_DIR + "/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py")

T0 = 1796703600  # 2026-12-08T04:20:00Z, início de uma janela de 60 s


class FakeDdb:
    """Imita o UpdateItem condicional do DynamoDB (ADD + ConditionExpression)."""

    def __init__(self):
        self.items = {}
        self.calls = 0
        self.fail = None

    def update_item(self, TableName, Key, UpdateExpression, ConditionExpression, ExpressionAttributeValues):
        self.calls += 1
        if self.fail:
            raise self.fail
        k = Key["rl_key"]["S"]
        mx = int(ExpressionAttributeValues[":max"]["N"])
        cur = self.items.get(k, {}).get("attempt_count")
        if cur is not None and not cur < mx:
            raise _ClientError("ConditionalCheckFailedException")
        item = self.items.setdefault(k, {})
        item["attempt_count"] = (cur or 0) + 1
        item.setdefault("expires_at", int(ExpressionAttributeValues[":exp"]["N"]))
        return {}


class Base(unittest.TestCase):
    def setUp(self):
        self.ddb = FakeDdb()
        self._orig = (SC.ddb_client, SC.RATE_LIMIT_TABLE, SC.USER_CMD_PER_MIN_OWNER, SC.USER_CMD_PER_MIN_DEMO,
                      SC.USER_OFF_FLOOD_FACTOR, SC.DEVICE_CONFIG_PER_MIN)
        SC.ddb_client = self.ddb
        SC.RATE_LIMIT_TABLE = "AgroSmart_RateLimit_V5"
        SC.USER_CMD_PER_MIN_OWNER, SC.USER_CMD_PER_MIN_DEMO = 30, 12
        SC.USER_OFF_FLOOD_FACTOR, SC.DEVICE_CONFIG_PER_MIN = 3, 6
        SC._ram_rate_windows.clear()

    def tearDown(self):
        (SC.ddb_client, SC.RATE_LIMIT_TABLE, SC.USER_CMD_PER_MIN_OWNER, SC.USER_CMD_PER_MIN_DEMO,
         SC.USER_OFF_FLOOD_FACTOR, SC.DEVICE_CONFIG_PER_MIN) = self._orig

    def check(self, subject, action, demo=False, now=T0, device="ESP32-AgroSmart-Station-V5"):
        return SC._check_command_rate_limits(subject, device, action, demo, now_epoch=now)


class TestJanelaELimites(Base):
    def test_janela_e_espera(self):
        self.assertEqual(SC._rate_window(T0), (T0 // 60, 60))
        self.assertEqual(SC._rate_window(T0 + 59), (T0 // 60, 1))
        self.assertEqual(SC._rate_window(T0 + 60)[0], T0 // 60 + 1)

    def test_teto_por_acao(self):
        self.assertEqual(SC._user_command_limit("on", False), 30)
        self.assertEqual(SC._user_command_limit("config", False), 30)
        self.assertEqual(SC._user_command_limit("off", False), 90)
        self.assertEqual(SC._user_command_limit("on", True), 12)
        self.assertEqual(SC._user_command_limit("off", True), 36)
        SC.USER_CMD_PER_MIN_OWNER = 0
        self.assertEqual(SC._user_command_limit("off", False), 0)

    def test_chave_nao_guarda_o_uid(self):
        self.check("uid-do-titular-1234567890", "on")
        chave = next(iter(self.ddb.items))
        self.assertTrue(chave.startswith("cmd_user:"))
        self.assertNotIn("uid-do-titular", chave)
        self.assertEqual(self.ddb.items[chave]["expires_at"], (T0 // 60 + 2) * 60)


class TestApi01PorUsuario(Base):
    def test_titular_30_por_minuto_e_desligar_continua(self):
        for i in range(30):
            self.assertIsNone(self.check("uidA", "on", now=T0 + i))
        self.assertEqual(self.check("uidA", "on", now=T0 + 31), ("user_rate_limited", 29))
        # DESLIGAR ainda passa (até 3x o limite)
        for _ in range(60):
            self.assertIsNone(self.check("uidA", "off", now=T0 + 40))
        self.assertEqual(self.check("uidA", "off", now=T0 + 41)[0], "user_rate_limited")
        # janela seguinte: libera de novo
        self.assertIsNone(self.check("uidA", "on", now=T0 + 60))

    def test_usuarios_independentes(self):
        for _ in range(30):
            self.check("uidA", "on")
        self.assertIsNotNone(self.check("uidA", "on"))
        self.assertIsNone(self.check("uidB", "on"))

    def test_demo_12_por_sessao(self):
        for _ in range(12):
            self.assertIsNone(self.check("demoUid:sessao1", "on", demo=True))
        self.assertEqual(self.check("demoUid:sessao1", "on", demo=True)[0], "user_rate_limited")
        self.assertIsNone(self.check("demoUid:sessao2", "on", demo=True))  # outro passe
        self.assertIsNone(self.check("demoUid:sessao1", "off", demo=True))  # DESLIGAR liberado

    def test_limite_zero_desliga_sem_tocar_no_dynamodb(self):
        SC.USER_CMD_PER_MIN_OWNER = 0
        for _ in range(100):
            self.assertIsNone(self.check("uidA", "on"))
        self.assertEqual(self.ddb.calls, 0)


class TestApi04ConfigPorEstacao(Base):
    def test_seis_ajustes_por_minuto_por_estacao(self):
        for i in range(6):
            self.assertIsNone(self.check("uidA", "config", now=T0 + i))
        self.assertEqual(self.check("uidA", "config", now=T0 + 10), ("config_rate_limited", 50))
        self.assertIsNone(self.check("uidA", "config", device="ESP32-Outra"))  # outra estação
        self.assertIsNone(self.check("uidA", "on"))  # válvula não entra nesse teto
        self.assertIsNone(self.check("uidA", "config", now=T0 + 60))

    def test_on_off_nao_consomem_config(self):
        for _ in range(10):
            self.check("uidA", "on")
            self.check("uidA", "off")
        self.assertFalse(any(k.startswith("cfg_dev:") for k in self.ddb.items))


class TestPlanoBRam(Base):
    def test_falha_do_dynamodb_usa_ram_e_continua_limitando(self):
        self.ddb.fail = _ClientError("ProvisionedThroughputExceededException")
        for _ in range(30):
            self.assertIsNone(self.check("uidA", "on"))
        self.assertEqual(self.check("uidA", "on")[0], "user_rate_limited")
        self.assertIsNone(self.check("uidA", "on", now=T0 + 60))

    def test_erro_inesperado_tambem_cai_na_ram(self):
        self.ddb.fail = RuntimeError("rede")
        for _ in range(6):
            self.assertIsNone(self.check("uidA", "config"))
        self.assertEqual(self.check("uidA", "config")[0], "config_rate_limited")

    def test_sem_tabela_configurada(self):
        SC.RATE_LIMIT_TABLE = ""
        for _ in range(12):
            self.assertIsNone(self.check("d:s", "on", demo=True))
        self.assertIsNotNone(self.check("d:s", "on", demo=True))
        self.assertEqual(self.ddb.calls, 0)


class TestMensagens(unittest.TestCase):
    def test_textos(self):
        self.assertIn("Aguarde 12 s", SC._rate_limited_message("user_rate_limited", 12, False))
        self.assertTrue(SC._rate_limited_message("user_rate_limited", 5, True).startswith("Modo Usuário Teste"))
        self.assertIn("ajustes seguidos", SC._rate_limited_message("config_rate_limited", 30, False))


class TestHandlerRecusaAntesDoFirestore(Base):
    def test_429_sem_tocar_firestore(self):
        orig = (SC.validate_and_build_command, SC._extract_auth_details, SC._execute_atomic_command_reservation)
        relogio = SC.time.time
        SC.time.time = lambda: float(T0 + 5)  # mesma janela para a vaga gasta e para o pedido
        try:
            SC.validate_and_build_command = lambda body, event, **k: {
                "device_id": "ESP32-AgroSmart-Station-V5", "action": "config", "user_id": "uidA",
                "command_id": "cfg-1", "display_mode": "off"}
            SC._extract_auth_details = lambda e: {"is_demo": "false"}

            def _nao_pode(*a, **k):
                raise AssertionError("Firestore não pode ser tocado numa recusa por limite")
            SC._execute_atomic_command_reservation = _nao_pode
            SC.DEVICE_CONFIG_PER_MIN = 1
            ev = {"httpMethod": "POST", "resource": "/command", "headers": {},
                  "requestContext": {}, "body": json.dumps({"action": "config", "device_id": "x"})}
            self.assertIsNone(self.check("outro", "config", now=T0 + 5))  # gasta a única vaga da estação
            resp = SC.lambda_handler(ev, None)
            self.assertEqual(resp["statusCode"], 429, resp.get("body"))
            corpo = json.loads(resp["body"])
            self.assertEqual(corpo["reason"], "config_rate_limited")
            self.assertGreaterEqual(corpo["retry_after_sec"], 1)
            self.assertEqual(resp["headers"]["Retry-After"], str(corpo["retry_after_sec"]))
        finally:
            SC.time.time = relogio
            (SC.validate_and_build_command, SC._extract_auth_details,
             SC._execute_atomic_command_reservation) = orig


class TestHandlerDemoPorSessao(Base):
    def test_sujeito_do_limite_inclui_a_sessao_do_passe(self):
        orig = (SC.validate_and_build_command, SC._extract_auth_details, SC._check_command_rate_limits)
        visto = {}
        try:
            SC.validate_and_build_command = lambda body, event, **k: {
                "device_id": "ESP32-AgroSmart-Station-V5", "action": "on", "user_id": "DemoUid",
                "command_id": "demo-1", "duration": 60}
            SC._extract_auth_details = lambda e: {"is_demo": "true", "demo_sid": "sessaoABCDEFGHIJ"}

            def espia(subject, device_id, action, is_demo, now_epoch=None):
                visto.update(subject=subject, is_demo=is_demo, action=action)
                return ("user_rate_limited", 7)
            SC._check_command_rate_limits = espia
            ev = {"httpMethod": "POST", "resource": "/command", "headers": {},
                  "requestContext": {}, "body": json.dumps({"action": "on", "device_id": "x"})}
            resp = SC.lambda_handler(ev, None)
            self.assertEqual(resp["statusCode"], 429, resp.get("body"))
            self.assertEqual(visto["subject"], "DemoUid:sessaoABCDEFGHIJ")
            self.assertTrue(visto["is_demo"])
            self.assertTrue(json.loads(resp["body"])["message"].startswith("Modo Usuário Teste"))
        finally:
            (SC.validate_and_build_command, SC._extract_auth_details, SC._check_command_rate_limits) = orig


class TestSc01ContaDemoSoPorUid(unittest.TestCase):
    def setUp(self):
        self._orig = (SC.DEMO_AUTH_UID, SC.fb_auth, SC._cached_demo_account_uid, SC._demo_auth_uid_env_warned)

    def tearDown(self):
        (SC.DEMO_AUTH_UID, SC.fb_auth, SC._cached_demo_account_uid, SC._demo_auth_uid_env_warned) = self._orig

    def test_sem_variavel_recusa_e_nao_busca_por_email(self):
        class Auth:
            def get_user(self, uid):
                raise AssertionError("não deveria consultar")

            def get_user_by_email(self, email):
                raise AssertionError("busca por e-mail foi removida (SC-01)")
        SC.DEMO_AUTH_UID, SC.fb_auth = "", Auth()
        SC._cached_demo_account_uid, SC._demo_auth_uid_env_warned = "uidAntigoEmCache", False
        with self.assertRaises(RuntimeError) as cm:
            SC._resolve_demo_uid_only()
        self.assertEqual(str(cm.exception), SC._GENERIC_DEMO_UNAVAILABLE_MSG)
        self.assertNotIn("@", str(cm.exception))
        self.assertFalse(hasattr(SC, "DEMO_PRIMARY_EMAIL"))

    def test_com_uid_valido_resolve(self):
        class Rec:
            uid = "DemoUid123"
            disabled = False

        class Auth:
            def get_user(self, uid):
                assert uid == "DemoUid123"
                return Rec()
        SC.DEMO_AUTH_UID, SC.fb_auth = "DemoUid123", Auth()
        self.assertEqual(SC._resolve_demo_uid_only(), "DemoUid123")


if __name__ == "__main__":
    unittest.main(verbosity=1)
