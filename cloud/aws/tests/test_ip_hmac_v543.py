"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) do SendCommand v5.43.0 (2026-12-09), P-04:
o IP vira HMAC-SHA256 com chave secreta (SSM SecureString) nos limites de tentativa e nos logs.
  - com a chave: pseudônimo = HMAC(chave, ip)[:24], diferente do SHA-256 antigo e do de outra chave;
  - a chave é lida do SSM uma vez por container; falhou, nova tentativa só depois de 5 min;
  - sem a chave (parâmetro vazio, erro, chave curta, base64 inválido): SHA-256 de antes + 1 WARN;
  - a chave e o IP nunca aparecem em log;
  - o limite de resgate por IP (DynamoDB) passa a usar o HMAC na chave do item;
  - o aquecimento carrega a chave e diz qual pseudônimo está em uso, sem mostrar o valor.
Rodar (da raiz do repositório): python backend/tests/test_ip_hmac_v543.py
"""
import base64
import hashlib
import hmac
import importlib.util
import json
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


SC = _load("sendcommand_v543", LAMBDAS_DIR + "/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py")

CHAVE = bytes(range(32))
CHAVE_B64 = base64.b64encode(CHAVE).decode()
# Texto qualquer no lugar do IP: a função não valida o formato, e o exportador do repositório público
# (com razão) barra qualquer endereço IPv4 escrito no código.
IP = "origem-de-teste-A"


class FakeSsm:
    def __init__(self, valor=CHAVE_B64, erro=None):
        self.valor, self.erro, self.chamadas = valor, erro, []

    def __call__(self, nome, regiao, cfg):
        self.chamadas.append(nome)
        if self.erro:
            raise self.erro
        return {"SecretString": self.valor}


class FakeDdb:
    def __init__(self):
        self.chaves = []

    def update_item(self, TableName, Key, **kw):
        self.chaves.append(Key["rl_key"]["S"])
        return {}


class Base(unittest.TestCase):
    def setUp(self):
        self._orig = (SC._agro_fetch_secret_or_ssm, SC._log, SC.IP_HMAC_KEY_PARAM, SC.ddb_client,
                      SC.RATE_LIMIT_TABLE, dict(SC._ip_hmac_state))
        self.logs = []
        SC._log = lambda nivel, evento, **f: self.logs.append((nivel, evento, f))
        SC._ip_hmac_state.update({"chave": None, "proxima_tentativa": 0.0, "avisado": False})
        SC.IP_HMAC_KEY_PARAM = "/agrosmart/v5/ip-hmac-key"
        self.agora = [1000.0]
        self._mono = SC.time.monotonic
        SC.time.monotonic = lambda: self.agora[0]

    def tearDown(self):
        SC.time.monotonic = self._mono
        (SC._agro_fetch_secret_or_ssm, SC._log, SC.IP_HMAC_KEY_PARAM, SC.ddb_client,
         SC.RATE_LIMIT_TABLE, estado) = self._orig
        SC._ip_hmac_state.clear()
        SC._ip_hmac_state.update(estado)

    def com_ssm(self, **kw):
        f = FakeSsm(**kw)
        SC._agro_fetch_secret_or_ssm = f
        return f

    def texto_dos_logs(self):
        return json.dumps(self.logs, default=str)


class ComChave(Base):
    def test_pseudonimo_e_hmac_com_a_chave(self):
        self.com_ssm()
        esperado = hmac.new(CHAVE, IP.encode(), hashlib.sha256).hexdigest()[:24]
        self.assertEqual(SC._hash_ip(IP), esperado)
        self.assertEqual(len(SC._hash_ip(IP)), 24)

    def test_diferente_do_sha256_antigo_e_de_outra_chave(self):
        self.com_ssm()
        com_chave = SC._hash_ip(IP)
        self.assertNotEqual(com_chave, hashlib.sha256(IP.encode()).hexdigest()[:24])
        self.assertNotEqual(com_chave, SC._hmac_ip(IP, bytes(32)))

    def test_estavel_para_o_mesmo_ip_e_diferente_entre_ips(self):
        self.com_ssm()
        self.assertEqual(SC._hash_ip(IP), SC._hash_ip(IP))
        self.assertNotEqual(SC._hash_ip(IP), SC._hash_ip("origem-de-teste-B"))

    def test_chave_lida_uma_vez_por_container(self):
        f = self.com_ssm()
        for _ in range(5):
            SC._hash_ip(IP)
        self.assertEqual(f.chamadas, ["/agrosmart/v5/ip-hmac-key"])
        self.assertEqual([e for _, e, _ in self.logs], ["ip_hmac_key_loaded"])

    def test_chave_e_ip_nunca_aparecem_no_log(self):
        self.com_ssm()
        SC._hash_ip(IP)
        txt = self.texto_dos_logs()
        self.assertNotIn(CHAVE_B64, txt)
        self.assertNotIn(IP, txt)

    def test_limite_de_resgate_usa_o_hmac_na_chave_do_dynamodb(self):
        self.com_ssm()
        ddb = FakeDdb()
        SC.ddb_client, SC.RATE_LIMIT_TABLE = ddb, "AgroSmart_RateLimit_V5"
        self.assertTrue(SC._consume_ip_claim_attempt(IP))
        self.assertEqual(len(ddb.chaves), 1)
        self.assertTrue(ddb.chaves[0].startswith(f"claim_ip:{SC._hmac_ip(IP, CHAVE)}:"))
        self.assertNotIn(SC._sha256_ip(IP), ddb.chaves[0])


class Aquecimento(Base):
    def test_aquecimento_carrega_a_chave_e_diz_hmac_sem_mostrar_o_valor(self):
        self.com_ssm()
        r = SC.lambda_handler({"agrosmart_warmup": True}, None)
        self.assertEqual(r["warmup"], "ok")
        self.assertEqual(r["ip_hash"], "hmac")
        self.assertNotIn(CHAVE_B64, json.dumps(r))

    def test_aquecimento_sem_chave_diz_sha256(self):
        self.com_ssm(erro=RuntimeError("sem permissao"))
        self.assertEqual(SC.lambda_handler({"agrosmart_warmup": True}, None)["ip_hash"], "sha256")


class SemChave(Base):
    def _confere_plano_b(self, f, motivo):
        self.assertEqual(SC._hash_ip(IP), hashlib.sha256(IP.encode()).hexdigest()[:24])
        avisos = [(n, e, c) for n, e, c in self.logs if e == "ip_hmac_key_unavailable"]
        self.assertEqual(len(avisos), 1)
        self.assertEqual(avisos[0][0], "WARN")
        self.assertEqual(avisos[0][2]["reason"], motivo)
        self.assertEqual(avisos[0][2]["fallback"], "sha256")

    def test_erro_do_ssm_cai_no_sha256_e_avisa_uma_vez(self):
        f = self.com_ssm(erro=_ClientError("AccessDeniedException"))
        self._confere_plano_b(f, "_ClientError")
        SC._hash_ip(IP)
        self.assertEqual(len([1 for _, e, _ in self.logs if e == "ip_hmac_key_unavailable"]), 1)

    def test_chave_curta_e_recusada(self):
        self._confere_plano_b(self.com_ssm(valor=base64.b64encode(b"curta").decode()), "key_too_short")

    def test_base64_invalido_e_recusado(self):
        self._confere_plano_b(self.com_ssm(valor="isto nao e base64!"), "Error")

    def test_parametro_vazio_desliga_sem_chamar_o_ssm(self):
        f = self.com_ssm()
        SC.IP_HMAC_KEY_PARAM = ""
        self.assertEqual(SC._hash_ip(IP), SC._sha256_ip(IP))
        self.assertEqual(f.chamadas, [])

    def test_nova_tentativa_so_depois_de_5_min(self):
        f = self.com_ssm(erro=RuntimeError("ssm fora"))
        SC._hash_ip(IP)
        self.agora[0] += 299
        SC._hash_ip(IP)
        self.assertEqual(len(f.chamadas), 1)
        f.erro = None
        self.agora[0] += 2
        self.assertEqual(SC._hash_ip(IP), SC._hmac_ip(IP, CHAVE))
        self.assertEqual(len(f.chamadas), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
