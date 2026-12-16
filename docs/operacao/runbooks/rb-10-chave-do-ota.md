# RB-10 — Chave que assina o firmware: perdida, vazada ou para trocar

**Quando usar:**
- a chave privada que assina o firmware sumiu (disco perdido, PC reinstalado sem a cópia offline);
- há suspeita de que alguém copiou essa chave;
- para treinar a troca antes de precisar dela.

**Falha relacionada:** FM-17 nos [modos de falha](../modos-de-falha.md); T-03 no
[modelo de ameaças](../../seguranca/modelo-de-ameacas.md); decisões em
[ADR 0004](../../adr/0004-signed-ota-without-secure-boot.md) e [ADR 0014](../../adr/0014-ota-only-in-the-field-with-probation.md).

**Tempo:** 15 min para conter; a troca depende do caso (veja a tabela). **Impacto:** enquanto a chave não for trocada,
nenhuma atualização remota é publicada. A estação continua regando e mandando leituras normalmente.

## Como funciona hoje

| Peça | Onde fica | O que faz |
|---|---|---|
| Chave **privada** (ECDSA P-256) | Só no PC do titular, fora do repositório e de qualquer nuvem, com uma cópia offline guardada longe da senha | Assina o manifesto de cada versão (versão + SHA-256 + tamanho) |
| Chave **pública** na estação | Compilada no firmware (`firmware/station/include/config/ota_signing_pubkey.h`), com um identificador curto (`OTA_SIGNING_KEY_ID`) | A estação recusa qualquer imagem cuja assinatura não confira com ela |
| Chave **pública** no servidor | Variável de ambiente da função de comandos | O servidor recusa oferecer à estação um manifesto com assinatura errada |

A estação confia em **uma chave só**. O script de release recusa assinar com uma chave privada que não seja a do
identificador compilado no firmware: é isso que impede assinar uma versão com a chave errada por engano.

## O que fazer em cada caso

| Caso | Risco real | O que fazer |
|---|---|---|
| **Chave vazada** (com a privada ainda em mãos) | Quem tem a chave consegue assinar um firmware que a estação aceita. Para instalar, ainda precisa fazer a oferta chegar à estação, o que hoje exige o titular logado no site ou acesso à conta da AWS | Conter (passos 1–3) e trocar a chave (passos 4–9) **no mesmo dia** |
| **Chave perdida** (sem nenhuma cópia) | Nenhuma versão nova pode ser instalada por OTA. A estação segue funcionando na versão atual | Conter (passos 1–3). A troca só é possível **pelo cabo USB**: gravar na bancada uma versão com a chave pública nova. No jardim, isso significa ir até a caixa com o notebook |
| **Troca planejada** | — | Passos 4–9, com calma, numa versão de manutenção |

## Passos

### Conter

1. **Anotar** a hora em UTC e o que aconteceu (de onde a chave pode ter saído).
2. **Tirar qualquer oferta pendente do site.** Se houver uma atualização oferecida e ainda não instalada, retire-a
   (o script que faz isso fica no repositório privado). Assim nenhuma versão chega à estação por engano enquanto a
   situação não estiver clara.
3. **Se foi vazamento**, conferir as portas que alguém precisaria usar junto com a chave:
   - CloudTrail: quem mexeu no bucket de firmware e na função de comandos no período;
   - histórico de comandos da estação: alguma oferta de OTA que você não fez;
   - conta do titular no Google: sessões e dispositivos desconhecidos (troque a senha e confira o MFA).

### Trocar a chave

4. **Gerar o par novo no PC**, numa pasta protegida fora do repositório (o OpenSSL vem com o Git para Windows):

   ```powershell
   & 'C:\Program Files\Git\usr\bin\openssl.exe' ecparam -name prime256v1 -genkey -noout -out <pasta>\ota_nova.pem
   & 'C:\Program Files\Git\usr\bin\openssl.exe' ec -in <pasta>\ota_nova.pem -pubout -out <pasta>\ota_nova_pub.pem
   ```

   Faça já a **cópia offline** da privada nova (mídia separada, guardada longe da senha). A chave privada **nunca**
   entra no Git, em chat, em print ou em log.
5. **Pôr a chave pública nova no firmware** (`ota_signing_pubkey.h`, com o identificador novo) e aumentar a versão.
6. **Instalar essa versão na estação:**
   - **com a chave antiga ainda confiável** (troca planejada): a versão de transição precisa ser **assinada com a
     chave antiga** e carregar a pública nova. O script de release de hoje recusa essa combinação de propósito; o
     modo de transição entra junto com a melhoria KEY-OTA-01 (abaixo). Até lá, use o caminho do USB;
   - **com a chave antiga perdida ou vazada**: pelo cabo USB, na bancada, com a estação fora da caixa.
7. **Trocar a chave pública no servidor** (variável da função de comandos), com o script de configuração do
   repositório privado, que guarda o valor anterior e só aceita uma chave **pública**.
8. **Provar a troca** com uma versão de manutenção seguinte, assinada com a chave nova, instalada por OTA:
   - no serial, `[OTA][SIG] Assinatura ECDSA P-256 válida` com o identificador novo;
   - a versão aprovada no painel.
9. **Aposentar a chave antiga:** apagar a privada antiga e as cópias dela (inclusive a offline) e registrar a data
   (UTC) e o identificador novo. **Nunca** registre a chave.

## Conferir

- O painel mostra a versão do passo 8 aprovada pela estação.
- Uma imagem assinada com a chave antiga é recusada pela estação (teste de bancada com uma build de teste).
- A cópia offline da chave nova foi testada: assinar um manifesto de teste com ela e conferir com a pública.

## Para não precisar

- **KEY-OTA-01 (no backlog):** o firmware aceitar duas chaves públicas, a principal e uma reserva que só existe
  offline. Com isso, perder ou vazar a principal vira uma troca por OTA assinada com a reserva, sem cabo.
- Ensaiar a cópia offline uma vez por semestre (assinar um manifesto de teste com ela).
