// Mock mínimo do Arduino para o teste da caixa-preta no PC (test_host/blackbox). Não vai para a placa.
#pragma once
#include <cstdint>
#include <cstddef>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <string>
uint32_t millis();
inline void delay(uint32_t) {}
#include "freertos/FreeRTOS.h"
