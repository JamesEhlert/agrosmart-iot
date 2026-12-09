#pragma once
#include "Arduino.h"
#include <stdint.h>
#include <stddef.h>
class Preferences { public:
  bool begin(const char*, bool=false){return true;} void end(){}
  bool isKey(const char*){return false;}
  uint8_t getUChar(const char*, uint8_t d=0){return d;} size_t putUChar(const char*, uint8_t){return 1;}
  uint32_t getUInt(const char*, uint32_t d=0){return d;} size_t putUInt(const char*, uint32_t){return 4;}
  int32_t getInt(const char*, int32_t d=0){return d;} size_t putInt(const char*, int32_t){return 4;}
  uint64_t getULong64(const char*, uint64_t d=0){return d;} size_t putULong64(const char*, uint64_t){return 8;}
  size_t getBytesLength(const char*){return 0;} size_t getBytes(const char*, void*, size_t){return 0;}
  size_t putBytes(const char*, const void*, size_t n){return n;} bool remove(const char*){return true;}
  bool clear(){return true;} size_t freeEntries(){return 100;}
  size_t getString(const char*, char*, size_t){return 0;} String getString(const char*, const char* d=""){return String(d);} size_t putString(const char*, const char*){return 1;}
  bool getBool(const char*, bool d=false){return d;} size_t putBool(const char*, bool){return 1;}
};
