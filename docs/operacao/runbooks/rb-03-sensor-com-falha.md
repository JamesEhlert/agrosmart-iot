# RB-03 — Sensor com falha ou leitura estranha

**Quando usar:**
- um sensor sumiu do painel ou está marcado como falha;
- um valor parece impossível;
- a irrigação não muda a umidade do solo.

**Falhas relacionadas:** FM-12 a FM-15 nos [modos de falha](../modos-de-falha.md).

## O que o sistema já faz

| Sensor | Falha detectada sozinha | Reação |
|---|---|---|
| Solo | Leitura bruta fora de 100–4080 (fio solto, curto) | `soil_fault`; as agendas **pulam** (RN-022) |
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
3. **Conferência de plausibilidade do solo** (manual, até existir a automática):
   - escolha uma irrigação recente de alguns minutos;
   - no gráfico, a umidade do solo precisa **subir** depois dela e cair devagar nas horas seguintes;
   - linha reta antes e depois = sensor fora da terra, travado ou a válvula não abriu (FM-06). Vá até a
     instalação: o sensor está enterrado? Saiu água?
4. **Recalibrar o solo:**
   - anote a leitura bruta (`soil_raw`) com o sensor no ar (seco) e dentro de um copo d'água (úmido);
   - grave os dois valores nas configurações da estação (`soil_raw_dry` e `soil_raw_wet`, de 100 a 4080,
     com pelo menos 100 de diferença).

   O servidor e o firmware conferem a faixa; um valor fora dela é recusado (`invalid_calibration`).
5. **Chuva:** "chuva agora" repetido em dias secos = sensor molhado ou oxidado. Limpe e seque a placa.
   Chuva visível sem `rain_detected` = sensor desligado ou com defeito. Até trocar, a previsão do tempo
   ainda protege as agendas (RN-031).

## Conferir

- O campo de falha sumiu da telemetria seguinte.
- Na próxima irrigação, a umidade do solo responde.
