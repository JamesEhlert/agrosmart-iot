"""CODE-01 (SendCommand v5.41.0): guarda das regras do pacote `sendcommand/`.

1. Cada nome movido continua acessível no módulo principal e é o MESMO objeto do módulo novo
   (chamadas e testes antigos não mudam).
2. Um módulo do pacote só importa a biblioteca padrão: nunca o módulo principal, boto3, Firebase ou
   rede (ele não pode depender de estado global nem de cliente de nuvem).
3. Nenhum nome que os testes trocam no módulo principal (`mod.nome = ...`) foi movido: trocar o
   atributo do principal não alcançaria a função que mora em outro módulo.
"""
from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

import pytest

from _caminhos import lambda_path

_PRINCIPAL = lambda_path("AgroSmart_V5_SendCommand", "AgroSmart_V5_SendCommand.py")
_PACOTE = _PRINCIPAL.parent / "sendcommand"
_STDLIB_PERMITIDA = {"__future__", "hashlib", "hmac", "os", "re", "math", "json", "base64", "time",
                     "datetime", "secrets", "uuid", "typing"}
# Nomes que alguma suíte troca no módulo principal (levantados em 09/12 com um varredor de setattr).
_TROCADOS_PELOS_TESTES = {
    "DEMO_FAIL_WINDOW_SEC", "DEMO_LOCK_SEC", "DEMO_MAX_ON_DURATION_SEC", "DEMO_MAX_ON_SECONDS_PER_SESSION",
    "DEMO_ON_COOLDOWN_SEC", "DEVICE_CONFIG_PER_MIN", "LOG_LEVEL", "MAX_DEMO_FAILED_ATTEMPTS",
    "MAX_IP_CLAIM_ATTEMPTS_PER_MIN", "OTA_READY_BIRTH_GRACE_SEC", "OTA_READY_MIN_UPTIME_SEC",
    "OTA_REQUIRE_SIGNATURE", "OTA_S3_BUCKET", "OTA_SIGNING_PUBKEY_PEM_B64", "RATE_LIMIT_TABLE",
    "USER_CMD_PER_MIN_DEMO", "USER_CMD_PER_MIN_OWNER", "_check_command_rate_limits", "_consume_ip_claim_attempt",
    "_demo_auth_uid_env_warned", "_execute_atomic_command_reservation", "_extract_auth_details", "_get_firestore",
    "_publish_to_iot_with_retry", "_resolve_demo_uid_only", "_utcnow", "ddb_client", "fb_auth", "s3_client",
    "validate_and_build_command",
}


def _modulos():
    return sorted(p for p in _PACOTE.glob("*.py") if p.name != "__init__.py")


def _funcoes(caminho: Path) -> list[str]:
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    return [n.name for n in arvore.body if isinstance(n, ast.FunctionDef)]


@pytest.fixture(scope="module")
def principal():
    spec = importlib.util.spec_from_file_location("agrosmart_sendcommand_modulos", _PRINCIPAL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_pacote_existe_e_tem_modulos():
    assert _PACOTE.is_dir()
    assert {p.stem for p in _modulos()} >= {"ambiente", "regras", "requisicao"}


@pytest.mark.parametrize("caminho", _modulos(), ids=lambda p: p.stem)
def test_modulo_so_importa_biblioteca_padrao(caminho):
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    for n in ast.walk(arvore):
        if isinstance(n, ast.Import):
            raizes = {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            raizes = {(n.module or "").split(".")[0]}
        else:
            continue
        assert raizes <= _STDLIB_PERMITIDA, f"{caminho.name} importa {raizes - _STDLIB_PERMITIDA}"


@pytest.mark.parametrize("caminho", _modulos(), ids=lambda p: p.stem)
def test_nomes_movidos_sao_reexportados_e_nao_sao_trocados_pelos_testes(principal, caminho):
    mod_novo = sys.modules[f"sendcommand.{caminho.stem}"]
    for nome in _funcoes(caminho):
        assert nome not in _TROCADOS_PELOS_TESTES, f"{nome} é trocado pelos testes: fica no principal até a onda b"
        assert getattr(principal, nome) is getattr(mod_novo, nome), f"{nome} não é reexportado pelo principal"
