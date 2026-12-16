#pragma once
#include <cstdint>
typedef void* SemaphoreHandle_t;
typedef void* QueueHandle_t;
typedef void* TaskHandle_t;
struct portMUX_TYPE { int v; };
#define portMUX_INITIALIZER_UNLOCKED {0}
extern int g_critDepth;  // o teste confere que toda entrada tem saída
inline void portENTER_CRITICAL(portMUX_TYPE*) { g_critDepth++; }
inline void portEXIT_CRITICAL(portMUX_TYPE*) { g_critDepth--; }
#define pdTRUE 1
#define pdFALSE 0
#define pdPASS 1
#define pdMS_TO_TICKS(x) (x)
bool mockSemTake(SemaphoreHandle_t s, uint32_t ticks);
inline int xSemaphoreTake(SemaphoreHandle_t s, uint32_t t) { return mockSemTake(s, t) ? pdTRUE : pdFALSE; }
inline int xSemaphoreGive(SemaphoreHandle_t) { return pdTRUE; }
