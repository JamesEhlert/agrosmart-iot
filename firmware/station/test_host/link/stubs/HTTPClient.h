#pragma once
#include "Arduino.h"
#include "WiFiClientSecure.h"
#define HTTP_CODE_OK 200
#define HTTP_CODE_PARTIAL_CONTENT 206
#define HTTPC_STRICT_FOLLOW_REDIRECTS 2
#define HTTPC_DISABLE_FOLLOW_REDIRECTS 0
struct WiFiClient { int available(){return 0;} int read(uint8_t*, size_t){return 0;} int read(){return -1;} bool connected(){return false;} size_t readBytes(uint8_t*, size_t){return 0;} void setTimeout(uint32_t){} void stop(){} };
class HTTPClient { public: template<class C> bool begin(C&, const String&){return true;} template<class C> bool begin(C&, const char*){return true;} bool begin(const char*){return true;} void end(){} bool connected(){return false;} int GET(){return 200;} int getSize(){return 0;}
 void addHeader(const char*, const char*){} void addHeader(const String&, const String&){} void setTimeout(uint16_t){} void setConnectTimeout(int32_t){} void setReuse(bool){} void setFollowRedirects(int){} void collectHeaders(const char**, size_t){} String header(const char*){return String("");} WiFiClient* getStreamPtr(){return nullptr;} WiFiClient& getStream(){static WiFiClient c; return c;} static String errorToString(int){return String("");} };
