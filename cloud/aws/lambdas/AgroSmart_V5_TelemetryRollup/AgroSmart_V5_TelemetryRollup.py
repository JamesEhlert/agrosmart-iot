"""
=====================================================================================
ARQUIVO: backend/LambdasFuncs/AgroSmart_V5_TelemetryRollup/AgroSmart_V5_TelemetryRollup.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA DE CRIACAO: 2026-12-18
ULTIMA ATT: 2026-12-24T05:00:00Z (UTC)
VERSAO: v5.1.1 (DATA-QUAL-02: mais 2 períodos de teste em quarentena)
=====================================================================================
CHANGELOG v5.1.1 (2026-12-24, backlog DATA-QUAL-02 / TB-62):
- Os cards de 1 ano ainda mostravam mínima −16,4 °C e máxima 42,3 °C: valores dentro da faixa física, mas de
  testes do titular (raio-X v2: 05/11 08:15Z e 09/12 18:30–19:30Z). Dois períodos novos no bloco QUARENTENA
  (igual na GetTelemetry 5.32.1). Só dados: nenhuma regra, formato ou permissão muda. A leitura bruta fica.

CHANGELOG v5.1.0 (2026-12-21, backlog DATA-QUAL-01):
- Os cards de mínima/máxima de 30 dias e 1 ano mostravam 0 %, 0,0 °C, 149,8 °C e −29,6 °C: leituras antigas
  que o firmware marcou como válidas sem serem (FW-AHT-ZERO-01: leitura do AHT20 que falha sai 0,0 °C e 0 %
  com `aht_ok=true` quando o sensor reinicia na hora; sem CRC, um byte corrompido no fio vira 149,8 °C).
- `extract_values` agora descarta o ar inteiro (temperatura E umidade, que vêm da mesma leitura do AHT20) quando
  a temperatura sai de −20..70 °C ou a umidade sai de (0, 100] %; e o solo quando o `soil_raw` está fora de
  100..4080 (ADC encostado no teto ou no chão: os mesmos limites do `soil_fault` do firmware desde a 5.32.2).
- Mesmas regras na GetTelemetry 5.32.0 (`_agg_values`) e no site 5.86.1 (`sensorPlausibility.ts`).
- DATA-QUAL-02: bloco QUARENTENA (igual na GetTelemetry) lista períodos em que a leitura não era o clima do jardim
  (sensor com defeito, teste com ar quente, geladeira); os sensores marcados saem do resumo nesses períodos.
  Escolha do titular: quarentena, não apagar (a leitura bruta fica). Mudar = PR + deploy + BACKFILL.
- O histórico se corrige com o "backfill" (recalcula os resumos dos dias antigos a partir da leitura bruta,
  que continua intacta). Formato do resumo igual (ROLLUP_SCHEMA 1).
PROPÓSITO ARQUITETURAL:
A estação grava uma leitura a cada 30 s (bancada) ou 15 min (jardim) na tabela `AgroTelemetryData_V5`.
Um gráfico de 24 h lia ~2.900 itens; 7 dias (~20.000) já vinha cortado. Esta função mantém um RESUMO:
na tabela `AgroTelemetryRollup_V5`, 1 item por estação por dia (UTC) com 96 intervalos de 15 min e, em cada
intervalo, quantidade, média, mínima e máxima de cada sensor do gráfico. A leitura bruta NUNCA é alterada
nem apagada: o resumo é um dado derivado, que pode ser apagado e refeito a qualquer momento.

Mesmo desenho das estatísticas de longo prazo do Home Assistant, do downsampling do Thanos e dos
"continuous aggregates" do TimescaleDB (ADR 0017). É o degrau "prata" que cabe na V5; a engenharia de
dados completa (bronze/prata/ouro em arquivos, BI) fica para a V6 (`docs/arquitetura/plataforma-de-dados.md`).

GATILHOS (nenhum vem da internet):
1. DynamoDB Streams da tabela bruta (só as CHAVES de cada gravação). A função descobre quais intervalos de
   15 min foram tocados e os RECALCULA lendo a leitura bruta. Recalcular em vez de somar torna tudo
   idempotente: lote entregue duas vezes, leitura repetida ou leitura atrasada (fila do cartão depois de
   horas sem internet) dão sempre o mesmo resultado.
2. Chamada manual do titular (CloudShell), campo `agrosmart_rollup` no nível mais alto do evento:
   - "backfill": resume dias inteiros do passado, em ordem, até o tempo acabar; devolve `next_day` para o
     script continuar (pode rodar de novo: o resultado é o mesmo);
   - "verify": só leitura; recalcula um dia na memória e compara com o item gravado;
   - "bounds": só leitura; primeiro e último dia com leitura da estação (de onde o "backfill" começa).

SEGURANÇA:
- Sem gatilho HTTP, sem segredo, sem Firestore. Papel IAM mínimo: Query na tabela bruta, GetItem/PutItem
  na tabela de resumos, leitura do stream e logs.
- `device_id` e horário de cada registro são validados (formato, faixa de datas) antes de qualquer leitura.
- Gravação com trava otimista (`rev`): dois lotes ao mesmo tempo não se atropelam.
- O resumo guarda só números de sensores; nenhum UID, e-mail, IP ou coordenada passa por aqui.
=====================================================================================
"""

from __future__ import annotations

import datetime
import json
import math
import os
import re
import time
import zlib
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

VERSAO = "v5.1.1"
AWS_REGION = os.getenv("AWS_REGION", "us-east-2")
RAW_TABLE = os.getenv("RAW_TABLE", "AgroTelemetryData_V5").strip()
ROLLUP_TABLE = os.getenv("ROLLUP_TABLE", "AgroTelemetryRollup_V5").strip()
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
_LOG_RANK = {"DEBUG": 10, "INFO": 20, "WARN": 30, "WARNING": 30, "ERROR": 40}

# --- formato do resumo (mudou algo aqui? suba ROLLUP_SCHEMA e trate as duas versões na GetTelemetry) ---
ROLLUP_SCHEMA = 1
RES_S = 900                      # 15 min
DAY_S = 86400
SLOTS_PER_DAY = DAY_S // RES_S   # 96
BUCKET_PREFIX = "15m#"
# Sensores resumidos = as 7 curvas dos gráficos do site (TelemetryChartCard.tsx).
SENSORS = (
    "soil_moisture", "air_temp", "air_humidity", "pressure_hpa", "light_level", "rain_pct", "uv_index",
)
PRESSURE_MIN_HPA = 300.0
PRESSURE_MAX_HPA = 1100.0
# v5.1.0 (DATA-QUAL-01): faixa física plausível (iguais na GetTelemetry e no site, sensorPlausibility.ts).
# Ar: folga sobre o recorde de frio do Brasil (−14 °C) e sobre a caixa ao sol; o AHT20 mede −40..85 °C, mas
# −29,6 °C num jardim brasileiro é leitura corrompida. Umidade 0 % ao ar livre não existe (é o 0/0 da falha).
AIR_TEMP_MIN_C = -20.0
AIR_TEMP_MAX_C = 70.0
# Solo: ADC no teto/chão = sensor fora da terra, saturado ou cabo solto (limites do `soil_fault` da fw 5.32.2+).
SOIL_RAW_MIN_VALID = 100
SOIL_RAW_MAX_VALID = 4080

# --- limites de proteção ---
DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIN_VALID_TS = 1704067200        # 2024-01-01T00:00:00Z: relógio da estação antes disso = relógio errado
MAX_FUTURE_S = 86400             # leitura mais de 1 dia no futuro = relógio errado
MAX_QUERY_PAGES = 60             # ~60 MB de leitura bruta por dia, muito acima do real (~4 MB a 30 s)
MAX_RUNS_BEFORE_FULL_DAY = 4     # trechos separados demais no mesmo dia: recalcula o dia inteiro
MAX_SLOTS_BEFORE_FULL_DAY = 24
MAX_PUT_RETRIES = 4
BACKFILL_MAX_DAYS = 800
BACKFILL_SAFE_REMAINING_MS = 20000
STREAM_SAFE_REMAINING_MS = 8000

_BOTO_CONFIG = BotoConfig(connect_timeout=3, read_timeout=10, retries={"max_attempts": 4, "mode": "standard"})
ddb = boto3.client("dynamodb", region_name=AWS_REGION, config=_BOTO_CONFIG)


# =====================================================================================
# LOG ESTRUTURADO (JSON, uma linha por evento; nunca o conteúdo das leituras)
# =====================================================================================
def _log(level: str, event_name: str, **fields: Any) -> None:
    lvl = level.upper()
    if _LOG_RANK.get(lvl, 20) < _LOG_RANK.get(LOG_LEVEL, 20):
        return
    payload = {
        "level": lvl,
        "component": "TelemetryRollup",
        "fw_backend": VERSAO,
        "event_name": event_name,
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        **{k: v for k, v in fields.items() if v is not None},
    }
    print(json.dumps(payload, ensure_ascii=False, default=str))


# =====================================================================================
# TEMPO: dia UTC, intervalo de 15 min
# =====================================================================================
def day_of_ts(ts: int) -> str:
    """Dia UTC (AAAA-MM-DD) de uma época em segundos."""
    return datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%Y-%m-%d")


def day_start_ts(day: str) -> int:
    """Época (s) da meia-noite UTC do dia AAAA-MM-DD. Levanta ValueError se o dia não existir."""
    if not isinstance(day, str) or not DAY_RE.fullmatch(day):
        raise ValueError("dia inválido")
    d = datetime.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
    return int(d.timestamp())


def slot_of_ts(ts: int) -> int:
    """Índice (0..95) do intervalo de 15 min dentro do dia UTC."""
    return (int(ts) % DAY_S) // RES_S


def bucket_key(day: str) -> str:
    return BUCKET_PREFIX + day


def is_valid_ts(ts: Any, now_epoch: int) -> bool:
    return isinstance(ts, int) and not isinstance(ts, bool) and MIN_VALID_TS <= ts <= now_epoch + MAX_FUTURE_S


# =====================================================================================
# LEITURA BRUTA -> valores válidos (mesmas regras do site: telemetry.schema.ts)
# =====================================================================================
def _num(val: Any) -> Optional[float]:
    """Número finito ou None. Aceita o formato do DynamoDB ({"N": "1.5"}, {"S": "1.5"}) e valores comuns."""
    if isinstance(val, dict):
        if "N" in val:
            val = val["N"]
        elif "S" in val:
            val = val["S"]
        else:
            return None
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _flag(val: Any, default: bool) -> bool:
    """Booleano tolerante (BOOL, número ou texto), como o `parseBoolWithDefault` do site."""
    if isinstance(val, dict):
        if "BOOL" in val:
            return bool(val["BOOL"])
        if "N" in val:
            val = val["N"]
        elif "S" in val:
            val = val["S"]
        else:
            return default
    if isinstance(val, bool):
        return val
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return val != 0
    txt = str(val).strip().lower()
    if txt in ("true", "1", "yes", "on"):
        return True
    if txt in ("false", "0", "no", "off"):
        return False
    return default


def _map(val: Any) -> Dict[str, Any]:
    """Mapa do DynamoDB ({"M": {...}}) ou dicionário comum; qualquer outra coisa vira {}."""
    if isinstance(val, dict):
        inner = val.get("M")
        if isinstance(inner, dict):
            return inner
        if "M" not in val and not any(k in val for k in ("N", "S", "BOOL", "NULL", "L", "B")):
            return val
    return {}


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


# >>> QUARENTENA DE DADOS (DATA-QUAL-02, 21/12/2026) — bloco IDÊNTICO na TelemetryRollup e na GetTelemetry
# (o teste backend/tests/test_quarentena_dados.py compara os dois). Períodos em que a leitura NÃO era o clima do
# jardim (sensor do ar com defeito, teste com ar quente, geladeira). Escolha do titular: quarentena, não apagar: a
# leitura bruta fica guardada; os sensores marcados saem dos resumos e dos pontos resumidos (gráficos, médias,
# mínimas e máximas). Mudar = PR (o titular aprova cada período no diff) + deploy das duas funções + BACKFILL do
# infra 6. Início e fim em UTC com "Z" (o fim não entra). Grupos: ar (temperatura + umidade do AHT), temp_ar,
# umidade_ar, pressao, solo, chuva, luz, uv ou tudo. Configuração errada derruba a importação de propósito (o deploy
# testa e volta sozinho).
QUARENTENA_GRUPOS = {
    "ar": ("air_temp", "air_humidity"),
    "temp_ar": ("air_temp",),
    "umidade_ar": ("air_humidity",),
    "pressao": ("pressure_hpa",),
    "solo": ("soil_moisture",),
    "chuva": ("rain_pct",),
    "luz": ("light_level",),
    "uv": ("uv_index",),
}
QUARENTENA_GRUPOS["tudo"] = tuple(c for g in ("ar", "pressao", "solo", "chuva", "luz", "uv") for c in QUARENTENA_GRUPOS[g])

# (inicio UTC, fim UTC exclusivo, grupos, motivo). Períodos do raio-X dos resumos de 21/12/2026 18:30:06Z
# (tools/aws/raio_x_resumos.py, relatório sha256 f5182be6…dd93c, 113 dias de 06/03 a 21/12) e, os dois marcados
# "24/12", do raio-X v2 de 24/12/2026 04:41:42Z (relatório sha256 f9bc7a86…3149bc, 116 dias; TB-62).
QUARENTENA_TEXTO: Tuple[Tuple[str, str, Tuple[str, ...], str], ...] = (
    ("2026-03-06T00:00:00Z", "2026-12-09T00:00:00Z", ("umidade_ar",),
     "sensor de ar antigo com defeito: umidade presa perto de 100 % (48 dias com mais da metade do dia >= 98 %; "
     "100 % o dia inteiro em 07-11/11); trocado pelo AHT20+BMP280 em 08/12 (pressão aparece nesse dia)"),
    ("2026-07-03T00:00:00Z", "2026-07-04T00:00:00Z", ("ar",),
     "teste na geladeira: mínima 3,9 °C e média do dia 9,3 °C (abaixo de 5 °C das 08:30 às 11:45Z)"),
    ("2026-11-05T08:15:00Z", "2026-11-05T09:15:00Z", ("ar",),
     "24/12: teste do titular (geladeira ou soprador; Porto Alegre não chega a esse frio): −16,4 °C às 08:15Z, ainda "
     "10,7 e 11,1 °C nos 30 min seguintes, mais 15 min para o sensor voltar; o −29,6 °C do mesmo intervalo a faixa "
     "física já tirava"),
    ("2026-11-05T15:30:00Z", "2026-11-05T16:45:00Z", ("ar",),
     "teste com ar quente: máxima 52,6 °C das 15:30 às 16:15Z, mais 30 min para o sensor esfriar"),
    ("2026-11-24T03:45:00Z", "2026-11-24T04:00:00Z", ("ar",),
     "leitura corrompida (149,8 °C e 1 %) sem CRC do AHT (FW-AHT-ZERO-01): o intervalo inteiro sai"),
    ("2026-12-09T18:15:00Z", "2026-12-09T20:15:00Z", ("ar",),
     "24/12: teste do titular com o sensor novo (soprador térmico): 39,0 a 42,3 °C das 18:30 às 19:30Z, leituras "
     "0,0 °C/0 % às 18:15-18:45Z (FW-AHT-ZERO-01) e mais 30 min para o sensor esfriar"),
)


def _quarentena_epoch(txt: str) -> int:
    if not isinstance(txt, str) or not txt.endswith("Z"):
        raise ValueError(f"data sem 'Z' (UTC): {txt!r}")
    return int(datetime.datetime.fromisoformat(txt[:-1] + "+00:00").timestamp())


def quarentena_compilar(janelas: Iterable[Tuple[str, str, Tuple[str, ...], str]]) -> Tuple[Tuple[int, int, FrozenSet[str]], ...]:
    out = []
    for ini, fim, grupos, motivo in janelas:
        a, b = _quarentena_epoch(ini), _quarentena_epoch(fim)
        if b <= a:
            raise ValueError(f"janela com fim antes do início: {ini} .. {fim}")
        if not grupos or any(g not in QUARENTENA_GRUPOS for g in grupos):
            raise ValueError(f"grupo desconhecido em {ini} .. {fim}: {grupos}")
        if not isinstance(motivo, str) or len(motivo.strip()) < 5:
            raise ValueError(f"janela sem motivo: {ini} .. {fim}")
        out.append((a, b, frozenset(c for g in grupos for c in QUARENTENA_GRUPOS[g])))
    return tuple(sorted(out))


QUARENTENA_JANELAS = quarentena_compilar(QUARENTENA_TEXTO)


def campos_em_quarentena(ts) -> FrozenSet[str]:
    """Campos de `sensors` que não valem para uma leitura com este horário (epoch em segundos)."""
    if not QUARENTENA_JANELAS or ts is None:
        return frozenset()
    try:
        t = int(ts)
    except (TypeError, ValueError):
        return frozenset()
    fora = set()
    for a, b, campos in QUARENTENA_JANELAS:
        if a <= t < b:
            fora |= campos
    return frozenset(fora)
# <<< QUARENTENA DE DADOS


def air_plausible(temp: Optional[float], hum: Optional[float]) -> bool:
    """
    v5.1.0 (DATA-QUAL-01): temperatura e umidade vêm da MESMA leitura do AHT20; se uma é impossível, a
    leitura inteira está estragada. Falta de um dos dois também é leitura estragada (o firmware manda os dois).
    """
    if temp is None or hum is None:
        return False
    return AIR_TEMP_MIN_C <= temp <= AIR_TEMP_MAX_C and 0.0 < hum <= 100.0


def soil_raw_plausible(raw: Optional[float]) -> bool:
    """v5.1.0 (DATA-QUAL-01): sem `soil_raw` (firmware antigo) não há como julgar: vale a leitura."""
    return raw is None or SOIL_RAW_MIN_VALID <= raw <= SOIL_RAW_MAX_VALID


def extract_values(item: Dict[str, Any]) -> Dict[str, float]:
    """
    Valores VÁLIDOS de uma leitura bruta, com as mesmas regras do gráfico do site:
    solo fora quando `soil_fault` ou com o ADC no teto/chão; temperatura e umidade do ar fora quando
    `sys.aht_ok` é falso ou a leitura é fisicamente impossível (v5.1.0, DATA-QUAL-01);
    pressão só entre 300 e 1100 hPa; chuva pelo `rain_pct` (ou calculada do `rain_raw`).
    """
    sensors = _map(item.get("sensors"))
    sys_blk = _map(item.get("sys"))
    out: Dict[str, float] = {}

    soil_fault = _flag(sensors.get("soil_fault"), False) or _flag(sys_blk.get("soil_fault"), False)
    soil = _num(sensors.get("soil_moisture"))
    if soil is not None and not soil_fault and soil_raw_plausible(_num(sensors.get("soil_raw"))):
        out["soil_moisture"] = _clamp(soil, 0.0, 100.0)

    if _flag(sys_blk.get("aht_ok"), True):
        temp = _num(sensors.get("air_temp"))
        hum = _num(sensors.get("air_humidity"))
        if air_plausible(temp, hum):
            out["air_temp"] = temp  # type: ignore[assignment]
            out["air_humidity"] = hum  # type: ignore[assignment]

    pres = _num(sensors.get("pressure_hpa"))
    if pres is not None and PRESSURE_MIN_HPA <= pres <= PRESSURE_MAX_HPA:
        out["pressure_hpa"] = pres

    light = _num(sensors.get("light_level"))
    if light is not None:
        out["light_level"] = _clamp(light, 0.0, 100.0)

    rain = _num(sensors.get("rain_pct"))
    if rain is not None:
        out["rain_pct"] = _clamp(float(round(rain)), 0.0, 100.0)
    else:
        rain_raw = _num(sensors.get("rain_raw"))
        if rain_raw is not None:
            out["rain_pct"] = _clamp(float(math.trunc(((4095 - rain_raw) * 100) / (4095 - 1500))), 0.0, 100.0)

    uv = _num(sensors.get("uv_index"))
    if uv is not None:
        out["uv_index"] = max(0.0, uv)

    # v5.1.0 (DATA-QUAL-02): período em quarentena (teste com ar quente, sensor com defeito...).
    for campo in campos_em_quarentena(_num(item.get("timestamp"))):
        out.pop(campo, None)
    return out


# =====================================================================================
# RESUMO DE UM DIA (96 intervalos) — estrutura na memória e formato gravado
# =====================================================================================
def empty_payload() -> Dict[str, Any]:
    return {
        "v": ROLLUP_SCHEMA,
        "res": RES_S,
        "n": [0] * SLOTS_PER_DAY,
        "s": {
            name: {
                "n": [0] * SLOTS_PER_DAY,
                "avg": [None] * SLOTS_PER_DAY,
                "min": [None] * SLOTS_PER_DAY,
                "max": [None] * SLOTS_PER_DAY,
            }
            for name in SENSORS
        },
    }


def normalize_payload(payload: Any) -> Dict[str, Any]:
    """Devolve um resumo bem formado (listas de 96) a partir do que foi lido; lixo vira resumo vazio."""
    base = empty_payload()
    if not isinstance(payload, dict) or payload.get("v") != ROLLUP_SCHEMA or payload.get("res") != RES_S:
        return base
    n = payload.get("n")
    if isinstance(n, list) and len(n) == SLOTS_PER_DAY:
        base["n"] = [int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 else 0 for x in n]
    sensors = payload.get("s")
    if isinstance(sensors, dict):
        for name in SENSORS:
            blk = sensors.get(name)
            if not isinstance(blk, dict):
                continue
            ok = all(isinstance(blk.get(k), list) and len(blk[k]) == SLOTS_PER_DAY for k in ("n", "avg", "min", "max"))
            if not ok:
                continue
            for i in range(SLOTS_PER_DAY):
                cnt = blk["n"][i]
                vals = (blk["avg"][i], blk["min"][i], blk["max"][i])
                if (
                    isinstance(cnt, (int, float)) and not isinstance(cnt, bool) and cnt > 0
                    and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in vals)
                ):
                    base["s"][name]["n"][i] = int(cnt)
                    base["s"][name]["avg"][i] = float(vals[0])
                    base["s"][name]["min"][i] = float(vals[1])
                    base["s"][name]["max"][i] = float(vals[2])
    return base


def clear_slot(payload: Dict[str, Any], slot: int) -> None:
    payload["n"][slot] = 0
    for name in SENSORS:
        blk = payload["s"][name]
        blk["n"][slot] = 0
        blk["avg"][slot] = None
        blk["min"][slot] = None
        blk["max"][slot] = None


def aggregate_into(payload: Dict[str, Any], slots: Iterable[int], raw_items: Iterable[Dict[str, Any]],
                   day_start: int) -> int:
    """
    Zera os `slots` pedidos e os recalcula com as leituras brutas dadas (as que caem fora do dia ou fora
    dos `slots` são ignoradas). Devolve quantas leituras entraram.
    """
    wanted = set(int(s) for s in slots)
    acc: Dict[int, Dict[str, List[float]]] = {}
    counts: Dict[int, int] = {}
    used = 0
    for item in raw_items:
        ts_f = _num(item.get("timestamp"))
        if ts_f is None:
            continue
        ts = int(ts_f)
        if ts < day_start or ts >= day_start + DAY_S:
            continue
        slot = (ts - day_start) // RES_S
        if slot not in wanted:
            continue
        used += 1
        counts[slot] = counts.get(slot, 0) + 1
        per = acc.setdefault(slot, {})
        for name, value in extract_values(item).items():
            st = per.get(name)
            if st is None:
                per[name] = [1.0, value, value, value]      # n, soma, mín, máx
            else:
                st[0] += 1.0
                st[1] += value
                if value < st[2]:
                    st[2] = value
                if value > st[3]:
                    st[3] = value
    for slot in wanted:
        clear_slot(payload, slot)
        cnt = counts.get(slot, 0)
        if cnt <= 0:
            continue
        payload["n"][slot] = cnt
        for name, st in acc.get(slot, {}).items():
            blk = payload["s"][name]
            blk["n"][slot] = int(st[0])
            blk["avg"][slot] = round(st[1] / st[0], 2)
            blk["min"][slot] = round(st[2], 2)
            blk["max"][slot] = round(st[3], 2)
    return used


def day_summary(payload: Dict[str, Any]) -> Dict[str, Dict[str, float]]:
    """Resumo do dia inteiro por sensor (legível no console do DynamoDB): n, média ponderada, mín, máx."""
    out: Dict[str, Dict[str, float]] = {}
    for name in SENSORS:
        blk = payload["s"][name]
        total_n = 0
        total_sum = 0.0
        lo: Optional[float] = None
        hi: Optional[float] = None
        for i in range(SLOTS_PER_DAY):
            cnt = blk["n"][i]
            if cnt <= 0 or blk["avg"][i] is None:
                continue
            total_n += cnt
            total_sum += blk["avg"][i] * cnt
            lo = blk["min"][i] if lo is None or blk["min"][i] < lo else lo
            hi = blk["max"][i] if hi is None or blk["max"][i] > hi else hi
        if total_n > 0 and lo is not None and hi is not None:
            out[name] = {"n": total_n, "avg": round(total_sum / total_n, 2), "min": lo, "max": hi}
    return out


def encode_payload(payload: Dict[str, Any]) -> bytes:
    """JSON compacto + zlib: ~12 KB viram ~3 KB (menos escrita, menos leitura e resposta mais rápida)."""
    return zlib.compress(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8"), 6)


def decode_payload(blob: Any) -> Dict[str, Any]:
    try:
        raw = bytes(blob) if not isinstance(blob, (bytes, bytearray)) else blob
        return normalize_payload(json.loads(zlib.decompress(raw).decode("utf-8")))
    except Exception:
        return empty_payload()


def _num_attr(value: float) -> Dict[str, str]:
    if float(value).is_integer():
        return {"N": str(int(value))}
    return {"N": repr(round(float(value), 2))}


def build_item(device_id: str, day: str, payload: Dict[str, Any], rev: int, now_epoch: int) -> Dict[str, Any]:
    summary = day_summary(payload)
    return {
        "device_id": {"S": device_id},
        "bucket": {"S": bucket_key(day)},
        "day": {"S": day},
        "schema": {"N": str(ROLLUP_SCHEMA)},
        "res_s": {"N": str(RES_S)},
        "rev": {"N": str(int(rev))},
        "updated_at": {"N": str(int(now_epoch))},
        "raw_count": {"N": str(int(sum(payload["n"])))},
        "slots_with_data": {"N": str(sum(1 for c in payload["n"] if c > 0))},
        "day_summary": {
            "M": {
                name: {"M": {k: _num_attr(v) for k, v in stats.items()}}
                for name, stats in summary.items()
            }
        },
        "slots_z": {"B": encode_payload(payload)},
    }


# =====================================================================================
# DYNAMODB: leitura bruta por faixa de tempo, leitura e gravação do resumo
# =====================================================================================
def query_raw(device_id: str, ts_from: int, ts_to: int) -> List[Dict[str, Any]]:
    """Leituras brutas com `ts_from <= timestamp <= ts_to` (só horário, sensores e as 2 marcas de falha)."""
    items: List[Dict[str, Any]] = []
    params: Dict[str, Any] = {
        "TableName": RAW_TABLE,
        "KeyConditionExpression": "#d = :d AND #t BETWEEN :a AND :b",
        "ProjectionExpression": "#t, #s, #y.aht_ok, #y.soil_fault",
        "ExpressionAttributeNames": {"#d": "device_id", "#t": "timestamp", "#s": "sensors", "#y": "sys"},
        "ExpressionAttributeValues": {
            ":d": {"S": device_id},
            ":a": {"N": str(int(ts_from))},
            ":b": {"N": str(int(ts_to))},
        },
    }
    pages = 0
    while True:
        resp = ddb.query(**params)
        pages += 1
        items.extend(resp.get("Items") or [])
        lek = resp.get("LastEvaluatedKey")
        if not lek:
            break
        if pages >= MAX_QUERY_PAGES:
            raise RuntimeError("leitura bruta maior que o limite de páginas")
        params["ExclusiveStartKey"] = lek
    return items


def load_rollup(device_id: str, day: str) -> Tuple[Dict[str, Any], int]:
    """Resumo gravado do dia e o `rev` dele (0 = ainda não existe)."""
    resp = ddb.get_item(
        TableName=ROLLUP_TABLE,
        Key={"device_id": {"S": device_id}, "bucket": {"S": bucket_key(day)}},
        ConsistentRead=True,
    )
    item = resp.get("Item")
    if not item:
        return empty_payload(), 0
    rev = int(_num(item.get("rev")) or 0)
    blob = (item.get("slots_z") or {}).get("B")
    return (decode_payload(blob) if blob is not None else empty_payload()), rev


def put_rollup(device_id: str, day: str, payload: Dict[str, Any], prev_rev: int, now_epoch: int) -> bool:
    """Grava o resumo só se ninguém gravou desde a leitura (`rev` igual). False = perdeu a corrida."""
    item = build_item(device_id, day, payload, prev_rev + 1, now_epoch)
    try:
        if prev_rev <= 0:
            ddb.put_item(TableName=ROLLUP_TABLE, Item=item, ConditionExpression="attribute_not_exists(#r)",
                         ExpressionAttributeNames={"#r": "rev"})
        else:
            ddb.put_item(TableName=ROLLUP_TABLE, Item=item, ConditionExpression="#r = :r",
                         ExpressionAttributeNames={"#r": "rev"},
                         ExpressionAttributeValues={":r": {"N": str(int(prev_rev))}})
        return True
    except ClientError as err:
        if err.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def _runs(slots: List[int]) -> List[Tuple[int, int]]:
    """Agrupa índices em trechos contínuos: [3,4,5,9] -> [(3,5),(9,9)]."""
    out: List[Tuple[int, int]] = []
    for s in sorted(set(slots)):
        if out and s == out[-1][1] + 1:
            out[-1] = (out[-1][0], s)
        else:
            out.append((s, s))
    return out


def recompute(device_id: str, day: str, slots: Optional[Iterable[int]], now_epoch: int) -> Dict[str, int]:
    """
    Recalcula os `slots` do dia (None = o dia inteiro) a partir da leitura bruta e grava com trava otimista.
    Idempotente: rodar de novo com os mesmos dados grava o mesmo conteúdo.
    """
    start = day_start_ts(day)
    wanted = sorted(set(range(SLOTS_PER_DAY) if slots is None else (int(s) for s in slots)))
    wanted = [s for s in wanted if 0 <= s < SLOTS_PER_DAY]
    if not wanted:
        return {"raw": 0, "slots": 0, "queries": 0}
    runs = _runs(wanted)
    if len(runs) > MAX_RUNS_BEFORE_FULL_DAY or len(wanted) > MAX_SLOTS_BEFORE_FULL_DAY:
        wanted = list(range(SLOTS_PER_DAY))
        runs = [(0, SLOTS_PER_DAY - 1)]

    raw: List[Dict[str, Any]] = []
    for first, last in runs:
        raw.extend(query_raw(device_id, start + first * RES_S, start + (last + 1) * RES_S - 1))

    for _attempt in range(MAX_PUT_RETRIES):
        payload, rev = load_rollup(device_id, day)
        used = aggregate_into(payload, wanted, raw, start)
        if rev == 0 and used == 0:
            # dia sem nenhuma leitura e sem resumo gravado: não cria item vazio (preenchimento de períodos
            # em que a estação ficou desligada). Dia que JÁ tem resumo é regravado mesmo vazio (apagaram a leitura).
            return {"raw": 0, "slots": len(wanted), "queries": len(runs)}
        if put_rollup(device_id, day, payload, rev, now_epoch):
            return {"raw": used, "slots": len(wanted), "queries": len(runs)}
    raise RuntimeError("resumo disputado por outra execução (trava otimista esgotada)")


# =====================================================================================
# GATILHO 1: DynamoDB Streams (chaves das leituras gravadas)
# =====================================================================================
def affected_from_records(records: Iterable[Any], now_epoch: int) -> Tuple[Dict[Tuple[str, str], set], int]:
    """(estação, dia) -> intervalos tocados; e quantos registros foram descartados por chave inválida."""
    affected: Dict[Tuple[str, str], set] = {}
    skipped = 0
    for rec in records:
        try:
            keys = rec["dynamodb"]["Keys"]
            device_id = keys["device_id"]["S"]
            ts = int(float(keys["timestamp"]["N"]))
        except Exception:
            skipped += 1
            continue
        if not isinstance(device_id, str) or not DEVICE_ID_RE.fullmatch(device_id) or not is_valid_ts(ts, now_epoch):
            skipped += 1
            continue
        affected.setdefault((device_id, day_of_ts(ts)), set()).add(slot_of_ts(ts))
    return affected, skipped


def _remaining_ms(context: Any) -> Optional[int]:
    try:
        return int(context.get_remaining_time_in_millis())
    except Exception:
        return None


def handle_stream(records: List[Any], context: Any) -> Dict[str, Any]:
    now_epoch = int(time.time())
    affected, skipped = affected_from_records(records, now_epoch)
    done = 0
    raw_total = 0
    failures = 0
    for (device_id, day), slots in sorted(affected.items()):
        rem = _remaining_ms(context)
        if rem is not None and rem < STREAM_SAFE_REMAINING_MS:
            # Sem tempo: falha de propósito para o lote voltar (recalcular de novo é inofensivo).
            failures += 1
            _log("WARN", "rollup_stream_time_budget_exhausted", pending=len(affected) - done)
            break
        try:
            res = recompute(device_id, day, slots, now_epoch)
            done += 1
            raw_total += res["raw"]
        except Exception as err:
            failures += 1
            _log("ERROR", "rollup_recompute_failed", device_id=device_id, day=day, error=type(err).__name__)
    _log("INFO", "rollup_stream_batch", records=len(records), skipped_bad_key=skipped or None,
         days=len(affected), days_done=done, raw_items=raw_total, failures=failures or None)
    if failures:
        # A Lambda devolve erro e o DynamoDB Streams reentrega o lote (limites no mapeamento do gatilho).
        raise RuntimeError("rollup_batch_failed")
    return {"ok": True, "days": done, "raw_items": raw_total, "skipped": skipped}


# =====================================================================================
# GATILHO 2: chamada manual (backfill / verify)
# =====================================================================================
def _parse_manual(event: Dict[str, Any]) -> Tuple[str, str, str]:
    device_id = event.get("device_id")
    if not isinstance(device_id, str) or not DEVICE_ID_RE.fullmatch(device_id.strip()):
        raise ValueError("device_id inválido")
    from_day = event.get("from_day") or event.get("day")
    to_day = event.get("to_day") or from_day
    start = day_start_ts(from_day)
    end = day_start_ts(to_day)
    if end < start:
        raise ValueError("to_day antes de from_day")
    if start < MIN_VALID_TS - DAY_S or (end - start) // DAY_S + 1 > BACKFILL_MAX_DAYS:
        raise ValueError("intervalo de dias fora do permitido")
    return device_id.strip(), from_day, to_day


def handle_backfill(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    device_id, from_day, to_day = _parse_manual(event)
    now_epoch = int(time.time())
    cur = day_start_ts(from_day)
    end = day_start_ts(to_day)
    days_done = 0
    raw_total = 0
    days_with_data = 0
    while cur <= end:
        rem = _remaining_ms(context)
        if rem is not None and rem < BACKFILL_SAFE_REMAINING_MS:
            break
        res = recompute(device_id, day_of_ts(cur), None, now_epoch)
        days_done += 1
        raw_total += res["raw"]
        days_with_data += 1 if res["raw"] > 0 else 0
        cur += DAY_S
    finished = cur > end
    _log("INFO", "rollup_backfill", device_id=device_id, from_day=from_day, to_day=to_day, days_done=days_done,
         days_with_data=days_with_data, raw_items=raw_total, done=finished)
    return {
        "ok": True,
        "mode": "backfill",
        "done": finished,
        "next_day": None if finished else day_of_ts(cur),
        "days_done": days_done,
        "days_with_data": days_with_data,
        "raw_items": raw_total,
    }


def _edge_ts(device_id: str, now_epoch: int, oldest: bool) -> Optional[int]:
    """Horário da leitura mais antiga (ou mais nova) com relógio válido; None se a estação não tem leituras."""
    resp = ddb.query(
        TableName=RAW_TABLE,
        KeyConditionExpression="#d = :d AND #t BETWEEN :a AND :b",
        ProjectionExpression="#t",
        ExpressionAttributeNames={"#d": "device_id", "#t": "timestamp"},
        ExpressionAttributeValues={
            ":d": {"S": device_id},
            ":a": {"N": str(MIN_VALID_TS)},
            ":b": {"N": str(int(now_epoch) + MAX_FUTURE_S)},
        },
        ScanIndexForward=bool(oldest),
        Limit=1,
    )
    items = resp.get("Items") or []
    ts = _num(items[0].get("timestamp")) if items else None
    return int(ts) if ts is not None else None


def handle_bounds(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Só leitura: primeiro e último dia (UTC) com leitura da estação. O preenchimento do histórico usa isto."""
    device_id = event.get("device_id")
    if not isinstance(device_id, str) or not DEVICE_ID_RE.fullmatch(device_id.strip()):
        raise ValueError("device_id inválido")
    device_id = device_id.strip()
    now_epoch = int(time.time())
    first = _edge_ts(device_id, now_epoch, True)
    last = _edge_ts(device_id, now_epoch, False) if first is not None else None
    _log("INFO", "rollup_bounds", device_id=device_id, has_data=first is not None)
    return {
        "ok": True,
        "mode": "bounds",
        "has_data": first is not None,
        "first_day": day_of_ts(first) if first is not None else None,
        "last_day": day_of_ts(last) if last is not None else None,
    }


def handle_verify(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Só leitura: recalcula o dia na memória e compara com o que está gravado."""
    device_id, day, _ = _parse_manual(event)
    start = day_start_ts(day)
    fresh = empty_payload()
    used = aggregate_into(fresh, range(SLOTS_PER_DAY), query_raw(device_id, start, start + DAY_S - 1), start)
    stored, rev = load_rollup(device_id, day)
    diff_slots = [
        i for i in range(SLOTS_PER_DAY)
        if fresh["n"][i] != stored["n"][i]
        or any(
            fresh["s"][name][k][i] != stored["s"][name][k][i]
            for name in SENSORS for k in ("n", "avg", "min", "max")
        )
    ]
    _log("INFO", "rollup_verify", device_id=device_id, day=day, raw_items=used, rev=rev, diff_slots=len(diff_slots))
    return {
        "ok": True,
        "mode": "verify",
        "day": day,
        "equal": not diff_slots,
        "raw_items": used,
        "stored_raw_count": int(sum(stored["n"])),
        "rev": rev,
        "diff_slots": diff_slots[:SLOTS_PER_DAY],
        "day_summary": day_summary(fresh),
    }


# =====================================================================================
# HANDLER
# =====================================================================================
def lambda_handler(event: Any, context: Any) -> Dict[str, Any]:
    if not isinstance(event, dict):
        return {"ok": False, "ignored": True}

    mode = event.get("agrosmart_rollup")
    if mode in ("backfill", "verify", "bounds"):
        try:
            if mode == "bounds":
                return handle_bounds(event, context)
            return handle_backfill(event, context) if mode == "backfill" else handle_verify(event, context)
        except ValueError as err:
            _log("WARN", "rollup_manual_rejected", mode=mode, error=str(err))
            return {"ok": False, "error": str(err)}

    records = event.get("Records")
    if isinstance(records, list):
        stream_records = [r for r in records if isinstance(r, dict) and r.get("eventSource") == "aws:dynamodb"]
        if stream_records:
            return handle_stream(stream_records, context)

    return {"ok": False, "ignored": True}
