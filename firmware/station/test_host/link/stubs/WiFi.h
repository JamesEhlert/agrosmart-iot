#pragma once
#include "Arduino.h"
#define WL_CONNECTED 3
#define WL_DISCONNECTED 6
#define WIFI_STA 1
#define WIFI_OFF 0
#define WIFI_PS_NONE 0
typedef int wl_status_t;
struct IPAddress { uint8_t b[4]; String toString() const { return String("0.0.0.0"); } };
struct WiFiClass { int status(){return 0;} int RSSI(){return -60;} void begin(const char*, const char*){} void disconnect(bool=false, bool=false){} void mode(int){} bool reconnect(){return true;} void setAutoReconnect(bool){} void persistent(bool){} IPAddress localIP(){return {};} void setSleep(bool){} int hostByName(const char*, IPAddress&){return 1;} String macAddress(){return String("");} void setHostname(const char*){} };
extern WiFiClass WiFi;
