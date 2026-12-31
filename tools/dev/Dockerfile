# AgroSmart V5 - imagem de testes: as MESMAS ferramentas e versoes do CI, para rodar todas as suites em
# qualquer maquina com Docker (TA-01). Nao contem segredo nenhum e nao fala com a AWS, o Firebase ou a
# estacao. Uso (na raiz do repositorio):
#   docker compose run --rm testes            # tudo
#   docker compose run --rm testes rapido     # tudo menos compilar o firmware e os sanitizadores
# Detalhes: docs/testing.md, secao "Everything with one command (Docker)".
#
# Camadas da mais estavel para a mais volatil: ferramentas -> dependencias fixadas (hash/lock) -> codigo.
# Mudar so o codigo reaproveita tudo o que veio antes (a reconstrucao leva segundos).

# Mesma base do CI: o GitHub Actions roda em Ubuntu 24.04 (g++ 13). Com outro compilador o resultado muda:
# o g++ 12 do Debian, com os sanitizadores, acusa um falso positivo de -Wformat-truncation num teste que usa
# um buffer pequeno de proposito (achado na 1a construcao desta imagem). Daqui so se copia o Node 22.
FROM node:22-bookworm@sha256:a9d1a8d55c021ed343f07bf360b214da01a663c00e1ea1ab925e64b296611a31 AS node

# Imagens base fixadas por digest (o Dependabot do repositorio privado propoe as atualizacoes, com teste).
FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391
ENV DEBIAN_FRONTEND=noninteractive
# g++ 13 e Java 21 (o emulador do Firestore exige) do proprio Ubuntu; Python 3.11 (o runtime das Lambdas)
# do PPA deadsnakes, porque o Ubuntu 24.04 traz o 3.12.
RUN apt-get update \
 && apt-get install -y --no-install-recommends software-properties-common gpg-agent ca-certificates git g++ openjdk-21-jre-headless \
 && add-apt-repository -y ppa:deadsnakes/ppa \
 && apt-get update \
 && apt-get install -y --no-install-recommends python3.11 python3.11-venv \
 && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
 && python3.11 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH \
    ARDUINOJSON_SRC=/opt/ArduinoJson/src \
    PLATFORMIO_LIBDEPS_DIR=/opt/pio-libdeps \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    REDOCLY_TELEMETRY=off \
    REDOCLY_SUPPRESS_UPDATE_NOTICE=true

# ArduinoJson (so os headers), a mesma versao fixada no firmware/station/platformio.ini.
ARG ARDUINOJSON_TAG=v6.21.5
RUN git clone --quiet --depth 1 --branch "$ARDUINOJSON_TAG" https://github.com/bblanchon/ArduinoJson.git /opt/ArduinoJson \
 && rm -rf /opt/ArduinoJson/.git

# Python: pytest/cryptography e PlatformIO, as mesmas listas com hash do CI (--require-hashes).
COPY cloud/aws/tests/requirements-dev.txt /tmp/req/dev.txt
COPY .github/ci-requirements/platformio.txt /tmp/req/platformio.txt
RUN pip install --no-cache-dir --require-hashes -r /tmp/req/dev.txt \
 && pip install --no-cache-dir --require-hashes -r /tmp/req/platformio.txt

# PlatformIO: plataforma ESP32, toolchain e bibliotecas do platformio.ini (camada so muda com ele).
COPY firmware/station/platformio.ini /tmp/pio/platformio.ini
RUN cd /tmp/pio && pio pkg install -e esp32doit-devkit-v1 && rm -rf /tmp/pio

# Node: dependencias exatas (package-lock.json) do site e dos verificadores da documentacao; firebase-tools
# e o emulador do Firestore baixados aqui, para a suite das regras rodar sem baixar nada.
COPY apps/web/package.json apps/web/package-lock.json /repo/apps/web/
COPY docs/contratos/package.json docs/contratos/package-lock.json /repo/docs/contratos/
COPY cloud/aws/lambdas/AgroSmart_Firebase_Authorizer/package.json cloud/aws/lambdas/AgroSmart_Firebase_Authorizer/package-lock.json /repo/cloud/aws/lambdas/AgroSmart_Firebase_Authorizer/
RUN cd /repo/apps/web && npm ci --no-audit --no-fund \
 && cd /repo/docs/contratos && npm ci --no-audit --no-fund \
 && cd /repo/cloud/aws/lambdas/AgroSmart_Firebase_Authorizer && npm ci --ignore-scripts --no-audit --no-fund \
 && npx --yes firebase-tools@15.38.1 setup:emulators:firestore

# Por ultimo o codigo (o .dockerignore deixa de fora node_modules, builds e qualquer arquivo de segredo).
COPY . /repo
WORKDIR /repo
ENTRYPOINT ["bash", "tools/dev/testar.sh"]
