#pragma once
#include "Arduino.h"
#define MQTT_CONNECTION_TIMEOUT -4
#define MQTT_CONNECTION_LOST -3
#define MQTT_CONNECT_FAILED -2
#define MQTT_DISCONNECTED -1
#define MQTT_CONNECTED 0
#define MQTT_CONNECT_BAD_PROTOCOL 1
#define MQTT_CONNECT_BAD_CLIENT_ID 2
#define MQTT_CONNECT_UNAVAILABLE 3
#define MQTT_CONNECT_BAD_CREDENTIALS 4
#define MQTT_CONNECT_UNAUTHORIZED 5
class WiFiClientSecure;
class PubSubClient { public: template<class C> PubSubClient(C&){} bool connected(){return false;} bool loop(){return true;} int state(){return 0;}
 template<class F> void setCallback(F){} void setServer(const char*, uint16_t){} bool setBufferSize(uint16_t){return true;} void setKeepAlive(uint16_t){} void setSocketTimeout(uint16_t){}
 bool connect(const char*){return true;} bool connect(const char*, const char*, uint8_t, bool, const char*){return true;} bool connect(const char*, const char*, const char*, const char*, uint8_t, bool, const char*, bool){return true;} void disconnect(){}
 bool publish(const char*, const uint8_t*, unsigned, bool){return true;} bool publish(const char*, const char*, bool=false){return true;}
 bool beginPublish(const char*, unsigned, bool){return true;} size_t write(const uint8_t*, size_t n){return n;} int endPublish(){return 1;}
 bool subscribe(const char*, uint8_t=0){return true;} uint16_t getBufferSize(){return 2048;} };
