#!/usr/bin/env bash
# v5.35.1 (TA-46): campanha de queda de energia no cartao (sd_telemetry_wal.cpp REAL contra o cartao de
# mentira; a energia cai em cada byte da gravacao). Precisa de g++ com C++17. Nao precisa da placa.
# Uso (de qualquer pasta): bash firmware/test_host/sd_wal/rodar_queda_energia.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
g++ -std=c++17 -Wall -Wextra -Wno-unused-parameter -include algorithm \
  -Itest_host/sd_wal/mocks -Iinclude \
  src/hal/sd_telemetry_wal.cpp src/core/sd_layout.cpp \
  test_host/sd_wal/mock_impl.cpp test_host/sd_wal/test_sd_powercut.cpp -o "${TMPDIR:-/tmp}/test_sd_powercut.bin"
"${TMPDIR:-/tmp}/test_sd_powercut.bin"
