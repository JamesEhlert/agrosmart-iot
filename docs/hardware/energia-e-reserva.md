# Energia e bateria de reserva

> **Estado: projeto aprovado, revisão 1.7 (2026-12-15). Ainda não montado.** Este documento descreve como a estação
> vai ser alimentada no jardim e como ela continua registrando leituras quando falta luz. Os números
> marcados como "a medir" saem dos [testes de bancada](#10-ajuste-e-testes-de-bancada); até lá valem como
> cálculo, não como prova. O resto do hardware (sensores, cartão, display, pinagem) está no
> [README de hardware](README.md).

> **Segurança elétrica.** A caixa junta 220 V, água e uma bateria de lítio. A parte de 220 V só é mexida
> com o DR desligado e precisa da revisão de um eletricista antes de ficar permanente. A bateria de lítio
> nunca é ligada sem a placa de proteção e o fusível.

## Sumário
- [1. O que este projeto resolve](#1-o-que-este-projeto-resolve)
- [2. Requisitos](#2-requisitos)
- [3. Arquitetura](#3-arquitetura)
- [4. Diagrama de ligação](#4-diagrama-de-ligação)
- [5. Como a troca para a bateria funciona](#5-como-a-troca-para-a-bateria-funciona)
- [6. Modos de energia e o papel do firmware](#6-modos-de-energia-e-o-papel-do-firmware)
- [7. Dimensionamento](#7-dimensionamento)
- [8. Ruído e robustez](#8-ruído-e-robustez)
- [9. Lista de ligações](#9-lista-de-ligações)
- [10. Ajuste e testes de bancada](#10-ajuste-e-testes-de-bancada)
- [11. Modos de falha](#11-modos-de-falha)
- [12. Decisões de projeto](#12-decisões-de-projeto)
- [13. Limites conhecidos](#13-limites-conhecidos)

## 1. O que este projeto resolve

Sem bateria, uma queda de luz apaga a estação e as leituras daquele período se perdem. Com uma bateria
ligada do jeito mais simples (direto no 5 V), aparecem três problemas:

1. O ESP32 continua ligado, mas a válvula é de 220 V: o relé fecha, nenhuma água sai e a estação
   registra "rega iniciada".
2. O carregador de lítio alimenta a estação e a bateria ao mesmo tempo. Ele nunca vê a corrente cair e
   nunca termina a carga, o que desgasta a célula.
3. A troca entre tomada e bateria reinicia o microcontrolador.

A solução usa peças comuns (um carregador com elevador de tensão, um diodo Schottky e alguns
resistores) e não depende do firmware para o que é crítico: sem tomada, a bobina do relé fica **sem
energia por fiação**.

## 2. Requisitos

| ID | Requisito | Como é atendido |
|---|---|---|
| EN-01 | Com tomada, alimentar ESP32, sensores, cartão, display e a bobina do relé com folga | Fonte 1 de 5 V com 2 A ou mais para a estação (pior caso calculado em 1,59 A) e Fonte 2 só para a bobina do relé (0,1 A) ([seção 7](#7-dimensionamento)) |
| EN-02 | Faltou luz: continuar lendo os sensores e gravando no cartão, sem reiniciar | Elevador da bateria em espera no mesmo trilho do ESP32 (V_SIS) e capacitor de 1000 µF |
| EN-03 | **Na bateria a válvula não pode ser acionada**, mesmo com erro de firmware | Bobina do relé alimentada só pela Fonte 2, ligada na mesma tomada: sem luz ela vai a 0 V |
| EN-04 | A estação precisa saber que está na bateria | Divisor de V_TOMADA no GPIO39 ("rede presente") |
| EN-05 | A estação precisa saber a carga da bateria | Divisor da célula no GPIO36 (já lido pelo firmware, opção `ENABLE_BATTERY_MONITOR`) |
| EN-06 | O regulador de 3,3 V do ESP32 precisa de pelo menos 4,5 V na entrada, nos dois modos | Fonte ajustada em 5,3 V e elevador ajustado 0,2 V abaixo do que chega da tomada |
| EN-07 | A bateria carrega sozinha e a carga termina | Com tomada, a estação é alimentada por D1; o carregador só carrega a célula |
| EN-08 | A célula de lítio fica protegida contra sobrecarga, descarga profunda e curto | Placa de proteção 1S e fusível de 2 A no fio positivo |
| EN-09 | Voltou a luz: retomar sozinha, inclusive com a bateria zerada | D1 alimenta a estação direto da tomada; não há botão nem estado a rearmar |
| EN-10 | O ruído do relé e da válvula não pode reiniciar o ESP32 nem sujar as leituras | Fonte própria para a bobina, com GND isolado pelo optoacoplador do módulo, capacitores locais, varistor na válvula, GND em estrela ([seção 8](#8-ruído-e-robustez)) |

## 3. Arquitetura

```mermaid
flowchart LR
  subgraph AC["Lado de 220 V CA"]
    REDE["Rede 220 V"] --> DR["DR 30 mA"]
    DR --> F1["Fusível 1 A"] --> K1C["Contato NA do relé"] --> VALV["Válvula 220 V"]
    DR --> FONTE["Fonte 1: 5 V, 2 A ou mais"]
    DR --> FONTE2["Fonte 2: 5 V só do relé"]
  end
  subgraph BT["Baixa tensão"]
    FONTE --> VT(["V_TOMADA: só existe com a tomada"])
    FONTE2 --> BOB["Bobina do relé (JD-VCC), GND próprio"]
    VT --> DIV1["Divisor R1/R2"] --> G39["GPIO39: rede presente"]
    VT --> CARR["Carregador de lítio (4056)"]
    VT --> D1["D1 Schottky"] --> VS(["V_SIS: tomada ou bateria"])
    CARR --> PROT["Fusível 2 A + proteção 1S"] --> CEL["Célula 18650"]
    PROT --> ELEV["Elevador de tensão"] --> VS
    PROT --> DIV2["Divisor R3/R4"] --> G36["GPIO36: tensão da bateria"]
    VS --> ESP["ESP32 DevKit V1 (pino 5V)"]
    ESP --> V33(["3,3 V: sensores, cartão, display"])
    ESP -- "GPIO26" --> OPTO["Entrada do relé (opto)"]
  end
  BOB -.-> K1C
  OPTO -.-> K1C
```

| Trilho | Tensão | De onde vem | O que alimenta |
|---|---|---|---|
| **V_TOMADA** | 5,0 a 5,3 V; 0 V sem tomada | Fonte 1 | Carregador da bateria, sinal de rede presente, D1 |
| **V_SIS** | 4,5 a 5,0 V | V_TOMADA por D1, ou o elevador da bateria | Pino 5V (VIN) do ESP32 |
| **V_BAT** | 3,0 a 4,2 V | Célula de lítio, depois da proteção | Elevador e divisor do GPIO36 |
| **3,3 V** | 3,3 V | Regulador da DevKit | Sensores, cartão, display, relógio, entrada do relé |
| **GND** | 0 V | Um borne só, em estrela | Tudo da estação |
| **5V_R** (V_RELE) | 5,0 V; 0 V sem tomada | Fonte 2 | Só o JD-VCC (bobina) do módulo relé, com C1 e C2 |
| **GND_R** (GND_RELE) | 0 V do relé | Fonte 2 | Só o GND do lado da bobina. **Não** se liga ao GND da estação: entre os dois lados só passa luz, no optoacoplador |

## 4. Diagrama de ligação

[![Diagrama de energia: fonte de 5 V e trilho V_TOMADA à esquerda, carregador, proteção e célula no centro, diodo D1 e trilho V_SIS até o ESP32 à direita, lado de 220 V e módulo relé embaixo](energia-reserva.svg)](energia-reserva.svg)

Clique na imagem para abrir em tamanho real.

O desenho é **gerado por código** a partir de [`esquema/energia.json`](esquema/energia.json), que é a
lista de ligações em formato legível por pessoas e por ferramentas (cada fio é um par `de` → `para`).
O [`esquema/energia.py`](esquema/energia.py) confere, no CI:

- os GPIOs já definidos (26 e 36) contra o
  [`board_pins.h`](../../firmware/station/include/config/board_pins.h) do firmware;
- que o GPIO39, reservado aqui, ainda não é usado por outra função no firmware;
- que toda ligação aponta para uma peça ou trilho que existe, e que nenhuma peça ficou sem fio;
- que o SVG guardado é o que o gerador produz (ninguém editou o desenho à mão).

```bash
python3 docs/hardware/esquema/energia.py verificar   # também roda dentro de "esquema.py verificar"
python3 docs/hardware/esquema/energia.py gerar       # regrava o SVG depois de editar energia.json
```

## 5. Como a troca para a bateria funciona

A técnica se chama **caminho de energia com diodo** (em inglês, *diode-OR*): duas fontes chegam ao
mesmo ponto e quem tiver a tensão maior alimenta a carga.

1. **Com tomada.** V_TOMADA está em 5,3 V. Depois de D1 chegam cerca de 4,95 V em V_SIS. O elevador
   da bateria está ajustado para 4,75 V: como o trilho já está acima disso, ele fica **em espera** (não
   chaveia e não tira corrente da célula). O carregador vê só a bateria, carrega e termina a carga.
2. **Faltou luz.** A fonte para e V_TOMADA cai. Quando V_SIS desce a 4,75 V, o elevador começa a
   chavear e segura o trilho. O capacitor C3 (1000 µF) cobre os milésimos de segundo da passagem. O
   ESP32 não reinicia.
3. **Enquanto falta luz.** D1 fica bloqueado: a bateria alimenta V_SIS, mas **não volta** para
   V_TOMADA. A bobina do relé e o carregador ficam sem energia e o GPIO39 lê zero.
4. **Voltou a luz.** V_TOMADA sobe, D1 volta a conduzir, o elevador volta para a espera e o
   carregador repõe a carga.

Três detalhes que fazem isso funcionar:

- **O elevador fica abaixo da tomada, nunca acima.** Se ele fosse ajustado para mais do que chega da
  tomada, alimentaria a estação o tempo todo, a bateria nunca descansaria e o carregador nunca
  terminaria a carga.
- **D1 é um diodo Schottky** (1N5822) porque a queda dele é de 0,3 a 0,4 V, metade da de um diodo
  comum. Cada décimo de volt conta: veja o [orçamento de tensão](#orçamento-de-tensão).
- **R6 (1 kΩ) descarrega V_TOMADA.** Um Schottky quente deixa passar um pouco de corrente ao
  contrário (corrente de fuga). Sem R6, essa fuga manteria V_TOMADA "flutuando" alto e a estação leria
  "rede presente" estando na bateria. Com R6, o trilho vai a menos de 1 V.

## 6. Modos de energia e o papel do firmware

Esta seção diz **o que a estação e o supervisor fazem com a energia que têm**. A fiação já garante a
parte de segurança (na bateria a válvula não abre, porque a bobina do relé fica sem energia). O
firmware cuida do resto: medir a bateria, economizar, avisar o supervisor e dormir antes que a
célula acabe com o cartão de memória sendo gravado.

> **Por que dormir antes de acabar?** O elevador MT3608 segura os 5 V até a célula cair a uns 2 V.
> Então o ESP32 **não vê** a bateria acabando: tudo funciona normalmente até a proteção da célula
> cortar de uma vez, em cerca de 2,4 V. Se esse corte pegar o cartão no meio de uma gravação, o
> arquivo pode corromper. Por isso o firmware precisa medir a célula e parar **antes**.

### 6.1 Estados de energia

```mermaid
stateDiagram-v2
  [*] --> Tomada
  Tomada --> Bateria: V_TOMADA caiu (GPIO39 baixo)
  Bateria --> Tomada: V_TOMADA voltou
  Bateria --> Economia: célula abaixo de 3,60 V
  Economia --> Tomada: V_TOMADA voltou
  Economia --> Dormindo: célula abaixo de 3,45 V
  Dormindo --> Tomada: V_TOMADA voltou (acorda pelo GPIO39)
  Dormindo --> Desligada: proteção corta (cerca de 2,4 V)
  Desligada --> Tomada: V_TOMADA voltou (boot normal)
```

Regras da máquina de estados (FW-PWR-STATE-01):

- Na bateria os estados **só descem** (Bateria → Economia → Dormindo). Quando a estação desliga o Wi-Fi
  e o display, o consumo cai e a tensão da célula sobe um pouco; sem essa regra ela voltaria para
  "Bateria", religaria tudo, a tensão cairia de novo, e assim por diante. Só a volta da tomada faz
  subir.
- Cada troca pede **3 leituras seguidas** do mesmo lado do limite, com uma leitura a cada 30 s, e
  **0,05 V de histerese** (diferença entre o limite de entrar e o de sair).
- Ao ligar (boot) sem tomada e com a célula abaixo de 3,45 V, a estação vai direto para "Dormindo",
  sem ligar o Wi-Fi: um reinício no fim da bateria não pode gastar o pouco que resta.

| Estado | Quando | Estação (ESP32) | Supervisor (ESP32-C3) |
|---|---|---|---|
| **Tomada** | GPIO39 lê "presente" | Normal. A bateria carrega; a porcentagem não aparece (veja 6.3) | Normal: vigia o sinal de vida |
| **Bateria** | Sem tomada e célula ≥ 3,60 V | Recusa LIGAR e a rega de emergência local ("sem rede elétrica"); **desliga o Wi-Fi** (o roteador do jardim também fica sem luz); apaga o display (o botão ainda acende por 5 min); grava as leituras só no cartão, no intervalo normal; registra o início da queda | Normal |
| **Economia** | Sem tomada e célula < 3,60 V | Tudo do estado Bateria, mais: CPU a 80 MHz; leituras a cada 30 min em vez de 15; display não acende nem pelo botão | Normal |
| **Dormindo** | Sem tomada e célula < 3,45 V | Grava a última leitura e o evento "dormindo por bateria", fecha os arquivos do cartão, **avisa o supervisor** (6.5) e entra em sono profundo. Acorda **só** quando a tomada volta (GPIO39 alto) | Recebe o aviso, desarma e também dorme. Acorda quando o sinal de vida da estação volta |
| **Desligada** | A proteção da célula cortou | Nada: tudo sem energia | Nada |

Na volta da tomada a estação acorda (ou continua acordada), espera o roteador ligar (1 a 2 min), liga
o Wi-Fi e envia a fila do cartão: a nuvem recebe as leituras da queda inteira e os eventos de início
e fim, com a menor tensão da célula (6.6).

### 6.2 Como a tensão da célula é medida

Os dois microcontroladores medem a célula, **cada um com o seu divisor**. Assim cada um sabe da
bateria mesmo que o outro esteja travado (é a mesma ideia de vigia mútua do supervisor).

| | Estação | Supervisor |
|---|---|---|
| Divisor | R3 100 kΩ / R4 100 kΩ + C6 100 nF | R7 100 kΩ / R8 100 kΩ + C7 100 nF |
| Pino | GPIO36 (ADC1, funciona com o Wi-Fi ligado) | GPIO0 do C3 (ADC1) |
| Na entrada do pino | 2,10 V com a célula cheia (4,2 V) | igual |
| Consumo do divisor | 21 µA | 21 µA |

Detalhes que fazem a leitura ser confiável:

- **Faixa do conversor.** Com 11 dB de atenuação o ADC do ESP32 é preciso de 0,15 a 2,45 V. O divisor
  por 2 põe a célula cheia em 2,10 V, dentro da faixa e com folga.
- **Calibração de fábrica.** A leitura usa `analogReadMilliVolts`, que aplica a calibração gravada no
  chip (eFuse). Depois da montagem, uma medição com o multímetro na célula define um fator de
  correção (`BATTERY_CAL_GAIN`, padrão 1,000), porque os resistores têm 1 % de tolerância.
- **Ruído.** O capacitor de 100 nF fica **junto do pino** e cada leitura é a mediana de 9 amostras
  (já existe em `readBatteryPinMv`), seguida de uma média móvel.
- **Queda sob carga.** A célula tem resistência interna: com corrente saindo, a tensão no borne fica
  abaixo da tensão "em repouso" que a tabela da seção 6.3 usa. Na bateria a estação está sem Wi-Fi e
  puxa uns 0,3 A, o que dá uma queda de uns 0,03 a 0,05 V somando célula, proteção, fusível e fios. Os
  limites da seção 6.4 já são de tensão **sob carga**; a queda real é medida no TB-E10.
- **Fio protegido.** R3 e R7 ficam junto do borne BAT+, não perto dos microcontroladores: se um fio
  do divisor encostar no GND, a corrente passa por 100 kΩ e nada acontece.
- **Divisor que o titular já tem montado.** Serve no lugar de R3/R4 se atender a três regras: a célula
  cheia (4,2 V) não pode passar de 2,45 V no pino (razão de divisão de 1,72 ou mais); a resistência
  total deve ficar entre 20 kΩ e 1 MΩ; e o capacitor deve ser cerâmico ou de filme (eletrolítico tem
  fuga, que vira erro de leitura). A razão vai em `BATTERY_DIVIDER_RATIO`.
  O divisor do titular (fotos de 14/12) tem dois resistores de filme metálico de 1 % (corpo azul) e um
  capacitor **eletrolítico de 22 µF / 25 V**. Pelas faixas, os resistores parecem ser de **220 kΩ**
  cada (vermelho, vermelho, preto, laranja, marrom), o que daria razão 2 e 440 kΩ no total: os
  resistores servem. O capacitor não: a fuga de um eletrolítico passa pelos 110 kΩ do divisor e
  pode desviar a leitura em até ~0,1 V na célula, variando com o calor e a idade, justo na faixa onde
  ficam os limites de economia e sono. **Decisão:** usar os divisores novos (100 kΩ / 100 kΩ +
  100 nF cerâmico) nos dois microcontroladores. O divisor do titular pode servir na bancada, ou no
  projeto se o capacitor for trocado por um cerâmico de 100 nF e os resistores forem confirmados
  com o multímetro.

### 6.3 De tensão para porcentagem

A curva de uma célula de lítio não é uma reta: entre 3,6 V e 3,9 V ela é quase plana, e 0,1 V ali
vale uns 40 % de carga. Por isso a porcentagem sai de uma **tabela de tensão em repouso** com
interpolação, não de uma conta linear (a conta linear atual vai ser trocada, FW-BAT-SOC-01).

| Tensão (V) | 4,20 | 4,00 | 3,90 | 3,80 | 3,70 | 3,60 | 3,50 | 3,40 | 3,30 | 3,00 |
|---|---|---|---|---|---|---|---|---|---|---|
| Carga aproximada | 100 % | 78 % | 65 % | 52 % | 38 % | 22 % | 12 % | 5 % | 2 % | 0 % |

Tabela genérica de célula Li-ion; a curva real desta célula sai do TB-E10 (descarga completa com
uma leitura por minuto) e substitui a genérica. Mesmo assim, a porcentagem por tensão é uma
**estimativa**: erra 10 % ou mais no meio da curva. Por isso:

- a porcentagem é arredondada para múltiplos de 5 % e só aparece **na bateria**;
- **com tomada** o carregador segura a célula em até 4,2 V, e a tensão não diz a carga. A estação
  informa só "carregando" ou "cheia" (cheia = 4,15 V ou mais, estável por 10 min);
- as **decisões** (economia, dormir) usam a **tensão**, não a porcentagem.

### 6.4 Limites e por que cada um

| Tensão sob carga | Nome | Carga aproximada | Por quê |
|---|---|---|---|
| ≥ 4,15 V com tomada | Cheia | ~100 % | O carregador termina a carga em 4,2 V |
| < 3,60 V | Entra em **economia** | ~20 % | Limite sugerido pelo titular. Dormir aqui jogaria fora uns 20 % da célula (horas de leituras); economizar a partir daqui estica o que resta |
| < 3,50 V | Marca `battery_low` | ~12 % | Já existe (BAT-01); só aparece nas leituras |
| < 3,45 V | **Dorme** | ~8 % | Sobra carga para as horas de sono (6.7) e para a curva cair devagar até a proteção, sem pegar o cartão gravando |
| 3,30 V | 0 % na porcentagem | ~2 % | Também é o limite de "não ligar" no boot sem tomada |
| ~2,4 V | Proteção corta | 0 % | Placa de proteção da célula (DW01: corta em 2,40 V e só religa com o carregador) |

Os limites são constantes no `app_config.h` (`BATTERY_ECO_V`, `BATTERY_SLEEP_V`, `BATTERY_LOW_V`,
`BATTERY_EMPTY_V`) e os mesmos valores vão no firmware do supervisor.

### 6.5 Como os dois microcontroladores trocam a informação

Os fios entre eles já existem no projeto do supervisor: **D4** (sinal de vida da estação para o C3)
e **D13** (sinal de vida do C3 para a estação). Nada de fio novo para conversar; só padrões novos no
D4 (WDX-SLEEP-01):

| Padrão no D4 | Significado | O que o C3 faz |
|---|---|---|
| Troca de nível a cada 10 s | "Estou viva" (já projetado) | Continua vigiando |
| Rajada: 5 trocas em menos de 1 s (a estação manda 0,1,0,1,0,1,0 com 100 ms por passo e deixa o D4 em 0) | "Vou dormir de propósito" | Desarma (como no boot: só volta a vigiar depois de 3 trocas normais), espera o fio ficar parado 500 ms e dorme |
| Parado por 5 min, sem rajada antes | Estação travada | Reinicia a estação (já projetado, no máximo 3 por hora) |

E o que cada um faz com a medição dele:

- **Estação travada no fim da bateria.** Se o C3 medir menos de 3,45 V e a estação estiver sem sinal
  de vida, ele ainda dá **um** reinício: a estação liga, vê a bateria crítica e vai dormir do jeito
  certo (fechando o cartão). Depois disso o C3 dorme também. Ele **nunca** segura o EN da estação para
  desligá-la de vez; essa regra do supervisor continua.
- **C3 dormindo.** Sono profundo com despertar pelo GPIO3 (o pino que recebe o D4) em nível alto: quando
  a estação acorda e volta a trocar o D4, o C3 acorda junto. Também acorda por tempo a cada 30 min
  para medir a célula; abaixo de 3,30 V ele para de acordar por tempo.
- **Estação dormindo.** Sono profundo com despertar pelo GPIO39 (rede presente) em nível alto. O
  GPIO39 é um pino que funciona no sono profundo.
- **A estação sabe do C3** pelo D13 (`sys.wdx`, já projetado): ok, ausente ou irregular. A estação
  não precisa da porcentagem do C3, e o C3 não precisa da porcentagem da estação: cada um mede a
  sua, e o único combinado entre eles é o aviso de sono.

### 6.6 O que vai para a nuvem

A nuvem só recebe quando a tomada e o roteador voltam (na bateria o Wi-Fi fica desligado). As
leituras feitas na bateria ficam no cartão e sobem depois, na ordem, com a hora do relógio DS3231.

| Campo ou evento | Valores | Situação |
|---|---|---|
| `battery_v`, `battery_pct`, `battery_present`, `battery_low` | tensão, % (só na bateria), sim/não | Já existem (BAT-01), desligados por padrão |
| `pwr_src` | `mains` ou `battery` | Novo (TEL-PWR-01) |
| `pwr_mode` | `normal`, `battery`, `eco` | Novo |
| `bat_state` | `charging`, `full`, `discharging` | Novo |
| Evento `power_lost` / `power_restored` | hora, duração da queda, menor tensão da célula | Novo; vira histórico de quedas de energia |
| Evento `battery_sleep` | hora e tensão | Novo |

O alarme de "estação offline" da nuvem dispara normalmente durante uma queda de energia longa (sem
roteador não há como avisar antes); depois da volta, o evento `power_restored` explica o que houve.
Mostrar a bateria e as quedas no site fica para depois (WEB-BAT-01).

### 6.7 Consumo no sono e o que dá para melhorar

No sono profundo o ESP32 gasta microampères, mas a placa toda não: o regulador da DevKit continua
ligado e alimenta os sensores, e as placas têm LEDs de "ligado". Estimativa (a medir no TB-E14):

| Parte | Consumo estimado no sono |
|---|---|
| Regulador 1117 da DevKit (corrente própria) e LED da DevKit | 5 a 8 mA |
| Sensores no 3,3 V (solo, chuva, UV, luz, com os LEDs dos módulos) | 8 a 15 mA |
| Cartão, relógio, display apagado, LED do módulo relé | 1 a 4 mA |
| Supervisor C3 dormindo (LED de ligado incluído) | 1 a 3 mA |
| **Total no V_SIS** | **cerca de 20 mA, ou 0,1 W** |

Com 8 % da célula sobrando em 3,45 V, isso dá umas 8 horas de sono antes de a proteção cortar. É
tempo de sobra para o objetivo (fechar o cartão em segurança), mas não guarda a carga por dias.
Se um dia isso importar, a melhoria é de hardware (HW-PWR-06, opcional): tirar os LEDs de "ligado"
das plaquinhas e alimentar os sensores por uma chave (um transistor MOSFET) comandada pelo ESP32.

### 6.8 O que já existe e o que falta

| Item | Situação |
|---|---|
| Leitura da bateria no GPIO36 com mediana e média móvel ([`battery_math.h`](../../firmware/station/include/core/battery_math.h), BAT-01) | Pronto, desligado por padrão (`ENABLE_BATTERY_MONITOR=0`) |
| Fila durável no cartão, que guarda as leituras sem internet e envia tudo na volta | Pronto |
| Leitura do GPIO39 (FW-PWR-MAINS-01): presente a partir de 2,4 V no pino (V_TOMADA acima de 4,1 V), ausente abaixo de 1,5 V, 3 leituras seguidas | Planejado |
| Máquina de estados de energia (FW-PWR-STATE-01) e sono por bateria (FW-PWR-LOWBAT-01) | Planejado |
| Porcentagem por tabela e "carregando/cheia" (FW-BAT-SOC-01) | Planejado |
| Divisor e regras de bateria no supervisor (SUP-BAT-01) e aviso de sono (WDX-SLEEP-01) | Planejado |
| Campos e eventos de energia na nuvem (TEL-PWR-01) | Planejado |

Tudo o que é firmware entra por atualização remota depois da montagem. Até lá, a trava da válvula
já vale, porque ela está na fiação.

## 7. Dimensionamento

### Orçamento de corrente

| Carga | Trilho | Típico | Pico |
|---|---|---|---|
| ESP32 com Wi-Fi | V_SIS | 120 mA | 400 mA |
| Cartão, display e sensores (pelo 3,3 V) | V_SIS | 50 mA | 150 mA |
| Supervisor ESP32-C3 (U3), sem rádio, 80 MHz com sono leve, regulador próprio | V_SIS | 5 mA | 25 mA |
| **Subtotal de V_SIS (passa por D1)** | | **175 mA** | **575 mA** |
| Carregador da bateria (só depois de uma queda) | V_TOMADA | 0 | 1.000 mA |
| R6 e divisores | V_TOMADA | 5 mA | 5 mA |
| **Total na Fonte 1** | | **≈ 0,18 A** | **≈ 1,59 A** |
| Duas bobinas do relé (canais 1 e 2, JQC-3FF-S-Z, 5 V) e LEDs do módulo | 5V_R (**Fonte 2**) | 0 | 160 mA |

O pior caso da Fonte 1 (Wi-Fi transmitindo e bateria recarregando do zero, juntos) pede 1,59 A. Uma
fonte de 2,4 A trabalha a 66 % nesse instante e a 8 % no dia a dia. A Fonte 2 só vê as duas bobinas
do [corte bipolar](#9-lista-de-ligações): 160 mA, e qualquer fonte de 5 V com 0,5 A ou mais sobra.

Na bateria, a bobina e o carregador estão sem energia: o elevador entrega só os 175 mA típicos (575 mA
de pico) de V_SIS. Com a célula em 3,3 V e 85 % de rendimento, isso é 0,30 A médios e 0,97 A de pico
saindo da célula, dentro dos 3 A da proteção e dos 2 A do fusível.

### Orçamento de tensão

O regulador de 3,3 V da DevKit é linear (família 1117) e precisa de cerca de 1,1 V a mais na entrada.
Medido na estação de referência: com 4,15 V na entrada a saída caiu para 3,0 V; com 4,75 V ficou em 3,29 V. Por isso o requisito
EN-06 é **V_SIS ≥ 4,5 V nos dois modos**.

| Ponto | Fonte fixa em 5,0 V | Fonte ajustada em 5,3 V |
|---|---|---|
| V_TOMADA no borne | 5,00 V | 5,30 V |
| Queda em D1 (0,35 V a 0,3 A) | −0,35 V | −0,35 V |
| **V_SIS com tomada** | **4,65 V** | **4,95 V** |
| Ajuste do elevador (0,2 V abaixo) | 4,45 V: **não atende** | **4,75 V** |
| Folga sobre os 4,5 V, na bateria | nenhuma | 0,25 V |

Conclusão: com uma fonte fixa de exatamente 5,0 V a janela não fecha. A fonte precisa entregar **pelo
menos 5,05 V no borne, com carga**, e o ideal é uma fonte ajustável em **5,3 V**. Fontes de trilho DIN
costumam ter esse ajuste. O valor final sai da medição do [passo 4](#10-ajuste-e-testes-de-bancada).

O fio da fonte até o borne entra na conta: 1 m de cabo USB fino (28 AWG) tem cerca de 0,4 Ω ida e
volta e perde 0,6 V com 1,5 A. Use fio de 0,5 mm² ou mais, o mais curto possível.

### Quais fontes usar

| Onde | Fonte 1 (estação, sensores e bateria) | Fonte 2 (só a bobina do relé) |
|---|---|---|
| Bancada | Carregador USB de marca, certificado, 5 V 3 A (na estação de referência: Motorola MC-207 de 20 W), ligado por adaptador USB macho com borne de parafuso | Um segundo carregador igual ao da Fonte 1 |
| Jardim (rev. 1.6) | O mesmo carregador, dentro da caixa vedada, numa tomada de sobrepor, preso com abraçadeira | O segundo carregador, do mesmo jeito |
| Jardim, melhoria futura | Fonte de trilho DIN 5 V 2,4 A **ajustável** (ex.: Mean Well HDR-15-5) em **5,3 V** | Outra fonte igual, em 5,0 V |

**Carregador "turbo" na bancada.** Esses carregadores só sobem para 9, 10 ou 12 V depois de uma conversa
pelos fios de dados (D+ e D−) com o aparelho. No adaptador com borne (ou num cabo USB cortado, usando só o
vermelho e o preto), esses fios ficam sem ligar: o
carregador fica sempre em 5 V. **Nunca** use uma placa "gatilho" de carga rápida (*QC/PD trigger*): 10 V
no trilho queimariam o ESP32. Se o [passo 1](#10-ajuste-e-testes-de-bancada) medir menos de 5,05 V com
carga, a estação segue com o elevador ajustado em 4,5 V, anotado (folga menor). Abaixo de 4,95 V, o plano
C é uma fonte de 12 V com um abaixador LM2596 ajustado em 5,3 V e o trimpot travado com cola.

**Carregador no jardim: o que se aceita e como fica coberto.** A fonte DIN é o ideal (ajuste fino de
tensão, −30 a +70 °C, bornes de parafuso), mas custa várias vezes mais que um carregador que já se tem.
Na instalação de referência os carregadores vão para o jardim, com três cuidados: a etiqueta diz "usar
somente em ambiente seco", então eles ficam dentro da caixa vedada, na sombra, com sílica gel; a tensão é
fixa em 5 V, então o passo 1 mede com carga antes de tudo; e um plugue mal encaixado já derrubou a estação
na bancada, então cada carregador fica preso à tomada com abraçadeira.

### Quem gera cada tensão na placa de expansão

A placa de expansão tem um regulador próprio (família 1117), mas ele só trabalha quando a energia
entra pelo **jack DC de 6,5 a 16 V**. Este projeto não usa o jack, então esse regulador fica parado.

| Tensão | De onde vem | Caminho |
|---|---|---|
| **5 V** (fileira "5V" e pino VIN da DevKit) | V_SIS, direto | O borne V_SIS entra num pino "5V" da placa de expansão, que é só trilha de cobre até o VIN da DevKit: nenhum regulador no meio |
| **3,3 V** (fileira "3V", pinos V com o jumper em 3,3 V, chip ESP32) | Regulador 1117 **da própria DevKit**, a partir do VIN | Esse regulador alimenta o ESP32, os sensores, o cartão, o display, o relógio e a entrada do módulo relé |
| **3,3 V do supervisor ESP32-C3** | Regulador **da placa do C3**, a partir do V_SIS (ponte J2) | Separado de propósito: se o regulador da DevKit cair, o vigia continua vivo. Os dois 3,3 V **nunca** se ligam. Os fios de sinal do supervisor (D4, D13 e EN) ficam no projeto dele; aqui entra só a alimentação |

O **jumper "3.3V / 5V"** da placa de expansão escolhe a tensão dos pinos V (o do meio) em cada
fileira de GPIO. Ele fica **sempre em 3,3 V**: em 5 V, um sensor analógico pode mandar mais de
3,3 V a um GPIO, e um módulo I²C com resistores de pull-up ligados aos 5 V põe 5 V nos GPIO21/22.
Nos dois casos o ESP32 pode queimar.

Com o cabo USB do computador ligado na DevKit (monitor serial na bancada), nada muda: a DevKit
tem um diodo na entrada USB e o V_SIS, mais alto, continua alimentando a estação.

### Sinais para o ESP32

| Sinal | Divisor | No pino | Limite do pino |
|---|---|---|---|
| Rede presente (GPIO39) | 100 kΩ em cima, 100 kΩ + 47 kΩ em série embaixo (× 0,595) | 2,98 V com 5,0 V; 3,15 V com 5,3 V; 0 V sem tomada. Acima dos ~2,5 V que o pino precisa para acordar a estação do sono | 3,3 V (V_TOMADA até 5,55 V) |
| Bateria (GPIO36) | 100 kΩ + 100 kΩ (÷ 2) | 2,10 V com a célula cheia (4,2 V); 1,65 V em 3,3 V | cerca de 3,1 V (faixa do ADC) |

Cada pino leva um capacitor cerâmico de 100 nF ao GND, junto da placa: o divisor tem resistência
alta e o capacitor é quem entrega a carga que o conversor analógico pede a cada leitura. O divisor da
bateria consome 21 µA, desprezível.

### Bateria: carga, autonomia e vida útil

| Item | Valor | Origem |
|---|---|---|
| Célula | 18650 Li-ion, 3,6 V nominais, 3200 mAh, com placa de proteção 1S presa a ela | Folha de dados do fabricante; proteção conferida na bancada (passo 2) |
| Placa de proteção (BMS) | **A que já vem presa na célula**: chip **DW01** + duplo MOSFET **8205A** (marcação `8205A L30518A`, cerca de 25 mΩ por MOSFET). Corta a carga em cerca de 4,3 V, a descarga em 2,40 V (só volta com o carregador ligado), a sobrecorrente em cerca de 2,5 a 3 A (0,15 V sobre os dois MOSFETs) e o curto franco em microssegundos. Bornes B+/B− na célula, saída P− | Chips lidos no microscópio USB (14/12); folhas de dados do DW01 e do 8205A. Uma placa reserva (DW01HA + 2× NTD4804N) fica guardada: com MOSFETs de ~5 mΩ ela só dispara em 10 a 15 A, por isso não é a escolhida |
| Quem limita a corrente | **O fusível F2 de 2 A primeiro, a BMS em ~3 A depois** | O consumo normal da célula é de 0,3 A (pico de 1 A). O F2 abre antes da BMS e continua protegendo se um MOSFET da BMS falhar em curto, que é o jeito mais comum de um MOSFET falhar. São duas barreiras independentes |
| Carregador e elevador | Placa HW-357B: carregador linear **4056D** (1 A, família TP4056), controlador de elevação **MT3608** (marcação `B628`; chave interna de 4 A; trabalha com entrada de 2 a 24 V) e diodo de saída **SS36** (3 A, 60 V) | Chips lidos com microscópio USB; folha de dados do MT3608 |
| Carga | 1 A (0,31 C), tensão final 4,2 V; recarga completa em cerca de 4 h | Carregador 4056 com resistor de programação de 1,2 kΩ; a célula aceita 0,5 C como carga padrão |
| Temperatura de carga permitida | 0 a 45 °C | Folha de dados da célula |
| Energia utilizável | 11,5 Wh nominais; cerca de 8,8 Wh em V_SIS (90 % até 3,3 V, elevador a 85 %) | Cálculo |
| Autonomia com Wi-Fi ligado | **cerca de 18 h** (consumo de 0,48 W, com o supervisor) | Cálculo; um ensaio informal com esta célula e a estação enviando leituras durou cerca de 20 h |
| Autonomia com o Wi-Fi desligado | cerca de 28 h (consumo de 0,32 W, com o supervisor) | Cálculo; é o modo "na bateria" planejado, porque o roteador do jardim também fica sem luz |
| Modo economia (abaixo de 3,60 V, [seção 6.1](#61-estados-de-energia)) | cerca de 0,25 W | Estimativa: os últimos ~20 % da célula rendem umas 7 h em vez de 5,5 h; medir no TB-E10 |
| Sono por bateria (abaixo de 3,45 V) | cerca de 0,1 W | Estimativa ([seção 6.7](#67-consumo-no-sono-e-o-que-dá-para-melhorar)): umas 8 h até a proteção cortar |

O MT3608 continua elevando até cerca de 2 V de entrada, ou seja, **não protege a célula de
descarga profunda**. Quem protege é a placa de proteção (corta em cerca de 2,4 V) e, antes dela, o
sono ordenado do firmware em 3,45 V ([seção 6.4](#64-limites-e-por-que-cada-um)). Na corrente, a folga é grande: o pico de 0,97 A tirado
da célula fica longe da chave de 4 A do MT3608 e dos 3 A do diodo SS36.

Uma segunda célula **igual** em paralelo dobra a autonomia sem mudar nenhuma outra peça. As duas
precisam estar na mesma tensão (diferença menor que 0,05 V) antes de serem unidas. Células em série
exigiriam outro carregador e balanceamento, e não trazem vantagem aqui.

## 8. Ruído e robustez

| Medida | Para quê |
|---|---|
| Bobina do relé numa **fonte só dela (Fonte 2)**, com GND próprio | O tranco de corrente da bobina e o ruído do contato não passam por nenhum fio da estação: entre os dois lados do módulo só passa luz (optoacoplador). Para isso o conector de entrada recebe **só VCC (3,3 V) e IN1** do ESP32; o GND da entrada fica sem ligar |
| C1 (1000 µF; 22 µF também serve) + C2 (100 nF) entre JD-VCC e GND_R, no módulo relé | A bobina puxa do capacitor, não do fio. Com a Fonte 2 só para a bobina e a poucos centímetros, até 22 µF bastam |
| C3 (1000 µF) + C4 (100 nF) entre V_SIS e GND, junto do pino 5V | Cobre a troca de fonte e os picos do Wi-Fi |
| D2 (zener de 5,6 V) entre V_SIS e GND | Se o elevador desregular para cima, o zener segura a tensão e, no limite, entra em curto e queima o fusível F2: a estação desliga em vez de queimar |
| GND em estrela: um borne recebe o negativo da Fonte 1, do carregador, do ESP32 e do supervisor | A corrente do carregador não passa pelo fio de referência dos sensores |
| Sensores **só no 3,3 V do ESP32**, nunca em outra fonte | O conversor analógico mede em relação ao próprio 3,3 V e GND; outra fonte criaria diferença de referência e leitura errada |
| Varistor de 275 V CA nos bornes da válvula | Corta o pico de tensão quando a bobina da válvula desliga |
| Fios de 220 V separados dos de sinal, sem cruzar por cima da placa | Evita acoplamento da rede nas entradas analógicas |
| Trimpot do elevador travado com uma gota de esmalte depois do ajuste | Vibração e tempo não mudam a tensão |

## 9. Lista de ligações

A lista completa, fio a fio, está em [`esquema/energia.json`](esquema/energia.json) (campo
`ligacoes`). Resumo por borne:

| De | Para | Observação |
|---|---|---|
| Fonte `+` | Borne **V_TOMADA** | Fio de 0,5 mm² ou mais, curto |
| Fonte `−` | Borne **GND** | |
| Fonte 2 `+` | JD-VCC do módulo relé | Jumper JD-VCC↔VCC retirado; C1 e C2 entre JD-VCC e GND_R |
| Fonte 2 `−` | GND do lado da bobina do módulo (pino GND junto do JD-VCC) | **Não** ligar ao borne GND da estação |
| 3,3 V e GPIO26 do ESP32 | VCC e IN1 do conector de entrada do relé | R5 (10 kΩ) entre VCC e IN1; o GND desse conector fica sem ligar |
| V_TOMADA | `IN+` do carregador | `IN−` no GND |
| V_TOMADA | R1 (100 kΩ) → GPIO39 → R2 (100 kΩ + 47 kΩ em série) → GND | C5 (100 nF) do GPIO39 ao GND |
| V_TOMADA | R6 (1 kΩ) → GND | |
| V_TOMADA | Anodo de D1 | A faixa do diodo (catodo) fica do lado de V_SIS |
| Catodo de D1 | Borne **V_SIS** | |
| `OUT+` do elevador | Borne **V_SIS** | `OUT−` no GND |
| V_SIS | Pino **5V** da placa de expansão | C3 (com a faixa no GND), C4 e D2 (faixa em V_SIS) entre V_SIS e GND |
| `BAT+` do carregador | F2 (2 A) → `P+` da proteção | |
| `BAT−` do carregador | `P−` da proteção | |
| `B+` / `B−` da proteção | Polos da célula | Conferir a polaridade duas vezes |
| `BAT+` do carregador | R3 (100 kΩ, junto do borne) → GPIO36 → R4 (100 kΩ) → GND | C6 (100 nF) do GPIO36 ao GND |
| `BAT+` do carregador | R7 (100 kΩ, junto do borne) → fio até a placa do supervisor → GPIO0 do C3 → R8 (100 kΩ) → GND | C7 (100 nF) do GPIO0 do C3 ao GND, na placa do supervisor |
| V_SIS (barra "5V" da expansão) | Ponte J2 → pino 5V do C3 | GND do C3 na barra GND |
| 3,3 V do ESP32 | VCC da entrada do relé | R5 (10 kΩ) entre VCC e IN1 |
| GPIO26 | IN1 do relé | Ativo em LOW |
| Fase (depois do DR) | F1 (1 A) → COM1 | |
| NA1 | Um terminal da válvula | Varistor em paralelo com a válvula. O contato NF não é usado |
| Neutro (depois do DR) | COM2 | Corte bipolar: veja abaixo |
| NA2 | Outro terminal da válvula | |
| IN2 | Ponte com IN1 | Os dois canais ligam e desligam juntos pelo GPIO26 |

**Corte bipolar (rev. 1.5).** A válvula é desligada nos dois fios, fase e neutro, por dois canais do
mesmo módulo. Numa tomada comum não dá para garantir de que lado está a fase (a ligação varia de casa
para casa e o plugue de dois pinos entra dos dois jeitos). Com um contato só, se ele cair no neutro, a
válvula fica com 220 V em relação à terra mesmo desligada, molhada no jardim. Com os dois contatos isso
não acontece em nenhuma ligação, inclusive em rede entre duas fases. Custo: zero (o módulo tem 4 canais)
e mais 80 mA na Fonte 2.

**A entrada do relé continua no 3,3 V do ESP32** (não em V_TOMADA). Assim o optoacoplador só consegue
ligar se o próprio ESP32 estiver alimentado: com o regulador do ESP32 morto, a corrente não tem por
onde passar e o relé fica desligado.

## 10. Ajuste e testes de bancada

Feitos **sem 220 V na válvula** e, até o passo 4, **sem o ESP32 ligado**. Registre data e hora (UTC) e
o valor medido de cada passo.

| # | Passo | Como | Esperado |
|---|---|---|---|
| 1 | Fontes sozinhas | **1a:** medir as duas fontes sem carga, na ponta do cabo que vai ao borne. **1b (junto do passo 2):** medir V_TOMADA com a carga de 1 A, que é o próprio carregador da HW-357B enchendo a célula (célula abaixo de 4,0 V, indicador de carga aceso) | Fonte 1: 5,05 a 5,35 V nos dois casos. Fonte 2: 4,9 a 5,3 V |
| 2 | Proteção e célula | Conferir que a placa presa à célula é de proteção 1S (na estação de referência já conferido por foto: DW01 + 8205A) e ligar célula → proteção → fusível → carregador, com a tomada ligada | Carrega (indicador de carga aceso) e termina (indicador de cheio); a placa do carregador esquenta, mas dá para encostar o dedo |
| 3 | **Elevador, antes de ligar em qualquer coisa** | Com a saída do elevador solta, girar o trimpot até ler 4,75 V | Estes módulos costumam vir em 9 V ou mais: ligar sem ajustar queima a placa |
| 4 | V_SIS com tomada | Ligar D1 e o ESP32; medir V_SIS com o Wi-Fi conectado. Reajustar o elevador para esse valor menos 0,2 V | V_SIS ≥ 4,70 V; 3,3 V do ESP32 entre 3,25 e 3,35 V |
| 5 | Troca para a bateria | Tirar a fonte da tomada com o monitor serial aberto, no pior caso de consumo: display aceso, Wi-Fi enviando leituras e cartão gravando | **Nenhum reinício**; V_SIS ≥ 4,50 V; 3,3 V ≥ 3,25 V; V_TOMADA abaixo de 1 V em 2 s |
| 6 | Trava da válvula | Na bateria, mandar LIGAR | O relé **não** dá clique (sem energia na bobina) |
| 7 | Volta da tomada | Religar a fonte | Nenhum reinício; a carga recomeça |
| 8 | Relé com tomada, 20 ciclos | LIGAR/DESLIGAR 20 vezes; multímetro em continuidade entre COM1 e NA1 e entre COM2 e NA2 (os dois juntos); antes, sem energia, multímetro em continuidade entre GND_R e o borne GND da estação | 20 de 20 fecham e abrem, os dois canais juntos; nenhum clique no boot nem no reset; GND_R e GND **sem** continuidade (isolados) |
| 9 | Espera do elevador | Com tomada e bateria cheia, medir a tensão da célula por 1 h | Não cai: o elevador não está consumindo |
| 10 | Autonomia e curva da célula | Bateria cheia, tirar a tomada e deixar até desligar, com a estação gravando a tensão a cada minuto; no início, comparar a leitura do ESP32 e do C3 com o multímetro na célula | Horas e tensão final anotadas; fator `BATTERY_CAL_GAIN` de cada um; a curva medida substitui a tabela da [seção 6.3](#63-de-tensão-para-porcentagem) |
| 11 | Volta com a bateria zerada | Depois do passo 10, religar a tomada | A estação liga sozinha e a bateria recarrega |
| 12 | Consumo no sono | Com a estação dormindo por bateria, multímetro em corrente no lugar do fusível F2 | Anotar a corrente da célula; esperado cerca de 25 a 35 mA ([seção 6.7](#67-consumo-no-sono-e-o-que-dá-para-melhorar)) |

Se o passo 8 falhar algum ciclo: em alguns módulos o LED indicador em série com o optoacoplador deixa
pouca corrente com 3,3 V. A correção que mantém a segurança é fazer uma ponte de solda sobre o LED
indicador dos canais 1 e 2 (o relé continua desligado com o ESP32 sem energia).

## 11. Modos de falha

| Falha | Efeito | Por que é seguro, ou como se percebe |
|---|---|---|
| Falta de luz | Estação na bateria | Bobina sem energia: válvula fechada. Leituras continuam no cartão |
| Fonte 1 queimada, com 220 V presentes | Igual à falta de luz para a estação | "Rede presente" mede a Fonte 1: a estação vai para a bateria e recusa regar, o que é o lado seguro |
| Fonte 2 queimada, com 220 V presentes | A estação acha que pode regar, mas o relé não fecha | Válvula fechada (lado seguro); a rega aparece como feita sem água. Só um sensor de vazão percebe (planejado) |
| GND_R encostado no GND da estação | Perde o isolamento, mas tudo continua funcionando | Igual ao projeto de uma fonte só; conferir com o multímetro no passo 8 |
| Bateria vazia durante a queda | Estação desliga | A proteção corta em cerca de 2,4 V; religa sozinha com a tomada. Alarme de estação offline na nuvem |
| D1 aberto | Com tomada, a estação passa a rodar pelo elevador, com a bateria sempre em uso | Funciona, mas envelhece a célula. Aparece no passo 9 repetido uma vez por ano |
| D1 em curto | Na bateria, V_TOMADA volta a ter tensão: o relé ganha energia e o GPIO39 lê "presente" | Sem 220 V a válvula continua sem abrir; a bateria dura menos. Aparece no passo 5 |
| Elevador desregulado para cima | V_SIS sobe | D2 segura em cerca de 5,6 V; se a corrente for alta, D2 entra em curto e F2 abre: a estação desliga |
| Elevador desregulado para baixo ou parado | Na próxima queda de luz o ESP32 reinicia ou apaga | Com tomada nada muda. Aparece no passo 5 repetido uma vez por ano |
| R1 aberto | A estação acha que está sempre na bateria | Falha para o lado seguro: recusa regar e isso aparece no site |
| R2 aberto | A estação acha que a rede está sempre presente | A trava por fiação continua valendo; só a informação fica errada |
| Curto no fio da bateria | Corrente alta | A proteção 1S corta; o fusível F2 é a segunda barreira |
| Divisor da estação aberto (R3 solto) | A estação lê 0 V: "sem bateria" | Não entra em economia nem dorme; a proteção da célula corta no fim. Aparece nas leituras (`battery_present=false` com o projeto montado) |
| Divisor do supervisor aberto (R7 solto) | O C3 lê 0 V | O C3 trata leitura abaixo de 2,5 V como "sem medição" e **ignora**: nunca dorme nem reinicia por causa dela |
| Estação travada com a bateria no fim | Sem sinal de vida e célula abaixo de 3,45 V | O C3 dá um único reinício; a estação liga, vê a bateria crítica e dorme fechando o cartão |
| Aviso de sono perdido (fio do D4 com mau contato) | O C3 acha que a estação travou | Reinicia a estação, que volta a dormir; no máximo 3 por hora (regra do supervisor). Aparece no contador de reinícios |
| Regulador de 3,3 V do ESP32 morto | ESP32 apagado | Entrada do relé sem energia: válvula fechada |
| Contato do relé colado | Válvula aberta sem comando | **Fora do alcance deste projeto.** Só um sensor de vazão detecta; está planejado |

## 12. Decisões de projeto

| Decisão | Motivo | Alternativa descartada |
|---|---|---|
| Troca por **diodo Schottky + elevador em espera** | Sem peça inteligente: não há firmware, botão nem estado para dar errado | Módulo de *power bank*: a saída depende de botão e de consumo mínimo, e a troca pode piscar |
| **Bobina do relé numa Fonte 2 só dela**, ligada na mesma tomada | A trava "na bateria não rega" continua na fiação (sem luz a Fonte 2 também cai) e o ruído da bobina fica fora da estação, isolado pelo optoacoplador | Trava só no firmware (um erro de código anularia); bobina num ramo da Fonte 1 (rev. 1: funcionava, mas dividia o GND com os sensores) |
| "Rede presente" mede **a saída da Fonte 1**, não os 220 V | É a fonte da estação; a Fonte 2 está na mesma tomada e cai junto. Nenhum componente de rede na placa de sinal | Optoacoplador ligado direto nos 220 V: mais peças no lado perigoso |
| **Relé mecânico**, não o de estado sólido | A válvula puxa cerca de 30 mA e o relé de estado sólido de 2 A pede no mínimo 100 mA de carga; ele também costuma falhar em curto (válvula aberta) e a entrada dele é para 5 V | Relé de estado sólido G3MB-202P |
| **Duas fontes**: Fonte 1 para ESP32, sensores, supervisor e bateria; Fonte 2 só para a bobina do relé | Os sensores precisam da mesma referência do conversor analógico, então ficam com o ESP32; a bobina é a maior fonte de ruído e fica isolada | Uma fonte por módulo (sensores numa fonte separada teriam outra referência e o conversor leria errado) |
| **Uma célula** (segunda em paralelo é opcional) | Cerca de 18 h já cobrem a maioria das quedas; em paralelo nada mais muda | Duas células em série: outro carregador, balanceamento e mais risco |
| **BMS que já vem presa na célula** (DW01 + 8205A) | Dispara em ~3 A, perto do consumo real, e não exige solda na célula | Placa reserva DW01HA + NTD4804N: só dispara em 10 a 15 A |
| **Corte bipolar** da válvula (canais 1 e 2, IN1 e IN2 juntos) | A válvula fica sem 220 V desligada, qualquer que seja o lado da fase | Um contato só na fase: depende de achar a fase e de ninguém inverter o plugue |
| Fonte **ajustável em 5,3 V** | Fecha a conta do [orçamento de tensão](#orçamento-de-tensão) com 0,25 V de folga | Fonte fixa de 5,0 V: a janela não fecha |
| **Lista de compras só com o essencial** (rev. 1.7): diodos, capacitores, resistores, fusíveis com porta-fusível e o varistor; nada de reserva além de uma unidade dos resistores | O orçamento da instalação de referência é curto; nenhuma peça cortada mexe na troca para a bateria, no isolamento do relé ou nas proteções | Comprar todas as peças novas e de reserva (rev. 1.6) |
| Carga em **1 A** sem modificar o carregador | 0,31 C está dentro do que a célula aceita; só há carga longa depois de uma queda | Trocar o resistor de programação (solda em peça muito pequena) |
| Entrada do relé no **3,3 V do ESP32** | O relé só liga se o ESP32 estiver vivo | Entrada em 5 V: com o ESP32 sem energia, a corrente poderia achar caminho pelo diodo de proteção do pino e fechar o relé |
| **Economia em 3,60 V e sono em 3,45 V**, em degraus que só descem | Aproveita a célula (dormir em 3,60 V jogaria fora uns 20 %) e evita ficar ligando e desligando quando o consumo cai | Dormir direto em 3,60 V; um limite só, sem histerese |
| **Um divisor para cada microcontrolador** | Cada um sabe da bateria mesmo com o outro travado; dois conversores num divisor só atrapalham a leitura um do outro | O C3 perguntar a tensão à estação (não funciona justo quando a estação trava) |
| Porcentagem por **tabela de tensão**, decisões por **tensão** | A curva do lítio não é reta; a porcentagem é só para pessoas | Conta linear (erra muito no meio) ou medidor de carga dedicado (mais uma peça) |

## 13. Limites conhecidos

- **Calor.** Uma célula de lítio não deve ser carregada acima de 45 °C, e o carregador usado não mede
  temperatura. Na instalação de referência a caixa fica na sombra; mesmo assim, a temperatura dentro
  dela é medida numa tarde quente antes do aceite. Continua o principal risco aberto deste projeto.
- **A célula fica em 4,2 V a maior parte do tempo.** Isso encurta a vida dela em relação a um
  carregador que mantivesse 4,0 V. Aceito pela simplicidade; a tensão da bateria nas leituras mostra o
  envelhecimento.
- **Na bateria, o roteador Wi-Fi também está sem luz** (na instalação de referência ele é ligado na
  mesma rede elétrica). A estação grava no cartão e envia tudo quando a tomada volta, depois que o
  roteador termina de ligar; não há comando remoto nesse intervalo.
- **A gestão da bateria ainda não existe no firmware** (estados, economia, sono, aviso ao supervisor: [seção 6.8](#68-o-que-já-existe-e-o-que-falta)).
- **A porcentagem é estimativa.** Por tensão ela erra 10 % ou mais no meio da curva; um medidor de carga
  por contagem de corrente ("fuel gauge") resolveria, mas pede outra peça e não muda nenhuma decisão aqui.
- **No sono a placa ainda gasta cerca de 20 mA** (reguladores, LEDs e sensores): o sono protege o cartão,
  não guarda a carga por dias ([seção 6.7](#67-consumo-no-sono-e-o-que-dá-para-melhorar)).
- **Os valores de tensão são de projeto.** A tabela do [passo a passo](#10-ajuste-e-testes-de-bancada)
  é o que transforma cálculo em medida.
