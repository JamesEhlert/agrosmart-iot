# RB-13 — Trocar a placa da estação no campo

**Quando usar:**
- a placa ESP32 da estação queimou, não liga ou ficou presa num ciclo de reinícios que a volta automática não resolve;
- a placa vai para a bancada (diagnóstico, gravação pelo USB) e uma reserva fica no lugar.

**Falha relacionada:** FM-17 e os modos de falha de hardware nos [modos de falha](../modos-de-falha.md). Se a placa
foi **levada** ou a caixa violada, use o [RB-15 (estação roubada ou violada)](rb-15-estacao-violada.md), que troca também o certificado pelo
[RB-07](rb-07-troca-de-certificado.md).

**Tempo:** cerca de 1 h (30 min na bancada + 30 min no jardim). **Impacto:** a estação fica offline durante a troca;
agendas desse período ficam "sem confirmação" e nenhuma válvula abre.

## O que a placa reserva precisa ter

A identidade da estação (nome da coisa no AWS IoT, certificado, chave do TLS e senha do Wi-Fi) é compilada no
firmware. Gravar a **mesma release** na reserva faz dela a mesma estação para a nuvem: nada muda na AWS, no Firebase
nem no site.

| Fica na placa (memória interna) | Na troca |
|---|---|
| Calibração do sensor de solo e intervalo das leituras | Volta ao padrão de fábrica: **reenviar pelo site** (passo 7) |
| `command_id` recentes e confirmações ainda sem recibo | Ficam na placa velha. Comandos antigos não são repetidos: a estação recusa comando vencido, com mais de 120 s (RN-004) |
| Sequência das leituras e contadores de boot | Recomeçam. A nuvem aceita o recomeço da memória (presença com `boot_id` novo) |
| Fila de leituras guardadas sem internet e caixa-preta | Ficam no **cartão microSD**: passe o cartão para a reserva |

## Regras de segurança deste procedimento

- **Nunca as duas placas ligadas ao mesmo tempo com Wi-Fi.** As duas têm o mesmo certificado: a AWS derruba uma
  quando a outra conecta, elas se alternam e a auditoria do Device Defender aponta certificado compartilhado. A placa
  velha só volta a ligar com o Wi-Fi fora de alcance ou depois de regravada.
- Desligue a **energia da válvula (220 V)** antes de abrir a caixa. O resto é baixa tensão.
- A placa reserva gravada leva a credencial da estação: guarde-a como guardaria uma chave.

## Passos

### Na bancada

1. **Escolher a versão:** a mesma que o painel mostra na estação (ou a última release publicada, se a estação não
   responde). Use a release **assinada** guardada no PC, nunca uma build solta.
2. **Gravar a reserva pelo USB** com essa release (o roteiro de bancada do repositório privado tem o bloco, com
   backup da memória antes). Monitor serial fechado durante a gravação.
3. **Conferir na bancada**, **com a placa velha desligada**:
   - o boot mostra a versão certa e o relé **desligado**;
   - a estação conecta e o painel a mostra online;
   - um comando curto (10 s) é confirmado com ACK, com a válvula **desligada da rede** (só o clique do relé).
4. **Desligar a reserva** e levá-la ao jardim.

### No jardim

5. **Desligar tudo** na ordem: 220 V da válvula, depois a fonte da estação. Anotar a hora (UTC).
6. **Trocar a placa:**
   - tirar a placa velha da expansão, sem mexer nos fios;
   - passar o cartão microSD para a reserva;
   - encaixar a reserva na mesma posição (conferir o sentido pelo pino EN e pelo jumper de 3,3 V).
7. **Ligar a fonte da estação** (220 V da válvula ainda desligado) e, pelo site:
   - conferir a estação online e uma leitura nova;
   - **reenviar a calibração do solo e o intervalo das leituras** (Configurações → Estação → gravar na estação);
   - conferir que a leitura de solo voltou a fazer sentido.
8. **Religar o 220 V da válvula** e fazer uma rega curta (10–30 s) olhando a instalação.
9. **Fechar a caixa** (lacre) e registrar: hora da troca (UTC), versão gravada, número do lacre.

## Conferir

- Painel online, leituras chegando no intervalo de campo e nenhum alarme de estação offline depois de 1 h.
- A fila do cartão foi devolvida (o gráfico preenche o período em que a estação ficou fora).
- `list-thing-principals` continua mostrando **só** o certificado de sempre.

## A placa velha

- Leve-a para a bancada, longe do Wi-Fi da estação. Para estudar o defeito, ligue só pelo USB do PC.
- Antes de reutilizar, descartar ou emprestar: **apague a memória inteira** (`erase_flash`), porque ela leva a
  credencial da estação.
