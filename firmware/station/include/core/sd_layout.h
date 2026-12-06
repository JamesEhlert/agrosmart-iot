#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/sd_layout.h
 * RESPONSÁVEL: James Rafael Ehlert Reinard
 * REVISÃO: 2026-12-06 UTC (v5.28.0)
 * PROPÓSITO: Regras PURAS (sem Arduino, sem cartão) da organização do microSD:
 *            - caminho do histórico CSV por data UTC (/historico/AAAA/MM/...);
 *            - classificação dos CSV antigos da raiz para a migração (só move);
 *            - nome estrito dos segmentos da fila (q_########.ndjson);
 *            - validação de uma linha completa de telemetria na fila.
 *            Tudo aqui é testável no PC (firmware/test_host/sd_wal/).
 * POR QUE: o cartão usa FAT16, cuja raiz aceita no máximo 512 entradas. Um CSV por dia
 *          na raiz esgotaria esse limite (~fev/2027) e, com o código antigo, derrubaria a
 *          fila offline. Subpastas não têm esse limite.
 * ===================================================================================
 */
#include <stdint.h>
#include <stddef.h>

namespace sdlayout {

/** Pastas do histórico. A fila continua em /queue (inalterada, compatível com a 5.27.0). */
static constexpr const char* HIST_ROOT   = "/historico";
static constexpr const char* HIST_NODATE = "/historico/sem_data";

/** Cabeçalho do CSV (mesmas colunas da 5.27.0). */
static constexpr const char* CSV_HEADER =
  "Timestamp,Temp,Umid,Solo,Luz,ChuvaRaw,ChuvaPct,ChuvaDet,UV,Status_Envio,telemetry_id,seq";

/** Data civil UTC a partir de epoch (algoritmo de Howard Hinnant, sem tabelas). */
void civilFromEpoch(uint32_t epoch, int& y, int& m, int& d);

/** Ano/mês/dia plausíveis para nome de arquivo (2020..2037, como a guarda do RTC). */
bool isPlausibleDate(int y, int m, int d);

/**
 * Caminhos do CSV do dia da amostra (data UTC do timestamp):
 *   yearDir  = /historico/AAAA
 *   monthDir = /historico/AAAA/MM
 *   file     = /historico/AAAA/MM/telemetria_AAAA-MM-DD.csv
 * Sem data válida: yearDir = monthDir = /historico/sem_data e
 *   file = /historico/sem_data/telemetria_sem_data.csv. Retorna true se a data é válida.
 */
bool historyPathsForEpoch(uint32_t epoch,
                          char* yearDir, size_t yearSz,
                          char* monthDir, size_t monthSz,
                          char* file, size_t fileSz);

enum LegacyCsvKind : uint8_t {
  NOT_LEGACY = 0,      // não é um CSV antigo da raiz: não mexer
  LEGACY_DATED = 1,    // telemetry_AAAA-MM-DD.csv com data plausível
  LEGACY_UNDATED = 2,  // telemetry_default.csv ou data impossível (ex.: 2106)
};

/** Classifica um nome de arquivo da RAIZ (só o nome, sem barra). */
LegacyCsvKind classifyRootCsv(const char* baseName, int& y, int& m, int& d);

/**
 * Destino da migração. attempt = 0 usa o nome padrão; attempt > 0 acrescenta
 * "_raizN" (quando o destino já existe, nunca sobrescreve). Datados viram
 * telemetria_AAAA-MM-DD.csv; sem data mantêm o nome original em /historico/sem_data.
 */
bool migrationTarget(const char* baseName, LegacyCsvKind kind, int y, int m, int d, int attempt,
                     char* yearDir, size_t yearSz, char* monthDir, size_t monthSz,
                     char* outPath, size_t outSz);

/** Nome estrito de segmento da fila: exatamente "q_" + 8 dígitos + ".ndjson". */
bool parseSegmentName(const char* baseName, uint32_t& id);

/**
 * Linha completa de telemetria: um único objeto JSON (chaves e aspas balanceadas,
 * considerando escapes), sem caracteres de controle e com exatamente uma chave
 * "telemetry_id". Rejeita a junção de uma linha cortada com a seguinte.
 */
bool isCompleteTelemetryLine(const char* line, uint32_t len);

}  // namespace sdlayout
