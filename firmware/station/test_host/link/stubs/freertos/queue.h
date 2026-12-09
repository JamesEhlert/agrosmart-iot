#pragma once
#include "FreeRTOS.h"
QueueHandle_t xQueueCreate(unsigned, unsigned); int xQueueSend(QueueHandle_t, const void*, uint32_t);
int xQueueSendToFront(QueueHandle_t, const void*, uint32_t); int xQueueReceive(QueueHandle_t, void*, uint32_t); unsigned uxQueueMessagesWaiting(QueueHandle_t);
