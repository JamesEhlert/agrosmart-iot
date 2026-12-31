# Como este projeto é desenvolvido

Este é um projeto pessoal de portfólio. Este guia explica **como o trabalho é feito**: de onde vem o
código, como uma mudança entra, quais testes ela precisa passar e o que é considerado "pronto". Ele
serve para quem quer estudar o projeto, rodar os testes ou entender o processo numa entrevista.

## Sumário
- [Este repositório é gerado](#este-repositório-é-gerado)
- [Rodar o projeto e os testes](#rodar-o-projeto-e-os-testes)
- [Fluxo de uma mudança](#fluxo-de-uma-mudança)
- [Definição de pronto](#definição-de-pronto)
- [Padrões](#padrões)
- [Mudanças que vão para produção](#mudanças-que-vão-para-produção)
- [Regras de segurança (valem também para assistentes de IA)](#regras-de-segurança-valem-também-para-assistentes-de-ia)
- [Encontrou um problema?](#encontrou-um-problema)

## Este repositório é gerado

O desenvolvimento acontece num **repositório privado**. Este repositório público é gerado a partir
dele por um exportador que só copia o que está numa lista de permissão, troca valores pessoais por
exemplos e barra segredos antes da publicação ([ADR 0005](docs/adr/0005-public-repo-generated-by-exporter.md)).

Consequências práticas:
- **Pull requests aqui não são aceitos**: qualquer edição seria apagada na próxima publicação.
- O histórico daqui tem **retratos das releases** (`repo-v…`, `fw-v…`), não cada commit de trabalho.
- Sugestões são bem-vindas pelo [LinkedIn](https://www.linkedin.com/in/james-ehlert-reinard/);
  problemas de segurança seguem o [SECURITY.md](SECURITY.md).

## Rodar o projeto e os testes

Tudo roda sem conta na nuvem, sem placa e sem segredos. Os comandos de cada parte (site, firmware,
Lambdas, regras do Firestore e documentação) estão em
[Run it on your machine](README.md#run-it-on-your-machine), e são os mesmos que o CI executa.

| Parte | Ferramentas |
|---|---|
| Site | Node.js 22 |
| Firmware (lógica no PC) | g++ com C++17, Python 3, git |
| Firmware (imagem do ESP32) | PlatformIO Core |
| Lambdas | Python 3.11+, Node.js 20+ |
| Regras do Firestore | Node.js 22 e Java 21 (emulador) |
| Documentação | Node.js 22 (validadores com versão fixa em `docs/contratos/package.json`) |

Problemas comuns ao rodar: [solução de problemas, seção 7](docs/solucao-de-problemas.md#7-rodando-os-testes-e-o-ci).

## Fluxo de uma mudança

```mermaid
flowchart LR
  A["Branch<br/>claude/assunto<br/>ou fix/assunto"] --> B["Pull request<br/>no privado"]
  B --> C{"Checks do PR<br/>segredos · prévia do público ·<br/>Lambdas · regras · site ponta a ponta"}
  C -- verde --> D["Revisão e<br/>aceite do titular"]
  C -- vermelho --> A
  D --> E["Ponto de restauração<br/>tag + ZIP"]
  E --> F["Release<br/>tag do componente"]
  F --> G["Exportador<br/>gera o público"]
  G --> H["CI público<br/>13 workflows"]
```

1. **Branch e PR.** Toda mudança nasce numa branch e entra por *pull request*. Assistentes de IA com
   acesso de escrita só trabalham em branches `claude/<assunto>`, nunca na `main`, nunca criam tags
   e nunca reescrevem o histórico.
2. **Checks do PR** (no privado): varredura de segredos nos commits do PR, **prévia do repositório
   público** (o exportador roda de verdade, seguido de varredura de segredos, contratos, links, diagramas e
   testes do site no formato do público), testes das Lambdas, sintaxe dos scripts de publicação, regras do
   Firestore no emulador e o teste de ponta a ponta do site. Mudança no firmware roda também os testes de
   host, a assinatura do OTA com Mbed TLS de verdade e o build do PlatformIO.
3. **Revisão:** só o titular aceita o PR.
4. **Ponto de restauração antes de publicar:** tag `ponto-restauracao-AAAAMMDD-<pacote>` no estado
   anterior e um ZIP com os arquivos como estavam (detalhes em [versionamento](docs/versionamento.md#como-uma-versão-é-lançada)).
5. **Publicação:** o exportador regenera este repositório com a mesma tag; o CI público roda tudo de
   novo.

## Definição de pronto

Uma mudança só está pronta quando:

- [ ] os testes da parte alterada passam (e um teste novo prova o comportamento novo ou o defeito corrigido);
- [ ] limites, rotas, campos ou tópicos MQTT alterados estão atualizados em [`docs/contratos/`](docs/contratos/)
      e na [especificação](docs/especificacao/) — o workflow **Docs** confere;
- [ ] a regra de negócio afetada aponta para o teste que a prova (ou está marcada como "lacuna");
- [ ] a versão subiu no código e o `CHANGELOG.md` tem a entrada ([política de versões](docs/versionamento.md));
- [ ] nenhum segredo, e-mail, IP, coordenada, ID de conta ou endpoint entrou no diff;
- [ ] documentos afetados foram revistos (incluindo [solução de problemas](docs/solucao-de-problemas.md)
      e [hardware](docs/hardware/README.md), se for o caso);
- [ ] para código de produção: existe caminho de volta testado (seção abaixo).

## Padrões

| Assunto | Padrão |
|---|---|
| Mensagens de commit | [Conventional Commits](https://www.conventionalcommits.org/pt-br/v1.0.0/): `feat(fw): …`, `fix(web): …`, `docs: …`, `chore(deps): …` |
| Versões e tags | SemVer por componente: `fw-v`, `web-v`, `cmd-v`, `tel-v`, `rollup-v`, `ack-v`, `sched-v`, `auth-v`, `rules-v`, `repo-v` ([detalhes](docs/versionamento.md)) |
| Changelog | [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/); o do público é em inglês |
| Idioma | Documentação em português do Brasil; README bilíngue; nomes técnicos (tópicos MQTT, tabelas, funções) não são renomeados |
| Horários | Sempre em UTC, com segundos, em logs, relatórios e diagnósticos |
| Rastreabilidade | Logs e testes usam `command_id`, `event_id`, `boot_id` e `run_id` para seguir um caso de ponta a ponta |
| Dependências | Versões fixas; Actions do GitHub fixadas por SHA; Dependabot com espera de 7 dias antes de propor versões novas |
| Decisões | Decisões de arquitetura viram um [ADR](docs/adr/) curto: contexto, decisão, consequências |

## Mudanças que vão para produção

Firmware, site, Lambdas e regras do Firestore afetam o sistema real (inclusive uma válvula física).
Por isso o PR carrega o código para revisão, mas **aceitar o PR não faz deploy**. O deploy é feito por
um script com dois passos:

1. **DIAGNOSTICO** (só leitura): confere o que está no ar, compara com o repositório e mostra o que vai
   mudar.
2. **CONFIRMO**: guarda uma cópia do que está no ar, cria um ponto de volta na própria nuvem (na AWS,
   uma versão imutável da Lambda), aplica a mudança, roda um teste de fumaça e gera um script de
   desfazer.

No firmware, a partição anterior fica na própria placa e a estação volta sozinha se a versão nova não
se provar saudável. Nas regras do Firestore, o conjunto anterior é guardado antes de publicar.

## Regras de segurança (valem também para assistentes de IA)

Boa parte do código foi gerada com assistentes de IA e revisada pelo autor (ver o README). Estas regras
valem para pessoas e para agentes:

1. Nunca ler, pedir, gerar ou commitar segredos: arquivos de segredos do firmware, `.env`,
   certificados, chaves e contas de serviço.
2. Nada destrutivo ou em produção sem explicar o impacto, dizer como desfazer e ter a confirmação do
   titular.
3. Nunca imprimir UID completo, e-mail, telefone, IP ou coordenadas em scripts, logs ou respostas.
4. Nunca contornar o exportador nem silenciar o detector de segredos; um falso positivo entra numa
   lista de exceções com o caminho e o texto exatos, revisada pelo titular.
5. Manter tudo no nível gratuito das nuvens, avisando antes de qualquer custo.

As instruções resumidas para agentes estão no [AGENTS.md](AGENTS.md).

## Encontrou um problema?

- **Segurança:** não abra issue pública; siga o [SECURITY.md](SECURITY.md).
- **Outros:** descreva o sintoma, o horário em UTC e, se houver, o `command_id`. O guia de
  [solução de problemas](docs/solucao-de-problemas.md#como-coletar-evidências) mostra o que coletar.
