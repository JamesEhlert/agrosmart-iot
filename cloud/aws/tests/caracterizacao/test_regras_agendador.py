"""Regras de negócio do agendador (Scheduler_Logic) provadas por teste (TA-04, repositório 1.12.0).

Cada teste cita a regra de `docs/especificacao/regras-de-negocio.md`. Reaproveita o Firestore falso,
o relógio fixo e o ambiente do ciclo dos testes de caracterização da v5.28.0: nada fala com a AWS,
com o Firebase, com a Open-Meteo ou com a estação.

Regras: RN-009 (comando sem confirmação), RN-022 (cadeia de decisão), RN-023 (telemetria recente e
fail-closed), RN-025 (limites do ciclo), RN-032 (Open-Meteo fora do ar), RN-062 (motivo no histórico).
"""
from __future__ import annotations

import datetime
import importlib.util
import sys
import time
import types
from typing import Any, Dict, List, Optional

import pytest

from test_scheduler_v5_28_0 import (  # noqa: E402  (o módulo instala os falsos ao ser importado)
    _install_stubs as _instala_falsos_do_agendador,
    SEG,
    UTC,
    _Ambiente,
    _FakeDb,
    _FakeResp,
    _MODULE_PATH,
    _schedule,
    _station,
    sched,
)

EST = "est-rn"
TICK = "2026-11-30T09:00:20"  # segunda-feira, 06:00 na estação (UTC−3)
AGORA = datetime.datetime.fromisoformat(TICK).replace(tzinfo=UTC)


@pytest.fixture(autouse=True)
def _limpa_caches():
    sched._tz_offsets_cache["offsets"] = None
    sched._tz_offsets_cache["expires_mono"] = 0.0
    sched._cycle_weather_cache.clear()
    sched._cycle_telemetry_cache.clear()
    yield
    sched._tz_offsets_cache["offsets"] = None
    sched._tz_offsets_cache["expires_mono"] = 0.0
    sched._cycle_weather_cache.clear()
    sched._cycle_telemetry_cache.clear()


# ---------------------------------------------------------------------------------------------
# Preparação do ciclo
# ---------------------------------------------------------------------------------------------
def _ciclo(monkeypatch: pytest.MonkeyPatch, *, state: Optional[Dict[str, Any]] = None,
           ota_status: Optional[Dict[str, Any]] = None, telemetria: Any = "ok",
           **settings: Any) -> tuple[_Ambiente, Dict[str, Any]]:
    docs = {**_station(EST, -3, **settings), **_schedule(EST, "agenda-rn", "06:00", [SEG])}
    dev = docs[f"devices/{EST}"]
    if state is not None:
        dev["state"] = state
    if ota_status is not None:
        dev["ota_status"] = ota_status
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    if telemetria != "ok":
        monkeypatch.setattr(sched, "get_latest_telemetry_snapshot",
                            lambda device_id, settings=None: (telemetria, 180))
    return amb, amb.tick(TICK)


def _ultimo_motivo(amb: _Ambiente) -> str:
    assert amb.history, "toda agenda que não disparou deixa um registro no histórico (RN-062)"
    args = amb.history[-1]["args"]
    assert args[2] == "skipped"
    return str(args[4])


def _ota_em_andamento() -> Dict[str, Any]:
    ep = int(AGORA.timestamp())
    return {"in_progress": True, "awaiting_reboot": False, "status": "downloading",
            "last_command_id": "ota-1", "started_epoch": ep - 30, "expires_epoch": ep + 600}


def _valvula_ocupada() -> Dict[str, Any]:
    return {"valve_open": True, "valve_pending": False, "valve_origin": "manual",
            "current_command_id": "man-outro1", "reservation_expires_epoch": 0,
            "valve_ends_at": AGORA + datetime.timedelta(minutes=5)}


# ---------------------------------------------------------------------------------------------
# RN-022 e RN-062 — cadeia de decisão, cada pulo com o motivo no histórico
# ---------------------------------------------------------------------------------------------
def test_rn022_base_tudo_certo_a_agenda_dispara(monkeypatch: pytest.MonkeyPatch) -> None:
    amb, body = _ciclo(monkeypatch)
    assert body["executed"] == 1 and body["skipped"] == 0
    assert amb.published_ids() == ["agenda-rn"]


@pytest.mark.parametrize(
    "caso, prepara, trecho",
    [
        ("ota", dict(ota_status=_ota_em_andamento()), "OTA"),
        ("valvula", dict(state=_valvula_ocupada()), "Válvula"),
        ("sem_telemetria", dict(telemetria=None), "Telemetria"),
        ("solo_com_falha", dict(telemetria={"soil_moisture": 20.0, "rain_detected": False, "soil_fault": True}), "falha elétrica"),
        ("chuva_agora", dict(telemetria={"soil_moisture": 20.0, "rain_detected": True, "soil_fault": False}), "chuva"),
        ("solo_umido", dict(telemetria={"soil_moisture": 75.0, "rain_detected": False, "soil_fault": False}), "75%"),
    ],
)
def test_rn022_rn062_cada_motivo_pula_e_fica_no_historico(monkeypatch: pytest.MonkeyPatch, caso: str,
                                                          prepara: Dict[str, Any], trecho: str) -> None:
    amb, body = _ciclo(monkeypatch, **prepara)
    assert body["executed"] == 0 and body["skipped"] == 1, caso
    assert amb.published == [], caso
    assert trecho in _ultimo_motivo(amb), caso


def test_rn022_ordem_ota_vem_antes_de_valvula_e_de_chuva(monkeypatch: pytest.MonkeyPatch) -> None:
    amb, _ = _ciclo(monkeypatch, ota_status=_ota_em_andamento(), state=_valvula_ocupada(),
                    telemetria={"soil_moisture": 20.0, "rain_detected": True, "soil_fault": True})
    assert "OTA" in _ultimo_motivo(amb)
    assert len(amb.history) == 1, "um pulo gera um registro, não um por motivo"


def test_rn022_ordem_valvula_vem_antes_da_telemetria(monkeypatch: pytest.MonkeyPatch) -> None:
    amb, _ = _ciclo(monkeypatch, state=_valvula_ocupada(), telemetria=None)
    assert "Válvula" in _ultimo_motivo(amb)


def test_rn022_ordem_falha_do_solo_vem_antes_da_chuva_e_do_solo_umido(monkeypatch: pytest.MonkeyPatch) -> None:
    amb, _ = _ciclo(monkeypatch, telemetria={"soil_moisture": 90.0, "rain_detected": True, "soil_fault": True})
    assert "falha elétrica" in _ultimo_motivo(amb)


def test_rn022_chuva_vem_antes_do_solo_umido(monkeypatch: pytest.MonkeyPatch) -> None:
    amb, _ = _ciclo(monkeypatch, telemetria={"soil_moisture": 90.0, "rain_detected": True, "soil_fault": False})
    assert "chuva" in _ultimo_motivo(amb)


# ---------------------------------------------------------------------------------------------
# RN-023 — telemetria recente e fail-closed (na dúvida, não irriga)
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "intervalo_ms, esperado",
    [(30_000, 180), (60_000, 240), (600_000, 1320), (1_800_000, 3720), (5_000, 180), (0, 180)],
)
def test_rn023_idade_maxima_max_180_e_2x_intervalo_mais_120(intervalo_ms: int, esperado: int) -> None:
    assert sched.compute_effective_telemetry_max_age_sec({"telemetry_interval_ms": intervalo_ms}) == esperado


def test_rn023_intervalo_da_propria_leitura_vale_mais_que_a_configuracao() -> None:
    assert sched.compute_effective_telemetry_max_age_sec({"telemetry_interval_ms": 30_000}, {"tele_int_ms": 600_000}) == 1320


class _Tabela:
    def __init__(self, item: Optional[Dict[str, Any]]) -> None:
        self.item = item

    def query(self, **kwargs: Any) -> Dict[str, Any]:
        return {"Items": [self.item] if self.item is not None else []}


def _leitura(idade_s: int, **sensores: Any) -> Dict[str, Any]:
    base = {"soil_moisture": 40, "rain_detected": False, "soil_fault": False}
    base.update(sensores)
    for k in [k for k, v in base.items() if v == "__fora__"]:
        del base[k]
    # o horário é montado em `_snapshot`, contra um relógio congelado: se fosse `time.time()` aqui, ele
    # seria lido na coleta dos testes, e o atraso até a execução mudaria a idade (ex.: −61 s → −60 s).
    return {"device_id": EST, "_idade_s": idade_s, "sensors": base, "sys": {"tele_int_ms": 30000}}


def _snapshot(monkeypatch: pytest.MonkeyPatch, item: Optional[Dict[str, Any]]):
    agora = 1_800_000_000
    monkeypatch.setattr(sched.time, "time", lambda: float(agora))
    if item is not None:
        item = dict(item)
        item["timestamp"] = agora - item.pop("_idade_s")
    monkeypatch.setattr(sched, "table", _Tabela(item))
    monkeypatch.setattr(sched, "Key", lambda nome: types.SimpleNamespace(eq=lambda valor: (nome, valor)))
    sched._cycle_telemetry_cache.clear()
    snap, _ = sched.get_latest_telemetry_snapshot(EST, {"telemetry_interval_ms": 30000})
    # o resultado só vai para o cache do ciclo quando a leitura foi avaliada pela regra; o caminho de
    # exceção não guarda. Assim um "None" por erro do teste não passa como "recusa pela regra".
    assert (EST, 30000) in sched._cycle_telemetry_cache, "a função caiu no caminho de erro, não na regra"
    return snap


def test_rn023_leitura_recente_e_completa_e_aceita(monkeypatch: pytest.MonkeyPatch) -> None:
    snap = _snapshot(monkeypatch, _leitura(60))
    assert snap is not None and snap["rain_detected"] is False and snap["soil_moisture"] == 40.0


@pytest.mark.parametrize(
    "caso, item",
    [
        ("velha_181s", _leitura(181)),
        ("futuro_61s", _leitura(-61)),
        ("sem_campo_de_chuva", _leitura(30, rain_detected="__fora__")),
        ("chuva_como_texto", _leitura(30, rain_detected="false")),
        ("sem_campo_de_falha_do_solo", _leitura(30, soil_fault="__fora__")),
        ("umidade_fora_de_0_100", _leitura(30, soil_moisture=140)),
        ("sem_leitura_nenhuma", None),
    ],
)
def test_rn023_na_duvida_nao_irriga(monkeypatch: pytest.MonkeyPatch, caso: str, item: Optional[Dict[str, Any]]) -> None:
    assert _snapshot(monkeypatch, item) is None, caso


def test_rn023_ate_60s_no_futuro_ainda_vale(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _snapshot(monkeypatch, _leitura(-59)) is not None


# ---------------------------------------------------------------------------------------------
# RN-025 — no máximo 50 agendas por minuto; para com folga antes do tempo-limite
# ---------------------------------------------------------------------------------------------
def test_rn025_padroes_50_por_ciclo_e_folga_de_2_5_s() -> None:
    assert sched.MAX_SCHEDULES_PER_TICK == 50
    assert sched.SAFE_REMAINING_TIME_MS == 2500


class _Contexto:
    def __init__(self, restante_ms: int) -> None:
        self.restante_ms = restante_ms

    def get_remaining_time_in_millis(self) -> int:
        return self.restante_ms


def test_rn025_tempo_curto_nao_comeca_nova_agenda() -> None:
    assert sched._has_enough_lambda_time(_Contexto(2000)) is False
    assert sched._has_enough_lambda_time(_Contexto(3000)) is True
    assert sched._has_enough_lambda_time(None) is True


def test_rn025_ciclo_sem_tempo_nao_dispara_nada(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-rn", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    monkeypatch.setattr(sched, "_utcnow", lambda: AGORA)
    monkeypatch.setattr(sched.time, "time", lambda: AGORA.timestamp())
    sched.lambda_handler({}, _Contexto(1000))
    assert amb.published == []


def test_rn025_mais_de_50_agendas_no_mesmo_minuto_processa_no_maximo_50(monkeypatch: pytest.MonkeyPatch) -> None:
    docs: Dict[str, Dict[str, Any]] = {}
    for i in range(55):
        dev = f"est-{i:02d}"
        docs.update(_station(dev, -3))
        docs.update(_schedule(dev, f"agenda-{i:02d}", "06:00", [SEG]))
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    body = amb.tick(TICK)
    assert body["executed"] + body["skipped"] <= 50
    assert len(amb.published) <= 50


# ---------------------------------------------------------------------------------------------
# RN-032 — Open-Meteo fora do ar: 1 nova tentativa de 5 s; se falhar, a agenda segue
# ---------------------------------------------------------------------------------------------
def test_rn032_duas_falhas_seguidas_a_agenda_segue(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas: List[int] = []

    def cai(req: Any, timeout: int = 0):
        chamadas.append(timeout)
        raise OSError("sem rede")

    monkeypatch.setattr(sched.urllib.request, "urlopen", cai)
    monkeypatch.setattr(sched.time, "sleep", lambda s: None)
    pula, motivo = sched.check_rain_forecast(-20.0, -51.0, AGORA)
    assert pula is False and "prosseguindo" in motivo
    assert chamadas == [5, 5], "1 tentativa + 1 nova tentativa, 5 s cada"


def test_rn032_falha_e_depois_responde_usa_a_resposta(monkeypatch: pytest.MonkeyPatch) -> None:
    times = [f"2026-11-30T{h:02d}:00" for h in range(24)]
    probs = [95 if h == 10 else 0 for h in range(24)]
    respostas: List[Any] = [OSError("instável"), _FakeResp({"hourly": {"time": times, "precipitation_probability": probs}})]

    def urlopen(req: Any, timeout: int = 0):
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(sched.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(sched.time, "sleep", lambda s: None)
    pula, motivo = sched.check_rain_forecast(-20.0, -51.0, AGORA)
    assert pula is True and "95%" in motivo


def test_rn032_resposta_guardada_por_hora_e_coordenada(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas: List[str] = []
    times = [f"2026-11-30T{h:02d}:00" for h in range(24)]

    def urlopen(req: Any, timeout: int = 0):
        chamadas.append(req.full_url)
        return _FakeResp({"hourly": {"time": times, "precipitation_probability": [0] * 24}})

    monkeypatch.setattr(sched.urllib.request, "urlopen", urlopen)
    sched.check_rain_forecast(-20.0, -51.0, AGORA)
    sched.check_rain_forecast(-20.0, -51.0, AGORA + datetime.timedelta(minutes=20))
    assert len(chamadas) == 1, "mesma hora e mesma coordenada: 1 consulta só"
    sched.check_rain_forecast(-21.0, -51.0, AGORA)
    assert len(chamadas) == 2, "outra coordenada: nova consulta"


def test_rn032_falha_da_previsao_no_ciclo_nao_impede_a_rega(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sched.urllib.request, "urlopen", lambda req, timeout=0: (_ for _ in ()).throw(OSError("fora")))
    monkeypatch.setattr(sched.time, "sleep", lambda s: None)
    amb, body = _ciclo(monkeypatch, enable_weather_control=True, latitude=-20.0, longitude=-51.0)
    assert body["executed"] == 1
    assert amb.published_ids() == ["agenda-rn"]


# ---------------------------------------------------------------------------------------------
# RN-009 — comando nunca confirmado vira "sem confirmação" 150 s depois; varredura a cada 5 min
# ---------------------------------------------------------------------------------------------
def test_rn009_padroes_150_s_e_varredura_de_5_min() -> None:
    assert sched.UNACKED_COMMAND_GRACE_SEC == 150
    assert sched.UNACKED_SWEEP_EVERY_MIN == 5


def _cmd(**extra: Any) -> Dict[str, Any]:
    base = {"status": "pending", "action": "on", "origin": "manual", "created_epoch": 1_000}
    base.update(extra)
    return base


@pytest.mark.parametrize(
    "caso, cmd, esperado",
    [
        ("manual_pendente_antigo", _cmd(), True),
        ("desligar_tambem", _cmd(action="off"), True),
        ("ainda_dentro_do_prazo", _cmd(created_epoch=2_000), False),
        ("ja_confirmado", _cmd(status="done"), False),
        ("agenda_tem_regra_propria", _cmd(origin="schedule"), False),
        ("ajuste_nao_entra", _cmd(action="config"), False),
        ("ja_marcado", _cmd(confirmation_timeout_epoch=1_500), False),
        ("sem_data_de_criacao", _cmd(created_epoch=0), False),
    ],
)
def test_rn009_quem_vira_sem_confirmacao(caso: str, cmd: Dict[str, Any], esperado: bool) -> None:
    assert sched._is_unacked_manual_candidate(cmd, cutoff_epoch=1_500) is esperado, caso


def test_rn009_prazo_nunca_abaixo_de_60_s_mesmo_mal_configurado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNACKED_COMMAND_GRACE_SEC", "5")
    # Recarrega o agendador com os falsos DELE e devolve o sys.modules como estava: os testes da
    # SendCommand instalam outros falsos (boto3 sem `resource`) e a ordem de execução não importa.
    antes = dict(sys.modules)
    try:
        _instala_falsos_do_agendador()
        spec = importlib.util.spec_from_file_location("agrosmart_scheduler_rn009_env", _MODULE_PATH)
        assert spec is not None and spec.loader is not None
        outro = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(outro)
    finally:
        sys.modules.clear()
        sys.modules.update(antes)
    assert outro.UNACKED_COMMAND_GRACE_SEC >= 60
