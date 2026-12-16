// =====================================================================================
// AgroSmart V5 — supervisor C3: julgamento da tensão da célula (SUP-BAT-01). C++17 puro.
// Cada microcontrolador mede a célula com o seu divisor (estação: GPIO36; C3: GPIO0). Aqui o C3 só
// precisa de 4 respostas: a leitura vale? está baixa (< 3,45 V confirmada)? está no fim (< 3,30 V)?
// voltou a carregar (>= 3,60 V)? Decisões por tensão, nunca por porcentagem.
// =====================================================================================
#pragma once
#include <cstdint>

#include "sup_config.h"

namespace sup {

struct Battery {
  bool valid = false;      // leitura >= 2,5 V (sem bateria ou fio solto = ignora)
  bool low = false;        // < 3,45 V em 3 leituras seguidas (sai com 3 leituras >= 3,50 V)
  bool critical = false;   // última leitura < 3,30 V
  bool recovered = false;  // última leitura >= 3,60 V (com a tomada o carregador segura ~4,2 V)
  uint32_t mv = 0;         // última tensão calculada na célula
};

// Tensão no pino (mV, já com a calibração de fábrica do ADC) -> tensão na célula (mV).
inline uint32_t cellMvFromPin(uint32_t pin_mv,
                              uint32_t ratio_milli = supcfg::BAT_DIVIDER_RATIO_MILLI,
                              uint32_t gain_milli = supcfg::BAT_CAL_GAIN_MILLI) {
  const uint64_t v = static_cast<uint64_t>(pin_mv) * ratio_milli * gain_milli / 1000000ULL;
  return v > 0xFFFFFFFFULL ? 0xFFFFFFFFu : static_cast<uint32_t>(v);
}

// Mediana de até 15 amostras (ordenação por inserção; n pequeno).
inline uint32_t medianOf(uint32_t* v, int n) {
  if (n <= 0) return 0;
  if (n > 15) n = 15;
  for (int i = 1; i < n; ++i) {
    const uint32_t x = v[i];
    int j = i - 1;
    while (j >= 0 && v[j] > x) {
      v[j + 1] = v[j];
      --j;
    }
    v[j + 1] = x;
  }
  return v[n / 2];
}

class BatteryJudge {
 public:
  void sample(uint32_t cell_mv) {
    b_.mv = cell_mv;
    b_.valid = cell_mv >= supcfg::BAT_VALID_MIN_MV;
    if (!b_.valid) {
      below_ = above_ = 0;
      b_.critical = b_.recovered = false;
      return;  // "low" fica como estava, mas só vale com valid (quem decide confere valid)
    }
    b_.critical = cell_mv < supcfg::BAT_EMPTY_MV;
    b_.recovered = cell_mv >= supcfg::BAT_RECOVERED_MV;
    if (cell_mv < supcfg::BAT_SLEEP_MV) {
      above_ = 0;
      if (below_ < 255) ++below_;
      if (below_ >= supcfg::BAT_CONFIRM_READS) b_.low = true;
    } else if (cell_mv >= supcfg::BAT_SLEEP_EXIT_MV) {
      below_ = 0;
      if (above_ < 255) ++above_;
      if (above_ >= supcfg::BAT_CONFIRM_READS) b_.low = false;
    } else {
      below_ = above_ = 0;  // dentro da histerese: mantém o estado
    }
    // Carregando de novo derruba "baixa" na hora: a tomada voltou.
    if (b_.recovered) {
      b_.low = false;
      below_ = 0;
    }
  }
  const Battery& view() const { return b_; }

 private:
  Battery b_;
  uint8_t below_ = 0;
  uint8_t above_ = 0;
};

}  // namespace sup
