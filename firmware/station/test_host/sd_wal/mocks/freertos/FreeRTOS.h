#pragma once
#include <cstdint>
typedef void* SemaphoreHandle_t;
typedef void* QueueHandle_t;
typedef void* TaskHandle_t;  // v5.31.0 (FW-MEM-6)
typedef int portMUX_TYPE;
typedef int BaseType_t;
#define pdTRUE 1
#define pdFALSE 0
#define pdPASS 1
#define pdMS_TO_TICKS(x) (x)
bool mockSemTake(SemaphoreHandle_t s, uint32_t ticks);
inline int xSemaphoreTake(SemaphoreHandle_t s, uint32_t t) { return mockSemTake(s, t) ? pdTRUE : pdFALSE; }
inline int xSemaphoreGive(SemaphoreHandle_t) { return pdTRUE; }
inline int xQueueReceive(QueueHandle_t, void*, uint32_t) { return pdFALSE; }
inline void vTaskDelay(uint32_t) {}
