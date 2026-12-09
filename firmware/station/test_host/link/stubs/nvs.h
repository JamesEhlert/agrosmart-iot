#pragma once
#include "Arduino.h"
typedef uint32_t nvs_handle_t;
typedef struct { size_t used_entries, free_entries, total_entries, namespace_count; } nvs_stats_t;
esp_err_t nvs_get_stats(const char*, nvs_stats_t*);
