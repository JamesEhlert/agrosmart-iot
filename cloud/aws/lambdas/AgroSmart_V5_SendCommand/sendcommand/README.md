# `sendcommand/` — módulos da Lambda SendCommand

A função `AgroSmart_V5_SendCommand` era um arquivo único de ~4.100 linhas. O CODE-01 divide esse arquivo
em módulos **dentro da mesma Lambda** (mesmo nome, mesmo handler `lambda_function.lambda_handler`, mesma
rota, papel IAM e variáveis). Não vira várias Lambdas: isso exigiria rotas, permissões e aquecimento
novos, com mais risco em produção e pouco ganho.

| Módulo | Conteúdo | Desde |
|---|---|---|
| `ambiente.py` | Leitura defensiva de variáveis de ambiente | v5.41.0 (onda a) |
| `regras.py` | Regras puras de identidade e autoria (rota de resgate, *hash* da sessão do convidado, autoria de `command_id`, trava de resgate) | v5.41.0 (onda a) |
| `requisicao.py` | Leitura do evento HTTP (método, cabeçalhos, IP de origem), *hashes* para limites, conversões | v5.41.0 (onda a) |

**Regras do pacote**
1. Um módulo daqui nunca lê variável global do arquivo principal e nunca fala com a rede.
2. O arquivo principal reexporta cada nome movido: quem chama (e os testes) não muda.
3. Uma função que os testes trocam (`mod.nome = ...`) só sai do arquivo principal quando o teste passar a
   trocar o nome no módulo novo (onda b), sem mudar o que o teste verifica.
4. Cada onda prova que nada mudou: a AST de cada função movida é idêntica à anterior, e as suítes de
   unidade e de caracterização passam.

**Na AWS** o pacote é um ZIP com `lambda_function.py` (este arquivo principal, renomeado) e a pasta
`sendcommand/`. O deploy é feito pelo script do CloudShell com DIAGNOSTICO, CONFIRMO e desfazer.
