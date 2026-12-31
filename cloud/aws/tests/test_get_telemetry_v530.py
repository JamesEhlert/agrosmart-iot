"""
AgroSmart V5 - testes (unittest, sem rede e sem AWS/Google) da GetTelemetry v5.30.0 (2026-12-15):

  - API-05: limite de pedidos por pessoa (titular, 120/min) e por sessão de convidado (60/min), janela fixa
    de 60 s; leitura curta custa 1, período/gráfico/página grande custa 5; HTTP 429 com `Retry-After`
    ANTES de ler o Firestore (posse) ou o DynamoDB (telemetria); plano B em RAM quando o DynamoDB falha,
    com WARN espaçado; limite 0 desliga.
  - TEL-PROJ-01: o convidado recebe só os campos que o site lê. O contrato é conferido contra o código do
    site (`telemetry.schema.ts` e `telemetryApi.ts`): campo novo lido pelo site sem estar na lista, ou
    campo na lista que o site não lê mais, faz o teste falhar. O titular continua recebendo a linha inteira.
  - LOG-MIN-01: nenhuma linha de log tem o UID inteiro (`uid8` + `uid_hash`).
  - CORS-02: sem ALLOWED_ORIGINS, localhost não vale (coberto também em test_cors_wildcard_v544.py).
  - Parte do TA-34 (handler): dono 200; outra conta e sessão de convidado revogada -> 403 sem consultar o
    DynamoDB; cursor inválido -> 400.

Rodar (da raiz do repositório): python backend/tests/test_get_telemetry_v530.py
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import types
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# No repositório público a pasta das Lambdas se chama "lambdas" (cloud/aws/lambdas).
LAMBDAS_DIR = "LambdasFuncs" if os.path.isdir(os.path.join(RAIZ, "LambdasFuncs")) else "lambdas"
TEL_REL = LAMBDAS_DIR + "/AgroSmart_V5_GetTelemetry/AgroSmart_V5_GetTelemetry.py"
# Código do site: privado = web-app/src (RAIZ = backend); público = apps/web/src (RAIZ = cloud/aws).
SITE_SRC_CANDIDATOS = (
    os.path.join(RAIZ, "..", "web-app", "src"),
    os.path.join(RAIZ, "..", "..", "apps", "web", "src"),
)
SITE_ARQUIVOS = (
    "features/telemetry/model/telemetry.schema.ts",
    "features/telemetry/api/telemetryApi.ts",
)
# TEL-PROJ-02 (29/12): campo de `sys` que o site já lê e a função NO AR ainda não entrega ao convidado. A decisão
# está tomada (entregar: é um nível de saúde como `crash_streak`, sem dado pessoal) e o campo entra em
# GUEST_SYS_FIELDS na GetTelemetry 5.34.0. Até lá o convidado só não vê o aviso de travamentos repetidos do
# site 5.90.0 (WEB-CRASH-SLOW-01); o titular vê. Lista vazia é o estado normal: o teste abaixo não deixa um
# nome ficar aqui depois de entregue, nem depois que o site deixar de ler.
# web 5.91.0 (WEB-BAT-01, WEB-WDX-01): tomada, bateria e supervisor externo, pela mesma regra (estado e tensão,
# sem dado pessoal). Até a função entregar, o convidado só não vê os blocos "Energia" e "Supervisor externo".
SYS_DECIDIDO_E_AINDA_FORA_DA_PROJECAO = frozenset({
    "crash_slow",
    "pwr_armed", "pwr_src", "pwr_sense_fault", "mains_v", "battery_low", "wdx", "wdx_n",
})

# UIDs e sessão sintéticos (formato parecido com o do Firebase; nenhum é real).
UID_DONO = "TesteDonoAbcdefghijklmnopqr12"
UID_OUTRO = "TesteOutroZyxwvutsrqponmlkj98"
UID_CONV = "TesteConvidadoQwertyuiopasd55"
SID_CONV = "sessao-sintetica-0001"
DEVICE = "ESTACAO_TESTE_01"
OFICIAL = "https://agrosmart-v5.web.app"
T0 = 1797292800  # 2026-12-15T00:00:00Z, início de uma janela de 60 s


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


class _Cond:
    """Imitação mínima de boto3.dynamodb.conditions.Key (eq, between, lte e &)."""

    def __init__(self, *a, **k):
        self.desc = a

    def eq(self, *a):
        return _Cond("eq", *a)

    def between(self, *a):
        return _Cond("between", *a)

    def lte(self, *a):
        return _Cond("lte", *a)

    def __and__(self, other):
        return _Cond("and", self, other)


_stub("boto3", client=lambda *a, **k: _Any(), resource=lambda *a, **k: _Any())
_stub("boto3.dynamodb")
_stub("boto3.dynamodb.conditions", Key=_Cond, Attr=_Cond)
_stub("botocore")
_stub("botocore.config", Config=_Any)
_stub("botocore.exceptions", ClientError=_ClientError)
# Com `unittest discover` outros arquivos trocam estes módulos falsos depois; o _load recoloca os deste.
_MEUS_STUBS = {n: sys.modules[n] for n in ("boto3", "boto3.dynamodb", "boto3.dynamodb.conditions",
                                          "botocore", "botocore.config", "botocore.exceptions")}

_contador = [0]


def _load(env=None):
    """Carrega a Lambda do zero com as variáveis em `env` (None = ausente)."""
    env = dict(env or {})
    env.setdefault("TOKEN_SECRET", "segredo-de-teste-com-mais-de-16")
    antes = {k: os.environ.get(k) for k in env}
    for k, v in env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    saida = io.StringIO()
    stubs_antes = {n: sys.modules.get(n) for n in _MEUS_STUBS}
    sys.modules.update(_MEUS_STUBS)
    try:
        _contador[0] += 1
        spec = importlib.util.spec_from_file_location("gettel_v530_%d" % _contador[0], os.path.join(RAIZ, TEL_REL))
        mod = importlib.util.module_from_spec(spec)
        with contextlib.redirect_stdout(saida):
            spec.loader.exec_module(mod)
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for n, m in stubs_antes.items():
            if m is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = m
    return mod


# ------------------------------------------------------------------ falsos do Firestore e do DynamoDB
class _Snap:
    def __init__(self, data):
        self._data = data
        self.exists = data is not None

    def to_dict(self):
        return dict(self._data or {})


class _Doc:
    def __init__(self, db, path):
        self.db, self.path = db, path

    def collection(self, name):
        return _Col(self.db, self.path + "/" + name)

    def get(self):
        self.db.reads.append(self.path)
        return _Snap(self.db.docs.get(self.path))


class _Col:
    def __init__(self, db, path):
        self.db, self.path = db, path

    def document(self, doc_id):
        return _Doc(self.db, self.path + "/" + doc_id)


class FakeFirestore:
    def __init__(self, demo_exp=None, demo_sid=SID_CONV, claimed=True):
        self.reads = []
        self.docs = {"devices/" + DEVICE: {"owner_uid": UID_DONO}}
        if demo_exp is not None:
            self.docs["devices/" + DEVICE + "/private/demo_auth"] = {
                "expires_epoch": demo_exp, "session_id": demo_sid, "pass_claimed": claimed,
            }

    def collection(self, name):
        return _Col(self, name)


def _linha(ts, seq, extra_top=None, extra_sys=None, extra_sensors=None):
    linha = {
        "device_id": DEVICE, "timestamp": ts, "telemetry_seq": seq, "telemetry_id": "%s-%d" % (DEVICE, seq),
        "sensors": {"air_temp": "27.31", "soil_moisture": 41, "rain_raw": 4095},
        "sys": {"fw": "5.33.3", "boot_id": "b1", "heap_min": 23400, "heap_blk": 20468, "valve_state": 0},
    }
    linha.update(extra_top or {})
    linha["sys"].update(extra_sys or {})
    linha["sensors"].update(extra_sensors or {})
    return linha


class FakeTable:
    def __init__(self, items, lek=None):
        self.items, self.lek, self.calls = items, lek, []

    def query(self, **params):
        self.calls.append(params)
        resp = {"Items": [json.loads(json.dumps(i)) for i in self.items[: params.get("Limit", 50)]]}
        if self.lek:
            resp["LastEvaluatedKey"] = self.lek
        return resp


class FakeDdb:
    """Imita o UpdateItem condicional do limite (ADD + ConditionExpression)."""

    def __init__(self, fail_code=None, boom=False):
        self.counts, self.calls, self.fail_code, self.boom = {}, [], fail_code, boom

    def update_item(self, **kw):
        self.calls.append(kw)
        if self.boom:
            raise RuntimeError("falha inesperada")
        if self.fail_code:
            raise _ClientError(self.fail_code)
        key = kw["Key"]["rl_key"]["S"]
        vals = kw["ExpressionAttributeValues"]
        cost, room = int(vals[":cost"]["N"]), int(vals[":room"]["N"])
        atual = self.counts.get(key)
        if atual is not None and not atual <= room:
            raise _ClientError("ConditionalCheckFailedException")
        self.counts[key] = (atual or 0) + cost


def _evento(uid=UID_DONO, params=None, demo=False, sid=SID_CONV, origin=OFICIAL):
    auth = {"uid": uid}
    if demo:
        auth.update({"is_demo": "true", "demo_sid": sid, "demo_device_id": DEVICE, "auth_mode": "demo_viewer"})
    return {
        "httpMethod": "GET",
        "headers": {"Origin": origin},
        "queryStringParameters": dict({"device_id": DEVICE, "limit": "1"}, **(params or {})),
        "requestContext": {"authorizer": auth},
    }


class _Ctx:
    aws_request_id = "req-teste-1"

    def get_remaining_time_in_millis(self):
        return 10_000


class _Relogio:
    """Imita o módulo `time` com `time()` fixo; o resto vem do módulo real."""

    def __init__(self, agora):
        import time as _real
        self._real, self.agora = _real, float(agora)

    def time(self):
        return self.agora

    def __getattr__(self, name):
        return getattr(self._real, name)


class _Base(unittest.TestCase):
    ENV = None

    def setUp(self):
        self.mod = _load(self.ENV)
        self.db = FakeFirestore(demo_exp=T0 + 3600)
        self.table = FakeTable([_linha(T0 - 30, 2), _linha(T0 - 60, 1)])
        self.ddb = FakeDdb()
        self.mod._get_firestore = lambda: self.db
        self.mod.table = self.table
        self.mod.ddb_client = self.ddb
        # Relógio falso só dentro da Lambda (o módulo `time` real dos outros testes fica intacto).
        self.relogio = _Relogio(T0 + 5)
        self.mod.time = self.relogio
        self._token_antes = os.environ.get("TOKEN_SECRET")
        os.environ["TOKEN_SECRET"] = "segredo-de-teste-com-mais-de-16"

    def tearDown(self):
        if self._token_antes is None:
            os.environ.pop("TOKEN_SECRET", None)
        else:
            os.environ["TOKEN_SECRET"] = self._token_antes

    def chamar(self, evento):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            resp = self.mod._agrosmart_handler_original(evento, _Ctx())
        self.ultimo_log = saida.getvalue()
        return resp, json.loads(resp["body"])


# ====================================================================================== API-05
class TestLimiteDePedidos(_Base):
    def test_custos_leitura_curta_e_pesada(self):
        m = self.mod
        self.assertEqual(m._request_cost(False, 1), 1)
        self.assertEqual(m._request_cost(False, 10), 1)
        self.assertEqual(m._request_cost(False, 11), 5)
        self.assertEqual(m._request_cost(True, 1), 5)

    def test_titular_120_leituras_curtas_por_minuto_e_429_na_121a(self):
        for i in range(120):
            resp, _ = self.chamar(_evento())
            self.assertEqual(resp["statusCode"], 200, i)
        leituras_firestore = len(self.db.reads)
        consultas = len(self.table.calls)
        resp, corpo = self.chamar(_evento())
        self.assertEqual(resp["statusCode"], 429)
        self.assertEqual(corpo["reason"], "telemetry_rate_limited")
        self.assertEqual(corpo["retry_after_sec"], 55)
        self.assertEqual(resp["headers"]["Retry-After"], "55")
        self.assertEqual(resp["headers"]["Access-Control-Expose-Headers"], "Retry-After")
        self.assertEqual(resp["headers"]["Access-Control-Allow-Origin"], OFICIAL)
        # 429 antes de qualquer leitura: nem Firestore (posse) nem DynamoDB (telemetria)
        self.assertEqual(len(self.db.reads), leituras_firestore)
        self.assertEqual(len(self.table.calls), consultas)
        self.assertIn("telemetry_rate_limited", self.ultimo_log)

    def test_janela_seguinte_libera(self):
        for _ in range(120):
            self.chamar(_evento())
        self.assertEqual(self.chamar(_evento())[0]["statusCode"], 429)
        self.relogio.agora = float(T0 + 61)
        self.assertEqual(self.chamar(_evento())[0]["statusCode"], 200)

    def test_periodo_custa_5_e_convidado_tem_60(self):
        janela = {"start_time": str(T0 - 3600), "end_time": str(T0), "limit": "200"}
        for i in range(12):
            resp, _ = self.chamar(_evento(uid=UID_CONV, params=janela, demo=True))
            self.assertEqual(resp["statusCode"], 200, i)
        self.assertEqual(self.chamar(_evento(uid=UID_CONV, params=janela, demo=True))[0]["statusCode"], 429)
        chave = self.ddb.calls[-1]["Key"]["rl_key"]["S"]
        self.assertTrue(chave.startswith("tel_demo:"))

    def test_conferencia_da_valvula_do_convidado_cabe_no_limite(self):
        # Espera de um comando: leitura a cada 2,5 s (24/min) + última leitura a cada 30 s (2/min)
        # + tendência de pressão e um gráfico (2 x 5) = 36 de 60.
        for _ in range(26):
            self.assertEqual(self.chamar(_evento(uid=UID_CONV, demo=True))[0]["statusCode"], 200)
        janela = {"start_time": str(T0 - 600), "end_time": str(T0), "downsample": "200"}
        for _ in range(2):
            self.assertEqual(self.chamar(_evento(uid=UID_CONV, params=janela, demo=True))[0]["statusCode"], 200)

    def test_chave_nunca_tem_uid_nem_sessao(self):
        self.chamar(_evento())
        self.chamar(_evento(uid=UID_CONV, demo=True))
        for call in self.ddb.calls:
            chave = call["Key"]["rl_key"]["S"]
            self.assertNotIn(UID_DONO, chave)
            self.assertNotIn(UID_CONV, chave)
            self.assertNotIn(SID_CONV, chave)
            self.assertEqual(call["TableName"], "AgroSmart_RateLimit_V5")

    def test_sessoes_de_convidado_diferentes_tem_orcamentos_separados(self):
        for _ in range(60):
            self.chamar(_evento(uid=UID_CONV, demo=True))
        self.assertEqual(self.chamar(_evento(uid=UID_CONV, demo=True))[0]["statusCode"], 429)
        self.db.docs["devices/" + DEVICE + "/private/demo_auth"]["session_id"] = "sessao-sintetica-0002"
        resp, _ = self.chamar(_evento(uid=UID_CONV, demo=True, sid="sessao-sintetica-0002"))
        self.assertEqual(resp["statusCode"], 200)

    def test_plano_b_em_ram_quando_o_dynamodb_recusa_e_aviso_espacado(self):
        self.mod.ddb_client = FakeDdb(fail_code="AccessDeniedException")
        resp, _ = self.chamar(_evento())
        self.assertEqual(resp["statusCode"], 200)
        self.assertIn("tel_rate_limit_fallback_ram", self.ultimo_log)
        self.assertIn("AccessDeniedException", self.ultimo_log)
        for _ in range(119):
            self.assertEqual(self.chamar(_evento())[0]["statusCode"], 200)
            self.assertNotIn("tel_rate_limit_fallback_ram", self.ultimo_log)
        self.assertEqual(self.chamar(_evento())[0]["statusCode"], 429)

    def test_plano_b_em_erro_inesperado(self):
        self.mod.ddb_client = FakeDdb(boom=True)
        resp, _ = self.chamar(_evento())
        self.assertEqual(resp["statusCode"], 200)
        self.assertIn("dynamodb_unexpected_error", self.ultimo_log)

    def test_limite_zero_desliga_sem_tocar_no_dynamodb(self):
        self.mod.TEL_RATE_OWNER_PER_MIN = 0
        for _ in range(200):
            self.assertEqual(self.chamar(_evento())[0]["statusCode"], 200)
        self.assertEqual(self.ddb.calls, [])

    def test_variavel_invalida_volta_ao_padrao(self):
        mod = _load({"TEL_RATE_OWNER_PER_MIN": "abc", "TEL_RATE_DEMO_PER_MIN": "-3"})
        self.assertEqual(mod.TEL_RATE_OWNER_PER_MIN, 120)
        self.assertEqual(mod.TEL_RATE_DEMO_PER_MIN, 60)
        mod = _load({"TEL_RATE_OWNER_PER_MIN": "0"})
        self.assertEqual(mod.TEL_RATE_OWNER_PER_MIN, 0)

    def test_sem_login_continua_401_sem_consumir_limite(self):
        evento = _evento()
        evento["requestContext"] = {}
        self.assertEqual(self.chamar(evento)[0]["statusCode"], 401)
        self.assertEqual(self.ddb.calls, [])


# ====================================================================================== TEL-PROJ-01
def _campos_lidos_pelo_site():
    base = next((p for p in SITE_SRC_CANDIDATOS if os.path.isdir(p)), None)
    if base is None:
        raise AssertionError("não achei o código do site (web-app/src ou apps/web/src)")
    texto = ""
    for rel in SITE_ARQUIVOS:
        with open(os.path.join(base, rel), encoding="utf-8") as fh:
            texto += fh.read()
    sensores = set(re.findall(r"\b(?:sensors|rawSensors)\??\.([a-z_0-9]+)", texto))
    sistema = set(re.findall(r"\b(?:sys|rawSys)\??\.([a-z_0-9]+)", texto))
    # chaves lidas por lista: ['sd_used_pct', ...].some((k) => sys[k] ...)
    for lista in re.findall(r"\[((?:\s*'[a-z_0-9]+',?)+)\s*\]\.some\(\s*\(k\)\s*=>\s*sys\[k\]", texto):
        sistema.update(re.findall(r"'([a-z_0-9]+)'", lista))
    raiz = set(re.findall(r"\b(?:raw|first|firstRaw|item)\??\.([a-z_0-9]+)", texto))
    raiz -= {"data"}  # `raw.data` é a resposta inteira, não a linha
    return raiz, sensores, sistema


class TestProjecaoDoConvidado(_Base):
    def test_listas_iguais_ao_que_o_site_le(self):
        raiz, sensores, sistema = _campos_lidos_pelo_site()
        m = self.mod
        self.assertEqual(sensores, set(m.GUEST_SENSOR_FIELDS), "sensors: site x GUEST_SENSOR_FIELDS")
        pendentes = set(SYS_DECIDIDO_E_AINDA_FORA_DA_PROJECAO)
        self.assertEqual(sistema - pendentes, set(m.GUEST_SYS_FIELDS), "sys: site x GUEST_SYS_FIELDS")
        self.assertEqual(pendentes - sistema, set(), "pendente que o site não lê mais: tirar da lista")
        # device_id não é lido pelo site, mas o convidado já sabe qual é a estação dele.
        self.assertEqual(raiz | {"device_id"}, set(m.GUEST_TOP_FIELDS), "raiz: site x GUEST_TOP_FIELDS")

    def test_campo_novo_do_firmware_nao_chega_ao_convidado(self):
        self.table.items = [_linha(T0 - 30, 2, extra_top={"campo_novo_raiz": "x"},
                                   extra_sys={"campo_novo_sys": 1, "heap_min": 1},
                                   extra_sensors={"campo_novo_sensor": 2})]
        resp, corpo = self.chamar(_evento(uid=UID_CONV, demo=True))
        self.assertEqual(resp["statusCode"], 200)
        item = corpo["data"][0]
        self.assertNotIn("campo_novo_raiz", item)
        self.assertNotIn("campo_novo_sys", item["sys"])
        self.assertNotIn("heap_min", item["sys"])
        self.assertNotIn("campo_novo_sensor", item["sensors"])
        # o que o site usa continua igual
        self.assertEqual(item["timestamp"], T0 - 30)
        self.assertEqual(item["telemetry_seq"], 2)
        self.assertEqual(item["sys"]["fw"], "5.33.3")
        self.assertEqual(item["sys"]["valve_state"], 0)
        self.assertEqual(item["sensors"]["air_temp"], "27.31")
        self.assertIn('"guest_projection": true', self.ultimo_log)

    def test_titular_recebe_a_linha_inteira(self):
        self.table.items = [_linha(T0 - 30, 2, extra_top={"campo_novo_raiz": "x"}, extra_sys={"campo_novo_sys": 1})]
        resp, corpo = self.chamar(_evento())
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(corpo["data"][0], json.loads(json.dumps(self.table.items[0])))

    def test_grafico_do_convidado_tambem_e_filtrado(self):
        self.table.items = [_linha(T0 - i * 30, 100 - i, extra_sensors={"campo_novo_sensor": 2}) for i in range(5)]
        janela = {"start_time": str(T0 - 600), "end_time": str(T0), "downsample": "10"}
        resp, corpo = self.chamar(_evento(uid=UID_CONV, params=janela, demo=True))
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(self.table.calls[-1]["ProjectionExpression"], "device_id, #ts, #sensors")
        for item in corpo["data"]:
            self.assertNotIn("campo_novo_sensor", item["sensors"])

    def test_linha_estranha_nao_quebra(self):
        m = self.mod
        self.assertEqual(m._project_item_for_guest(None), {})
        self.assertEqual(m._project_item_for_guest({"sys": "texto", "sensors": [1], "timestamp": 5}),
                         {"timestamp": 5})


# ====================================================================================== LOG-MIN-01
class TestLogSemUid(_Base):
    def test_nenhuma_linha_de_log_tem_o_uid_inteiro(self):
        self.chamar(_evento())
        self.chamar(_evento(uid=UID_OUTRO))
        self.chamar(_evento(uid=UID_CONV, demo=True))
        self.db.docs["devices/" + DEVICE + "/private/demo_auth"]["expires_epoch"] = T0 - 1
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            self.mod._agrosmart_handler_original(_evento(uid=UID_CONV, demo=True), _Ctx())
            self.mod._log("ERROR", "teste_erro", error="caminho users/%s falhou" % UID_DONO, user_id=UID_DONO)
        log = self.ultimo_log + saida.getvalue()
        for uid in (UID_DONO, UID_OUTRO, UID_CONV):
            self.assertNotIn(uid, log)
        self.assertIn('"uid8": "%s"' % UID_DONO[:8], saida.getvalue())
        self.assertIn("<%s…>" % UID_DONO[:8], saida.getvalue())
        self.assertNotIn('"user_id"', log)

    def test_uid_hash_igual_ao_da_sendcommand(self):
        import hashlib
        self.assertEqual(self.mod._uid_hash(UID_DONO), hashlib.sha256(UID_DONO.encode()).hexdigest()[:12])


# ====================================================================================== TA-34 (parte)
class TestHandler(_Base):
    def test_dono_200(self):
        resp, corpo = self.chamar(_evento())
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual(corpo["count"], 1)

    def test_outra_conta_403_sem_consultar_telemetria(self):
        resp, _ = self.chamar(_evento(uid=UID_OUTRO))
        self.assertEqual(resp["statusCode"], 403)
        self.assertEqual(self.table.calls, [])

    def test_sessao_revogada_403_sem_consultar(self):
        self.db.docs["devices/" + DEVICE + "/private/demo_auth"]["expires_epoch"] = T0 - 1
        resp, _ = self.chamar(_evento(uid=UID_CONV, demo=True))
        self.assertEqual(resp["statusCode"], 403)
        self.assertEqual(self.table.calls, [])

    def test_sessao_de_outro_convidado_403(self):
        resp, _ = self.chamar(_evento(uid=UID_CONV, demo=True, sid="sessao-que-nao-existe"))
        self.assertEqual(resp["statusCode"], 403)
        self.assertEqual(self.table.calls, [])

    def test_cursor_invalido_400(self):
        resp, corpo = self.chamar(_evento(params={"next_token": "nao-e-um-cursor"}))
        self.assertEqual(resp["statusCode"], 400)
        self.assertEqual(corpo["error"], "Token inválido ou expirado")

    def test_cursor_de_outra_pessoa_400(self):
        self.table.lek = {"device_id": DEVICE, "timestamp": T0 - 60}
        _, corpo = self.chamar(_evento(params={"limit": "1"}))
        token = corpo["next_token"]
        self.assertTrue(token)
        self.db.docs["devices/" + DEVICE]["owner_uid"] = UID_OUTRO
        self.mod._ownership_cache.clear()
        resp, _ = self.chamar(_evento(uid=UID_OUTRO, params={"next_token": token}))
        self.assertEqual(resp["statusCode"], 400)

    def test_cors_padrao_sem_localhost(self):
        mod = _load({"ALLOWED_ORIGINS": None})
        self.assertNotIn("localhost", mod.DEFAULT_ALLOWED_ORIGINS)
        self.assertNotIn("127.0.0", mod.DEFAULT_ALLOWED_ORIGINS)
        self.assertIsNone(mod._resolve_cors_origin({"headers": {"Origin": "http://localhost:5173"}}))

    def test_aquecimento_nao_consome_limite(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            out = self.mod.lambda_handler({"agrosmart_warmup": True}, _Ctx())
        self.assertEqual(out["warmup"], "ok")
        self.assertEqual(self.ddb.calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
