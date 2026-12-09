#pragma once
#include <cstdint>
#include "Arduino.h"
#include "Wire.h"
#define SSD1306_SWITCHCAPVCC 0x02
#define SSD1306_DISPLAYOFF 0xAE
#define SSD1306_DISPLAYON 0xAF
class Adafruit_SSD1306 {
 public:
  Adafruit_SSD1306(int, int, TwoWire*, int) {}
  bool begin(uint8_t, uint8_t, bool = true, bool = true) { return true; }
  void clearDisplay() {} void display() {} void drawLine(int,int,int,int,int) {} void drawRect(int,int,int,int,int) {}
  void fillRect(int,int,int,int,int) {} void setCursor(int,int) {} void setTextColor(int) {} void setTextColor(int,int) {} void setTextSize(int) {}
  void ssd1306_command(uint8_t) {} void dim(bool) {} void drawPixel(int,int,int) {} void fillCircle(int,int,int,int) {} void drawCircle(int,int,int,int) {}
  template<class T> size_t print(T) { return 0; } template<class T> size_t println(T) { return 0; } size_t println() { return 0; }
  size_t printf(const char*, ...) { return 0; } void setRotation(int) {} void invertDisplay(bool) {} int16_t width() { return 128; } int16_t height() { return 64; }
};
