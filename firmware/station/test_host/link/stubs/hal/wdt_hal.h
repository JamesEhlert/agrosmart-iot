#pragma once
// Stub (v5.35.0, build de bancada do C3): só declara; a API real é conferida no build do PlatformIO.
struct timg_dev_t { int x; };
struct rtc_cntl_dev_t { int x; };
enum wdt_inst_t { WDT_MWDT0, WDT_MWDT1, WDT_RWDT };
struct wdt_hal_context_t { wdt_inst_t inst; union { timg_dev_t* mwdt_dev; rtc_cntl_dev_t* rwdt_dev; }; };
void wdt_hal_write_protect_disable(wdt_hal_context_t*);
void wdt_hal_write_protect_enable(wdt_hal_context_t*);
void wdt_hal_disable(wdt_hal_context_t*);
