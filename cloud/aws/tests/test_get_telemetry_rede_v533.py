"""
AgroSmart V5 - rede de proteção da GetTelemetry v5.33.0 (unittest, sem rede e sem AWS/Google).
Criado em 2026-12-28T05:10:00Z (UTC). TA-96, achado TEL-TEST-GAP-01.

Estes testes NÃO mudam o comportamento: fixam o que a função de leitura dos dados faz hoje nos trechos que
não tinham teste nenhum (medição de 28/12: 79 % de cobertura). O que estava descoberto:

  1. O cursor de paginação (`next_token`). É o "marcador de página" que o site devolve para pedir a página
     seguinte. Ele é assinado (HMAC, um carimbo que só o servidor sabe fazer) e amarrado à estação, à pessoa
     e ao período. Nenhum teste pedia a SEGUNDA página com um cursor válido, e as recusas (assinatura
     alterada, cursor vencido, de outra estação, de outro período) só eram exercitadas pelo uso real.
  2. A chave que assina o cursor: sem ela a função tem de recusar (nunca assinar com chave vazia).
  3. A partida: carga da credencial do Firebase e criação do cliente do Firestore, com a espera de 15 s
     depois de uma falha (para não insistir a cada pedido) e sem escrever a credencial no log.
  4. A validação dos parâmetros do pedido (estação, período, limite, redução de pontos).

Rodar (da raiz do repositório): python backend/tests/test_get_telemetry_rede_v533.py
"""
import base64
import contextlib
import io
import json
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

import test_get_telemetry_v530 as base  # noqa: E402  (mesmos falsos e o mesmo carregador da Lambda)

DEVICE, T0 = base.DEVICE, base.T0
AGORA = T0 + 5
RECUSA = {"error": "Token inválido ou expirado", "message": "Token inválido ou expirado"}
MARCA = "conteudo-da-credencial-que-nao-pode-aparecer"


def _logs(texto):
    linhas = []
    for linha in texto.splitlines():
        try:
            linhas.append(json.loads(linha))
        except ValueError:
            pass
    return linhas


def _abre(token):
    """Desmonta o cursor (Base64 de um JSON com `p` = conteúdo e `s` = assinatura)."""
    return json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode("utf-8"))


def _fecha(envelope):
    return base64.urlsafe_b64encode(json.dumps(envelope, separators=(",", ":")).encode("utf-8")).decode("utf-8")


# ====================================================================================== cursor de paginação
class TestCursorDePaginacao(base._Base):
    def setUp(self):
        super().setUp()
        self.lek = {"device_id": DEVICE, "timestamp": T0 - 60}
        self.table.lek = dict(self.lek)

    def _primeira_pagina(self, **params):
        resp, corpo = self.chamar(base._evento(params=dict({"limit": "1"}, **params)))
        self.assertEqual(resp["statusCode"], 200, corpo)
        self.assertTrue(corpo["next_token"])
        return corpo["next_token"]

    def _recusado(self, token, **kw):
        antes = len(self.table.calls)
        params = dict(kw.pop("params", {}), next_token=token)
        resp, corpo = self.chamar(base._evento(params=params, **kw))
        self.assertEqual(resp["statusCode"], 400, corpo)
        self.assertEqual(corpo, RECUSA, "a recusa não diz por que o cursor não serve")
        self.assertEqual(len(self.table.calls), antes, "nada é lido com cursor recusado")
        avisos = [x for x in _logs(self.ultimo_log) if x["event_name"] == "invalid_pagination_token"]
        self.assertEqual(len(avisos), 1)
        self.assertEqual(avisos[0]["level"], "WARN")
        return avisos[0]

    def test_segunda_pagina_com_cursor_valido_continua_de_onde_parou(self):
        token = self._primeira_pagina()
        self.assertNotIn("ExclusiveStartKey", self.table.calls[-1])
        resp, corpo = self.chamar(base._evento(params={"limit": "1", "next_token": token}))
        self.assertEqual(resp["statusCode"], 200, corpo)
        chave = self.table.calls[-1]["ExclusiveStartKey"]
        self.assertEqual(chave["device_id"], DEVICE)
        self.assertEqual(int(chave["timestamp"]), T0 - 60)

    def test_cursor_guarda_estacao_pessoa_periodo_e_hora_e_nada_alem_disso(self):
        token = self._primeira_pagina(start_time=str(T0 - 3600), end_time=str(T0))
        env = _abre(token)
        self.assertEqual(set(env), {"p", "s"})
        self.assertEqual(set(env["p"]), {"lek", "d", "u", "st", "et", "t"})
        self.assertEqual((env["p"]["d"], env["p"]["u"], env["p"]["st"], env["p"]["et"], env["p"]["t"]),
                         (DEVICE, base.UID_DONO, T0 - 3600, T0, AGORA))
        self.assertRegex(env["s"], r"^[0-9a-f]{64}$")

    def test_cursor_de_consulta_por_periodo_vale_so_para_o_mesmo_periodo(self):
        periodo = {"start_time": str(T0 - 3600), "end_time": str(T0)}
        token = self._primeira_pagina(**periodo)
        resp, corpo = self.chamar(base._evento(params=dict(periodo, limit="1", next_token=token)))
        self.assertEqual(resp["statusCode"], 200, corpo)
        self.assertEqual(int(self.table.calls[-1]["ExclusiveStartKey"]["timestamp"]), T0 - 60)
        self._recusado(token, params={"start_time": str(T0 - 7200), "end_time": str(T0)})
        self._recusado(token, params={"start_time": str(T0 - 3600), "end_time": str(T0 - 10)})
        self._recusado(token)  # o mesmo cursor numa consulta sem período

    def test_cursor_de_consulta_sem_periodo_nao_vale_numa_consulta_por_periodo(self):
        token = self._primeira_pagina()
        self._recusado(token, params={"start_time": str(T0 - 3600), "end_time": str(T0)})

    def test_assinatura_alterada_e_recusada(self):
        env = _abre(self._primeira_pagina())
        trocado = dict(env, s=("0" if env["s"][0] != "0" else "1") + env["s"][1:])
        self._recusado(_fecha(trocado))
        self._recusado(_fecha(dict(env, s="")))
        self._recusado(_fecha(dict(env, s=env["s"].upper())))

    def test_conteudo_alterado_com_a_assinatura_antiga_e_recusado(self):
        env = _abre(self._primeira_pagina())
        for nome, mexe in (
            ("ponto de retomada", lambda p: p["lek"].update({"timestamp": T0 - 86400})),
            ("estação", lambda p: p.update({"d": "OUTRA_ESTACAO"})),
            ("pessoa", lambda p: p.update({"u": base.UID_OUTRO})),
            ("hora de emissão", lambda p: p.update({"t": AGORA + 30})),
            ("campo a mais", lambda p: p.update({"admin": True})),
        ):
            p = json.loads(json.dumps(env["p"]))
            mexe(p)
            with self.subTest(nome):
                self._recusado(_fecha({"p": p, "s": env["s"]}))

    def test_cursor_mal_formado_e_recusado(self):
        env = _abre(self._primeira_pagina())
        for nome, token in (
            ("sem assinatura", _fecha({"p": env["p"]})),
            ("sem conteúdo", _fecha({"s": env["s"]})),
            ("conteúdo que não é objeto", _fecha({"p": "x", "s": env["s"]})),
            ("lista no lugar do envelope", _fecha([env["p"], env["s"]])),
            ("texto que não é Base64", "%%%"),
            ("Base64 que não é JSON", base64.urlsafe_b64encode(b"nao e json").decode()),
            ("grande demais", "A" * 2049),
        ):
            with self.subTest(nome):
                self._recusado(token)

    def test_cursor_vence_depois_do_prazo(self):
        token = self._primeira_pagina()
        self.relogio.agora = AGORA + self.mod.TOKEN_TTL_SEC
        resp, _ = self.chamar(base._evento(params={"limit": "1", "next_token": token}))
        self.assertEqual(resp["statusCode"], 200, "no último segundo do prazo ainda vale")
        self.relogio.agora = AGORA + self.mod.TOKEN_TTL_SEC + 1
        self._recusado(token)

    def test_cursor_emitido_no_futuro_e_recusado(self):
        token = self._primeira_pagina()
        self.relogio.agora = AGORA - 60
        self.assertEqual(self.chamar(base._evento(params={"limit": "1", "next_token": token}))[0]["statusCode"], 200)
        self.relogio.agora = AGORA - 61
        self._recusado(token)

    def test_cursor_assinado_para_outra_estacao_nao_abre_esta(self):
        """Quem tem acesso a duas estações não usa o cursor de uma para ler a outra."""
        de_outra = self.mod._encode_next_token({"device_id": "OUTRA_ESTACAO", "timestamp": T0 - 60},
                                               "OUTRA_ESTACAO", base.UID_DONO)
        aviso = self._recusado(de_outra)
        self.assertIn("dispositivo", aviso["error"])

    def test_cursor_com_ponto_de_retomada_de_outra_estacao_e_recusado(self):
        for nome, lek in (
            ("outra estação", {"device_id": "OUTRA_ESTACAO", "timestamp": T0 - 60}),
            ("sem estação", {"timestamp": T0 - 60}),
            ("sem horário", {"device_id": DEVICE}),
            ("horário verdadeiro/falso", {"device_id": DEVICE, "timestamp": True}),
            ("não é objeto", "x"),
        ):
            with self.subTest(nome):
                self._recusado(self.mod._encode_next_token(lek, DEVICE, base.UID_DONO))

    def test_ponto_de_retomada_fora_do_periodo_pedido_e_recusado(self):
        periodo = {"start_time": str(T0 - 3600), "end_time": str(T0)}
        for ts in (T0 - 3601, T0 + 1):
            token = self.mod._encode_next_token({"device_id": DEVICE, "timestamp": ts}, DEVICE, base.UID_DONO,
                                                T0 - 3600, T0)
            with self.subTest(ts=ts):
                self._recusado(token, params=periodo)
        for ts in (T0 - 3600, T0):  # as duas bordas valem
            token = self.mod._encode_next_token({"device_id": DEVICE, "timestamp": ts}, DEVICE, base.UID_DONO,
                                                T0 - 3600, T0)
            resp, corpo = self.chamar(base._evento(params=dict(periodo, limit="1", next_token=token)))
            self.assertEqual(resp["statusCode"], 200, corpo)

    def test_cursor_do_convidado_nao_serve_para_o_titular_nem_o_contrario(self):
        do_titular = self._primeira_pagina()
        resp, corpo = self.chamar(base._evento(uid=base.UID_CONV, demo=True, params={"limit": "1"}))
        self.assertEqual(resp["statusCode"], 200, corpo)
        do_convidado = corpo["next_token"]
        self._recusado(do_titular, uid=base.UID_CONV, demo=True)
        self._recusado(do_convidado)

    def test_cursor_de_quem_perdeu_o_acesso_nem_chega_a_ser_lido(self):
        token = self._primeira_pagina()
        self.db.docs["devices/" + DEVICE]["owner_uid"] = base.UID_OUTRO
        self.mod._ownership_cache.clear()
        antes = len(self.table.calls)
        resp, _ = self.chamar(base._evento(params={"limit": "1", "next_token": token}))
        self.assertEqual(resp["statusCode"], 403)
        self.assertEqual(len(self.table.calls), antes)

    def test_sem_a_chave_do_servidor_o_cursor_nao_e_aceito_nem_emitido(self):
        token = self._primeira_pagina()
        self.mod._token_hmac_key_cache = None
        os.environ.pop("TOKEN_SECRET", None)
        aviso = self._recusado(token)
        self.assertIn("TOKEN_SECRET", aviso["error"])
        # Primeira página com mais dados e sem chave: a função não inventa um cursor sem assinatura.
        resp, corpo = self.chamar(base._evento(params={"limit": "1"}))
        self.assertNotEqual(resp["statusCode"], 200, corpo)
        self.assertNotIn("next_token", corpo)

    def test_segredo_do_cursor_nunca_aparece_no_log_nem_na_resposta(self):
        token = self._primeira_pagina()
        self._recusado(token[:-4] + "AAAA")
        self.assertNotIn("segredo-de-teste", self.ultimo_log)


class TestChaveDoCursor(unittest.TestCase):
    def setUp(self):
        self.mod = base._load()
        self.mod._token_hmac_key_cache = None
        self._antes = os.environ.get("TOKEN_SECRET")
        self.addCleanup(self._volta)

    def _volta(self):
        if self._antes is None:
            os.environ.pop("TOKEN_SECRET", None)
        else:
            os.environ["TOKEN_SECRET"] = self._antes

    def test_chave_vem_da_variavel_e_fica_guardada(self):
        import hashlib
        os.environ["TOKEN_SECRET"] = "  valor-de-teste-com-16-ou-mais  "
        chave = self.mod._get_token_hmac_key()
        self.assertEqual(chave, hashlib.sha256(b"valor-de-teste-com-16-ou-mais").digest())
        os.environ["TOKEN_SECRET"] = "outro-valor-de-teste-bem-comprido"
        self.assertEqual(self.mod._get_token_hmac_key(), chave, "a chave não muda no meio da vida do contêiner")

    def test_chave_ausente_ou_curta_recusa_em_vez_de_assinar_fraco(self):
        for valor in (None, "", "   ", "curta-demais-15"):
            self.mod._token_hmac_key_cache = None
            if valor is None:
                os.environ.pop("TOKEN_SECRET", None)
            else:
                os.environ["TOKEN_SECRET"] = valor
            with self.subTest(valor=valor), self.assertRaises(RuntimeError) as erro:
                self.mod._get_token_hmac_key()
            self.assertNotIn("curta-demais", str(erro.exception))
        os.environ["TOKEN_SECRET"] = "exatamente-16-ok"
        self.assertEqual(len(self.mod._get_token_hmac_key()), 32)

    def test_chave_guardada_no_cofre_de_parametros(self):
        pedidos = []

        def _cofre(caminho, regiao, cfg):
            pedidos.append(caminho)
            return {"SecretString": "  valor-guardado-no-cofre-de-teste \n"}

        self.mod._agro_fetch_secret_or_ssm = _cofre
        os.environ["TOKEN_SECRET"] = "/agrosmart/exemplo/token"
        import hashlib
        self.assertEqual(self.mod._get_token_hmac_key(), hashlib.sha256(b"valor-guardado-no-cofre-de-teste").digest())
        self.mod._get_token_hmac_key()
        self.assertEqual(pedidos, ["/agrosmart/exemplo/token"], "o cofre é consultado uma vez só")

    def test_parametro_do_cofre_vazio_ou_curto_recusa(self):
        os.environ["TOKEN_SECRET"] = "/agrosmart/exemplo/token"
        for resposta in ({}, {"SecretString": ""}, {"SecretString": "curto"}, {"SecretString": None}):
            self.mod._token_hmac_key_cache = None
            self.mod._agro_fetch_secret_or_ssm = lambda *a, _r=resposta: _r
            with self.subTest(resposta=resposta), self.assertRaises(RuntimeError):
                self.mod._get_token_hmac_key()


# ====================================================================================== partida
class _Boto3Falso:
    """Registra quais clientes foram criados e o que cada um recebeu."""

    def __init__(self, ssm_valor="valor-do-parametro", erro=None):
        self.criados, self.chamadas, self.ssm_valor, self.erro = [], [], ssm_valor, erro

    def client(self, servico, **kw):
        self.criados.append((servico, kw.get("region_name")))
        pai = self

        class _Cliente:
            def get_parameter(self, **k):
                pai.chamadas.append(("ssm.get_parameter", k))
                if pai.erro:
                    raise pai.erro
                return {"Parameter": {"Value": pai.ssm_valor}}

            def get_secret_value(self, **k):
                pai.chamadas.append(("secretsmanager.get_secret_value", k))
                if pai.erro:
                    raise pai.erro
                return {"SecretString": pai.ssm_valor}

        return _Cliente()


class _FirebaseFalso:
    def __init__(self, apps=None, falha_ao_iniciar=None, falha_no_cliente=None):
        self._apps = list(apps or [])
        self.iniciado_com, self.falha_ao_iniciar, self.falha_no_cliente = [], falha_ao_iniciar, falha_no_cliente
        self.clientes = 0
        pai = self

        class _Credenciais:
            @staticmethod
            def Certificate(obj):
                return ("certificado", obj.get("project_id"))

        class _Firestore:
            @staticmethod
            def client():
                if pai.falha_no_cliente:
                    raise pai.falha_no_cliente
                pai.clientes += 1
                return "cliente-%d" % pai.clientes

        self.credentials, self.firestore = _Credenciais, _Firestore

    def initialize_app(self, cred=None):
        if self.falha_ao_iniciar:
            raise self.falha_ao_iniciar
        self.iniciado_com.append(cred)
        self._apps.append("app")


class _BasePartida(unittest.TestCase):
    VARS = ("FIREBASE_SA_SECRET_ARN", "GCP_SECRET_ARN", "FIREBASE_SERVICE_ACCOUNT_JSON")

    def setUp(self):
        self.mod = base._load()
        self._antes = {k: os.environ.get(k) for k in self.VARS}
        for k in self.VARS:
            os.environ.pop(k, None)
        self.addCleanup(self._volta)
        self.mono = [1000.0]
        self.relogio = base._Relogio(AGORA)
        self.relogio.monotonic = lambda: self.mono[0]
        self.mod.time = self.relogio

    def _volta(self):
        for k, v in self._antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _com_log(self, fn, *a, **k):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            resultado = fn(*a, **k)
        self.ultimo_log = saida.getvalue()
        return resultado

    def _liga_firebase(self, **kw):
        fb = _FirebaseFalso(**kw)
        self.mod.FIREBASE_AVAILABLE = True
        self.mod.firebase_admin, self.mod.credentials, self.mod.firestore = fb, fb.credentials, fb.firestore
        return fb


class TestCofreDeSegredos(_BasePartida):
    def test_caminho_que_comeca_com_barra_vai_ao_cofre_de_parametros_decifrando(self):
        boto = _Boto3Falso()
        self.mod.boto3 = boto
        self.mod._agro_ssm_client = None
        resp = self.mod._agro_fetch_secret_or_ssm("  /agrosmart/exemplo/sa  ", "us-east-2", None)
        self.assertEqual(resp, {"SecretString": "valor-do-parametro"})
        self.assertEqual(boto.chamadas, [("ssm.get_parameter", {"Name": "/agrosmart/exemplo/sa", "WithDecryption": True})])
        self.mod._agro_fetch_secret_or_ssm("/agrosmart/exemplo/outro", "us-east-2", None)
        self.assertEqual(boto.criados, [("ssm", "us-east-2")], "o cliente é criado uma vez e reaproveitado")

    def test_qualquer_outro_identificador_vai_ao_cofre_de_segredos(self):
        boto = _Boto3Falso()
        self.mod.boto3 = boto
        resp = self.mod._agro_fetch_secret_or_ssm("nome-do-segredo-de-exemplo", "us-east-2", None)
        self.assertEqual(resp, {"SecretString": "valor-do-parametro"})
        self.assertEqual(boto.chamadas, [("secretsmanager.get_secret_value", {"SecretId": "nome-do-segredo-de-exemplo"})])

    def test_erro_do_cofre_sobe_para_quem_chamou(self):
        self.mod.boto3 = _Boto3Falso(erro=base._ClientError("AccessDeniedException"))
        self.mod._agro_ssm_client = None
        with self.assertRaises(base._ClientError):
            self.mod._agro_fetch_secret_or_ssm("/agrosmart/exemplo/sa", "us-east-2", None)


class TestCargaDaCredencial(_BasePartida):
    def test_sem_configuracao_nenhuma_devolve_vazio_sem_consultar_cofre(self):
        self.mod._agro_fetch_secret_or_ssm = lambda *a: self.fail("não pode consultar o cofre")
        self.assertIsNone(self._com_log(self.mod._load_service_account_json))
        self.assertEqual(_logs(self.ultimo_log), [])

    def test_credencial_na_variavel_de_ambiente(self):
        os.environ["FIREBASE_SERVICE_ACCOUNT_JSON"] = json.dumps({"project_id": "projeto-exemplo", "x": MARCA})
        obj = self._com_log(self.mod._load_service_account_json)
        self.assertEqual(obj["project_id"], "projeto-exemplo")
        os.environ.pop("FIREBASE_SERVICE_ACCOUNT_JSON")
        self.assertIs(self.mod._load_service_account_json(), obj, "fica guardada na memória do contêiner")
        self.assertNotIn(MARCA, self.ultimo_log)

    def test_credencial_ilegivel_na_variavel_vira_erro_no_log_sem_o_conteudo(self):
        os.environ["FIREBASE_SERVICE_ACCOUNT_JSON"] = '{"project_id": "%s' % MARCA
        self.assertIsNone(self._com_log(self.mod._load_service_account_json))
        (erro,) = _logs(self.ultimo_log)
        self.assertEqual((erro["level"], erro["event_name"]), ("ERROR", "firebase_sa_env_json_invalid"))
        self.assertNotIn(MARCA, self.ultimo_log)

    def test_credencial_no_cofre_em_texto_e_em_binario(self):
        conteudo = json.dumps({"project_id": "projeto-exemplo", "x": MARCA})
        for nome, resposta in (
            ("texto", {"SecretString": conteudo}),
            ("binário", {"SecretBinary": base64.b64encode(conteudo.encode())}),
        ):
            self.mod._cached_sa_obj = None
            pedidos = []
            self.mod._agro_fetch_secret_or_ssm = lambda arn, *a, _r=resposta, _p=pedidos: (_p.append(arn), _r)[1]
            os.environ["FIREBASE_SA_SECRET_ARN"] = "/agrosmart/exemplo/sa"
            with self.subTest(nome):
                obj = self._com_log(self.mod._load_service_account_json)
                self.assertEqual(obj["project_id"], "projeto-exemplo")
                self._com_log(self.mod._load_service_account_json)
                self.assertEqual(pedidos, ["/agrosmart/exemplo/sa"], "uma consulta ao cofre por contêiner")
                self.assertNotIn(MARCA, self.ultimo_log)

    def test_nome_antigo_da_variavel_do_cofre_ainda_vale_e_o_novo_tem_prioridade(self):
        pedidos = []
        self.mod._agro_fetch_secret_or_ssm = lambda arn, *a: (pedidos.append(arn), {"SecretString": "{}"})[1]
        os.environ["GCP_SECRET_ARN"] = "/agrosmart/exemplo/antigo"
        self._com_log(self.mod._load_service_account_json)
        self.mod._cached_sa_obj = None
        os.environ["FIREBASE_SA_SECRET_ARN"] = "/agrosmart/exemplo/novo"
        self._com_log(self.mod._load_service_account_json)
        self.assertEqual(pedidos, ["/agrosmart/exemplo/antigo", "/agrosmart/exemplo/novo"])

    def test_cofre_configurado_ignora_a_variavel_com_a_credencial(self):
        """Com o cofre configurado, uma falha dele NÃO cai para a credencial da variável (nem para a padrão)."""
        os.environ["FIREBASE_SA_SECRET_ARN"] = "/agrosmart/exemplo/sa"
        os.environ["FIREBASE_SERVICE_ACCOUNT_JSON"] = json.dumps({"project_id": "da-variavel"})

        def _falha(*a):
            raise base._ClientError("AccessDeniedException", "detalhe-interno " + MARCA)

        self.mod._agro_fetch_secret_or_ssm = _falha
        self.assertIsNone(self._com_log(self.mod._load_service_account_json))
        (erro,) = _logs(self.ultimo_log)
        self.assertEqual((erro["level"], erro["event_name"]), ("ERROR", "secret_fetch_failed"))
        # Anotado no TEL-TEST-GAP-01: o campo `error` deste log leva o texto do erro da AWS como veio
        # (na AWS de verdade ele cita o papel e o recurso). Este teste não fixa esse texto de propósito.

    def test_resposta_do_cofre_vazia_ou_que_nao_e_json(self):
        os.environ["FIREBASE_SA_SECRET_ARN"] = "/agrosmart/exemplo/sa"
        for resposta in ({}, {"SecretString": ""}, {"SecretString": "nao-e-json " + MARCA}):
            self.mod._cached_sa_obj = None
            self.mod._agro_fetch_secret_or_ssm = lambda *a, _r=resposta: _r
            with self.subTest(resposta=list(resposta)):
                self.assertIsNone(self._com_log(self.mod._load_service_account_json))
                self.assertNotIn(MARCA, self.ultimo_log)


class TestClienteDoFirestore(_BasePartida):
    def test_sem_a_biblioteca_do_firebase_nao_ha_cliente(self):
        self.mod.FIREBASE_AVAILABLE = False
        self.mod._load_service_account_json = lambda: self.fail("não pode carregar credencial")
        self.assertIsNone(self.mod._get_firestore())

    def test_credencial_do_cofre_inicia_o_firebase_uma_vez(self):
        fb = self._liga_firebase()
        os.environ["FIREBASE_SA_SECRET_ARN"] = "/agrosmart/exemplo/sa"
        self.mod._agro_fetch_secret_or_ssm = lambda *a: {"SecretString": json.dumps({"project_id": "projeto-exemplo"})}
        cliente = self._com_log(self.mod._get_firestore)
        self.assertEqual(cliente, "cliente-1")
        self.assertEqual(fb.iniciado_com, [("certificado", "projeto-exemplo")])
        self.assertEqual(self._com_log(self.mod._get_firestore), "cliente-1")
        self.assertEqual((fb.clientes, len(fb.iniciado_com)), (1, 1), "o cliente é reaproveitado entre pedidos")

    def test_sem_cofre_e_sem_variavel_usa_a_credencial_padrao_do_ambiente(self):
        fb = self._liga_firebase()
        self.assertEqual(self._com_log(self.mod._get_firestore), "cliente-1")
        self.assertEqual(fb.iniciado_com, [None])

    def test_firebase_ja_iniciado_nao_e_iniciado_de_novo(self):
        fb = self._liga_firebase(apps=["app-existente"])
        self.mod._load_service_account_json = lambda: self.fail("não precisa da credencial")
        self.assertEqual(self.mod._get_firestore(), "cliente-1")
        self.assertEqual(fb.iniciado_com, [])

    def test_cofre_fora_do_ar_espera_15_s_antes_de_tentar_de_novo(self):
        fb = self._liga_firebase()
        os.environ["FIREBASE_SA_SECRET_ARN"] = "/agrosmart/exemplo/sa"
        tentativas = []

        def _falha(*a):
            tentativas.append(self.mono[0])
            raise base._ClientError("ThrottlingException")

        self.mod._agro_fetch_secret_or_ssm = _falha
        self.assertIsNone(self._com_log(self.mod._get_firestore))
        self.assertEqual(fb.iniciado_com, [], "sem credencial do cofre, NÃO inicia com a credencial padrão")
        for passo in (0.1, 5.0, 14.9):
            self.mono[0] = 1000.0 + passo
            self.assertIsNone(self._com_log(self.mod._get_firestore))
        self.assertEqual(tentativas, [1000.0], "dentro da espera não consulta o cofre de novo")
        self.assertEqual(self.mod.FIRESTORE_INIT_RETRY_COOLDOWN_SEC, 15.0)
        # passada a espera, com o cofre de volta, o cliente nasce
        self.mono[0] = 1015.0
        self.mod._agro_fetch_secret_or_ssm = lambda *a: {"SecretString": json.dumps({"project_id": "projeto-exemplo"})}
        self.assertEqual(self._com_log(self.mod._get_firestore), "cliente-1")

    def test_falha_ao_iniciar_o_firebase_tambem_espera_e_nao_mostra_a_credencial(self):
        fb = self._liga_firebase(falha_ao_iniciar=ValueError("certificado inválido"))
        os.environ["FIREBASE_SERVICE_ACCOUNT_JSON"] = json.dumps({"project_id": "projeto-exemplo", "x": MARCA})
        self.assertIsNone(self._com_log(self.mod._get_firestore))
        (erro,) = [x for x in _logs(self.ultimo_log) if x["level"] == "ERROR"]
        self.assertEqual(erro["event_name"], "firebase_init_failed")
        self.assertNotIn(MARCA, self.ultimo_log)
        fb.falha_ao_iniciar = None
        self.mono[0] = 1014.0
        self.assertIsNone(self._com_log(self.mod._get_firestore), "ainda na espera")
        self.mono[0] = 1016.0
        self.assertEqual(self._com_log(self.mod._get_firestore), "cliente-1")

    def test_falha_ao_criar_o_cliente_tambem_espera(self):
        fb = self._liga_firebase(falha_no_cliente=RuntimeError("sem rede"))
        self.assertIsNone(self._com_log(self.mod._get_firestore))
        fb.falha_no_cliente = None
        self.assertIsNone(self._com_log(self.mod._get_firestore), "ainda na espera")
        self.mono[0] = 1020.0
        self.assertEqual(self._com_log(self.mod._get_firestore), "cliente-1")


# ====================================================================================== validação do pedido
class TestEntradaDoPedido(base._Base):
    def _400(self, params, trecho, **kw):
        antes = len(self.table.calls)
        ev = base._evento(**kw)
        ev["queryStringParameters"] = params
        resp, corpo = self.chamar(ev)
        self.assertEqual(resp["statusCode"], 400, (params, corpo))
        self.assertIn(trecho, corpo["error"])
        self.assertEqual(len(self.table.calls), antes, "nada é lido com pedido inválido")
        self.assertEqual(self.db.reads, [], "nem a posse é consultada")

    def test_estacao_ausente_ou_invalida(self):
        for params in (None, {}, {"device_id": ""}, {"device_id": "   "}, {"device_id": 7}):
            self._400(params, "device_id obrigatório")
        for ruim in ("a/b", "x y", "../devices", "ESTACAO;DROP", "é"):
            self._400({"device_id": ruim}, "device_id inválido")

    def test_periodo_pela_metade_ou_ilegivel(self):
        self._400({"device_id": DEVICE, "start_time": str(T0)}, "Informe ambos")
        self._400({"device_id": DEVICE, "end_time": str(T0)}, "Informe ambos")
        for inicio, fim in (("abc", str(T0)), (str(T0), "1.5"), ("nan", str(T0))):
            with self.subTest(inicio=inicio, fim=fim):
                antes = len(self.table.calls)
                resp, corpo = self.chamar(base._evento(params={"start_time": inicio, "end_time": fim}))
                self.assertEqual(resp["statusCode"], 400, corpo)
                self.assertIn("inválido", corpo["error"])
                self.assertEqual(len(self.table.calls), antes)
        for inicio, fim in (("0", str(T0)), (str(T0), "-5")):
            resp, corpo = self.chamar(base._evento(params={"start_time": inicio, "end_time": fim}))
            self.assertEqual(resp["statusCode"], 400, corpo)
            self.assertIn("inteiros positivos", corpo["error"])

    def test_periodo_invertido_e_arrumado(self):
        resp, corpo = self.chamar(base._evento(params={"start_time": str(T0), "end_time": str(T0 - 3600)}))
        self.assertEqual(resp["statusCode"], 200, corpo)
        condicao = repr(self.table.calls[-1]["KeyConditionExpression"].desc)
        self.assertEqual(len(self.table.calls), 1)
        self.assertIn("and", condicao)

    def test_limite_e_reducao_de_pontos_invalidos(self):
        for limite in ("abc", "1.5", "nan", "inf"):
            self._400({"device_id": DEVICE, "limit": limite}, "limit inválido")
        periodo = {"device_id": DEVICE, "start_time": str(T0 - 3600), "end_time": str(T0)}
        for ds in ("0", "-3", "abc", "2.5"):
            self._400(dict(periodo, downsample=ds), "downsample inválido")

    def test_limite_fora_da_faixa_e_trazido_para_a_faixa(self):
        self.chamar(base._evento(params={"limit": "0"}))
        self.assertEqual(self.table.calls[-1]["Limit"], 1)
        self.chamar(base._evento(params={"limit": "-10"}))
        self.assertEqual(self.table.calls[-1]["Limit"], 1)
        self.chamar(base._evento(params={"limit": "999999"}))
        self.assertLessEqual(self.table.calls[-1]["Limit"], self.mod.MAX_LIMIT)
        self.assertGreater(self.table.calls[-1]["Limit"], 1)

    def test_resumo_so_com_periodo_sem_cursor_e_com_fuso_valido(self):
        self._400({"device_id": DEVICE, "agg": "media"}, "agg inválido")
        self._400({"device_id": DEVICE, "agg": "auto"}, "agg exige")
        periodo = {"device_id": DEVICE, "start_time": str(T0 - 3600), "end_time": str(T0), "agg": "auto"}
        self._400(dict(periodo, next_token="x"), "não aceita next_token")
        for tz in ("abc", "7", "-721", "841", "1.5"):
            self._400(dict(periodo, tz=tz), "tz inválido")

    def test_preflight_responde_sem_autenticacao_e_sem_ler_nada(self):
        resp, corpo = self.chamar({"httpMethod": "OPTIONS", "headers": {"Origin": base.OFICIAL}})
        self.assertEqual((resp["statusCode"], corpo), (200, {"ok": True}))
        resp, _ = self.chamar({"requestContext": {"http": {"method": "options"}}, "headers": {"Origin": base.OFICIAL}})
        self.assertEqual(resp["statusCode"], 200)
        self.assertEqual((self.table.calls, self.db.reads), ([], []))

    def test_sem_usuario_e_401_e_passe_em_resgate_e_403(self):
        for uid in ("", "user", "demo-pass-claim", None):
            ev = base._evento()
            ev["requestContext"]["authorizer"] = {"uid": uid} if uid is not None else {}
            resp, _ = self.chamar(ev)
            self.assertEqual(resp["statusCode"], 401, uid)
        ev = base._evento()
        ev["requestContext"]["authorizer"]["auth_mode"] = "demo_pass_claim"
        self.assertEqual(self.chamar(ev)[0]["statusCode"], 403)
        self.assertEqual((self.table.calls, self.db.reads), ([], []))


# ====================================================================================== peças pequenas
class TestPecasPequenas(base._Base):
    def test_conversao_de_inteiro(self):
        m = self.mod
        for valor, esperado in ((None, 9), ("", 9), ("  ", 9), ([], 9), (5, 5), (5.0, 5), ("5", 5), (" 5.0 ", 5),
                                ("1e2", 100), (-3, -3)):
            self.assertEqual(m._parse_int(valor, default=9), esperado, repr(valor))
        for valor in (True, False, 1.5, float("nan"), float("inf"), "1.5", "nan", "inf", "abc"):
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                m._parse_int(valor, default=9)

    def test_tempo_restante_da_execucao(self):
        m = self.mod

        class _Ctx:
            def __init__(self, ms):
                self.ms = ms

            def get_remaining_time_in_millis(self):
                if isinstance(self.ms, Exception):
                    raise self.ms
                return self.ms

        self.assertTrue(m._has_enough_lambda_time(None))
        self.assertTrue(m._has_enough_lambda_time(object()))
        self.assertTrue(m._has_enough_lambda_time(_Ctx(m.SAFE_REMAINING_TIME_MS + 1)))
        self.assertFalse(m._has_enough_lambda_time(_Ctx(m.SAFE_REMAINING_TIME_MS)))
        self.assertFalse(m._has_enough_lambda_time(_Ctx(0)))
        self.assertTrue(m._has_enough_lambda_time(_Ctx(RuntimeError("x"))), "na dúvida, segue (o teto de páginas limita)")

    def test_usuario_vem_so_do_que_o_autorizador_gravou(self):
        m = self.mod
        vazio = m._extract_auth_context("x")
        self.assertEqual((vazio["user_uid"], vazio["is_demo"]), ("", "false"))
        self.assertEqual(m._extract_auth_context({"requestContext": {"authorizer": "x"}})["user_uid"], "")
        por_jwt = m._extract_auth_context({"requestContext": {"authorizer": {"jwt": {"claims": {"sub": " abc "}}}}})
        self.assertEqual(por_jwt["user_uid"], "abc")
        self.assertEqual(m._extract_auth_context({"requestContext": {"authorizer": {"jwt": {"claims": "x"}}}})["user_uid"], "")
        # o cabeçalho e os parâmetros do pedido não entram na identidade
        ev = {"headers": {"x-user-id": "abc"}, "queryStringParameters": {"uid": "abc"}, "requestContext": {}}
        self.assertEqual(m._extract_auth_context(ev)["user_uid"], "")
        so_o_texto_true = m._extract_auth_context({"requestContext": {"authorizer": {"uid": "a", "is_demo": "1"}}})
        self.assertEqual(so_o_texto_true["is_demo"], "false")

    def test_posse_recusas_que_nao_tinham_teste(self):
        m = self.mod
        self.assertFalse(m._assert_device_ownership(DEVICE, ""))
        self.assertEqual(self.db.reads, [], "sem usuário, nem consulta")
        conv = dict(user_uid=base.UID_CONV, caller_is_demo_jwt=True)
        self.assertFalse(m._assert_device_ownership(DEVICE, caller_demo_sid=base.SID_CONV,
                                                    caller_demo_device_id="OUTRA_ESTACAO", **conv))
        self.assertFalse(m._assert_device_ownership(DEVICE, caller_demo_sid=base.SID_CONV, caller_demo_device_id="",
                                                    **conv))
        self.assertFalse(m._assert_device_ownership(DEVICE, caller_demo_sid="", caller_demo_device_id=DEVICE, **conv))
        self.assertEqual(self.db.reads, [], "convidado de outra estação ou sem sessão: recusa sem consultar")
        passe = "devices/" + DEVICE + "/private/demo_auth"
        self.db.docs[passe]["expires_epoch"] = "amanhã"
        self.assertFalse(m._assert_device_ownership(DEVICE, caller_demo_sid=base.SID_CONV, caller_demo_device_id=DEVICE,
                                                    **conv))
        del self.db.docs[passe]
        self.assertFalse(m._assert_device_ownership(DEVICE, caller_demo_sid=base.SID_CONV, caller_demo_device_id=DEVICE,
                                                    **conv))
        with self.assertRaises(m._OwnershipCheckUnavailable):
            m._get_firestore = lambda: None
            m._assert_device_ownership(DEVICE, base.UID_DONO)

    def test_reducao_uniforme_de_pontos_guarda_o_primeiro_e_o_ultimo(self):
        m = self.mod
        itens = [{"n": i} for i in range(10)]
        self.assertIs(m._downsample_items_uniform(itens, 0), itens)
        self.assertIs(m._downsample_items_uniform(itens, 10), itens)
        self.assertIs(m._downsample_items_uniform(itens, 50), itens)
        self.assertEqual(m._downsample_items_uniform(itens, 1), [{"n": 0}])
        for alvo in (2, 3, 4, 7, 9):
            reduzido = m._downsample_items_uniform(itens, alvo)
            ns = [x["n"] for x in reduzido]
            self.assertEqual((ns[0], ns[-1]), (0, 9), alvo)
            self.assertLessEqual(len(ns), alvo)
            self.assertEqual(ns, sorted(set(ns)), "sem repetir e na ordem")

    def test_limite_em_memoria_quando_o_dynamodb_falha(self):
        m = self.mod
        m._ram_rate_windows.clear()
        self.assertTrue(m._consume_ram_rate_window("k", 100, 2, 1))
        self.assertTrue(m._consume_ram_rate_window("k", 100, 2, 1))
        self.assertFalse(m._consume_ram_rate_window("k", 100, 2, 1))
        self.assertTrue(m._consume_ram_rate_window("k", 101, 2, 1), "janela nova zera a conta")
        self.assertFalse(m._consume_ram_rate_window("k", 101, 2, 5), "custo maior que o que sobra não passa")
        teto = m.MAX_TRACKED_RATE_KEYS
        for i in range(teto + 20):
            m._consume_ram_rate_window("chave-%d" % i, 200, 2, 1)
        self.assertLessEqual(len(m._ram_rate_windows), teto, "a memória do limite não cresce sem fim")


if __name__ == "__main__":
    unittest.main()
