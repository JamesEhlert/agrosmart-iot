# Testes no PC do cartão SD (sem a placa)

Desde a v5.28.0 o `src/hal/sd_telemetry_wal.cpp` **real** é compilado no PC contra um FAT em
memória (`mocks/SD.h`) com falhas injetadas: mutex ocupado, abrir/seek falhando, remoção
recusada, cauda cortada por queda de energia, fila cheia, CSV que não abre e renomear recusado.
Na v5.28.1 entram também: montagem que falha nas primeiras tentativas (`failBeginCount`) e
gravação que "dá certo" mas não chega ao cartão (`dropWrites`), além de linhas que somem do
segmento depois de gravadas (o caso real da seq 240738).
Assim dá para provar o comportamento da fila offline sem tirar a placa da bancada.

| Arquivo | O que é |
|---|---|
| `test_sd_v528.cpp` | 36 testes (237 verificações): regras de `core/sd_layout`, fila, histórico CSV, migração, conferência/regravação da fila e montagem do boot (v5.28.1), confirmação adiada da telemetria (`tel_*`, v5.28.2) e, desde a v5.29.0, 3ª tentativa de gravação antes de remontar e limite de reinícios controlados (`core/reboot_guard.h`) |
| `mock_impl.cpp` | dependências falsas (MQTT, NVS, relógio, logs) |
| `mocks/` | cabeçalhos falsos do Arduino/ESP32 (só para o PC; nunca entram no firmware) |
| `rodar_testes.sh` | compila e roda (precisa de `g++` com C++17): `bash firmware/test_host/sd_wal/rodar_testes.sh` |

O PlatformIO só compila `src/`; nada desta pasta vai para a placa. Os testes vizinhos
(`../durable_ack_host_test.cpp` e `../local_input_host_test.cpp`) continuam como estavam.
