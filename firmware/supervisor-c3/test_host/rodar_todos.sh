#!/usr/bin/env bash
# AgroSmart V5 - supervisor C3 (sup 1.0.0): todos os testes no PC (TA-08). Sem placa, sem PlatformIO.
#   1. maquina de estados + bateria + protocolo, com as duas pontas simuladas (g++ C++17, -Werror)
#   2. src/main.cpp compila contra stubs com as assinaturas do ESP-IDF 4.4 (nos dois builds: jardim e bancada)
#   3. guardas de seguranca no fonte (sem radio, EN so dreno aberto em 0, pinos do projeto)
#   4. autoteste das guardas: versoes adulteradas do main.cpp TEM de ser reprovadas
# Uso (de qualquer pasta): bash supervisor-c3/test_host/rodar_todos.sh
set -euo pipefail
cd "$(dirname "$0")/.."
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT

g++ -std=c++17 -Wall -Wextra -Werror -Iinclude test_host/supervisor_host_test.cpp -o "$T/sup.bin"
printf '%-28s ' "maquina de estados:"; "$T/sup.bin" | tail -1

for cfg in "1 0" "0 1"; do
  set -- $cfg
  g++ -std=c++17 -Wall -Wextra -Werror -fsyntax-only -Iinclude -Itest_host/stubs \
    -DSUP_LIGHT_SLEEP="$1" -DSUP_LOG="$2" -DSUP_VERSION='"teste"' src/main.cpp
done
printf '%-28s %s\n' "main.cpp (stubs IDF 4.4):" "compila nos 2 builds (sono leve/log)"

printf '%-28s ' "guardas de seguranca:"; python3 -B test_host/verificar_regras.py .

# Autoteste: cada adulteracao abaixo precisa ser reprovada pela guarda.
falhas=0
adulterar() {
  local nome="$1" expr="$2"
  rm -rf "$T/mut" && mkdir -p "$T/mut" && cp -r include src "$T/mut/"
  python3 -I -c "import sys,pathlib; p=pathlib.Path(sys.argv[1]); s=p.read_text(encoding='utf-8'); exec(sys.argv[2]); p.write_text(s, encoding='utf-8')" "$T/mut/src/main.cpp" "$expr"
  if python3 -B test_host/verificar_regras.py "$T/mut" >/dev/null; then
    echo "AUTOTESTE FALHOU: guarda aceitou '$nome'"; falhas=$((falhas+1))
  fi
}
adulterar "EN em 1"            "s = s.replace('gpio_set_level(kEn, 0);', 'gpio_set_level(kEn, 1);')"
adulterar "EN saida normal"    "s = s.replace('GPIO_MODE_OUTPUT_OD); // dreno', 'GPIO_MODE_OUTPUT); // dreno')"
adulterar "Wi-Fi incluido"     "s = s.replace('#include <Arduino.h>', '#include <Arduino.h>\n#include <WiFi.h>')"
adulterar "esp_wifi chamado"   "s = s.replace('setCpuFrequencyMhz(80);', 'setCpuFrequencyMhz(80); esp_wifi_start();')"
adulterar "EN preso"           "s = s.replace('delay(supcfg::RESET_PULSE_MS);', 'gpio_hold_en(kEn); delay(supcfg::RESET_PULSE_MS);')"
adulterar "EN por digitalWrite" "s = s.replace('enRelease();\n}', 'enRelease(); digitalWrite(supcfg::PIN_EN_RESET, 0);\n}', 1)"
adulterar "EN como saida"      "s = s.replace('out.pin_bit_mask = 1ULL << supcfg::PIN_BEAT_OUT;', 'out.pin_bit_mask = 1ULL << supcfg::PIN_EN_RESET;')"
rm -rf "$T/mut" && mkdir -p "$T/mut" && cp -r include src "$T/mut/"
sed -i 's/PIN_BEAT_OUT = 1;/PIN_BEAT_OUT = 26;/' "$T/mut/include/sup_config.h"
if python3 -B test_host/verificar_regras.py "$T/mut" >/dev/null; then echo "AUTOTESTE FALHOU: guarda aceitou pino 26"; falhas=$((falhas+1)); fi
if [ "$falhas" -ne 0 ]; then exit 1; fi
printf '%-28s %s\n' "autoteste das guardas:" "8 adulteracoes reprovadas"
