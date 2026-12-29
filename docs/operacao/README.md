# Operação: modos de falha e runbooks

Esta pasta responde a duas perguntas de quem opera o sistema:

1. **O que acontece quando algo quebra?** Para cada falha: o efeito, o que o sistema faz sozinho, em que
   estado ele para e como a falha é descoberta. Isso está em [modos de falha](modos-de-falha.md), uma
   análise FMEA.
2. **O que eu faço agora?** Procedimentos passo a passo, os *runbooks*, para as situações que pedem uma
   pessoa.

| Documento | Use quando |
|---|---|
| [Modos de falha (FMEA)](modos-de-falha.md) | Quer entender como o sistema se protege e onde estão os riscos que sobraram |
| [Metas de serviço](metas-de-servico.md) | Quer saber se o mês foi bom: comandos no prazo, leituras sem buraco, API no ar e segurança da válvula |
| [Quanto custa rodar](custos.md) | Quer saber a conta por mês com 1, 10 e 100 estações, e o que quebra antes dela |
| [RB-00 Recebi um alarme por e-mail](runbooks/rb-00-alarme-recebido.md) | **Comece por aqui** quando chegar um aviso da AWS |
| [RB-01 Estação offline](runbooks/rb-01-estacao-offline.md) | O painel mostra a estação offline ou os comandos ficam "sem confirmação" |
| [RB-02 Atualização de firmware que falhou ou voltou](runbooks/rb-02-ota-rollback.md) | Uma OTA terminou em `ota_rollback` ou não conclui |
| [RB-03 Sensor com falha ou leitura estranha](runbooks/rb-03-sensor-com-falha.md) | Um sensor some, trava ou mostra valores impossíveis |
| [RB-04 Cartão SD](runbooks/rb-04-cartao-sd.md) | O cartão falha, enche ou o gráfico tem buracos que não se preenchem |
| [RB-05 Previsão do tempo fora do ar](runbooks/rb-05-previsao-do-tempo-fora.md) | A Open-Meteo não responde |
| [RB-06 Pedidos recusados com 429](runbooks/rb-06-limite-429.md) | Alguém está sendo barrado pelos limites |
| [RB-07 Trocar o certificado da estação](runbooks/rb-07-troca-de-certificado.md) | O certificado pode ter vazado, ou para treinar a troca |
| [RB-08 Desfazer o deploy de uma Lambda](runbooks/rb-08-desfazer-deploy-lambda.md) | Uma versão nova de uma função saiu com defeito |
| [RB-09 Reprocessar mensagens que uma regra do IoT perdeu](runbooks/rb-09-reprocessar-regra-iot.md) | O alarme das regras do IoT disparou |
| [RB-10 Chave que assina o firmware](runbooks/rb-10-chave-do-ota.md) | A chave do OTA foi perdida, pode ter vazado, ou para treinar a troca |
| [RB-11 Conta invadida](runbooks/rb-11-conta-comprometida.md) | Login, chave, recurso ou custo que não foi você na AWS, no Google ou no GitHub; computador roubado |
| [RB-12 Restaurar do zero](runbooks/rb-12-restaurar-do-zero.md) | Dado apagado ou corrompido, conta perdida, ou o ensaio de recuperação do semestre |
| [RB-13 Trocar a placa da estação no campo](runbooks/rb-13-trocar-a-placa-no-campo.md) | A placa queimou ou vai para a bancada e uma reserva fica no lugar |
| [RB-14 Aviso de orçamento ou custo fora do normal](runbooks/rb-14-estouro-do-orcamento.md) | Chegou o aviso de 80 % / previsão de 100 % do orçamento, ou a fatura veio alta |
| [RB-15 Estação roubada, perdida ou violada](runbooks/rb-15-estacao-violada.md) | A estação sumiu ou a caixa foi aberta sem você |
| [RB-16 Resumos da telemetria](runbooks/rb-16-resumos-da-telemetria.md) | O gráfico longo tem buraco, ficou lento, ou a função de resumos deu erro |

O guia de [solução de problemas](../solucao-de-problemas.md) é o complemento para quem **usa** o
sistema: ele parte do sintoma que a pessoa vê. Os runbooks partem do que o **operador** precisa fazer.

## Princípios que valem para todos os runbooks

- **Na dúvida, a estação não irriga.** O estado seguro é a válvula fechada (RN-040). Nenhum
  procedimento daqui manda abrir a válvula para "testar" sem alguém olhando a instalação.
- **Primeiro olhar, depois mexer.** Todo runbook começa com passos só de leitura. Uma mudança em produção
  segue o mesmo método do projeto:
  1. rodar o script em modo `DIAGNOSTICO`;
  2. guardar o estado atual e um script de desfazer;
  3. só então rodar em modo `CONFIRMO`, com a confirmação do titular.

  Os scripts que fazem isso ficam no repositório privado; aqui está o que eles fazem e por quê.
- **Hora em UTC**, com segundos, em todo registro. Para seguir um caso de ponta a ponta, anote os
  identificadores `command_id`, `boot_id` e `telemetry_seq`.
- **Nunca** cole em um chamado, log ou conversa: tokens, passes de convidado, certificados, chaves,
  e-mails, IPs ou coordenadas.
- Os comandos usam o AWS CloudShell na região do projeto (`us-east-2`), com um usuário administrador que
  tem MFA. Nunca use a conta raiz.

## Como manter

- Mudou uma reação automática no código (um prazo, um limite, um estado seguro)? Atualize a linha do
  FMEA no mesmo Pull Request, como já é feito com as [regras de negócio](../especificacao/regras-de-negocio.md).
- Usou um runbook de verdade? No fim dele, registre o que faltou ou estava errado e corrija o texto.
  Runbook que nunca é revisado envelhece em silêncio.
