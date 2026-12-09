#!/usr/bin/env bash
# v5.30.4-v5.31.0 (+ P-A 08/12: flags do build e modelo de segredos): roda os 7 conjuntos de testes no PC do firmware (g++ C++17), a conferencia dos
# prototipos e o "linker de mentira" (test_host/link: os 24 .cpp com -Werror e stubs). Usado pelo Claude antes de
# cada entrega e, no futuro, pelo GitHub Actions (T-FW-1). O supervisor precisa do ArduinoJson
# (o PlatformIO baixa em firmware/.pio/libdeps/<env>/ArduinoJson; ou passe ARDUINOJSON_SRC).
# Uso (de qualquer pasta): bash firmware/test_host/rodar_todos.sh
set -euo pipefail
cd "$(dirname "$0")/.."
T="${TMPDIR:-/tmp}"
for nome in local_input_host_test durable_ack_host_test display_tap_host_test net_log_host_test ota_mem_host_test; do
  g++ -std=c++17 -Wall -Wextra -Werror -Iinclude "test_host/$nome.cpp" -o "$T/$nome.bin"
  printf '%-24s ' "$nome:"; "$T/$nome.bin" | tail -1
done
printf '%-24s ' "supervisor (health):"; bash test_host/health/rodar_testes.sh | tail -1
printf '%-24s ' "cartao (sd_wal):"; bash test_host/sd_wal/rodar_testes.sh | tail -1
printf '%-24s ' "prototipos:"; python3 -B test_host/config/verificar_declaracoes.py . | head -1 | cut -c1-90
printf '%-24s ' "flags do build:"; python3 -B test_host/config/verificar_flags.py . | tail -1 | cut -c1-90
printf '%-24s ' "linker (stubs):"; bash test_host/link/checar_link.sh | tail -3 | paste -sd'|' | sed 's/|/ | /g'
