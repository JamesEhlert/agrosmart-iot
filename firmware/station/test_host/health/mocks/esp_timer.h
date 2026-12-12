// v5.33.0 (FW-WRAP-01): relógio de 64 bits do sistema, ligado ao relógio falso dos testes de saúde.
#pragma once
#include <cstdint>
extern uint64_t g_fakeUs;
inline int64_t esp_timer_get_time() { return static_cast<int64_t>(g_fakeUs); }
