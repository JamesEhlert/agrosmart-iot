// Mock mínimo do Arduino para testes no PC (firmware/test_host/sd_wal). Não vai para a placa.
#pragma once
#include <cstdint>
#include <cstddef>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <string>
uint32_t millis();
inline void delay(uint32_t) {}
class String {
 public:
  String(const char* c = "") : s_(c ? c : "") {}
  const char* c_str() const { return s_.c_str(); }
  size_t length() const { return s_.size(); }
  bool equalsIgnoreCase(const String& o) const { return strcasecmp(s_.c_str(), o.c_str()) == 0; }
 private:
  std::string s_;
};
#include "freertos/FreeRTOS.h"
