# Solução de problemas

Guia por **sintoma**: o que você vê, a causa mais provável, como confirmar e o que fazer. As regras
citadas (RN-xxx) estão em [regras de negócio](especificacao/regras-de-negocio.md). Para o lado do operador
(o que fazer quando chega um alarme, como trocar o certificado, como desfazer um deploy), veja os
[runbooks](operacao/README.md).

Princípio que explica boa parte dos casos: **na dúvida, a estação não irriga.** Muitos "problemas"
são proteções funcionando (válvula que fecha sozinha, comando recusado, agenda que pula). O histórico
de cada comando mostra o motivo, e o motivo é o primeiro lugar para olhar.

## Sumário
- [1. A estação](#1-a-estação)
- [2. Comandos e a válvula](#2-comandos-e-a-válvula)
- [3. Agendas](#3-agendas)
- [4. Site e API](#4-site-e-api)
- [5. Usuário convidado](#5-usuário-convidado)
- [6. Atualização de firmware (OTA)](#6-atualização-de-firmware-ota)
- [7. Rodando os testes e o CI](#7-rodando-os-testes-e-o-ci)
- [Códigos de motivo da estação](#códigos-de-motivo-da-estação)
- [Como coletar evidências](#como-coletar-evidências)

## 1. A estação

| Sintoma | Causa provável | Como confirmar | O que fazer |
|---|---|---|---|
| Painel mostra a estação **offline** | Sem Wi-Fi ou sem conexão MQTT com a AWS | No monitor serial (115200 baud), procure `[NET]`, `[MQTT]` e `[TLS]` | Confira o roteador e o sinal. A estação tenta sozinha: reinicia o rádio Wi-Fi após 5 min sem MQTT e faz um reinício limpo após 6 h (RN-044). Nada se perde: as leituras ficam no cartão |
| Volta online, mas os gráficos têm um **buraco** que depois se preenche | Leituras guardadas no cartão SD durante a queda sendo enviadas | `[DRAIN]` no serial; leituras com horário antigo chegando em sequência | Nada: é o comportamento esperado. A fila é enviada em ordem, sem duplicar (provado com 12,3 h sem internet: 1.528 de 1.528 leituras) |
| Buraco que **não** se preenche | Cartão SD ausente, cheio ou com falha | `[SD]` com erro no serial; o cartão de saúde da estação, no site, mostra o estado do SD | Reformate (FAT32) ou troque o cartão. Sem cartão a estação funciona, mas perde a fila durante uma queda |
| Hora errada nas leituras ou comandos recusados com `clock_or_ttl_invalid` | Relógio (RTC DS3231) sem bateria e sem NTP ainda | Logs de boot sobre RTC/NTP | Aguarde a sincronização com a internet (ela se repete a cada 6 h) e troque a bateria do RTC |
| Um sensor some ou fica marcado como falha | Fio solto, sensor ausente ou leitura impossível (ex.: umidade parada enquanto a temperatura varia) | `[SENSORS]`, `[AHT]` no serial; campos de falha por canal na telemetria | Revise as ligações ([hardware](hardware/README.md)). As agendas pulam quando o sensor de solo tem falha elétrica (RN-022) |
| Display apagado | Normal: o display desliga sozinho | — | Toque no botão do display (GPIO27): acende por 5 min |
| Reinícios em série | Fonte fraca (queda de tensão, *brownout*) ou travamento repetido | Motivo do reinício no boot; painel de saúde | Use uma fonte de 5 V 2 A de qualidade. Depois de uma série, LIGAR fica bloqueado por 30 min (RN-043): é proteção |

## 2. Comandos e a válvula

| Sintoma | Causa provável | Como confirmar | O que fazer |
|---|---|---|---|
| LIGAR recusado com **429** | Limite por pessoa ou proteção do relé (RN-006, RN-007) | Cabeçalho `Retry-After` na resposta | Espere o tempo indicado. DESLIGAR nunca é barrado pela proteção do relé |
| LIGAR recusado com "válvula ocupada" | Outra operação está usando a válvula (agenda, botão, outro usuário) | A resposta diz quem está usando (RN-005) | Desligue primeiro ou espere terminar |
| Comando fica "pendente" e depois vira **"sem confirmação"** | A estação não respondeu em 150 s (offline ou mensagem perdida) | Histórico do comando: sem ACK (RN-009) | Veja a seção 1. Um comando vencido (45 s no LIGAR, 120 s nos outros, RN-004) **não** é executado depois; envie de novo |
| Ao ligar a válvula aparece **"A estação está offline. O acionamento só é enviado com a estação conectada"** | O servidor viu a estação offline e não enviou o LIGAR (SendCommand 5.47.0), para ele não abrir a válvula minutos depois, quando a internet voltar | Card da estação: **offline** | Veja a seção 1. Quando ela voltar, ligue de novo. DESLIGAR continua liberado mesmo offline |
| A válvula **fechou antes** do tempo | Chuva detectada (`rain_interlock`), perda de nuvem por 3 min, guarda de prazo ou DESLIGAR de alguém | Motivo no histórico ([códigos](#códigos-de-motivo-da-estação)) | Se foi `rain_interlock`, era chuva confirmada em 600 ms (RN-030). Se foi `failsafe`, a guarda independente agiu (RN-042) |
| Nenhuma irrigação passa de 15 min | Teto de segurança | RN-002 | Comportamento esperado (servidor e firmware limitam a 900 s) |
| Relé clica mas não sai água | Válvula pilotada sem pressão mínima, sujeira no diafragma ou contato errado (NF em vez de NA) | Multímetro em continuidade entre COM e NA com a válvula "aberta" | Ver [hardware, seção 6](hardware/README.md#6-válvula-e-segurança-elétrica) |

## 3. Agendas

A agenda passa por uma cadeia de verificações (RN-022) e grava **por que não irrigou** (RN-062).

| Motivo no histórico | Significado | O que fazer |
|---|---|---|
| Chuva prevista (`weather_ai`) | Previsão ≥ 70 % nas próximas 3 h (RN-031) | Nada, ou desligue o controle climático da estação |
| Solo úmido | Umidade do solo já na meta (RN-024) | Ajuste a umidade-meta ou a calibração seco/úmido |
| Telemetria velha ou incompleta | A última leitura é antiga demais ou faltam campos (RN-023) | Veja a seção 1; o sistema não irriga sem saber o estado do solo e da chuva |
| Válvula ocupada / OTA em andamento | Outra operação naquele minuto | Nada |
| Agenda do convidado pausada | A sessão do convidado acabou (RN-053) | Comportamento esperado |
| Disparou no horário "errado" | A agenda segue o **fuso da estação** (RN-021) | Confira `timezone_offset` nas configurações da estação |
| Previsão do tempo indisponível | A Open-Meteo não respondeu | A agenda **segue** normalmente (RN-032): a previsão economiza água, não protege |

## 4. Site e API

| Sintoma | Causa provável | Como confirmar | O que fazer |
|---|---|---|---|
| **401** ou **403** em tudo | Sessão expirada, conta sem direito à estação ou App Check reprovado | Ferramentas do navegador → Rede; a resposta não traz detalhes de propósito | Saia e entre de novo. Só a conta titular e convidados com passe válido acessam |
| **403** numa estação específica | A conta não é dona dessa estação (proteção contra IDOR) | — | Comportamento esperado: a posse é conferida no servidor em toda rota |
| **400** com mensagem | Parâmetro fora da faixa | O campo `error` explica | Corrija o valor ([faixas](especificacao/regras-de-negocio.md#7-configurações-da-estação)) |
| **500** "Erro interno" | Falha no servidor; os detalhes ficam só nos logs | — | Tente de novo; se repetir, é defeito (ver [SECURITY.md](../SECURITY.md) se parecer segurança) |
| Erro de CORS no console | Site aberto fora do domínio oficial | Origem da página | A API só aceita os domínios oficiais |

## 5. Usuário convidado

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| "Passe inválido, expirado ou já utilizado" | Um dos três: a mensagem é sempre a mesma para não revelar qual (RN-051) | Peça um passe novo ao titular. O passe é de uso único e vale de 5 a 240 min (RN-050) |
| Resgate bloqueado por alguns minutos | Muitas tentativas do mesmo IP (RN-051) | Espere 10 min |
| Convidado não consegue ajustar a estação nem atualizar o firmware | Ações exclusivas do titular (RN-052) | Comportamento esperado |
| LIGAR do convidado recusado depois de um tempo | Limites da sessão: 5 min por acionamento, 30 min no total, intervalo entre acionamentos (RN-052) | Comportamento esperado |
| Coordenadas aproximadas | A visão do convidado arredonda para ~11 km (RN-054) | Comportamento esperado (privacidade do titular) |

## 6. Atualização de firmware (OTA)

| Motivo | Significado | O que fazer |
|---|---|---|
| `ota_same_version` / `ota_downgrade_blocked` | Mesma versão ou mais antiga (RN-081) | Publique uma versão maior |
| `ota_signature_invalid` / `ota_signature_missing` / `manifest_signature_rejected` | Imagem sem assinatura ou adulterada | Gere a imagem pelo processo assinado; nunca contorne |
| `ota_valve_busy` | A válvula está aberta | Desligue e tente de novo |
| `ota_power_loss` | Faltou energia durante a atualização | A partição anterior continua valendo; tente de novo com energia estável |
| `ota_rollback` | A versão nova não se provou saudável e a estação voltou sozinha | Investigue antes de publicar de novo; a versão fica bloqueada (`ota_version_blocked`) |
| Estação "não pronta" | Recém-ligada ou reconectou há pouco | Aguarde alguns minutos |

## 7. Rodando os testes e o CI

Os comandos de cada parte estão no [README](../README.md#run-it-on-your-machine).

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| Build do firmware: `secrets.h` não encontrado | O arquivo real nunca é publicado | `cp include/secrets.example.h include/secrets.h` (só valores de exemplo) |
| Testes do firmware no PC não acham `ArduinoJson.h` | Falta apontar o código da biblioteca | Clone a v6.21.5 e use `ARDUINOJSON_SRC=<pasta>/src` |
| Testes das regras do Firestore não sobem | Falta Java 21 ou Node.js 22 (o emulador precisa dos dois) | Instale as versões indicadas |
| Workflow **Docs** reprovou com "contrato × código" | Um limite, rota ou tópico mudou no código e não no contrato | Atualize [`docs/contratos/`](contratos/) e a [especificação](especificacao/) no mesmo pacote |
| Workflow **Docs** reprovou com link quebrado | Arquivo movido ou título renomeado (a âncora muda) | Corrija o link; o verificador usa a mesma regra de âncora do GitHub |
| Testes de caracterização falham depois de uma refatoração | O comportamento mudou | É exatamente o que eles existem para pegar: ajuste o código, não o teste, a menos que a mudança de comportamento seja intencional e esteja no CHANGELOG |

## Códigos de motivo da estação

Toda resposta da estação (ACK) traz um status (`done` ou `failed`) e um motivo. Os mais comuns:

| Motivo | Quando aparece |
|---|---|
| `manual_stop` | DESLIGAR pedido por uma pessoa |
| `rain_interlock` | Chuva confirmada antes de abrir ou durante a irrigação |
| `failsafe` | A guarda independente da válvula fechou (prazo estourado ou tarefa travada) |
| `network_supervisor_stop` | Fechou por perda de conexão com a nuvem com a válvula aberta |
| `command_expired` | O comando chegou depois do prazo de 120 s |
| `superseded_by_off` | Um DESLIGAR mais recente já tinha chegado |
| `valve_already_open` / `valve_guard_pending` | Válvula ocupada ou ainda no intervalo de segurança entre fechar e reabrir |
| `power_unstable` / `station_unstable` | Modo seguro depois de quedas de energia ou travamentos (RN-043) |
| `clock_or_ttl_invalid` | Sem relógio confiável para conferir o prazo do comando |
| `ota_in_progress` | Atualização de firmware em andamento |
| `invalid_calibration` / `invalid_config` / `invalid_payload` | Ajuste recusado pela validação da própria estação |
| `execution_unknown_after_reset` | A estação reiniciou no meio de um comando; por segurança, o resultado é tratado como falha e a válvula fica fechada |

## Como coletar evidências

1. **Horário em UTC**, com segundos. Todos os logs do sistema usam UTC.
2. **Identificadores:** o `command_id` do comando e, se possível, o `boot_id` da estação. Com eles dá
   para seguir um comando do site até o ACK.
3. **Monitor serial** a 115200 baud (`pio device monitor`), se tiver acesso à placa.
4. **Nunca** inclua em um relato: tokens, passes de convidado, e-mails, IPs ou coordenadas.
