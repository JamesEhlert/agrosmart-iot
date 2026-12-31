# Política de versões

O AgroSmart é feito de partes que vão para lugares diferentes: o firmware vai para a placa por OTA,
o site para o Firebase Hosting, cada Lambda para a AWS e as regras para o Firestore. Por isso **cada
parte tem a sua própria versão**, e uma mudança só aumenta a versão da parte que mudou.

## Componentes e onde a versão está escrita

| Componente | Versão no ar (2026-12-31) | Tag | Onde a versão está no código |
|---|---|---|---|
| Firmware da estação | 5.35.3 (por OTA em 25/12, publicada em 29/12; a estação ainda está na bancada) | `fw-vX.Y.Z` | `FW_VERSION` em [`platformio.ini`](../firmware/station/platformio.ini) (valor de reserva em [`app_config.h`](../firmware/station/include/config/app_config.h)) |
| Site (painel web) | 5.90.0 | `web-vX.Y.Z` | `version` em [`apps/web/package.json`](../apps/web/package.json); o build injeta como `__APP_VERSION__` |
| Comandos (Lambda SendCommand) | 5.48.0 | `cmd-vX.Y.Z` | cabeçalho `VERSAO:` e campo `fw_backend` da resposta, em [`AgroSmart_V5_SendCommand.py`](../cloud/aws/lambdas/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py) (módulos em [`sendcommand/`](../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/README.md)) |
| Confirmações (Lambda AckToFirestore) | 5.39.0 | `ack-vX.Y.Z` | cabeçalho `VERSAO:` em [`AgroSmart_V5_AckToFirestore.py`](../cloud/aws/lambdas/AgroSmart_V5_AckToFirestore/AgroSmart_V5_AckToFirestore.py) |
| Agendador (Lambda Scheduler_Logic) | 5.36.0 | `sched-vX.Y.Z` | cabeçalho `VERSAO:` em [`AgroSmart_Scheduler_Logic.py`](../cloud/aws/lambdas/AgroSmart_Scheduler_Logic/AgroSmart_Scheduler_Logic.py) |
| Presença (Lambda PresenceToFirestore) | 5.31.0 | `presence-vX.Y.Z` (desde 5.30.0) | cabeçalho `VERSAO:` |
| Autorizador (Lambda Node.js) | 5.34.0 | `auth-vX.Y.Z` (desde 5.34.0) | cabeçalho `VERSAO:`, constante `VERSION` e `version` do `package.json`, em [`AgroSmart_Firebase_Authorizer`](../cloud/aws/lambdas/AgroSmart_Firebase_Authorizer/) (um teste confere que os três dizem o mesmo) |
| Leituras (Lambda GetTelemetry) | 5.33.0 | `tel-vX.Y.Z` (desde 5.29.0) | cabeçalho `VERSAO:` e campo `fw_backend` dos logs, em [`AgroSmart_V5_GetTelemetry.py`](../cloud/aws/lambdas/AgroSmart_V5_GetTelemetry/AgroSmart_V5_GetTelemetry.py) |
| Resumos da telemetria (Lambda TelemetryRollup) | 5.2.0 | `rollup-vX.Y.Z` (desde 5.0.0) | cabeçalho `VERSAO:` e constante `VERSAO`, em [`AgroSmart_V5_TelemetryRollup.py`](../cloud/aws/lambdas/AgroSmart_V5_TelemetryRollup/AgroSmart_V5_TelemetryRollup.py) |
| Regras do Firestore | 5.37.0 | `rules-vX.Y.Z` | comentário `VERSAO:` no topo de [`firestore.rules`](../cloud/firebase/firestore.rules) |
| Repositório (CI, documentação, testes publicados) | topo do CHANGELOG (depois da `repo-v1.16.15` as versões do repositório saem junto das outras publicações, sem tag própria) | `repo-vX.Y.Z` | [`CHANGELOG.md`](../CHANGELOG.md) |
| Supervisor externo ESP32-C3 | 1.0.0 (código; ainda não gravado na placa) | — (publicado junto de uma `repo-v`) | `SUP_VERSION` em [`platformio.ini`](../firmware/supervisor-c3/platformio.ini) do supervisor |

A tabela é um retrato da data do cabeçalho. Entre uma revisão e outra, quem manda é o [`CHANGELOG.md`](../CHANGELOG.md)
e a lista de [releases](https://github.com/JamesEhlert/agrosmart-iot/releases).

As tags `cmd-v`, `ack-v`, `rules-v` e `tel-v` passaram a ser usadas a partir das versões 5.40.0, 5.35.0,
5.33.0 e 5.29.0; a `rollup-v` nasce com a função, na 5.0.0 (dezembro de 2026). As Lambdas sem tag própria seguem a mesma regra de versão; a tag é criada na próxima mudança
de cada uma. Uma tag que aparece no histórico mas não está na tabela marca uma versão que foi
**revertida** (o motivo fica no CHANGELOG): o histórico não é reescrito.

**Por que todas começam em 5:** é a quinta geração do sistema (V5). O número grande é compartilhado
para deixar claro a que geração cada parte pertence; dentro da V5, cada parte anda no seu ritmo.

## O que cada número significa (SemVer adaptado)

O projeto segue o [Versionamento Semântico](https://semver.org/lang/pt-BR/): `MAIOR.MENOR.CORREÇÃO`.

| Sobe | Quando | Exemplo real |
|---|---|---|
| **MAIOR** (5 → 6) | Muda a geração do sistema: contratos novos, outro repositório | V6 (planejada), com mais autonomia local |
| **MENOR** (5.30 → 5.31) | Comportamento novo ou contrato ampliado, compatível com o resto | Firmware 5.31.0: barômetro BMP280 e monitor de bateria |
| **CORREÇÃO** (5.30.5 → 5.30.6) | Defeito corrigido, sem comportamento novo | Firmware 5.30.6: coletas repetidas ao mudar o display pelo site |

Para o **repositório** (`repo-v1.x`), a versão MENOR sobe quando entra documentação ou automação
nova (por exemplo, 1.3.0: testes de caracterização) e a CORREÇÃO sobe para ajustes (1.3.1: versões
das dependências de teste).

## Regras de compatibilidade

1. **O site novo tem de funcionar com a nuvem anterior.** As partes vão ao ar em momentos diferentes;
   se o site depender de um campo novo da Lambda, ele trata a ausência do campo. A regra nasceu de um
   incidente em que site e regras subiram fora de ordem (ver o CHANGELOG do repositório privado,
   resumido em [Desafios e lições](../README.md#challenges-and-lessons-learned)).
2. **Contratos mudam nos dois lados no mesmo pacote.** Mudou um limite, rota, campo ou tópico MQTT?
   Atualize [`docs/contratos/`](contratos/) e a [especificação](especificacao/) juntos; o workflow
   **Docs** reprova se o código e o contrato divergirem.
3. **Firmware só avança.** O servidor recusa instalar a mesma versão ou uma mais antiga (RN-081 em
   [regras de negócio](especificacao/regras-de-negocio.md#8-atualização-de-firmware-ota)), e a estação
   volta sozinha para a versão anterior se a nova não se provar saudável.
4. **Esquema de telemetria versionado.** As leituras levam `schema_version`; leitores antigos ignoram
   campos que não conhecem, e campos não são reaproveitados com outro significado.

## Como uma versão é lançada

1. A mudança é feita numa branch e entra por *pull request*, com os testes do componente verdes.
2. O número sobe **no código** (tabela acima) e o `CHANGELOG.md` ganha uma seção no formato
   [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) (Adicionado, Alterado, Corrigido,
   Segurança).
3. Antes de mudar qualquer coisa é criado um **ponto de restauração**: a tag
   `ponto-restauracao-AAAAMMDD-<pacote>` no estado anterior e um ZIP com os arquivos como estavam.
   Em produção, além disso, a Lambda ganha uma versão imutável na AWS e um script de desfazer.
4. Depois do deploy conferido, a tag do componente (`fw-v…`, `web-v…`) marca o commit.
5. Este repositório público é regenerado pelo exportador com a mesma tag; as releases daqui são
   retratos dessas tags, sem os commits intermediários.
6. A tag chegando aqui dispara o workflow [**Release**](../.github/workflows/release.yml), que cria a
   [GitHub Release](https://github.com/JamesEhlert/agrosmart-iot/releases) da versão.

## Releases no GitHub

Cada tag de componente tem uma release com:
- **as notas** tiradas da seção daquela versão no [`CHANGELOG.md`](../CHANGELOG.md) (gerador em
  [`.github/scripts/release_notes.py`](../.github/scripts/release_notes.py), com testes). Uma versão
  que outra desfez aparece marcada como **revertida**, e uma seção compartilhada (por exemplo,
  firmware e site lançados juntos) diz isso. **Tag sem seção no CHANGELOG não vira release**: o
  workflow para antes de criar qualquer coisa;
- **o arquivo-fonte** do repositório naquela tag (`agrosmart-iot-<tag>.tar.gz`) e o SHA-256 dele;
- **a proveniência assinada** (`provenance.sigstore.json`): uma atestação de build do GitHub, assinada
  pelo Sigstore sem chave guardada, que prova que o arquivo foi gerado por este workflow a partir deste
  repositório. Para conferir:
  ```bash
  gh attestation verify agrosmart-iot-repo-v1.9.0.tar.gz -R JamesEhlert/agrosmart-iot
  ```
- nas releases do repositório (`repo-v…`), também o **SBOM** (lista de dependências em SPDX).

A release marcada como **Latest** é sempre a do repositório (`repo-v…`), que representa o conjunto
publicado; as releases de componentes não tiram essa marca. O workflow separa permissões: o plano só lê,
e só o passo que publica pode criar releases e assinar.

Detalhes do fluxo de trabalho: [CONTRIBUTING.md](../CONTRIBUTING.md).
