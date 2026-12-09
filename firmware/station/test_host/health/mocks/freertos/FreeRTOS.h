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
extern int g_semBusy;  // 1 = mutex ocupado (lockSem falha)
inline int xSemaphoreTake(SemaphoreHandle_t, uint32_t) { return g_semBusy ? pdFALSE : pdTRUE; }
inline int xSemaphoreGive(SemaphoreHandle_t) { return pdTRUE; }
inline void vTaskDelay(uint32_t ms) { extern uint64_t g_fakeUs; g_fakeUs += static_cast<uint64_t>(ms) * 1000ULL; }
