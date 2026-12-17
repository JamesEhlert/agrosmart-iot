#!/usr/bin/env bash
# =====================================================================================
# AgroSmart V5 - v5.30.4: "linker de mentira" no PC (g++, sem a placa e sem o PlatformIO).
# Compila (-c) os 24 .cpp de firmware/src com os stubs desta pasta (Arduino, FreeRTOS, ESP-IDF,
# mbedTLS, bibliotecas) e acusa toda chamada a funcao DO PROJETO cuja assinatura nenhum objeto
# define: o mesmo "undefined reference" que o linker do PlatformIO daria.
# Por que existe: em 08/12 00:41Z o 1o build da 5.30.4 passou na checagem de sintaxe e quebrou no
# linker real (copia antiga do prototipo de enqueueAck no task_valve_control.cpp). Este script
# reproduz aquele erro e passa na versao corrigida. Tambem roda -Wall -Wextra -Werror em todos.
# Os stubs so declaram (nao fazem nada): servem para compilar, nunca para testar comportamento.
# Uso: ARDUINOJSON_SRC=<pasta src do ArduinoJson 6.21.5> bash firmware/test_host/link/checar_link.sh
# =====================================================================================
set -uo pipefail
cd "$(dirname "$0")/../.."
AJ="${ARDUINOJSON_SRC:-.pio/libdeps/esp32doit-devkit-v1/ArduinoJson/src}"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/fake"
# secrets.h de mentira (o verdadeiro nunca sai do PC do titular)
printf '#pragma once\n#define WIFI_SSID "x"\n#define WIFI_PASSWORD "x"\n#define AWS_IOT_ENDPOINT "x"\n#define THINGNAME "ESP32-AgroSmart-Station-V5"\nstatic const char AWS_CERT_CA[] = "x"; static const char AWS_CERT_CRT[] = "x"; static const char AWS_CERT_PRIVATE[] = "x";\n' > "$T/fake/secrets.h"
# v5.35.0 (FW-WDX-01): o protocolo do supervisor C3 vem do cabeçalho dele (mesmo -I do platformio.ini).
PROTO=../supervisor-c3/include/protocolo
FLAGS=(-std=gnu++17 -Wall -Wextra -Werror -Wno-unused-parameter -DESP32 -DLOG_LEVEL=2 -DENABLE_OLED=1 -I"$T/fake" -Itest_host/link/stubs -Iinclude -I"$PROTO" -I"$AJ")
ok=0; ruim=0
for f in $(find src -name '*.cpp' | sort); do
  o="$T/$(echo "$f" | tr / _).o"
  if g++ "${FLAGS[@]}" -c "$f" -o "$o" 2>"$T/err.txt"; then ok=$((ok+1)); else ruim=$((ruim+1)); echo "NAO COMPILOU: $f"; head -5 "$T/err.txt"; fi
done
echo "objetos: $ok compilados (-Werror), $ruim com erro"
# v5.35.0: o build de bancada do C3 (AGROSMART_BENCH_FAULTS=1) também tem de compilar com -Werror; os objetos
# dele não entram na conta de símbolos (o build de campo não os tem).
bruim=0
for f in src/services/bench_faults.cpp src/services/wdx_link.cpp src/main.cpp; do
  if ! g++ "${FLAGS[@]}" -DAGROSMART_BENCH_FAULTS=1 -c "$f" -o "$T/bancada.o" 2>"$T/err.txt"; then bruim=$((bruim+1)); echo "BANCADA NAO COMPILOU: $f"; head -8 "$T/err.txt"; fi
done
echo "build de bancada do C3: 3 arquivos, $bruim com erro"
nm -C --defined-only "$T"/*.o 2>/dev/null | awk '$2 ~ /^[TW]$/ {sub(/^[0-9a-f]+ [TW] /,""); print}' | sort -u > "$T/def.txt"
nm -C -u "$T"/*.o 2>/dev/null | sed -E 's/^ +U //' | sort -u > "$T/und.txt"
sed -E 's/\(.*//' "$T/def.txt" | sort -u > "$T/nomes.txt"
n=0
while IFS= read -r s; do
  base="${s%%(*}"
  case "$base" in operator*|*"::operator"*) continue;; esac
  if grep -qxF "$base" "$T/nomes.txt" && ! grep -qxF "$s" "$T/def.txt"; then
    echo "  SEM DEFINICAO: $s"; grep -F "$base(" "$T/def.txt" | sed 's/^/      definida: /'; n=$((n+1))
  fi
done < "$T/und.txt"
echo "chamadas sem definicao com a mesma assinatura: $n"
# P-A (08/12): o modelo PUBLICO de segredos (include/secrets.example.h) precisa compilar em todo .cpp
# que inclui secrets.h. Sem -Werror aqui: as constantes de exemplo que um arquivo nao usa geram aviso
# de "variavel nao usada", igual ao build real com o secrets.h do titular.
modelo=0; mruim=0
if [ -f include/secrets.example.h ]; then
  mkdir -p "$T/modelo"; cp include/secrets.example.h "$T/modelo/secrets.h"
  MFLAGS=(-std=gnu++17 -Wall -Wextra -Wno-unused-parameter -Wno-unused-variable -DESP32 -DLOG_LEVEL=2 -DENABLE_OLED=1 -I"$T/modelo" -Itest_host/link/stubs -Iinclude -I"$PROTO" -I"$AJ")
  for f in $(grep -rl --include='*.cpp' 'secrets.h' src | sort); do
    if g++ "${MFLAGS[@]}" -c "$f" -o "$T/modelo/x.o" 2>"$T/err.txt"; then modelo=$((modelo+1)); else mruim=$((mruim+1)); echo "MODELO NAO COMPILA: $f"; head -5 "$T/err.txt"; fi
  done
  echo "secrets.example.h: compila em $modelo .cpp, $mruim com erro"
fi
[ "$ruim" -eq 0 ] && [ "$n" -eq 0 ] && [ "$mruim" -eq 0 ] && [ "$bruim" -eq 0 ]
