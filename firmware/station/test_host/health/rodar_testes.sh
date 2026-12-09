#!/usr/bin/env bash
# Testes no PC do supervisor de saude (v5.29.1). Precisa de g++ com C++17 e do ArduinoJson
# (o PlatformIO baixa em firmware/.pio/libdeps/<env>/ArduinoJson; ou passe ARDUINOJSON_SRC).
# Uso (de qualquer pasta): bash firmware/test_host/health/rodar_testes.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
AJ="${ARDUINOJSON_SRC:-.pio/libdeps/esp32doit-devkit-v1/ArduinoJson/src}"
g++ -std=c++17 -Wall -Wextra -Werror -Wno-unused-parameter -DLOG_LEVEL=2 -DENABLE_OLED=1 \
  -Itest_host/health/mocks -Iinclude -I"$AJ" \
  src/hal/i2c_bus.cpp test_host/health/test_health_v5291.cpp -o "${TMPDIR:-/tmp}/test_health_v5291.bin"
"${TMPDIR:-/tmp}/test_health_v5291.bin"
