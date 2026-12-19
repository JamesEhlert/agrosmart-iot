# RB-06 — Pedidos recusados com 429

**Quando usar:**
- uma pessoa legítima diz que está sendo barrada;
- disparou o alarme de pico de 4XX.

**Falha relacionada:** FM-25 nos [modos de falha](../modos-de-falha.md).

## As camadas de limite

| Camada | Limite | Quem barra | Regra |
|---|---|---|---|
| API Gateway (antes de qualquer função) | 10 pedidos/s no geral, 3/s em `/command` | AWS | D-01 no [modelo de ameaças](../../seguranca/modelo-de-ameacas.md) |
| Por pessoa, em janela de 60 s | Titular: 30 comandos/min.<br>Convidado: 12/min **por sessão**.<br>Ajustes da estação: 6/min | SendCommand | RN-007 |
| Proteção do relé, por estação | 6 LIGAR seguidos, depois 1 a cada 30 s; 2 s entre fechar e reabrir | SendCommand **e** firmware | RN-006 |
| Resgate de passe de convidado | 6 tentativas/min por IP; 30 falhas em 15 min bloqueiam os códigos errados por 10 min (o certo entra, desde a 5.46.0) | SendCommand | RN-051 |
| Uso do convidado | 5 min por acionamento, 30 min por sessão, intervalo entre LIGAR | SendCommand | RN-052 |
| Leituras (`GET /telemetry`), em janela de 60 s | Titular: 120/min.<br>Convidado: 60/min **por sessão**.<br>Leitura curta custa 1; período, gráfico ou página grande custa 5 | GetTelemetry (desde a 5.30.0) | RN-056 |

**DESLIGAR nunca é barrado pela proteção do relé.** Pelo limite por pessoa, só numa inundação (3× o
limite).

## Passos

1. **Ler a resposta:** status 429 com o cabeçalho `Retry-After` (segundos) e um motivo no corpo.
   - Se a pessoa esperar esse tempo e tentar de novo, a ação passa.
   - **Não há como "liberar" alguém antes:** os contadores expiram sozinhos em ~2 min (TTL do DynamoDB).
     Mexer neles à mão não é necessário nem recomendado.
2. **Alguém legítimo barrado com frequência?** Veja qual camada:
   - **Convidado no fim da cota da sessão:** comportamento esperado. Gere um passe novo, se fizer
     sentido.
   - **Titular batendo no limite por pessoa:** quase sempre é o site repetindo pedidos (um botão
     apertado várias vezes, uma aba duplicada). Feche as abas extras.
   - **Leituras (motivo `telemetry_rate_limited`):** o site normal gasta cerca de 30 por minuto mesmo
     esperando a confirmação de um comando. Bater em 120 (titular) ou 60 (convidado) quase sempre é
     muitas abas abertas na mesma conta ou na mesma sessão. No log da função de leituras, o aviso
     `tel_rate_limit_fallback_ram` diz que o contador está só na memória (sem acesso à tabela de limites).
3. **Pico de 4XX (alarme) sem queixa de ninguém:** provavelmente um robô ou um teste.
   - **Confirmar:** o log de acesso da API mostra rotas, códigos e horários. O IP fica guardado por 30
     dias e não deve ser copiado para fora da AWS.
   - **Decidir:** os limites já contêm o robô. Só considere bloquear na borda (WAF, que é pago, P-03) se
     ele durar dias e encarecer a conta. Isso é decisão do titular.

## Conferir

O alarme volta a OK sozinho no período seguinte sem pico.
