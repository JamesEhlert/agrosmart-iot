// v5.32.2: relogio de 64 bits do sistema (microssegundos), ligado ao millis falso dos testes.
#pragma once
#include <cstdint>
int64_t esp_timer_get_time();
