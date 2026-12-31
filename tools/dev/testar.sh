#!/usr/bin/env bash
# AgroSmart V5 - roda, com um comando, as suites de teste do CI (GitHub Actions) neste repositorio.
# Fora daqui, so no CI: ponta a ponta do site (Playwright), gitleaks, CodeQL, Scorecard, lint, piso de cobertura e a
# compilacao do supervisor C3 e do nucleo 3 (tabela em docs/testing.md).
# Feito para rodar dentro da imagem de testes (tools/dev/Dockerfile, via `docker compose run --rm testes`),
# mas funciona em qualquer Linux/macOS que tenha as ferramentas (Node 22, Python 3.11+, Java 21, g++).
#
# Uso:
#   bash tools/dev/testar.sh                 # tudo
#   bash tools/dev/testar.sh rapido          # tudo menos a compilacao do firmware e os sanitizadores
#   bash tools/dev/testar.sh nuvem site      # so as suites escolhidas
# Suites: nuvem, regras, site, docs, firmware, supervisor, firmware-san, firmware-build
#
# Seguranca: nao usa rede para falar com a AWS, o Firebase ou a estacao; nada toca a producao. A compilacao
# do firmware usa o modelo publico de segredos (include/secrets.example.h) e RECUSA rodar se ja existir um
# include/secrets.h que nao seja copia do modelo (um arquivo real nunca deve ser lido nem sobrescrito).
# Saida: tabela-resumo; codigo 0 so se todas as suites escolhidas passarem.
set -uo pipefail

RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$RAIZ" || exit 2
LOGS="${TESTAR_LOGS:-${TMPDIR:-/tmp}/agrosmart-testes}"
mkdir -p "$LOGS"
ARDUINOJSON_SRC="${ARDUINOJSON_SRC:-/opt/ArduinoJson/src}"
SLOT_OTA=1966080   # app0/app1 em min_spiffs.csv (0x1E0000): o .bin precisa caber no slot de OTA
export REDOCLY_TELEMETRY=off REDOCLY_SUPPRESS_UPDATE_NOTICE=true   # sem telemetria saindo do container

TODAS=(nuvem regras site docs firmware supervisor firmware-san firmware-build)
RAPIDO=(nuvem regras site docs firmware supervisor)
if [ $# -eq 0 ]; then ESCOLHIDAS=("${TODAS[@]}")
elif [ "$1" = "rapido" ]; then ESCOLHIDAS=("${RAPIDO[@]}")
else ESCOLHIDAS=("$@"); fi

agora() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }
declare -a RESUMO=()
FALHAS=0

rodar() {   # rodar <nome> <funcao>
  local nome="$1" fn="$2" ini fim rc
  echo; echo "=== $(agora) $nome ==="
  ini=$(date +%s)
  # subshell: o `cd` e o `set -e` de uma suite nao vazam para a seguinte
  ( cd "$RAIZ" && "$fn" ) > "$LOGS/$nome.log" 2>&1
  rc=$?
  fim=$(date +%s)
  tail -n 15 "$LOGS/$nome.log"
  if [ $rc -eq 0 ]; then RESUMO+=("| $nome | OK | $((fim - ini)) s |")
  else RESUMO+=("| $nome | FALHOU (codigo $rc; log: $LOGS/$nome.log) | $((fim - ini)) s |"); FALHAS=$((FALHAS + 1)); fi
}

suite_nuvem() {
  set -e
  python3 -m py_compile cloud/aws/lambdas/*/*.py
  node --check cloud/aws/lambdas/AgroSmart_Firebase_Authorizer/AgroSmart_Firebase_Authorizer.mjs
  # auth 5.34.0: testes de comportamento do autorizador (a biblioteca jose vem do package-lock.json)
  ( cd cloud/aws/lambdas/AgroSmart_Firebase_Authorizer && { [ -d node_modules ] || npm ci --ignore-scripts --no-audit --no-fund; } )
  node --test cloud/aws/tests/authorizer/authorizer_v534.test.mjs
  python3 -B -m unittest discover -s cloud/aws/tests -p 'test_*.py'
  python3 -B -m pytest -q -p no:cacheprovider cloud/aws/tests/caracterizacao
}

suite_regras() {
  bash cloud/firebase/rules-tests/run_testes.sh
}

suite_site() {
  set -e
  cd apps/web
  [ -d node_modules ] || npm ci --no-audit --no-fund
  npx vitest run
  npm run build
}

suite_docs() {
  set -e
  ( cd docs/contratos
    [ -d node_modules ] || npm ci --no-audit --no-fund
    npx redocly lint openapi.yaml
    node verificar_contratos.mjs
    node ../verificar_links.mjs ../..
    node verificar_mermaid.mjs ../.. )
  python3 -B -m unittest discover -s .github/scripts
  python3 -B docs/hardware/esquema/esquema.py verificar
}

suite_firmware() {
  ARDUINOJSON_SRC="$ARDUINOJSON_SRC" bash firmware/station/test_host/rodar_todos.sh
}

# SUP-CI-01: o supervisor externo ESP32-C3 (maquina de estados, protocolo, bateria e guardas do codigo)
suite_supervisor() {
  bash firmware/supervisor-c3/test_host/rodar_todos.sh
}

suite_firmware_san() {
  local dir
  dir="$(mktemp -d)"
  printf '%s\n' '#!/bin/bash' \
    'exec /usr/bin/g++ "$@" -fsanitize=address,undefined -fno-sanitize=shift -fno-sanitize-recover=all -fno-omit-frame-pointer -g -O1' \
    > "$dir/g++"
  chmod +x "$dir/g++"
  PATH="$dir:$PATH" ARDUINOJSON_SRC="$ARDUINOJSON_SRC" ASAN_OPTIONS=detect_leaks=1 UBSAN_OPTIONS=print_stacktrace=1 \
    bash firmware/station/test_host/rodar_todos.sh
}

suite_firmware_build() {
  set -e
  cd firmware/station
  local real=include/secrets.h modelo=include/secrets.example.h
  if [ -f "$real" ] && ! cmp -s "$real" "$modelo"; then
    echo "RECUSADO: existe um include/secrets.h que nao e o modelo publico. Este script nunca usa segredos reais."
    return 3
  fi
  cp "$modelo" "$real"
  trap 'rm -f "$RAIZ/firmware/station/include/secrets.h"' RETURN
  pio run -e esp32doit-devkit-v1
  local bin=.pio/build/esp32doit-devkit-v1/firmware.bin tam ver
  tam=$(stat -c%s "$bin")
  ver=$(sed -nE 's/.*-D FW_VERSION=\\"([0-9.]+)\\".*/\1/p' platformio.ini | head -1)
  # versao vazia casaria com qualquer imagem, e o ponto do grep comum casa com qualquer letra
  [ -n "$ver" ] || { echo "FW_VERSION nao encontrada no platformio.ini"; return 1; }
  grep -aqF "$ver" "$bin" || { echo "FW_VERSION $ver nao encontrada na imagem"; return 1; }
  [ "$tam" -lt "$SLOT_OTA" ] || { echo "imagem ($tam B) nao cabe no slot de OTA ($SLOT_OTA B)"; return 1; }
  echo "firmware $ver: $tam B ($((tam * 100 / SLOT_OTA))% do slot de OTA) sha256 $(sha256sum "$bin" | cut -d' ' -f1)"
}

echo "AgroSmart V5 - testes ($(agora)) em $RAIZ"
echo "Ferramentas: node $(node -v 2>/dev/null || echo '?') | $(python3 --version 2>&1) | java $(java -version 2>&1 | awk -F'"' '/version/{print $2; exit}') | g++ $(g++ -dumpfullversion 2>/dev/null || echo '?')"
for s in "${ESCOLHIDAS[@]}"; do
  case "$s" in
    nuvem) rodar nuvem suite_nuvem ;;
    regras) rodar regras suite_regras ;;
    site) rodar site suite_site ;;
    docs) rodar docs suite_docs ;;
    firmware) rodar firmware suite_firmware ;;
    supervisor) rodar supervisor suite_supervisor ;;
    firmware-san) rodar firmware-san suite_firmware_san ;;
    firmware-build) rodar firmware-build suite_firmware_build ;;
    *) echo "suite desconhecida: $s (use: ${TODAS[*]} ou rapido)"; exit 2 ;;
  esac
done

echo
echo "## Resumo ($(agora))"
echo "| Suite | Resultado | Tempo |"
echo "|---|---|---|"
printf '%s\n' "${RESUMO[@]}"
[ "$FALHAS" -eq 0 ] && echo "TUDO OK" || echo "$FALHAS suite(s) falharam"
exit $(( FALHAS > 0 ? 1 : 0 ))
