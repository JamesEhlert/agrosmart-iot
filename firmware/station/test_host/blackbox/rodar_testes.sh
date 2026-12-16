#!/usr/bin/env bash
# v5.34.0 (FW-BLACKBOX-01/02, FW-LOG-RBINTENT-01): caixa-preta de verdade (src/services/blackbox.cpp)
# contra o FAT em memória dos testes do cartão. Precisa de g++ com C++17. Não precisa da placa.
# Uso (de qualquer pasta): bash firmware/test_host/blackbox/rodar_testes.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
g++ -std=c++17 -Wall -Wextra -Werror -Wno-unused-parameter -DLOG_LEVEL=2 \
  -Itest_host/blackbox/mocks -Iinclude \
  src/services/blackbox.cpp test_host/blackbox/test_blackbox.cpp -o "${TMPDIR:-/tmp}/test_blackbox.bin"
"${TMPDIR:-/tmp}/test_blackbox.bin"
