// Stub mínimo do Arduino para compilar src/main.cpp no PC (só confere sintaxe e tipos; não roda).
// Assinaturas copiadas do núcleo Arduino ESP32 2.0.17 (ESP-IDF 4.4.7).
#pragma once
#include <cstdint>
#include <cstdio>
#include "esp_err.h"
#define ESP_IDF_VERSION_MAJOR 4
typedef enum { ADC_0db, ADC_2_5db, ADC_6db, ADC_11db } adc_attenuation_t;
uint32_t millis();
void delay(uint32_t);
bool setCpuFrequencyMhz(uint32_t);
uint32_t analogReadMilliVolts(uint8_t pin);
void analogSetPinAttenuation(uint8_t pin, adc_attenuation_t);
struct HWCDCStub {
  void begin(unsigned long);
  int printf(const char*, ...) __attribute__((format(printf, 2, 3)));
  size_t print(const char*);
  void flush();
};
extern HWCDCStub Serial;
