#pragma once
#include "Arduino.h"
inline esp_err_t esp_task_wdt_add(void*){return 0;} inline esp_err_t esp_task_wdt_reset(){return 0;} inline esp_err_t esp_task_wdt_delete(void*){return 0;}
inline esp_err_t esp_task_wdt_init(uint32_t, bool){return 0;}
