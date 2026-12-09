// Mock do Arduino para os testes no PC do supervisor de saúde (test_host/health). Não vai para a placa.
// Relógio falso: delay() e delayMicroseconds() avançam o tempo; pinos ligados ao barramento falso.
#pragma once
#include <cstdint>
#include <cstddef>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#define INPUT       0x01
#define OUTPUT      0x03
#define PULLUP      0x04
#define OPEN_DRAIN  0x10
#define HIGH 1
#define LOW  0
extern uint64_t g_fakeUs;  // relógio falso em microssegundos
inline uint32_t millis() { return static_cast<uint32_t>(g_fakeUs / 1000ULL); }
inline void delay(uint32_t ms) { g_fakeUs += static_cast<uint64_t>(ms) * 1000ULL; }
inline void delayMicroseconds(uint32_t us) { g_fakeUs += us; }
void pinMode(int pin, uint8_t mode);
void digitalWrite(int pin, int v);
int digitalRead(int pin);
