#pragma once
#include <cstdint>
typedef void* SemaphoreHandle_t; typedef void* QueueHandle_t; typedef void* TaskHandle_t;
typedef int BaseType_t; typedef unsigned UBaseType_t; typedef uint32_t TickType_t;
struct portMUX_TYPE { int v; };
#define portMUX_INITIALIZER_UNLOCKED {0}
#define pdTRUE 1
#define pdFALSE 0
#define pdPASS 1
#define portMAX_DELAY 0xFFFFFFFFu
#define pdMS_TO_TICKS(x) (x)
#define portTICK_PERIOD_MS 1
inline void portENTER_CRITICAL(portMUX_TYPE*) {}
inline void portEXIT_CRITICAL(portMUX_TYPE*) {}
int xSemaphoreTake(SemaphoreHandle_t, uint32_t); int xSemaphoreGive(SemaphoreHandle_t);
SemaphoreHandle_t xSemaphoreCreateMutex();
void vTaskDelay(uint32_t); TickType_t xTaskGetTickCount();
UBaseType_t uxTaskGetStackHighWaterMark(TaskHandle_t);
BaseType_t xTaskCreatePinnedToCore(void(*)(void*), const char*, uint32_t, void*, UBaseType_t, TaskHandle_t*, int);
#define configASSERT(x) ((void)(x))
void vTaskDelete(TaskHandle_t); BaseType_t xTaskCreate(void(*)(void*), const char*, uint32_t, void*, UBaseType_t, TaskHandle_t*);
TaskHandle_t xTaskGetCurrentTaskHandle(); void vTaskSuspend(TaskHandle_t); void vTaskResume(TaskHandle_t);
char* pcTaskGetName(TaskHandle_t);
void vTaskPrioritySet(TaskHandle_t, UBaseType_t);  // v5.35.0 (build de bancada do C3)
#define configMAX_PRIORITIES 25
inline void portDISABLE_INTERRUPTS() {}  // v5.34.0 (FW-LOG-FMT-01): nome da tarefa na linha de log
