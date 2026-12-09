#pragma once
#include <cstdint>
#include "core/sd_layout.h"
class DateTime {
 public:
  DateTime(uint32_t t = 0) : t_(t) { sdlayout::civilFromEpoch(t, y_, m_, d_); }
  uint32_t unixtime() const { return t_; }
  int year() const { return y_; }
  int month() const { return m_; }
  int day() const { return d_; }
  int hour() const { return (t_ / 3600) % 24; }
  int minute() const { return (t_ / 60) % 60; }
  int second() const { return t_ % 60; }
 private:
  uint32_t t_; int y_ = 0, m_ = 0, d_ = 0;
};
class RTC_DS3231 {};
