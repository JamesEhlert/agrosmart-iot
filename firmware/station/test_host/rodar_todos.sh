#!/usr/bin/env bash
# v5.30.4-v5.35.1 (+ TA-46 17/12: campanhas de falhas injetadas; + FW-WDX-01 16/12; + P-A 08/12: flags do build e modelo de segredos; + TA-18; + log/caixa-preta 14/12; + presenca do OTA 16/12): roda os conjuntos de testes no PC do firmware (g++ C++17), a conferencia dos
# prototipos e o "linker de mentira" (test_host/link: os 24 .cpp com -Werror e stubs). Usado pelo Claude antes de
# cada entrega e, no futuro, pelo GitHub Actions (T-FW-1). O supervisor precisa do ArduinoJson
# (o PlatformIO baixa em firmware/.pio/libdeps/<env>/ArduinoJson; ou passe ARDUINOJSON_SRC).
# Uso (de qualquer pasta): bash firmware/test_host/rodar_todos.sh
set -euo pipefail
cd "$(dirname "$0")/.."
T="${TMPDIR:-/tmp}"
for nome in local_input_host_test durable_ack_host_test display_tap_host_test net_log_host_test ota_mem_host_test soil_reading_host_test campo_host_test tel_live_ring_host_test off_stale_host_test ota_approval_host_test ota_guard_host_test log_format_host_test aht_frame_host_test; do
  g++ -std=c++17 -Wall -Wextra -Werror -Iinclude "test_host/$nome.cpp" -o "$T/$nome.bin"
  printf '%-24s ' "$nome:"; "$T/$nome.bin" | tail -1
done
# v5.35.0 (FW-WDX-01): sinal de vida da estação contra a máquina de estados REAL do supervisor C3 (cabeçalhos do C3)
g++ -std=c++17 -Wall -Wextra -Werror -Iinclude -I../supervisor-c3/include -I../supervisor-c3/include/protocolo test_host/wdx_station_host_test.cpp -o "$T/wdx_station_host_test.bin"
printf '%-24s ' "wdx_station (C3):"; "$T/wdx_station_host_test.bin" | tail -1
printf '%-24s ' "supervisor (health):"; bash test_host/health/rodar_testes.sh | tail -1
printf '%-24s ' "cartao (sd_wal):"; bash test_host/sd_wal/rodar_testes.sh | tail -1
printf '%-24s ' "caixa-preta (v5.34.0):"; bash test_host/blackbox/rodar_testes.sh | tail -1
# v5.35.1 (TA-46): campanhas de falhas injetadas. Guarda da valvula (tarefa travada, RAM corrompida, estado x pino),
# comando repetido (queda de energia em cada gravacao da NVS + consulta sem trava), cartao (queda em cada byte)
# e dado estragado nas funcoes puras (memoria RTC, filtro do log, URL do OTA, linha do cartao).
# v5.35.3 (TA-58): + aht_frame_host_test no 1º laço (CRC-8 e faixa do AHT20, FW-AHT-ZERO-01).
# v5.35.2 (TA-57): + tls_mem_guard_host_test (handshake TLS sem memoria: reinicio rapido, FW-MQTT-STUCK-01).
# v5.35.2 (TA-53): + crash_slow_host_test (travamento lento: conta de longo prazo, FW-CRASH-SLOW-01).
for nome in valve_guard_host_test idempotency_fault_host_test tls_mem_guard_host_test crash_slow_host_test; do
  g++ -std=c++17 -O1 -Wall -Wextra -Werror -Iinclude "test_host/$nome.cpp" -o "$T/$nome.bin"
  printf '%-24s ' "$nome:"; "$T/$nome.bin" | tail -1
done
g++ -std=c++17 -O1 -Wall -Wextra -Werror -Iinclude test_host/fuzz_puros_host_test.cpp src/core/sd_layout.cpp -o "$T/fuzz_puros_host_test.bin"
printf '%-24s ' "fuzz (dado estragado):"; "$T/fuzz_puros_host_test.bin" | tail -1
printf '%-24s ' "cartao (queda energia):"; bash test_host/sd_wal/rodar_queda_energia.sh | tail -1
printf '%-24s ' "prototipos:"; python3 -B test_host/config/verificar_declaracoes.py . | head -1 | cut -c1-90
printf '%-24s ' "flags do build:"; python3 -B test_host/config/verificar_flags.py . | tail -1 | cut -c1-90
printf '%-24s ' "presenca do OTA:"; python3 -B test_host/config/verificar_presenca_ota.py . | head -1 | cut -c1-90
# v5.35.2 (FW-STATIC-BUF-01): buffers e documentos JSON sem trava so podem ser usados pela tarefa de rede
printf '%-24s ' "buffers da rede:"; python3 -B test_host/config/verificar_buffers_rede.py . | head -1 | cut -c1-90
printf '%-24s ' "linker (stubs):"; bash test_host/link/checar_link.sh | tail -4 | paste -sd'|' | sed 's/|/ | /g'
# v5.32.0 (TA-18): assinatura do OTA com o Mbed TLS de verdade (precisa de openssl e libmbedtls-dev;
# sem eles, avisa e segue: o workflow firmware-pr.yml do privado roda contra o 2.28 e o 3.6).
printf '%-24s ' "assinatura OTA (TA-18):"
if command -v openssl >/dev/null && [ -f "${MBEDTLS_LIB:-/usr/lib/x86_64-linux-gnu/libmbedcrypto.a}" ]; then
  bash test_host/ota_sig/rodar_testes.sh 2>/dev/null | tail -1
else
  echo "pulado (falta openssl ou libmbedtls-dev)"
fi
