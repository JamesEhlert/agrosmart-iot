# Papéis e permissões

Quem pode fazer o quê, e **onde** isso é conferido. Regra geral do projeto: a tela só esconde botões
por conforto; quem decide é sempre o servidor (API Gateway + Lambdas) e as regras do Firestore.
Tudo que não está explicitamente permitido é negado.

## Papéis

| Papel | Como entra | Como o sistema reconhece |
|---|---|---|
| **Titular** | Login Google no site | Token do Firebase com e-mail **verificado** que bate com o do dono, e `owner_uid` da estação igual ao UID do token. |
| **Convidado** (Usuário Teste) | Código de passe `AGRO-XXXX-XXXX` gerado pelo titular | Token personalizado emitido pelo backend com `is_demo`, `demo_sid` (sessão) e `demo_device_id`, **e** uma sessão ativa no documento privado da estação (mesmo `session_id`, dentro da validade). Revogar o passe derruba a sessão na hora. |
| **Outro usuário logado** | Qualquer conta Google | Não é dono e não tem sessão: não vê nada da estação. |
| **Anônimo** | Sem login | Nada, exceto resgatar um passe. |
| **Estação** (ESP32) | Certificado X.509 próprio, MQTT com TLS mútuo | Política do AWS IoT que só permite os tópicos dela — [ADR 0001](../adr/0001-mqtt-mutual-tls-per-station.md). |
| **Backend** (Lambdas) | Papéis IAM na AWS e credencial de serviço no Firebase | Únicos que escrevem estado da válvula, comandos, histórico e a visão do convidado. |

## Matriz de permissões

✅ permitido · ❌ negado · ⚠️ permitido com limites (veja a coluna "Limites")

### Pela API (`POST /command`, `GET /telemetry`)

| Ação | Titular | Convidado | Outro / anônimo | Limites e regras | Prova |
|---|---|---|---|---|---|
| Ler telemetria da estação | ✅ | ✅ | ❌ | O backend confere a posse a cada pedido; para o convidado sem cache (revogação imediata) | Lacuna |
| Ligar / desligar válvula | ⚠️ | ⚠️ | ❌ | RN-002 a RN-008; convidado: RN-052 | [`test_rate_limit_v540.py`](../../cloud/aws/tests/test_rate_limit_v540.py) |
| Ajustar a estação (`config`) | ⚠️ | ❌ | ❌ | 6 por minuto por estação (RN-007) | [`test_rate_limit_v540.py`](../../cloud/aws/tests/test_rate_limit_v540.py) |
| Atualizar firmware (`ota`) | ⚠️ | ❌ | ❌ | RN-080 a RN-082 | Lacuna |
| Gerar / revogar passe | ✅ | ❌ | ❌ | RN-050 | Lacuna |
| Resgatar passe | — | — | ⚠️ | RN-051 (tentativas por IP e bloqueio) | Lacuna |

### Direto no Firestore (o site lê e escreve com as regras)

| Documento | Titular | Convidado | Outro / anônimo | Prova |
|---|---|---|---|---|
| `users/{uid}` (o próprio) | ler, criar, atualizar sem mudar o papel; nunca se promove a admin | só ler | ❌ | R35–R38 |
| `devices/{id}` | ler; atualizar **só** `settings`, dentro das faixas; não muda o dono nem o estado da válvula; não apaga | ❌ (vê a visão reduzida) | ❌ | R01–R10 (R03: e-mail não verificado não entra) |
| `devices/{id}/private/*` | ❌ | ❌ | ❌ | R11, R12 |
| `devices/{id}/demo_view/current` | ler | ler, com sessão ativa da mesma estação | ❌ | R13–R15 |
| `devices/{id}/schedules/*` | ler, criar, editar, apagar (RN-020) | ler; criar/editar/apagar **só as próprias**, até 5, ≤ 5 min (RN-053) | ❌ | R27–R34 |
| `devices/{id}/commands/*` | ler e listar | ler **só os próprios** LIGAR/DESLIGAR; não lista, não vê OTA nem ajustes | ❌ | R16–R22, R51 |
| `devices/{id}/history/*` | ler; excluir registros comuns (RN-061) | ler tudo; não exclui | ❌ | R23–R26, R40–R50 |
| qualquer outro caminho | ❌ | ❌ | ❌ | R39 |

Ninguém cria comando nem registro de histórico pelo cliente: isso é sempre do backend (R22, R26).

## Princípios por trás da matriz

- **Menor privilégio:** o convidado recebe só o que a demonstração precisa (ligar, desligar, agendas
  curtas, leitura). Configurações, OTA e passes ficam com o titular.
- **Conferência no servidor (contra IDOR/BOLA):** todo pedido com `device_id` confere se aquele
  usuário tem direito àquela estação. Trocar o `device_id` no navegador não dá acesso a outra estação.
- **Sessão do convidado revogável:** a validade não fica só no token. O backend e as regras conferem a
  sessão no documento privado da estação a cada acesso, então revogar vale na hora, mesmo com o token
  ainda dentro do prazo. (No API Gateway, a decisão do autorizador é reaproveitada por até 5 min,
  mas ela só diz que o token é autêntico; a sessão é conferida pela função em cada pedido. Por que isso
  é seguro: [ADR 0006](../adr/0006-api-authorizer-cache-300s.md).)
- **Mensagens neutras:** recusas de passe têm sempre o mesmo texto; erros internos não mostram detalhes.

Veja também: [modelo de segurança](../security.md) e [regras de negócio](regras-de-negocio.md).
