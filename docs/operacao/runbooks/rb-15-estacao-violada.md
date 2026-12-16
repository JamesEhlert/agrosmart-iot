# RB-15 — Estação roubada, perdida ou com a caixa violada

**Quando usar:**
- a estação sumiu do jardim, ou a caixa foi aberta sem você (lacre rompido, parafuso mexido);
- a placa foi perdida, vendida ou descartada sem apagar a memória.

**Falha relacionada:** acesso físico (SEC-09) no [modelo de ameaças](../../seguranca/modelo-de-ameacas.md); troca do
certificado no [RB-07](rb-07-troca-de-certificado.md).

**Tempo:** 10 min para conter; cerca de 1 h para a placa nova (RB-07). **Impacto:** a estação fica sem nuvem até a
placa nova; as agendas ficam "sem confirmação", e nenhuma válvula abre (não há estação para abrir).

## O que quem pegou a placa consegue (e o que não consegue)

A memória da placa não é cifrada (decisão do projeto: placa reutilizável). Quem tem a placa ou o binário tem:

| Tem | Consequência | Contenção |
|---|---|---|
| Certificado e chave **desta** estação | Conectar ao AWS IoT **como esta estação** e mandar telemetria ou confirmações falsas **só dela**: a política só permite os tópicos da própria estação ([ADR 0001](../../adr/0001-mqtt-mutual-tls-per-station.md)) | Desligar o certificado (passo 2) |
| Senha do Wi-Fi do roteador da estação | Entrar nessa rede | Trocar a senha do roteador (passo 4) |

Ela **não** tem: a chave que assina o firmware (a estação só guarda a chave **pública** e recusa firmware sem a
assinatura certa), credencial do Firebase, do Google ou de outra estação, nem acesso ao site como titular.

## Passos

1. **Anotar** a hora em UTC em que a estação ficou offline (painel, ou e-mail do alarme
   `AgroSmart-V5-Estacao-Offline`) e o estado do lacre.
2. **Desligar o certificado da estação** (CloudShell; dá para desfazer). Pegue o ID com
   `aws iot list-thing-principals --thing-name <DEVICE_ID>` e rode:

   ```bash
   aws iot update-certificate --certificate-id <ID_DO_CERTIFICADO> --new-status INACTIVE
   ```

   A partir daqui, a placa levada não conecta mais à AWS. Se a estação apenas caiu e voltou, reative com
   `--new-status ACTIVE`.
3. **Pausar as agendas** pelo site (Agendas → desligar), para o histórico não encher de "sem confirmação".
4. **Trocar a senha do Wi-Fi** do roteador da estação e a senha de administração dele.
5. **Procurar uso indevido** no período entre o passo 1 e o passo 2: mensagens da estação no log de erros das regras
   do IoT, telemetria estranha no gráfico, confirmações de comandos que ninguém mandou. Anote o que achar.
6. **Placa nova:** siga o [RB-07](rb-07-troca-de-certificado.md) desde o passo 1 (chave nova gerada no PC, que não
   sai dele), com a senha nova do Wi-Fi no arquivo de segredos local, e grave pelo USB a mesma release assinada.
7. **Revogar o certificado antigo** (não dá para desfazer) quando a placa nova estiver estável: `REVOKED`,
   desvincular e apagar, como no passo 9 do RB-07.
8. **Fechar a caixa nova** com outro lacre numerado e registrar o número e a data (UTC).

## Conferir

- `list-thing-principals` mostra só o certificado novo, e o antigo está `REVOKED`.
- O painel mostra a estação nova online e um comando curto confirmado.
- O roteador não aceita mais a senha antiga.
- Ficou registrado: hora da perda, hora da contenção (passo 2), o que foi achado no passo 5 e o número do lacre novo.

## Para não precisar

- Caixa fechada com lacre ou parafuso especial e fora da vista da rua.
- O plano de tirar a credencial do binário (gravada à parte na memória da estação, com OTA sem segredo) está no
  backlog (SEC-09): aí um binário copiado deixa de servir para conectar.
