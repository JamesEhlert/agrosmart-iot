"""
=====================================================================================
ARQUIVO: tests/caracterizacao/test_scheduler_v5_35_0.py
PROJETO: AgroSmart Precision System (AgroSmart Precision IoT V5)
DATA: 2026-12-24T05:10:00Z (UTC)
PROPÓSITO: Scheduler_Logic v5.35.0 (pacote 3e da auditoria das Lambdas de 23/12, teste TA-61):
           SCH-FUTURE-TS-01 (leitura com horário do futuro não esconde as boas),
           SCH-WEATHER-SHAPE-01 (resposta estranha do clima não cancela a rega),
           SCH-ITEM-NOHIST-01 parte a (erro interno fica no histórico na última tentativa),
           CMD-PUBFAIL-LOCK-01 (publicação recusada solta a reserva da válvula),
           CMD-RETRY-EXP-01 (reenvio só dentro da validade original) e
           CFG-INT-01 (variável de ambiente inválida não impede a função de carregar).
           Reaproveita o ambiente simulado da v5.28.0 (Firestore, IoT e telemetria falsos; sem rede
           e sem válvula). São as provas da auditoria, agora afirmando o comportamento certo.
=====================================================================================
"""
from __future__ import annotations

import datetime
import importlib.util
import sys
from typing import Any, Dict, List

import pytest

from test_regras_agendador import AGORA, EST, TICK, _ciclo, _limpa_caches  # noqa: F401 (fixture autouse)
from test_scheduler_v5_28_0 import (
    SEG,
    _Ambiente,
    _FakeDb,
    _FakeResp,
    _MODULE_PATH,
    _install_stubs,
    _schedule,
    _station,
    sched,
)

AGORA_EP = int(AGORA.timestamp())
TICK_TOLERANCIA = "2026-11-30T09:01:10"   # 06:01 na estação: o minuto de tolerância da agenda das 06:00
LEITURA_REAL = sched.get_latest_telemetry_snapshot


# ------------------------------- falsos do DynamoDB -------------------------------
class _Cond:
    """Condição de chave do boto3 em miniatura: `Key(a).eq(x) & Key(b).lte(y)`."""

    def __init__(self, termos: List[tuple]) -> None:
        self.termos = termos

    def __and__(self, outra: "_Cond") -> "_Cond":
        return _Cond(self.termos + outra.termos)


class _Key:
    def __init__(self, nome: str) -> None:
        self.nome = nome

    def eq(self, v: Any) -> _Cond:
        return _Cond([("eq", self.nome, v)])

    def lte(self, v: Any) -> _Cond:
        return _Cond([("lte", self.nome, v)])


class _Tabela:
    """Devolve as leituras da mais nova para a mais velha, respeitando a condição da consulta."""

    def __init__(self, items: List[Dict[str, Any]], falha_com_limite: bool = False) -> None:
        self.items = items
        self.falha_com_limite = falha_com_limite
        self.consultas: List[List[tuple]] = []

    def query(self, **kw: Any) -> Dict[str, Any]:
        termos = kw["KeyConditionExpression"].termos
        self.consultas.append(termos)
        if self.falha_com_limite and any(op == "lte" for op, _, _ in termos):
            raise RuntimeError("ValidationException simulada")
        itens = list(self.items)
        for op, nome, valor in termos:
            if op == "eq":
                itens = [i for i in itens if i[nome] == valor]
            elif op == "lte":
                itens = [i for i in itens if i[nome] <= valor]
        itens.sort(key=lambda i: -i["timestamp"])
        assert kw.get("ScanIndexForward") is False
        return {"Items": itens[: kw.get("Limit", 50)]}


def _leitura(ts: int, solo: float = 20.0) -> Dict[str, Any]:
    return {"device_id": EST, "timestamp": ts,
            "sensors": {"soil_moisture": solo, "rain_detected": False, "soil_fault": False},
            "sys": {"tele_int_ms": 30000}}


def _com_tabela(monkeypatch: pytest.MonkeyPatch, tabela: _Tabela) -> None:
    monkeypatch.setattr(sched.time, "time", lambda: float(AGORA_EP))
    monkeypatch.setattr(sched, "table", tabela)
    monkeypatch.setattr(sched, "Key", _Key)
    sched._cycle_telemetry_cache.clear()


def _eventos(amb: _Ambiente, nome: str) -> List[Dict[str, Any]]:
    return [linha for linha in amb.logs if linha.get("event_name") == nome]


# ================================ SCH-FUTURE-TS-01 ================================
def test_leitura_com_horario_do_futuro_nao_esconde_as_boas(monkeypatch: pytest.MonkeyPatch) -> None:
    tabela = _Tabela([_leitura(AGORA_EP - 20), _leitura(AGORA_EP - 50), _leitura(AGORA_EP + 7200)])
    _com_tabela(monkeypatch, tabela)
    snap, _ = sched.get_latest_telemetry_snapshot(EST, {"telemetry_interval_ms": 30000})
    assert snap is not None and snap["age_sec"] == 20, "antes da 5.35.0: None (a leitura de +2 h era a 'mais recente')"
    assert ("lte", "timestamp", AGORA_EP + sched.MAX_FUTURE_CLOCK_SKEW_SEC) in tabela.consultas[0]
    assert len(tabela.consultas) == 1


def test_relogio_um_pouco_adiantado_continua_aceito(monkeypatch: pytest.MonkeyPatch) -> None:
    _com_tabela(monkeypatch, _Tabela([_leitura(AGORA_EP + 30), _leitura(AGORA_EP - 30)]))
    snap, _ = sched.get_latest_telemetry_snapshot(EST, {"telemetry_interval_ms": 30000})
    assert snap is not None and snap["age_sec"] == -30


def test_so_leitura_do_futuro_continua_pulando_por_seguranca(monkeypatch: pytest.MonkeyPatch) -> None:
    _com_tabela(monkeypatch, _Tabela([_leitura(AGORA_EP + 7200)]))
    snap, _ = sched.get_latest_telemetry_snapshot(EST, {"telemetry_interval_ms": 30000})
    assert snap is None


def test_consulta_com_limite_que_falha_volta_para_a_antiga(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    tabela = _Tabela([_leitura(AGORA_EP - 20)], falha_com_limite=True)
    _com_tabela(monkeypatch, tabela)
    snap, _ = sched.get_latest_telemetry_snapshot(EST, {"telemetry_interval_ms": 30000})
    assert snap is not None and snap["age_sec"] == 20
    assert len(tabela.consultas) == 2 and all(op != "lte" for op, _, _ in tabela.consultas[1])
    assert "telemetry_bounded_query_failed" in capsys.readouterr().out


def test_ciclo_inteiro_rega_mesmo_com_uma_leitura_do_futuro(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-rn", "06:00", [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    monkeypatch.setattr(sched, "get_latest_telemetry_snapshot", LEITURA_REAL)
    monkeypatch.setattr(sched, "table", _Tabela([_leitura(AGORA_EP - 20), _leitura(AGORA_EP + 7200)]))
    monkeypatch.setattr(sched, "Key", _Key)
    body = amb.tick(TICK)
    assert (body["executed"], body["skipped"], body["errors"]) == (1, 0, 0)
    assert len(amb.published) == 1


# ================================ SCH-WEATHER-SHAPE-01 ================================
@pytest.mark.parametrize("resposta", [
    {"hourly": ["x"]},
    {"hourly": {"time": [], "precipitation_probability": ["alta", "alta", "alta"]}},
    {"hourly": {"time": ["2026-11-30T09:00"], "precipitation_probability": [{"v": 1}]}},
    {"hourly": "chovendo"},
])
def test_resposta_estranha_do_clima_prossegue(monkeypatch: pytest.MonkeyPatch, resposta: Dict[str, Any]) -> None:
    monkeypatch.setattr(sched.urllib.request, "urlopen", lambda req, timeout=0: _FakeResp(resposta))
    amb, body = _ciclo(monkeypatch, enable_weather_control=True, latitude=-20.0, longitude=-51.0)
    assert (body["executed"], body["errors"]) == (1, 0), "antes da 5.35.0: 0 executadas e 1 erro, sem registro"
    assert len(amb.published) == 1
    assert len(_eventos(amb, "weather_response_invalid")) == 1
    assert _eventos(amb, "schedule_item_processing_failed") == []


def test_previsao_de_chuva_alta_continua_cancelando(monkeypatch: pytest.MonkeyPatch) -> None:
    horas = [f"2026-11-30T{h:02d}:00" for h in range(24)]
    resposta = {"hourly": {"time": horas, "precipitation_probability": [90] * 24}}
    monkeypatch.setattr(sched.urllib.request, "urlopen", lambda req, timeout=0: _FakeResp(resposta))
    amb, body = _ciclo(monkeypatch, enable_weather_control=True, latitude=-20.0, longitude=-51.0)
    assert (body["executed"], body["skipped"]) == (0, 1)
    assert amb.history[-1]["skip_code"] == "rain_forecast"


# ================================ SCH-ITEM-NOHIST-01 (parte a) ================================
def _ambiente_com_erro(monkeypatch: pytest.MonkeyPatch, hhmm: str = "06:00") -> _Ambiente:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-rn", hhmm, [SEG])}
    amb = _Ambiente(monkeypatch, _FakeDb(docs))

    def quebra(settings: Any):
        raise RuntimeError("falha interna em https://exemplo.invalid/segredo")
    monkeypatch.setattr(sched, "_resolve_target_moisture", quebra)
    return amb


def test_erro_interno_fica_no_historico_na_ultima_tentativa(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _ambiente_com_erro(monkeypatch)
    b1 = amb.tick(TICK)
    assert b1["errors"] == 1 and amb.history == [], "na primeira tentativa não grava: o minuto seguinte tenta de novo"
    b2 = amb.tick(TICK_TOLERANCIA)
    assert b2["errors"] == 1 and len(amb.history) == 1, "antes da 5.35.0: nada no histórico"
    reg = amb.history[0]
    assert reg["args"][2] == "skipped" and reg["skip_code"] == "internal_error"
    assert "erro interno" in reg["args"][4]
    assert reg["extra"]["error_code"] == "RuntimeError"
    assert "exemplo.invalid" not in str(reg), "o texto da exceção nunca vai para o histórico"
    assert amb.published == []


def test_erro_que_some_no_minuto_seguinte_nao_deixa_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _ambiente_com_erro(monkeypatch)
    amb.tick(TICK)
    monkeypatch.setattr(sched, "_resolve_target_moisture", lambda settings: (60.0, "settings"))
    b2 = amb.tick(TICK_TOLERANCIA)
    assert b2["executed"] == 1 and amb.history == [] and len(amb.published) == 1


def test_agenda_das_2359_grava_na_primeira_tentativa(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _ambiente_com_erro(monkeypatch, "23:59")
    body = amb.tick("2026-12-01T02:59:20")   # segunda-feira 23:59 em UTC−3; não existe minuto de tolerância
    assert body["errors"] == 1 and len(amb.history) == 1
    assert amb.history[0]["skip_code"] == "internal_error"


def test_falha_ao_gravar_o_registro_nao_derruba_o_ciclo(monkeypatch: pytest.MonkeyPatch) -> None:
    amb = _ambiente_com_erro(monkeypatch)
    amb.tick(TICK)

    def historico_fora(*a: Any, **k: Any):
        raise OSError("firestore fora")
    monkeypatch.setattr(sched, "save_history_log", historico_fora)
    body = amb.tick(TICK_TOLERANCIA)
    assert body["errors"] == 1
    assert len(_eventos(amb, "schedule_item_error_history_failed")) == 1


def test_intervalo_de_telemetria_invalido_nao_derruba_a_agenda(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-rn", "06:00", [SEG])}
    docs[f"devices/{EST}"]["settings"]["telemetry_interval_ms"] = "trinta"
    amb = _Ambiente(monkeypatch, _FakeDb(docs))
    monkeypatch.setattr(sched, "get_latest_telemetry_snapshot", LEITURA_REAL)
    monkeypatch.setattr(sched, "table", _Tabela([_leitura(AGORA_EP - 20)]))
    monkeypatch.setattr(sched, "Key", _Key)
    body = amb.tick(TICK)
    assert (body["executed"], body["errors"]) == (1, 0), "antes da 5.35.0: ValueError e nenhuma rega"


# ================================ CMD-PUBFAIL-LOCK-01 ================================
HOST_FALSO = "exemplo.iot.us-east-2." + "amazonaws.com"   # mesmo endereço inventado do teste da 5.34.0


class _ErroAws(Exception):
    def __init__(self, codigo: str) -> None:
        super().__init__(f"https://{HOST_FALSO} respondeu {codigo}")
        self.response = {"Error": {"Code": codigo}}


def _ciclo_com_falha_de_publicacao(monkeypatch: pytest.MonkeyPatch, erro: Exception):
    docs = {**_station(EST, -3), **_schedule(EST, "agenda-rn", "06:00", [SEG])}
    db = _FakeDb(docs)
    amb = _Ambiente(monkeypatch, db)

    def falha(dev: str, payload: Dict[str, Any]):
        raise erro
    monkeypatch.setattr(sched, "publish_iot_command", falha)
    body = amb.tick(TICK)
    cmd = next(v for k, v in db.docs.items() if "/commands/" in k)
    return amb, db, body, cmd


@pytest.mark.parametrize("codigo", ["ForbiddenException", "AccessDeniedException", "UnauthorizedException",
                                    "InvalidRequestException", "MethodNotAllowedException", "ThrottlingException"])
def test_publicacao_recusada_solta_a_reserva(monkeypatch: pytest.MonkeyPatch, codigo: str) -> None:
    amb, db, body, cmd = _ciclo_com_falha_de_publicacao(monkeypatch, _ErroAws(codigo))
    st = db.docs[f"devices/{EST}"]["state"]
    assert body["errors"] == 1 and cmd["status"] == "publish_failed"
    assert cmd["error"] == f"_ErroAws:{codigo}" and "amazonaws" not in str(cmd)
    assert st["valve_pending"] is False and st["current_command_id"] is None and st["valve_open"] is False
    assert st["confirmation_source"] == "publish_rejected"
    assert sched._is_valve_lock_still_active(st, AGORA) is False, "antes da 5.35.0: presa por até ~17 min"
    espelho = db.docs[f"devices/{EST}/demo_view/current"]["state"]
    assert espelho["valve_pending"] is False and espelho["current_command_id"] is None


@pytest.mark.parametrize("erro", [_ErroAws("InternalFailureException"), _ErroAws("ServiceUnavailableException"),
                                  TimeoutError("tempo esgotado"), OSError("conexão caiu")])
def test_entrega_incerta_mantem_a_reserva(monkeypatch: pytest.MonkeyPatch, erro: Exception) -> None:
    amb, db, body, cmd = _ciclo_com_falha_de_publicacao(monkeypatch, erro)
    st = db.docs[f"devices/{EST}"]["state"]
    assert cmd["status"] == "publish_failed"
    assert st["valve_pending"] is True and st["current_command_id"] == cmd["command_id"]
    assert sched._is_valve_lock_still_active(st, AGORA + datetime.timedelta(minutes=3)) is True


def test_reserva_de_outro_comando_nao_e_tocada(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDb({**_station(EST, -3)})
    dev = db.collection("devices").document(EST)
    dev.collection("commands").document("sched-meu").set({"status": "pending", "last_status": "pending"})
    dev.set({"state": {"valve_pending": True, "current_command_id": "cmd-de-outro",
                       "reservation_expires_epoch": AGORA_EP + 600}}, merge=True)
    sched._rollback_scheduled_lock_on_publish_error(db, dev, "sched-meu", "ClientError:ForbiddenException")
    st = db.docs[f"devices/{EST}"]["state"]
    assert st["valve_pending"] is True and st["current_command_id"] == "cmd-de-outro"
    assert db.docs[f"devices/{EST}/commands/sched-meu"]["status"] == "publish_failed"


def test_classificacao_da_recusa() -> None:
    assert sched._publish_was_rejected("ClientError:ForbiddenException") is True
    assert sched._publish_was_rejected("ClientError:ThrottlingException") is True
    for incerto in ("ClientError:InternalFailureException", "ClientError", "ReadTimeoutError", "", None,
                    "ForbiddenException", "ClientError:forbiddenexception"):
        assert sched._publish_was_rejected(incerto) is False, incerto


# ================================ CMD-RETRY-EXP-01 (ponta do agendador) ================================
def test_reenvio_depois_da_recusa_funciona_e_herda_a_validade(monkeypatch: pytest.MonkeyPatch) -> None:
    amb, db, body, cmd = _ciclo_com_falha_de_publicacao(monkeypatch, _ErroAws("ForbiddenException"))
    emitido, vence = cmd["created_epoch"], cmd["on_expires_epoch"]
    monkeypatch.setattr(sched, "publish_iot_command", lambda dev, payload: amb.published.append(payload) or "ok")
    b2 = amb.tick(TICK_TOLERANCIA)
    assert b2["executed"] == 1 and len(amb.published) == 1
    enviado = amb.published[0]
    assert (enviado["issued_at"], enviado["expires_at"]) == (emitido, vence), "o reenvio não renova a validade"
    cmd2 = next(v for k, v in db.docs.items() if "/commands/" in k)
    assert cmd2["status"] == "pending" and cmd2["retry_count"] == 1
    assert db.docs[f"devices/{EST}"]["state"]["current_command_id"] == cmd2["command_id"]


@pytest.mark.parametrize("campo, valor", [("on_expires_epoch", AGORA_EP - 1), ("on_expires_epoch", None),
                                           ("created_epoch", 0), ("on_expires_epoch", "amanhã")])
def test_reenvio_vencido_nao_publica(monkeypatch: pytest.MonkeyPatch, campo: str, valor: Any) -> None:
    amb, db, body, cmd = _ciclo_com_falha_de_publicacao(monkeypatch, TimeoutError("tempo esgotado"))
    caminho = next(k for k in db.docs if "/commands/" in k)
    db.docs[caminho][campo] = valor
    monkeypatch.setattr(sched, "publish_iot_command", lambda dev, payload: amb.published.append(payload) or "ok")
    b2 = amb.tick(TICK_TOLERANCIA)
    assert amb.published == [], "antes da 5.35.0: publicava com emissão e validade novas"
    assert (b2["executed"], b2["skipped"], b2["errors"]) == (0, 1, 0)
    assert len(_eventos(amb, "schedule_retry_expired")) == 1
    assert db.docs[caminho]["status"] == "publish_failed"


# ================================ CFG-INT-01 ================================
def _carrega_copia(nome: str):
    """Recarrega o agendador com os falsos DELE e devolve o `sys.modules` como estava (os testes da
    SendCommand instalam outros falsos; a ordem de execução não pode importar)."""
    antes = dict(sys.modules)
    try:
        _install_stubs()
        spec = importlib.util.spec_from_file_location(nome, _MODULE_PATH)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.modules.clear()
        sys.modules.update(antes)
    return mod


def test_variavel_numerica_invalida_nao_impede_a_carga(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEMETRY_MAX_AGE_SEC", "cento e oitenta")
    monkeypatch.setenv("COMMAND_TTL_SECONDS", "999999")
    monkeypatch.setenv("MAX_VALVE_DURATION_S", "3600")
    monkeypatch.setenv("RAIN_PROB_THRESHOLD_PCT", "55")
    copia = _carrega_copia("agrosmart_scheduler_cfg_int")   # antes da 5.35.0: ValueError na importação
    assert copia.TELEMETRY_MAX_AGE_SEC == 180
    assert copia.COMMAND_TTL_SECONDS == 120
    assert copia.MAX_VALVE_DURATION_S == 900, "a variável de ambiente nunca passa do limite da válvula"
    assert copia.RAIN_PROB_THRESHOLD_PCT == 55
    assert sorted(set(copia._ENV_INT_REJECTED)) == ["COMMAND_TTL_SECONDS", "MAX_VALVE_DURATION_S",
                                                    "TELEMETRY_MAX_AGE_SEC"]


def test_padroes_iguais_aos_da_5340() -> None:
    esperado = {"TELEMETRY_MAX_AGE_SEC": 180, "MAX_FUTURE_CLOCK_SKEW_SEC": 60, "MAX_VALVE_DURATION_S": 900,
                "MAX_SCHEDULES_PER_TICK": 50, "WEATHER_FORECAST_WINDOW_HOURS": 3, "RAIN_PROB_THRESHOLD_PCT": 70,
                "COMMAND_TTL_SECONDS": 120, "STALE_LOCK_GRACE_SEC": 15, "OTA_LOCK_TTL_SECONDS": 300,
                "SAFE_REMAINING_TIME_MS": 2500}
    assert {k: getattr(sched, k) for k in esperado} == esperado
    assert sched._ENV_INT_REJECTED == []


def test_aviso_de_variavel_recusada_so_com_o_nome(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sched, "_ENV_INT_REJECTED", ["TELEMETRY_MAX_AGE_SEC", "TELEMETRY_MAX_AGE_SEC"])
    amb, body = _ciclo(monkeypatch)
    avisos = _eventos(amb, "config_env_invalid")
    assert len(avisos) == 1 and avisos[0]["names"] == ["TELEMETRY_MAX_AGE_SEC"]
    assert body["executed"] == 1


def test_fuso_de_referencia_invalido_nao_derruba_o_ciclo(monkeypatch: pytest.MonkeyPatch) -> None:
    def desconhecido(nome: str):
        raise KeyError(nome)
    monkeypatch.setattr(sched.pytz, "timezone", desconhecido)
    assert sched._reference_tz().utcoffset(None) == datetime.timedelta(hours=-3)
    amb, body = _ciclo(monkeypatch)   # antes da 5.35.0: exceção em todo ciclo
    assert (body["executed"], body["errors"]) == (1, 0)


# ================================ versão ================================
def test_versao_no_aquecimento_e_no_log(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sched, "get_firestore_client", lambda: object())
    assert sched.lambda_handler({"agrosmart_warmup": True}, None)["version"] == "5.36.0"  # sobe a cada release do agendador
    amb, _ = _ciclo(monkeypatch)
    assert {linha.get("fw_backend") for linha in amb.logs} == {"v5.36.0"}
