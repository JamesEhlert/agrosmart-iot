#pragma once
#include "Arduino.h"
struct SPIClass { void begin(int=-1,int=-1,int=-1,int=-1){} void end(){} };
extern SPIClass SPI;
