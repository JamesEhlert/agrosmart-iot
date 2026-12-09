#pragma once
#define WL_CONNECTED 3
struct WiFiClass { int st = WL_CONNECTED; int status() { return st; } int RSSI() { return -60; } };
extern WiFiClass WiFi;
