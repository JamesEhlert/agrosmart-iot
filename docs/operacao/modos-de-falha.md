# Modos de falha (FMEA)

**Versão:** 1.1 · **Data:** 2026-12-09 · **Base:** código do firmware 5.31.0 e das funções em produção,
inventário da conta AWS de 2026-12-09 e os testes de bancada já registrados. **Atualizações:** a análise é mantida
junto do código; cada linha que mudou depois traz a versão em que mudou (firmware até a 5.35.x, funções até dezembro
de 2026). Em 2026-12-25 eram 27 modos de falha (FM-01 a FM-27).

A FMEA (análise de modos de falha e efeitos) faz uma pergunta por componente: **"e se isto falhar?"**.
Cada resposta registra:

- o efeito, se nada reagisse;
- o que o sistema faz sozinho e em que estado para;
- como a falha é descoberta;
- a prova de que a reação existe.

O [modelo de ameaças](../seguranca/modelo-de-ameacas.md) trata de **ataques**. Este documento trata de
**defeitos**: peça que quebra, rede que cai, serviço fora do ar, versão com erro.

## Sumário
- [1. Como ler as notas](#1-como-ler-as-notas)
- [2. Estação: energia, válvula e firmware](#2-estação-energia-válvula-e-firmware)
- [3. Estação: rede, relógio e cartão](#3-estação-rede-relógio-e-cartão)
- [4. Estação: sensores](#4-estação-sensores)
- [5. Atualização de firmware (OTA)](#5-atualização-de-firmware-ota)
- [6. Nuvem](#6-nuvem)
- [7. Onde investir: o que a análise mostrou](#7-onde-investir-o-que-a-análise-mostrou)

## 1. Como ler as notas

Cada falha recebe três notas de 1 a 5. **Elas são julgamento de engenharia, não medição.** A
frequência vem dos logs, dos testes de bancada e dos incidentes registrados no CHANGELOG.

| Nota | Gravidade (G) | Ocorrência (O) | Detecção (D) |
|---|---|---|---|
| 1 | Ninguém percebe | Nunca vista | O sistema percebe **e reage sozinho** até o estado seguro |
| 2 | Incômodo (um aviso, uma espera) | Só em teste ou forçada | Alarme por e-mail |
| 3 | Perde dado ou função, sem dano | Algumas vezes por ano | Aparece no painel ou no histórico |
| 4 | Irrigação errada: planta sem água ou água a mais (com limite) | Mensal | Só nos logs ou no monitor serial |
| 5 | Água sem controle ou dano à instalação | Semanal | Não é detectável pelo sistema |

A **prioridade** mede o risco que **sobra** depois das proteções, numa versão simplificada da
"prioridade de ação" da FMEA AIAG-VDA (2019). O produto G × O × D, mais antigo, não é usado aqui
porque esconde falhas graves que são raras.

| Prioridade | Quando |
|---|---|
| **Alta** | G ≥ 4 e D ≥ 4: falha grave que o sistema não enxerga |
| **Média** | G ≥ 4 e D de 2 a 3 (grave, mas alguém fica sabendo), ou G = 3 e D ≥ 4 |
| **Baixa** | O resto, em especial tudo com D = 1 (a reação automática já leva ao estado seguro) |

As regras citadas (RN-xxx) estão nas [regras de negócio](../especificacao/regras-de-negocio.md).

## 2. Estação: energia, válvula e firmware

| ID | Falha | Efeito se nada reagisse | Reação automática → estado final | Como se descobre | G·O·D | Prioridade | Prova | Runbook |
|---|---|---|---|---|---|---|---|---|
| FM-01 | Fonte fraca: quedas de tensão em série (*brownout*) | Reinícios; relé pulsando a cada boot | A válvula começa fechada em todo boot (RN-040): o relé é ativo em LOW, o pino fica em alta impedância no reset e o contato usado é o NA. Com 3 quedas seguidas, LIGAR fica bloqueado por 30 min (RN-043); 60 min estáveis zeram a série | Motivo do reinício e modo seguro no bloco `sys` da telemetria e no cartão de saúde do site | 3·2·3 | Baixa | [`test_health_v5291.cpp`](../../firmware/station/test_host/health/test_health_v5291.cpp); bancada nº 2 e nº 8 do [hardware](../hardware/README.md#8-testes-de-bancada) | [RB-01](runbooks/rb-01-estacao-offline.md) |
| FM-02 | Travamento do firmware ou laço de reinícios | Estação muda; uma tarefa presa deixa a válvula como estava | Cada tarefa alimenta um *watchdog* de 120 s, que reinicia a placa. Três travamentos seguidos, cada um com menos de 10 min de uso (3 min até o firmware 5.35.0; o *watchdog* sozinho leva 2 min para agir), ligam o **modo seguro** por 30 min: LIGAR é recusado (remoto e botão) e a válvula fica fechada. Rede, telemetria e OTA continuam, para dar para corrigir à distância. Desde o firmware 5.33.0, nesse modo o cartão SD também não é montado (o cartão é o suspeito mais comum de travar a placa).<br>Desde o firmware 5.35.2 existe também a conta de **longo prazo** para o travamento que demora mais de 10 min para acontecer: cada reinício anormal soma 1 a um nível guardado na NVS e cada 12 h de uso seguido tira 1; com nível 5 ou mais a telemetria leva `health=alert` e `sys.crash_slow`. Essa conta só avisa, não bloqueia a válvula | Motivo do reinício, modo seguro e `sys.crash_slow` na telemetria; ACK `station_unstable` | 3·2·3 | Baixa | [`test_health_v5291.cpp`](../../firmware/station/test_host/health/test_health_v5291.cpp), [`crash_slow_host_test.cpp`](../../firmware/station/test_host/crash_slow_host_test.cpp) | [RB-01](runbooks/rb-01-estacao-offline.md) |
| FM-03 | Tarefa da válvula trava com a válvula aberta | Água até alguém ver | Uma guarda independente (timer de hardware, sem depender da tarefa nem do *watchdog*) confere a cada 500 ms. A tarefa ficou 3 s sem sinal de vida, ou passou do prazo mais 5 s → **fecha** e registra `failsafe` (RN-042). Desde o firmware 5.35.1 a guarda também lê o pino de volta e reafirma o nível fechado se o estado diz "fechada" | ACK `failsafe` no histórico do comando | 5·1·1 | Baixa | [`valve_guard_host_test.cpp`](../../firmware/station/test_host/valve_guard_host_test.cpp) (6.000 cenários com falhas injetadas) | — |
| FM-04 | Comando LIGAR sem o DESLIGAR (DESLIGAR perdido, nuvem fora, site fechado) | Água até alguém ver | Teto de 900 s por acionamento, no servidor **e** no firmware (RN-002). Sem nuvem por 3 min com a válvula aberta → fecha (RN-041). O prazo é contado pela estação, que não espera nenhuma ordem para parar | ACK com o motivo (`network_supervisor_stop` ou fim do prazo) | 4·3·1 | Baixa | Bancada nº 6; teto de 900 s provado na auditoria do firmware (2026-11-23); no servidor, lacuna (RN-002) | — |
| FM-05 | **Relé colado ou válvula presa aberta** (contato soldado, sujeira no diafragma) | Água sem parar; o sistema acha que fechou | **Nenhuma.** A estação não tem sensor de vazão nem de corrente: ela sabe o que mandou, não o que aconteceu. Proteção só física: o varistor nos bornes corta os picos de tensão que desgastam o contato | Só olhando no local | 5·1·5 | **Alta** | — | — |
| FM-06 | **Válvula não abre** (pressão baixa, contato NF no lugar do NA, bobina queimada) | Planta sem água; o histórico mostra "irrigou" | **Nenhuma.** Pelo mesmo motivo da FM-05 | A umidade do solo não sobe depois da irrigação, mas ninguém confere isso automaticamente | 4·2·4 | **Alta** | — | — |
| FM-07 | Botão físico preso | Válvula religando sem fim | Apertado por mais de 10 s = defeito. Se foi ele que ligou, a válvula desliga; o botão só volta a valer depois de solto (RN-045) | Registro do botão no histórico | 3·1·1 | Baixa | Bancada nº 4 | — |
| FM-08 | Memória fragmentada depois de dias ligada | Falha ao abrir TLS; estação offline | Três regras, todas com reinício controlado **só com a válvula fechada e sem OTA**, no máximo 3 em 24 h no total:<br>• maior bloco livre abaixo de 16 KB por 5 min (`mem_frag`);<br>• desde a firmware 5.35.2, **3 falhas seguidas do handshake TLS por falta de memória durante 1 min** (`tls_mem`, no máximo 2 em 24 h). Em 18/12/2026 havia ~92 KB livres, mas nenhum bloco contíguo para o TLS depois de uma remontagem do cartão: a estação ficou 30 min offline até a regra de 30 min do FM-09; com a regra nova o pedido sai em cerca de 1 min. Falha de rede, tempo esgotado ou credencial não contam;<br>• desde a firmware 5.35.2, **remontagem do cartão que derruba o maior bloco livre** em 8 KB ou mais, abaixo do que o TLS precisa (`sd_frag`, só se for o primeiro reinício controlado em 24 h). Antes de remontar, a gravação é repetida até 4 vezes com pausas, porque a remontagem não cura a falha de gravação e custa memória contígua (37 gravações perdidas e 4 remontagens em 6 dias de caixa-preta, dezembro de 2026) | `heap_min_up` e motivo do reinício na telemetria (`sys.rb_why`); linhas de erro do TLS e linha `[SD][REMOUNT]` (maior bloco antes e depois) na caixa-preta do cartão | 2·2·1 | Baixa | [`ota_mem_host_test.cpp`](../../firmware/station/test_host/ota_mem_host_test.cpp), [`tls_mem_guard_host_test.cpp`](../../firmware/station/test_host/tls_mem_guard_host_test.cpp), [`test_sd_v528.cpp`](../../firmware/station/test_host/sd_wal/test_sd_v528.cpp) | — |

## 3. Estação: rede, relógio e cartão

| ID | Falha | Efeito se nada reagisse | Reação automática → estado final | Como se descobre | G·O·D | Prioridade | Prova | Runbook |
|---|---|---|---|---|---|---|---|---|
| FM-09 | **Sem internet ou sem conexão MQTT por horas ou dias** | Válvula sem supervisão; leituras perdidas; agendas sem efeito | A reação é em camadas:<br>• **3 min** com a válvula aberta → ela fecha;<br>• **5 min** → reinicia só o rádio Wi-Fi;<br>• **30 min** com Wi-Fi bom e MQTT caído → reinício controlado (no máximo 3 por dia);<br>• **6 h** → reinício limpo como último recurso (RN-041, RN-044);<br>• **24 h** sem a nuvem (pelo relógio) → **rega de emergência** local, no máximo 1 por dia, só com o sensor de solo saudável, leitura recente abaixo de 35 % e sem chuva, pelas mesmas travas do botão (firmware 5.33.0).<br>As leituras vão para o cartão e são enviadas depois, em ordem e sem repetir. O agendador não manda comando com telemetria velha (RN-023), um LIGAR que chega atrasado vence em 45 s (os outros comandos em 120 s) e o servidor recusa LIGAR com a estação offline (RN-004) | O painel mostra **offline** (a corretora publica a "última vontade" da estação ao perder a conexão, até 1,5 × o *keepalive* de 30 s = ~45 s depois da queda desde a firmware 5.34.1; antes, 60 s = ~90 s); comandos viram "sem confirmação" em 150 s (RN-009). **E-mail** cerca de 25 min depois da última telemetria (medido em 11/12/2026: 25 min 29 s; o alarme olha 3 períodos de 5 min e o CloudWatch ainda espera antes de tratar o dado ausente como falha), e outro quando ela volta (alarme `AgroSmart-V5-Estacao-Offline`, OPS-02) | 4·4·2 | **Média** | Bancada: 12,3 h sem internet, 1.528 de 1.528 leituras entregues, nenhuma repetida; alarme: pacote de infraestrutura 4 (2026-12-09) | [RB-01](runbooks/rb-01-estacao-offline.md) |
| FM-10 | Relógio sem bateria e sem NTP | Prazo dos comandos (45 s no LIGAR, 120 s nos outros) impossível de conferir; datas erradas | LIGAR remoto é recusado (`clock_or_ttl_invalid`): melhor não irrigar do que irrigar "fora de hora". O cartão não apaga nada sem relógio válido. A hora é ressincronizada com NTP a cada 6 h | ACK `clock_or_ttl_invalid`; datas erradas na telemetria | 3·1·3 | Baixa | Lacuna | [RB-01](runbooks/rb-01-estacao-offline.md) |
| FM-11 | Cartão SD ausente, corrompido ou cheio | Leituras perdidas numa queda de internet | **Montagem e recuperação:** no boot, até 4 tentativas, a 4 MHz e a 1 MHz; depois, nova tentativa a cada 5 s nos 2 primeiros minutos e a cada 30 s em seguida.<br>**Espaço:** a fila cresce até 64 MB (~16 dias sem internet), sempre deixando 8 MB livres. Se encher, apaga primeiro o histórico CSV mais antigo, que já está na nuvem; a fila nunca é apagada.<br>**Sem cartão:** a estação funciona online, só perde a fila numa queda | `sd_ok`, `sd_err`, `sd_lost`, `sd_free_mb` na telemetria; cartão de saúde no site | 3·2·3 | Baixa | [`test_sd_v528.cpp`](../../firmware/station/test_host/sd_wal/test_sd_v528.cpp); bancada de 12,3 h | [RB-04](runbooks/rb-04-cartao-sd.md) |

## 4. Estação: sensores

| ID | Falha | Efeito se nada reagisse | Reação automática → estado final | Como se descobre | G·O·D | Prioridade | Prova | Runbook |
|---|---|---|---|---|---|---|---|---|
| FM-12 | Sensor de solo com falha elétrica (fio solto, curto) ou fora do solo (saída acima do que o ADC mede) | Umidade absurda decide a irrigação | Leitura bruta fora de 100–4080, confirmada por 3 releituras no mesmo pacote → `soil_fault = true`; o agendador **pula** a agenda (RN-022, item 5). Resistor de 1 MΩ ao GND na entrada garante leitura ~0 com o fio solto | `soil_fault` e `soil_fault_kind` (`high`/`low`) na telemetria; card "FORA DO SOLO" ou "SEM SINAL"; motivo no histórico da agenda | 2·2·3 | Baixa | Lacuna (RN-022 item 5) | [RB-03](runbooks/rb-03-sensor-com-falha.md) |
| FM-13 | **Sensor de solo dentro da faixa, mas errado** (fora da terra, travado, mal calibrado) | Lendo "seco": toda agenda irriga. Lendo "úmido": nunca irriga | **Nenhuma** além dos tetos: até 15 min por agenda (RN-002) e a umidade-meta. A leitura é eletricamente válida, então nada a marca como falha | Só comparando os gráficos: a umidade não muda depois de uma irrigação | 4·2·4 | **Alta** | — | [RB-03](runbooks/rb-03-sensor-com-falha.md) |
| FM-14 | Sensor de chuva travado | Travado "molhado": nunca irriga (seguro, e o motivo aparece no histórico). Travado "seco": irriga na chuva e não corta durante (RN-030) | Para agendas, a previsão do tempo ainda barra chuva forte prevista (RN-031) | Motivo "chuva agora" repetido no histórico; ou chuva visível sem `rain_detected` | 2·2·4 | Baixa | Bancada nº 5 (corte em menos de 1 s) | [RB-03](runbooks/rb-03-sensor-com-falha.md) |
| FM-15 | Sensor do ar travado (AHT20) | Temperatura e umidade congeladas no painel | Marca falha quando: a umidade fica parada 6 h com a temperatura variando ≥ 1 °C; fica saturada por 24 h; ou o AHT20 e o BMP280 (na mesma placa) discordam em mais de 3 °C por 30 min. O barramento I²C é recuperado depois de 30 s falhando. O ar não decide irrigação | Campos de falha por canal na telemetria | 1·2·1 | Baixa | Lacuna | [RB-03](runbooks/rb-03-sensor-com-falha.md) |

## 5. Atualização de firmware (OTA)

Todas as falhas desta seção começam com a válvula fechada: a OTA é recusada com ela aberta
(`ota_valve_busy`), e comandos de válvula são recusados durante a OTA (RN-008).

| ID | Falha | Efeito se nada reagisse | Reação automática → estado final | Como se descobre | G·O·D | Prioridade | Prova | Runbook |
|---|---|---|---|---|---|---|---|---|
| FM-16 | Imagem adulterada ou sem assinatura | Firmware de terceiros na estação | Recusada duas vezes: no servidor e na estação, que confere tamanho, SHA-256 e assinatura ECDSA P-256 antes de trocar de partição (RN-082, [ADR 0004](../adr/0004-signed-ota-without-secure-boot.md)) | Motivo `ota_signature_invalid` / `manifest_signature_rejected` | 5·1·1 | Baixa | Bancada: 3 de 3 imagens adulteradas recusadas; [`test_ota_robustez_v539.py`](../../cloud/aws/tests/test_ota_robustez_v539.py) | [RB-02](runbooks/rb-02-ota-rollback.md) |
| FM-17 | Versão nova não sobe ou fica instável | Estação fora do ar até alguém plugar o cabo | Para ser aprovada, a versão nova precisa:<br>• conectar ao MQTT em até 90 s com Wi-Fi (prazo absoluto: 10 min do boot);<br>• ficar 90 s **contínuos** conectada;<br>• terminar com pelo menos 25 KB de memória livre.<br>Senão a estação **volta sozinha** para a partição anterior e bloqueia aquela versão.<br>Depois de aprovada, a versão fica **24 h em experiência** (firmware 5.33.0): 3 travamentos nesse tempo (pânico ou *watchdog*; queda de energia não conta) e ela fecha a válvula, volta para a versão anterior e bloqueia a nova (`probation_crash`) | `ota_rollback`, `ota_version_blocked` | 3·2·1 | Baixa | Volta e bloqueio de versão vistos num incidente real (auditoria do firmware, 2026-11-23); a observação de 90 s, em OTA real (5.25.1) | [RB-02](runbooks/rb-02-ota-rollback.md) |
| FM-18 | Queda de energia ou de Wi-Fi no meio do download | Imagem pela metade | A partição em uso não é tocada até a nova estar completa e conferida. O download é retomado até 10 vezes em 12 min (8 min até o firmware 5.33.2). O link vale 15 min (10 min até a SendCommand 5.46.0), e a estação só reinicia para a OTA se ele ainda valer mais 150 s | `ota_power_loss` ou nova tentativa no log | 2·2·1 | Baixa | Campo, 2026-12-07: a energia caiu com 90 % baixado e a estação seguiu na versão anterior, sem nada corrompido; bancada, 2026-12-13: 5 quedas do roteador (a última com 96 %) e o download retomado do byte exato nas 5, em 446 s; validade do link em [`ota_mem_host_test.cpp`](../../firmware/station/test_host/ota_mem_host_test.cpp) | [RB-02](runbooks/rb-02-ota-rollback.md) |

## 6. Nuvem

| ID | Falha | Efeito se nada reagisse | Reação automática → estado final | Como se descobre | G·O·D | Prioridade | Prova | Runbook |
|---|---|---|---|---|---|---|---|---|
| FM-19 | A regra do IoT não consegue gravar uma leitura (tabela indisponível, mensagem inválida) | Leitura perdida: a estação já a deu como entregue | A ação de erro da regra grava a mensagem original num log com retenção de 30 dias | **Alarme por e-mail** na primeira falha (`AgroSmart-V5-IoT-Regras-Erros`) | 3·1·2 | Baixa | Pacote de infraestrutura 1 (2026-12-09) | [RB-09](runbooks/rb-09-reprocessar-regra-iot.md) |
| FM-20 | A função das confirmações falha (Firestore fora, credencial inválida) | O histórico não mostra que a estação agiu | A estação guarda o ACK até receber o recibo e reenvia a cada 10 s (mais até 3 s aleatórios) por cerca de 2 h. Se nada chegar, o comando aparece como "sem confirmação" (RN-009). A válvula não depende disso | Alarme de erros das Lambdas; comandos "sem confirmação" | 2·2·2 | Baixa | [`durable_ack_host_test.cpp`](../../firmware/station/test_host/durable_ack_host_test.cpp) | [RB-00](runbooks/rb-00-alarme-recebido.md) |
| FM-21 | A função de presença falha | Painel com online/offline errado | A estação republica a presença a cada 5 min, com a mensagem retida: o próximo envio corrige | Alarme de erros das Lambdas | 2·1·2 | Baixa | [`test_presence_v529.py`](../../cloud/aws/tests/test_presence_v529.py) | [RB-00](runbooks/rb-00-alarme-recebido.md) |
| FM-22 | O agendador para (gatilho desligado, erro em todas as execuções) | **Nenhuma agenda dispara**: planta sem água | Nenhuma: não há outro gatilho | Alarme `AgroSmart-Scheduler-Parado` (nenhuma execução no período) e alarme de erros | 4·1·2 | **Média** | Alarme conferido no inventário | [RB-00](runbooks/rb-00-alarme-recebido.md) |
| FM-23 | Credencial do Google inválida ou revogada (as funções não alcançam o Firestore) | Comandos com erro 500, agendas e confirmações falhando | Respostas genéricas, sem detalhes. A estação continua segura e guarda os ACKs (FM-20) | Alarme de erros das Lambdas; 5XX da API | 4·1·2 | **Média** | — | [RB-00](runbooks/rb-00-alarme-recebido.md) |
| FM-24 | Open-Meteo fora do ar | Agenda sem a previsão | Uma nova tentativa (5 s cada); se falhar, a agenda **segue** (RN-032). A previsão economiza água, não protege: a proteção vem dos sensores locais | Motivo no histórico da agenda | 2·3·3 | Baixa | Lacuna (RN-032) | [RB-05](runbooks/rb-05-previsao-do-tempo-fora.md) |
| FM-25 | Pessoa barrada pelos limites (429) | Usuário sem conseguir agir | O `Retry-After` diz quando tentar de novo. **DESLIGAR nunca é barrado** pela proteção do relé, e só é barrado pelo limite por pessoa numa inundação (3× o limite) (RN-006, RN-007) | Resposta 429; alarme de picos de 4XX se for em massa | 2·3·3 | Baixa | [`test_rate_limit_v540.py`](../../cloud/aws/tests/test_rate_limit_v540.py) | [RB-06](runbooks/rb-06-limite-429.md) |
| FM-26 | Certificado da estação vazado ou copiado | Leituras ou ACKs falsos | O TLS mútuo e a política por estação limitam o certificado ao próprio tópico. A auditoria diária do AWS IoT Device Defender procura certificado compartilhado e IDs de cliente em conflito | Achado da auditoria | 4·1·3 | **Média** | Inventário (E-06) | [RB-07](runbooks/rb-07-troca-de-certificado.md) |
| FM-27 | Deploy de uma função com defeito | Rotas quebradas em produção | O script de deploy chama a função nova (aquecimento e CORS) e **desfaz sozinho** se falhar. Antes de mudar, guarda o código anterior, publica uma versão imutável e gera o script de desfazer | Conferência do próprio script; alarme de erros | 3·2·2 | Baixa | Deploy do SendCommand 5.41.0 (2026-12-09) | [RB-08](runbooks/rb-08-desfazer-deploy-lambda.md) |

## 7. Onde investir: o que a análise mostrou

**As três falhas de prioridade Alta têm a mesma causa: a estação não mede o efeito do que faz.**

| Falha | O que acontece |
|---|---|
| FM-05 | Relé colado: água sem parar |
| FM-06 | Válvula que não abre: o histórico mostra "irrigou" |
| FM-13 | Sensor de solo errado dentro da faixa: irrigação a mais ou a menos |

O controle do sistema é todo "malha aberta": ele sabe o que **mandou**, mas não o que **aconteceu**.

| Ação | Fecha | Custo | Situação |
|---|---|---|---|
| **Sensor de vazão** (pulsos) na saída da válvula. Água correndo com a válvula "fechada" → alarme. Sem água com a válvula "aberta" → falha do comando | FM-05, FM-06 | Peça barata + 1 GPIO + firmware | Backlog (V6, pois a V5 está congelada para funções novas) |
| **Conferência de plausibilidade do solo:** depois de uma irrigação, a umidade precisa subir; se não subir em N irrigações seguidas, marcar suspeita | FM-13 e, em parte, FM-06 | Só software | Backlog (V6) |
| **Aviso por e-mail de estação offline**: alarme sobre a métrica gratuita `TopicMatch` da regra de telemetria (cerca de 25 min sem leitura → e-mail; volta → e-mail) | FM-09 | Nível gratuito (hoje 9 de 10 alarmes) | **Feito** (OPS-02, pacote de infraestrutura 4). A prioridade continua Média: a pessoa fica sabendo, mas a planta segue sem as agendas até a estação voltar |
| **Script de reprocessamento** das mensagens no log de erros das regras | FM-19 | Só software | Backlog; hoje é manual ([RB-09](runbooks/rb-09-reprocessar-regra-iot.md)) |

Até lá, a mitigação é operacional: o [RB-03](runbooks/rb-03-sensor-com-falha.md) inclui conferir no
gráfico se a umidade sobe depois de cada irrigação. Os tetos de 15 min por acionamento e de 3 min sem
nuvem limitam o estrago da FM-13 e da FM-04. Eles **não** limitam o da FM-05: no relé colado, o
firmware não tem como fechar a água.
