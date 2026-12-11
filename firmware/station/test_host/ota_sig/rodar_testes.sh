#!/usr/bin/env bash
# =====================================================================================
# AgroSmart V5 - TA-18 (fw 5.32.0, FW-CORE-01): verificador de assinatura do OTA no PC, com o
# Mbed TLS DE VERDADE (nao stubs). Compila src/services/ota_signature.cpp sem mudar uma linha e confere:
# manifesto valido aceito; versao/sha/tamanho/assinatura/chave/base64/algoritmo trocados recusados;
# anti-downgrade (SemVer estrito); auto-teste do boot aprovado.
# A chave e gerada aqui, so para o teste, e apagada no fim (nunca a chave real do OTA).
# Uso: bash firmware/test_host/ota_sig/rodar_testes.sh
#   MBEDTLS_INC=<pasta include>  MBEDTLS_LIB=<libmbedcrypto.a>  (padrao: pacote libmbedtls-dev do Ubuntu)
# =====================================================================================
set -euo pipefail
cd "$(dirname "$0")/../.."
INC="${MBEDTLS_INC:-/usr/include}"
LIB="${MBEDTLS_LIB:-/usr/lib/x86_64-linux-gnu/libmbedcrypto.a}"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/config"
openssl ecparam -name prime256v1 -genkey -noout -out "$T/k.pem"
openssl ec -in "$T/k.pem" -pubout -out "$T/pub.pem" 2>/dev/null
openssl ecparam -name prime256v1 -genkey -noout -out "$T/k2.pem"   # outra chave (assinatura de impostor)
SHA="$(printf 'firmware de teste' | sha256sum | cut -d' ' -f1)"
assina() { printf '%s' "agrosmart-ota-v1|agrosmart-v5-station|$1|$2|$3" | openssl dgst -sha256 -sign "$4" | base64 -w0; }
SIG_OK="$(assina 5.32.0 "$SHA" 1234567 "$T/k.pem")"
SIG_OUTRA="$(assina 5.32.0 "$SHA" 1234567 "$T/k2.pem")"
{
  echo '#pragma once'
  echo '#define OTA_SIGNING_KEY_ID "teste-pc"'
  echo 'static const char OTA_SIGNING_PUBKEY_PEM[] = R"PEM('; cat "$T/pub.pem"; echo ')PEM";'
} > "$T/config/ota_signing_pubkey.h"
{
  echo '#pragma once'
  echo "static const char* const T_SHA = \"$SHA\";"
  echo "static const char* const T_SIG_OK = \"$SIG_OK\";"
  echo "static const char* const T_SIG_OUTRA = \"$SIG_OUTRA\";"
} > "$T/casos.h"
# Ordem dos -I: a chave de teste e o logger de mentira vem ANTES do include/ do firmware.
g++ -std=gnu++17 -Wall -Wextra -Werror -DAGROSMART_HOST_TEST \
  -I"$T" -Itest_host/ota_sig/fake -Iinclude -I"$INC" \
  src/services/ota_signature.cpp test_host/ota_sig/ota_sig_host_test.cpp \
  "$LIB" -o "$T/teste"
"$T/teste"
