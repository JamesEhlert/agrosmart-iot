#pragma once
// Stub do PC: imita o ESP-IDF 4.4 (núcleo 2.0.17); o build real usa o do núcleo.
#define ESP_IDF_VERSION_MAJOR 4
#define ESP_IDF_VERSION_MINOR 4
#define ESP_IDF_VERSION_PATCH 7
const char* esp_get_idf_version(void);
