# Camada `agrosmart-py311-libs` (bibliotecas Python das Lambdas)

Uma **camada** (*Lambda layer*) é um pacote de bibliotecas que a AWS monta junto com o código da
função. As cinco Lambdas Python do AgroSmart usam a mesma camada, então o código de cada função fica
pequeno (só o código do projeto: um arquivo na maioria, dez na SendCommand) e as bibliotecas são atualizadas num lugar só.

| Item | Valor |
|---|---|
| Nome e versão na AWS | `agrosmart-py311-libs:1` |
| Runtime compatível | `python3.11` |
| Funções que usam | `AgroSmart_V5_SendCommand`, `AgroSmart_V5_GetTelemetry`, `AgroSmart_V5_AckToFirestore`, `AgroSmart_V5_PresenceToFirestore`, `AgroSmart_Scheduler_Logic` |
| Não usa | `AgroSmart_Firebase_Authorizer` (Node.js; a biblioteca `jose` vai dentro do próprio pacote) |
| Lista exata de pacotes | [`requirements.txt`](requirements.txt) (36 pacotes, versões fixas) |
| Última auditoria | 2026-12-09: `pip-audit` sem vulnerabilidades conhecidas |

## O que cada Lambda importa diretamente

| Biblioteca | Para quê | Quem usa |
|---|---|---|
| `firebase-admin` / `google-cloud-firestore` | Ler e gravar no Firestore; conferir tokens do Firebase | SendCommand, GetTelemetry, AckToFirestore, PresenceToFirestore, Scheduler |
| `cryptography` | Conferir a assinatura ECDSA P-256 das imagens de firmware (OTA) | SendCommand |
| `pyjwt` | Conferir os tokens do App Check | SendCommand |
| `pytz` | Fuso horário de cada estação nas agendas | Scheduler |

O `boto3` (AWS) **não** está na camada: ele já vem no runtime da AWS. As outras 31 linhas do
`requirements.txt` são dependências das bibliotecas acima.

## Como este arquivo se mantém fiel à AWS

1. O `tools/auditoria/diagnostico_lambdas_v1.sh` (CloudShell, só leitura) lista os pacotes de dentro
   da camada publicada e roda o `pip-audit` neles.
2. O resultado é copiado para o `requirements.txt` desta pasta. Se a lista da AWS e a do arquivo
   divergirem, quem vale é a da AWS até a próxima publicação da camada.
3. No GitHub, o grafo de dependências lê o arquivo e o **Dependabot avisa** se surgir uma falha de
   segurança numa dessas versões. As atualizações automáticas de versão ficam desligadas para esta
   pasta: um PR que só muda o arquivo deixaria o repositório dizendo uma coisa e a AWS rodando outra.

## Como atualizar a camada (quando houver um aviso)

Nunca editar a camada pelo console. O caminho é o mesmo das Lambdas, com os três níveis de
restauração do `AGENTS.md`:

1. **DIAGNOSTICO:** o script monta a nova camada numa pasta temporária do CloudShell (Amazon Linux,
   mesma arquitetura `x86_64` e Python 3.11 da AWS), mostra a diferença de versões e roda o
   `pip-audit` na lista nova. Nada muda na AWS.
2. **CONFIRMO:** publica uma **nova versão** da camada (`agrosmart-py311-libs:2`). As versões de camada
   são imutáveis: a `:1` continua existindo e é o ponto de volta.
3. Troca a camada de **uma** função de cada vez, começando pela de menor risco, com teste de fumaça
   (aquecimento + uma leitura real) depois de cada troca.
4. Gera o `~/desfazer_camada_<UTC>.sh`, que aponta as funções de volta para a `:1`.
5. Atualiza este `requirements.txt` no mesmo PR, com a data e o resultado do `pip-audit`.
