# RB-07 — Trocar o certificado da estação

**Quando usar:**
- suspeita de que o certificado vazou (achado do AWS IoT Device Defender, placa perdida ou roubada,
  firmware copiado);
- para treinar o procedimento antes de precisar dele.

**Falha relacionada:** FM-26 nos [modos de falha](../modos-de-falha.md); pendência P-11 do
[modelo de ameaças](../../seguranca/modelo-de-ameacas.md#6-riscos-aceitos-e-pendências).

**Tempo:** cerca de 1 h. **Impacto:** nenhum, se seguido em ordem. O certificado antigo só é desligado
depois que o novo for provado.

## Como funciona hoje

A estação se conecta com TLS mútuo: um certificado e uma chave privada **só dela**, compilados no
firmware ([ADR 0001](../../adr/0001-mqtt-mutual-tls-per-station.md)). O certificado está ligado à "coisa"
(Thing) da estação e a uma política que só permite os tópicos dela.

Ele vale até 2049. A proteção real não é a validade: é poder **desligar e revogar** um certificado e
trocar por outro.

Como o certificado vai dentro do firmware, quem tem a imagem do firmware tem a credencial. Tirar a
credencial do binário e gravá-la à parte na memória da estação está no backlog (SEC-09).

## Regras de segurança deste procedimento

- **A chave privada nova nasce no seu PC e não sai dele.** A AWS recebe só um pedido de certificado
  (CSR), que não contém a chave.
- Guarde a chave e o CSR numa pasta fora do repositório e fora de Downloads e da Área de Trabalho. A
  chave **nunca** entra no Git, em chat, em print ou em log.
- **Desligar** um certificado (`INACTIVE`) dá para desfazer. **Revogar** (`REVOKED`) não dá. Revogue só
  no fim, depois de dias com o novo funcionando.

## Passos

1. **Anotar o estado atual** (CloudShell, só leitura):

   ```bash
   aws iot list-thing-principals --thing-name <DEVICE_ID>
   aws iot list-attached-policies --target <ARN_DO_CERTIFICADO_ATUAL>
   ```

   Guarde o ID do certificado atual e o nome da política.
2. **Gerar a chave e o CSR no PC.** O OpenSSL vem com o Git para Windows. Use RSA 2048, o mesmo tipo dos
   certificados que o AWS IoT emite:

   ```powershell
   $pasta = 'C:\caminho\protegido\certificado-<UTC>'
   New-Item -ItemType Directory -Force -Path $pasta | Out-Null
   & 'C:\Program Files\Git\usr\bin\openssl.exe' req -new -newkey rsa:2048 -nodes `
     -keyout "$pasta\estacao.key" -out "$pasta\estacao.csr" -subj '/CN=<DEVICE_ID>'
   if ($LASTEXITCODE -ne 0) { throw 'openssl falhou' }
   ```

3. **Emitir o certificado novo a partir do CSR.** Envie **só** o `estacao.csr` ao CloudShell (menu
   *Actions → Upload file*):

   ```bash
   aws iot create-certificate-from-csr --certificate-signing-request file://estacao.csr \
     --set-as-active --certificate-pem-outfile estacao.crt \
     --query '{arn:certificateArn,id:certificateId}'
   ```

4. **Ligar o certificado novo à política e à estação**, **sem** desligar o antigo. Os dois ficam válidos
   durante a troca:

   ```bash
   aws iot attach-policy --policy-name <POLITICA> --target <ARN_NOVO>
   aws iot attach-thing-principal --thing-name <DEVICE_ID> --principal <ARN_NOVO>
   ```

5. **Colocar o certificado novo no firmware.** Baixe o `estacao.crt` do CloudShell e apague a cópia de lá
   (`rm estacao.crt estacao.csr`). No PC:
   - troque `AWS_CERT_CRT` e `AWS_CERT_PRIVATE` no `secrets.h` (o arquivo nunca vai para o Git; o modelo
     é o `secrets.example.h`);
   - aumente a versão do firmware.
6. **Instalar, de preferência por OTA.** A OTA dá uma rede de segurança de graça:
   - a versão nova precisa conectar ao MQTT para ser aprovada;
   - se o certificado novo estiver errado, a estação **volta sozinha** para a versão anterior, que ainda
     tem o certificado antigo, válido (FM-17).

   Pelo cabo USB também funciona, mas sem essa volta automática.
7. **Provar** que a estação conectou com o certificado **novo**:
   - painel online e telemetria chegando;
   - no serial, a versão nova aprovada (`[OTA][VERIFY]`);
   - um comando curto confirmado com ACK.
8. **Desligar o antigo** (dá para desfazer):

   ```bash
   aws iot update-certificate --certificate-id <ID_ANTIGO> --new-status INACTIVE
   ```

   A estação precisa continuar online. Se cair, ela ainda está com o antigo: reative-o com
   `--new-status ACTIVE` e volte ao passo 6.
9. **Depois de alguns dias estável, remover o antigo:**
   - desligue-o da estação e da política (`detach-thing-principal`, `detach-policy`);
   - marque-o como `REVOKED`, se houve suspeita de vazamento;
   - apague-o (`delete-certificate`, que só aceita certificado desligado e sem vínculos).

## Conferir

- `list-thing-principals` mostra só o certificado novo.
- A próxima auditoria diária do Device Defender não aponta nada sobre a estação.
- Registre a data (UTC) da troca e o ID do certificado novo. **Nunca** registre a chave.

## Se o motivo foi vazamento

- Faça os passos 8 e 9 **no mesmo dia**, com `REVOKED`.
- Procure no CloudTrail e no log de erros das regras do IoT por conexões ou mensagens estranhas no
  período.
- As imagens antigas do firmware no bucket de OTA carregam o certificado antigo. Depois de revogado, ele
  não serve para nada.
