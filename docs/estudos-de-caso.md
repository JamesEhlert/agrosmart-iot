# Estudos de caso

Nove problemas reais deste projeto. Cada um conta o que aconteceu, o que decidi, o resultado com
número e **onde está a prova** neste repositório: um teste, uma decisão registrada (ADR) ou uma
entrada do [CHANGELOG](../CHANGELOG.md). Nada aqui é hipotético.

| # | Caso | Tema |
|---|---|---|
| 1 | [Memória insuficiente na atualização pela internet](#1-memória-insuficiente-na-atualização-pela-internet) | Firmware embarcado |
| 2 | [40 horas sem internet, e as duas leituras que faltaram](#2-40-horas-sem-internet-e-as-duas-leituras-que-faltaram) | Confiabilidade em IoT |
| 3 | [Um clique repetido não pode abrir a válvula duas vezes](#3-um-clique-repetido-não-pode-abrir-a-válvula-duas-vezes) | Sistemas distribuídos |
| 4 | [Dividir 4.100 linhas em produção provando que nada mudou](#4-dividir-4100-linhas-em-produção-provando-que-nada-mudou) | Refatoração e deploy |
| 5 | [O cache que parecia um risco e não era](#5-o-cache-que-parecia-um-risco-e-não-era) | Decisão de arquitetura |
| 6 | [A análise de falhas mostrou que a estação não sabe se a água saiu](#6-a-análise-de-falhas-mostrou-que-a-estação-não-sabe-se-a-água-saiu) | Análise de risco |
| 7 | [Um valor de exemplo em maiúsculas derrubou 9 testes](#7-um-valor-de-exemplo-em-maiúsculas-derrubou-9-testes) | CI e depuração |
| 8 | [8 alertas de vulnerabilidade e nenhum caminho até o site](#8-8-alertas-de-vulnerabilidade-e-nenhum-caminho-até-o-site) | Segurança de dependências |
| 9 | [Um LIGAR atrasado não pode virar água agora](#9-um-ligar-atrasado-não-pode-virar-água-agora) | Segurança física e Zero Trust |

---

## 1. Memória insuficiente na atualização pela internet

**Contexto.** A estação usa um ESP32 sem memória externa (sem PSRAM). Para atualizar o firmware pela
internet (OTA), ela abre uma conexão HTTPS com o S3, e o aperto de mão do TLS precisa de cerca de
16,7 KB de RAM **contínuos**.

**Problema.** Com a estação rodando havia horas, a memória ficava fragmentada. Num OTA, o mínimo
livre chegou a 13,9 KB, e o maior bloco contínuo caiu de 43 KB para 37 KB depois de uma conexão
perdida. Não falhou, mas a margem tinha acabado.

**Decisão e ação.** O heap do ESP32 não se desfragmenta; só um reinício devolve um bloco grande.
Então o comando de OTA não baixa mais nada na hora: a estação **grava o trabalho na memória não
volátil (NVS), reinicia de forma limpa e baixa a atualização antes de abrir as outras conexões**.
Uma estação que ainda está validando uma versão recém-instalada nunca reinicia por esse motivo,
porque isso dispararia a volta automática para a versão anterior.

**Resultado.** O maior bloco livre no início do download passou de ~35 KB para **~82 KB**, e a
atualização de 1,19 MB terminou em ~60 s na primeira tentativa.

**Evidência.** [CHANGELOG fw 5.30.6](../CHANGELOG.md#fw-5306--2026-12-08) e
[fw 5.31.0](../CHANGELOG.md#fw-5310--2026-12-08); testes no PC das decisões do boot limpo em
[`ota_mem_host_test.cpp`](../firmware/station/test_host/ota_mem_host_test.cpp);
[ADR 0004](adr/0004-signed-ota-without-secure-boot.md) (OTA assinado).

**O que aprendi.** Em embarcado, "quanta memória está livre" importa menos que "qual o maior pedaço
contínuo". Às vezes a solução é mudar **quando** a operação acontece, não otimizar a operação.

---

## 2. 40 horas sem internet, e as duas leituras que faltaram

**Contexto.** A estação fica no jardim, e a internet cai. Uma leitura perdida ou repetida estraga o
histórico e as decisões de irrigação que dependem dele.

**Problema.** Provar, com números que outra pessoa possa conferir, que nada se perde e nada se repete,
mesmo com quedas longas e reinícios no meio.

**Decisão e ação.**
- Fila no cartão microSD no estilo *write-ahead log*: a leitura é gravada **antes** de ser enviada e só
  sai da fila depois de **75 segundos seguidos de conexão estável** após o envio. Não há um recibo por
  leitura: se a conexão cair nesse intervalo, o lote inteiro é reenviado, e a cópia cai
  em cima do mesmo item da tabela (a chave é estação + horário).
- Cada leitura tem um número de sequência sem buracos (`telemetry_seq`); o reenvio é em ordem e em
  lotes.
- Uma conferência no banco compara a sequência e conta buracos e repetições.

**Resultado.**
- Dezembro, 1º teste: queda de **12,3 horas com 2 reinícios, 1.528 de 1.528 leituras** no banco, nenhuma
  repetida.
- 27/12, 2º teste, sem planejar: uma queda de luz na rua deixou a estação **40,7 horas sem internet**, com 2
  cortes de energia e um travamento no meio. As **4.862 leituras gravadas no cartão chegaram todas**, nenhuma
  repetida, em 40 minutos.

**O que o segundo teste ensinou.** A conferência número a número mostrou que **2 leituras nunca chegaram ao
cartão**: a medição estava pela metade quando a estação se reiniciou de propósito para recuperar a rede. O
registro do travamento apontou a biblioteca de Wi-Fi, provavelmente ao desligar o rádio durante uma reconexão. As duas
correções estão escritas e testadas no PC, no firmware 5.35.4, e esperam a prova na placa.

**Evidência.** Cenário Q-06 da [arquitetura](arquitetura/README.md) (com o diagrama de sequência);
[hardware, decisões de projeto](hardware/README.md#9-decisões-de-projeto); testes da fila no PC em
[`test_host/sd_wal/`](../firmware/station/test_host/sd_wal/); falhas FM-09 e FM-11 nos
[modos de falha](operacao/modos-de-falha.md).

**O que aprendi.** Confiabilidade se prova com um número que outra pessoa consegue conferir, não com
"funcionou aqui". E o teste que passa quase inteiro vale mais que o que passa inteiro: foi a conta que não
fechou que achou os defeitos.

---

## 3. Um clique repetido não pode abrir a válvula duas vezes

**Contexto.** A rede repete mensagens, a pessoa clica duas vezes, e a estação pode reiniciar no meio
de uma confirmação. Do outro lado há uma válvula de água de verdade.

**Problema.** Garantir que cada comando tenha efeito **uma vez só** e que o histórico mostre o que de
fato aconteceu.

**Decisão e ação.**
- Todo comando tem um `command_id` único (idempotência), reservado numa transação no servidor.
- A estação lembra os IDs recentes e não executa o mesmo duas vezes.
- A confirmação (ACK) fica gravada na memória não volátil até a nuvem devolver um **recibo**; um ACK
  repetido recebe `duplicate` e não é gravado de novo.

**Resultado.** Em bancada, um ACK reenviado depois de um reinício foi reconhecido como `duplicate`, e
nada foi registrado duas vezes. Do clique à confirmação da estação: ~1,2 s.

**Evidência.** [ADR 0002](adr/0002-idempotent-commands-with-durable-ack.md);
[`durable_ack_host_test.cpp`](../firmware/station/test_host/durable_ack_host_test.cpp); regra RN-003 nas
[regras de negócio](especificacao/regras-de-negocio.md#1-acionamento-da-válvula-comandos); o recibo no
[contrato MQTT](contratos/).

**O que aprendi.** "Exatamente uma vez" não existe pronto numa rede; ele se constrói com idempotência e
confirmação durável dos dois lados.

---

## 4. Dividir 4.100 linhas em produção provando que nada mudou

**Contexto.** A função que aciona a válvula (uma Lambda em Python) era um arquivo único de ~4.100
linhas. Está em produção e controla um equipamento físico.

**Problema.** Dividir em módulos sem mudar o comportamento e sem reescrever os testes, porque mudar o
teste junto com o código tira a prova. Além disso, os testes trocam cerca de 30 nomes globais do
arquivo principal, e em Python essa troca não alcança uma função que mora em outro módulo.

**Decisão e ação.**
- Primeiro a rede de proteção: 93 testes de caracterização no CI antes de mexer.
- Primeira onda: só funções puras, movidas sem mudar uma linha; a árvore sintática (AST) de cada uma
  foi comparada com a versão anterior.
- Segunda onda: "raiz de composição". O corpo da função vai idêntico para o módulo, e o que ela lia do
  ambiente vira parâmetro. O arquivo principal injeta os valores na hora da chamada, então os testes
  continuam trocando os mesmos nomes. Uma prova por AST confere a mudança; ela foi testada com 7 erros
  de propósito e pegou todos.
- Deploy com versão imutável antes e depois, script de desfazer e volta automática se o teste de
  fumaça falhar.

**Resultado.** 30 funções em 5 módulos sem estado; o arquivo principal caiu de 3.880 para 3.241
linhas; nenhum teste de comportamento mudou; 0 erros em produção depois de cada etapa.

**Evidência.** [ADR 0009](adr/0009-composition-root-for-the-command-function.md);
[regras do pacote](../cloud/aws/lambdas/AgroSmart_V5_SendCommand/sendcommand/README.md); testes de guarda
em [`test_sendcommand_modulos.py`](../cloud/aws/tests/caracterizacao/test_sendcommand_modulos.py);
[CHANGELOG cmd 5.41.0 e 5.42.0](../CHANGELOG.md).

**O que aprendi.** Refatorar com segurança é provar a equivalência e ter a volta pronta antes de
precisar dela. Injeção de dependência não precisa de framework.

---

## 5. O cache que parecia um risco e não era

**Contexto.** O levantamento da conta AWS mostrou o autorizador da API com cache de 300 s, enquanto a
documentação dizia 0. A leitura óbvia: "um convidado revogado continua entrando por 5 minutos".

**Problema.** Decidir entre zerar o cache ou manter, com evidência e não por intuição.

**Decisão e ação.** Li o código antes de opinar. O autorizador só confere a assinatura do token e
libera a API; a sessão do convidado e a posse da estação são conferidas **pelas funções, a cada
pedido**. Listei o que o cache realmente muda e conferi na documentação da AWS um efeito colateral:
com cache ligado, faltar qualquer origem de identidade dá 401 sem chamar a função.

**Resultado.** Zerar o cache **não** encurtaria a revogação. O único efeito real é um token passar até
5 minutos depois de vencer. Mantive 300 s, registrei num ADR as condições para rever a decisão e
corrigi a documentação, que estava errada.

**Evidência.** [ADR 0006](adr/0006-api-authorizer-cache-300s.md); cenário Q-10 da
[arquitetura](arquitetura/README.md).

**O que aprendi.** Antes de "corrigir" uma configuração, descubra o que ela controla. A mudança
intuitiva pode ter custo e nenhum ganho.

---

## 6. A análise de falhas mostrou que a estação não sabe se a água saiu

**Contexto.** A estação já tinha várias proteções: teto de 15 minutos por acionamento, fechamento em
3 minutos sem nuvem, uma guarda independente da tarefa da válvula e um modo seguro. Parecia à prova de
falhas.

**Problema.** Verificar isso de forma sistemática, componente por componente, com prova para cada
reação.

**Decisão e ação.** Fiz uma FMEA (análise de modos de falha e efeitos) com 27 modos de falha: efeito,
reação automática, estado final, detecção e notas de gravidade, ocorrência e detecção. Usei uma
prioridade que destaca a falha grave e invisível, em vez do produto G×O×D, que esconde falhas graves
raras.

**Resultado.** As três prioridades altas tinham a **mesma causa**: o controle é de malha aberta. Sem
sensor de vazão, o sistema sabe o que mandou, não o que aconteceu (relé colado, válvula que não abre,
sensor de solo fora da terra). Um sensor de vazão barato fecha duas delas; ficou registrado para a
próxima geração, com uma conferência manual no runbook até lá. A mesma análise levou ao alarme por
e-mail de estação sem telemetria.

**Evidência.** [Modos de falha, seção 7](operacao/modos-de-falha.md#7-onde-investir-o-que-a-análise-mostrou);
[ADR 0010](adr/0010-local-fail-safe-valve.md); [runbooks](operacao/README.md).

**O que aprendi.** Camadas de proteção contra o software falhar não cobrem o hardware falhar. A análise
mostra onde a próxima peça rende mais.

---

## 7. Um valor de exemplo em maiúsculas derrubou 9 testes

**Contexto.** Este repositório público é gerado por um exportador que troca dados reais por valores de
exemplo ([ADR 0005](adr/0005-public-repo-generated-by-exporter.md)). No CI público, 42 dos 51 testes das
regras do Firestore passavam; no repositório de origem, 51 de 51.

**Problema.** Descobrir por que só no público, sem relaxar nenhum teste.

**Decisão e ação.** Li o log do CI. A regra compara `email.lower()` com o e-mail do dono, e o exportador
punha no lugar um marcador em **maiúsculas**. Nenhum e-mail em minúsculas pode ser igual a isso, então
todos os testes positivos do dono falhavam. Troquei o marcador por `owner@example.com` e fiz o teste
falhar cedo, com a causa escrita, se o e-mail da regra não estiver em minúsculas.

**Resultado.** 51 de 51 no CI público.

**Evidência.** [CHANGELOG repo 1.0.2](../CHANGELOG.md#repo-102--2026-12-09);
[testes das regras](../cloud/firebase/rules-tests/).

**O que aprendi.** Quando algo passa num ambiente e falha no outro, compare exatamente o que muda entre
os dois.

---

## 8. 8 alertas de vulnerabilidade e nenhum caminho até o site

**Contexto.** Ao ligar o Dependabot, o GitHub acusou 8 vulnerabilidades no site: 1 crítica e 7 altas.

**Problema.** Avaliar o risco de verdade, corrigir sem quebrar nada e registrar a análise.

**Decisão e ação.** Rastreei a origem: todas numa dependência indireta do SDK do Firebase usada só em
Node.js, numa parte que o site não usa. Conferi que a biblioteca **não entra no pacote do navegador**.
Mesmo assim fixei a versão corrigida (`overrides`), mudando só as linhas necessárias do lockfile, e
escrevi a análise de exposição no CHANGELOG.

**Resultado.** `npm audit` com 0 vulnerabilidades, todos os testes do site verdes e os 8 alertas
fechados automaticamente logo após a publicação. Alertas novos passam pelo mesmo processo, e uma rotina
semanal do CI confere as dependências fixadas contra as bases de vulnerabilidades.

**Evidência.** [CHANGELOG repo 1.2.1](../CHANGELOG.md#repo-121--2026-12-09);
[modelo de segurança](security.md).

**O que aprendi.** Severidade do alerta não é o mesmo que risco. Analise a exposição, registre a
análise e corrija mesmo assim.

---

Estes casos foram escritos a partir do diário de engenharia do projeto. Cada número vem de um teste, de
um log ou de uma medição registrada; se algum link de evidência parar de funcionar, o CI de
documentação reprova.

---

## 9. Um LIGAR atrasado não pode virar água agora

**Contexto.** Num teste de bancada de 16/12/2026, o roteador foi desligado de propósito e um LIGAR foi pedido pelo
site com a estação sem internet. O site desistiu de esperar aos 20 s e avisou. Mas o comando valia 120 s no servidor,
e a sessão MQTT persistente o entregou quando a rede voltou: a válvula abriu **32 a 62 s depois do clique**.

**Problema.** Para quem clicou, a rega "não aconteceu"; para a estação, era um comando válido. Num sistema com água
de verdade, uma intenção de um minuto atrás não pode virar rega agora, e a regra não pode morar só na tela (um
script com token válido não usa a tela).

**Decisão e ação** (SendCommand 5.47.0, todas no servidor):
- O LIGAR passou a valer **45 s**; DESLIGAR e atualização de firmware continuam com 120 s.
- Com a estação marcada como offline, o LIGAR é recusado **antes** de reservar ou publicar (HTTP 409
  `station_offline`). O DESLIGAR nunca é barrado.
- O reenvio do mesmo `command_id` só sai dentro da validade original; vencido, HTTP 409 `command_expired` e nada é
  publicado. Duas auditorias externas tinham apontado que o reenvio renovava o prazo.

**Resultado.** No ar desde 17/12/2026, com deploy em duas etapas (diagnóstico, confirmação, versão imutável e
desfazer pronto): LIGAR e DESLIGAR conferidos pelo site e 0 erros na função na hora seguinte. Custo zero: a recusa usa
o documento da estação que a transação já lia.

**Evidência.** Regra RN-004 nas [regras de negócio](especificacao/regras-de-negocio.md#1-acionamento-da-válvula-comandos);
[`test_sendcommand_v5_47_0.py`](../cloud/aws/tests/caracterizacao/test_sendcommand_v5_47_0.py) (relógio falso, inclusive
o reenvio vencido); seção `[cmd 5.47.0]` do [CHANGELOG](../CHANGELOG.md).

**O que aprendi.** Em sistema com efeito físico, a validade do comando é parte da segurança, não um detalhe de rede.
Quem decide é o servidor, e "repetir" nunca pode significar "pedir de novo com prazo novo".

