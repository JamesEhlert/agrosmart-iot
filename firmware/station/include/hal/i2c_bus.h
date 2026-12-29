#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/hal/i2c_bus.h
 * REVISÃO: 2026-12-21 UTC (v5.35.3: CRC e faixa do AHT20, FW-AHT-ZERO-01; v5.31.0: BMP280 0x76/0x77, SENS-01; v5.29.1)
 * PROPÓSITO: Saúde do barramento I2C (OLED 0x3C, RTC DS3231 0x68, AHT 0x38, BMP280 0x76/0x77).
 *   - SENS-01 (v5.31.0): barômetro BMP280 da plaquinha AHT20+BMP280, com o mesmo cuidado do AHT:
 *     toda espera tem prazo, leitura que falha desiste na hora, e o sensor é vigiado e reiniciado
 *     na recuperação do barramento. Sem biblioteca nova (matemática em core/bmp280_math.h).
 *   - FW-02: sondagem leve (só o endereço) a cada 2 s; se nenhum aparelho responde 5 vezes
 *     seguidas (ou por 30 s), recupera o barramento: 9 pulsos no SCL para soltar um escravo
 *     preso no meio de um byte, condição de STOP e reinício do Wire; depois reinicia o AHT e
 *     reenvia a inicialização do OLED. Sem reiniciar a placa. Contadores sys.i2c_err/i2c_rec.
 *   - FW-I2C-2: leitura do AHT com PRAZO. A biblioteca Adafruit_AHTX0 2.0.5 espera o sensor
 *     com `while (getStatus() & BUSY)` sem limite; se a leitura I2C falha, getStatus() devolve
 *     0xFF (BUSY ligado) e a task de sensores fica presa SEGURANDO o i2cMutex até o watchdog
 *     reiniciar a placa (120 s). Aqui são os mesmos comandos e a mesma fórmula, com prazo.
 * Tudo que usa o Wire deve estar com o i2cMutex (as funções *Locked exigem o mutex).
 * ===================================================================================
 */
#include <Arduino.h>
#include <atomic>
#include <stdint.h>

#include "core/aht_frame.h"

static constexpr uint8_t I2C_ADDR_OLED = 0x3C;
static constexpr uint8_t I2C_ADDR_RTC  = 0x68;
static constexpr uint8_t I2C_ADDR_AHT  = 0x38;
static constexpr uint8_t I2C_ADDR_BMP_A = 0x76;  // SDO no GND (a maioria das plaquinhas AHT20+BMP280)
static constexpr uint8_t I2C_ADDR_BMP_B = 0x77;  // SDO no 3,3 V

extern std::atomic<uint32_t> g_i2cErrors;      // sondagens em que nenhum aparelho respondeu
extern std::atomic<uint32_t> g_i2cRecoveries;  // recuperações do barramento feitas
extern std::atomic<uint32_t> g_i2cGeneration;  // muda a cada recuperação (o display reenvia o estado)

// No boot, logo depois do Wire.begin(): anota quem respondeu (só esses são vigiados).
void i2cBusInit();

// Chamado pelas tasks de sensores e do display. Faz no máximo uma sondagem a cada
// I2C_HEALTH_CHECK_EVERY_MS e, se preciso, a recuperação. Pega o i2cMutex sozinho.
void i2cHealthTick(const char* who);

// AHT10/AHT20 com prazo (exigem o i2cMutex). Mesmos comandos da Adafruit_AHTX0 2.0.5.
// v5.35.3 (FW-AHT-ZERO-01): a leitura confere o CRC do AHT20 e a faixa física (core/aht_frame.h);
// `why` (opcional) diz por que falhou. Só escreve tempC/humPct quando devolve true.
bool ahtBeginLocked();
bool ahtReadLocked(float& tempC, float& humPct, ahtframe::Fault* why = nullptr);

// v5.31.0 (SENS-01): BMP280 com prazo (exigem o i2cMutex). begin procura em 0x76 e 0x77, confere o
// chip (0x58; aceita BME280 0x60), lê a calibração e deixa em repouso. read faz 1 medida forçada
// x1 e devolve hPa e °C já compensados; false = falhou (fio, sensor, valor fora de 300..1100 hPa).
bool bmpBeginLocked();
bool bmpReadLocked(float& pressureHpa, float& tempC);
uint8_t bmpAddress();  // 0 = não encontrado
