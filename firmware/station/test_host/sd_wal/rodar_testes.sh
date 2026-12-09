#!/usr/bin/env bash
# Testes no PC do cartao SD (v5.28.0). Precisa de g++ com C++17. Nao precisa da placa.
# Uso (de qualquer pasta): bash firmware/test_host/sd_wal/rodar_testes.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
g++ -std=c++17 -Wall -Wextra -Wno-unused-parameter -include algorithm \
  -Itest_host/sd_wal/mocks -Iinclude \
  src/hal/sd_telemetry_wal.cpp src/core/sd_layout.cpp \
  test_host/sd_wal/mock_impl.cpp test_host/sd_wal/test_sd_v528.cpp -o "${TMPDIR:-/tmp}/test_sd_v528.bin"
"${TMPDIR:-/tmp}/test_sd_v528.bin"
