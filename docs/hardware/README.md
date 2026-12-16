# Hardware da estação

A estação é uma placa **ESP32 DOIT DevKit V1** com sensores, um cartão microSD, um relógio, um
display e um relé que comanda uma válvula solenoide de 220 V CA. Este documento descreve as peças, a
pinagem, as ligações (com o [esquema elétrico](#esquema-elétrico)), a alimentação e os testes de bancada. O projeto da
alimentação no jardim, com bateria de reserva, está em [Energia e bateria de reserva](energia-e-reserva.md). A pinagem vem direto do código
([`board_pins.h`](../../firmware/station/include/config/board_pins.h)); se os dois divergirem, o
código vale e este documento está desatualizado.

> **Segurança elétrica.** A válvula usa a rede de 220 V em área molhada. A instalação permanente
> precisa de disjuntor DR de 30 mA e revisão de um eletricista. Os testes de bancada abaixo são
> feitos **sem** 220 V.

## Sumário
- [1. Visão geral](#1-visão-geral)
- [2. Lista de materiais](#2-lista-de-materiais)
- [3. Pinagem](#3-pinagem)
- [4. Ligações](#4-ligações)
- [5. Alimentação](#5-alimentação)
- [6. Válvula e segurança elétrica](#6-válvula-e-segurança-elétrica)
- [7. Bateria de reserva (opcional)](#7-bateria-de-reserva-opcional)
- [8. Testes de bancada](#8-testes-de-bancada)
- [9. Decisões de projeto](#9-decisões-de-projeto)

## 1. Visão geral

```mermaid
flowchart LR
  subgraph Logica["Lado de baixa tensão (5 V / 3,3 V)"]
    FONTE["Fonte 1: 5 V 2 A"] --> ESP["ESP32 DevKit V1"]
    FONTE2["Fonte 2: 5 V só do relé"] --> BOBINA["Bobina do relé (JD-VCC), GND isolado"]
    ESP -- "I²C (GPIO21/22)" --> I2C["RTC DS3231 · AHT20+BMP280 · OLED SSD1306"]
    ESP -- "SPI (GPIO5/18/19/23)" --> SD["microSD (fila de leituras)"]
    ESP -- "ADC1 (GPIO32–35)" --> ANA["Solo · Chuva · UV · Luz"]
    ESP -- "GPIO26 (opto)" --> RELE["Módulo relé"]
    BTN["Botões (GPIO25/27)"] --> ESP
  end
  subgraph Potencia["Lado de 220 V CA"]
    REDE["Rede 220 V"] --> DR["DR 30 mA"] --> FUS["Fusível 0,5–1 A"] --> CONTATO["Contato NA do relé"] --> VALV["Válvula solenoide"]
  end
  RELE -.isolamento.- CONTATO
  ESP -- "Wi-Fi + MQTT/TLS" --> NUVEM["AWS IoT Core"]
```

## 2. Lista de materiais

### Eletrônica (o que o firmware espera)

| Peça | Função | Interface | Observação |
|---|---|---|---|
| ESP32 DOIT DevKit V1 | Microcontrolador com Wi-Fi | — | `board = esp32doit-devkit-v1` no `platformio.ini` |
| Placa de expansão para a DevKit | Bornes e entrada de alimentação | — | Alimentar por 5 V (USB-C ou borne de 5 V), **não** pelo jack de 12 V (regulador linear 1117 aquece) |
| RTC DS3231 | Relógio com bateria: hora certa sem internet | I²C `0x68` | Usado para conferir o prazo dos comandos (RN-004) |
| Plaquinha AHT20 + BMP280 | Temperatura, umidade do ar e pressão | I²C `0x38` (AHT20), `0x76`/`0x77` (BMP280, achado no boot) | Dois termômetros independentes que precisam concordar (até 3 °C) |
| Display OLED SSD1306 128×64 | Painel local | I²C `0x3C` | Acende por 5 min com o botão do display |
| Módulo microSD | Fila durável das leituras durante quedas de rede | SPI, CS no GPIO5 | Cartão em FAT32 |
| Sensor de umidade do solo (capacitivo v1.2, analógico) | Umidade do solo | ADC1, GPIO34, com um resistor de 1 MΩ ao GND ([entrada do sensor de solo](#entrada-do-sensor-de-solo-gpio34)) | Alimentado em **3,3 V**. Calibrado no site com os valores seco e úmido ([faixas](../especificacao/regras-de-negocio.md#7-configurações-da-estação)) |
| Sensor de chuva (analógico) | Chuva agora; fecha a válvula durante a irrigação | ADC1, GPIO35 | Lido a cada 200 ms com a válvula aberta (RN-030) |
| Sensor UV (analógico) | Índice UV | ADC1, GPIO32 | |
| Sensor de luz (analógico) | Luminosidade | ADC1, GPIO33 | |
| Módulo relé 5 V com optoacoplador (JQC-3FF-S-Z, 10 A 250 V CA) | Liga a válvula | GPIO26, ativo em LOW | Jumper JD-VCC removido (seção 4) |
| 2 botões de pressão | Display e irrigação local | GPIO27 e GPIO25 para o GND | Pull-up interno; sem resistor externo |
| LED + resistor 220–330 Ω (opcional) | Indicador externo de válvula aberta | GPIO26 | O LED azul da DevKit (GPIO2) já indica válvula aberta |

### Alimentação e proteção

| Peça | Função |
|---|---|
| Fonte 5 V 2 A certificada (bancada: carregador USB de marca, 5 V 3 A; campo: o mesmo carregador dentro da caixa vedada, ou, melhor, fonte para trilho DIN ajustável, ex.: Mean Well HDR-15-5, em 5,3 V) | Fonte 1: ESP32, sensores, supervisor e bateria de reserva ([energia e reserva](energia-e-reserva.md)) |
| Segunda fonte 5 V certificada, 0,5 A ou mais (bancada e campo: outro carregador igual; melhor: outra HDR-15-5) | Fonte 2: só as bobinas do relé, com GND isolado do GND da estação |
| Capacitor 470–1000 µF/10 V + 100 nF perto do JD-VCC | Segura a tensão quando a bobina liga |
| Capacitor 10–47 µF + 100 nF perto do conector dos sensores | Referência estável para o ADC |
| Resistor de 1 MΩ do GPIO34 ao GND (680 kΩ em série e capacitor cerâmico de 100 nF opcionais) | Descarga do GPIO34: cabo solto lê zero ([detalhe](#entrada-do-sensor-de-solo-gpio34)). O de 1 MΩ está instalado na estação de referência desde 11/12/2026; os opcionais não |
| Capacitor eletrolítico 1000 µF / 10 V nos pinos VCC e GND do módulo microSD, com a faixa (negativo) no GND (+ 100 nF cerâmico em paralelo, recomendado) | Segura a tensão do cartão nos picos de corrente da gravação (o módulo não tem regulador próprio no 3,3 V). O de 1000 µF está instalado na estação de referência; o de 100 nF ainda não |
| Disjuntor DR/IDR 30 mA | Proteção de pessoas (água + 220 V) |
| Fusível retardado 0,5–1 A na fase da válvula | Curto na válvula ou no cabo |
| Varistor 275 V CA (S10K275 / 10D431K) nos bornes da válvula | Picos ao desligar a bobina |
| Caixa IP65, prensa-cabos, bornes com parafuso, cabo PP 2×1,0 mm² (ou 3× com terra) | Instalação externa |

### Hidráulica

| Peça | Observação |
|---|---|
| Válvula solenoide 220 V CA pilotada por diafragma (reaproveitada de máquina de lavar) | Precisa de ~0,2–0,3 bar para abrir e fechar bem |
| Filtro/tela antes da válvula | Sujeira no diafragma deixa a válvula pingando |

## 3. Pinagem

| GPIO | Uso | Tipo | Por que este pino |
|---|---|---|---|
| 26 | Relé da válvula (`PIN_VALVE`) | Saída, ativo em LOW | Fica em alta impedância no reset: o relé não pulsa durante boot ou OTA |
| 2 | LED azul da DevKit: aceso = válvula aberta | Saída | Pino de *strapping*: só LED, nunca o relé (ver seção 9) |
| 34 | Umidade do solo (`PIN_SOLO`) | ADC1, só entrada | ADC1 funciona com o Wi-Fi ligado |
| 35 | Chuva (`PIN_CHUVA`) | ADC1, só entrada | Idem |
| 32 | UV (`PIN_UV`) | ADC1 | Idem |
| 33 | Luz (`PIN_LUZ`) | ADC1 | Idem |
| 36 (VP) | Bateria de reserva (`PIN_BATTERY`), opcional | ADC1, só entrada | Máximo ~3,1 V no pino |
| 27 | Botão do display | Entrada, pull-up interno | Toque: acende 5 min / apaga |
| 25 | Botão de irrigação | Entrada, pull-up interno | Segurar 1 s: LIGAR (5 min); toque com válvula aberta: DESLIGAR |
| 21 / 22 | I²C SDA / SCL | Barramento | Pinos I²C padrão do ESP32 |
| 5 | microSD CS | SPI | |
| 18 / 19 / 23 | SPI SCK / MISO / MOSI | Barramento | Pinos VSPI padrão |

**Endereços I²C:** OLED `0x3C`, RTC `0x68`, AHT20 `0x38`, BMP280 `0x76` (SDO no GND, comum nessas
plaquinhas) ou `0x77`. Um endereço repetido trava o barramento: confira antes de acrescentar uma peça.

## 4. Ligações

### Esquema elétrico

[![Esquema elétrico da estação: ESP32 no centro, módulos I²C, microSD e sensores à direita; fonte, botões, relé e o lado de 220 V à esquerda](esquema-eletrico.svg)](esquema-eletrico.svg)

Clique na imagem para abrir em tamanho real (é um desenho vetorial: pode ampliar à vontade).

O esquema é **gerado por código** a partir de [`esquema/ligacoes.json`](esquema/ligacoes.json) e
**conferido no CI**: o [`esquema/esquema.py`](esquema/esquema.py) compara cada GPIO com o
[`board_pins.h`](../../firmware/station/include/config/board_pins.h) e cada endereço I²C com o
[`i2c_bus.h`](../../firmware/station/include/hal/i2c_bus.h) do firmware. Se alguém mudar um pino no
código e esquecer o desenho (ou o contrário), o workflow **Docs** reprova.

```bash
python3 docs/hardware/esquema/esquema.py verificar   # confere contra o firmware
python3 docs/hardware/esquema/esquema.py gerar       # regrava o SVG depois de editar ligacoes.json
```

É um esquema **de ligação entre módulos** (a estação é montada com plaquinhas prontas), não o
esquema interno de cada plaquinha. Itens marcados com `†` são recomendados e ainda não estão
instalados na estação de referência. O esquema descreve a bancada de hoje; a instalação no jardim
vai trazer ajustes, e o desenho muda junto (pelo `ligacoes.json`).

### Módulo relé (4 canais, optoacoplado, jumper JD-VCC)

1. **Retire o jumper** JD-VCC↔VCC.
2. **JD-VCC → `+` da Fonte 2** (só do relé); o GND do conector de 3 pinos → `−` da Fonte 2. Esse GND **não** se
   liga ao GND da estação, e o GND do conector de entrada fica sem ligar: entre os dois lados só passa luz
   (optoacoplador). Detalhes em [energia e reserva](energia-e-reserva.md).
3. **VCC do conector de entrada → 3,3 V** do ESP32; **IN1 → GPIO26**. O firmware usa
   `VALVE_ACTIVE_LOW=1` (padrão).
4. **Fase → fusível → COM1; NA1 → válvula; o outro terminal da válvula → NA2; COM2 → neutro.**
   IN2 fica em ponte com IN1 (os dois no GPIO26). **Nunca use o contato NF:** se o módulo perdesse
   alimentação, a válvula abriria.
5. **Por que dois contatos (corte bipolar).** Numa tomada comum não dá para garantir de que lado está
   a fase. Com um contato só, se ele cair no neutro, a válvula fica com 220 V em relação à terra mesmo
   desligada; em rede entre duas fases, com 127 V. Cortando os dois fios isso não acontece em nenhum
   caso.
6. Fios de 220 V só nos bornes do relé; nenhum fio de rede passa por cima da parte de baixa tensão.

### Sensores, botões e barramentos

- Sensores no **3,3 V da DevKit**, com GND comum com o ESP32 (mesma referência do ADC, sem laço de
  terra). Não precisam de fonte própria.
- **Nunca alimente sensores ou módulos I²C pelo pino de 5 V.** Os pinos do ESP32 suportam até 3,3 V: um
  módulo analógico em 5 V entrega até 5 V na saída, e os resistores de pull-up de um módulo I²C em 5 V levam
  essa tensão a SDA/SCL. Em 10/12/2026 a estação de referência tinha o sensor de solo no pino de 5 V: no ar,
  a saída passava do que o ADC mede e a estação marcava falha no sensor. Só a bobina do relé (JD-VCC) usa 5 V.
- Botões entre o pino e o GND (o pull-up é interno).
- I²C: todos os módulos em paralelo em SDA/SCL, alimentados em 3,3 V.

### Entrada do sensor de solo (GPIO34)

O sensor capacitivo entrega a tensão **mais alta no seco**, e o GPIO34 não tem resistor interno: com o fio
solto, a entrada "lê o ar" e pode devolver um valor que parece válido. Por isso a entrada leva um resistor de
**1 MΩ ao GND**.

```
Sensor AOUT ──[ 680 kΩ ]*──┬── GPIO34
                           ├──[ 1 MΩ ]── GND
                           └──[ 100 nF ]*── GND        * opcionais
```

| Peça | Para que serve |
|---|---|
| 1 MΩ ao GND (**obrigatório**) | Com o fio solto ou o sensor sem energia, a entrada vai a 0 V: a leitura fica abaixo de 100 e a estação marca "sem sinal". Com o sensor ligado, a leitura cai uns 6 % (a calibração absorve) |
| 680 kΩ em série (opcional) | Forma um divisor com o 1 MΩ: o GPIO34 recebe ~60 % da saída do sensor. Só é necessário se a leitura no ar chegar perto do teto do ADC (4095), o que não aconteceu nas medidas com o sensor em 3,3 V |
| 100 nF cerâmico ao GND, junto do pino (opcional) | Filtra ruído do Wi-Fi e de cabo longo (a Espressif recomenda 100 nF na entrada do ADC). Use se a leitura oscilar |

Medido na estação de referência em 11/12/2026 (sensor em 3,3 V, só o 1 MΩ, ~23 °C; leitura bruta de 0 a 4095):

| Situação | Leitura bruta |
|---|---|
| No ar | ≈ 3.100 |
| Na mão | ≈ 1.070 |
| Na água, até a linha da haste | ≈ 1.005 |
| Terra regada | ≈ 1.345, cerca de 30 min depois de cravar |

Antes disso, por um engano de montagem, o sensor estava alimentado pelo pino de 5 V: a saída no ar passava do
que o ADC mede (acima de ~3,1 V a leitura trava em 4095) e a estação marcava falha nos dias quentes
(4095 a ~31 °C; 3318 a ~20 °C).

Regras de montagem:

- Monte o resistor de 1 MΩ **do lado do ESP32**. Se houver chave ou conector no fio do sensor, ele precisa
  continuar ligado ao GPIO34 quando o sensor for desconectado.
- Se usar o divisor, outros valores servem: o que importa é a entrada receber entre 50 % e 80 % da saída do
  sensor, com a soma dos dois resistores entre 200 kΩ e ~1,7 MΩ (exemplos: 330 kΩ + 1 MΩ, 220 kΩ + 680 kΩ,
  100 kΩ + 330 kΩ). A porcentagem vem da calibração, então a proporção exata não importa.
- **Não use capacitor eletrolítico** nessa entrada: a corrente de fuga dele, que muda com a temperatura, passa
  pelos resistores de valor alto e desloca a leitura.
- O fio de alimentação do sensor vai no **3,3 V**. Na placa de expansão, os pinos "V" das fileiras G-V-S seguem o
  jumper 3,3 V / 5 V: com o jumper em 5 V, a saída de um módulo analógico pode passar de 3,3 V e danificar a
  entrada do ESP32.
- **Depois de mexer na entrada ou na alimentação, refaça a calibração** pelo card de calibração do site. Meça o
  ponto seco com a haste enxuta em terra seca, e o molhado uns 30 minutos depois de regar: a leitura na terra
  demora a estabilizar e nunca chega ao valor da água pura.

## 5. Alimentação

**Duas fontes de 5 V** ([energia e reserva](energia-e-reserva.md), com a bateria de reserva): a **Fonte 1**
alimenta a placa de expansão e o ESP32, cujo regulador fornece 3,3 V aos sensores, ao OLED, ao SD e ao
optoacoplador; a **Fonte 2** alimenta só a bobina do relé (JD-VCC), com GND próprio.

| Carga (lado 5 V) | Típico / pico |
|---|---|
| ESP32 + Wi-Fi | 120 / 400 mA |
| SD + OLED + sensores | 50 / 150 mA |
| Bobina do relé (5 V) | ~72 mA |
| **Total** | **≈ 0,65 A de pico (3,3 W)** |

A fonte de 2 A dá folga de 3×. A válvula (5–8 W na rede) não passa pela fonte de 5 V.

A Fonte 2 torna real o isolamento do optoacoplador entre o lado do relé e o ESP32: o tranco da bobina
e o ruído do contato não passam por nenhum fio da estação. As contas atualizadas, com a bateria e o
supervisor, estão em [energia e reserva](energia-e-reserva.md#7-dimensionamento).

**No jardim, com bateria de reserva:** a alimentação ganha dois trilhos (um que só existe com a tomada, para a
bobina do relé, e outro que a bateria mantém, para o ESP32). O projeto, as contas e o passo a passo de ajuste estão em
[Energia e bateria de reserva](energia-e-reserva.md).

**Fonte fraca causa reinícios** (*brownout*). Depois de uma série de quedas, a estação bloqueia o
LIGAR por 30 min (RN-043 nas [regras de negócio](../especificacao/regras-de-negocio.md#4-segurança-física-da-estação)).

## 6. Válvula e segurança elétrica

- **Estado seguro = fechada.** O relé é ativo em LOW e o GPIO26 fica em alta impedância no reset,
  então a válvula não abre durante boot, reset ou OTA. O contato usado é o NA.
- **Limites no próprio firmware**, independentes da nuvem: no máximo 15 min por acionamento; fecha
  após 3 min sem conexão com a nuvem; guarda independente que fecha se a tarefa da válvula travar;
  2 s de espera entre fechar e reabrir (golpe de aríete). Ver RN-002, RN-041, RN-042 e RN-006.
- **Varistor** nos bornes da válvula. Opcional: *snubber* RC (100 Ω 0,5 W + 0,1 µF X2 275 V CA) em
  paralelo com a **válvula**. Não instale o *snubber* em paralelo com o contato do relé: a corrente
  de fuga mantém a bobina da válvula semienergizada.
- **Válvula pilotada:** com caixa d'água por gravidade e pouca altura ela pode não abrir ou não fechar
  bem. Teste a pressão antes de instalar.

Alternativas: para uma válvula de 12/24 V CC, um MOSFET *logic-level* com diodo de roda-livre e
`VALVE_ACTIVE_LOW=0`. Um relé de estado sólido para CA (ex.: Omron G3MB-202P) **não serve para esta
válvula**: a folha de dados dele pede carga mínima de 0,1 A e a válvula puxa cerca de 0,03 A; além disso
ele costuma falhar em curto, ou seja, com a válvula aberta
([decisões do projeto de energia](energia-e-reserva.md#12-decisões-de-projeto)).

## 7. Bateria de reserva (opcional)

Desligada por padrão (a estação de referência não tem bateria: `battery_present=false`). O projeto completo
(carregador, proteção da célula, troca automática e trava da válvula) está em
[Energia e bateria de reserva](energia-e-reserva.md). Do lado do firmware, para usar:

1. Divisor resistivo da bateria para o **GPIO36**. Padrão do firmware: Li-ion 1 célula (3,0–4,2 V)
   com divisor 100 k / 100 k (razão 2,0). Para chumbo-ácido 12 V, por exemplo, razão ~5,7 (47 k / 10 k).
2. **O pino nunca pode passar de ~3,1 V.** Calcule o divisor para a tensão máxima da bateria.
3. Compile com `-D ENABLE_BATTERY_MONITOR=1` e ajuste `BATTERY_DIVIDER_RATIO`, `BATTERY_EMPTY_V`,
   `BATTERY_FULL_V` e `BATTERY_LOW_V` em [`app_config.h`](../../firmware/station/include/config/app_config.h).

## 8. Testes de bancada

Feitos antes de ligar a válvula na rede. Registre data e hora (UTC) e o resultado.

| # | Teste | Como | Esperado |
|---|---|---|---|
| 1 | Relé sem 220 V, 20 ciclos | Comandos LIGAR/DESLIGAR pelo site; multímetro em continuidade entre COM1 e NA1 | Fecha com GPIO26 em LOW, abre com HIGH; LED azul acompanha |
| 2 | Boot e reset | Ligar, apertar EN, fazer uma OTA | **Nenhum clique** do relé durante boot, reset ou OTA |
| 3 | Botão de irrigação | Segurar 1 s; depois tocar | Liga por 5 min; o toque desliga |
| 4 | Botão travado | Manter apertado por mais de 10 s | Se foi ele que ligou, a válvula desliga; o botão só volta a valer depois de solto (RN-045) |
| 5 | Chuva | Molhar o sensor de chuva com a válvula aberta | Fecha em menos de 1 s, motivo `rain_interlock` |
| 6 | Queda de rede | Desligar o roteador com a válvula aberta | Fecha em até 3 min; leituras guardadas no SD e enviadas na volta |
| 7 | Barramento I²C | Ver o log de boot | Todos os endereços da seção 3 encontrados |
| 8 | Fonte | Ligar a válvula 10 vezes seguidas | Sem reinício por *brownout* |

## 9. Decisões de projeto

| Decisão | Motivo |
|---|---|
| Válvula no **GPIO26**, não no GPIO2 | O GPIO2 é pino de *strapping* com pull-down no reset: com relé ativo em LOW, cada reset ou OTA dava um pulso de abertura. Corrigido no firmware 5.25.0 |
| Sensores analógicos só no **ADC1** (GPIO32–39) | O ADC2 do ESP32 não funciona com o Wi-Fi ligado |
| **Relé ativo em LOW** com contato **NA** | Sem sinal ou sem alimentação no módulo, a válvula fica fechada |
| **Cartão SD** como fila durável | Nada se perde numa queda de internet (provado: 12,3 h, 1.528 de 1.528 leituras) |
| **RTC com bateria** | Comandos têm prazo de 120 s; sem hora confiável a estação recusa LIGAR em vez de arriscar |
| **Dois termômetros** (AHT20 e BMP280) | Um sensor travado é detectado quando os dois discordam por mais de 3 °C por 30 min |
| Placa alimentada por **5 V**, não por 12 V | O regulador linear da placa de expansão dissiparia a diferença como calor |

Ainda a acrescentar: fotos da montagem e os modelos exatos dos quatro sensores analógicos.
