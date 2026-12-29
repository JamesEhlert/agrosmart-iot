# RB-11 — Conta invadida (AWS, Google ou GitHub)

**Quando usar:**
- chegou um aviso de login, de chave exposta ou de senha trocada que não foi você;
- apareceu recurso, custo, commit ou usuário que você não reconhece;
- o computador do titular foi roubado ou infectado.

**Falha relacionada:** E-05 no [modelo de ameaças](../../seguranca/modelo-de-ameacas.md). Se só a **estação** foi levada,
use o [RB-15](rb-15-estacao-violada.md); se só a **chave do firmware** vazou, o [RB-10](rb-10-chave-do-ota.md).

**Tempo:** 15 min para conter cada conta; meio dia para conferir tudo. **Impacto:** durante a contenção o site pode ficar
sem comandos. A estação continua em segurança sozinha: sem nuvem por 3 min, fecha a válvula (RN-041).

## Regra de ouro

Faça tudo de **outro aparelho**, limpo. Trocar a senha num computador infectado entrega a senha nova. E comece pelo
**e-mail do titular**: quem controla o e-mail redefine a senha de todas as outras contas.

Ordem: **e-mail/Google → AWS → GitHub → computador**.

## O que cada conta permite

| Conta invadida | Pior efeito | O que segura mesmo assim |
|---|---|---|
| **AWS** | Apagar dados, gastar dinheiro, mandar comandos à estação | A estação corta em 900 s e recusa comando vencido (RN-002, RN-004); firmware sem a assinatura certa é recusado, porque a chave não está na AWS; orçamento com aviso por e-mail |
| **Google / Firebase** | Ler e apagar histórico, trocar as regras do Firestore, publicar outro site no mesmo endereço | O backend confere o dono da estação em todo comando; regras e site estão no Git |
| **GitHub** | Código malicioso no repositório, apagar releases | Nada vai ao ar sozinho: todo deploy é manual e com confirmação ([ADR 0016](../../adr/0016-manual-deploys-with-diagnose-and-confirm.md)); o repositório não tem segredo |
| **Computador do titular** | Chave que assina o firmware, certificado da estação, sessões abertas das três contas | Senha da chave guardada longe dela; troca pelo RB-10 e RB-07 |

## Passos

### 1. Anotar e congelar

1. Hora em UTC, o aviso recebido e o que você viu. Tire prints. **Não apague** nada estranho antes do print: é evidência.
2. **Desligar as agendas** no site, se ele ainda for confiável. Se a água for risco imediato, feche o registro.

### 2. Conta do Google (e-mail, Firebase, Google Cloud)

1. Siga a página oficial: [proteger uma conta invadida](https://support.google.com/accounts/answer/6294825). Troque a
   senha, encerre as sessões desconhecidas e confira telefone e e-mail de recuperação, **filtros e encaminhamento** do Gmail.
2. Em "Apps e serviços de terceiros", retire o que não reconhece, **inclusive o Google Cloud CLI**: trocar a senha não
   derruba um token já emitido ([orientação do Google](https://docs.cloud.google.com/security/compromised-credentials)).
3. No console do projeto, confira **IAM** (só os membros de sempre), **contas de serviço** (nenhuma nova) e as **chaves** delas.
4. Chave de conta de serviço suspeita: crie a nova, troque o valor no cofre de parâmetros da AWS, confirme que as funções
   funcionam, **desative** a antiga (dá para voltar) e só dias depois apague. Um acesso já emitido ainda vale por cerca de 1 h.
5. **Regras do Firestore:** Console → Firestore → Regras → histórico. A publicada tem de ser igual à do repositório; se
   não for, publique a do repositório.
6. **Hosting:** confira a lista de versões. Publicação que você não fez: volte para a anterior.
7. **Authentication:** nenhum provedor novo e nenhum e-mail do titular trocado.

### 3. AWS

1. Entre com a conta **raiz** (senha e MFA guardados à parte), troque a senha, confira o MFA e se não existe chave de acesso
   da raiz. Depois saia dela.
2. No usuário administrador: senha nova, MFA novo e **nenhuma** chave de acesso. O projeto não usa chave de longo prazo, então
   **qualquer** chave encontrada é suspeita: desative.
3. Procure o que não é seu (CloudShell, só leitura):

   ```bash
   aws iam list-users --query 'Users[].[UserName,CreateDate]' --output table
   aws iam list-roles --query 'Roles[].[RoleName,CreateDate]' --output table
   for u in $(aws iam list-users --query 'Users[].UserName' --output text); do
     aws iam list-access-keys --user-name "$u" --query 'AccessKeyMetadata[].[UserName,Status,CreateDate]' --output text
   done
   aws iot list-certificates --query 'certificates[].[status,creationDate]' --output table
   aws lambda list-functions --query 'Functions[].[FunctionName,LastModified]' --output table
   ```

4. **CloudTrail → Histórico de eventos** (90 dias): filtre por `ConsoleLogin`, `CreateAccessKey`, `CreateUser`,
   `AttachRolePolicy`, `UpdateFunctionCode20150331v2` e `PutRolePolicy` no período. Olhe também **outras regiões**: o invasor
   costuma criar máquinas onde você não olha. Billing → Bills mostra os serviços por região.
5. Papel assumido por invasor: IAM → papel → **Revogar sessões ativas**.
6. Função com código trocado: volte pela versão imutável ([RB-08](rb-08-desfazer-deploy-lambda.md)) e compare o `CodeSha256`.
7. Se a AWS mandou o aviso, responda no caso aberto dizendo o que foi feito
   ([passo a passo oficial](https://repost.aws/knowledge-center/potential-account-compromise)).

### 4. GitHub

1. Troque a senha, confira o segundo fator, gere **códigos de recuperação novos** e siga a
   [lista oficial](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/preventing-unauthorized-access):
   sessões, chaves SSH, *deploy keys*, tokens, OAuth e GitHub Apps, e-mails, *webhooks* e colaboradores.
2. Leia o **registro de segurança** (Settings → Security log): repositório tornado público, transferido ou apagado.
3. Confira a `main` dos dois repositórios contra a cópia do computador (`git fetch` e `git log`). Commit que você não
   reconhece: não rode nada dele; reverta por Pull Request.
4. Releases: o SHA-256 dos arquivos tem de bater com o relatório guardado da publicação.

### 5. Computador

1. Desligue da rede. Mude as senhas das três contas de outro aparelho (passos 2 a 4).
2. Considere copiado tudo o que estava nele: troque a chave que assina o firmware ([RB-10](rb-10-chave-do-ota.md)), o
   certificado da estação ([RB-07](rb-07-troca-de-certificado.md)) e a senha do Wi-Fi.
3. Reinstale o sistema. Restaure só documentos, nunca programas, e clone os repositórios de novo.

## Conferir

- Nenhum usuário, papel, chave, certificado, app ou colaborador desconhecido nas três contas.
- Regras do Firestore, versão do site e `CodeSha256` das funções iguais aos do repositório e dos relatórios de deploy.
- Um comando curto pelo site funciona e aparece no histórico com o seu usuário.
- Sem custo novo no dia seguinte.
- Se dado pessoal de alguém vazou: o registro do que é guardado está em [privacidade e LGPD](../../seguranca/privacidade-lgpd.md).
  Havendo risco relevante às pessoas, a ANPD pede comunicação em 3 dias úteis (Resolução CD/ANPD nº 15/2024).
- Escreva o registro do incidente no mesmo dia: hora, porta de entrada, o que foi trocado e o que ainda não se sabe.

## Para não precisar

- Segundo fator nas três contas, com os códigos de recuperação em papel ou em mídia fora do computador.
- Nenhuma chave de acesso de longo prazo na AWS, e nenhuma credencial no repositório (gitleaks em todo Pull Request).
- Uma vez por semestre: revisar apps autorizados, sessões e chaves das três contas.
