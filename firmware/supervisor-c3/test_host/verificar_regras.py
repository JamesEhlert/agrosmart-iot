#!/usr/bin/env python3
"""AgroSmart V5 - supervisor C3 (sup 1.0.0): guardas de seguranca no codigo-fonte (SUP-FW-01, regras S1, S3, S6, S7).

Roda no PC e no CI. Falha (codigo 1) se:
  - aparecer qualquer coisa de radio (Wi-Fi, Bluetooth, ESP-NOW, rede) em src/ ou include/  (S6);
  - o pino do EN (GPIO10) for usado de outro jeito que nao "entrada solta" ou "dreno aberto em 0"  (S3, S7);
  - os pinos do C3 forem outros que nao 0, 1, 3 e 10 (nenhum fio ate a valvula/rele)  (S1);
  - algum arquivo incluir secrets.h.
Uso: python3 -B test_host/verificar_regras.py [pasta do supervisor-c3]
"""
import re
import sys
from pathlib import Path

RAIZ = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
FONTES = sorted(p for d in ("src", "include") for p in (RAIZ / d).rglob("*") if p.suffix in {".h", ".hpp", ".c", ".cpp"})

RADIO = re.compile(r"\b(WiFi\w*|esp_wifi\w*|esp_now\w*|esp_netif\w*|BLE\w*|NimBLE\w*|BluetoothSerial|esp_bt\w*|esp_ble\w*|btStart|lwip)\b|WiFi\.h|esp_wifi\.h")
PINOS_PERMITIDOS = {"PIN_PEER_IN": 3, "PIN_BEAT_OUT": 1, "PIN_EN_RESET": 10, "PIN_VBAT_ADC": 0}

erros = []


def sem_comentarios(txt: str) -> str:
    txt = re.sub(r"/\*.*?\*/", "", txt, flags=re.S)
    return re.sub(r"//[^\n]*", "", txt)


for arq in FONTES:
    rel = arq.relative_to(RAIZ).as_posix()
    codigo = sem_comentarios(arq.read_text(encoding="utf-8"))
    for n, linha in enumerate(codigo.splitlines(), 1):
        if RADIO.search(linha):
            erros.append(f"{rel}:{n}: radio proibido no supervisor (S6): {linha.strip()}")
        if "secrets.h" in linha:
            erros.append(f"{rel}:{n}: secrets.h no supervisor: {linha.strip()}")
        # EN da estacao: so entrada ou dreno aberto, e o unico nivel gravado e 0.
        for m in re.finditer(r"gpio_set_level\(\s*(kEn|PIN_EN_RESET|[^,]*PIN_EN_RESET[^,]*)\s*,\s*([^)]+)\)", linha):
            if m.group(2).strip() != "0":
                erros.append(f"{rel}:{n}: EN so pode receber 0 (S3): {linha.strip()}")
        for m in re.finditer(r"gpio_set_direction\(\s*(kEn|[^,]*PIN_EN_RESET[^,]*)\s*,\s*(\w+)\s*\)", linha):
            if m.group(2) not in {"GPIO_MODE_INPUT", "GPIO_MODE_OUTPUT_OD"}:
                erros.append(f"{rel}:{n}: EN so como entrada ou dreno aberto (S7): {linha.strip()}")
        if re.search(r"(pinMode|digitalWrite)\s*\(\s*(kEn|[^,]*PIN_EN_RESET|10\b)", linha):
            erros.append(f"{rel}:{n}: EN nao pode usar pinMode/digitalWrite (sem controle de dreno aberto): {linha.strip()}")
        if re.search(r"gpio_hold_en\s*\(\s*(kEn|[^)]*PIN_EN_RESET)", linha):
            erros.append(f"{rel}:{n}: EN nunca pode ficar preso (S3): {linha.strip()}")

# Pinos declarados
cfg = sem_comentarios((RAIZ / "include" / "sup_config.h").read_text(encoding="utf-8"))
achados = dict((m.group(1), int(m.group(2))) for m in re.finditer(r"constexpr\s+int\s+(PIN_\w+)\s*=\s*(\d+)\s*;", cfg))
if achados != PINOS_PERMITIDOS:
    erros.append(f"sup_config.h: pinos {achados} diferentes do projeto {PINOS_PERMITIDOS} (S1: nenhum fio ate o rele)")

# A configuracao de saida (GPIO_MODE_OUTPUT) so pode tocar o pino do sinal de vida.
main = sem_comentarios((RAIZ / "src" / "main.cpp").read_text(encoding="utf-8"))
for bloco in re.finditer(r"(\w+)\.pin_bit_mask\s*=\s*1ULL\s*<<\s*supcfg::(PIN_\w+)\s*;(.*?)gpio_config\(&\1\)", main, flags=re.S):
    if "GPIO_MODE_OUTPUT" in bloco.group(3) and bloco.group(2) != "PIN_BEAT_OUT":
        erros.append(f"main.cpp: {bloco.group(2)} configurado como saida; so o PIN_BEAT_OUT pode")
if "OUTPUT_OD" not in main or "enRelease" not in main:
    erros.append("main.cpp: pulso do EN sem dreno aberto/soltura")

if erros:
    print("\n".join(erros))
    print(f"REPROVADO: {len(erros)} problema(s) em {len(FONTES)} arquivo(s)")
    sys.exit(1)
print(f"OK: {len(FONTES)} arquivos sem radio, EN so entrada/dreno aberto em 0, pinos {sorted(PINOS_PERMITIDOS.values())}")
