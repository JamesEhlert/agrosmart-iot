#pragma once
#include <stdint.h>
inline int esp_sleep_enable_timer_wakeup(uint64_t) { return 0; }
[[noreturn]] void esp_deep_sleep_start();
