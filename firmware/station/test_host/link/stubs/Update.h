#pragma once
#include "Arduino.h"
#define U_FLASH 0
#define UPDATE_SIZE_UNKNOWN 0xFFFFFFFF
class UpdateClass { public: bool begin(size_t=0, int=0){return true;} size_t write(uint8_t*, size_t n){return n;} bool end(bool=false){return true;} bool hasError(){return false;} int getError(){return 0;} void abort(){} const char* errorString(){return "";} size_t remaining(){return 0;} size_t size(){return 0;} bool setMD5(const char*){return true;} bool isRunning(){return false;} size_t progress(){return 0;} };
extern UpdateClass Update;
