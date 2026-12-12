#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/offline_irrigation.h
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-12 UTC (v5.33.0, FW-OFFLINE-SCHED-01: rega de emergência sem internet,
 *          escolhida pelo titular em 12/12 00:36Z)
 * PROPÓSITO: Decide, sem Arduino, se a estação pode fazer a rega de emergência local.
 *
 * As agendas rodam na nuvem. Se a internet cair por muito tempo, o jardim ficaria sem água.
 * Regra (todas precisam valer; qualquer dúvida = não rega):
 *   - relógio válido (DS3231 ou NTP) e não "voltando no tempo" em relação à última nuvem;
 *   - última conversa com a nuvem registrada na NVS e há pelo menos 24 h;
 *   - neste boot, sem MQTT há pelo menos 5 min (a proteção de 180 s já agiu) e no máximo 5 h
 *     (a rega termina antes do reinício de último recurso das 6 h);
 *   - a última rega de emergência foi há pelo menos 24 h (1 por dia);
 *   - sensor de solo sem falha, leitura com no máximo 10 min, umidade abaixo da meta (35 %);
 *   - sem chuva, válvula fechada, sem modo seguro.
 * Quem chama ainda passa pelas MESMAS travas do botão (OTA, energia, guarda, chuva de novo,
 * anti-rajada, vaga durável, teto de 900 s).
 * ===================================================================================
 */
#include <stdint.h>

namespace offirr {

struct Params {
  uint32_t offlineS;          // tempo mínimo sem a nuvem (pelo relógio)
  uint32_t bootOfflineMinMs;  // neste boot, sem MQTT há pelo menos isto
  uint32_t bootOfflineMaxMs;  // ... e no máximo isto (termina antes do reinício das 6 h)
  uint32_t spacingS;          // intervalo mínimo entre duas regas de emergência
  int      soilMaxPct;        // rega só abaixo desta umidade
  uint32_t soilMaxAgeS;       // leitura do solo no máximo com esta idade
};

struct Inputs {
  bool     epochValid;
  uint32_t nowEp;
  bool     haveLastCloud;
  uint32_t lastCloudEp;
  bool     haveLastEmg;
  uint32_t lastEmgEp;
  uint32_t bootOfflineMs;
  bool     soilFault;
  int      soilPct;
  uint32_t soilEp;
  bool     raining;
  bool     valveOpen;
  bool     safeMode;
};

enum Verdict : uint8_t {
  Fire = 0,
  NoClock,         // relógio inválido
  NoCloudMark,     // nunca falou com a nuvem desde a 5.33.0: não sabe há quanto tempo está sem
  ClockBehind,     // relógio antes da última nuvem: relógio suspeito
  NotLongEnough,   // menos de 24 h sem a nuvem
  BootWindow,      // fora da janela deste boot (5 min .. 5 h sem MQTT)
  AlreadyToday,    // já regou nas últimas 24 h
  SoilFault,       // sensor de solo em falha
  SoilStale,       // leitura do solo velha ou do futuro
  SoilWet,         // solo já na meta
  Raining,
  Busy,            // válvula aberta ou modo seguro
};

inline const char* verdictName(Verdict v) {
  switch (v) {
    case Fire: return "regar";
    case NoClock: return "sem_relogio";
    case NoCloudMark: return "sem_marca_da_nuvem";
    case ClockBehind: return "relogio_suspeito";
    case NotLongEnough: return "menos_de_24h";
    case BootWindow: return "fora_da_janela";
    case AlreadyToday: return "ja_regou_hoje";
    case SoilFault: return "solo_em_falha";
    case SoilStale: return "solo_sem_leitura";
    case SoilWet: return "solo_na_meta";
    case Raining: return "chuva";
    case Busy: return "ocupada";
  }
  return "?";
}

inline Verdict decide(const Inputs& in, const Params& p) {
  if (!in.epochValid) return NoClock;
  if (!in.haveLastCloud || in.lastCloudEp == 0) return NoCloudMark;
  if (in.nowEp < in.lastCloudEp) return ClockBehind;
  if (in.nowEp - in.lastCloudEp < p.offlineS) return NotLongEnough;
  if (in.bootOfflineMs < p.bootOfflineMinMs || in.bootOfflineMs > p.bootOfflineMaxMs) return BootWindow;
  if (in.haveLastEmg && in.lastEmgEp != 0) {
    if (in.nowEp < in.lastEmgEp) return ClockBehind;
    if (in.nowEp - in.lastEmgEp < p.spacingS) return AlreadyToday;
  }
  if (in.valveOpen || in.safeMode) return Busy;
  if (in.raining) return Raining;
  if (in.soilFault) return SoilFault;
  if (in.soilEp == 0 || in.soilEp > in.nowEp || in.nowEp - in.soilEp > p.soilMaxAgeS) return SoilStale;
  if (in.soilPct < 0 || in.soilPct >= p.soilMaxPct) return SoilWet;
  return Fire;
}

}  // namespace offirr
