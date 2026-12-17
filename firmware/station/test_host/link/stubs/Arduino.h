#pragma once
// Stub para checagem de sintaxe (g++ -fsyntax-only) do firmware no PC. Não linka.
#include <cstdint>
#include <cstddef>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <string>
#include <algorithm>
#define INPUT 0x01
#define PULLUP 0x04
#define OPEN_DRAIN 0x10
#define WHITE 1
#define BLACK 0
#define OUTPUT 0x03
#define INPUT_PULLUP 0x05
#define INPUT_PULLDOWN 0x09  // v5.35.0 (FW-WDX-01)
#define IRAM_ATTR
#define HIGH 1
#define LOW 0
#define ESP_OK 0
typedef int esp_err_t;
uint32_t millis(); uint32_t micros(); void delay(uint32_t); void delayMicroseconds(uint32_t);
void pinMode(int, uint8_t); void digitalWrite(int, int); int digitalRead(int); int analogRead(int);
uint32_t analogReadMilliVolts(uint8_t);  // v5.31.0 (BAT-01)
void analogReadResolution(int); void analogSetAttenuation(int); void analogSetPinAttenuation(int,int);
#define ADC_11db 3
uint32_t esp_random();
long map(long, long, long, long, long);
template<class T, class L, class H> T constrain(T x, L l, H h) { return x < (T)l ? (T)l : (x > (T)h ? (T)h : x); }
struct tm; bool getLocalTime(struct tm*, uint32_t = 5000); void configTime(long, int, const char*, const char* = nullptr, const char* = nullptr); uint32_t esp_get_free_heap_size(); uint32_t esp_get_minimum_free_heap_size();
int64_t esp_timer_get_time();
class String {
 public:
  String(const char* c = "") : s_(c ? c : "") {}
  String(int v) : s_(std::to_string(v)) {}
  const char* c_str() const { return s_.c_str(); }
  size_t length() const { return s_.size(); }
  bool isEmpty() const { return s_.empty(); }
  bool equalsIgnoreCase(const String& o) const { return strcasecmp(s_.c_str(), o.c_str()) == 0; }
  String& operator+=(const char* c) { s_ += c; return *this; }
  bool operator==(const char* c) const { return s_ == c; }
 private:
  std::string s_;
};
struct HardwareSerial { void begin(int){} void println(){} void println(const char*){} void setTxBufferSize(size_t){} void setDebugOutput(bool){} void printf(const char*, ...){} void flush(){} int available(){return 0;} int read(){return -1;} size_t write(const uint8_t*, size_t n){return n;} void print(const char*){} };
extern HardwareSerial Serial;
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
typedef uint8_t byte;
struct EspClass { uint32_t getFreeHeap(){return 0;} uint32_t getMinFreeHeap(){return 0;} uint32_t getMaxAllocHeap(){return 0;} void restart(){} const char* getSdkVersion(){return "";} uint32_t getFlashChipSize(){return 0;} uint64_t getEfuseMac(){return 0;} uint32_t getSketchSize(){return 0;} uint32_t getFreeSketchSpace(){return 0;} uint8_t getChipRevision(){return 0;} uint32_t getCpuFreqMHz(){return 240;} };
extern EspClass ESP;
