# RB-03 — Sensor com falha ou leitura estranha

**Quando usar:**
- um sensor sumiu do painel ou está marcado como falha;
- um valor parece impossível;
- a irrigação não muda a umidade do solo.

**Falhas relacionadas:** FM-12 a FM-15 nos [modos de falha](../modos-de-falha.md).

## O que o sistema já faz

| Sensor | Falha detectada sozinha | Reação |
|---|---|---|
| Solo | Leitura bruta fora de 100–4080, confirmada por 3 releituras no mesmo pacote. O tipo vai em `soil_fault_kind`: **alta** (`high`, acima de 4080) = sensor fora do solo, seco além da escala ou saída acima do que o ADC mede; **baixa** (`low`, abaixo de 100) = fio solto ou sensor sem alimentação | `soil_fault`; as agendas **pulam** (RN-022) nos dois casos. O card do site mostra "FORA DO SOLO" ou "SEM SINAL" com a leitura bruta |
| Chuva | — (não há como saber se está travado) | Chuva confirmada em 600 ms fecha a válvula (RN-030) |
| Ar (AHT20) | Umidade parada 6 h com a temperatura variando; saturada 24 h; discorda do BMP280 em mais de 3 °C por 30 min | Campo marcado como falha; o ar não decide irrigação |
| Barramento I²C | Sondagem falhando por 30 s | O barramento é reiniciado sozinho |

**O que ele NÃO detecta (FM-13, prioridade Alta):** um sensor de solo que lê um valor *válido* mas
*errado*. Fora da terra ele lê seco, e toda agenda irriga; mal calibrado, nunca irriga. É por isso que
existe o passo 3.

## Passos

1. **Qual sensor, desde quando?** No site, olhe o gráfico das últimas 24 h e o cartão de saúde. Anote o
   horário (UTC) em que mudou.
2. **Falha elétrica marcada** (`soil_fault`, falha do AHT, sensor ausente): confira as ligações pela
   [pinagem do hardware](../../hardware/README.md#3-pinagem). Os analógicos ficam só no ADC1 (GPIO32–39).
   Com a placa no USB, o serial mostra `[SENSORS]` e `[AHT]` a cada leitura.
   - **Solo "FORA DO SOLO" (leitura alta):** o sensor capacitivo dá a tensão mais alta no seco. Fora da
     terra (no ar), em solo muito seco ou com calor, a saída pode passar do que o ADC mede e a leitura trava
     em 4095. Confira se o sensor está enterrado até a linha, se o fio vermelho está no **3,3 V** (nunca no
     5 V). Se mesmo em 3,3 V a leitura no ar encostar no teto, monte o divisor opcional da
     [entrada do solo](../../hardware/README.md#entrada-do-sensor-de-solo-gpio34). A mão ou um copo d'água fazem a leitura cair: é um teste rápido de que o sensor responde.
   - **Solo "SEM SINAL" (leitura baixa):** cabo solto, conector oxidado ou sensor sem alimentação. Com o
     resistor de 1 MΩ ao GND na entrada, um cabo solto lê sempre perto de 0.
   - No serial, a entrada e a saída da falha aparecem uma vez cada em linhas `[SOIL]`, com a leitura e a tensão.
3. **Conferência de plausibilidade do solo** (manual, até existir a automática):
   - escolha uma irrigação recente de alguns minutos;
   - no gráfico, a umidade do solo precisa **subir** depois dela e cair devagar nas horas seguintes;
   - linha reta antes e depois = sensor fora da terra, travado ou a válvula não abriu (FM-06). Vá até a
     instalação: o sensor está enterrado? Saiu água?
4. **Recalibrar o solo:**
   - no site, em Configurações, o card de calibração mostra a **leitura bruta agora** e a calibração que
     a placa está usando;
   - com o sensor **no solo seco** (não no ar: no ar a leitura fica mais alta que em qualquer solo), toque em
     "Usar leitura atual como seco"; com o solo encharcado (ou o sensor num copo d'água até a linha), toque em
     "Usar leitura atual como molhado";
   - grave na estação (`soil_raw_dry` e `soil_raw_wet`, de 100 a 4080, com pelo menos 100 de diferença);
   - refaça a calibração sempre que mudar a ligação elétrica da entrada (resistor, divisor ou tensão de alimentação).

   O servidor e o firmware conferem a faixa; um valor fora dela é recusado (`invalid_calibration`).
5. **Chuva:** "chuva agora" repetido em dias secos = sensor molhado ou oxidado. Limpe e seque a placa.
   Chuva visível sem `rain_detected` = sensor desligado ou com defeito. Até trocar, a previsão do tempo
   ainda protege as agendas (RN-031).

## Conferir

- O campo de falha sumiu da telemetria seguinte.
- Na próxima irrigação, a umidade do solo responde.
