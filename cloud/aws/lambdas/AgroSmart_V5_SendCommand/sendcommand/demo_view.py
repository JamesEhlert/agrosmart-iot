"""SendCommand, CODE-01 onda (b) (v5.42.0). Visão reduzida da estação para o convidado
(`demo_view/current`): só os campos permitidos e coordenadas arredondadas (RN-054).

Cada função tem o MESMO corpo que tinha no arquivo principal até a v5.41.0. O que ela usava
do principal (configuração lida do ambiente, clientes da AWS, outras funções, o log) chega
como parâmetro só-nome (keyword-only), com o mesmo nome, passado pelo invólucro de mesmo
nome no principal. Assim este módulo não guarda estado, não lê o ambiente e não fala com a
rede, e os testes que trocam um nome no principal continuam valendo.
"""
from __future__ import annotations

import math
from typing import Any


def _coarsen_coordinate(raw_val: Any, min_v: float, max_v: float, *, DEMO_COORD_DECIMALS) -> float:
    """
    Arredonda coordenadas GPS para `DEMO_COORD_DECIMALS` casas decimais (padrão 1 ≈ 11 km;
    faixa permitida 0..3) na projeção Demo, mantendo a previsão meteorológica funcional
    para a região da estação sem expor localização precisa.
    """
    try:
        if raw_val is None or isinstance(raw_val, bool):
            return 0.0
        val = float(raw_val)
        if not math.isfinite(val) or val < min_v or val > max_v:
            return 0.0
        if val == 0.0:
            return 0.0
        decimals = (
            DEMO_COORD_DECIMALS
            if isinstance(DEMO_COORD_DECIMALS, int) and 0 <= DEMO_COORD_DECIMALS <= 3
            else 1
        )
        return float(round(val, decimals))
    except Exception:
        return 0.0


def _build_sanitized_demo_view_doc(
    device_id: str,
    dev_data: dict[str, Any],
    demo_expires_epoch: int,
    demo_pass_claimed: bool,
    now_server: Any,
    *,
    _coarsen_coordinate,
) -> dict[str, Any]:
    """
    Constrói o documento `devices/{device_id}/demo_view/current` contendo apenas dados
    operacionais seguros para demonstração:
      - SEM `owner_uid`, SEM `connection.ip`, SEM `boot_id`/`session_seq`;
      - SEM `demo_token`, `demo_token_hash`, `demo_session_id` ou `s3_key`;
      - Coordenadas `latitude`/`longitude` arredondadas por `DEMO_COORD_DECIMALS`
        (padrão 1 casa decimal ≈ 11 km) para manter clima regional.
    """
    raw_settings = dev_data.get("settings") or {}
    raw_conn = dev_data.get("connection") or {}
    raw_state = dev_data.get("state") or {}
    raw_ota = dev_data.get("ota_status") or {}
    raw_avail_ota = dev_data.get("available_ota") or {}

    safe_settings: dict[str, Any] = {
        "device_name": raw_settings.get("device_name") or "Estação AgroSmart",
        "target_soil_moisture": raw_settings.get("target_soil_moisture", 60),
        "manual_valve_duration": raw_settings.get("manual_valve_duration", 5),
        "timezone_offset": raw_settings.get("timezone_offset", -3),
        "enable_weather_control": bool(raw_settings.get("enable_weather_control", False)),
        "capabilities": raw_settings.get("capabilities") or ["air", "soil", "light", "rain", "uv"],
        "telemetry_interval_ms": raw_settings.get("telemetry_interval_ms", 30000),
        "soil_raw_dry": raw_settings.get("soil_raw_dry", 3000),
        "soil_raw_wet": raw_settings.get("soil_raw_wet", 1200),
        "latitude": _coarsen_coordinate(raw_settings.get("latitude"), -90.0, 90.0),
        "longitude": _coarsen_coordinate(raw_settings.get("longitude"), -180.0, 180.0),
        "demo_expires_epoch": int(demo_expires_epoch or 0),
        "demo_pass_claimed": bool(demo_pass_claimed),
    }

    safe_conn = {
        k: raw_conn.get(k)
        for k in ("state", "kind", "fw", "part", "boot_count", "reset_reason", "updatedAt")
        if raw_conn.get(k) is not None
    }

    safe_state = {
        k: raw_state.get(k)
        for k in (
            "valve_open",
            "valve_pending",
            "reservation_expires_epoch",
            "valve_origin",
            "current_command_id",
            "valve_ends_at",
            "confirmation_source",
            "execution_evidence",
            "reconciled_command_id",
        )
        if k in raw_state
    }

    safe_ota = {
        k: raw_ota.get(k)
        for k in (
            "in_progress",
            "awaiting_reboot",
            "status",
            "target_version",
            "previous_version",
            "verified_fw",
            "reason",
            "updated_at",
        )
        if k in raw_ota
    }

    safe_avail_ota = {
        k: raw_avail_ota.get(k)
        for k in ("version", "file_size", "release_notes", "released_at")
        if k in raw_avail_ota
    }

    return {
        "device_id": device_id,
        "online": bool(dev_data.get("online", False)),
        "connection_state": dev_data.get("connection_state"),
        "last_seen_at": dev_data.get("last_seen_at"),
        "connection": safe_conn,
        "settings": safe_settings,
        "state": safe_state,
        "ota_status": safe_ota,
        "available_ota": safe_avail_ota,
        "updated_at": now_server,
    }
