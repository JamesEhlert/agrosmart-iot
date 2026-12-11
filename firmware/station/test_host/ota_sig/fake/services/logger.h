#pragma once
// Stub do PC para o teste da assinatura OTA: o log vai para stderr (sem Arduino).
#include <cstdio>
#define LOGE(fmt, ...) do { std::fprintf(stderr, "  [ERR] " fmt "\n", ##__VA_ARGS__); } while (0)
#define LOGW(fmt, ...) do { std::fprintf(stderr, "  [WRN] " fmt "\n", ##__VA_ARGS__); } while (0)
#define LOGI(fmt, ...) do { std::fprintf(stderr, "  [INF] " fmt "\n", ##__VA_ARGS__); } while (0)
#define LOGD(fmt, ...) do { } while (0)
