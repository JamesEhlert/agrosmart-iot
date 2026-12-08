#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/battery_math.h
 * REVISÃO: 2026-12-08 UTC (v5.31.0, BAT-01)
 * PROPÓSITO: Matemática PURA da leitura da bateria (testada no PC). Prepara o firmware para a
 *            bateria de reserva do jardim; só é usada com -D ENABLE_BATTERY_MONITOR=1.
 *   - Tensão no pino (mV, já calibrada pelo eFuse via analogReadMilliVolts) x razão do divisor =
 *     tensão da bateria. Ex.: divisor 100 k / 100 k -> razão 2,0 (Li-ion 4,2 V -> 2,1 V no pino).
 *   - "Presente" só acima de BATTERY_PRESENT_MIN_V (pino sem bateria lê perto de 0 V).
 *   - Porcentagem linear entre "vazia" e "cheia" (aproximação: serve para alerta, não é medidor
 *     de carga); valores fora da faixa ficam em 0 ou 100.
 *   - Aviso de bateria fraca com histerese (não pisca perto do limite).
 * ===================================================================================
 */
#include <stdint.h>

namespace battery {

inline float pinMvToBatteryV(uint32_t pinMv, float dividerRatio) {
  if (dividerRatio < 1.0f) dividerRatio = 1.0f;
  return (static_cast<float>(pinMv) / 1000.0f) * dividerRatio;
}

inline bool present(float v, float minV) { return v >= minV; }

inline int percent(float v, float emptyV, float fullV) {
  if (fullV <= emptyV) return 0;
  float p = (v - emptyV) * 100.0f / (fullV - emptyV);
  if (p <= 0.0f) return 0;
  if (p >= 100.0f) return 100;
  return static_cast<int>(p + 0.5f);
}

// Média móvel exponencial (alfa 0..1). A 1ª leitura entra direto.
inline float smooth(float prev, bool havePrev, float sample, float alpha) {
  if (!havePrev) return sample;
  return prev + alpha * (sample - prev);
}

// true = estado "fraca" depois desta leitura. Entra em < lowV; só sai em >= lowV + hystV.
inline bool lowState(bool wasLow, float v, float lowV, float hystV) {
  if (wasLow) return v < (lowV + hystV);
  return v < lowV;
}

}  // namespace battery
