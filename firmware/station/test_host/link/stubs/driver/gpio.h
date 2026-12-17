#pragma once
// Stub (v5.35.0): só declara o que o firmware usa; nunca testa comportamento.
typedef int gpio_num_t;
typedef int esp_err_t_gpio_stub;
inline int gpio_hold_dis(gpio_num_t) { return 0; }
inline int gpio_hold_en(gpio_num_t) { return 0; }
inline void gpio_deep_sleep_hold_en() {}
