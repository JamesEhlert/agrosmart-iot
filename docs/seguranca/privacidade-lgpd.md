# Privacidade e LGPD: inventário de dados pessoais

**Versão:** 1.0 · **Data:** 2026-12-09 · **Base:** código deste repositório e inventário só leitura da
conta AWS da mesma data.

Este documento é o **registro das operações de tratamento** de dados pessoais do AgroSmart, no espírito
do art. 37 da Lei Geral de Proteção de Dados (Lei 13.709/2018): que dado pessoal existe, para quê,
onde fica, por quanto tempo, quem acessa e como se apaga. O formato segue os campos do modelo de
inventário publicado pelo governo federal (Guia de Inventário de Dados Pessoais), resumido para o porte
do projeto.

> **Natureza do projeto e limites desta análise.** O AgroSmart é um projeto pessoal de portfólio, sem
> fins comerciais, operado por uma pessoa física. Mesmo onde a LGPD poderia não se aplicar por completo,
> o projeto segue os princípios dela (finalidade, necessidade, segurança, transparência) como prática
> de engenharia. Esta é uma análise técnica, não um parecer jurídico.

## Sumário
- [1. Papéis](#1-papéis)
- [2. Que dados pessoais existem](#2-que-dados-pessoais-existem)
- [3. Inventário por operação](#3-inventário-por-operação)
- [4. O que o sistema não coleta](#4-o-que-o-sistema-não-coleta)
- [5. Transferência internacional](#5-transferência-internacional)
- [6. Medidas de segurança](#6-medidas-de-segurança)
- [7. Direitos dos titulares dos dados e como atender](#7-direitos-dos-titulares-dos-dados-e-como-atender)
- [8. Pendências](#8-pendências)

## 1. Papéis

| Papel na LGPD | Quem é no AgroSmart |
|---|---|
| **Controlador** (decide o tratamento) | O autor do projeto |
| **Operadores** (tratam em nome do controlador) | Amazon Web Services (região us-east-2, EUA) e Google Firebase (Firestore multirregião nos EUA, Auth, Hosting) |
| **Titulares dos dados** | O dono da estação (o próprio autor) e os **convidados** que recebem um passe temporário (por exemplo, recrutadores) |
| **Encarregado** | O próprio autor; contato pelo canal do [SECURITY.md](../../SECURITY.md) |

Para não confundir: no resto da documentação, "titular" quer dizer **o dono da estação**. Aqui, quando
se fala do conceito da lei, o texto diz "titular dos dados".

## 2. Que dados pessoais existem

| Dado | De quem | Classificação | Por que é pessoal |
|---|---|---|---|
| E-mail da conta Google | Dono | Pessoal | Identifica a pessoa |
| UID do Firebase | Dono | Pessoal (pseudônimo) | Liga ações a uma conta |
| Coordenadas da estação | Dono | Pessoal | Revelam onde a estação está (em geral, a casa do dono) |
| Histórico de comandos | Dono e convidado | Pessoal (pseudônimo) | Registra quem ligou a válvula e quando |
| Identificador da sessão do convidado | Convidado | Pessoal (pseudônimo) | Liga as ações de um convidado entre si |
| Endereço IP | Convidado e dono | Pessoal | Pode identificar a pessoa com dados do provedor de internet |
| Telemetria (solo, chuva, temperatura) | — | **Não pessoal** | Descreve o ambiente, não a pessoa; fica ligada à estação |

**Nenhum dado sensível** no sentido do art. 5º, II (saúde, origem racial, biometria, opinião política
etc.) é coletado.

## 3. Inventário por operação

| # | Operação | Dados | Finalidade | Base legal (art. 7º) | Onde fica | Retenção | Quem acessa |
|---|---|---|---|---|---|---|---|
| O1 | Login do dono | E-mail, UID | Autenticar e reconhecer o dono (o e-mail precisa estar verificado e bater com o do dono) | Execução do serviço a pedido do próprio titular dos dados (V) | Firebase Auth (Google) | Enquanto a conta existir | Dono; o autorizador confere o token a cada pedido |
| O2 | Cadastro da estação | Coordenadas, nome, fuso | Previsão do tempo para as agendas; fuso das agendas | Execução do serviço (V) | Firestore (`devices/{id}.settings`) | Enquanto a estação existir | Dono; a Lambda do agendador. **Convidado vê só 1 casa decimal (~11 km)** (RN-054) |
| O3 | Consulta da previsão do tempo | Coordenadas | Cancelar irrigação se a chuva for provável | Execução do serviço (V) | Enviadas à Open-Meteo em cada consulta; guardadas por hora só durante a execução | Nenhuma no AgroSmart | Agendador; a Open-Meteo recebe a coordenada |
| O4 | Passe de convidado | Identificador da sessão, validade, contadores de tentativa | Dar acesso temporário e revogável | Legítimo interesse (IX): demonstrar o sistema a quem o titular convida | Firestore (`private/demo_auth`, ninguém lê pelo site) | Até 240 min de sessão; o registro fica até o próximo passe | Só o backend |
| O5 | Limite de tentativas de resgate | IP como HMAC-SHA256 com chave secreta, truncado (desde a 5.43.0; antes, SHA-256 simples) | Barrar força bruta de passes (RN-051) | Legítimo interesse (IX): segurança | DynamoDB (`AgroSmart_RateLimit_V5`) e memória da Lambda | ~2 min (TTL); memória: até a Lambda reciclar | Só o backend |
| O6 | Comandos e histórico | UID ou sessão de quem pediu, papel, ação, horários, resultado | Auditoria: provar quem fez o quê; segurança | Legítimo interesse (IX) | Firestore (`commands`, `history`) | **Sem expiração hoje** (ver [pendências](#8-pendências)) | Dono (tudo); convidado (só leitura) |
| O7 | Logs das funções | UID (na função de comandos desde a 5.46.0 e na de leituras desde a 5.30.0, só os 8 primeiros caracteres + *hash*), sessão do convidado como *hash*, rota, resultado | Diagnóstico e detecção de abuso | Legítimo interesse (IX) | CloudWatch Logs (AWS) | **30 dias** (conferido no inventário) | Só o autor, com MFA |
| O8 | Log de acesso da API | Dados da requisição (incluindo o IP de origem) | Segurança e diagnóstico | Legítimo interesse (IX) | CloudWatch Logs (AWS) | **30 dias** (conferido no inventário) | Só o autor, com MFA |
| O9 | Registro das ações na conta AWS | Usuário administrador, IP de quem administra | Auditoria da conta | Legítimo interesse (IX) | CloudTrail + bucket próprio | 365 dias (regra de expiração do bucket) | Só o autor |
| O10 | Alertas por e-mail | E-mail do autor | Avisar sobre erros, custo e abuso | Execução do serviço (V) | Assinatura de tópicos SNS (AWS) | Enquanto a assinatura existir | AWS (entrega) |

**Cópias de segurança do Firestore (O2, O4 e O6).** Apagar um documento tira o dado do sistema na hora, mas não das cópias.
A volta por ponto no tempo guarda versões por 7 dias, e desde 2026-12-29 há também um backup diário guardado por 7 dias. Um
dado apagado ainda pode existir numa cópia por até uma semana, e depois some sozinho. As cópias ficam no mesmo provedor e só o
autor as acessa. Se uma cópia for restaurada, as exclusões pedidas nesse intervalo têm de ser refeitas.

## 4. O que o sistema não coleta

Por decisão de projeto (**minimização**, art. 6º, III):

- **Do convidado não se pede nada:** nem nome, nem e-mail, nem telefone. Todos os convidados usam a mesma
  conta técnica de demonstração, e o que separa uma sessão da outra é um identificador aleatório. Desde
  a versão 5.31.0 da função de comandos, o e-mail dessa conta técnica não é gravado em documentos novos
  (o perfil antigo, se ainda tiver o campo, está na pendência LGPD-05), e desde a 5.40.0 a conta é
  encontrada só pelo identificador, nunca pelo e-mail.
- Sem cookies de publicidade, sem rastreadores de terceiros, sem *analytics* no site.
- O IP nunca é gravado em claro nas tabelas: só como HMAC com chave secreta e por ~2 minutos (O5); nos
  logs da função de comandos, o mesmo HMAC. Sem a chave, esse pseudônimo não pode ser refeito a partir de
  um IP. Em claro, o IP aparece apenas no log de acesso da API, que expira em 30 dias.
- As coordenadas exatas não aparecem para o convidado nem em logs.

## 5. Transferência internacional

Os dados ficam em servidores nos **Estados Unidos**: AWS na região us-east-2 (Ohio) e o Firestore na
multirregião `nam5`. O enquadramento é o do art. 33 da LGPD (transferência a provedores que oferecem
garantias contratuais e de segurança). A escolha das regiões é técnica: a mesma região da AWS concentra
o IoT Core, as funções e o banco de telemetria, e o plano gratuito vale nelas.

## 6. Medidas de segurança

Resumo do art. 46 aplicado ao projeto. O detalhe está no [modelo de ameaças](modelo-de-ameacas.md).

| Medida | Onde |
|---|---|
| Criptografia em trânsito | HTTPS no site e na API; MQTT com TLS mútuo; buckets recusam acesso sem TLS |
| Criptografia em repouso | Padrão da AWS e do Google em tabelas, buckets e parâmetros (SecureString) |
| Controle de acesso | Regras do Firestore testadas (67 testes); posse da estação conferida no servidor; um papel IAM mínimo por função |
| Pseudonimização | IP como HMAC com chave secreta; sessão do convidado como *hash*; convidado sem dado de identificação |
| Minimização na visão do convidado | Coordenadas arredondadas; nenhum dado do dono |
| Registro e alerta | CloudTrail; 9 alarmes com aviso por e-mail (inclusive falha das regras do IoT, estação sem telemetria e proteção em modo de emergência); retenção de logs de 30 dias |
| Contas administrativas | MFA na raiz e no administrador; nenhuma chave de acesso de longo prazo |
| Repositório público | Exportador que barra e-mails, IPs, coordenadas e IDs antes de publicar |

## 7. Direitos dos titulares dos dados e como atender

| Direito (art. 18) | Dono | Convidado |
|---|---|---|
| Confirmação e acesso | O próprio dono vê tudo pelo site | Não há dado que identifique o convidado; o histórico mostra as ações da sessão |
| Correção | Configurações e agendas editáveis pelo site | — |
| Eliminação | Excluir registros comuns do histórico pelo site (os alertas de segurança ficam 30 dias, RN-061); estação e conta: pelo console, com backup antes. A cópia de segurança some em até 7 dias | Sem dado identificável a eliminar; IP em log expira em 30 dias e o *hash* em ~2 min |
| Revogação do consentimento / oposição | — | O passe expira sozinho; o dono pode revogar a sessão na hora |

Pedidos: pelo canal do [SECURITY.md](../../SECURITY.md). Prazo de resposta adotado: 15 dias (art. 19, II).

## 8. Pendências

| ID | O quê | Por quê | Status |
|---|---|---|---|
| P-04 | Trocar o *hash* simples do IP por HMAC com chave secreta | IPv4 tem poucas combinações; um SHA-256 simples pode ser revertido por tentativa | ✅ Comandos 5.43.0 (2026-12-09) |
| LGPD-01 | Expiração automática (TTL) dos comandos e do histórico no Firestore | Hoje não expiram; manter só o necessário para a auditoria | 🔲 planejado (FS-02) |
| LGPD-02 | ~~Expiração da telemetria bruta depois dos resumos~~ | Não é dado pessoal. Decidido em 2026-12-18 **não apagar**: os gráficos longos leem resumos de 15 minutos e a leitura bruta fica guardada para conferência e para estudos futuros ([ADR 0017](../adr/0017-fifteen-minute-rollups-for-long-charts.md), RN-083) | ✅ decidido: sem expiração |
| LGPD-03 | Página de privacidade no site (este conteúdo, resumido) | Transparência para o convidado antes de resgatar o passe | 🔲 |
| LGPD-04 | Conferir os campos exatos do log de acesso da API | Confirmar se há algo além do IP e dos dados da requisição | 🔲 próximo inventário |
| LGPD-05 | Conferir se o perfil da conta técnica de demonstração ainda guarda um e-mail de antes da 5.31.0 e, se sim, remover o campo | Minimização: o campo não é usado | 🔲 (leitura no Google Cloud Shell; remoção só com confirmação) |

Veja também: [modelo de ameaças](modelo-de-ameacas.md) · [modelo de dados](../especificacao/modelo-de-dados.md) ·
[papéis e permissões](../especificacao/papeis-e-permissoes.md).
