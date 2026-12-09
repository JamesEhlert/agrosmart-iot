#!/usr/bin/env bash
# AgroSmart V5 - roda a suite de testes das regras do Firestore no EMULADOR (nada toca a producao).
# Uso: bash run_testes.sh [arquivo_de_regras ...]   (padrao: ../firestore.rules, nos dois repositorios)
# T-26 (08/12): o firebase-tools 15 recusa regras fora da pasta do projeto ("../firestore.rules").
# Agora o firebase.json aponta para ./firestore.rules, uma COPIA feita aqui antes de cada rodada
# (ignorada pelo git). Os testes tambem leem o arquivo escolhido (RULES_FILE).
# Saida != 0 se algum teste falhar em qualquer arquivo (portao do CI).
# repo 1.0.1 (09/12): "node --test tests/" (pasta) so funciona ate o Node 20; no Node 22 o node tenta
# executar a pasta como arquivo ("test at tests:1:1") e a suite nem roda (1a execucao do CI publico).
# Agora a lista de arquivos vai explicita (tests/*.test.mjs), o que vale em qualquer versao.
cd "$(dirname "$0")" || exit 1
[ $# -eq 0 ] && set -- ../firestore.rules
JV=$(java -version 2>&1 | awk -F'"' '/version/{print $2}' | cut -d. -f1)
# repo 1.5.1: versoes EXATAS (Scorecard Pinned-Dependencies) e npm ci com o lock versionado.
FT="firebase-tools@15.38.1"; [ "${JV:-0}" -lt 21 ] && FT="firebase-tools@13.35.1"
echo "Java ${JV:-?} -> $FT | Node $(node -v)"
npm ci --no-audit --no-fund --silent >/dev/null 2>&1 || { echo "ERRO: npm ci falhou (package-lock.json em dia?)"; exit 1; }
RC=0
for R in "$@"; do
  echo; echo "=== Regras: $R ==="
  [ -f "$R" ] || { echo "ERRO: arquivo de regras nao encontrado: $R"; RC=1; continue; }
  [ "$R" -ef firestore.rules ] || cp "$R" firestore.rules
  RULES_FILE="firestore.rules" npx --yes "$FT" emulators:exec --only firestore --project demo-agrosmart-rules \
    "node --test --test-reporter=spec tests/*.test.mjs" > /tmp/rules_run.log 2>&1
  E=$?
  grep -E '(✔|✖) R[0-9]{2}|ℹ (tests|pass|fail) ' /tmp/rules_run.log
  grep -qE '(✔|✖) R[0-9]{2}' /tmp/rules_run.log || { echo "--- (sem resultados; ultimas linhas do log)"; tail -60 /tmp/rules_run.log; }
  echo "exit=$E"; [ "$E" -ne 0 ] && RC=$E
done
exit $RC
