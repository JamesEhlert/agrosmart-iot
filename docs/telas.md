# Telas do site

> *English:* every screen of the web app, on a computer and on a phone. The images are **rendered from the
> code** by an automated browser with **sample data** (fictitious station, place and user): no real data,
> no production access. Real-world evidence of the station is in the [case studies](estudos-de-caso.md).

Todas as telas do site no computador (1440 × 900) e no celular (390 × 844, em 2×). As imagens são
**geradas a partir do código**: o Playwright abre o próprio site com o Firebase e a API simulados do
teste de ponta a ponta e dados **fictícios** (estação, local, titular e convidado de exemplo). Nenhum
dado real, nenhum acesso à produção, e o teste falha se algum pedido tentar sair da máquina.

- **Por que não print manual:** sai sempre da versão atual do site, com um comando, igual toda vez
  (relógio fixo em 15/12/2026 10:30) e sem risco de vazar nome, e-mail, local ou ID real.
- **Como gerar de novo:** `cd apps/web && npm ci && npm run prints` (cenas em
  [`apps/web/e2e/prints/`](../apps/web/e2e/prints/)).
- **O que não provam:** que a estação real funciona; isso está nos [estudos de caso](estudos-de-caso.md)
  e nos testes de bancada. Aqui é só a aparência e o comportamento da interface.

52 imagens. Os números agrupam as telas: 0x entrada, 1x Monitor, 2x gráficos e leituras, 3x agendas,
4x logs, 5x configurações, 6x avisos e busca, 7x sobre, 8x convidado, 9x tema claro.

## Entrar

Tela de entrada, aba Titular: o titular entra com a conta Google. A tela abre na aba Convidado, que é a que recrutadores e convidados usam.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/01-login.png" alt="Entrar no computador" width="640"> | <img src="images/telas/celular/01-login.png" alt="Entrar no celular" width="240"> |

## Entrar como convidado

É assim que a tela abre: o convidado digita o código do passe temporário gerado pelo titular (acesso limitado e com prazo).

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/02-login-convidado.png" alt="Entrar como convidado no computador" width="640"> | <img src="images/telas/celular/02-login-convidado.png" alt="Entrar como convidado no celular" width="240"> |

## Sobre o projeto (página pública)

Página aberta sem login, com as provas, as decisões e a linha do tempo do projeto.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/03-sobre-publica.png" alt="Sobre o projeto (página pública) no computador" width="640"> | <img src="images/telas/celular/03-sobre-publica.png" alt="Sobre o projeto (página pública) no celular" width="240"> |

## Monitor

Painel em tempo real: situação da estação, controle da válvula, sensores, previsão do tempo e água.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/10-monitor.png" alt="Monitor no computador" width="640"> | <img src="images/telas/celular/10-monitor.png" alt="Monitor no celular" width="240"> |

## Monitor (página inteira)

O Monitor de cima a baixo, com a saúde da estação e o consumo de água.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/11-monitor-inteiro.png" alt="Monitor (página inteira) no computador" width="640"> | <img src="images/telas/celular/11-monitor-inteiro.png" alt="Monitor (página inteira) no celular" width="240"> |

## Rega em andamento

Depois de "Iniciar irrigação", a tela só diz "Irrigando" quando a própria estação confirma (ACK).

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/12-monitor-regando.png" alt="Rega em andamento no computador" width="640"> | <img src="images/telas/celular/12-monitor-regando.png" alt="Rega em andamento no celular" width="240"> |

## Gráfico rápido de um sensor

Tocar num card de sensor abre o gráfico das últimas 24 h sem sair do Monitor.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/13-sensor-24h.png" alt="Gráfico rápido de um sensor no computador" width="640"> | <img src="images/telas/celular/13-sensor-24h.png" alt="Gráfico rápido de um sensor no celular" width="240"> |

## Previsão do tempo

Previsão de 7 dias e chance de chuva nas próximas horas (dados de exemplo).

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/14-previsao.png" alt="Previsão do tempo no computador" width="640"> | <img src="images/telas/celular/14-previsao.png" alt="Previsão do tempo no celular" width="240"> |

## Gráficos

Gráficos por sensor e período, com última leitura, mínima, média e máxima.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/20-graficos.png" alt="Gráficos no computador" width="640"> | <img src="images/telas/celular/20-graficos.png" alt="Gráficos no celular" width="240"> |

## Histórico de leituras

Tabela das leituras da estação, com filtros de período e exportação.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/21-leituras.png" alt="Histórico de leituras no computador" width="640"> | <img src="images/telas/celular/21-leituras.png" alt="Histórico de leituras no celular" width="240"> |

## Agendas

Regas agendadas por dia da semana, com pausa, filtros e resumo.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/30-agendas.png" alt="Agendas no computador" width="640"> | <img src="images/telas/celular/30-agendas.png" alt="Agendas no celular" width="240"> |

## Nova agenda

Formulário da agenda: horário, dias, duração e aviso de agenda sobreposta.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/31-agenda-nova.png" alt="Nova agenda no computador" width="640"> | <img src="images/telas/celular/31-agenda-nova.png" alt="Nova agenda no celular" width="240"> |

## Logs

Tudo o que a estação fez, por dia: regas, regas puladas (solo úmido, chuva), botão da caixa, ajustes e OTA.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/40-logs.png" alt="Logs no computador" width="640"> | <img src="images/telas/celular/40-logs.png" alt="Logs no celular" width="240"> |

## Auditoria de uma operação

Linha do tempo de um comando, do pedido no servidor à confirmação da estação, com os litros estimados.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/41-auditoria.png" alt="Auditoria de uma operação no computador" width="640"> | <img src="images/telas/celular/41-auditoria.png" alt="Auditoria de uma operação no celular" width="240"> |

## Configurações: Rega

Meta de umidade do solo, tempo padrão da rega e regras automáticas.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/50-config-rega.png" alt="Configurações: Rega no computador" width="640"> | <img src="images/telas/celular/50-config-rega.png" alt="Configurações: Rega no celular" width="240"> |

## Configurações: Local e previsão

Local da estação (fictício) usado na previsão do tempo.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/51-config-local.png" alt="Configurações: Local e previsão no computador" width="640"> | <img src="images/telas/celular/51-config-local.png" alt="Configurações: Local e previsão no celular" width="240"> |

## Configurações: Sensor e display

Calibração do sensor de solo, display e botão da caixa.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/52-config-estacao.png" alt="Configurações: Sensor e display no computador" width="640"> | <img src="images/telas/celular/52-config-estacao.png" alt="Configurações: Sensor e display no celular" width="240"> |

## Configurações: Firmware

Versão da estação e atualização remota assinada (OTA).

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/53-config-firmware.png" alt="Configurações: Firmware no computador" width="640"> | <img src="images/telas/celular/53-config-firmware.png" alt="Configurações: Firmware no celular" width="240"> |

## Configurações: Convidado

O titular gera e revoga o passe temporário do convidado.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/54-config-convidado.png" alt="Configurações: Convidado no computador" width="640"> | <img src="images/telas/celular/54-config-convidado.png" alt="Configurações: Convidado no celular" width="240"> |

## Avisos

Sino de avisos: marcar como lidos, dispensar e ir direto ao problema.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/60-avisos.png" alt="Avisos no computador" width="640"> | <img src="images/telas/celular/60-avisos.png" alt="Avisos no celular" width="240"> |

## Busca rápida (Ctrl K)

Paleta de comandos para ir a qualquer tela ou ação pelo teclado.

<img src="images/telas/computador/61-busca.png" alt="Busca rápida (Ctrl K) (computador)" width="640">

## Menu "Mais"

No celular, as páginas menos usadas ficam no menu "Mais" da barra inferior.

<img src="images/telas/celular/61-menu-mais.png" alt="Menu 'Mais' (celular)" width="240">

## Sobre o projeto

Arquitetura, provas e decisões, dentro do próprio site.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/70-sobre.png" alt="Sobre o projeto no computador" width="640"> | <img src="images/telas/celular/70-sobre.png" alt="Sobre o projeto no celular" width="240"> |

## Convidado: boas-vindas

Na primeira entrada, o convidado recebe um tour curto do que pode fazer.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/80-convidado-tour.png" alt="Convidado: boas-vindas no computador" width="640"> | <img src="images/telas/celular/80-convidado-tour.png" alt="Convidado: boas-vindas no celular" width="240"> |

## Convidado: Monitor

O convidado vê a estação e pode regar por pouco tempo; não vê o nome do local nem dados pessoais.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/81-convidado-monitor.png" alt="Convidado: Monitor no computador" width="640"> | <img src="images/telas/celular/81-convidado-monitor.png" alt="Convidado: Monitor no celular" width="240"> |

## Convidado: Configurações

Para o convidado, as configurações são só leitura.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/82-convidado-config.png" alt="Convidado: Configurações no computador" width="640"> | <img src="images/telas/celular/82-convidado-config.png" alt="Convidado: Configurações no celular" width="240"> |

## Monitor no tema claro

O mesmo Monitor no tema claro.

| Computador | Celular |
|---|---|
| <img src="images/telas/computador/90-monitor-tema-claro.png" alt="Monitor no tema claro no computador" width="640"> | <img src="images/telas/celular/90-monitor-tema-claro.png" alt="Monitor no tema claro no celular" width="240"> |
