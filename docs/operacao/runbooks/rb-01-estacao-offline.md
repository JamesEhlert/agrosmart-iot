# RB-01 — Estação offline

**Quando usar:**
- chegou o e-mail do alarme `AgroSmart-V5-Estacao-Offline` (cerca de 25 min sem telemetria);
- o painel mostra a estação **offline**;
- os comandos viram "sem confirmação";
- as agendas pulam com "telemetria velha".

**Falhas relacionadas:** FM-01, FM-02, FM-09 e FM-10 nos [modos de falha](../modos-de-falha.md).

## O que já está garantido sem você fazer nada

- **Válvula:** se estava aberta, fechou em até 3 min sem nuvem (RN-041).
- **Comandos:** com a estação offline o site recusa LIGAR ("A estação está offline..."); DESLIGAR continua liberado. Os que chegarem atrasados vencem (45 s o LIGAR, 120 s os outros) e a estação não os executa (RN-004).
- **Leituras:** vão para o cartão SD e serão enviadas na volta, em ordem e sem repetir. O cartão aguenta
  até ~16 dias.
- **Recuperação automática:**
  - o rádio Wi-Fi reinicia a cada 5 min sem conexão;
  - com 30 min de Wi-Fi bom e MQTT caído, a estação faz um reinício controlado (no máximo 3 por dia);
  - com 6 h sem nuvem, faz um reinício limpo.

**Não é preciso correr.** O risco real de uma queda longa é outro: as agendas não rodam e a planta fica
sem água.

## Passos

1. **A queda é só desta estação?** Abra o site em outra rede (no celular, sem Wi-Fi). O site e a API
   funcionando indicam que o problema é a estação ou a internet do local.
2. **Desde quando?** O cartão de saúde no site mostra o último contato. Anote o horário em UTC.
3. **Internet do local:** o roteador está ligado? Outro aparelho navega pela mesma rede?
4. **A estação está ligada?** Display: um toque no botão do display acende a tela por 5 min. Sem
   resposta = sem energia ou travada.
5. **Com acesso à placa**, ligue o cabo USB e abra o monitor serial (115200 baud). Procure:

   | Linha no serial | Significa | O que fazer |
   |---|---|---|
   | `[NET]` sem IP, tentando de novo | Wi-Fi fora do alcance ou senha trocada | Aproxime o roteador. A senha está compilada no firmware: trocá-la exige gravar um firmware novo |
   | Wi-Fi ok, `[MQTT]` ou `[TLS]` falhando | Internet sem saída, DNS, ou certificado recusado | Teste a internet do roteador. Certificado: siga o [RB-07](rb-07-troca-de-certificado.md) |
   | Reinícios com motivo *brownout* | Fonte fraca (FM-01) | Troque por uma fonte de 5 V 2 A de qualidade |
   | Modo seguro de energia ou de travamentos | Proteção ativa por 30 min (RN-043) | Resolva a causa; o modo seguro sai sozinho |
   | Relógio inválido | Bateria do RTC e NTP (FM-10) | Troque a bateria do RTC; a hora volta com a internet |

6. **Último recurso: reinicie a placa** (botão EN ou desligar e ligar). A válvula começa fechada (RN-040),
   e a fila do cartão sobrevive ao reinício.

## Conferir a volta

- O painel volta a **online**.
- Chega o e-mail de **OK** do alarme `AgroSmart-V5-Estacao-Offline` (em até 5 min depois da 1ª leitura).
- O gráfico do período da queda se preenche sozinho em alguns minutos. É a fila do cartão sendo
  enviada (`[DRAIN]` no serial).
- Se o buraco **não** se preencher, siga o [RB-04](rb-04-cartao-sd.md).
- Agendas perdidas durante a queda **não** são executadas depois, de propósito. Se a planta precisar de
  água, irrigue manualmente.

## Limite conhecido

- O alarme é de 3 períodos de 5 min sem telemetria, mas na prática o e-mail sai **cerca de 25 min** depois da
  última leitura (medido em 11/12/2026: 25 min 29 s), porque a contagem só começa no período seguinte ao da
  última leitura e o CloudWatch ainda espera antes de tratar o dado ausente como falha. Se o intervalo de telemetria da estação for
  configurado acima de 10 min, o alarme avisa à toa: ajuste o intervalo ou a janela do alarme
  (`tools/aws/infra4_aws.py`).
- O alarme soma a telemetria de **todas** as estações. Com uma só (hoje), basta; com várias, a queda
  de uma delas não apareceria. Aí será preciso uma métrica por estação.
- O e-mail avisa, mas não resolve: as agendas continuam sem rodar até a estação voltar (FM-09 segue
  com prioridade Média).
