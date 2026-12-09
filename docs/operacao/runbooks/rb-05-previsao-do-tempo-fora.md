# RB-05 — Previsão do tempo fora do ar

**Quando usar:**
- o histórico das agendas mostra que a previsão estava indisponível;
- o aviso de "chuva provável" do site sumiu.

**Falha relacionada:** FM-24 nos [modos de falha](../modos-de-falha.md).

## O que o sistema já faz

- **No agendador:** faz 1 nova tentativa (5 s cada); se a Open-Meteo continuar fora, a agenda **segue**
  normalmente (RN-032).
  - Isso é proposital: a previsão **economiza água**, não protege nada.
  - As proteções são locais: sensor de chuva, umidade do solo e os tetos de duração.
- **No site:** o aviso de "chuva provável" (RN-033) depende da previsão e do barômetro. Sem previsão, não
  há aviso. Os gráficos continuam funcionando.

**Pior caso:** irrigar umas horas antes de uma chuva que a previsão teria avisado. Não há risco à
instalação.

## Passos

1. **É a Open-Meteo ou é a rede da AWS?** Faça uma chamada de teste pelo navegador com **coordenadas de
   uma capital qualquer**, nunca as da estação. Por exemplo:
   `https://api.open-meteo.com/v1/forecast?latitude=-15.8&longitude=-47.9&hourly=precipitation_probability&forecast_days=1`.
   Se vier um JSON com a previsão, a Open-Meteo está no ar.
2. **Fora do ar do lado deles:** nada a fazer. A volta é automática na próxima execução do agendador, que
   roda a cada minuto.
3. **Fora há mais de um dia e vai chover:** se quiser evitar irrigar, pause as agendas no site enquanto
   durar. Não desligue o controle climático: ele volta a valer sozinho quando a previsão voltar.
4. **Falha só do nosso lado** (a Open-Meteo responde para você, mas o agendador registra falha):
   - leia os logs do agendador seguindo o [RB-00](rb-00-alarme-recebido.md), passo 2, com
     `FN=AgroSmart_Scheduler_Logic`;
   - procure o evento da previsão e o código HTTP.

## Conferir

O próximo disparo de agenda com o controle climático ligado registra a decisão da previsão, e não mais
a indisponibilidade.
