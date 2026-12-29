# Glossário

Termos do projeto, em ordem alfabética, com o exemplo do AgroSmart.

| Termo | Significado |
|---|---|
| **ACK (confirmação)** | Mensagem que a estação envia dizendo o que fez com um comando (`started`, `done`, `failed`…). É o que o histórico mostra como verdade, não o pedido. |
| **ADR** | *Architecture Decision Record*: registro curto de uma decisão de arquitetura, com contexto e consequências. Ficam em [`docs/adr/`](../adr/). |
| **Agenda** | Irrigação programada (horário, dias, duração). Passa pela cadeia de verificações da RN-022 antes de disparar. |
| **Authorizer** | Função que o API Gateway chama antes da Lambda para conferir o token de login do Firebase. |
| **Balde de fichas** (*token bucket*) | Limite de rajada: até N ações seguidas, depois uma a cada X segundos. Usado no LIGAR da válvula (RN-006). |
| **BOLA / IDOR** | Falha em que alguém troca um identificador (ex.: `device_id`) e acessa o que não é seu. Evitada conferindo a posse no servidor a cada pedido. |
| **Brownout** | Queda momentânea de tensão que reinicia a placa. Uma série delas ativa o modo seguro (RN-043). |
| **`command_id`** | Identificador único de cada comando. Base da idempotência. |
| **Convidado** (Usuário Teste) | Pessoa que entra com um passe temporário gerado pelo titular, com permissões reduzidas. |
| **Estação** | O equipamento no campo: ESP32 com sensores, relé da válvula, cartão microSD e tela. |
| ***Fail-closed*** | Na dúvida, não faz. Ex.: leitura sem o campo de chuva → a agenda não dispara. |
| ***Fail-open*** | Na falha de um recurso não essencial, segue. Ex.: previsão do tempo fora do ar → a agenda segue, porque os sensores locais continuam protegendo (RN-032). |
| **Estado seguro** | Válvula fechada. Toda falha leva para ele (RN-040 a RN-042). |
| **hPa** | Hectopascal, unidade de pressão do ar. A tendência em 3 h ajuda a prever chuva (RN-033). |
| **Idempotência** | Repetir a mesma operação não muda o resultado. Ex.: reenviar o mesmo `command_id` não abre a válvula duas vezes. |
| **mTLS** | TLS mútuo: servidor e estação se identificam por certificado. Cada estação tem o seu. |
| **MQTT** | Protocolo leve de mensagens por tópicos, usado entre a estação e o AWS IoT Core. |
| **NVS** | Memória não volátil do ESP32. Guarda dados que precisam sobreviver a uma queda de energia. |
| **OTA** | *Over-the-air*: atualização do firmware pela internet, assinada e com volta automática se falhar. |
| **Outbox** | Fila de confirmações guardadas na NVS até a nuvem responder com um recibo. |
| **Passe** | Código `AGRO-XXXX-XXXX` de uso único que abre uma sessão de convidado. |
| **Recibo** | Resposta da nuvem a uma confirmação (`committed` ou `duplicate`). Só com ele a estação libera a vaga no outbox. |
| **Sessão do convidado** | Período em que um passe resgatado vale. Conferida no servidor e nas regras a cada acesso; revogável na hora. |
| **Telemetria** | Leitura periódica dos sensores e da saúde da estação (padrão a cada 30 s). |
| **`telemetry_seq`** | Contador das leituras, sem buracos. Permite provar que nenhuma leitura se perdeu ou repetiu. |
| **Titular** | Dono da estação, com acesso completo, que entra pelo login Google. |
| **TTL** | *Time to live*: o banco apaga o item sozinho depois de um prazo. |
| **WAL / fila no cartão** | Registro em que a leitura é gravada no cartão **antes** de ser enviada; só sai da fila depois de 75 s seguidos de conexão estável após o envio (não há recibo por leitura). |
