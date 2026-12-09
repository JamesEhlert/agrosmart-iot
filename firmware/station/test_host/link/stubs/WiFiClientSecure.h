#pragma once
#include "WiFi.h"
class WiFiClientSecure { public: void setCACert(const char*){} void setCertificate(const char*){} void setPrivateKey(const char*){} void setTimeout(int){} void setHandshakeTimeout(int){} int lastError(char*, int){return 0;} void stop(){} bool connected(){return false;} };
