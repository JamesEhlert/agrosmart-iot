#pragma once
#include "Arduino.h"
#define WL_CONNECTED 3
#define WL_DISCONNECTED 6
#define WIFI_STA 1
#define WIFI_OFF 0
#define WIFI_PS_NONE 0
typedef int wl_status_t;
#include <functional>
// v5.34.0 (FW-LOG-NET-01): evento de queda do Wi-Fi com o motivo (como no núcleo 2.0.17 e 3.x)
typedef enum { ARDUINO_EVENT_WIFI_STA_CONNECTED = 4, ARDUINO_EVENT_WIFI_STA_DISCONNECTED = 5, ARDUINO_EVENT_MAX = 99 } arduino_event_id_t;
typedef struct { uint8_t ssid[32]; uint8_t ssid_len; uint8_t bssid[6]; uint8_t reason; } wifi_event_sta_disconnected_t;
typedef union { wifi_event_sta_disconnected_t wifi_sta_disconnected; } arduino_event_info_t;
typedef arduino_event_id_t WiFiEvent_t;
typedef arduino_event_info_t WiFiEventInfo_t;
typedef std::function<void(arduino_event_id_t, arduino_event_info_t)> WiFiEventFuncCb;
typedef size_t wifi_event_id_t;
struct IPAddress { uint8_t b[4]; String toString() const { return String("0.0.0.0"); } };
struct WiFiClass { int status(){return 0;} int RSSI(){return -60;} void begin(const char*, const char*){} void disconnect(bool=false, bool=false){} void mode(int){} bool reconnect(){return true;} void setAutoReconnect(bool){} void persistent(bool){} IPAddress localIP(){return {};} void setSleep(bool){} int hostByName(const char*, IPAddress&){return 1;} String macAddress(){return String("");} void setHostname(const char*){} int32_t channel(){return 6;} wifi_event_id_t onEvent(WiFiEventFuncCb, arduino_event_id_t = ARDUINO_EVENT_MAX){return 1;} };
extern WiFiClass WiFi;
