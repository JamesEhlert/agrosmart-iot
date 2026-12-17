#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/config/board_pins.h
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-16 UTC (v5.35.0: D4/D13 do supervisor C3; v5.31.0: PIN_BATTERY no GPIO36; v5.27.0: botões no GPIO27 e GPIO25)
 * PROPÓSITO: Mapeamento físico de pinos GPIO (ESP32 DOIT DevKit V1) e dimensões de
 *            periféricos locais (SPI, I2C, ADC1 e Display OLED SSD1306).
 * ===================================================================================
 */

// Pinos de Sensores Analógicos (ADC1 - Compatível com Wi-Fi ativo) e Atuadores
#define SD_CS_PIN  5
#define PIN_SOLO   34
#define PIN_CHUVA  35
#define PIN_UV     32
#define PIN_LUZ    33
// v5.31.0 (BAT-01): divisor de tensão da bateria de reserva. GPIO36 (VP) é ADC1 (funciona com o
// Wi-Fi ligado) e só entrada. Só é lido com ENABLE_BATTERY_MONITOR=1. Máximo no pino: ~3,1 V.
#define PIN_BATTERY 36
// v5.25.0 (Fase 3B): válvula saiu do GPIO2 (strapping pin com pull-down interno no reset:
// com relé active-low, cada reset/OTA dava um pulso de abertura). O GPIO26 fica em
// alta impedância no reset, o que mantém o relé desligado até o setup().
#define PIN_VALVE  26
#define PIN_VALVE_STATUS_LED 2   // LED azul da DevKit: aceso = válvula ABERTA

// v5.27.0: botões físicos (push button entre o pino e o GND; pull-up interno)
#define PIN_BTN_DISPLAY     27   // toque: acende o display 5 min / apaga
#define PIN_BTN_IRRIGATION  25   // segurar 1 s: liga a irrigação; toque: desliga

// v5.35.0 (FW-WDX-01): supervisor externo ESP32-C3 (docs/hardware/supervisor-externo-c3.md § 4 e § 5.5).
// Nenhum dos dois é pino de boot (0, 2, 5, 12, 15) nem só-entrada; o C3 não tem fio até o PIN_VALVE.
#define PIN_WDX_BEAT_OUT 4   // D4 -> GPIO3 do C3: "estou viva" (troca a cada 10 s)
#define PIN_WDX_PEER_IN  13  // D13 <- GPIO1 do C3: "estou vivo" (pull-down interno + 47 kΩ na placa)

// Barramento SPI (Cartão MicroSD)
#define PIN_SPI_SCK  18
#define PIN_SPI_MISO 19
#define PIN_SPI_MOSI 23

// Barramento I2C (RTC DS3231, Sensor AHTX0 e Display OLED SSD1306)
#define PIN_I2C_SDA  21
#define PIN_I2C_SCL  22

// Dimensões do Display OLED I2C (0x3C)
#define SCREEN_WIDTH  128
#define SCREEN_HEIGHT 64
