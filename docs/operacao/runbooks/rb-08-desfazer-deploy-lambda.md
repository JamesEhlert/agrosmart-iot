# RB-08 — Desfazer o deploy de uma Lambda

**Quando usar:** uma versão nova de uma função entrou no ar e algo quebrou. Exemplos: o alarme de erros
disparou logo depois, uma rota começou a responder 500, ou o comportamento mudou sem querer.
**Falha relacionada:** FM-27 nos [modos de falha](../modos-de-falha.md).

**Regra prática:** se o problema começou depois de um deploy, **volte primeiro e investigue depois**.
Voltar leva um minuto e é conferido por hash; investigar com produção quebrada não tem pressa nenhuma a
seu favor.

## O que todo deploy deixa pronto

O script de deploy (repositório privado, método DIAGNOSTICO/CONFIRMO) cria **três** caminhos de volta
**antes** de trocar o código:

| Camada | Onde | Para quê |
|---|---|---|
| Pacote anterior | `~/backup_lambda/<função>_antes_deploy_<pacote>_<UTC>.zip`, no CloudShell | O código exato que estava no ar, conferido pelo `CodeSha256` |
| Versão imutável | `<função>:<N>` na própria AWS, com a descrição "antes de <tag>" | Funciona mesmo se o CloudShell for apagado |
| Script de desfazer | `~/desfazer_deploy_<pacote>_<UTC>.sh`, no CloudShell | Envia o pacote anterior e confere o hash |

Se o próprio deploy detecta a falha (a chamada de aquecimento ou o teste de CORS falham), ele roda o
desfazer sozinho, e o relatório diz isso.

## Passos

1. **Confirmar que é o deploy.** O horário do primeiro erro (RB-00, passo 2) é **depois** do horário do
   deploy, que está no relatório dele.
2. **Achar o desfazer certo** (o mais novo daquela função):

   ```bash
   ls -1t ~/desfazer_deploy_*.sh | head
   head -5 ~/desfazer_deploy_<pacote>_<UTC>.sh   # confira o nome da função e a versão de antes
   ```

3. **Rodar:**

   ```bash
   bash ~/desfazer_deploy_<pacote>_<UTC>.sh
   ```

   A saída esperada é `OK: <função> voltou para a <versão> (CodeSha256 confere)`. Qualquer outra saída:
   **pare** e vá para o passo 5.
4. **Conferir:**
   - o alarme volta a OK no período seguinte;
   - a rota afetada responde normalmente;
   - o campo de versão da resposta (`fw_backend`, nas funções que têm) mostra a versão anterior.
5. **Sem o CloudShell** (pasta apagada, outro computador): use a versão imutável.
   1. Descubra o número da versão "antes de":

      ```bash
      aws lambda list-versions-by-function --function-name <função> \
        --query 'Versions[].{v:Version,desc:Description,sha:CodeSha256}' --output table
      ```

   2. Baixe o código dessa versão e envie de volta:

      ```bash
      URL=$(aws lambda get-function --function-name <função>:<N> --query Code.Location --output text)
      curl -sS -o anterior.zip "$URL"
      aws lambda update-function-code --function-name <função> --zip-file fileb://anterior.zip
      ```

   3. Confira se o `CodeSha256` da função ficou igual ao da versão `<N>`.

## O que o desfazer NÃO volta

- **Configuração da função:** variáveis de ambiente, memória, tempo-limite, papel IAM. O desfazer troca
  só o código. Se o deploy também mudou configuração, o relatório dele lista o que mudou; volte cada item
  com o mesmo cuidado.
- **Dados** que a versão com defeito já gravou (comandos, histórico). Avalie caso a caso.

## Depois

- Registre a versão retirada e o motivo no CHANGELOG. Uma tag que aparece no histórico mas não está em
  produção marca uma versão **revertida** ([política de versões](../../versionamento.md)).
- A correção sai numa versão **nova**, com número maior. Nunca reaproveite o número da versão retirada.
