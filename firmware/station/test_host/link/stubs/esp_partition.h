#pragma once
#include "esp_ota_ops.h"
#define ESP_PARTITION_TYPE_APP 0
#define ESP_PARTITION_SUBTYPE_ANY 0xff
const esp_partition_t* esp_partition_find_first(int, int, const char*);
