"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_ota_url_ttl_v5461.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA DE CRIACAO: 2026-12-14T01:00:00Z (UTC)
VERSAO: v5.46.1 (SendCommand) + fw 5.33.3 — FW-OTA-BUDGET-02
PROPÓSITO: Testes offline (pytest, sem rede) da validade do link pré-assinado do OTA:
  - padrão 900 s; faixa travada em 900..1800 s (um 600 antigo na variável de ambiente volta para 900;
    valor inválido volta para 900; acima de 1800 fica em 1800);
  - o link pedido ao S3 usa essa validade;
  - o prazo do download da estação (OTA_RESUME_BUDGET_MS da fw) cabe no link com folga para o
    reinício limpo e a margem (OTA_URL_EXPIRY_MARGIN_S): lê o app_config.h do firmware.
Rodar (da raiz do repositório): python -m pytest backend/tests/caracterizacao/test_ota_url_ttl_v5461.py
=====================================================================================
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from test_sendcommand_v5_31_0 import _load_sendcommand_module  # noqa: E402 (instala os falsos ao importar)

CLEAN_BOOT_E_HANDSHAKE_S = 60  # reinício limpo + DNS + TLS antes do 1º byte (medido ~10 s; folga)


def _mod(monkeypatch: pytest.MonkeyPatch, valor):
    if valor is None:
        monkeypatch.delenv("OTA_PRESIGNED_URL_TTL_SEC", raising=False)
    else:
        monkeypatch.setenv("OTA_PRESIGNED_URL_TTL_SEC", valor)
    return _load_sendcommand_module(f"agrosmart_sendcommand_v5_46_1_ttl_{abs(hash(valor))}")


@pytest.mark.parametrize(
    "valor,esperado",
    [(None, 900), ("600", 900), ("30", 900), ("abc", 900), ("", 900), ("900", 900), ("1200", 1200),
     ("1800", 1800), ("5000", 1800)],
)
def test_faixa_da_validade(monkeypatch: pytest.MonkeyPatch, valor, esperado) -> None:
    assert _mod(monkeypatch, valor).OTA_PRESIGNED_URL_TTL_SEC == esperado


def test_link_usa_a_validade() -> None:
    from _caminhos import lambda_path

    ota_src = lambda_path("AgroSmart_V5_SendCommand", "sendcommand/ota.py").read_text(encoding="utf-8")
    main_src = lambda_path("AgroSmart_V5_SendCommand", "AgroSmart_V5_SendCommand.py").read_text(encoding="utf-8")
    assert "ExpiresIn=OTA_PRESIGNED_URL_TTL_SEC" in ota_src
    assert "OTA_PRESIGNED_URL_TTL_SEC=OTA_PRESIGNED_URL_TTL_SEC" in main_src


def _app_config() -> Path:
    aqui = Path(__file__).resolve()
    for base in aqui.parents:
        for rel in ("firmware/include/config/app_config.h", "firmware/station/include/config/app_config.h"):
            p = base / rel
            if p.is_file():
                return p
    pytest.skip("app_config.h do firmware não encontrado neste layout")


def _const(texto: str, nome: str) -> int:
    m = re.search(r"\b%s\s*=\s*(\d+)" % re.escape(nome), texto)
    assert m, nome
    return int(m.group(1))


def test_prazo_da_estacao_cabe_no_link(monkeypatch: pytest.MonkeyPatch) -> None:
    texto = _app_config().read_text(encoding="utf-8")
    budget_s = _const(texto, "OTA_RESUME_BUDGET_MS") // 1000
    margem_s = _const(texto, "OTA_URL_EXPIRY_MARGIN_S")
    ttl = _mod(monkeypatch, None).OTA_PRESIGNED_URL_TTL_SEC_MIN
    assert budget_s >= 720, "fw 5.33.3: prazo do download de 12 min (FW-OTA-BUDGET-02)"
    assert budget_s + margem_s + CLEAN_BOOT_E_HANDSHAKE_S <= ttl, (budget_s, margem_s, ttl)


def test_prazo_cabe_no_aviso_do_site() -> None:
    # O site dá a etapa "baixando" por perdida 15 min depois do último sinal (OTA_PHASE_TIMEOUT_MS,
    # otaLiveness.ts). Prazo + folga do download em curso + reinício limpo precisam caber nisso.
    texto = _app_config().read_text(encoding="utf-8")
    budget_s = _const(texto, "OTA_RESUME_BUDGET_MS") // 1000
    grace_s = _const(texto, "OTA_STREAM_GRACE_MS") // 1000
    assert budget_s + grace_s + CLEAN_BOOT_E_HANDSHAKE_S <= 15 * 60, (budget_s, grace_s)
