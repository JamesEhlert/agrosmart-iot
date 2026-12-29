# RB-14 — Aviso de orçamento ou custo fora do normal

**Quando usar:**
- chegou um e-mail do AWS Budgets dizendo que o gasto **real** passou de 80 % ou o **previsto** passou de 100 % do
  orçamento mensal;
- a fatura da AWS ou do Google Cloud veio maior que o normal.

**Falha relacionada:** D-01 (inundação de pedidos) e D-05 (abuso vira fatura) no [modelo de ameaças](../../seguranca/modelo-de-ameacas.md);
[RB-06](rb-06-limite-429.md) para os limites de pedidos.

**Tempo:** 15–30 min. **Impacto:** nenhum nos passos de leitura. As contenções têm impacto e estão marcadas.

## O que é normal

- O projeto roda no nível gratuito. O gasto típico da AWS é de **centavos de dólar por mês** (IoT Core, pedidos ao
  S3, DynamoDB e API Gateway, mais imposto), contra um orçamento de US$ 1. A conta por serviço está em [quanto custa rodar](../custos.md).
- O aviso de **10 % do orçamento** chega quase todo mês e é esperado: ele existe para provar que o e-mail funciona.
  Os avisos que pedem ação são **real > 80 %** e **previsto > 100 %**.

## Passos

1. **Ver o tamanho do problema** (só leitura): Billing → Bills, e Cost Explorer agrupado por **serviço** e por
   **dia**. Anote o serviço e o dia em que o gasto subiu. O script de auditoria de custos do repositório privado faz
   o mesmo pelo CloudShell e confere as 17 regiões.
2. **Achar a causa pelo serviço:**

   | Serviço que subiu | Causa provável | Onde olhar |
   |---|---|---|
   | DynamoDB (leituras) | Alguém pedindo o histórico de leituras em laço (sessão de convidado ou script) | Logs da função de leituras: pedidos por sessão; [RB-06](rb-06-limite-429.md) |
   | API Gateway / Lambda | Pedidos em massa à API | Métricas da API por rota; logs do autorizador (recusas 401/403) |
   | IoT Core (mensagens) | Estação em laço de reconexão ou mandando leituras demais | Painel da estação; intervalo de leituras; serial na bancada |
   | CloudWatch Logs | Função com log em excesso (nível de log de depuração esquecido) | Tamanho dos grupos de log por dia |
   | S3 (pedidos) | Trilha do CloudTrail ou downloads repetidos de firmware | Bucket com mais pedidos; ofertas de OTA repetidas |
   | Uma região que o projeto não usa | Recurso criado por engano ou conta invadida | Cost Explorer por região; trate como [conta comprometida](#se-parece-invasão) |

3. **Conter, se o gasto continua subindo** (cada item tem impacto; anote a hora em UTC):
   - abuso por convidado: revogar o passe de convidado ativo pelo site (Configurações → Convidado); quem estiver usando o passe perde o acesso;
   - laço da estação: desligar a estação da tomada ou a regra do IoT que grava as leituras (a estação para de
     aparecer no site, e a válvula fica fechada);
   - log em excesso: voltar o nível de log da função ao padrão, pelo script de deploy com DIAGNOSTICO e CONFIRMO.
4. **Corrigir a causa** pelo caminho normal: Pull Request com teste, deploy com DIAGNOSTICO, CONFIRMO e desfazer.
5. **Registrar** o que aconteceu: serviço, valor, causa, hora da contenção e o que mudou. Se a causa for nova, ela
   vira item do backlog e, se valer, linha nos [modos de falha](../modos-de-falha.md).

## Se parece invasão

Recursos em região que o projeto não usa, máquinas virtuais, usuários IAM ou chaves de acesso que você não criou:
pare aqui. Troque a senha e confira o MFA da conta administradora, desative as chaves de acesso desconhecidas, e veja
no CloudTrail quem criou o quê. Abra um chamado no suporte da AWS (a conta raiz continua sem uso no dia a dia).

## Conferir

- O gasto diário voltou ao normal no Cost Explorer nos dias seguintes.
- O orçamento do mês seguinte não dispara o aviso de previsão.

## Google Cloud e Firebase

O mesmo vale para o projeto do Firebase: Faturamento → Relatórios, agrupado por serviço. Leituras do Firestore em
excesso costumam vir de uma tela que recarrega em laço ou de um ouvinte em tempo real que não é fechado.
