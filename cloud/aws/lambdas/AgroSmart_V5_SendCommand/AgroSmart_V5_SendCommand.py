"""
=====================================================================================
ARQUIVO: backend/LambdasFuncs/AgroSmart_V5_SendCommand/AgroSmart_V5_SendCommand.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
RESPONSAVEL PELA ALTERACAO: Revisao de Seguranca (Fase 3 / Parte A — OTA Assinado + Anti-Downgrade)
DATA DE CRIACAO: 2026-02-18 06:00
ULTIMA ATUALIZACAO: 2026-12-25T03:51:00Z (UTC)
VERSAO: v5.48.0 — erro de dependência vira 503, reserva solta em publicação recusada, limite do `config` só do titular
=====================================================================================
CHANGELOG v5.48.0 (2026-12-25, auditoria das Lambdas de 23/12, pacote `cmd` 5.48.0):
- ERR-CLASS-01: "não consegui conferir" deixa de virar "sem permissão". DESLIGAR e `config` sem cliente do
  Firestore respondiam 403 (o LIGAR já dava 503); falha do Firestore na transação da reserva respondia 500.
  Os dois casos agora respondem 503 com `Retry-After` e `reason="dependency_unavailable"`. Nada é
  publicado nesses casos (igual a antes): a decisão sobre o DESLIGAR sem Firestore é o CMD-OFF-FS-DEP-01.
  Publicação que o IoT Core não aceitou por limite, erro interno ou rede também responde 503 (antes 500);
  o comando fica `publish_failed` e o reenvio do mesmo `command_id` republica dentro da validade.
- CMD-PUBFAIL-LOCK-01: publicação RECUSADA pela AWS (acesso negado, pedido inválido, limite estourado nas
  duas tentativas) solta a reserva da válvula na hora, porque o comando não saiu da nuvem. Antes a
  reserva ficava até vencer (até ~16 min num LIGAR de 15 min) e outro LIGAR recebia 409: o ramo que a
  soltaria exigia `valve_pending` diferente de True e a reserva nova é sempre `valve_pending=True`.
  Tempo esgotado e erro interno da AWS (entrega incerta) continuam mantendo a reserva. Mesma lista de
  códigos do agendador 5.35.0.
- CMD-CFG-RL-PREAUTH-01: o limite de ajustes por estação (`cfg_dev`, 6 por minuto) deixa de ser gasto
  pelo pedido de `config` do convidado, que é sempre recusado com 403. Antes, 6 pedidos recusados do
  convidado deixavam o titular com 429 no minuto. O limite por pessoa do convidado continua valendo.
- JSON-DEPTH-01: corpo JSON com milhares de níveis (`RecursionError`) responde 400, como qualquer JSON
  inválido; antes era 500 com log de erro, inclusive na rota anônima `/demo/claim`.
- DEMO-CLAIM-SLEEP-01: no resgate do passe, o limite por IP é gasto ANTES da conferência do `device_id`.
  Antes, pedido anônimo com `device_id` inválido dormia 0,35 s sem gastar o limite.
- INPUT-TYPES-01 (nota da Ack 5.38.0): `command_id` no formato `__x__` (nome que o Firestore reserva)
  é recusado com 400 em vez de falhar na gravação.
- O campo `fw_backend` do log volta a dizer a versão certa (estava parado em `v5.46.1`).
CHANGELOG v5.47.0 (2026-12-16, TB-46 do OTA 5.33.3 → 5.34.0):
- CMD-TTL-ON-01: o LIGAR passa a valer `COMMAND_TTL_ON_SECONDS` (padrão 45 s, faixa 20..120) em vez dos
  120 s de `COMMAND_TTL_SECONDS` (que continua valendo para DESLIGAR, config e OTA). No TB-46 o titular
  clicou LIGAR com o roteador caído e a válvula abriu 32 a 62 s depois, quando a sessão MQTT voltou. A
  estação já recusa LIGAR vencido (`command_expired`); o site desiste de esperar aos 20 s. O DESLIGAR
  continua valendo sempre (a estação executa OFF mesmo vencido).
- CMD-ON-OFFLINE-01: LIGAR novo com a estação marcada offline (`online=false` ou `connection.state=offline`)
  é recusado com 409 `station_offline` (Retry-After 30 s), antes de reservar a válvula. Antes só o site
  bloqueava. Na dúvida (campo ausente) não bloqueia. DESLIGAR nunca é recusado. `ON_REQUIRES_ONLINE=false`
  volta ao comportamento antigo sem deploy.
- OTA-LOCK-TTL-01: com o download confirmado pela estação (`ota_status.status=started`), a trava de OTA
  vale até `started_epoch` + `OTA_DOWNLOAD_LOCK_SECONDS` (padrão 900 s = os 15 min do site e a validade do
  link). O pedido sem resposta (pending/received) continua soltando em `OTA_LOCK_TTL_SECONDS` (5 min).
- CMD-RETRY-EXP-01 (17/12, auditorias externas de 13/12 e 16/12, TA-36): o reenvio do MESMO `command_id`
  de um LIGAR (`pending` há ≥ 30 s ou `publish_failed`) só é publicado dentro da validade ORIGINAL. Vencida,
  responde 409 `command_expired` sem publicar, sem renovar a validade e sem mexer na reserva; antes, a
  validade vencida virava `agora + TTL` e uma intenção de minutos atrás podia abrir a válvula agora.
  Documento antigo sem `on_expires_epoch` usa `created_epoch + COMMAND_TTL_ON_SECONDS`. DESLIGAR, config e
  OTA seguem a regra antiga (OFF sempre aceito). A ponta do agendador (reenvio de `publish_failed`) vai na
  próxima versão dele, junto do SCH-ON-OFFLINE-01.
CHANGELOG v5.46.1 (2026-12-14, TB-42 de 13/12):
- FW-OTA-BUDGET-02: o link pré-assinado do OTA passa de 600 s para 900 s (`OTA_PRESIGNED_URL_TTL_SEC`).
  No TB-42 (5 quedas do roteador, a última a 96 %) o download levou 445,6 s do prazo de 480 s da
  estação; a fw 5.33.3 sobe o prazo para 720 s e a estação usa o menor entre o prazo dela e a validade
  do link menos 20 s. Faixa travada em 900..1800 s: valor menor (inclusive um 600 antigo na variável de
  ambiente) volta para 900; maior fica em 1800. O link continua fora dos logs.
CHANGELOG v5.46.0 (2026-12-12, auditoria de segurança de 10/12: blindar o passe do convidado):
- DEMO-LOCK-01: no resgate do passe, o hash do código é comparado ANTES do bloqueio anti-força-bruta.
  O código CERTO entra mesmo com o passe "travado" (antes, 30 códigos errados de qualquer pessoa, com o
  `device_id` que está no site, recusavam o código do recrutador por 10 min). Código errado durante o
  bloqueio continua com o mesmo 403 genérico e não grava nada. O contador e o `locked_until_epoch`
  viram sinal: WARN `demo_pass_bruteforce_signal` quando o bloqueio começa e quando o código certo passa
  por cima dele; o painel do titular continua lendo `demo_summary`. A defesa real é o limite por IP (6/min)
  + 2^40 combinações. `DEMO_LOCK_BLOCKS_VALID_CODE=true` volta ao comportamento antigo sem deploy.
- DEMO-ACCT-01 (camada 2): se a conta Demo compartilhada SUMIR do Firebase Auth (um convidado pode
  apagá-la com o próprio token, se a exclusão pelo cliente estiver ligada), o resgate a recria com o mesmo
  UID (sem e-mail, sem senha) e emite ERROR `demo_account_recreated`. No máximo 1 recriação a cada 10 min
  por container. Conta desativada (`disabled`) continua recusada: é o interruptor do titular. Conta com
  e-mail, telefone ou provedor vinculado só gera WARN `demo_account_sign_in_methods` (1 vez por container,
  só os nomes dos provedores): a limpeza automática espera o DIAGNOSTICO mostrar como a conta é hoje.
- LOG-MIN-01 (parte da SendCommand): o log não leva mais o UID inteiro. Cada linha traz `uid8` (8 primeiros
  caracteres) e `uid_hash` (SHA-256 truncado, para correlacionar; o UID do Firebase tem ~165 bits, então o
  hash não é revertido por força bruta, ao contrário do IP). Campos `demo_uid` viram `demo_uid8`, e um UID
  inteiro que apareça dentro de um texto de erro é trocado por `<uid8>…`.
- CORS-02: a lista padrão de origens (usada só se `ALLOWED_ORIGINS` faltar no ambiente) tem só os 2
  domínios oficiais; `localhost` só entra pela variável.
=====================================================================================
CHANGELOG v5.45.0 (2026-12-10, auditoria de segurança de 10/12: FLAG-01 e ERR-LEAK-01):
- FLAG-01: `REQUIRE_AUTH` e `ENFORCE_DEVICE_OWNERSHIP` só desligam com o valor explícito "false"
  (`_env_flag_default_true`, a mesma regra do `LEGACY_CLAIM_ON_COMMAND`). Antes, qualquer valor diferente
  de "true" ("1", "yes", "true " com espaço, erro de digitação) DESLIGAVA a conferência de posse (IDOR).
  Desligada de propósito, sai um WARN `security_flag_disabled` uma vez por container.
- ERR-LEAK-01: numa falha inesperada depois da publicação, o documento `commands/{id}` (lido pelo site,
  inclusive pelo convidado) recebe só o código do erro (`_safe_error_code`: classe + código da AWS, ex.
  `EndpointConnectionError`), nunca o texto da exceção, que pode trazer o endereço do IoT Core. O texto
  completo continua só no log `send_command_internal_error`.
- Com a configuração no ar (flags "true" ou ausentes) o comportamento é idêntico ao da v5.44.0, que
  nunca foi implantada: o próximo deploy leva CORS-01 + FLAG-01 + ERR-LEAK-01 juntos.

CHANGELOG v5.44.0 (2026-12-10, backlog CORS-01):
- `ALLOWED_ORIGINS` com "*" (configuração errada) não libera mais qualquer site: o curinga é ignorado e,
  se só sobrar ele, a função volta para a lista oficial `DEFAULT_ALLOWED_ORIGINS`. Um WARN
  `cors_wildcard_ignored` sai uma vez por container, sem mostrar o valor configurado.
- `sendcommand/respostas.py`: `_resolve_cors_origin` nunca devolve "*". Com a configuração atual (lista
  restrita) o comportamento é idêntico ao da v5.43.0.

CHANGELOG v5.43.0 (2026-12-09, modelo de ameaças P-04 / LGPD O5):
- O IP de quem tenta resgatar um passe vira HMAC-SHA256 com uma chave secreta, truncado em 24 hex como
  antes, na chave do limite de tentativas (DynamoDB, ~2 min) e nos logs (30 dias). Antes era um SHA-256
  simples, reversível testando os 2^32 endereços IPv4.
- A chave fica no SSM (`/agrosmart/v5/ip-hmac-key`, SecureString, nível Standard, KMS aws/ssm: sem custo),
  criada pelo pacote infra 2 com 32 bytes aleatórios que nunca são impressos. Só o papel desta função
  pode lê-la. Ela é lida uma vez por container (`IP_HMAC_KEY_PARAM` troca o nome; vazio desliga).
- Sem a chave (parâmetro ausente, sem permissão, SSM fora, chave curta ou inválida), o limite continua
  igual com o SHA-256 da v5.42.0 e um WARN `ip_hmac_key_unavailable` sai uma vez; nova tentativa a cada
  5 min. Nenhuma ordem de implantação quebra o resgate.
- O aquecimento passa a carregar a chave e a dizer qual pseudônimo está em uso (`"ip_hash": "hmac"` ou
  `"sha256"`), sem nunca mostrar o valor.
- `sendcommand/requisicao.py`: `_hash_ip` vira `_sha256_ip` (plano B) e entra `_hmac_ip(ip, chave)`; o
  `_hash_ip` passa para este arquivo (que lê a chave) e é injetado em `limites._consume_ip_claim_attempt`.
- Efeito colateral aceito: na troca, os contadores de tentativas em andamento (no máximo 2 min) recomeçam.

CHANGELOG v5.42.0 (2026-12-09, backlog CODE-01 passo 2, onda b):
- 30 funções saem deste arquivo para 5 módulos novos de `sendcommand/`: `limites.py` (11), `ota.py` (8),
  `comandos.py` (5), `respostas.py` (4) e `demo_view.py` (2). Corpo idêntico, linha por linha.
- O que cada uma usava daqui (configuração lida do ambiente, clientes da AWS, outras funções, o log)
  passa a chegar como parâmetro só-nome, com o mesmo nome. Aqui fica um invólucro de mesmo nome e mesma
  assinatura, que só repassa os parâmetros e injeta esses globais. Assim este arquivo é a raiz de
  composição (lê o ambiente, cria os clientes, liga as peças) e os módulos não guardam estado, não leem
  o ambiente e não falam com a rede.
- Por que assim: os testes trocam ~30 nomes deste módulo (`mod.ddb_client = falso`) e recarregam o
  arquivo com variáveis de ambiente diferentes. Como o invólucro lê o global na hora da chamada, as
  duas coisas continuam valendo sem mudar nenhum teste de comportamento.
- Prova (`tools/refatoracao/provar_onda_b.py`, por AST): corpo de cada função idêntico à v5.41.0;
  parâmetros injetados = exatamente os nomes que ela usava daqui; invólucros só repassam; resto do
  arquivo idêntico (exceto este cabeçalho e o texto de versão). Testes de guarda reescritos para as
  regras novas do pacote; 48 de unidade + 100 de caracterização sem mudança.
CHANGELOG v5.41.0 (2026-12-09, backlog CODE-01 passo 2, onda a):
- 19 funções puras saem deste arquivo, sem mudar uma linha, para o pacote `sendcommand/` ao lado dele:
  `ambiente.py` (leitura de variáveis de ambiente), `regras.py` (rota de resgate, hash da sessão do
  convidado, autoria de `command_id`, trava de resgate) e `requisicao.py` (método, cabeçalhos, IP de
  origem, hashes para limites, conversões). Este arquivo as reexporta com os mesmos nomes.
- Critério de escolha: nenhuma delas lê global deste módulo nem é trocada pelos testes (os testes
  trocam ~30 atributos daqui; esses ficam para a onda b, junto com os clientes e a configuração).
- Prova de que nada mudou: a árvore sintática (AST) de cada função movida é idêntica à da v5.40.0 e o
  resto do arquivo também (mesma ordem); 48 testes de unidade + 93 de caracterização verdes.
- Deploy: o pacote passa a ser um ZIP com `lambda_function.py` + `sendcommand/`. Mesmo nome, handler,
  rota, papel IAM, camada e variáveis.

CHANGELOG v5.40.0 (2026-12-08, backlog API-01 / API-04 / SC-01):
- API-01: limite de pedidos `POST /command` POR USUÁRIO (antes só a vazão global do API Gateway).
  Janela fixa de 60 s no DynamoDB `AgroSmart_RateLimit_V5` (chave `cmd_user:<sha256(uid)[:16]>:<minuto>`;
  no Usuário Teste o sujeito é UID + sessão do passe, porque a conta Demo é uma só;
  mesma técnica do resgate de passe: `UpdateItem` + `ConditionExpression`, atômico sob concorrência;
  TTL `expires_at`). Titular: `USER_CMD_PER_MIN_OWNER` (30); Usuário Teste: `USER_CMD_PER_MIN_DEMO` (12).
  DESLIGAR nunca é barrado pelo limite normal: só acima de `USER_OFF_FLOOD_FACTOR` (3) × o limite
  (inundação; a válvula já recebeu dezenas de DESLIGAR). Conta só pedidos que passaram na validação.
- API-04: teto de ajustes `action="config"` POR ESTAÇÃO: `DEVICE_CONFIG_PER_MIN` (6) por minuto
  (chave `cfg_dev:<device_id>:<minuto>`). Em 08/12, 14 trocas do display pelo site em 90 s.
- Recusa: HTTP 429 `reason=user_rate_limited|config_rate_limited`, `retry_after_sec` (até o próximo
  minuto) e `Retry-After`, mensagem em português. Nada é gravado no Firestore nem publicado no MQTT.
- Falha do DynamoDB: cai para um limitador em RAM por container (log WARN `cmd_rate_limit_fallback_ram`),
  igual ao resgate de passe. Qualquer limite em 0 desliga a regra (sem novo deploy).
- SC-01: sai o caminho legado que procurava a conta Demo pelo e-mail (`DEMO_PRIMARY_EMAIL`,
  `get_user_by_email`). A conta Demo é resolvida só por `DEMO_AUTH_UID`; sem a variável, o resgate
  responde "Conta de demonstração indisponível." e registra ERROR `demo_auth_uid_env_missing`
  (uma vez por container). O deploy confere a variável antes de aplicar.
- On/off, config, OTA, Demo, contrato MQTT e Firestore: inalterados.
CHANGELOG v5.39.0 (2026-12-07, achado ACK-03/WEB-49 de 06/12):
- Caso real: o 2º pedido de OTA de 06/12 foi publicado às 06:07:05.4Z e a estação caiu 0,6 s
  depois (LWT 06:07:06.0Z, reset manual). A sessão MQTT da placa é limpa: o pedido se perdeu,
  nunca houve `received`, e o painel ficou "pedido enviado" até o prazo de 5 min.
- `action="ota"` agora só é aceita com a estação PRONTA (`_ota_station_not_ready`):
  `online` = true e `connection.state` != offline; e, se o último sinal foi um `birth`,
  pelo menos `OTA_READY_BIRTH_GRACE_SEC` (30 s) depois dele; e tempo ligado estimado
  (`connection.uptime_ms` + idade do sinal) >= `OTA_READY_MIN_UPTIME_SEC` (30 s).
  Recusa = HTTP 409 `reason=ota_station_offline|ota_station_starting` com `Retry-After`;
  nada é gravado e nada é publicado. Os dois valores em 0 desligam a regra (sem novo deploy).
- On/off, config e o resto do fluxo de OTA (anti-downgrade, travas, assinatura) inalterados.
CHANGELOG v5.38.0 (2026-11-24, firmware 5.27.0):
- `action="config"` aceita `display_mode` (on|off|default_on|default_off),
  `display_minutes` (1..120, obrigatório só com `on`) e `btn_irrig_min` (1..15).
  Não se misturam com intervalo/calibração no mesmo comando (400). Só o titular:
  a Demo continua restrita a on/off (`DEMO_ALLOWED_ACTIONS`).
- Prefixo `loc-` reservado: é o número dos eventos dos botões físicos da estação.
- Metadados `config` no Firestore e a checagem de idempotência incluem os campos novos.
CHANGELOG v5.37.0 (2026-11-24, Fase 4.0-E E1):
- Balde anti-rajada de LIGAR por estação (titular e Demo), espelhando o firmware
  5.26.0: até `DEVICE_ON_BURST` (6) LIGAR seguidos e depois 1 a cada
  `DEVICE_ON_REFILL_SEC` (30 s). Estado em `devices/{id}.cmd_guard`
  (`on_credit_ms`, `updated_ms`), lido e gravado DENTRO da transação que já existe
  (zero idas extras ao Firestore). Só consome em LIGAR novo que reserva a válvula;
  OFF, repetição idempotente, retry de publish_failed e recusas não consomem.
- Recusa: HTTP 429 `reason=device_rate_limited`, `retry_after_sec` e `Retry-After`,
  com mensagem clara em português. Nada é gravado e nada é publicado no MQTT.
- `DEVICE_ON_BURST=0` desliga o limite (chave de emergência, sem novo deploy).
- CHANGELOG v5.35.0/v5.36.0 (aquecimento e leitura em lote) no fim do arquivo.
CHANGELOG v5.34.0 (2026-11-23, Fase 2C.2):
- `POST /demo/claim` (rota sem Authorizer) passa a verificar o cabeçalho
  `X-Firebase-AppCheck` ANTES de qualquer acesso ao DynamoDB/Firestore:
  * Validação local com PyJWT (layer): RS256 via JWKS oficial do App Check (cache 6 h),
    `iss` = https://firebaseappcheck.googleapis.com/<numero>, `aud` contendo
    `projects/<numero>`, `typ` JWT, `exp`/`iat`/`sub` obrigatórios e `sub` na
    allowlist `APPCHECK_APP_IDS`.
  * `APPCHECK_MODE`: `off` | `log` (padrão: só registra) | `enforce` (recusa com
    HTTP 401 `reason=app_check_failed`, atraso uniforme e `no-store`).
  * Log `demo_claim_appcheck` com status/motivo; o token NUNCA é registrado.
- CORS: `Access-Control-Allow-Headers` passa a incluir `X-Firebase-AppCheck`.
- Nenhuma mudança em POST /command, no contrato MQTT, no OTA ou nas regras Demo.

CHANGELOG v5.33.0 (2026-11-23, Fase 3C item 5):
- `publish_ota_release` (rota administrativa interna, só via IAM/CloudShell):
  * `device_id` passa a ser OBRIGATÓRIO e validado por `DEVICE_ID_RE`; vazio e "all"
    são recusados (antes publicavam a release em TODOS os documentos `devices`,
    inclusive estações de teste).
  * A estação precisa existir em `devices/{id}` e ter `owner_uid`; antes, um ID
    inexistente criava um documento fantasma via `set(merge=True)`.
  * Recusas devolvem HTTP 400 com `reason` estável (`device_id_required`,
    `device_id_invalid`, `device_not_found`, `device_without_owner`) e log WARN
    `publish_ota_release_rejected`; nada é gravado no Firestore.
  * Nenhuma mudança na rota HTTP POST /command, no Demo ou no contrato MQTT.

CHANGELOG v5.32.0 (2026-11-22):
- Fase 3 / Parte A (Blindagem OTA — Assinatura ECDSA P-256 + Anti-Downgrade):
  * Adiciona `OTA_REQUIRE_SIGNATURE` (padrão True; aceita "false"/"0"/"no" para
    desligar) e `OTA_SIGNING_PUBKEY_PEM_B64` (opcional, defesa em profundidade).
  * Adiciona `_parse_semver_strict(v)` aceitando somente X.Y.Z sem pré-release.
  * Fixa caminho S3 em `firmware/v{versao}/firmware.bin`, rejeitando `s3_key` na
    rota HTTP POST /command (400) e qualquer override divergente no servidor.
  * Valida metadados S3 `signature` (base64 8..72 bytes), `sig-alg`
    ("ecdsa-p256-sha256-v1") e `fw-version`, com verificação ECDSA P-256 opcional
    via import tardio de `cryptography`, propagando `sig` e `sig_alg` no MQTT
    e garantindo limite de 2400 bytes no payload MQTT.
  * Usa `devices/{id}.available_ota` como fonte única na rota HTTP POST /command
    e aplica anti-downgrade transacional dentro de `_tx_body` (outcome "rejected"
    -> HTTP 409 sem travar nem publicar MQTT).
  * Torna releases imutáveis em `_handle_internal_publish_ota_release` (bloqueia
    versão inferior ou mesma versão com sha256 diferente; grava `sig_alg` e
    `signed: true`, nunca grava `signature` em Firestore/demo_view).
  * Sanitiza logs OTA (apenas `sha256[:12]`, `len(sig)` e versões; nunca URL/sig).

CHANGELOG v5.31.0 (2026-11-22):
- Fase 1C (Isolamento da Porta de Entrada Demo e Redução de PII):
  * Suporte à rota dedicada `POST /demo/claim` (sem Authorizer no API Gateway),
    detectada via `event["resource"]` ou `requestContext.resourcePath`: aceita apenas
    `action == "claim_demo_pass"` com `demo_pass_token` no corpo, ignora o cabeçalho
    `Authorization` e o contexto do Authorizer, devolve HTTP 400 ("Requisição inválida.")
    para qualquer outra ação sem tocar no DynamoDB/Firestore/IoT, e responde HTTP 204
    com cabeçalhos CORS em requisições `OPTIONS`.
  * Adiciona flag de transição `LEGACY_CLAIM_ON_COMMAND` (env, padrão `"true"`; só
    `"false"` desliga): quando desligada, o resgate legado em `POST /command` responde
    HTTP 403 genérico sem tocar no Firestore e emite `demo_pass_claim_legacy_route_disabled`.
  * Torna as respostas HTTP de bloqueio (`temporarily_locked` e `locked_now`) idênticas
    às de passe inválido (HTTP 403 com apenas a mensagem genérica e atraso uniforme de
    0,35 s), removendo `reason` e `locked_until_epoch` da resposta anônima enquanto
    mantém ambos nos logs e espelhados em `demo_summary.locked_until_epoch`.
  * Resolve a conta Demo prioritariamente por `DEMO_AUTH_UID` (`^[A-Za-z0-9]{1,128}$`)
    via `fb_auth.get_user(uid)` (sem chamar `get_user_by_email`), com fallback para
    `DEMO_PRIMARY_EMAIL` + aviso único por container `demo_auth_uid_env_missing` e
    erros sem e-mail ("Conta de demonstração indisponível.").
  * Remove a gravação do campo `email` em novos documentos `users/{demo_uid}` em
    `_sync_demo_user_profile_after_claim`.
  * Torna a precisão das coordenadas em `demo_view/current` configurável por
    `DEMO_COORD_DECIMALS` (padrão 1 ≈ 11 km; faixa 0..3; fora da faixa volta a 1).
  * Documenta que `DEMO_ON_COOLDOWN_SEC` tem padrão 60 s no código (fail-safe) e
    vale 15 s em produção via variável de ambiente.

CHANGELOG v5.30.0 (2026-11-22):
- Fase 1B: `reason`/`retry_after_sec` em limites Demo, `demo_summary.locked_until_epoch`,
  teto de `DEMO_MAX_PASS_MINUTES` em 1440 e `_safe_demo_sid_prefix` em `"h:" + sha256[:8]`.

CHANGELOG v5.29.0 (2026-11-22):
- A1 (Namespace/autoria `command_id`), A2 (Limites Demo: 300s/ON, cooldown padrão 60s
  no código / `DEMO_ON_COOLDOWN_SEC=15` em produção via env, 1800s/sessão; OFF sempre
  permitido; `publish_failed` não devolve cota), M1 (Resgate atômico), M2 e B1.
=====================================================================================
"""

from __future__ import annotations

import base64
import contextvars
import datetime
import hashlib
import hmac
import json
import math  # noqa: F401 (sem uso desde a v5.42.0; fica para a prova "resto idêntico" da onda b e sai na onda c)
import os
import random
import re
import secrets
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import boto3

# --- INICIO HELPER SSM PARAMETER STORE GRATUITO (FINOPS ZERO-COST) ---
_agro_ssm_client = None


def _agro_fetch_secret_or_ssm(secret_id: str, region_name: str = "us-east-2", boto_cfg=None) -> dict:
    global _agro_ssm_client
    clean_id = (secret_id or "").strip()
    if clean_id.startswith("/"):
        if _agro_ssm_client is None:
            _agro_ssm_client = boto3.client("ssm", region_name=region_name, config=boto_cfg)
        param = _agro_ssm_client.get_parameter(Name=clean_id, WithDecryption=True)
        return {"SecretString": param["Parameter"]["Value"]}
    sm_cli = boto3.client("secretsmanager", region_name=region_name, config=boto_cfg)
    return sm_cli.get_secret_value(SecretId=clean_id)
# --- FIM HELPER SSM PARAMETER STORE ---


from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

# CODE-01 onda (a) (v5.41.0): partes puras em módulos do pacote `sendcommand/` (mesma Lambda, mesmo handler).
# Na AWS o pacote fica ao lado do lambda_function.py; nos testes o arquivo é carregado pelo caminho, então a
# pasta dele entra no sys.path. Os nomes são reexportados aqui: chamadas e testes continuam iguais.
import sys as _sys
_AQUI = os.path.dirname(os.path.abspath(__file__))
if _AQUI not in _sys.path:
    _sys.path.insert(0, _AQUI)
from sendcommand.ambiente import _env_bool_default_true, _env_flag_default_true, _env_int  # noqa: E402,F401
from sendcommand.regras import (  # noqa: E402,F401
    _build_requested_by,
    _derive_demo_command_id,
    _evaluate_claim_lock,
    _hash_demo_sid,
    _is_demo_claim_route,
    _is_same_command_author,
    _safe_demo_sid_prefix,
    _safe_nonneg_int,
)
from sendcommand.requisicao import (  # noqa: E402,F401
    _command_id_from_idempotency_key,
    _extract_source_ip,
    _get_headers,
    _get_http_method,
    _hash_rate_subject,
    _hmac_ip,
    _is_dependency_error,
    _is_firestore_reserved_id,
    _publish_error_is_transient,
    _publish_rejected_aws_codes,
    _publish_was_rejected,
    _rate_limited_message,
    _safe_error_code,
    _sha256_ip,
    parse_int,
)
# CODE-01 onda (b), v5.42.0: módulos que recebem a configuração por parâmetro (ver sendcommand/README.md)
from sendcommand import comandos as _comandos, demo_view as _demo_view, limites as _limites  # noqa: E402
from sendcommand import ota as _ota, respostas as _respostas  # noqa: E402
from sendcommand.ota import _epoch_of, _station_is_offline  # noqa: E402,F401


# =====================================================================================
# CONTEXTVARS E LOG ESTRUTURADO JSON COM CRONÔMETRO DE EXECUÇÃO (ELAPSED_MS)
# =====================================================================================
_current_request_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "request_id", default=None
)
_request_start_ns: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "request_start_ns", default=None
)
_current_user_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "user_id", default=None
)
_current_device_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "device_id", default=None
)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
_LOG_RANK = {"DEBUG": 10, "INFO": 20, "WARN": 30, "WARNING": 30, "ERROR": 40}


def _uid8(uid: Any) -> str:
    """Os 8 primeiros caracteres do UID, para o titular reconhecer "sou eu" sem o UID inteiro no log."""
    return str(uid).strip()[:8]


def _uid_hash(uid: Any) -> str:
    """Pseudônimo estável do UID (SHA-256, 12 hex) para correlacionar linhas e Lambdas sem o UID."""
    return hashlib.sha256(str(uid).strip().encode("utf-8")).hexdigest()[:12]


def _scrub_uid_from_text_fields(fields: dict[str, Any], uid: Optional[str]) -> None:
    """Texto de erro (ex.: caminho `users/{uid}` do Firestore) nunca leva o UID inteiro para o log."""
    alvo = str(uid).strip() if uid else ""
    if len(alvo) < 9:
        return
    troca = f"<{_uid8(alvo)}…>"
    for k, v in list(fields.items()):
        if isinstance(v, str) and alvo in v:
            fields[k] = v.replace(alvo, troca)


def _log(level: str, event_name: str, **fields: Any) -> None:
    """
    Emite log estruturado em JSON para o CloudWatch com injeção automática de `request_id`,
    `user_id`, `device_id` e `elapsed_ms`.
    """
    lvl_upper = level.upper()
    if _LOG_RANK.get(lvl_upper, 20) < _LOG_RANK.get(LOG_LEVEL, 20):
        return

    rid = _current_request_id.get()
    if rid and "request_id" not in fields:
        fields["request_id"] = rid

    # v5.46.0 (LOG-MIN-01): nunca o UID inteiro; `uid8` + `uid_hash` para correlacionar.
    uid = _current_user_id.get()
    if "user_id" in fields:
        uid = fields.pop("user_id") or uid
    if uid:
        fields.setdefault("uid8", _uid8(uid))
        fields.setdefault("uid_hash", _uid_hash(uid))
    if fields.get("demo_uid"):
        demo_uid_val = fields.pop("demo_uid")
        fields["demo_uid8"] = _uid8(demo_uid_val)
    _scrub_uid_from_text_fields(fields, uid)

    did = _current_device_id.get()
    if did and "device_id" not in fields:
        fields["device_id"] = did

    start_ns = _request_start_ns.get()
    elapsed_ms: Optional[float] = None
    if start_ns is not None:
        elapsed_ms = round((time.perf_counter_ns() - start_ns) / 1_000_000.0, 2)

    payload = {
        "level": lvl_upper,
        "component": "SendCommand",
        "fw_backend": "v5.48.0",
        "event_name": event_name,
        "elapsed_ms": elapsed_ms,
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        **{k: v for k, v in fields.items() if v is not None},
    }
    print(json.dumps(payload, ensure_ascii=False, default=str))


# =====================================================================================
# IMPORTAÇÃO SEGURA DA LAYER FIREBASE / GOOGLE CLOUD FIRESTORE / FIREBASE AUTH
# =====================================================================================
try:
    import firebase_admin
    from firebase_admin import auth as fb_auth
    from firebase_admin import credentials, firestore
    from google.cloud import firestore as gcf_firestore

    FIREBASE_AVAILABLE = True
except ImportError:
    firebase_admin = None
    fb_auth = None
    credentials = None
    firestore = None
    gcf_firestore = None
    FIREBASE_AVAILABLE = False
    _log(
        "WARN",
        "firebase_layer_missing",
        message="Layer Firebase ausente. Firestore tracking desativado.",
    )


# =====================================================================================
# CONFIGURAÇÕES E CONSTANTES DE SEGURANÇA
# =====================================================================================
AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
IOT_TOPIC_PREFIX = os.getenv("IOT_TOPIC_PREFIX", "agrosmart/v5").strip().strip("/")
IOT_DATA_ENDPOINT_URL = (
    os.getenv("IOT_DATA_ENDPOINT_URL", "").strip()
    or os.getenv("IOT_DATA_ENDPOINT", "").strip()
    or None
)
RATE_LIMIT_TABLE = os.getenv("RATE_LIMIT_TABLE", "AgroSmart_RateLimit_V5").strip()

MAX_DURATION_SECONDS = _env_int("MAX_DURATION_SECONDS", 900, min_val=1, max_val=900)
COMMAND_TTL_SECONDS = _env_int("COMMAND_TTL_SECONDS", 120, min_val=10)
# v5.47.0 (CMD-TTL-ON-01): validade própria do LIGAR (o DESLIGAR, config e OTA seguem COMMAND_TTL_SECONDS).
COMMAND_TTL_ON_SECONDS = _env_int("COMMAND_TTL_ON_SECONDS", 45, min_val=20, max_val=120)
PENDING_RETRY_AFTER_SEC = _env_int("PENDING_RETRY_AFTER_SEC", 30, min_val=1)
# v5.48.0 (ERR-CLASS-01): espera sugerida quando o Firestore não respondeu (503 + Retry-After).
DEPENDENCY_RETRY_AFTER_SEC = 5
STALE_LOCK_GRACE_SEC = _env_int("STALE_LOCK_GRACE_SEC", 15, min_val=0)
OTA_LOCK_TTL_SECONDS = _env_int("OTA_LOCK_TTL_SECONDS", 300, min_val=30)
# v5.47.0 (OTA-LOCK-TTL-01): download confirmado (status=started) trava até started_epoch + este prazo
# (15 min, igual a OTA_PHASE_TIMEOUT_MS do site e à validade do link pré-assinado).
OTA_DOWNLOAD_LOCK_SECONDS = _env_int("OTA_DOWNLOAD_LOCK_SECONDS", 900, min_val=300, max_val=1800)
# v5.47.0 (CMD-ON-OFFLINE-01): LIGAR com a estação offline é recusado no servidor (não só na tela).
ON_REQUIRES_ONLINE = _env_flag_default_true("ON_REQUIRES_ONLINE")
# v5.39.0: OTA só para estação pronta (pedido publicado durante um reinício se perde: MQTT limpo)
OTA_READY_BIRTH_GRACE_SEC = _env_int("OTA_READY_BIRTH_GRACE_SEC", 30, min_val=0, max_val=600)
OTA_READY_MIN_UPTIME_SEC = _env_int("OTA_READY_MIN_UPTIME_SEC", 30, min_val=0, max_val=600)
CONFLICT_RETRY_AFTER_SEC = _env_int("CONFLICT_RETRY_AFTER_SEC", 30, min_val=1)

# Limites físicos e de cota da sessão Demo (A2 + Fase 1B)
# Cooldown: padrão do código = 60 s (fail-safe); em produção vale DEMO_ON_COOLDOWN_SEC=15 via env.
DEMO_MAX_ON_DURATION_SEC = _env_int(
    "DEMO_MAX_ON_DURATION_SEC", 300, min_val=1, max_val=MAX_DURATION_SECONDS
)
DEMO_ON_COOLDOWN_SEC = _env_int("DEMO_ON_COOLDOWN_SEC", 60, min_val=0)

# v5.37.0 (Fase 4.0-E E1): balde anti-rajada de LIGAR por estação (espelha o firmware 5.26.0).
# DEVICE_ON_BURST=0 desliga o limite. Recarga mínima de 5 s para nunca virar divisão por zero.
DEVICE_ON_BURST = _env_int("DEVICE_ON_BURST", 6, min_val=0, max_val=60)
DEVICE_ON_REFILL_SEC = _env_int("DEVICE_ON_REFILL_SEC", 30, min_val=5, max_val=3600)
DEVICE_GUARD_MAX_SKEW_MS = 60_000

# v5.40.0 (API-01 / API-04): limites em janela fixa de 60 s no DynamoDB. 0 desliga a regra.
USER_CMD_PER_MIN_OWNER = _env_int("USER_CMD_PER_MIN_OWNER", 30, min_val=0, max_val=600)
USER_CMD_PER_MIN_DEMO = _env_int("USER_CMD_PER_MIN_DEMO", 12, min_val=0, max_val=600)
USER_OFF_FLOOD_FACTOR = _env_int("USER_OFF_FLOOD_FACTOR", 3, min_val=1, max_val=20)
DEVICE_CONFIG_PER_MIN = _env_int("DEVICE_CONFIG_PER_MIN", 6, min_val=0, max_val=120)
CMD_RATE_WINDOW_SEC = 60
MAX_TRACKED_RATE_KEYS = 2000
DEMO_MAX_ON_SECONDS_PER_SESSION = _env_int("DEMO_MAX_ON_SECONDS_PER_SESSION", 1800, min_val=1)
MIN_DEMO_PASS_MINUTES = 5
DEMO_MAX_PASS_MINUTES = _env_int(
    "DEMO_MAX_PASS_MINUTES", 240, min_val=MIN_DEMO_PASS_MINUTES, max_val=1440
)

# Precisão das coordenadas GPS na projeção Demo (padrão 1 ≈ 11 km; faixa 0..3; fora volta a 1)
DEMO_COORD_DECIMALS = _env_int(
    "DEMO_COORD_DECIMALS", 1, min_val=0, max_val=3, clamp_max=False
)

# Flag de transição do resgate legado em POST /command (Fase 1C)
LEGACY_CLAIM_ON_COMMAND = _env_flag_default_true("LEGACY_CLAIM_ON_COMMAND")

# Rate limit por IP e lockout temporário por passe (M1)
MAX_IP_CLAIM_ATTEMPTS_PER_MIN = _env_int("MAX_IP_CLAIM_ATTEMPTS_PER_MIN", 6, min_val=1)
DEMO_FAIL_WINDOW_SEC = _env_int("DEMO_FAIL_WINDOW_SEC", 900, min_val=1)
MAX_DEMO_FAILED_ATTEMPTS = _env_int("MAX_DEMO_FAILED_ATTEMPTS", 30, min_val=1)
DEMO_LOCK_SEC = _env_int("DEMO_LOCK_SEC", 600, min_val=1)
CLAIM_REJECTION_DELAY_SEC = 0.35
# v5.46.0 (DEMO-LOCK-01): o bloqueio anti-força-bruta NÃO recusa mais o código certo. Só "true" volta ao
# comportamento antigo (o bloqueio recusa até o código certo), sem deploy.
DEMO_LOCK_BLOCKS_VALID_CODE = os.getenv("DEMO_LOCK_BLOCKS_VALID_CODE", "false").strip().lower() == "true"

MAX_IDEMPOTENCY_KEY_LEN = 256
MAX_BODY_BYTES = 16384
MAX_ESP32_OTA_URL_LEN = 1598
MAX_TRACKED_IPS = 1000

MIN_TELEMETRY_INTERVAL_MS = 10000
MAX_TELEMETRY_INTERVAL_MS = 3600000
SOIL_ADC_MIN_VALID = 100
SOIL_ADC_MAX_VALID = 4080
SOIL_CALIB_MIN_DELTA = 100

OTA_S3_BUCKET = os.getenv("OTA_S3_BUCKET", "").strip()
# v5.46.1 (FW-OTA-BUDGET-02): 900 s cobrem o prazo de 720 s da fw 5.33.3 + reinício limpo + folga de 20 s.
OTA_PRESIGNED_URL_TTL_SEC_MIN = 900
OTA_PRESIGNED_URL_TTL_SEC_MAX = 1800
OTA_PRESIGNED_URL_TTL_SEC = _env_int(
    "OTA_PRESIGNED_URL_TTL_SEC", OTA_PRESIGNED_URL_TTL_SEC_MIN,
    min_val=OTA_PRESIGNED_URL_TTL_SEC_MIN, max_val=OTA_PRESIGNED_URL_TTL_SEC_MAX,
)
OTA_REQUIRE_SIGNATURE = _env_bool_default_true("OTA_REQUIRE_SIGNATURE")
OTA_SIGNING_PUBKEY_PEM_B64 = os.getenv("OTA_SIGNING_PUBKEY_PEM_B64", "").strip()
OTA_SIG_ALG_V1 = "ecdsa-p256-sha256-v1"
OTA_SIG_CONTEXT_V1 = "agrosmart-ota-v1"
OTA_SIG_DEVICE_CLASS_V1 = "agrosmart-v5-station"
MAX_ESP32_OTA_MQTT_BYTES = 2400
_OTA_INVALID_SIG_MSG = "Release sem assinatura válida. Publique com o comando de release."

ALLOWED_ACTIONS = {"on", "off", "config", "ota"}
DEMO_ALLOWED_ACTIONS = {"on", "off"}
RESERVED_CLIENT_CMD_PREFIXES = ("sched-", "demo-", "man-", "ota-boot", "overflow-", "loc-")
# v5.38.0: display e botão da estação (firmware 5.27.0)
LOCAL_DISPLAY_MODES = ("on", "off", "default_on", "default_off")
DISPLAY_MINUTES_MIN, DISPLAY_MINUTES_MAX = 1, 120
BTN_IRRIG_MIN_MINUTES, BTN_IRRIG_MAX_MINUTES = 1, 15
CONFIG_METADATA_KEYS = (
    "telemetry_interval_ms", "soil_raw_dry", "soil_raw_wet",
    "display_mode", "display_minutes", "btn_irrig_min",
)
DEMO_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"

DEMO_AUTH_UID_RE = re.compile(r"^[A-Za-z0-9]{1,128}$")
_DEMO_AUTH_UID_RAW = os.getenv("DEMO_AUTH_UID", "").strip()
DEMO_AUTH_UID = _DEMO_AUTH_UID_RAW if DEMO_AUTH_UID_RE.match(_DEMO_AUTH_UID_RAW) else ""
# v5.40.0 (SC-01): sem DEMO_PRIMARY_EMAIL; a conta Demo é resolvida só pelo UID.

_GENERIC_CLAIM_DENIED_MSG = "Código de convite inválido, expirado ou já utilizado."
_GENERIC_DEMO_UNAVAILABLE_MSG = "Conta de demonstração indisponível."
_NO_STORE_HEADERS = {"Cache-Control": "no-store", "Pragma": "no-cache"}

# v5.45.0 (FLAG-01): fail-closed. Só o valor explícito "false" desliga; qualquer outro valor (inclusive
# "1", "yes" ou erro de digitação) mantém a conferência ligada. Antes, tudo que não fosse "true" desligava.
REQUIRE_AUTH = _env_flag_default_true("REQUIRE_AUTH")
ENFORCE_DEVICE_OWNERSHIP = _env_flag_default_true("ENFORCE_DEVICE_OWNERSHIP")
for _flag_nome, _flag_valor in (("REQUIRE_AUTH", REQUIRE_AUTH), ("ENFORCE_DEVICE_OWNERSHIP", ENFORCE_DEVICE_OWNERSHIP)):
    if not _flag_valor:
        _log("WARN", "security_flag_disabled", flag=_flag_nome)

# v5.46.0 (CORS-02): só os domínios oficiais; desenvolvimento local liga `localhost` pela variável.
DEFAULT_ALLOWED_ORIGINS = (
    "https://agrosmart-v5.web.app,"
    "https://agrosmart-v5.firebaseapp.com"
)
ALLOWED_ORIGINS_RAW = os.getenv("ALLOWED_ORIGINS", DEFAULT_ALLOWED_ORIGINS).strip()
# v5.44.0 (CORS-01): curinga "*" nunca vale (fail-closed). Se aparecer na configuração, é ignorado;
# se só sobrar ele, volta para a lista oficial acima. O aviso no log não mostra o valor configurado.
if "*" in [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",")]:
    _sem_curinga = [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",") if o.strip() and o.strip() != "*"]
    ALLOWED_ORIGINS_RAW = ",".join(_sem_curinga) if _sem_curinga else DEFAULT_ALLOWED_ORIGINS
    _log("WARN", "cors_wildcard_ignored", fallback_default=not _sem_curinga)

# Firebase App Check (Fase 2C.2) — usado na rota sem Authorizer `POST /demo/claim`
_APPCHECK_MODE_RAW = os.getenv("APPCHECK_MODE", "log").strip().lower()
APPCHECK_MODE = _APPCHECK_MODE_RAW if _APPCHECK_MODE_RAW in ("off", "log", "enforce") else "log"
APPCHECK_PROJECT_NUMBER = os.getenv("APPCHECK_PROJECT_NUMBER", "").strip()
APPCHECK_APP_IDS = frozenset(
    a.strip() for a in os.getenv("APPCHECK_APP_IDS", "").split(",") if a.strip()
)
_APPCHECK_JWKS_URL = "https://firebaseappcheck.googleapis.com/v1/jwks"
_APPCHECK_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
_appcheck_jwks_client: Any = None

DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9:_-]{1,80}$")
COMMAND_ID_RE = re.compile(r"^[A-Za-z0-9:_-]{1,47}$")
OTA_VERSION_RE = re.compile(r"^([0-9]+)\.([0-9]+)\.([0-9]+)$")
SHA256_HEX_RE = re.compile(r"^[a-fA-F0-9]{64}$")
DEMO_INVITE_PASS_RE = re.compile(r"^AGRO-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}$")

_LEGACY_SETTINGS_DEMO_KEYS = (
    "settings.demo_token",
    "settings.demo_token_hash",
    "settings.demo_token_hint",
    "settings.demo_session_id",
    "settings.demo_pass_claimed",
    "settings.demo_expires_epoch",
    "settings.demo_failed_attempts",
    "settings.demo_last_failed_epoch",
    "settings.demo_claimed_at",
)

# =====================================================================================
# CLIENTES AWS COM TIMEOUT E RETRY PADRÃO E SINGLETON FIRESTORE
# =====================================================================================
_DEFAULT_BOTO_CONFIG = BotoConfig(
    connect_timeout=5,
    read_timeout=5,
    retries={"max_attempts": 3, "mode": "standard"},
)

_S3_BOTO_CONFIG = BotoConfig(
    signature_version="s3v4",
    connect_timeout=5,
    read_timeout=5,
    retries={"max_attempts": 3, "mode": "standard"},
)

if IOT_DATA_ENDPOINT_URL:
    _normalized_iot_ep = (
        IOT_DATA_ENDPOINT_URL
        if IOT_DATA_ENDPOINT_URL.startswith("https://")
        else f"https://{IOT_DATA_ENDPOINT_URL}"
    )
    iot_data = boto3.client(
        "iot-data",
        region_name=AWS_REGION,
        endpoint_url=_normalized_iot_ep,
        config=_DEFAULT_BOTO_CONFIG,
    )
else:
    iot_data = boto3.client(
        "iot-data",
        region_name=AWS_REGION,
        config=_DEFAULT_BOTO_CONFIG,
    )

s3_client = boto3.client(
    "s3",
    region_name=AWS_REGION,
    config=_S3_BOTO_CONFIG,
)

ddb_client = boto3.client(
    "dynamodb",
    region_name=AWS_REGION,
    config=BotoConfig(
        connect_timeout=2,
        read_timeout=2,
        retries={"max_attempts": 2, "mode": "standard"},
    ),
)

_firestore_client: Optional[Any] = None
_cached_demo_account_uid: Optional[str] = None
_demo_auth_uid_env_warned: bool = False
# v5.46.0 (DEMO-ACCT-01): recriação da conta Demo apagada (no máximo 1 a cada 10 min por container) e
# aviso único sobre e-mail/telefone/provedores vinculados.
DEMO_ACCOUNT_RECREATE_MIN_INTERVAL_SEC = 600
_demo_account_state: dict[str, Any] = {"ultima_recriacao": None, "aviso_metodos": False}

# Fallback local em RAM (janela deslizante de 60 s do rate limit de IP) usado só se o DynamoDB falhar
_ip_claim_attempt_tracker: Dict[str, List[float]] = {}
# v5.40.0: contador em RAM (por container) usado só se o DynamoDB falhar. Chave -> (janela, contagem)
_ram_rate_windows: Dict[str, Tuple[int, int]] = {}


# =====================================================================================
# FUNÇÕES PURAS DE SEGURANÇA E REGRAS DE NEGÓCIO (A1, A2, M1, FASE 1C)
# =====================================================================================


def _has_reserved_client_cmd_prefix(command_id: str) -> bool:
    """Invólucro: o código está em `sendcommand/comandos.py`; aqui entram a configuração e as dependências."""
    return _comandos._has_reserved_client_cmd_prefix(
        command_id,
        RESERVED_CLIENT_CMD_PREFIXES=RESERVED_CLIENT_CMD_PREFIXES,
    )


def _evaluate_demo_on_limits(
    auth_data: dict[str, Any],
    duration: int,
    now_epoch: int,
) -> Tuple[bool, Optional[str], Optional[int]]:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._evaluate_demo_on_limits(
        auth_data, duration, now_epoch,
        DEMO_MAX_ON_DURATION_SEC=DEMO_MAX_ON_DURATION_SEC,
        DEMO_MAX_ON_SECONDS_PER_SESSION=DEMO_MAX_ON_SECONDS_PER_SESSION,
        DEMO_ON_COOLDOWN_SEC=DEMO_ON_COOLDOWN_SEC,
    )


def _evaluate_device_on_bucket(
    guard: Any,
    now_ms: int,
    burst: Optional[int] = None,
    refill_sec: Optional[int] = None,
) -> Tuple[bool, int, Optional[dict[str, Any]]]:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._evaluate_device_on_bucket(
        guard, now_ms, burst, refill_sec,
        DEVICE_GUARD_MAX_SKEW_MS=DEVICE_GUARD_MAX_SKEW_MS, DEVICE_ON_BURST=DEVICE_ON_BURST,
        DEVICE_ON_REFILL_SEC=DEVICE_ON_REFILL_SEC,
    )


def _next_claim_failure_state(auth_data: dict[str, Any], now: int) -> dict[str, Any]:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._next_claim_failure_state(
        auth_data, now,
        DEMO_FAIL_WINDOW_SEC=DEMO_FAIL_WINDOW_SEC, DEMO_LOCK_SEC=DEMO_LOCK_SEC,
        MAX_DEMO_FAILED_ATTEMPTS=MAX_DEMO_FAILED_ATTEMPTS,
    )


# =====================================================================================
# HELPERS: HTTP / CORS / RATE LIMIT ATÔMICO DISTRIBUÍDO (DYNAMODB + TTL) / PARSING
# =====================================================================================
def _resolve_cors_origin(event: Optional[dict[str, Any]] = None) -> Optional[str]:
    """Invólucro: o código está em `sendcommand/respostas.py`; aqui entram a configuração e as dependências."""
    return _respostas._resolve_cors_origin(
        event,
        ALLOWED_ORIGINS_RAW=ALLOWED_ORIGINS_RAW,
    )


def _build_cors_headers(
    event: Optional[dict[str, Any]] = None,
    extra_headers: Optional[dict[str, str]] = None,
) -> dict[str, str]:
    """Invólucro: o código está em `sendcommand/respostas.py`; aqui entram a configuração e as dependências."""
    return _respostas._build_cors_headers(
        event, extra_headers,
        _resolve_cors_origin=_resolve_cors_origin,
    )


def build_response(
    status_code: int,
    body: dict[str, Any],
    event: Optional[dict[str, Any]] = None,
    extra_headers: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    """Invólucro: o código está em `sendcommand/respostas.py`; aqui entram a configuração e as dependências."""
    return _respostas.build_response(
        status_code, body, event, extra_headers,
        _build_cors_headers=_build_cors_headers, _log=_log,
    )


def _purge_expired_ip_trackers(now_m: float) -> None:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._purge_expired_ip_trackers(
        now_m,
        _ip_claim_attempt_tracker=_ip_claim_attempt_tracker,
    )


# =====================================================================================
# P-04 (v5.43.0): PSEUDÔNIMO DO IP COM HMAC-SHA256 E CHAVE SECRETA (SSM SecureString)
# =====================================================================================
# O IP entra nas chaves dos limites de tentativa (DynamoDB, ~2 min) e nos logs (30 dias). Um SHA-256
# simples dele é reversível: basta testar os 2^32 endereços IPv4. Com HMAC e uma chave que só esta
# função lê, o pseudônimo não pode ser refeito por quem não tem a chave. A chave fica no SSM (nível
# Standard, KMS aws/ssm: sem custo) e é lida uma vez por container. Sem ela (parâmetro ausente, sem
# permissão, SSM fora), o limite continua funcionando com o SHA-256 de antes e um WARN avisa uma vez.
IP_HMAC_KEY_PARAM = os.getenv("IP_HMAC_KEY_PARAM", "/agrosmart/v5/ip-hmac-key").strip()
IP_HMAC_RETRY_SEC = 300
IP_HMAC_MIN_KEY_BYTES = 32
_ip_hmac_state: dict[str, Any] = {"chave": None, "proxima_tentativa": 0.0, "avisado": False}


def _ip_hmac_key() -> Optional[bytes]:
    """Chave do HMAC do IP, lida do SSM uma vez por container. Falhou: nova tentativa em 5 min, sem travar o pedido."""
    if _ip_hmac_state["chave"] is not None:
        return _ip_hmac_state["chave"]
    agora = time.monotonic()
    if not IP_HMAC_KEY_PARAM or agora < _ip_hmac_state["proxima_tentativa"]:
        return None
    _ip_hmac_state["proxima_tentativa"] = agora + IP_HMAC_RETRY_SEC
    try:
        bruto = _agro_fetch_secret_or_ssm(IP_HMAC_KEY_PARAM, AWS_REGION, _DEFAULT_BOTO_CONFIG)["SecretString"]
        chave = base64.b64decode(str(bruto).strip(), validate=True)
        motivo = None if len(chave) >= IP_HMAC_MIN_KEY_BYTES else "key_too_short"
    except Exception as exc:  # noqa: BLE001 — sem a chave, o limite segue com o SHA-256 de antes
        chave, motivo = None, type(exc).__name__
    if motivo is None:
        _ip_hmac_state["chave"] = chave
        _log("INFO", "ip_hmac_key_loaded", key_bytes=len(chave))
        return chave
    if not _ip_hmac_state["avisado"]:
        _ip_hmac_state["avisado"] = True
        _log("WARN", "ip_hmac_key_unavailable", reason=motivo, fallback="sha256")
    return None


def _hash_ip(source_ip: str) -> str:
    """Pseudônimo do IP para limites e logs: HMAC-SHA256 com a chave secreta; sem a chave, o SHA-256 da v5.42.0."""
    chave = _ip_hmac_key()
    return _hmac_ip(source_ip, chave) if chave is not None else _sha256_ip(source_ip)


def _consume_ram_ip_claim_attempt(ip_hash: str) -> bool:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._consume_ram_ip_claim_attempt(
        ip_hash,
        MAX_IP_CLAIM_ATTEMPTS_PER_MIN=MAX_IP_CLAIM_ATTEMPTS_PER_MIN,
        MAX_TRACKED_IPS=MAX_TRACKED_IPS, _ip_claim_attempt_tracker=_ip_claim_attempt_tracker,
        _purge_expired_ip_trackers=_purge_expired_ip_trackers,
    )


def _consume_ip_claim_attempt(source_ip: str) -> bool:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._consume_ip_claim_attempt(
        source_ip,
        ClientError=ClientError, MAX_IP_CLAIM_ATTEMPTS_PER_MIN=MAX_IP_CLAIM_ATTEMPTS_PER_MIN,
        RATE_LIMIT_TABLE=RATE_LIMIT_TABLE,
        _consume_ram_ip_claim_attempt=_consume_ram_ip_claim_attempt, _hash_ip=_hash_ip, _log=_log,
        ddb_client=ddb_client,
    )


def _rate_window(now_epoch: int) -> Tuple[int, int]:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._rate_window(
        now_epoch,
        CMD_RATE_WINDOW_SEC=CMD_RATE_WINDOW_SEC,
    )


def _consume_ram_rate_window(rl_key: str, window: int, max_count: int) -> bool:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._consume_ram_rate_window(
        rl_key, window, max_count,
        MAX_TRACKED_RATE_KEYS=MAX_TRACKED_RATE_KEYS, _ram_rate_windows=_ram_rate_windows,
    )


def _consume_rate_window(prefix: str, subject: str, max_count: int, now_epoch: int) -> Tuple[bool, int]:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._consume_rate_window(
        prefix, subject, max_count, now_epoch,
        CMD_RATE_WINDOW_SEC=CMD_RATE_WINDOW_SEC, ClientError=ClientError,
        RATE_LIMIT_TABLE=RATE_LIMIT_TABLE, _consume_ram_rate_window=_consume_ram_rate_window,
        _log=_log, _rate_window=_rate_window, ddb_client=ddb_client,
    )


def _user_command_limit(action: str, is_demo: bool) -> int:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._user_command_limit(
        action, is_demo,
        USER_CMD_PER_MIN_DEMO=USER_CMD_PER_MIN_DEMO, USER_CMD_PER_MIN_OWNER=USER_CMD_PER_MIN_OWNER,
        USER_OFF_FLOOD_FACTOR=USER_OFF_FLOOD_FACTOR,
    )


def _check_command_rate_limits(
    user_id: str,
    device_id: str,
    action: str,
    is_demo: bool,
    now_epoch: Optional[int] = None,
) -> Optional[Tuple[str, int]]:
    """Invólucro: o código está em `sendcommand/limites.py`; aqui entram a configuração e as dependências."""
    return _limites._check_command_rate_limits(
        user_id, device_id, action, is_demo, now_epoch,
        DEVICE_CONFIG_PER_MIN=DEVICE_CONFIG_PER_MIN, _consume_rate_window=_consume_rate_window,
        _user_command_limit=_user_command_limit,
    )


def parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    """Invólucro: o código está em `sendcommand/respostas.py`; aqui entram a configuração e as dependências."""
    return _respostas.parse_json_body(
        event,
        MAX_BODY_BYTES=MAX_BODY_BYTES,
    )


# =====================================================================================
# PROJEÇÃO SANITIZADA `demo_view/current` (F1.2 + FASE 1C — PRIVACIDADE POR DESIGN)
# =====================================================================================
def _coarsen_coordinate(raw_val: Any, min_v: float, max_v: float) -> float:
    """Invólucro: o código está em `sendcommand/demo_view.py`; aqui entram a configuração e as dependências."""
    return _demo_view._coarsen_coordinate(
        raw_val, min_v, max_v,
        DEMO_COORD_DECIMALS=DEMO_COORD_DECIMALS,
    )


def _build_sanitized_demo_view_doc(
    device_id: str,
    dev_data: dict[str, Any],
    demo_expires_epoch: int,
    demo_pass_claimed: bool,
    now_server: Any,
) -> dict[str, Any]:
    """Invólucro: o código está em `sendcommand/demo_view.py`; aqui entram a configuração e as dependências."""
    return _demo_view._build_sanitized_demo_view_doc(
        device_id, dev_data, demo_expires_epoch, demo_pass_claimed, now_server,
        _coarsen_coordinate=_coarsen_coordinate,
    )


def _pause_active_demo_schedules_best_effort(db: Any, device_ref: Any) -> int:
    """
    Pausa (coloca em quarentena) agendamentos `created_by_demo == True` ativos ao gerar
    ou revogar um passe temporário, mantendo a lista limpa entre sessões (F1.3).
    """
    paused = 0
    try:
        q = (
            device_ref.collection("schedules")
            .where("created_by_demo", "==", True)
            .where("enabled", "==", True)
            .limit(50)
        )
        for doc_snap in q.stream():
            doc_snap.reference.set({"enabled": False}, merge=True)
            paused += 1
    except Exception as err:
        _log("WARN", "demo_schedules_quarantine_warn", error=str(err))
    return paused


# =====================================================================================
# TÓPICOS MQTT, IDEMPOTÊNCIA E CONTEXTO DE AUTENTICAÇÃO
# =====================================================================================
def build_topics(device_id: str) -> dict[str, str]:
    """Invólucro: o código está em `sendcommand/comandos.py`; aqui entram a configuração e as dependências."""
    return _comandos.build_topics(
        device_id,
        IOT_TOPIC_PREFIX=IOT_TOPIC_PREFIX,
    )


def _extract_auth_details(event: dict[str, Any]) -> dict[str, str]:
    """
    Extrai `user_id`, `auth_mode`, `demo_sid`, `demo_device_id` e `is_demo` injetados
    pelo Custom Authorizer.
    """
    out: dict[str, str] = {
        "user_id": "",
        "auth_mode": "firebase_jwt",
        "demo_sid": "",
        "demo_device_id": "",
        "is_demo": "false",
    }
    if not isinstance(event, dict):
        return out

    rc = event.get("requestContext", {}) or {}
    auth = rc.get("authorizer", {}) or {}
    if not isinstance(auth, dict):
        return out

    out["auth_mode"] = str(auth.get("auth_mode") or "firebase_jwt").strip()
    out["demo_sid"] = str(auth.get("demo_sid") or "").strip()
    out["demo_device_id"] = str(auth.get("demo_device_id") or "").strip()
    is_demo = str(auth.get("is_demo") or "false").strip().lower()
    out["is_demo"] = "true" if is_demo == "true" else "false"

    uid = auth.get("uid") or auth.get("user_id") or auth.get("sub") or auth.get("principalId")
    if isinstance(uid, str) and uid.strip() and uid.strip() not in ("user", "demo-pass-claim"):
        clean_uid = uid.strip()
        out["user_id"] = clean_uid
        _current_user_id.set(clean_uid)

    return out


def _extract_user_context(event: dict[str, Any]) -> dict[str, str]:
    """Compatibilidade com o builder de payload de comandos."""
    details = _extract_auth_details(event)
    if details.get("user_id"):
        return {"user_id": details["user_id"]}
    return {}


# =====================================================================================
# VALIDAÇÃO SINTÁTICA E RESOLUÇÃO DE ARTEFATO OTA NO AMAZON S3 (SEM DIRECT URL — F3.3)
# =====================================================================================
def _parse_semver_strict(v: Any) -> Optional[Tuple[int, int, int]]:
    """Invólucro: o código está em `sendcommand/ota.py`; aqui entram a configuração e as dependências."""
    return _ota._parse_semver_strict(
        v,
        OTA_VERSION_RE=OTA_VERSION_RE,
    )


def _build_ota_signing_message(version: str, sha256_hex: str, file_size: int) -> bytes:
    """Invólucro: o código está em `sendcommand/ota.py`; aqui entram a configuração e as dependências."""
    return _ota._build_ota_signing_message(
        version, sha256_hex, file_size,
        OTA_SIG_CONTEXT_V1=OTA_SIG_CONTEXT_V1, OTA_SIG_DEVICE_CLASS_V1=OTA_SIG_DEVICE_CLASS_V1,
    )


def _verify_ota_signature_server_side(
    version: str,
    sha256_hex: str,
    file_size: int,
    sig_bytes: bytes,
) -> None:
    """Invólucro: o código está em `sendcommand/ota.py`; aqui entram a configuração e as dependências."""
    return _ota._verify_ota_signature_server_side(
        version, sha256_hex, file_size, sig_bytes,
        OTA_SIGNING_PUBKEY_PEM_B64=OTA_SIGNING_PUBKEY_PEM_B64,
        _OTA_INVALID_SIG_MSG=_OTA_INVALID_SIG_MSG,
        _build_ota_signing_message=_build_ota_signing_message, _log=_log,
    )


def _validate_ota_params_syntax(
    version: Any,
    s3_key_override: Optional[str] = None,
    sha256_override: Optional[str] = None,
) -> dict[str, Optional[str]]:
    """Invólucro: o código está em `sendcommand/ota.py`; aqui entram a configuração e as dependências."""
    return _ota._validate_ota_params_syntax(
        version, s3_key_override, sha256_override,
        SHA256_HEX_RE=SHA256_HEX_RE, _parse_semver_strict=_parse_semver_strict,
    )


def _resolve_ota_artifact(
    version: str,
    s3_key_override: Optional[str] = None,
    sha256_override: Optional[str] = None,
) -> dict[str, Any]:
    """Invólucro: o código está em `sendcommand/ota.py`; aqui entram a configuração e as dependências."""
    return _ota._resolve_ota_artifact(
        version, s3_key_override, sha256_override,
        MAX_ESP32_OTA_URL_LEN=MAX_ESP32_OTA_URL_LEN,
        OTA_PRESIGNED_URL_TTL_SEC=OTA_PRESIGNED_URL_TTL_SEC,
        OTA_REQUIRE_SIGNATURE=OTA_REQUIRE_SIGNATURE, OTA_S3_BUCKET=OTA_S3_BUCKET,
        OTA_SIG_ALG_V1=OTA_SIG_ALG_V1, SHA256_HEX_RE=SHA256_HEX_RE,
        _OTA_INVALID_SIG_MSG=_OTA_INVALID_SIG_MSG, _log=_log,
        _validate_ota_params_syntax=_validate_ota_params_syntax,
        _verify_ota_signature_server_side=_verify_ota_signature_server_side, s3_client=s3_client,
    )


# =====================================================================================
# INICIALIZAÇÃO DO FIRESTORE E GERENCIAMENTO ZERO-CREDENTIAL DE PASSES DEMO
# =====================================================================================
def _load_service_account_json() -> Optional[dict[str, Any]]:
    """Carrega as credenciais do Firebase Admin prioritariamente do AWS SSM Parameter Store."""
    secret_arn = (
        os.getenv("FIREBASE_SA_SECRET_ARN", "").strip()
        or os.getenv("GCP_SECRET_ARN", "").strip()
    )
    if secret_arn:
        try:
            resp = _agro_fetch_secret_or_ssm(secret_arn, AWS_REGION, _DEFAULT_BOTO_CONFIG)
            if "SecretString" in resp and resp["SecretString"]:
                return json.loads(resp["SecretString"])
            if "SecretBinary" in resp and resp["SecretBinary"]:
                decoded = base64.b64decode(resp["SecretBinary"]).decode("utf-8", errors="replace")
                return json.loads(decoded)
        except Exception as e:
            _log("ERROR", "secret_fetch_failed", error=str(e))
            return None

    sa_json = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    if sa_json:
        try:
            return json.loads(sa_json)
        except Exception as e:
            _log("ERROR", "firebase_sa_json_invalid", error=str(e))
            return None

    return None


def _get_firestore() -> Optional[Any]:
    """Obtém a instância Singleton do cliente Firestore (reutilizada entre Warm Starts)."""
    global _firestore_client

    if not FIREBASE_AVAILABLE:
        return None

    if _firestore_client is not None:
        return _firestore_client

    if getattr(firebase_admin, "_apps", None) and firebase_admin._apps:
        _firestore_client = firestore.client()
        return _firestore_client

    sa_obj = _load_service_account_json()
    if sa_obj:
        cred = credentials.Certificate(sa_obj)
        firebase_admin.initialize_app(cred)
        _log("INFO", "firebase_init_ok", mode="ssm_parameter_store", project_id=sa_obj.get("project_id"))
    else:
        try:
            firebase_admin.initialize_app()
            _log("INFO", "firebase_init_ok", mode="default_credentials")
        except Exception:
            _log("WARN", "firebase_no_credentials", message="Sem credenciais Firebase.")
            return None

    _firestore_client = firestore.client()
    return _firestore_client


def _verify_app_check_token(event: dict[str, Any]) -> dict[str, Any]:
    """
    Verifica o cabeçalho `X-Firebase-AppCheck` (Fase 2C.2). Nunca lança exceção e nunca
    registra o token. Retorna {"status": valid|missing|invalid|off, "reason"?, "app"?}.
    """
    global _appcheck_jwks_client

    if APPCHECK_MODE == "off":
        return {"status": "off"}
    token = (_get_headers(event).get("x-firebase-appcheck") or "").strip()
    if not token:
        return {"status": "missing"}
    if len(token) > 4096 or not _APPCHECK_TOKEN_RE.match(token):
        return {"status": "invalid", "reason": "malformed"}
    if not re.fullmatch(r"[0-9]{6,20}", APPCHECK_PROJECT_NUMBER) or not APPCHECK_APP_IDS:
        return {"status": "invalid", "reason": "config_missing"}
    try:
        import jwt  # PyJWT (layer agrosmart-firebase-admin-py311)
    except Exception:
        return {"status": "invalid", "reason": "lib_missing"}
    try:
        header = jwt.get_unverified_header(token)
        if header.get("typ") != "JWT" or header.get("alg") != "RS256":
            return {"status": "invalid", "reason": "bad_header"}
        if _appcheck_jwks_client is None:
            _appcheck_jwks_client = jwt.PyJWKClient(
                _APPCHECK_JWKS_URL, cache_keys=True, lifespan=21600, timeout=3
            )
        signing_key = _appcheck_jwks_client.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=f"projects/{APPCHECK_PROJECT_NUMBER}",
            issuer=f"https://firebaseappcheck.googleapis.com/{APPCHECK_PROJECT_NUMBER}",
            leeway=5,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
        app_id = str(claims.get("sub") or "")
        if app_id not in APPCHECK_APP_IDS:
            return {"status": "invalid", "reason": "app_not_allowed", "app": app_id[-24:]}
        return {"status": "valid", "app": app_id[-24:]}
    except Exception as exc:  # noqa: BLE001 — qualquer falha vira "invalid" com o tipo do erro
        return {"status": "invalid", "reason": type(exc).__name__[:60]}


def _is_user_not_found(exc: BaseException) -> bool:
    """`UserNotFoundError` do firebase_admin (pela classe quando existe; pelo nome, para os falsos dos testes)."""
    cls = getattr(fb_auth, "UserNotFoundError", None) if fb_auth is not None else None
    if isinstance(cls, type) and isinstance(exc, cls):
        return True
    return type(exc).__name__ == "UserNotFoundError"


def _recreate_demo_account(configured_uid: str) -> Optional[str]:
    """
    v5.46.0 (DEMO-ACCT-01): recria a conta Demo apagada com o MESMO UID, sem e-mail nem senha (o acesso
    é só por custom token com as claims do passe). No máximo 1 vez a cada 10 min por container, para um
    laço de exclusão não virar um laço de recriação. Falhou -> None (o resgate responde o 503 genérico).
    """
    agora = time.monotonic()
    ultima = _demo_account_state.get("ultima_recriacao")
    if ultima is not None and agora - ultima < DEMO_ACCOUNT_RECREATE_MIN_INTERVAL_SEC:
        _log("ERROR", "demo_account_recreate_throttled", demo_uid8=_uid8(configured_uid))
        return None
    _demo_account_state["ultima_recriacao"] = agora
    try:
        rec = fb_auth.create_user(uid=configured_uid)
        novo_uid = str(getattr(rec, "uid", "") or configured_uid).strip()
    except Exception as create_err:  # noqa: BLE001 — sem detalhe interno; o resgate responde 503
        _log("ERROR", "demo_account_recreate_failed", demo_uid8=_uid8(configured_uid),
             error_type=type(create_err).__name__)
        return None
    if novo_uid != configured_uid:
        _log("ERROR", "demo_account_recreate_failed", demo_uid8=_uid8(configured_uid), reason="uid_mismatch")
        return None
    _log("ERROR", "demo_account_recreated", demo_uid8=_uid8(configured_uid))
    return novo_uid


def _warn_demo_account_sign_in_methods(user_rec: Any) -> None:
    """
    v5.46.0 (DEMO-ACCT-01): a conta Demo só precisa do custom token. E-mail, telefone ou provedor vinculado
    (Google, senha…) pode ser alteração de um convidado: avisa 1 vez por container, só com os NOMES dos
    provedores e se há e-mail/telefone (nunca os valores). Não altera a conta.
    """
    if _demo_account_state.get("aviso_metodos"):
        return
    try:
        providers = sorted(
            {str(getattr(p, "provider_id", "") or "")[:30] for p in (getattr(user_rec, "provider_data", None) or [])}
            - {""}
        )
    except Exception:  # noqa: BLE001
        providers = ["unreadable"]
    has_email = bool(getattr(user_rec, "email", None))
    has_phone = bool(getattr(user_rec, "phone_number", None))
    if providers or has_email or has_phone:
        _demo_account_state["aviso_metodos"] = True
        _log("WARN", "demo_account_sign_in_methods", providers=providers, has_email=has_email, has_phone=has_phone)


def _resolve_demo_uid_only() -> str:
    """
    Obtém e revalida o UID da conta de Usuário Teste via Firebase Auth sem tocar no
    Firestore antes de validar o código de convite (Fase 1C):
      - Se `DEMO_AUTH_UID` estiver presente e válida (`^[A-Za-z0-9]{1,128}$`), consulta
        apenas `fb_auth.get_user(uid)` (nunca `get_user_by_email`);
      - v5.40.0 (SC-01): sem `DEMO_AUTH_UID` válida não há mais busca por e-mail; registra
        `ERROR demo_auth_uid_env_missing` uma única vez por container (sem PII) e recusa.
    Nunca inclui endereços de e-mail em mensagens de erro ou exceções.
    """
    global _cached_demo_account_uid, _demo_auth_uid_env_warned

    configured_uid = (
        DEMO_AUTH_UID.strip()
        if isinstance(DEMO_AUTH_UID, str) and DEMO_AUTH_UID_RE.match(DEMO_AUTH_UID.strip())
        else ""
    )

    if configured_uid:
        if fb_auth is None:
            raise RuntimeError(_GENERIC_DEMO_UNAVAILABLE_MSG)

        if _cached_demo_account_uid and _cached_demo_account_uid != configured_uid:
            _cached_demo_account_uid = None

        try:
            user_rec = fb_auth.get_user(configured_uid)
            if user_rec and getattr(user_rec, "uid", None) and not getattr(user_rec, "disabled", False):
                resolved_uid = str(user_rec.uid).strip()
                _cached_demo_account_uid = resolved_uid
                _warn_demo_account_sign_in_methods(user_rec)
                return resolved_uid
            _cached_demo_account_uid = None
        except Exception as auth_lookup_err:
            _cached_demo_account_uid = None
            if _is_user_not_found(auth_lookup_err):
                # v5.46.0 (DEMO-ACCT-01): a conta foi apagada (por um convidado?) -> recria com o mesmo UID.
                recreated = _recreate_demo_account(configured_uid)
                if recreated:
                    _cached_demo_account_uid = recreated
                    return recreated
            else:
                _log("WARN", "demo_auth_lookup_failed", error_type=type(auth_lookup_err).__name__)

        raise RuntimeError(_GENERIC_DEMO_UNAVAILABLE_MSG)

    # v5.40.0 (SC-01): sem caminho legado por e-mail. Sem DEMO_AUTH_UID válida, a conta Demo fica
    # indisponível (erro registrado uma vez por container, sem PII) até a variável ser configurada.
    if not _demo_auth_uid_env_warned:
        _demo_auth_uid_env_warned = True
        _log("ERROR", "demo_auth_uid_env_missing", action="configure_DEMO_AUTH_UID")
    raise RuntimeError(_GENERIC_DEMO_UNAVAILABLE_MSG)


def _sync_demo_user_profile_after_claim(db: Any, demo_uid: str, device_id: str) -> None:
    """
    Sincroniza o documento `users/{demo_uid}` no Firestore definindo `my_devices = [device_id]`
    exclusivamente APÓS o passe temporário ter sido validado e reivindicado com sucesso.
    Não grava o campo `email` em documentos novos nem acrescenta `email` em existentes (Fase 1C).
    """
    try:
        user_ref = db.collection("users").document(demo_uid)
        user_snap = user_ref.get()
        now_server = firestore.SERVER_TIMESTAMP
        if not user_snap.exists:
            user_ref.set(
                {
                    "uid": demo_uid,
                    "name": "Usuário Teste AgroSmart",
                    "role": "recruiter",
                    "my_devices": [device_id],
                    "created_at": now_server,
                    "updated_at": now_server,
                }
            )
        else:
            u_data = user_snap.to_dict() or {}
            user_ref.set(
                {
                    "role": u_data.get("role") or "recruiter",
                    "my_devices": [device_id],
                    "updated_at": now_server,
                },
                merge=True,
            )
    except Exception as prof_err:
        _log("WARN", "ensure_demo_user_profile_warn", error=str(prof_err))


def _generate_high_entropy_demo_code() -> Tuple[str, str]:
    """Invólucro: o código está em `sendcommand/comandos.py`; aqui entram a configuração e as dependências."""
    return _comandos._generate_high_entropy_demo_code(
        DEMO_CODE_ALPHABET=DEMO_CODE_ALPHABET,
    )


def _handle_owner_generate_demo_pass(
    body: dict[str, Any],
    event: dict[str, Any],
    auth_details: dict[str, str],
) -> dict[str, Any]:
    """
    Ação exclusiva do Operador Titular (`action == "generate_demo_pass"` — A2e, M1d, Fase 1B):
      1. Verifica propriedade estrita (`owner_uid == user_id`, `is_demo != "true"`);
      2. Valida `MIN_DEMO_PASS_MINUTES <= duration_minutes <= DEMO_MAX_PASS_MINUTES`;
      3. Gera código de alta entropia no servidor e inicializa `private/demo_auth`
         com contadores de cota (`demo_on_seconds_used=0`, `demo_last_on_epoch=0`)
         e lockout (`fail_window_start_epoch=0`, `failed_attempts=0`, `locked_until_epoch=0`);
      4. Atualiza `devices/{id}.demo_summary` zerando `locked_until_epoch=0` e
         gravando `token_hash_prefix=""`, além de limpar campos legados `settings.demo_*`;
      5. Cria/atualiza a projeção sanitizada `devices/{id}/demo_view/current`;
      6. Pausa agendas demo ativas de sessões anteriores.
    """
    user_id = auth_details.get("user_id") or ""
    if not user_id or auth_details.get("is_demo") == "true":
        return build_response(403, {"message": "Forbidden"}, event, extra_headers=_NO_STORE_HEADERS)

    device_id = str(body.get("device_id") or "").strip()
    if not device_id or not DEVICE_ID_RE.match(device_id):
        return build_response(400, {"message": "device_id obrigatório e válido."}, event, extra_headers=_NO_STORE_HEADERS)
    _current_device_id.set(device_id)

    try:
        duration_minutes = parse_int(body.get("duration_minutes"), default=60)
    except ValueError:
        return build_response(400, {"message": "duration_minutes inválido."}, event, extra_headers=_NO_STORE_HEADERS)

    if duration_minutes < MIN_DEMO_PASS_MINUTES or duration_minutes > DEMO_MAX_PASS_MINUTES:
        return build_response(
            400,
            {"message": f"duration_minutes deve estar entre {MIN_DEMO_PASS_MINUTES} e {DEMO_MAX_PASS_MINUTES}."},
            event,
            extra_headers=_NO_STORE_HEADERS,
        )

    db = _get_firestore()
    if db is None:
        return build_response(
            503,
            {"message": "Serviço temporariamente indisponível."},
            event,
            extra_headers=_NO_STORE_HEADERS,
        )

    plain_code, masked_hint = _generate_high_entropy_demo_code()
    sha256_hash = hashlib.sha256(plain_code.encode("utf-8")).hexdigest().lower()
    now_epoch = int(time.time())
    expires_epoch = now_epoch + (duration_minutes * 60)
    now_server = firestore.SERVER_TIMESTAMP

    device_ref = db.collection("devices").document(device_id)
    demo_auth_ref = device_ref.collection("private").document("demo_auth")
    demo_view_ref = device_ref.collection("demo_view").document("current")

    @gcf_firestore.transactional
    def _tx_generate(transaction: Any) -> str:
        dev_snap = device_ref.get(transaction=transaction)
        if not dev_snap.exists:
            return "not_found"
        dev_data = dev_snap.to_dict() or {}
        owner = dev_data.get("owner_uid") or dev_data.get("ownerUid")
        if not isinstance(owner, str) or owner != user_id:
            return "forbidden"

        transaction.set(
            demo_auth_ref,
            {
                "token_hash": sha256_hash,
                "token_hint": masked_hint,
                "expires_epoch": expires_epoch,
                "pass_claimed": False,
                "session_id": "",
                "fail_window_start_epoch": 0,
                "failed_attempts": 0,
                "locked_until_epoch": 0,
                "last_failed_epoch": 0,
                "demo_on_seconds_used": 0,
                "demo_last_on_epoch": 0,
                "created_by_uid": user_id,
                "created_at": now_server,
                "updated_at": now_server,
            },
        )

        cleanup_and_summary: dict[str, Any] = {
            "demo_summary": {
                "active": True,
                "token_hint": masked_hint,
                "token_hash_prefix": "",
                "expires_epoch": expires_epoch,
                "pass_claimed": False,
                "failed_attempts": 0,
                "locked_brute_force": False,
                "locked_until_epoch": 0,
                "updated_at": now_server,
            },
            "updated_at": now_server,
        }
        for legacy_key in _LEGACY_SETTINGS_DEMO_KEYS:
            cleanup_and_summary[legacy_key] = gcf_firestore.DELETE_FIELD
        transaction.update(device_ref, cleanup_and_summary)

        demo_view_doc = _build_sanitized_demo_view_doc(
            device_id=device_id,
            dev_data=dev_data,
            demo_expires_epoch=expires_epoch,
            demo_pass_claimed=False,
            now_server=now_server,
        )
        transaction.set(demo_view_ref, demo_view_doc)
        return "ok"

    tx_status = _tx_generate(db.transaction())
    if tx_status == "not_found":
        return build_response(404, {"message": "Estação não encontrada."}, event, extra_headers=_NO_STORE_HEADERS)
    if tx_status == "forbidden":
        return build_response(403, {"message": "Forbidden"}, event, extra_headers=_NO_STORE_HEADERS)

    paused_count = _pause_active_demo_schedules_best_effort(db, device_ref)
    _log(
        "INFO",
        "demo_pass_generated_by_owner",
        duration_minutes=duration_minutes,
        expires_epoch=expires_epoch,
        token_hint=masked_hint,
        old_demo_schedules_paused=paused_count,
    )

    return build_response(
        200,
        {
            "ok": True,
            "message": "Passe temporário gerado com sucesso no servidor.",
            "device_id": device_id,
            "plain_code": plain_code,
            "token_hint": masked_hint,
            "expires_epoch": expires_epoch,
            "old_demo_schedules_paused": paused_count,
        },
        event,
        extra_headers=_NO_STORE_HEADERS,
    )


def _handle_owner_revoke_demo_pass(
    body: dict[str, Any],
    event: dict[str, Any],
    auth_details: dict[str, str],
) -> dict[str, Any]:
    """
    Ação exclusiva do Operador Titular (`action == "revoke_demo_pass"` — F1.1, F1.4, Fase 1B):
    invalida imediatamente o passe e a sessão ativa em `private/demo_auth`, zera
    `demo_summary.locked_until_epoch` e demais campos, atualiza `demo_view/current`,
    limpa campos legados e pausa agendas demo.
    """
    user_id = auth_details.get("user_id") or ""
    if not user_id or auth_details.get("is_demo") == "true":
        return build_response(403, {"message": "Forbidden"}, event, extra_headers=_NO_STORE_HEADERS)

    device_id = str(body.get("device_id") or "").strip()
    if not device_id or not DEVICE_ID_RE.match(device_id):
        return build_response(400, {"message": "device_id obrigatório e válido."}, event, extra_headers=_NO_STORE_HEADERS)
    _current_device_id.set(device_id)

    db = _get_firestore()
    if db is None:
        return build_response(
            503,
            {"message": "Serviço temporariamente indisponível."},
            event,
            extra_headers=_NO_STORE_HEADERS,
        )

    now_server = firestore.SERVER_TIMESTAMP
    device_ref = db.collection("devices").document(device_id)
    demo_auth_ref = device_ref.collection("private").document("demo_auth")
    demo_view_ref = device_ref.collection("demo_view").document("current")

    @gcf_firestore.transactional
    def _tx_revoke(transaction: Any) -> str:
        dev_snap = device_ref.get(transaction=transaction)
        demo_view_snap = demo_view_ref.get(transaction=transaction)
        if not dev_snap.exists:
            return "not_found"
        dev_data = dev_snap.to_dict() or {}
        owner = dev_data.get("owner_uid") or dev_data.get("ownerUid")
        if not isinstance(owner, str) or owner != user_id:
            return "forbidden"

        transaction.set(
            demo_auth_ref,
            {
                "token_hash": "",
                "token_hint": "",
                "expires_epoch": 0,
                "pass_claimed": False,
                "session_id": "",
                "fail_window_start_epoch": 0,
                "failed_attempts": 0,
                "locked_until_epoch": 0,
                "last_failed_epoch": 0,
                "demo_on_seconds_used": 0,
                "demo_last_on_epoch": 0,
                "revoked_by_uid": user_id,
                "updated_at": now_server,
            },
            merge=True,
        )

        cleanup_and_summary: dict[str, Any] = {
            "demo_summary": {
                "active": False,
                "token_hint": "",
                "token_hash_prefix": "",
                "expires_epoch": 0,
                "pass_claimed": False,
                "failed_attempts": 0,
                "locked_brute_force": False,
                "locked_until_epoch": 0,
                "updated_at": now_server,
            },
            "updated_at": now_server,
        }
        for legacy_key in _LEGACY_SETTINGS_DEMO_KEYS:
            cleanup_and_summary[legacy_key] = gcf_firestore.DELETE_FIELD
        transaction.update(device_ref, cleanup_and_summary)

        if demo_view_snap.exists:
            transaction.set(
                demo_view_ref,
                {
                    "settings": {
                        "demo_expires_epoch": 0,
                        "demo_pass_claimed": False,
                    },
                    "updated_at": now_server,
                },
                merge=True,
            )
        return "ok"

    tx_status = _tx_revoke(db.transaction())
    if tx_status == "not_found":
        return build_response(404, {"message": "Estação não encontrada."}, event, extra_headers=_NO_STORE_HEADERS)
    if tx_status == "forbidden":
        return build_response(403, {"message": "Forbidden"}, event, extra_headers=_NO_STORE_HEADERS)

    paused_count = _pause_active_demo_schedules_best_effort(db, device_ref)
    _log("INFO", "demo_pass_revoked_by_owner", old_demo_schedules_paused=paused_count)

    return build_response(
        200,
        {
            "ok": True,
            "message": "Acesso de Usuário Teste revogado imediatamente no servidor.",
            "device_id": device_id,
            "old_demo_schedules_paused": paused_count,
        },
        event,
        extra_headers=_NO_STORE_HEADERS,
    )


def _rollback_demo_claim_on_token_error(
    db: Any,
    device_ref: Any,
    demo_auth_ref: Any,
    demo_view_ref: Any,
    expected_session_id: str,
) -> None:
    """
    Rollback compensatório (F3.2): caso `create_custom_token` falhe após o commit da
    transação de resgate, devolve o passe ao estado não consumido (`pass_claimed = False`)
    somente se a sessão ainda corresponder a `expected_session_id`.
    """
    now_server = firestore.SERVER_TIMESTAMP

    @gcf_firestore.transactional
    def _tx_undo(transaction: Any) -> None:
        auth_snap = demo_auth_ref.get(transaction=transaction)
        view_snap = demo_view_ref.get(transaction=transaction)
        if not auth_snap.exists:
            return
        auth_data = auth_snap.to_dict() or {}
        if str(auth_data.get("session_id") or "") != expected_session_id:
            return
        transaction.update(
            demo_auth_ref,
            {
                "pass_claimed": False,
                "session_id": "",
                "updated_at": now_server,
            },
        )
        transaction.update(
            device_ref,
            {
                "demo_summary.pass_claimed": False,
                "demo_summary.updated_at": now_server,
            },
        )
        if view_snap.exists:
            transaction.set(
                demo_view_ref,
                {"settings": {"demo_pass_claimed": False}, "updated_at": now_server},
                merge=True,
            )

    try:
        _tx_undo(db.transaction())
        _log("WARN", "demo_pass_claim_rolled_back_after_token_error")
    except Exception as undo_err:
        _log("ERROR", "demo_pass_claim_rollback_failed", error=str(undo_err))


def _handle_claim_demo_pass(
    body: dict[str, Any],
    event: dict[str, Any],
    *,
    ignore_auth_header: bool = False,
) -> dict[str, Any]:
    """
    Valida em Transação ACID o código de convite de uso único (`AGRO-XXXX-XXXX`) contra
    `devices/{device_id}/private/demo_auth` (M1 + Fase 1B + Fase 1C):
      - Exige `device_id` explícito;
      - Consome atomicamente orçamento de tentativas por IP no DynamoDB ANTES da
        checagem de formato e de qualquer acesso ao Firestore;
      - Quando `ignore_auth_header=True` (`POST /demo/claim`), lê o passe exclusivamente
        de `body["demo_pass_token"]`, ignorando o cabeçalho `Authorization`;
      - Aplica lockout temporário por passe (janela fixa, sem destruir o passe),
        espelhando `demo_summary.locked_until_epoch` no bloqueio e zerando no sucesso;
      - Responde com HTTP 403 genérico idêntico (`{"message": _GENERIC_CLAIM_DENIED_MSG}`)
        e atraso uniforme (0,35 s) em TODAS as rejeições (incluindo passe bloqueado),
        sem expor `reason` nem `locked_until_epoch` ao cliente anônimo;
      - Envia `Cache-Control: no-store`, atualiza `demo_view/current` e zera cota Demo;
      - Executa rollback compensatório caso `create_custom_token` falhe.
    """
    # v5.48.0 (DEMO-CLAIM-SLEEP-01): o limite por IP é gasto antes de qualquer outra conferência; o
    # pedido com `device_id` inválido também conta (antes ele dormia 0,35 s sem gastar nada).
    source_ip = _extract_source_ip(event)
    ip_budget_ok = _consume_ip_claim_attempt(source_ip)

    device_id = str(body.get("device_id") or "").strip()
    device_id_ok = bool(device_id) and bool(DEVICE_ID_RE.match(device_id))
    if device_id_ok:
        _current_device_id.set(device_id)

    if not ip_budget_ok:
        _log("WARN", "demo_pass_claim_ip_budget_exhausted", ip_hash=_hash_ip(source_ip))
        time.sleep(CLAIM_REJECTION_DELAY_SEC)
        return build_response(
            429,
            {
                "message": "Muitas tentativas incorretas a partir deste endereço IP. Aguarde 1 minuto antes de tentar novamente."
            },
            event,
            extra_headers={**_NO_STORE_HEADERS, "Retry-After": "60"},
        )

    if not device_id_ok:
        time.sleep(CLAIM_REJECTION_DELAY_SEC)
        return build_response(
            400,
            {"message": "Informe um identificador de estação (device_id) válido."},
            event,
            extra_headers=_NO_STORE_HEADERS,
        )

    if ignore_auth_header:
        candidate_token = str(body.get("demo_pass_token") or "").strip().upper()
    else:
        headers = _get_headers(event)
        raw_auth = headers.get("authorization", "").strip()
        bearer_token = (
            raw_auth[7:].strip()
            if raw_auth.lower().startswith("bearer ")
            else raw_auth
        )
        candidate_token = str(body.get("demo_pass_token") or bearer_token or "").strip().upper()

    if not DEMO_INVITE_PASS_RE.match(candidate_token):
        time.sleep(CLAIM_REJECTION_DELAY_SEC)
        return build_response(
            400,
            {
                "message": "Formato de código inválido. Use o padrão AGRO-XXXX-XXXX fornecido pelo administrador."
            },
            event,
            extra_headers=_NO_STORE_HEADERS,
        )

    db = _get_firestore()
    if db is None or fb_auth is None:
        return build_response(
            503,
            {"message": "Serviço de autenticação temporariamente indisponível."},
            event,
            extra_headers=_NO_STORE_HEADERS,
        )

    try:
        demo_uid = _resolve_demo_uid_only()
    except RuntimeError as cfg_err:
        _log("ERROR", "demo_account_missing_in_firebase_auth", error=str(cfg_err))
        return build_response(
            503,
            {"message": _GENERIC_DEMO_UNAVAILABLE_MSG},
            event,
            extra_headers=_NO_STORE_HEADERS,
        )

    candidate_hash = hashlib.sha256(candidate_token.encode("utf-8")).hexdigest().lower()
    now_epoch = int(time.time())
    now_server = firestore.SERVER_TIMESTAMP
    new_session_id = f"dsid-{secrets.token_hex(12)}"
    device_ref = db.collection("devices").document(device_id)
    demo_auth_ref = device_ref.collection("private").document("demo_auth")
    demo_view_ref = device_ref.collection("demo_view").document("current")

    # v5.46.0 (DEMO-LOCK-01): marca, de dentro da transação, que o código certo passou por cima do bloqueio.
    claim_signal: dict[str, bool] = {"valid_code_during_lock": False}

    @gcf_firestore.transactional
    def _tx_claim(transaction: Any) -> Tuple[str, int]:
        claim_signal["valid_code_during_lock"] = False
        dev_snap = device_ref.get(transaction=transaction)
        auth_snap = demo_auth_ref.get(transaction=transaction)
        if not dev_snap.exists:
            return ("device_not_found", 0)
        if not auth_snap.exists:
            return ("no_active_pass", 0)

        dev_data = dev_snap.to_dict() or {}
        auth_data = auth_snap.to_dict() or {}

        stored_hash = str(auth_data.get("token_hash") or "").strip().lower()
        expires_epoch = _safe_nonneg_int(auth_data.get("expires_epoch"), 0)
        is_claimed = bool(auth_data.get("pass_claimed") is True)

        if not stored_hash or expires_epoch <= 0:
            return ("no_active_pass", 0)

        if now_epoch >= expires_epoch:
            return ("expired", expires_epoch)

        if is_claimed:
            return ("already_claimed", expires_epoch)

        # v5.46.0 (DEMO-LOCK-01): o hash vem ANTES do bloqueio. O código certo entra mesmo com o passe
        # "travado"; o código errado durante o bloqueio continua recusado, sem gravar nada.
        code_matches = hmac.compare_digest(stored_hash, candidate_hash)
        if _evaluate_claim_lock(auth_data, now_epoch):
            if not code_matches or DEMO_LOCK_BLOCKS_VALID_CODE:
                return ("temporarily_locked", _safe_nonneg_int(auth_data.get("locked_until_epoch"), 0))
            claim_signal["valid_code_during_lock"] = True

        if not code_matches:
            next_fail_state = _next_claim_failure_state(auth_data, now_epoch)
            is_now_locked = next_fail_state["locked_until_epoch"] > now_epoch

            transaction.update(
                demo_auth_ref,
                {
                    **next_fail_state,
                    "updated_at": now_server,
                },
            )
            transaction.update(
                device_ref,
                {
                    "demo_summary.failed_attempts": next_fail_state["failed_attempts"],
                    "demo_summary.locked_brute_force": is_now_locked,
                    "demo_summary.locked_until_epoch": next_fail_state["locked_until_epoch"],
                    "demo_summary.updated_at": now_server,
                },
            )

            if is_now_locked:
                return ("locked_now", next_fail_state["locked_until_epoch"])

            remaining = max(0, MAX_DEMO_FAILED_ATTEMPTS - next_fail_state["failed_attempts"])
            return ("invalid_code", remaining)

        # Hash SHA-256 validado! Queima o convite (Uso Único), vincula a sessão e zera cota/falhas
        transaction.update(
            demo_auth_ref,
            {
                "pass_claimed": True,
                "session_id": new_session_id,
                "fail_window_start_epoch": 0,
                "failed_attempts": 0,
                "locked_until_epoch": 0,
                "last_failed_epoch": 0,
                "demo_on_seconds_used": 0,
                "demo_last_on_epoch": 0,
                "claimed_at": now_server,
                "updated_at": now_server,
            },
        )
        transaction.update(
            device_ref,
            {
                "demo_summary.pass_claimed": True,
                "demo_summary.token_hash_prefix": "",
                "demo_summary.failed_attempts": 0,
                "demo_summary.locked_brute_force": False,
                "demo_summary.locked_until_epoch": 0,
                "demo_summary.claimed_at": now_server,
                "demo_summary.updated_at": now_server,
            },
        )
        demo_view_doc = _build_sanitized_demo_view_doc(
            device_id=device_id,
            dev_data=dev_data,
            demo_expires_epoch=expires_epoch,
            demo_pass_claimed=True,
            now_server=now_server,
        )
        transaction.set(demo_view_ref, demo_view_doc)
        return ("claimed_ok", expires_epoch)

    status_code_str, aux_val = _tx_claim(db.transaction())

    if status_code_str != "claimed_ok":
        time.sleep(CLAIM_REJECTION_DELAY_SEC)

        if status_code_str in ("temporarily_locked", "locked_now"):
            _log(
                "WARN",
                "demo_pass_temporarily_locked",
                reason=status_code_str,
                locked_until_epoch=aux_val,
                ip_hash=_hash_ip(source_ip),
            )
            if status_code_str == "locked_now":
                # v5.46.0 (DEMO-LOCK-01): o bloqueio virou sinal (alarme), não barreira para o código certo.
                _log(
                    "WARN",
                    "demo_pass_bruteforce_signal",
                    reason="lock_started",
                    locked_until_epoch=aux_val,
                    ip_hash=_hash_ip(source_ip),
                )
        else:
            _log(
                "WARN",
                "demo_pass_claim_rejected",
                reason=status_code_str,
                remaining_attempts=aux_val if status_code_str == "invalid_code" else None,
                ip_hash=_hash_ip(source_ip),
            )

        # Resposta 403 estritamente genérica para o anônimo (sem reason nem locked_until_epoch)
        return build_response(
            403,
            {"message": _GENERIC_CLAIM_DENIED_MSG},
            event,
            extra_headers=_NO_STORE_HEADERS,
        )

    if claim_signal["valid_code_during_lock"]:
        _log(
            "WARN",
            "demo_pass_bruteforce_signal",
            reason="valid_code_during_lock",
            ip_hash=_hash_ip(source_ip),
        )

    developer_claims = {
        "is_demo": True,
        "demo_sid": new_session_id,
        "demo_device_id": device_id,
    }
    try:
        raw_custom_token = fb_auth.create_custom_token(demo_uid, developer_claims=developer_claims)
        custom_token_str = (
            raw_custom_token.decode("utf-8")
            if isinstance(raw_custom_token, (bytes, bytearray))
            else str(raw_custom_token)
        )
    except Exception as tok_err:
        _log("ERROR", "demo_custom_token_creation_failed", error_type=type(tok_err).__name__)
        _rollback_demo_claim_on_token_error(
            db=db,
            device_ref=device_ref,
            demo_auth_ref=demo_auth_ref,
            demo_view_ref=demo_view_ref,
            expected_session_id=new_session_id,
        )
        return build_response(
            503,
            {"message": "Falha temporária ao emitir sessão de teste. Tente novamente."},
            event,
            extra_headers=_NO_STORE_HEADERS,
        )

    _sync_demo_user_profile_after_claim(db, demo_uid, device_id)

    _log(
        "INFO",
        "demo_pass_claimed_custom_token_issued",
        demo_uid=demo_uid,
        demo_sid_prefix=_safe_demo_sid_prefix(new_session_id),
        expires_epoch=aux_val,
    )

    return build_response(
        200,
        {
            "ok": True,
            "message": "Passe temporário validado com sucesso.",
            "custom_token": custom_token_str,
            "demo_session_id": new_session_id,
            "expires_epoch": aux_val,
            "device_id": device_id,
        },
        event,
        extra_headers=_NO_STORE_HEADERS,
    )


class _OtaPublishRejected(ValueError):
    """v5.33.0: recusa controlada da publicação OTA, com motivo estável para o CloudShell."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _handle_internal_publish_ota_release(event: dict[str, Any]) -> dict[str, Any]:
    """
    Ação administrativa invocada diretamente via AWS CloudShell (`aws lambda invoke`)
    após o upload de um novo `firmware.bin` para o Amazon S3.
    """
    raw_version = str(event.get("version") or "").strip()
    release_notes = str(
        event.get("release_notes")
        or f"Firmware v{raw_version.lstrip('vV')} verificado com SHA-256 no Amazon S3."
    ).strip()[:280]
    target_device_id = str(event.get("device_id") or "").strip()

    # v5.33.0 (Fase 3C item 5): publicação sempre para UMA estação explícita.
    if not target_device_id or target_device_id.lower() == "all":
        raise _OtaPublishRejected(
            "device_id_required",
            "Informe o device_id da estação; publicação para todas foi desativada.",
        )
    if not DEVICE_ID_RE.match(target_device_id):
        raise _OtaPublishRejected("device_id_invalid", "device_id em formato inválido.")

    ota_info = _resolve_ota_artifact(
        version=raw_version,
        s3_key_override=event.get("s3_key"),
        sha256_override=event.get("sha256"),
    )

    db = _get_firestore()
    if db is None:
        raise RuntimeError("Firestore indisponível na Lambda para publicar release OTA.")

    new_ver_tuple = _parse_semver_strict(ota_info["version"])
    if new_ver_tuple is None:
        raise ValueError("Versão inválida para publicação OTA.")

    target_snaps: List[Tuple[Any, Optional[dict[str, Any]]]] = []
    doc_ref = db.collection("devices").document(target_device_id)
    snap = doc_ref.get()
    if not snap.exists:
        raise _OtaPublishRejected("device_not_found", "Estação não encontrada em devices/.")
    dev_data = snap.to_dict() or {}
    if not str(dev_data.get("owner_uid") or "").strip():
        raise _OtaPublishRejected("device_without_owner", "Estação sem titular (owner_uid).")
    target_snaps.append((doc_ref, dev_data))

    # Versões imutáveis: bloqueia downgrade de release e reescrita com SHA diferente
    for _, dev_dict in target_snaps:
        if not isinstance(dev_dict, dict):
            continue
        existing_avail = dev_dict.get("available_ota")
        if not isinstance(existing_avail, dict) or not existing_avail.get("version"):
            continue
        existing_tuple = _parse_semver_strict(existing_avail.get("version"))
        if existing_tuple is None:
            continue
        if new_ver_tuple < existing_tuple:
            raise ValueError(
                f"Não é permitido publicar versão menor (v{ota_info['version']}) que a release atual (v{existing_avail.get('version')})."
            )
        if new_ver_tuple == existing_tuple:
            existing_sha = str(existing_avail.get("sha256") or "").strip().lower()
            if existing_sha != ota_info["sha256"]:
                raise ValueError(
                    f"A versão v{ota_info['version']} já foi publicada com outro hash SHA-256; gere uma versão nova."
                )

    now_server = firestore.SERVER_TIMESTAMP
    is_signed = bool(ota_info.get("sig") and ota_info.get("sig_alg"))
    available_ota_map = {
        "version": ota_info["version"],
        "s3_key": ota_info["s3_key"],
        "sha256": ota_info["sha256"],
        "file_size": ota_info["file_size"],
        "sig_alg": ota_info.get("sig_alg") or "",
        "signed": is_signed,
        "release_notes": release_notes,
        "released_at": now_server,
        "updated_at": now_server,
    }
    demo_available_ota_map = {
        "version": ota_info["version"],
        "file_size": ota_info["file_size"],
        "sig_alg": ota_info.get("sig_alg") or "",
        "signed": is_signed,
        "release_notes": release_notes,
        "released_at": now_server,
    }

    updated_devices: List[str] = []
    for doc_ref, _ in target_snaps:
        doc_ref.set({"available_ota": available_ota_map, "updated_at": now_server}, merge=True)
        demo_view_ref = doc_ref.collection("demo_view").document("current")
        if demo_view_ref.get().exists:
            demo_view_ref.set(
                {"available_ota": demo_available_ota_map, "updated_at": now_server},
                merge=True,
            )
        updated_devices.append(doc_ref.id)

    _log(
        "INFO",
        "ota_release_published_to_firestore",
        version=ota_info["version"],
        sha256_prefix=ota_info["sha256"][:12],
        sig_len=len(ota_info.get("sig") or ""),
        sig_alg=ota_info.get("sig_alg") or None,
        file_size=ota_info["file_size"],
        updated_devices=updated_devices,
    )

    return {
        "statusCode": 200,
        "ok": True,
        "message": f"Release OTA v{ota_info['version']} publicada com sucesso no Firestore!",
        "version": ota_info["version"],
        "sha256": ota_info["sha256"],
        "file_size": ota_info["file_size"],
        "s3_key": ota_info["s3_key"],
        "updated_devices": updated_devices,
    }


def _fetch_owner_device_available_ota(
    device_id: str, user_id: Optional[str]
) -> Tuple[str, Optional[dict[str, Any]]]:
    """
    Verifica propriedade estrita (`owner_uid == user_id`) e lê `available_ota` do
    Firestore como fonte única da release OTA para `POST /command`.
    Retorna `(status, available_ota)` onde status é "ok", "forbidden" ou "unavailable".
    """
    if ENFORCE_DEVICE_OWNERSHIP and not user_id:
        return ("forbidden", None)

    db = _get_firestore()
    if db is None:
        return ("unavailable", None)

    try:
        snap = db.collection("devices").document(device_id).get()
        if not snap.exists:
            return ("forbidden", None)
        data = snap.to_dict() or {}
        if ENFORCE_DEVICE_OWNERSHIP:
            owner = data.get("owner_uid") or data.get("ownerUid")
            if not (isinstance(owner, str) and owner == user_id):
                return ("forbidden", None)
        avail = data.get("available_ota")
        return ("ok", avail if isinstance(avail, dict) else None)
    except Exception as e:
        _log("ERROR", "ota_precheck_firestore_error", device_id=device_id, error_type=type(e).__name__)
        return ("unavailable", None)


def _precheck_device_ownership_for_ota(device_id: str, user_id: Optional[str]) -> bool:
    """Compatibilidade: verifica se o chamador é proprietário da estação para OTA."""
    status, _ = _fetch_owner_device_available_ota(device_id, user_id)
    return status == "ok"


def _is_valve_lock_still_active(state: dict[str, Any], now_utc: datetime.datetime) -> bool:
    """Invólucro: o código está em `sendcommand/comandos.py`; aqui entram a configuração e as dependências."""
    return _comandos._is_valve_lock_still_active(
        state, now_utc,
        COMMAND_TTL_SECONDS=COMMAND_TTL_SECONDS, MAX_DURATION_SECONDS=MAX_DURATION_SECONDS,
        STALE_LOCK_GRACE_SEC=STALE_LOCK_GRACE_SEC,
    )




def _ota_station_not_ready(
    device_data: dict[str, Any], conn_map: dict[str, Any], now_epoch: int
) -> Optional[Tuple[str, int]]:
    """Invólucro: o código está em `sendcommand/ota.py`; aqui entram a configuração e as dependências."""
    return _ota._ota_station_not_ready(
        device_data, conn_map, now_epoch,
        OTA_READY_BIRTH_GRACE_SEC=OTA_READY_BIRTH_GRACE_SEC,
        OTA_READY_MIN_UPTIME_SEC=OTA_READY_MIN_UPTIME_SEC, _epoch_of=_epoch_of,
    )


def _is_ota_lock_still_active(ota_status: dict[str, Any], now_epoch: int) -> bool:
    """Invólucro: o código está em `sendcommand/ota.py`; aqui entram a configuração e as dependências."""
    return _ota._is_ota_lock_still_active(
        ota_status, now_epoch,
        OTA_LOCK_TTL_SECONDS=OTA_LOCK_TTL_SECONDS,
        OTA_DOWNLOAD_LOCK_SECONDS=OTA_DOWNLOAD_LOCK_SECONDS,
    )


def _has_idempotency_metadata_conflict(
    action: str,
    existing_cmd: dict[str, Any],
    config_metadata: Optional[dict[str, Any]],
    ota_metadata: Optional[dict[str, Any]],
) -> Optional[str]:
    """Invólucro: o código está em `sendcommand/comandos.py`; aqui entram a configuração e as dependências."""
    return _comandos._has_idempotency_metadata_conflict(
        action, existing_cmd, config_metadata, ota_metadata,
        CONFIG_METADATA_KEYS=CONFIG_METADATA_KEYS,
    )


def _execute_atomic_command_reservation(
    device_id: str,
    command_id: str,
    action: str,
    duration: int,
    origin: str,
    user_id: Optional[str],
    topics: dict[str, str],
    request_id: str,
    enforce_ownership: bool,
    ota_metadata: Optional[dict[str, Any]] = None,
    config_metadata: Optional[dict[str, Any]] = None,
    command_expires_epoch: Optional[int] = None,
    caller_demo_sid: str = "",
    caller_demo_device_id: str = "",
    caller_is_demo_jwt: bool = False,
) -> Tuple[str, Optional[str], Optional[str], int, int, Optional[int]]:
    """
    Executa Transação Atômica ACID no Firestore (`@gcf_firestore.transactional`):
      1. Valida propriedade do Titular ou sessão ativa Demo em `private/demo_auth`;
      2. Verifica autoria de comandos existentes (`_is_same_command_author`, A1d) antes
         de qualquer checagem de idempotência/parâmetros;
      3. Aplica limites físicos/cota da Demo (`_evaluate_demo_on_limits`, A2) para
         comandos ON novos (OFF é sempre permitido e não consome cota);
      4. Reserva travas de válvula/OTA, espelha `demo_view/current` e grava cota Demo
         em `private/demo_auth` somente no outcome `"created"`.
    """
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    now_epoch = int(time.time())
    default_expires_epoch = command_expires_epoch or (now_epoch + COMMAND_TTL_SECONDS)

    db = _get_firestore()
    if db is None:
        # v5.48.0 (ERR-CLASS-01): sem o Firestore não dá para conferir a posse. Isso é "indisponível"
        # (503, tente de novo), não "sem permissão" (403), também para DESLIGAR e `config`.
        if action in ("on", "ota") or enforce_ownership:
            return ("unavailable", "firestore_unavailable", None, now_epoch, default_expires_epoch, None)
        return ("proceed", None, None, now_epoch, default_expires_epoch, None)

    now_server = firestore.SERVER_TIMESTAMP

    device_ref = db.collection("devices").document(device_id)
    cmd_ref = device_ref.collection("commands").document(command_id)
    demo_auth_ref = device_ref.collection("private").document("demo_auth")
    demo_view_ref = device_ref.collection("demo_view").document("current")

    requested_by_obj = _build_requested_by(
        user_id=user_id,
        is_demo=caller_is_demo_jwt,
        demo_sid=caller_demo_sid,
    )

    doc_data: dict[str, Any] = {
        "device_id": device_id,
        "command_id": command_id,
        "origin": origin,
        "requested_action": action,
        "requested_duration": duration,
        "action": action,
        "duration": duration,
        "status": "pending",
        "last_status": "pending",
        "created_at": now_server,
        "created_epoch": now_epoch,
        "updated_at": now_server,
        "requested_by": requested_by_obj,
        "mqtt": {"topic": topics["command_topic"], "qos": 1},
        "request": {"request_id": request_id},
        "ota": ota_metadata if ota_metadata else None,
        "config": config_metadata if config_metadata else None,
        "schema_version": 2,
        "on_expires_epoch": default_expires_epoch if action == "on" else None,
        "valve_reservation_schema": 1 if action == "on" and duration > 0 else None,
    }
    doc_data = {k: v for k, v in doc_data.items() if v is not None}

    @gcf_firestore.transactional
    def _tx_body(transaction: Any) -> Tuple[str, Optional[str], Optional[str], int, int, Optional[int]]:
        # AGROSMART_LEITURA_EM_LOTE (v5.36.0): 1 ida ao Firestore em vez de 4 (trava mais curta).
        _agro_refs = [device_ref, cmd_ref, demo_view_ref]
        if caller_is_demo_jwt:
            _agro_refs.append(demo_auth_ref)
        _agro_snaps = {_s.reference.path: _s for _s in transaction.get_all(_agro_refs) if _s is not None}
        device_snap = _agro_snaps.get(device_ref.path)
        cmd_snap = _agro_snaps.get(cmd_ref.path)
        demo_view_snap = _agro_snaps.get(demo_view_ref.path)
        demo_auth_snap = _agro_snaps.get(demo_auth_ref.path) if caller_is_demo_jwt else None
        if device_snap is None:
            device_snap = device_ref.get(transaction=transaction)
        if cmd_snap is None:
            cmd_snap = cmd_ref.get(transaction=transaction)
        if demo_view_snap is None:
            demo_view_snap = demo_view_ref.get(transaction=transaction)
        if caller_is_demo_jwt and demo_auth_snap is None:
            demo_auth_snap = demo_auth_ref.get(transaction=transaction)

        if not device_snap.exists:
            return ("forbidden", "device_not_found", None, now_epoch, default_expires_epoch, None)

        device_data = device_snap.to_dict() or {}
        demo_auth_data = (
            (demo_auth_snap.to_dict() or {})
            if (demo_auth_snap is not None and demo_auth_snap.exists)
            else {}
        )
        owner = device_data.get("owner_uid") or device_data.get("ownerUid")
        conn_map = device_data.get("connection") or {}
        current_fw = conn_map.get("fw")
        current_boot_id = str(conn_map.get("boot_id") or "").strip() or None
        state = device_data.get("state") or {}
        ota_status = device_data.get("ota_status") or {}

        # 1. Validação Zero-Trust Unificada (Titular ou Demo validada em private/demo_auth)
        if enforce_ownership:
            is_owner = isinstance(owner, str) and owner == user_id and not caller_is_demo_jwt
            if not is_owner:
                if not user_id or not caller_is_demo_jwt:
                    return ("forbidden", "owner_mismatch", None, now_epoch, default_expires_epoch, None)

                if action not in DEMO_ALLOWED_ACTIONS:
                    return ("forbidden", "demo_action_not_allowed", None, now_epoch, default_expires_epoch, None)

                if not caller_demo_device_id or caller_demo_device_id != device_id:
                    return ("forbidden", "demo_session_mismatch", None, now_epoch, default_expires_epoch, None)

                if demo_auth_snap is None or not demo_auth_snap.exists:
                    return ("forbidden", "demo_session_mismatch", None, now_epoch, default_expires_epoch, None)

                demo_exp = _safe_nonneg_int(demo_auth_data.get("expires_epoch"), 0)
                if demo_exp <= 0 or now_epoch >= demo_exp:
                    return ("forbidden", "demo_pass_expired", None, now_epoch, default_expires_epoch, None)

                expected_sid = str(demo_auth_data.get("session_id") or "").strip()
                if (
                    not expected_sid
                    or demo_auth_data.get("pass_claimed") is not True
                    or not caller_demo_sid
                    or not hmac.compare_digest(expected_sid, caller_demo_sid)
                ):
                    return ("forbidden", "demo_session_mismatch", None, now_epoch, default_expires_epoch, None)

        # 2. Verificação de Autoria (A1d), Idempotência e Imutabilidade Completa do Comando
        is_retry = False
        new_retry_count = 0
        existing_cmd: dict[str, Any] = {}
        effective_issued_at = now_epoch
        effective_expires_at = default_expires_epoch

        if cmd_snap.exists:
            existing_cmd = cmd_snap.to_dict() or {}

            # Checagem de autoria ANTES de qualquer inspeção de status/parâmetros (A1d)
            if not _is_same_command_author(
                existing_cmd=existing_cmd,
                caller_uid=user_id,
                caller_is_demo=caller_is_demo_jwt,
                caller_demo_sid=caller_demo_sid,
            ):
                return ("conflict_foreign", None, None, now_epoch, default_expires_epoch, None)

            existing_action = str(
                existing_cmd.get("requested_action") or existing_cmd.get("action") or ""
            ).strip().lower()
            existing_duration = int(
                existing_cmd.get("requested_duration")
                if existing_cmd.get("requested_duration") is not None
                else (existing_cmd.get("duration") or 0)
            )

            if existing_action and (existing_action != action or existing_duration != duration):
                return (
                    "conflict_params",
                    f"{existing_action}:{existing_duration}",
                    None,
                    now_epoch,
                    default_expires_epoch,
                    None,
                )

            meta_conflict = _has_idempotency_metadata_conflict(
                action=action,
                existing_cmd=existing_cmd,
                config_metadata=config_metadata,
                ota_metadata=ota_metadata,
            )
            if meta_conflict:
                return ("conflict_params", meta_conflict, None, now_epoch, default_expires_epoch, None)

            existing_status = str(
                existing_cmd.get("last_status") or existing_cmd.get("status") or ""
            ).strip().lower()
            created_epoch = int(existing_cmd.get("created_epoch") or 0)
            age_sec = (now_epoch - created_epoch) if created_epoch > 0 else 999

            if existing_cmd.get("reservation_released_by_off_id"):
                return ("idempotent", existing_status, None, now_epoch, default_expires_epoch, None)

            if existing_status == "publish_failed" or (
                existing_status == "pending" and age_sec >= PENDING_RETRY_AFTER_SEC
            ):
                is_retry = True
                new_retry_count = int(existing_cmd.get("retry_count") or 0) + 1
                prior_on_exp = int(existing_cmd.get("on_expires_epoch") or 0)
                if action == "on":
                    # v5.47.0 (CMD-RETRY-EXP-01, TA-36): o reenvio de um LIGAR só vale dentro da validade
                    # ORIGINAL. Vencida (ou desconhecida: documento antigo sem emissão), responde `expired`
                    # sem publicar e sem renovar: uma intenção de minutos atrás nunca vira rega agora.
                    # DESLIGAR, config e OTA seguem a regra antiga (o OFF continua sempre aceito).
                    if prior_on_exp <= 0 and created_epoch > 0:
                        prior_on_exp = created_epoch + COMMAND_TTL_ON_SECONDS
                    if created_epoch <= 0 or prior_on_exp <= now_epoch:
                        return ("expired", existing_status, None, now_epoch, default_expires_epoch, None)
                if created_epoch > 0 and prior_on_exp > now_epoch:
                    effective_issued_at = created_epoch
                    effective_expires_at = prior_on_exp
            else:
                return ("idempotent", existing_status, None, now_epoch, default_expires_epoch, None)

        valve_locked = _is_valve_lock_still_active(state, now_utc)
        ota_locked = _is_ota_lock_still_active(ota_status, now_epoch)

        same_valve_holder = str(state.get("current_command_id") or "") == command_id
        same_ota_holder = str(ota_status.get("last_command_id") or "") == command_id

        # 3. Anti-Downgrade e Proteção de Segurança Física/Concorrência para OTA (Fase 3)
        if action == "ota":
            target_ver = (ota_metadata or {}).get("target_version")
            current_tuple = _parse_semver_strict(current_fw)
            target_tuple = _parse_semver_strict(target_ver)
            if current_tuple is None:
                return ("rejected", "ota_current_version_unknown", None, effective_issued_at, effective_expires_at, None)
            if target_tuple is None:
                return ("rejected", "ota_invalid_target_version", None, effective_issued_at, effective_expires_at, None)
            if target_tuple == current_tuple:
                return ("rejected", "ota_same_version", None, effective_issued_at, effective_expires_at, None)
            if target_tuple < current_tuple:
                return ("rejected", "ota_downgrade_blocked", None, effective_issued_at, effective_expires_at, None)
            # v5.39.0: estação pronta (online e estável); senão o pedido pode se perder no reinício
            not_ready = _ota_station_not_ready(device_data, conn_map, now_epoch)
            if not_ready is not None:
                return ("rejected", f"{not_ready[0]}:{not_ready[1]}", None, effective_issued_at, effective_expires_at, None)

            if valve_locked:
                locked_origin = str(state.get("valve_origin") or "manual")
                return ("locked", f"valve_open:{locked_origin}", None, effective_issued_at, effective_expires_at, None)
            if ota_locked and not same_ota_holder:
                active_ota_cmd = str(ota_status.get("last_command_id") or "ota")
                return ("locked", f"ota_in_progress:{active_ota_cmd}", None, effective_issued_at, effective_expires_at, None)
            ota_reservation_doc: dict[str, Any] = {
                "in_progress": True,
                "awaiting_reboot": False,
                "last_command_id": command_id,
                "status": "pending",
                "reason": None,
                "error": None,
                "target_version": target_ver,
                "previous_version": current_fw,
                "sha256": (ota_metadata or {}).get("sha256"),
                "file_size": (ota_metadata or {}).get("file_size"),
                "started_epoch": effective_issued_at,
                "expires_epoch": now_epoch + OTA_LOCK_TTL_SECONDS,
                "updated_at": now_server,
            }
            if current_boot_id:
                ota_reservation_doc["origin_boot_id"] = current_boot_id

            transaction.set(device_ref, {"ota_status": ota_reservation_doc}, merge=True)
            if demo_view_snap.exists:
                transaction.set(
                    demo_view_ref,
                    {
                        "ota_status": {
                            "in_progress": True,
                            "awaiting_reboot": False,
                            "status": "pending",
                            "target_version": target_ver,
                            "previous_version": current_fw,
                            "reason": None,
                            "updated_at": now_server,
                        },
                        "updated_at": now_server,
                    },
                    merge=True,
                )

        # 4. Limites Demo (A2) e Reserva Atômica de State Lock para comandos ON
        if action == "on" and duration > 0:
            # v5.47.0 (CMD-ON-OFFLINE-01): estação offline não recebe LIGAR novo (o broker guardaria o
            # pedido e a válvula abriria quando ela voltasse). DESLIGAR nunca passa por aqui.
            if ON_REQUIRES_ONLINE and not is_retry and _station_is_offline(device_data, conn_map):
                return ("station_offline", "station_offline", None, effective_issued_at, effective_expires_at, 30)

            if caller_is_demo_jwt and not is_retry:
                demo_ok, limit_reason, limit_retry_after = _evaluate_demo_on_limits(
                    demo_auth_data, duration, now_epoch
                )
                if not demo_ok:
                    resolved_reason = limit_reason or "demo_duration_limit"
                    return (
                        resolved_reason,
                        resolved_reason,
                        None,
                        effective_issued_at,
                        effective_expires_at,
                        limit_retry_after,
                    )

            if ota_locked:
                return ("locked", "ota_in_progress", None, effective_issued_at, effective_expires_at, None)

            if same_valve_holder and state.get("valve_open") is True:
                return ("idempotent", "started", None, effective_issued_at, effective_expires_at, None)

            if valve_locked and not (same_valve_holder and is_retry):
                locked_origin = str(state.get("valve_origin") or "manual")
                return ("locked", locked_origin, None, effective_issued_at, effective_expires_at, None)

            # v5.37.0 (E1): limite anti-rajada por estação (titular e Demo). OFF nunca passa aqui.
            device_guard_update: Optional[dict[str, Any]] = None
            if not is_retry and DEVICE_ON_BURST > 0:
                guard_ok, guard_retry, device_guard_update = _evaluate_device_on_bucket(
                    device_data.get("cmd_guard"), int(time.time() * 1000)
                )
                if not guard_ok:
                    return (
                        "device_rate_limited",
                        "device_rate_limited",
                        None,
                        effective_issued_at,
                        effective_expires_at,
                        guard_retry,
                    )

            reservation_deadline = (
                effective_expires_at + duration + STALE_LOCK_GRACE_SEC
            )
            new_state_map = {
                "valve_open": False,
                "valve_pending": True,
                "reservation_expires_epoch": reservation_deadline,
                "valve_origin": origin,
                "current_command_id": command_id,
                "reserved_epoch": effective_issued_at,
                "reserved_at": (
                    state.get("reserved_at")
                    if (same_valve_holder and is_retry and state.get("reserved_at") is not None)
                    else now_server
                ),
                "valve_started_at": None,
                "valve_ends_at": None,
                "confirmation_source": None,
                "execution_evidence": "awaiting_started_ack",
                "reconciled_command_id": None,
            }
            _agro_device_update: dict[str, Any] = {"state": new_state_map}
            if device_guard_update is not None:
                _agro_device_update["cmd_guard"] = device_guard_update
            transaction.set(device_ref, _agro_device_update, merge=True)
            if demo_view_snap.exists:
                transaction.set(
                    demo_view_ref,
                    {"state": new_state_map, "updated_at": now_server},
                    merge=True,
                )

            # Atualiza cota Demo em `private/demo_auth` SOMENTE para comando novo (`created`)
            if caller_is_demo_jwt and not is_retry:
                prev_used = _safe_nonneg_int(demo_auth_data.get("demo_on_seconds_used"), 0)
                transaction.set(
                    demo_auth_ref,
                    {
                        "demo_on_seconds_used": prev_used + duration,
                        "demo_last_on_epoch": now_epoch,
                        "updated_at": now_server,
                    },
                    merge=True,
                )

        # 5. Vinculação do OFF à reserva pendente ou ativa atual (OFF Demo sempre permitido)
        off_context: dict[str, Any] = {}
        cancel_target_id: Optional[str] = None
        if action == "off":
            active_or_pending_id = state.get("current_command_id")
            if (
                isinstance(active_or_pending_id, str)
                and active_or_pending_id
                and active_or_pending_id != command_id
                and (state.get("valve_pending") is True or state.get("valve_open") is True)
            ):
                cancel_target_id = active_or_pending_id

            if state.get("valve_pending") is True:
                target_id = state.get("current_command_id")
                reserved_at = state.get("reserved_at")
                if (
                    isinstance(target_id, str)
                    and target_id
                    and isinstance(reserved_at, datetime.datetime)
                    and not existing_cmd.get("off_pending_target")
                ):
                    off_context["off_pending_target"] = {
                        "command_id": target_id,
                        "reserved_at": reserved_at,
                    }

        # 6. Criação ou Atualização Atômica do Documento do Comando
        if is_retry:
            transaction.set(
                cmd_ref,
                {
                    "status": "pending",
                    "last_status": "pending",
                    "updated_at": now_server,
                    "retry_count": new_retry_count,
                    **({"on_expires_epoch": effective_expires_at} if action == "on" else {}),
                    **off_context,
                    "valve_reservation_schema": 1 if action == "on" and duration > 0 else None,
                },
                merge=True,
            )
            return ("proceed", "retried", cancel_target_id, effective_issued_at, effective_expires_at, None)

        transaction.set(cmd_ref, {**doc_data, **off_context})
        return ("proceed", "created", cancel_target_id, effective_issued_at, effective_expires_at, None)

    transaction = db.transaction()
    return _tx_body(transaction)


def _firestore_mark_publish_failed_and_rollback_lock(
    device_id: str, command_id: str, action: str, message: str, *, publish_rejected: bool = False
) -> None:
    """
    Registra falha de publicação sem sobrescrever um ACK já processado.
    Nota de segurança (A2c): a cota `demo_on_seconds_used` não é devolvida em
    `publish_failed` (decisão conservadora).

    v5.48.0 (CMD-PUBFAIL-LOCK-01): com `publish_rejected=True` (a AWS recusou o pedido: o comando com
    certeza não saiu da nuvem) a reserva da válvula deste comando é solta na hora. Entrega incerta
    (tempo esgotado, erro interno) mantém a reserva, como antes.
    """
    db = _get_firestore()
    if db is None:
        return
    now_server = firestore.SERVER_TIMESTAMP if FIREBASE_AVAILABLE else None
    device_ref = db.collection("devices").document(device_id)
    cmd_ref = device_ref.collection("commands").document(command_id)
    demo_view_ref = device_ref.collection("demo_view").document("current")

    @gcf_firestore.transactional
    def _tx_rollback(transaction: Any) -> None:
        cmd_snap = cmd_ref.get(transaction=transaction)
        snap = device_ref.get(transaction=transaction)
        demo_view_snap = demo_view_ref.get(transaction=transaction)

        command = (cmd_snap.to_dict() or {}) if cmd_snap.exists else {}
        if command.get("last_status", command.get("status")) != "pending":
            return

        transaction.set(
            cmd_ref,
            {
                "status": "publish_failed",
                "last_status": "publish_failed",
                "updated_at": now_server,
                "error": {"type": "iot_publish_error", "message": str(message)[:500]},
            },
            merge=True,
        )
        if not snap.exists:
            return

        dev_dict = snap.to_dict() or {}
        if action == "on":
            state = dev_dict.get("state") or {}
            cleared_state = None
            if (
                publish_rejected
                and state.get("current_command_id") == command_id
                and state.get("valve_open") is not True
            ):
                cleared_state = {
                    "valve_open": False,
                    "valve_pending": False,
                    "reservation_expires_epoch": 0,
                    "reserved_epoch": 0,
                    "valve_origin": None,
                    "current_command_id": None,
                    "valve_ends_at": now_server,
                    "confirmation_source": "publish_rejected",
                    "execution_evidence": "not_published",
                }
            elif state.get("current_command_id") == command_id and state.get("valve_pending") is not True:
                cleared_state = {
                    "valve_open": False,
                    "valve_origin": None,
                    "current_command_id": None,
                    "reserved_epoch": 0,
                    "valve_ends_at": now_server,
                }
            if cleared_state is not None:
                transaction.set(device_ref, {"state": cleared_state}, merge=True)
                if demo_view_snap.exists:
                    transaction.set(
                        demo_view_ref,
                        {"state": cleared_state, "updated_at": now_server},
                        merge=True,
                    )
        elif action == "ota":
            ota_st = dev_dict.get("ota_status") or {}
            if (
                ota_st.get("last_command_id") == command_id
                and str(ota_st.get("status") or "pending").strip().lower() == "pending"
            ):
                cleared_ota = {
                    "in_progress": False,
                    "awaiting_reboot": False,
                    "status": "publish_failed",
                    "updated_at": now_server,
                }
                transaction.set(device_ref, {"ota_status": cleared_ota}, merge=True)
                if demo_view_snap.exists:
                    transaction.set(
                        demo_view_ref,
                        {"ota_status": cleared_ota, "updated_at": now_server},
                        merge=True,
                    )

    try:
        tx = db.transaction()
        _tx_rollback(tx)
        _log("INFO", "lock_rolled_back_transactional", device_id=device_id, command_id=command_id,
             publish_rejected=bool(publish_rejected))
    except Exception as e:
        _log("WARN", "firestore_rollback_tx_error", device_id=device_id, command_id=command_id, error=str(e))


def _publish_to_iot_with_retry(topic: str, mqtt_json_str: str) -> float:
    """Publica o payload JSON no tópico MQTT do AWS IoT Core com QoS 1 e Backoff + Jitter."""
    t0_pub = time.perf_counter()
    try:
        iot_data.publish(topic=topic, qos=1, payload=mqtt_json_str)
    except ClientError as e:
        err_code = e.response.get("Error", {}).get("Code", "")
        if err_code in (
            "ThrottlingException",
            "InternalFailureException",
            "ServiceUnavailableException",
        ):
            backoff_sec = round(0.4 + random.random() * 0.4, 3)
            time.sleep(backoff_sec)
            iot_data.publish(topic=topic, qos=1, payload=mqtt_json_str)
        else:
            raise

    return round((time.perf_counter() - t0_pub) * 1000.0, 2)


# =====================================================================================
# VALIDAÇÃO DE ENTRADA E CONSTRUÇÃO DO PAYLOAD MQTT
# =====================================================================================
def validate_and_build_command(
    body: dict[str, Any],
    event: dict[str, Any],
    resolve_s3_immediately: bool = False,
    auth_details: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    """
    Valida todos os campos de entrada do comando, bloqueia prefixos reservados no
    `command_id` do cliente (A1a), deriva `command_id` no servidor para sessões Demo
    (A1b) e constrói o payload de publicação MQTT.
    """
    if not isinstance(body, dict):
        raise ValueError("JSON inválido")

    device_id = body.get("device_id")
    action = body.get("action")
    duration_raw = body.get("duration", 0)

    headers = _get_headers(event)
    idempotency_key = headers.get("idempotency-key") or headers.get("x-idempotency-key")
    raw_body_command_id = body.get("command_id")

    if isinstance(idempotency_key, str) and len(idempotency_key) > MAX_IDEMPOTENCY_KEY_LEN:
        raise ValueError(
            f"Idempotency-Key excede o tamanho máximo ({MAX_IDEMPOTENCY_KEY_LEN} caracteres)"
        )

    if not isinstance(device_id, str) or not device_id.strip():
        raise ValueError("device_id é obrigatório")
    device_id = device_id.strip()

    if not DEVICE_ID_RE.match(device_id):
        raise ValueError("device_id inválido")

    _current_device_id.set(device_id)

    if not isinstance(action, str) or not action.strip():
        raise ValueError("action é obrigatório")
    action = action.strip().lower()

    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"action inválido. Permitidos: {sorted(ALLOWED_ACTIONS)}")

    duration = parse_int(duration_raw, default=0)
    if duration < 0:
        raise ValueError("duration não pode ser negativo")
    if duration > MAX_DURATION_SECONDS:
        raise ValueError(f"duration acima do máximo permitido ({MAX_DURATION_SECONDS}s)")
    if action == "on" and duration < 1:
        raise ValueError("Para action='on', duration deve ser de pelo menos 1 segundo")
    if action in ("off", "ota", "config"):
        duration = 0

    origin = "manual"

    resolved_auth = auth_details if isinstance(auth_details, dict) else _extract_auth_details(event)
    is_demo_caller = resolved_auth.get("is_demo") == "true"
    caller_demo_sid = str(resolved_auth.get("demo_sid") or "").strip()

    clean_body_command_id: Optional[str] = None
    if isinstance(raw_body_command_id, str) and raw_body_command_id.strip():
        clean_body_command_id = raw_body_command_id.strip()
        if _has_reserved_client_cmd_prefix(clean_body_command_id):
            _log(
                "WARN",
                "command_id_reserved_prefix_rejected",
                is_demo=is_demo_caller,
                demo_sid_prefix=_safe_demo_sid_prefix(caller_demo_sid) if is_demo_caller else None,
                command_id_prefix=clean_body_command_id[:16],
            )
            raise ValueError("command_id usa prefixo reservado pelo servidor.")
        if not COMMAND_ID_RE.match(clean_body_command_id) or _is_firestore_reserved_id(clean_body_command_id):
            raise ValueError("command_id inválido (máximo de 47 caracteres alfanuméricos)")

    clean_idempotency_key = (
        idempotency_key.strip()
        if isinstance(idempotency_key, str) and idempotency_key.strip()
        else None
    )

    if is_demo_caller:
        if not caller_demo_sid:
            raise ValueError("Sessão de Usuário Teste sem identificador válido.")
        client_key = clean_body_command_id or clean_idempotency_key or uuid.uuid4().hex
        command_id = _derive_demo_command_id(caller_demo_sid, device_id, client_key)
    else:
        if clean_body_command_id is not None:
            command_id = clean_body_command_id
        elif clean_idempotency_key is not None:
            command_id = _command_id_from_idempotency_key(device_id, clean_idempotency_key)
        else:
            command_id = f"cmd-{uuid.uuid4().hex[:24]}"

    if not COMMAND_ID_RE.match(command_id) or _is_firestore_reserved_id(command_id):
        raise ValueError("command_id inválido (máximo de 47 caracteres alfanuméricos)")

    user_ctx = {"user_id": resolved_auth["user_id"]} if resolved_auth.get("user_id") else {}
    now_ts = int(time.time())

    payload: dict[str, Any] = {
        "device_id": device_id,
        "action": action,
        "duration": duration,
        "origin": origin,
        "command_id": command_id,
        "issued_at": now_ts,
        "expires_at": now_ts + (COMMAND_TTL_ON_SECONDS if action == "on" else COMMAND_TTL_SECONDS),
        **user_ctx,
    }

    if action == "config":
        has_any_cfg = False
        if "telemetry_interval_ms" in body and body["telemetry_interval_ms"] is not None:
            t_int = parse_int(body["telemetry_interval_ms"])
            if t_int < MIN_TELEMETRY_INTERVAL_MS or t_int > MAX_TELEMETRY_INTERVAL_MS:
                raise ValueError(
                    f"telemetry_interval_ms deve estar entre {MIN_TELEMETRY_INTERVAL_MS} (10s) e {MAX_TELEMETRY_INTERVAL_MS} (1h)"
                )
            payload["telemetry_interval_ms"] = t_int
            has_any_cfg = True

        dry_val = (
            parse_int(body["soil_raw_dry"])
            if ("soil_raw_dry" in body and body["soil_raw_dry"] is not None)
            else None
        )
        wet_val = (
            parse_int(body["soil_raw_wet"])
            if ("soil_raw_wet" in body and body["soil_raw_wet"] is not None)
            else None
        )

        if dry_val is not None or wet_val is not None:
            if dry_val is None or wet_val is None:
                raise ValueError("Informe ambos 'soil_raw_dry' e 'soil_raw_wet' para calibrar o solo")
            if (
                dry_val < SOIL_ADC_MIN_VALID
                or dry_val > SOIL_ADC_MAX_VALID
                or wet_val < SOIL_ADC_MIN_VALID
                or wet_val > SOIL_ADC_MAX_VALID
            ):
                raise ValueError(
                    f"Limites ADC devem estar entre {SOIL_ADC_MIN_VALID} e {SOIL_ADC_MAX_VALID}"
                )
            if (dry_val - wet_val) < SOIL_CALIB_MIN_DELTA:
                raise ValueError(
                    f"soil_raw_dry ({dry_val}) deve ser pelo menos {SOIL_CALIB_MIN_DELTA} unidades maior que soil_raw_wet ({wet_val})"
                )
            payload["soil_raw_dry"] = dry_val
            payload["soil_raw_wet"] = wet_val
            has_any_cfg = True

        # v5.38.0: display e botão da estação (não se misturam com sensores/intervalo).
        has_local_cfg = False
        raw_mode = body.get("display_mode")
        raw_minutes = body.get("display_minutes")
        raw_btn = body.get("btn_irrig_min")
        if raw_mode is not None:
            if not isinstance(raw_mode, str) or raw_mode.strip().lower() not in LOCAL_DISPLAY_MODES:
                raise ValueError("display_mode inválido. Use: on, off, default_on ou default_off")
            mode = raw_mode.strip().lower()
            payload["display_mode"] = mode
            if mode == "on":
                if raw_minutes is None or isinstance(raw_minutes, bool):
                    raise ValueError("Informe display_minutes (1 a 120) para ligar o display")
                minutes = parse_int(raw_minutes)
                if minutes < DISPLAY_MINUTES_MIN or minutes > DISPLAY_MINUTES_MAX:
                    raise ValueError("display_minutes deve estar entre 1 e 120")
                payload["display_minutes"] = minutes
            elif raw_minutes is not None:
                raise ValueError("display_minutes só vale com display_mode='on'")
            has_local_cfg = True
        elif raw_minutes is not None:
            raise ValueError("display_minutes exige display_mode='on'")
        if raw_btn is not None:
            if isinstance(raw_btn, bool):
                raise ValueError("btn_irrig_min deve ser um número de 1 a 15")
            btn_min = parse_int(raw_btn)
            if btn_min < BTN_IRRIG_MIN_MINUTES or btn_min > BTN_IRRIG_MAX_MINUTES:
                raise ValueError("btn_irrig_min deve estar entre 1 e 15 minutos")
            payload["btn_irrig_min"] = btn_min
            has_local_cfg = True
        if has_local_cfg and has_any_cfg:
            raise ValueError("Display/botão e sensores/intervalo vão em comandos separados")
        has_any_cfg = has_any_cfg or has_local_cfg

        if not has_any_cfg:
            raise ValueError("Informe ao menos um parâmetro de configuração para action='config'")

    if action == "ota":
        raw_version = body.get("version") or body.get("target_version")
        ota_syntax = _validate_ota_params_syntax(
            version=raw_version,
            s3_key_override=None,
            sha256_override=body.get("sha256"),
        )
        payload["version"] = ota_syntax["clean_ver"]
        payload["s3_key"] = ota_syntax["s3_key"]

        if resolve_s3_immediately:
            ota_info = _resolve_ota_artifact(
                version=raw_version,
                s3_key_override=None,
                sha256_override=body.get("sha256"),
            )
            payload["version"] = ota_info["version"]
            payload["ota_url"] = ota_info["ota_url"]
            payload["sha256"] = ota_info["sha256"]
            payload["file_size"] = ota_info["file_size"]
            payload["s3_key"] = ota_info["s3_key"]
            if ota_info.get("sig"):
                payload["sig"] = ota_info["sig"]
            if ota_info.get("sig_alg"):
                payload["sig_alg"] = ota_info["sig_alg"]

    return payload


# =====================================================================================
# HANDLER PRINCIPAL DA LAMBDA
# =====================================================================================
def lambda_handler(event: Any, context: Any) -> dict[str, Any]:
    """
    Orquestra:
      1. Chamadas internas do AWS CloudShell (`publish_ota_release`);
      2. Rota dedicada `POST /demo/claim` (sem Authorizer — exclusiva para `claim_demo_pass`);
      3. Resgate legado em `POST /command` controlado por `LEGACY_CLAIM_ON_COMMAND`;
      4. Geração e Revogação de Passe Demo exclusivas do Titular (`generate_demo_pass` / `revoke_demo_pass`);
      5. Requisições REST HTTP POST vindas do API Gateway (`/command`).
    """
    request_id = getattr(context, "aws_request_id", "n/a")
    _current_request_id.set(request_id)
    _request_start_ns.set(time.perf_counter_ns())
    _current_user_id.set(None)
    _current_device_id.set(None)

    # 1. Rota Administrativa Interna (invocada exclusivamente via IAM / AWS CloudShell)
    if (
        isinstance(event, dict)
        and "requestContext" not in event
        and "httpMethod" not in event
        and "resource" not in event
        and event.get("admin_action") == "publish_ota_release"
    ):
        try:
            return _handle_internal_publish_ota_release(event)
        except _OtaPublishRejected as e:
            _log("WARN", "publish_ota_release_rejected", reason=e.reason, error=str(e))
            return {
                "statusCode": 400,
                "ok": False,
                "error": "Falha ao publicar release OTA.",
                "reason": e.reason,
            }
        except Exception as e:
            _log("ERROR", "publish_ota_release_failed", error=str(e))
            return {"statusCode": 400, "ok": False, "error": "Falha ao publicar release OTA."}

    method = _get_http_method(event)
    is_demo_claim_route = _is_demo_claim_route(event)

    if method.upper() == "OPTIONS":
        if is_demo_claim_route:
            return {
                "statusCode": 204,
                "headers": _build_cors_headers(event),
                "body": "",
            }
        return build_response(200, {"ok": True}, event)

    try:
        body = parse_json_body(event)
        raw_action = str(body.get("action") or "").strip().lower()

        # 2. Rota Dedicada `POST /demo/claim` (Fase 1C — sem Authorizer; ignora Authorization)
        if is_demo_claim_route:
            # Fase 2C.2: App Check ANTES de qualquer acesso ao DynamoDB/Firestore
            appcheck = _verify_app_check_token(event)
            _log(
                "INFO" if appcheck.get("status") in ("valid", "off") else "WARN",
                "demo_claim_appcheck",
                mode=APPCHECK_MODE,
                status=appcheck.get("status"),
                reason=appcheck.get("reason"),
                app=appcheck.get("app"),
            )
            if APPCHECK_MODE == "enforce" and appcheck.get("status") != "valid":
                time.sleep(CLAIM_REJECTION_DELAY_SEC)
                return build_response(
                    401,
                    {
                        "message": "Não foi possível verificar o aplicativo. Recarregue a página e tente novamente.",
                        "reason": "app_check_failed",
                    },
                    event,
                    extra_headers=_NO_STORE_HEADERS,
                )
            if raw_action != "claim_demo_pass":
                return build_response(
                    400,
                    {"message": "Requisição inválida."},
                    event,
                    extra_headers=_NO_STORE_HEADERS,
                )
            return _handle_claim_demo_pass(body, event, ignore_auth_header=True)

        auth_details = _extract_auth_details(event)

        # 3. Fluxo Legado de Resgate de Passe em `POST /command` (controlado por LEGACY_CLAIM_ON_COMMAND)
        if raw_action == "claim_demo_pass" or auth_details.get("auth_mode") == "demo_pass_claim":
            if not LEGACY_CLAIM_ON_COMMAND:
                _log(
                    "WARN",
                    "demo_pass_claim_legacy_route_disabled",
                    ip_hash=_hash_ip(_extract_source_ip(event)),
                )
                time.sleep(CLAIM_REJECTION_DELAY_SEC)
                return build_response(
                    403,
                    {"message": _GENERIC_CLAIM_DENIED_MSG},
                    event,
                    extra_headers=_NO_STORE_HEADERS,
                )
            if raw_action != "claim_demo_pass" or auth_details.get("auth_mode") != "demo_pass_claim":
                return build_response(
                    403,
                    {"message": "Forbidden"},
                    event,
                    extra_headers=_NO_STORE_HEADERS,
                )
            return _handle_claim_demo_pass(body, event, ignore_auth_header=False)

        # 4. Fluxos Administrativos do Titular para Passes Demo (F1.4)
        if raw_action == "generate_demo_pass":
            return _handle_owner_generate_demo_pass(body, event, auth_details)

        if raw_action == "revoke_demo_pass":
            return _handle_owner_revoke_demo_pass(body, event, auth_details)

        caller_is_demo_jwt = auth_details.get("is_demo") == "true"
        caller_demo_sid = auth_details.get("demo_sid", "")

        if caller_is_demo_jwt and not caller_demo_sid:
            return build_response(
                403,
                {
                    "message": "Sessão Inválida: Este passe temporário foi encerrado ou substituído pelo administrador."
                },
                event,
            )

        payload = validate_and_build_command(
            body,
            event,
            resolve_s3_immediately=False,
            auth_details=auth_details,
        )

        device_id = payload["device_id"]
        topics = build_topics(device_id)
        topic = topics["command_topic"]
        action = payload["action"]
        user_id = payload.get("user_id")

        if (REQUIRE_AUTH or ENFORCE_DEVICE_OWNERSHIP) and not user_id:
            return build_response(401, {"message": "Unauthorized"}, event)

        # v5.40.0 (API-01 / API-04): limite por usuário e de ajustes por estação, ANTES de
        # qualquer leitura/escrita no Firestore ou publicação MQTT.
        if user_id:
            # Usuário Teste: a conta Demo é uma só; o limite vale por sessão (passe) de convidado.
            rate_subject = f"{user_id}:{caller_demo_sid}" if caller_is_demo_jwt else str(user_id)
            limited = _check_command_rate_limits(rate_subject, device_id, action, caller_is_demo_jwt)
            if limited is not None:
                limit_reason, retry_sec = limited
                _log(
                    "WARN",
                    limit_reason,
                    device_id=device_id,
                    action=action,
                    is_demo=caller_is_demo_jwt,
                    user_hash=_hash_rate_subject(rate_subject)[:8],
                    retry_after=retry_sec,
                )
                return build_response(
                    429,
                    {
                        "message": _rate_limited_message(limit_reason, retry_sec, caller_is_demo_jwt),
                        "reason": limit_reason,
                        "retry_after_sec": retry_sec,
                    },
                    event,
                    extra_headers={"Retry-After": str(retry_sec)},
                )

        ota_meta_for_firestore: Optional[dict[str, Any]] = None
        config_meta_for_firestore: Optional[dict[str, Any]] = None

        if action == "config":
            config_meta_for_firestore = {
                k: payload[k]
                for k in CONFIG_METADATA_KEYS
                if k in payload
            }

        if action == "ota":
            if caller_is_demo_jwt:
                return build_response(
                    403,
                    {
                        "message": "Modo Usuário Teste: Atualização OTA é exclusiva do administrador da estação."
                    },
                    event,
                )

            owner_ota_status, available_ota = _fetch_owner_device_available_ota(device_id, user_id)
            if owner_ota_status == "forbidden":
                return build_response(
                    403,
                    {
                        "message": "Modo Usuário Teste: Atualização OTA é exclusiva do administrador da estação."
                    },
                    event,
                )
            if owner_ota_status == "unavailable":
                return build_response(
                    503,
                    {"message": "Estação indisponível para validar a release OTA."},
                    event,
                )

            if "s3_key" in body and body.get("s3_key") is not None:
                return build_response(
                    400,
                    {"message": "Campo s3_key não é aceito."},
                    event,
                )

            if (
                not isinstance(available_ota, dict)
                or not available_ota.get("version")
                or not available_ota.get("sha256")
            ):
                return build_response(
                    409,
                    {"message": "Nenhuma release publicada para esta estação."},
                    event,
                )

            avail_ver_tuple = _parse_semver_strict(available_ota.get("version"))
            if avail_ver_tuple is None:
                return build_response(
                    409,
                    {"message": "Release publicada inválida para esta estação."},
                    event,
                )
            avail_ver = f"{avail_ver_tuple[0]}.{avail_ver_tuple[1]}.{avail_ver_tuple[2]}"
            avail_sha256 = str(available_ota.get("sha256") or "").strip().lower()

            if payload["version"] != avail_ver:
                return build_response(
                    409,
                    {"message": "Versão solicitada não corresponde à release publicada."},
                    event,
                )

            body_sha256 = str(body.get("sha256") or "").strip().lower()
            if body_sha256 and body_sha256 != avail_sha256:
                return build_response(
                    409,
                    {"message": "Integridade divergente da release publicada."},
                    event,
                )

            ota_info = _resolve_ota_artifact(
                version=avail_ver,
                s3_key_override=None,
                sha256_override=avail_sha256,
            )
            payload["version"] = ota_info["version"]
            payload["ota_url"] = ota_info["ota_url"]
            payload["sha256"] = ota_info["sha256"]
            payload["file_size"] = ota_info["file_size"]
            payload["s3_key"] = ota_info["s3_key"]
            if ota_info.get("sig"):
                payload["sig"] = ota_info["sig"]
            if ota_info.get("sig_alg"):
                payload["sig_alg"] = ota_info["sig_alg"]

            ota_preview_mqtt = {
                k: v for k, v in payload.items() if k not in ("s3_key", "user_id")
            }
            if len(json.dumps(ota_preview_mqtt, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_ESP32_OTA_MQTT_BYTES:
                return build_response(
                    400,
                    {"message": "Payload OTA excede o limite de tamanho aceito pelo firmware."},
                    event,
                )

            ota_meta_for_firestore = {
                "target_version": payload.get("version"),
                "s3_key": payload.get("s3_key"),
                "sha256": payload.get("sha256"),
                "file_size": payload.get("file_size"),
                "sig_alg": payload.get("sig_alg") or "",
                "signed": bool(payload.get("sig") and payload.get("sig_alg")),
            }

        try:
            (
                outcome,
                detail,
                cancel_target_id,
                effective_issued_at,
                effective_expires_at,
                limit_retry_after,
            ) = _execute_atomic_command_reservation(
                device_id=device_id,
                command_id=payload["command_id"],
                action=action,
                duration=payload["duration"],
                origin=payload.get("origin", "manual"),
                user_id=user_id,
                topics=topics,
                request_id=request_id,
                enforce_ownership=ENFORCE_DEVICE_OWNERSHIP,
                ota_metadata=ota_meta_for_firestore,
                config_metadata=config_meta_for_firestore,
                command_expires_epoch=payload["expires_at"],
                caller_demo_sid=caller_demo_sid,
                caller_demo_device_id=auth_details.get("demo_device_id", ""),
                caller_is_demo_jwt=caller_is_demo_jwt,
            )
        except Exception as reservation_exc:
            # v5.48.0 (ERR-CLASS-01): o Firestore falhou na transação da reserva. Nada foi publicado; a
            # resposta certa é "tente de novo" (503 + Retry-After), não 500. O reenvio com o mesmo
            # `command_id` é seguro (idempotência). Erro que não é do Firestore segue para o 500.
            if not _is_dependency_error(reservation_exc):
                raise
            _log(
                "ERROR",
                "command_reservation_dependency_error",
                command_id=payload["command_id"],
                action=action,
                error_code=_safe_error_code(reservation_exc),
            )
            return build_response(
                503,
                {
                    "message": "Serviço temporariamente indisponível. Tente de novo em instantes.",
                    "reason": "dependency_unavailable",
                    "retry_after_sec": DEPENDENCY_RETRY_AFTER_SEC,
                },
                event,
                extra_headers={"Retry-After": str(DEPENDENCY_RETRY_AFTER_SEC)},
            )

        payload["issued_at"] = effective_issued_at
        payload["expires_at"] = effective_expires_at

        mqtt_payload = {
            k: v for k, v in payload.items() if k not in ("s3_key", "user_id")
        }

        if outcome == "unavailable":
            # v5.48.0 (ERR-CLASS-01): mesma resposta para LIGAR, OTA, DESLIGAR e `config`, com Retry-After.
            return build_response(
                503,
                {
                    "message": "Estação indisponível para reservar o comando.",
                    "reason": "dependency_unavailable",
                    "retry_after_sec": DEPENDENCY_RETRY_AFTER_SEC,
                },
                event,
                extra_headers={"Retry-After": str(DEPENDENCY_RETRY_AFTER_SEC)},
            )

        if outcome == "forbidden":
            if detail == "demo_action_not_allowed":
                return build_response(
                    403,
                    {
                        "message": "Modo Usuário Teste: Apenas acionamento e parada da válvula (on/off) são permitidos."
                    },
                    event,
                )
            if detail == "demo_pass_expired":
                return build_response(
                    403,
                    {
                        "message": "Sessão Expirada: O tempo do seu Passe Temporário de Usuário Teste encerrou."
                    },
                    event,
                )
            if detail == "demo_session_mismatch":
                return build_response(
                    403,
                    {
                        "message": "Sessão Inválida: Este passe temporário foi encerrado ou substituído pelo administrador."
                    },
                    event,
                )
            return build_response(403, {"message": "Forbidden"}, event)

        if outcome == "conflict_foreign":
            _log(
                "WARN",
                "command_id_foreign_author_conflict",
                command_id=payload["command_id"],
                is_demo=caller_is_demo_jwt,
                demo_sid_prefix=_safe_demo_sid_prefix(caller_demo_sid) if caller_is_demo_jwt else None,
            )
            return build_response(
                409,
                {"message": "Conflict: command_id já utilizado."},
                event,
            )

        if outcome in ("demo_duration_limit", "demo_cooldown", "demo_quota_exhausted"):
            _log(
                "WARN",
                "demo_limit_rejected",
                reason=outcome,
                duration=payload["duration"],
                retry_after=limit_retry_after,
                demo_sid_prefix=_safe_demo_sid_prefix(caller_demo_sid),
            )
            if outcome == "demo_duration_limit":
                max_min = DEMO_MAX_ON_DURATION_SEC // 60
                return build_response(
                    403,
                    {
                        "message": (
                            f"Modo Usuário Teste: a duração máxima permitida por acionamento é de "
                            f"{max_min} min ({DEMO_MAX_ON_DURATION_SEC}s)."
                        ),
                        "reason": "demo_duration_limit",
                    },
                    event,
                )
            if outcome == "demo_quota_exhausted":
                max_sess_min = DEMO_MAX_ON_SECONDS_PER_SESSION // 60
                return build_response(
                    403,
                    {
                        "message": (
                            f"Modo Usuário Teste: a cota máxima de irrigação desta sessão "
                            f"({max_sess_min} min) foi atingida."
                        ),
                        "reason": "demo_quota_exhausted",
                    },
                    event,
                )
            retry_sec = max(1, int(limit_retry_after or DEMO_ON_COOLDOWN_SEC or 1))
            return build_response(
                429,
                {
                    "message": (
                        f"Modo Usuário Teste: aguarde {retry_sec}s antes de iniciar outra irrigação."
                    ),
                    "reason": "demo_cooldown",
                    "retry_after_sec": retry_sec,
                },
                event,
                extra_headers={"Retry-After": str(retry_sec)},
            )

        if outcome == "station_offline":
            _log("WARN", "on_rejected_station_offline", command_id=payload["command_id"])
            return build_response(
                409,
                {
                    "message": (
                        "A estação está offline. O acionamento só é enviado com a estação conectada; "
                        "desligar continua liberado."
                    ),
                    "reason": "station_offline",
                    "retry_after_sec": 30,
                },
                event,
                extra_headers={"Retry-After": "30"},
            )

        if outcome == "expired":
            _log("WARN", "on_retry_expired", command_id=payload["command_id"], prior_status=detail)
            return build_response(
                409,
                {
                    "message": (
                        "Este pedido de ligar já venceu e não foi reenviado. "
                        "Toque em ligar de novo se ainda quiser regar."
                    ),
                    "reason": "command_expired",
                },
                event,
            )

        if outcome == "device_rate_limited":
            retry_sec = max(1, int(limit_retry_after or DEVICE_ON_REFILL_SEC or 1))
            _log(
                "WARN",
                "device_rate_limited",
                device_id=device_id,
                retry_after=retry_sec,
                is_demo=caller_is_demo_jwt,
            )
            return build_response(
                429,
                {
                    "message": (
                        f"Muitos acionamentos seguidos. Para proteger a válvula e o relé, "
                        f"aguarde {retry_sec} s para ligar de novo. Desligar continua liberado."
                    ),
                    "reason": "device_rate_limited",
                    "retry_after_sec": retry_sec,
                },
                event,
                extra_headers={"Retry-After": str(retry_sec)},
            )

        if outcome == "rejected":
            reject_code = str(detail or "ota_rejected")
            retry_after_ready = 0
            if reject_code.startswith(("ota_station_offline:", "ota_station_starting:")):
                reject_code, _, ra = reject_code.partition(":")
                retry_after_ready = _safe_nonneg_int(ra, 30) or 30
            _log(
                "WARN",
                "ota_command_rejected",
                command_id=payload["command_id"],
                reason=reject_code,
                target_version=payload.get("version"),
            )
            if reject_code == "ota_current_version_unknown":
                reject_msg = "Não é possível atualizar: versão atual do firmware da estação desconhecida."
            elif reject_code == "ota_same_version":
                reject_msg = "A estação já está executando esta versão de firmware."
            elif reject_code == "ota_downgrade_blocked":
                reject_msg = "Downgrade bloqueado: a versão alvo deve ser superior à versão instalada na estação."
            elif reject_code == "ota_station_offline":
                reject_msg = "A estação está offline. A atualização só é enviada com a estação conectada."
            elif reject_code == "ota_station_starting":
                reject_msg = (
                    "A estação acabou de ligar ou reconectar. Aguarde alguns segundos até ela "
                    "estabilizar e tente de novo."
                )
            else:
                reject_msg = "Solicitação OTA recusada pelas regras de segurança de versão."
            if retry_after_ready > 0:
                return build_response(
                    409,
                    {"message": reject_msg, "reason": reject_code, "retry_after_sec": retry_after_ready},
                    event,
                    extra_headers={"Retry-After": str(retry_after_ready)},
                )
            return build_response(
                409,
                {"message": reject_msg, "reason": reject_code},
                event,
            )

        if outcome == "conflict_params":
            return build_response(
                409,
                {
                    "message": "Conflict: Este command_id já foi utilizado com parâmetros diferentes.",
                    "existing_command": detail,
                },
                event,
            )

        if outcome == "locked":
            detail_str = str(detail or "manual")
            if detail_str.startswith("ota_in_progress"):
                conflict_msg = (
                    "Conflict: Atualização de firmware (OTA) em andamento na estação. Aguarde a conclusão."
                )
            elif action == "ota":
                conflict_msg = (
                    f"Conflict: Não é possível iniciar atualização OTA com uma irrigação ou reserva ativa ({detail_str}). "
                    "Aguarde o término da rega."
                )
            else:
                conflict_msg = (
                    f"Conflict: Estação ocupada por uma irrigação ou reserva ({detail_str}). "
                    "Envie action='off' para forçar fechamento."
                )

            return build_response(
                409,
                {
                    "message": conflict_msg,
                    "locked_by": detail_str,
                    "retry_after_seconds": CONFLICT_RETRY_AFTER_SEC,
                },
                event,
                extra_headers={"Retry-After": str(CONFLICT_RETRY_AFTER_SEC)},
            )

        if outcome == "idempotent":
            return build_response(
                200,
                {
                    "message": "Comando já existente (idempotent). Não foi republicado.",
                    "target": device_id,
                    "command_id": payload["command_id"],
                    "status": detail,
                },
                event,
            )

        if action == "off" and cancel_target_id:
            mqtt_payload["cancel_command_id"] = cancel_target_id

        mqtt_json_str = json.dumps(mqtt_payload, ensure_ascii=False, separators=(",", ":"))
        if action == "ota" and len(mqtt_json_str.encode("utf-8")) > MAX_ESP32_OTA_MQTT_BYTES:
            _firestore_mark_publish_failed_and_rollback_lock(
                device_id,
                payload["command_id"],
                action,
                "ota_mqtt_payload_too_large",
            )
            return build_response(
                400,
                {"message": "Payload OTA excede o limite de tamanho aceito pelo firmware."},
                event,
            )

        publish_attempted = True
        pub_ms = _publish_to_iot_with_retry(topic=topic, mqtt_json_str=mqtt_json_str)

        _log(
            "INFO",
            "command_publish_success",
            command_id=payload["command_id"],
            action=action,
            cancel_command_id=cancel_target_id,
            version=payload.get("version") if action == "ota" else None,
            sha256_prefix=(str(payload.get("sha256") or "")[:12] or None) if action == "ota" else None,
            sig_len=len(str(payload.get("sig") or "")) if action == "ota" else None,
            iot_publish_latency_ms=pub_ms,
        )

        return build_response(
            200,
            {
                "message": "Comando enviado com sucesso",
                "target": device_id,
                "command_id": payload["command_id"],
                "action": action,
                "cancel_command_id": cancel_target_id,
                "version": payload.get("version"),
                "sha256": payload.get("sha256"),
                "file_size": payload.get("file_size"),
                "expires_at": payload["expires_at"],
            },
            event,
        )

    except ValueError as e:
        _log("WARN", "send_command_validation_error", error=str(e))
        return build_response(
            400,
            {"message": str(e)},
            event,
            extra_headers=_NO_STORE_HEADERS if is_demo_claim_route else None,
        )

    except Exception as e:
        _log("ERROR", "send_command_internal_error", error_type=type(e).__name__, error=str(e))
        try:
            if locals().get("publish_attempted", False):
                publish_error_code = _safe_error_code(e)  # v5.45.0 (ERR-LEAK-01): nunca o texto da exceção
                _firestore_mark_publish_failed_and_rollback_lock(
                    payload["device_id"],
                    payload["command_id"],
                    payload["action"],
                    publish_error_code,
                    # v5.48.0 (CMD-PUBFAIL-LOCK-01): recusa certa da AWS solta a reserva da válvula
                    publish_rejected=_publish_was_rejected(publish_error_code),
                )
        except Exception:
            pass

        # v5.48.0 (ERR-CLASS-01): o IoT Core não aceitou a publicação agora (limite, erro interno, rede).
        # O reenvio do mesmo `command_id` é seguro, então a resposta é 503 + Retry-After, não 500.
        if locals().get("publish_attempted", False) and _publish_error_is_transient(_safe_error_code(e)):
            return build_response(
                503,
                {
                    "message": "Serviço temporariamente indisponível. Tente de novo em instantes.",
                    "reason": "dependency_unavailable",
                    "retry_after_sec": DEPENDENCY_RETRY_AFTER_SEC,
                },
                event,
                extra_headers={"Retry-After": str(DEPENDENCY_RETRY_AFTER_SEC)},
            )

        return build_response(
            500,
            {"message": "Erro interno na Lambda"},
            event,
            extra_headers=_NO_STORE_HEADERS if is_demo_claim_route else None,
        )


# =====================================================================================
# Aquecimento (EventBridge Scheduler a cada 5 min) — 2026-11-23 (v5.35.0)
# So reage a {"agrosmart_warmup": true} no NIVEL MAIS ALTO do evento. Eventos do API
# Gateway trazem o corpo como texto em "body": a internet nao chega aqui, e este caminho
# nao executa comando nenhum (so devolve {"warmup": "ok"}).
# Tambem deixa pronto o cliente do Firestore, a parte mais lenta do inicio a frio.
# =====================================================================================
import time as _agrosmart_time

_agrosmart_handler_original = lambda_handler


def lambda_handler(event, context):  # noqa: F811
    if isinstance(event, dict) and event.get("agrosmart_warmup") is True:
        _t0 = _agrosmart_time.perf_counter()
        _estado = "ausente"
        for _nome in ("_get_firestore", "_get_firestore_client", "get_firestore_client", "_get_db"):
            _fn = globals().get(_nome)
            if callable(_fn):
                try:
                    _estado = "ok" if _fn() is not None else "sem_cliente"
                except Exception as _e:  # nunca falha o aquecimento
                    _estado = "erro:" + type(_e).__name__
                break
        # v5.43.0 (P-04): deixa pronta a chave do HMAC do IP e mostra se ela está em uso (nunca o valor).
        try:
            _ip = "hmac" if _ip_hmac_key() is not None else "sha256"
        except Exception as _e:  # nunca falha o aquecimento
            _ip = "erro:" + type(_e).__name__
        return {"warmup": "ok", "firestore": _estado, "ip_hash": _ip,
                "ms": int((_agrosmart_time.perf_counter() - _t0) * 1000)}
    return _agrosmart_handler_original(event, context)
