# Supervisor externo ESP32-C3 (vigia mútua) — sup 1.0.0

Um segundo microcontrolador, pequeno e sem rádio, que vigia a estação de irrigação (ESP32) e a reinicia
se ela travar de um jeito que os vigias internos dela não enxergam (processador parado, boot preso,
watchdog interno desligado por um erro). Placa: **ESP32-C3 SuperMini (HW-466AB)**.

IDs do backlog: SUP-FW-01 (este firmware), WDX-SLEEP-01 (aviso de sono), SUP-BAT-01 (bateria),
FW-WDX-01 (o lado da estação, desde a fw 5.35.0). Testes: TA-08 (no PC), TA-44 (a estação contra este
mesmo núcleo, no PC) e a bateria de testes de bancada do supervisor, com o build de bancada da estação que trava
de propósito (FW-WDX-BENCH-01).

> **Atenção:** desde a fw 5.35.0 o firmware da estação compila `include/protocolo/wdx_protocol.h` deste projeto
> (sem cópia). Mudar esse arquivo muda o firmware da estação: os scripts de release tratam a pasta como firmware.

## O que ele pode e o que ele não pode fazer

| Pode | Não pode |
|---|---|
| Ver o sinal de vida da estação (D4 → GPIO3) | Abrir a válvula: não existe fio do C3 até o relé |
| Mandar o próprio sinal de vida (GPIO1 → D13) | Segurar a estação desligada: o reset é um pulso de 200 ms |
| Reiniciar a estação pelo EN (GPIO10, dreno aberto) | Usar Wi-Fi ou Bluetooth: nunca são iniciados (o CI confere) |
| Medir a célula da bateria de reserva (GPIO0) | Ser atacado pela rede: não tem rede, senha nem certificado |

Reiniciar a estação **fecha** a válvula (pull-up no relé + boot que grava "fechado" antes de tudo).
O pior caso de um defeito no C3 é a estação reiniciando, no máximo 3 vezes por hora, com a válvula fechada.

## Ligações

| C3 | Estação | No caminho | Para quê |
|---|---|---|---|
| GPIO3 (entrada) | D4 (saída) | 3,3 kΩ em série + 47 kΩ ao GND | "estou viva" |
| GPIO1 (saída) | D13 (entrada) | 3,3 kΩ em série + 47 kΩ ao GND do lado da estação | "estou vivo" |
| GPIO10 (dreno aberto) | EN | 470 Ω + ponte J1 | reset |
| GPIO0 (ADC) | BAT+ | 100 kΩ / 100 kΩ + 100 nF | tensão da célula |
| 5V / G | trilho de 5 V do sistema / GND | ponte J2 | energia (vale também na bateria) |

O 3,3 V do C3 **não** é ligado ao 3,3 V da estação.

## Protocolo (versão 1)

A única fonte das regras é [`include/protocolo/wdx_protocol.h`](include/protocolo/wdx_protocol.h),
usado pelos dois lados.

| Fio | Padrão | Significado | O que o outro lado faz |
|---|---|---|---|
| D4 | troca de nível a cada 10 s | estação viva (só se todas as tarefas críticas deram presença nos últimos 150 s) | C3 vigia |
| D4 | rajada 0,1,0,1,0,1,0 (100 ms cada), termina em 0 | "vou dormir de propósito" (bateria no fim) | C3 espera o fio parar 0,5 s, desarma e dorme |
| D4 | parado por 5 min, sem rajada | estação travada | C3 reinicia (regras abaixo) |
| D13 | 3 a 9 trocas por minuto (10 s) | supervisor ok | estação informa `sys.wdx = ok` |
| D13 | 20 ou mais por minuto (2 s, por 15 min) | "eu reiniciei você" | estação informa `reset` e soma `sys.wdx_n` |
| D13 | 0 por 2 minutos seguidos | supervisor ausente | `absent` (só informa; a estação nunca reinicia o C3) |

## Máquina de estados

```mermaid
stateDiagram-v2
  [*] --> Desarmado
  Desarmado --> Armado: 3 trocas espacadas no D4
  Armado --> Armado: 5 min sem troca, reset (carencia de 3 min)
  Armado --> Espera: 3 resets seguidos sem a estacao voltar
  Espera --> Armado: estacao voltou ou passou 1 h (1 tentativa)
  Armado --> FimDaBateria: celula abaixo de 3,45 V e estacao calada, 1 reset
  FimDaBateria --> Dormindo: aviso de sono ou 3 min
  FimDaBateria --> Armado: estacao voltou
  Armado --> Dormindo: aviso de sono
  Desarmado --> Dormindo: aviso de sono
  Dormindo --> Desarmado: D4 subiu (estacao acordou)
  Desarmado --> Dormindo: acordou pelo D4 e nao armou em 5 min
  Dormindo --> Armado: acordou por tempo com a celula carregando
  Dormindo --> Dormindo: acordou por tempo, mede e volta a dormir
```

Regras que os testes provam:

- **Nunca reinicia uma estação que não viu viva** desde que ligou: com o firmware antigo (sem sinal no D4)
  o C3 fica desarmado para sempre. Trocas rápidas (ruído, rajada) não armam: só contam trocas com 5 s ou
  mais entre elas.
- **No mínimo 8 min entre resets** (3 min de carência + 5 min sem sinal), **no máximo 3 em qualquer
  janela de 60 min**. Depois de 3 resets seguidos sem a estação voltar, uma tentativa por hora.
- A troca que o próprio reset provoca no D4 (o fio cai para 0) **não** conta como sinal de vida.
- **Fim da bateria:** com a célula abaixo de 3,45 V (3 leituras seguidas, a cada 30 s) e a estação calada,
  o C3 dá **um** reset (ela acorda, vê a bateria e dorme do jeito certo, fechando o cartão) e depois
  dorme. Não reseta de novo na mesma descarga.
- **Dormindo:** acorda quando o D4 sobe ou a cada 30 min para medir a célula (abaixo de 3,30 V, só pelo
  D4). Se acordar por tempo com a célula carregando (a tomada voltou) e já tinha visto a estação viva,
  vigia de novo: cobre a estação que travou no boot da volta da energia.
- Se o D4 estiver parado em 1 na hora de dormir, acorda só por tempo (senão ficaria num laço).

Limite conhecido e aceito: se a energia cair e a estação travar no **primeiro** boot depois da volta, o
C3 (que também acabou de ligar) nunca a viu viva e não age. O alarme de estação offline da nuvem cobre.

## Estrutura

| Caminho | O quê |
|---|---|
| `include/protocolo/wdx_protocol.h` | Protocolo dos dois lados (C++17 puro) |
| `include/core/supervisor_core.h` | Máquina de estados do C3 (C++17 puro) |
| `include/core/battery_judge.h` | Leitura da célula: válida, baixa, fim, carregando |
| `include/sup_config.h` | Pinos e tempos |
| `src/main.cpp` | Só pinos, sono e relógio |
| `test_host/` | Testes no PC: as duas pontas simuladas, `main.cpp` contra stubs, guardas de segurança |

## Testar e compilar

```bash
bash test_host/rodar_todos.sh          # no PC, sem placa e sem PlatformIO
pio run -e supermini                   # jardim: sono leve, sem log
pio run -e supermini-bancada           # bancada: log [SUP] pela USB do C3
```

**Gravar:** só pela USB do próprio C3, com a ponte **J2 aberta** (o C3 nunca recebe 5 V da estação e da
USB ao mesmo tempo) e a ponte **J1 aberta** na primeira gravação. Na bancada, o log mostra
`[SUP] ... boot=poweron ... mode=0` (desarmado) e, com a estação mandando sinal, `armed`.

## Versões

| Versão | Data | O quê |
|---|---|---|
| sup 1.0.0 | 14/12/2026 | Primeira versão: vigia, reset com carência e teto, anúncio de reset, aviso de sono, bateria |
