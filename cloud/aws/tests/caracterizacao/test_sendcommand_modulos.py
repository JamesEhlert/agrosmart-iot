"""CODE-01 (SendCommand v5.41.0 onda a; v5.42.0 onda b): guarda das regras do pacote `sendcommand/`.

1. Um módulo do pacote só importa, no nível do módulo, a biblioteca padrão e o próprio pacote: nunca o
   arquivo principal, boto3, Firebase ou Google. Importações dentro de uma função são permitidas para
   bibliotecas que não falam com a rede (ex.: `cryptography` na conferência da assinatura do OTA).
2. Um módulo do pacote não guarda estado: só tem docstring, importações e funções.
3. Uma função do pacote não usa nenhum nome que não seja parâmetro, importação do módulo, outra
   função do mesmo módulo ou nome embutido do Python. O que ela precisa do principal (configuração, clientes, outras funções, o log)
   chega por parâmetro só-nome (keyword-only).
4. Todo nome do pacote continua acessível no principal com o mesmo nome:
   - reexportado: é o MESMO objeto (onda a, e funções da onda b que não precisam de nada do principal);
   - com parâmetros injetados (onda b): o principal tem um invólucro com os mesmos parâmetros posicionais, cujo
     corpo é só `return _<modulo>.<nome>(<parâmetros>, NOME=NOME, ...)`, passando cada injetado com o
     global de mesmo nome. Por isso trocar um nome no principal (`mod.ddb_client = falso`) continua
     valendo para a função movida: o invólucro lê o global na hora da chamada.
5. Os nomes que as suítes trocam no principal continuam existindo nele.
"""
from __future__ import annotations

import ast
import builtins
import importlib.util
import symtable
import sys
from pathlib import Path

import pytest

from _caminhos import lambda_path

_PRINCIPAL = lambda_path("AgroSmart_V5_SendCommand", "AgroSmart_V5_SendCommand.py")
_PACOTE = _PRINCIPAL.parent / "sendcommand"
_STDLIB_PERMITIDA = {"__future__", "hashlib", "hmac", "os", "re", "math", "json", "base64", "time",
                     "datetime", "secrets", "uuid", "typing", "random"}
_PROIBIDOS_EM_QUALQUER_LUGAR = {"boto3", "botocore", "firebase_admin", "google", "requests", "urllib3"}
# Nomes que alguma suíte troca no módulo principal (levantados em 09/12 com um varredor de setattr).
_TROCADOS_PELOS_TESTES = {
    "DEMO_FAIL_WINDOW_SEC", "DEMO_LOCK_SEC", "DEMO_MAX_ON_DURATION_SEC", "DEMO_MAX_ON_SECONDS_PER_SESSION",
    "DEMO_ON_COOLDOWN_SEC", "DEVICE_CONFIG_PER_MIN", "LOG_LEVEL", "MAX_DEMO_FAILED_ATTEMPTS",
    "MAX_IP_CLAIM_ATTEMPTS_PER_MIN", "OTA_READY_BIRTH_GRACE_SEC", "OTA_READY_MIN_UPTIME_SEC",
    "OTA_REQUIRE_SIGNATURE", "OTA_S3_BUCKET", "OTA_SIGNING_PUBKEY_PEM_B64", "RATE_LIMIT_TABLE",
    "USER_CMD_PER_MIN_DEMO", "USER_CMD_PER_MIN_OWNER", "_check_command_rate_limits", "_consume_ip_claim_attempt",
    "_demo_auth_uid_env_warned", "_execute_atomic_command_reservation", "_extract_auth_details", "_get_firestore",
    "_publish_to_iot_with_retry", "_resolve_demo_uid_only", "ddb_client", "fb_auth", "s3_client",
    "validate_and_build_command",
}


def _modulos():
    return sorted(p for p in _PACOTE.glob("*.py") if p.name != "__init__.py")


def _arvore(caminho: Path) -> ast.Module:
    return ast.parse(caminho.read_text(encoding="utf-8"))


def _funcoes(caminho: Path) -> dict[str, ast.FunctionDef]:
    return {n.name: n for n in _arvore(caminho).body if isinstance(n, ast.FunctionDef)}


@pytest.fixture(scope="module")
def principal():
    spec = importlib.util.spec_from_file_location("agrosmart_sendcommand_modulos", _PRINCIPAL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_pacote_existe_e_tem_modulos():
    assert _PACOTE.is_dir()
    assert {p.stem for p in _modulos()} >= {"ambiente", "regras", "requisicao",
                                            "comandos", "demo_view", "limites", "ota", "respostas"}


@pytest.mark.parametrize("caminho", _modulos(), ids=lambda p: p.stem)
def test_modulo_so_importa_biblioteca_padrao_e_o_pacote(caminho):
    arvore = _arvore(caminho)
    for n in arvore.body:
        if isinstance(n, ast.Import):
            raizes = {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            raizes = {(n.module or "").split(".")[0]}
        else:
            continue
        assert raizes <= _STDLIB_PERMITIDA | {"sendcommand"}, f"{caminho.name} importa {raizes}"
    for n in ast.walk(arvore):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            nomes = {a.name.split(".")[0] for a in n.names} if isinstance(n, ast.Import) \
                else {(n.module or "").split(".")[0]}
            assert not nomes & _PROIBIDOS_EM_QUALQUER_LUGAR, f"{caminho.name} importa {nomes}"
            assert "AgroSmart_V5_SendCommand" not in nomes and "lambda_function" not in nomes


@pytest.mark.parametrize("caminho", _modulos(), ids=lambda p: p.stem)
def test_modulo_nao_guarda_estado(caminho):
    for n in _arvore(caminho).body:
        docstring = isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
        assert docstring or isinstance(n, (ast.Import, ast.ImportFrom, ast.FunctionDef)), \
            f"{caminho.name}: linha {n.lineno} não é importação nem função"


@pytest.mark.parametrize("caminho", _modulos(), ids=lambda p: p.stem)
def test_funcao_so_usa_parametros_e_importacoes(caminho):
    texto = caminho.read_text(encoding="utf-8")
    importados = set()
    for n in ast.parse(texto).body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            importados |= {(a.asname or a.name).split(".")[0] for a in n.names}
        elif isinstance(n, ast.FunctionDef):
            importados.add(n.name)  # outra função do mesmo módulo
    for filho in symtable.symtable(texto, str(caminho), "exec").get_children():
        livres: set[str] = set()

        def rec(s):
            for sym in s.get_symbols():
                if sym.is_global() and sym.is_referenced():
                    livres.add(sym.get_name())
            for c in s.get_children():
                rec(c)
        rec(filho)
        sobra = {x for x in livres if x not in importados and not hasattr(builtins, x)}
        assert not sobra, f"{caminho.stem}.{filho.get_name()} usa {sorted(sobra)} sem receber por parâmetro"


@pytest.mark.parametrize("caminho", _modulos(), ids=lambda p: p.stem)
def test_cada_nome_do_pacote_chega_ao_principal(principal, caminho):
    mod_novo = sys.modules[f"sendcommand.{caminho.stem}"]
    invólucros = {n.name: n for n in ast.parse(_PRINCIPAL.read_text(encoding="utf-8")).body
                  if isinstance(n, ast.FunctionDef)}
    for nome, fn in _funcoes(caminho).items():
        if getattr(principal, nome) is getattr(mod_novo, nome):
            continue  # reexportado: é o mesmo objeto
        injetados = [a.arg for a in fn.args.kwonlyargs]
        inv = invólucros.get(nome)
        assert inv is not None, f"{nome}: falta o invólucro no principal"
        posicionais = [a.arg for a in fn.args.posonlyargs + fn.args.args]
        assert [a.arg for a in inv.args.posonlyargs + inv.args.args] == posicionais
        assert not inv.args.kwonlyargs and not inv.args.vararg and not inv.args.kwarg
        corpo = inv.body[1:] if isinstance(inv.body[0], ast.Expr) else inv.body
        assert len(corpo) == 1 and isinstance(corpo[0], ast.Return), f"{nome}: invólucro faz mais que repassar"
        chamada = corpo[0].value
        assert isinstance(chamada, ast.Call) and ast.unparse(chamada.func) == f"_{caminho.stem}.{nome}"
        assert [ast.unparse(a) for a in chamada.args] == posicionais
        assert sorted(k.arg for k in chamada.keywords) == sorted(injetados)
        assert all(isinstance(k.value, ast.Name) and k.value.id == k.arg for k in chamada.keywords), \
            f"{nome}: um injetado não recebe o global de mesmo nome"


def test_nomes_trocados_pelos_testes_continuam_no_principal(principal):
    faltando = sorted(n for n in _TROCADOS_PELOS_TESTES if not hasattr(principal, n))
    assert not faltando, f"sumiram do principal: {faltando}"


def test_trocar_um_global_do_principal_vale_para_a_funcao_movida(principal, monkeypatch):
    """Prova de comportamento da regra 4 com um caso real: o limite por pessoa (RN-007)."""
    assert principal._user_command_limit("on", False) == principal.USER_CMD_PER_MIN_OWNER
    monkeypatch.setattr(principal, "USER_CMD_PER_MIN_OWNER", 7)
    assert principal._user_command_limit("on", False) == 7
