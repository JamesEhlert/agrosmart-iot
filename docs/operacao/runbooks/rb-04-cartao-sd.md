# RB-04 — Cartão SD

**Quando usar:**
- o cartão de saúde mostra o SD com erro;
- os contadores `sd_err` ou `sd_lost` sobem na telemetria;
- o gráfico tem um buraco que **não** se preenche depois de uma queda de internet.

**Falha relacionada:** FM-11 nos [modos de falha](../modos-de-falha.md).

## Para que serve o cartão

| Pasta | Conteúdo | Pode perder? |
|---|---|---|
| `/queue` | Fila de leituras ainda não confirmadas pela nuvem | **Não.** É o que garante "nada se perde" numa queda |
| `/historico` | Cópia em CSV, por dia, das leituras já enviadas | Sim: a nuvem já tem tudo. Dias com mais de 180 dias, ou os mais antigos quando o cartão passa de 80 % de uso, são apagados sozinhos |

Sem cartão, a estação funciona normalmente **enquanto estiver online**. O cartão só faz falta numa
queda de internet.

## O que o sistema já faz

- **Montagem:** no boot, até 4 tentativas, a 4 MHz e a 1 MHz (cartões lentos montam na frequência
  menor).
- **Recuperação:** se o cartão some com a placa ligada, há uma nova tentativa a cada 5 s nos 2 primeiros
  minutos e a cada 30 s depois.
- **Conferência de cada gravação:** a fila guarda as últimas linhas também na memória. Uma gravação que
  falhou é refeita (`sd_repair`); linhas que não deu para refazer entram no contador `sd_lost`.
- **Espaço:** a fila cresce até 64 MB (~16 dias sem internet), sempre deixando 8 MB livres. Se encher,
  apaga o histórico mais antigo, nunca a fila.

## Passos

1. **Ler os números** na telemetria mais recente: `sd_ok`, `sd_free_mb`, `sd_used_pct`, `sd_err`,
   `sd_repair`, `sd_lost`.
   - `sd_ok = false`: o cartão não montou → passo 2.
   - `sd_err` ou `sd_repair` subindo, com `sd_lost = 0`: o cartão está falhando, mas a proteção está
     funcionando. Planeje a troca, sem urgência.
   - `sd_err` parado e `sd_err_ago` (segundos desde o último erro, firmware 5.32.2+) acima de 3600, com
     `sd_ok = true`: foi um erro isolado e a estação remontou o cartão sozinha (mau contato, cartão
     tirado e recolocado). O site mostra "Cartão de memória OK (recuperou sozinho)" e mantém a contagem.
     Nada a fazer; se voltar a acontecer, trate como cartão falhando.
   - `sd_lost > 0`: houve perda de leituras. Troque o cartão.
2. **Trocar ou reformatar.** Faça com a **estação online e a fila vazia**: `pending` em 0 no serial
   (`[SD][FLUSH]`), ou nenhuma queda recente.
   1. Desligue a placa. Nunca tire o cartão com ela ligada: pode corromper o sistema de arquivos.
   2. Para guardar o histórico local, copie a pasta `/historico` para o PC.
   3. Formate em FAT32 (cartões até 32 GB) ou use um cartão novo de boa marca. Cartões falsificados
      mentem a capacidade e falham do nada.
   4. Recoloque o cartão e ligue a placa. As pastas são recriadas sozinhas.
3. **Buraco que não se preencheu:** compare o `telemetry_seq` antes e depois do buraco no gráfico ou na
   tabela. A sequência não tem lacunas por projeto. Um salto confirma perda, e `sd_lost` diz quantas
   linhas. Não há como recuperar essas leituras na nuvem; registre o período.

## Conferir

- `sd_ok = true` e `sd_free_mb` coerente com o tamanho do cartão.
- Faça uma queda curta de teste (desligue o roteador por 5 min, com a válvula **fechada**). Na volta, o
  buraco se preenche e o `telemetry_seq` segue sem saltos.
