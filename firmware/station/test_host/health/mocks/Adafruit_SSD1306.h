// OLED falso (test_host/health): só conta as reinicializações.
#pragma once
#include <cstdint>
#include "Wire.h"
#define SSD1306_SWITCHCAPVCC 0x02
class Adafruit_SSD1306 {
 public:
  Adafruit_SSD1306(int, int, TwoWire*, int) {}
  bool begin(uint8_t, uint8_t, bool reset = true, bool periphBegin = true) {
    beginCalls++; lastReset = reset; lastPeriphBegin = periphBegin; return true;
  }
  int beginCalls = 0;
  bool lastReset = true, lastPeriphBegin = true;
};
