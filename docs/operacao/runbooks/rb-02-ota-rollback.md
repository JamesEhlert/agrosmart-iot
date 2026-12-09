# RB-02 — Atualização de firmware que falhou ou voltou

**Quando usar:** uma atualização remota (OTA) terminou com `ota_rollback`, falhou no download ou a
estação parece presa numa versão.
**Falhas relacionadas:** FM-16, FM-17 e FM-18 nos [modos de falha](../modos-de-falha.md).

## O que já está garantido

- **A válvula fica fechada a OTA inteira.** A OTA é recusada com a válvula aberta (`ota_valve_busy`), e
  comandos de válvula são recusados durante a OTA (RN-008).
- **A versão em uso não é tocada** até a nova estar inteira e conferida: tamanho, SHA-256 e assinatura
  ECDSA ([ADR 0004](../../adr/0004-signed-ota-without-secure-boot.md)).
- **A versão nova precisa se provar.** Ela tem que conectar ao MQTT, ficar 90 s contínuos conectada e
  terminar com memória folgada. Senão, a estação **volta sozinha** para a versão anterior e bloqueia a
  nova (`ota_version_blocked`).

## Passos

1. **Ler o motivo** no painel de firmware do site ou no histórico do comando `ota`:

   | Motivo | O que houve | Próximo passo |
   |---|---|---|
   | `ota_rollback` | A versão nova não se provou saudável | Passo 2. **Não** publique de novo a mesma versão: ela está bloqueada, e com razão |
   | `ota_signature_invalid`, `ota_signature_missing`, `manifest_signature_rejected` | Imagem sem assinatura válida | Gere de novo pelo processo assinado. **Nunca** desligue a conferência. Se você não gerou essa imagem, trate como incidente de segurança |
   | `ota_power_loss`, falha de download | Energia ou internet caiu no meio | Espere a rede estabilizar e peça de novo. A versão em uso não foi tocada |
   | `ota_same_version`, `ota_downgrade_blocked` | Versão igual ou mais antiga (RN-081) | Publique uma versão com número maior |
   | Estação "não pronta" | Recém-ligada ou reconectou há pouco (RN-081) | Espere alguns minutos |

2. **Investigar um `ota_rollback`.** Com a placa no USB, grave o serial durante uma nova tentativa *numa
   versão corrigida*. Procure:
   - quanto tempo a versão nova levou para conectar;
   - se a conexão caiu durante os 90 s de observação;
   - quanta memória sobrou (`[OTA][SELF-TEST]`, `[OTA][VERIFY]`, `[MEM]`).

   Em geral, a causa é algo que a versão nova faz logo no boot: um laço, memória demais ou um defeito na
   conexão.
3. **Corrigir, aumentar a versão e publicar a nova imagem assinada.** O número precisa ser maior que o da
   versão bloqueada.
4. **Se a estação não voltar sozinha** (raro: as duas partições ruins, ou o boot travado antes da rede):
   - grave pelo cabo USB a última versão boa (`pio run -t upload`);
   - a release assinada anterior fica guardada pelo processo de publicação, justamente para isso.

## Conferir

- A versão no painel é a esperada, e a partição foi aprovada (`[OTA][VERIFY]` no serial, ou o campo de
  versão na telemetria).
- Um comando LIGAR curto (1 min), com alguém olhando a instalação, termina com ACK `done`.
