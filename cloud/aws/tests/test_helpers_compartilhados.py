"""
AgroSmart V5 - guarda dos trechos copiados entre as Lambdas Python (TA-07). So le o codigo (AST): sem importar as
funcoes, sem rede e sem AWS/Google.

Por que existe: cada Lambda e um pacote separado, sem camada de codigo nosso (decisao registrada: uma camada comum faria
uma mudanca derrubar as cinco de uma vez). O preco e a copia, e copia diverge em silencio. Aconteceu com a mascara do UID:
a SendCommand 5.46.0 parou de gravar o UID inteiro no log e a GetTelemetry continuou gravando ate a 5.30.0 (LOG-MIN-01).

  1. _agro_fetch_secret_or_ssm (leitura dos segredos) e IDENTICA nas cinco funcoes que falam com o Firestore.
  2. O _log e diferente em cada uma de proposito (nome, versao, contexto), entao ali a guarda e de CONTRATO:
     quem conhece o usuario mascara dentro do _log; quem nao mascara nunca recebe identidade na chamada.

Rodar (da raiz do repositorio): python -B backend/tests/test_helpers_compartilhados.py
"""
import ast
import os
import re
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# P-A (08/12): no repositorio publico a pasta das Lambdas se chama "lambdas" (cloud/aws/lambdas).
LAMBDAS = os.path.join(RAIZ, "LambdasFuncs" if os.path.isdir(os.path.join(RAIZ, "LambdasFuncs")) else "lambdas")

COM_SEGREDO = ("AgroSmart_Scheduler_Logic", "AgroSmart_V5_AckToFirestore", "AgroSmart_V5_GetTelemetry",
               "AgroSmart_V5_PresenceToFirestore", "AgroSmart_V5_SendCommand")
# Nome de variavel ou de campo que carrega a identidade de alguem.
IDENTIDADE = re.compile(r"(^|_)(uid|user_id|email|e_mail|phone|telefone|id_token|jwt|authorization)$", re.I)
# has_email, caller_is_demo_jwt: respondem sim ou nao, nao dizem quem e.
SIM_OU_NAO = re.compile(r"(^|_)(has|is|tem)_", re.I)
# Chamadas que transformam a identidade em algo que nao a revela.
MASCARAS = re.compile(r"^(_uid8|_uid_hash|_hash_\w+|_mask\w*|bool|len|type)$")
# Campos crus que o proprio _log troca por uid8/uid_hash antes de imprimir (so nas funcoes que mascaram).
CAMPOS_QUE_O_LOG_MASCARA = {"user_id", "demo_uid"}


def _arquivos(funcao):
    for pasta, _subs, nomes in os.walk(os.path.join(LAMBDAS, funcao)):
        for nome in sorted(nomes):
            if nome.endswith(".py"):
                yield os.path.join(pasta, nome)


def _arvore(caminho):
    with open(caminho, encoding="utf-8") as fh:
        return ast.parse(fh.read(), caminho)


def _principal(funcao):
    return _arvore(os.path.join(LAMBDAS, funcao, funcao + ".py"))


def _funcoes_python():
    return sorted(n for n in os.listdir(LAMBDAS) if os.path.isfile(os.path.join(LAMBDAS, n, n + ".py")))


def _definicao(arvore, nome):
    achadas = [n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name == nome]
    return achadas[0] if len(achadas) == 1 else None


def _sem_docstring(fn):
    corpo = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
    return "\n".join(ast.dump(n) for n in [fn.args, *corpo])


def _nome_chamado(no):
    return getattr(no.func, "id", getattr(no.func, "attr", ""))


def _mascara_no_log(arvore):
    """O _log desta funcao chama alguma mascara de UID?"""
    log = _definicao(arvore, "_log")
    return log is not None and any(isinstance(n, ast.Call) and re.search(r"uid", _nome_chamado(n)) for n in ast.walk(log))


def _e_identidade(nome):
    return bool(IDENTIDADE.search(nome)) and not SIM_OU_NAO.search(nome)


def _identidades_cruas(expr):
    """Nomes de identidade usados na expressao fora de uma chamada que mascara."""
    if isinstance(expr, ast.Call) and MASCARAS.match(_nome_chamado(expr)):
        return
    if isinstance(expr, ast.Name) and _e_identidade(expr.id):
        yield expr.id
    if isinstance(expr, ast.Attribute) and _e_identidade(expr.attr):
        yield expr.attr
    # `x if uid else y` e `uid is None` so olham a identidade, nao a imprimem
    filhos = ast.iter_child_nodes(expr)
    if isinstance(expr, ast.IfExp):
        filhos = [expr.body, expr.orelse]
    elif isinstance(expr, ast.Compare):
        filhos = []
    for filho in filhos:
        yield from _identidades_cruas(filho)


def vazamentos(arvore, mascara):
    """[(linha, campo, nome)] das chamadas _log que entregam identidade sem mascara."""
    ruins = []
    for no in ast.walk(arvore):
        if not (isinstance(no, ast.Call) and _nome_chamado(no) == "_log"):
            continue
        for arg in no.args:
            ruins += [(no.lineno, "(posicional)", n) for n in _identidades_cruas(arg)]
        for k in no.keywords:
            if mascara and k.arg in CAMPOS_QUE_O_LOG_MASCARA:
                continue
            ruins += [(no.lineno, k.arg or "**", n) for n in _identidades_cruas(k.value)]
            if k.arg and k.arg in CAMPOS_QUE_O_LOG_MASCARA:
                ruins.append((no.lineno, k.arg, "campo de identidade numa funcao que nao mascara"))
    return ruins


class SegredoIgualNasCinco(unittest.TestCase):
    def test_copias_identicas(self):
        copias = {}
        for funcao in COM_SEGREDO:
            fn = _definicao(_principal(funcao), "_agro_fetch_secret_or_ssm")
            self.assertIsNotNone(fn, f"{funcao}: _agro_fetch_secret_or_ssm sumiu ou aparece duas vezes")
            copias[funcao] = _sem_docstring(fn)
        referencia = COM_SEGREDO[0]
        for funcao, corpo in copias.items():
            self.assertEqual(corpo, copias[referencia],
                             f"_agro_fetch_secret_or_ssm de {funcao} difere da de {referencia}: mude nas cinco juntas")

    def test_nenhuma_copia_fora_da_lista(self):
        com = {f for f in _funcoes_python() if _definicao(_principal(f), "_agro_fetch_secret_or_ssm")}
        self.assertEqual(com, set(COM_SEGREDO), "funcao nova com copia do leitor de segredos: ponha em COM_SEGREDO")


class LogSemIdentidade(unittest.TestCase):
    def test_quem_conhece_o_usuario_mascara_no_log(self):
        for funcao in _funcoes_python():
            arvore = _principal(funcao)
            conhece = any(isinstance(n, ast.Name) and n.id == "_current_user_id" for n in ast.walk(arvore))
            if conhece:
                self.assertTrue(_mascara_no_log(arvore), f"{funcao}: guarda o usuario no contexto e o _log nao mascara")

    def test_nenhuma_chamada_entrega_identidade_crua(self):
        conferidas = 0
        for funcao in _funcoes_python():
            mascara = _mascara_no_log(_principal(funcao))
            for caminho in _arquivos(funcao):
                arvore = _arvore(caminho)
                conferidas += sum(isinstance(n, ast.Call) and _nome_chamado(n) == "_log" for n in ast.walk(arvore))
                with self.subTest(arquivo=os.path.basename(caminho)):
                    self.assertEqual(vazamentos(arvore, mascara), [])
        self.assertGreater(conferidas, 100, "quase nenhuma chamada de _log achada: a guarda deixou de olhar o codigo")


class AGuardaPega(unittest.TestCase):
    """Prova da propria guarda: codigo ruim de mentira tem de ser acusado."""

    def _v(self, codigo, mascara=False):
        return [n for _l, _c, n in vazamentos(ast.parse(codigo), mascara)]

    def test_acusa(self):
        self.assertEqual(self._v("_log('INFO', 'X', dono=owner_uid)"), ["owner_uid"])
        self.assertEqual(self._v("_log('INFO', 'X', msg=f'falhou para {uid}')"), ["uid"])
        self.assertEqual(self._v("_log('INFO', 'X', a=claims.email)", True), ["email"])
        self.assertEqual(self._v("_log('INFO', 'X', **{'q': user_id})"), ["user_id"])
        self.assertEqual(len(self._v("_log('INFO', 'X', user_id='abc')")), 1)

    def test_aceita(self):
        self.assertEqual(self._v("_log('INFO', 'X', u=_uid8(uid), tem=bool(email), v='sim' if uid else 'nao')"), [])
        self.assertEqual(self._v("_log('INFO', 'X', has_email=has_email, d=caller_is_demo_jwt)"), [])
        self.assertEqual(self._v("_log('INFO', 'X', user_id=user_uid)", True), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
