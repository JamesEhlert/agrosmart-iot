#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/soil_reading.h
 * REVISÃO: 2026-12-10 UTC (SOIL-SAT-01, SOIL-DIAG-01)
 * PROPÓSITO: Regra pura (sem Arduino, testada no PC) que classifica a leitura bruta do sensor
 *            de solo e calcula a porcentagem de umidade.
 *
 *   O que se viu em 10/12 (18:07–19:06Z, sensor fora da terra, ~31 °C): no ar a saída do sensor
 *   capacitivo encostava no teto do ADC (raw 3541–4095) e virava "CABO/ADC"; na mão caía para
 *   1303–2911 e a falha sumia. Em 09/12 04:43Z (~20 °C) o mesmo sensor lia 3318 no ar. O firmware
 *   tratava "leitura alta" (sensor fora do solo / seco além da escala) e "leitura baixa" (cabo
 *   solto, sem alimentação) com o mesmo nome e decidia por UMA leitura.
 *
 *   soilread::classify — Low (< minValid), High (> maxValid) ou Ok.
 *   soilread::confirm  — a 1ª leitura fora da faixa só vira falha se TODAS as releituras de
 *                        confirmação também saírem; se alguma voltar, vale a mediana das
 *                        leituras boas (pico isolado não vira falha). O tipo da falha é o da
 *                        maioria (empate: o da última leitura).
 *   soilread::percent  — 0 % no seco, 100 % no molhado, limitado a 0..100; calibração inválida
 *                        (seco - molhado < minDelta) cai no padrão de fábrica.
 *
 *   SEGURANÇA: não existe "trava" nem histerese entre pacotes. Leitura fora da faixa continua
 *   sendo falha NO MESMO pacote, e o agendador continua pulando a rega (falha "fechada").
 * ===================================================================================
 */
#include <stdint.h>

namespace soilread {

enum Kind : uint8_t { Ok = 0, Low = 1, High = 2 };

static constexpr int FACTORY_DRY = 3000;
static constexpr int FACTORY_WET = 1200;
static constexpr int MAX_REREADS = 5;

struct Result {
  int raw = 0;
  Kind kind = Ok;
  uint8_t rereads = 0;  // quantas releituras de confirmação entraram na decisão
};

inline Kind classify(int raw, int minValid, int maxValid) {
  if (raw < minValid) return Low;
  if (raw > maxValid) return High;
  return Ok;
}

// Texto curto para a telemetria; nullptr quando não há falha (o campo não é enviado).
inline const char* kindLabel(Kind k) {
  if (k == Low) return "low";
  if (k == High) return "high";
  return nullptr;
}

inline int medianOf(int* v, int n) {
  for (int i = 1; i < n; i++) {
    int key = v[i];
    int j = i - 1;
    while (j >= 0 && v[j] > key) { v[j + 1] = v[j]; j--; }
    v[j + 1] = key;
  }
  return v[n / 2];
}

// `first` = 1ª leitura; `rereads[0..n)` = releituras feitas porque a 1ª saiu da faixa.
inline Result confirm(int first, const int* rereads, int n, int minValid, int maxValid) {
  Result r;
  r.raw = first;
  r.kind = classify(first, minValid, maxValid);
  if (r.kind == Ok || rereads == nullptr || n <= 0) return r;
  if (n > MAX_REREADS) n = MAX_REREADS;
  r.rereads = static_cast<uint8_t>(n);

  int good[MAX_REREADS];
  int bad[MAX_REREADS + 1];
  int nGood = 0, nBad = 0, nLow = 0, nHigh = 0;
  bad[nBad++] = first;
  (r.kind == Low) ? ++nLow : ++nHigh;
  Kind last = r.kind;
  for (int i = 0; i < n; i++) {
    Kind k = classify(rereads[i], minValid, maxValid);
    last = k;
    if (k == Ok) { good[nGood++] = rereads[i]; continue; }
    bad[nBad++] = rereads[i];
    (k == Low) ? ++nLow : ++nHigh;
  }
  if (nGood > 0) {           // alguma releitura voltou: era pico, não falha
    r.raw = medianOf(good, nGood);
    r.kind = Ok;
    return r;
  }
  if (nLow != nHigh) r.kind = (nLow > nHigh) ? Low : High;
  else r.kind = last;        // empate: fica o tipo da leitura mais recente
  // leitura representativa do tipo escolhido (a mais extrema dele)
  int pick = bad[0];
  bool have = false;
  for (int i = 0; i < nBad; i++) {
    if (classify(bad[i], minValid, maxValid) != r.kind) continue;
    if (!have) { pick = bad[i]; have = true; }
    else if (r.kind == High ? bad[i] > pick : bad[i] < pick) pick = bad[i];
  }
  r.raw = pick;
  return r;
}

inline int percent(int raw, int dry, int wet, int minDelta) {
  if ((dry - wet) < minDelta) { dry = FACTORY_DRY; wet = FACTORY_WET; }
  long num = static_cast<long>(raw - dry) * 100L;
  long den = static_cast<long>(wet - dry);  // negativo (seco > molhado), nunca zero
  long pct = num / den;
  if (pct < 0) pct = 0;
  if (pct > 100) pct = 100;
  return static_cast<int>(pct);
}

}  // namespace soilread
