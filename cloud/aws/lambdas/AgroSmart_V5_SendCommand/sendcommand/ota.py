"""SendCommand, CODE-01 onda (b) (v5.42.0). Atualização de firmware: versão, assinatura ECDSA conferida
no servidor, artefato no S3 com link temporário e prontidão da estação (RN-080 a RN-082).

Cada função tem o MESMO corpo que tinha no arquivo principal até a v5.41.0. O que ela usava
do principal (configuração lida do ambiente, clientes da AWS, outras funções, o log) chega
como parâmetro só-nome (keyword-only), com o mesmo nome, passado pelo invólucro de mesmo
nome no principal. Assim este módulo não guarda estado, não lê o ambiente e não fala com a
rede, e os testes que trocam um nome no principal continuam valendo.
"""
from __future__ import annotations

import base64
import time
from typing import Any, Optional, Tuple


def _parse_semver_strict(v: Any, *, OTA_VERSION_RE) -> Optional[Tuple[int, int, int]]:
    """
    Valida e converte versão SemVer estrita X.Y.Z (sem pré-release) em tupla
    (major, minor, patch), após remover prefixo opcional v/V.
    """
    if not isinstance(v, str):
        return None
    clean = v.strip()
    if clean[:1] in ("v", "V"):
        clean = clean[1:]
    if not clean or len(clean) > 23:
        return None
    match = OTA_VERSION_RE.fullmatch(clean)
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _build_ota_signing_message(
    version: str,
    sha256_hex: str,
    file_size: int,
    *,
    OTA_SIG_CONTEXT_V1,
    OTA_SIG_DEVICE_CLASS_V1,
) -> bytes:
    """Constrói a mensagem ASCII canônica v1 assinada por ECDSA P-256 (sem \n no final)."""
    return (
        f"{OTA_SIG_CONTEXT_V1}|{OTA_SIG_DEVICE_CLASS_V1}|{version}|{sha256_hex.lower()}|{int(file_size)}"
    ).encode("ascii")


def _verify_ota_signature_server_side(
    version: str,
    sha256_hex: str,
    file_size: int,
    sig_bytes: bytes,
    *,
    OTA_SIGNING_PUBKEY_PEM_B64,
    _OTA_INVALID_SIG_MSG,
    _build_ota_signing_message,
    _log,
) -> None:
    """
    Defesa em profundidade: se `OTA_SIGNING_PUBKEY_PEM_B64` estiver configurada e a
    biblioteca `cryptography` estiver instalada, verifica a assinatura ECDSA P-256
    sobre o contrato v1. Se a lib estiver ausente, apenas loga WARN e prossegue
    (o firmware é a autoridade final). Chave malformada ou assinatura inválida -> ValueError.
    """
    pubkey_b64 = (OTA_SIGNING_PUBKEY_PEM_B64 or "").strip()
    if not pubkey_b64:
        return

    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
    except ImportError:
        _log("WARN", "ota_server_sig_verify_unavailable", version=version)
        return

    try:
        pem_bytes = base64.b64decode(pubkey_b64, validate=True)
        pubkey = serialization.load_pem_public_key(pem_bytes)
        if not isinstance(pubkey, ec.EllipticCurvePublicKey) or not isinstance(
            pubkey.curve, ec.SECP256R1
        ):
            raise ValueError("Curva pública não é P-256.")
    except Exception as key_err:
        _log(
            "WARN",
            "ota_signing_pubkey_invalid",
            version=version,
            error_type=type(key_err).__name__,
        )
        raise ValueError("Chave pública de assinatura OTA inválida ou malformada.")

    if not sig_bytes:
        _log("WARN", "ota_signature_validation_failed", reason="missing_signature", version=version)
        raise ValueError(_OTA_INVALID_SIG_MSG)

    signing_msg = _build_ota_signing_message(version, sha256_hex, file_size)
    try:
        pubkey.verify(sig_bytes, signing_msg, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        _log(
            "WARN",
            "ota_signature_validation_failed",
            reason="ecdsa_verify_failed",
            version=version,
            sha256_prefix=sha256_hex[:12],
            sig_len=len(sig_bytes),
        )
        raise ValueError(_OTA_INVALID_SIG_MSG)
    except Exception as ver_err:
        _log(
            "WARN",
            "ota_signature_validation_failed",
            reason="ecdsa_verify_error",
            version=version,
            error_type=type(ver_err).__name__,
        )
        raise ValueError(_OTA_INVALID_SIG_MSG)


def _validate_ota_params_syntax(
    version: Any,
    s3_key_override: Optional[str] = None,
    sha256_override: Optional[str] = None,
    *,
    SHA256_HEX_RE,
    _parse_semver_strict,
) -> dict[str, Optional[str]]:
    """Valida sintaticamente os parâmetros de atualização remota OTA (100% em CPU)."""
    if not isinstance(version, str) or not version.strip():
        raise ValueError("O campo 'version' (ex: '5.24.0') é obrigatório para action='ota'")

    semver_tuple = _parse_semver_strict(version)
    if semver_tuple is None:
        raise ValueError(
            "Versão inválida para OTA: use apenas X.Y.Z (pré-releases não são aceitas)."
        )
    clean_ver = f"{semver_tuple[0]}.{semver_tuple[1]}.{semver_tuple[2]}"

    fixed_s3_key = f"firmware/v{clean_ver}/firmware.bin"
    if s3_key_override is not None and str(s3_key_override).strip():
        candidate_key = str(s3_key_override).strip().lstrip("/")
        if candidate_key != fixed_s3_key:
            raise ValueError(
                "s3_key inválida: o caminho da release OTA é fixo no servidor."
            )

    sha256_clean = (sha256_override or "").strip().lower()
    if sha256_clean and not SHA256_HEX_RE.match(sha256_clean):
        raise ValueError("sha256 inválido (deve conter exatamente 64 caracteres hexadecimais)")

    return {
        "clean_ver": clean_ver,
        "s3_key": fixed_s3_key,
        "sha256_clean": sha256_clean or None,
    }


def _resolve_ota_artifact(
    version: str,
    s3_key_override: Optional[str] = None,
    sha256_override: Optional[str] = None,
    *,
    MAX_ESP32_OTA_URL_LEN,
    OTA_PRESIGNED_URL_TTL_SEC,
    OTA_REQUIRE_SIGNATURE,
    OTA_S3_BUCKET,
    OTA_SIG_ALG_V1,
    SHA256_HEX_RE,
    _OTA_INVALID_SIG_MSG,
    _log,
    _validate_ota_params_syntax,
    _verify_ota_signature_server_side,
    s3_client,
) -> dict[str, Any]:
    """
    Inspeciona os metadados da imagem de firmware exclusivamente no bucket privado S3
    (`OTA_S3_BUCKET`) em caminho fixo, valida assinatura v1 (ECDSA P-256) e gera
    Pre-Signed URL HTTPS temporária. Nunca registra a URL ou a assinatura em log.
    """
    validated = _validate_ota_params_syntax(
        version=version,
        s3_key_override=s3_key_override,
        sha256_override=sha256_override,
    )
    clean_ver = validated["clean_ver"] or ""
    s3_key = validated["s3_key"] or ""
    sha256_clean = validated["sha256_clean"] or ""

    if not OTA_S3_BUCKET:
        raise ValueError("Cofre S3 de atualização OTA não está configurado.")

    t0_s3 = time.perf_counter()
    try:
        head = s3_client.head_object(Bucket=OTA_S3_BUCKET, Key=s3_key)
        s3_head_ms = round((time.perf_counter() - t0_s3) * 1000.0, 2)
    except Exception as e:
        _log("WARN", "ota_s3_object_not_found", version=clean_ver, error_type=type(e).__name__)
        raise ValueError(
            f"Arquivo de firmware 'v{clean_ver}' ({s3_key}) ainda não foi publicado no cofre de atualizações."
        )

    raw_metadata = head.get("Metadata") or {}
    metadata = {
        str(k).strip().lower(): str(v).strip()
        for k, v in raw_metadata.items()
        if isinstance(k, str) and v is not None
    }
    s3_sha256 = (metadata.get("sha256") or metadata.get("sha-256") or "").lower()
    final_sha256 = sha256_clean or s3_sha256
    file_size = int(head.get("ContentLength") or 0)

    if not final_sha256 or not SHA256_HEX_RE.match(final_sha256):
        raise ValueError(
            "Metadado SHA-256 ausente no artefato S3. Publique o firmware usando o comando de release."
        )

    if sha256_clean and s3_sha256 and sha256_clean != s3_sha256:
        raise ValueError("Conflito de integridade: o sha256 informado difere do registrado no servidor.")

    if file_size <= 0:
        raise ValueError("Arquivo de firmware no servidor está vazio (0 bytes).")

    sig_b64 = metadata.get("signature", "").strip()
    sig_alg = metadata.get("sig-alg", "").strip()
    fw_version_meta = metadata.get("fw-version", "").strip()
    sig_bytes = b""

    if OTA_REQUIRE_SIGNATURE or sig_b64:
        if not sig_b64:
            _log("WARN", "ota_signature_validation_failed", reason="missing_signature", version=clean_ver)
            raise ValueError(_OTA_INVALID_SIG_MSG)

        try:
            sig_bytes = base64.b64decode(sig_b64, validate=True)
        except Exception:
            _log("WARN", "ota_signature_validation_failed", reason="invalid_base64", version=clean_ver)
            raise ValueError(_OTA_INVALID_SIG_MSG)

        if not (8 <= len(sig_bytes) <= 72):
            _log(
                "WARN",
                "ota_signature_validation_failed",
                reason="invalid_sig_length",
                version=clean_ver,
                sig_len=len(sig_bytes),
            )
            raise ValueError(_OTA_INVALID_SIG_MSG)

        if sig_alg != OTA_SIG_ALG_V1:
            _log(
                "WARN",
                "ota_signature_validation_failed",
                reason="invalid_sig_alg",
                version=clean_ver,
                sig_alg=sig_alg or "missing",
            )
            raise ValueError(_OTA_INVALID_SIG_MSG)

        if fw_version_meta != clean_ver:
            _log(
                "WARN",
                "ota_signature_validation_failed",
                reason="fw_version_mismatch",
                version=clean_ver,
                meta_fw_version=fw_version_meta or "missing",
            )
            raise ValueError(_OTA_INVALID_SIG_MSG)

        _verify_ota_signature_server_side(
            version=clean_ver,
            sha256_hex=final_sha256,
            file_size=file_size,
            sig_bytes=sig_bytes,
        )

    _log(
        "DEBUG",
        "ota_s3_head_object_ok",
        version=clean_ver,
        s3_head_latency_ms=s3_head_ms,
        file_size_bytes=file_size,
        sha256_prefix=final_sha256[:12],
        sig_len=len(sig_b64),
        sig_alg=sig_alg or None,
    )

    presigned_url = s3_client.generate_presigned_url(
        ClientMethod="get_object",
        Params={"Bucket": OTA_S3_BUCKET, "Key": s3_key},
        ExpiresIn=OTA_PRESIGNED_URL_TTL_SEC,
    )

    if len(presigned_url) > MAX_ESP32_OTA_URL_LEN:
        raise ValueError(
            f"Pre-Signed URL gerada ({len(presigned_url)} chars) excede o limite do buffer embarcado ({MAX_ESP32_OTA_URL_LEN})."
        )

    return {
        "version": clean_ver,
        "s3_key": s3_key,
        "ota_url": presigned_url,
        "sha256": final_sha256,
        "file_size": file_size,
        "sig": sig_b64,
        "sig_alg": sig_alg,
    }


def _epoch_of(value: Any) -> Optional[float]:
    """Epoch (s) de um número ou de um timestamp do Firestore; None se não der para saber."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    ts = getattr(value, "timestamp", None)
    if callable(ts):
        try:
            return float(ts())
        except Exception:
            return None
    return None


def _ota_station_not_ready(
    device_data: dict[str, Any],
    conn_map: dict[str, Any],
    now_epoch: int,
    *,
    OTA_READY_BIRTH_GRACE_SEC,
    OTA_READY_MIN_UPTIME_SEC,
    _epoch_of,
) -> Optional[Tuple[str, int]]:
    """
    v5.39.0: a estação está pronta para receber um OTA? Devolve (motivo, Retry-After em s)
    se NÃO estiver, ou None. Na dúvida (campo ausente), não bloqueia: a regra só usa o que a
    PresenceToFirestore já grava em `connection` e o `online` do documento.
    """
    if OTA_READY_BIRTH_GRACE_SEC <= 0 and OTA_READY_MIN_UPTIME_SEC <= 0:
        return None
    if _station_is_offline(device_data, conn_map):
        return ("ota_station_offline", 60)
    conn = conn_map if isinstance(conn_map, dict) else {}
    updated = _epoch_of(conn.get("updatedAt"))
    age = max(0.0, float(now_epoch) - updated) if updated is not None else None
    kind = str(conn.get("kind") or "").strip().lower()
    if OTA_READY_BIRTH_GRACE_SEC > 0 and kind == "birth" and age is not None and age < OTA_READY_BIRTH_GRACE_SEC:
        return ("ota_station_starting", int(OTA_READY_BIRTH_GRACE_SEC - age) + 1)
    up_ms = conn.get("uptime_ms")
    if (
        OTA_READY_MIN_UPTIME_SEC > 0
        and isinstance(up_ms, (int, float))
        and not isinstance(up_ms, bool)
        and age is not None
    ):
        est = float(up_ms) / 1000.0 + age
        if est < OTA_READY_MIN_UPTIME_SEC:
            return ("ota_station_starting", int(OTA_READY_MIN_UPTIME_SEC - est) + 1)
    return None


def _station_is_offline(device_data: dict[str, Any], conn_map: dict[str, Any]) -> bool:
    """
    v5.47.0: a estação está marcada offline pela PresenceToFirestore? Mesma regra do OTA (v5.39.0):
    `online` False no documento ou `connection.state` = offline. Na dúvida (campo ausente), False.
    """
    conn = conn_map if isinstance(conn_map, dict) else {}
    state = str(conn.get("state") or "").strip().lower()
    return (isinstance(device_data, dict) and device_data.get("online") is False) or state == "offline"


def _is_ota_lock_still_active(
    ota_status: dict[str, Any],
    now_epoch: int,
    *,
    OTA_LOCK_TTL_SECONDS,
    OTA_DOWNLOAD_LOCK_SECONDS=0,
) -> bool:
    """
    Verifica se `ota_status.in_progress == True` ou `awaiting_reboot == True` ainda
    está dentro da janela de proteção (`OTA_LOCK_TTL_SECONDS`).
    v5.47.0 (OTA-LOCK-TTL-01): com o download confirmado (`status == "started"`), a janela vai
    até `started_epoch + OTA_DOWNLOAD_LOCK_SECONDS` (o download pode levar 720 s + reinício limpo).
    """
    if not isinstance(ota_status, dict):
        return False
    is_active_flag = (
        ota_status.get("in_progress") is True or ota_status.get("awaiting_reboot") is True
    )
    if not is_active_flag:
        return False

    expires_epoch = int(ota_status.get("expires_epoch") or 0)
    started_epoch = int(ota_status.get("started_epoch") or 0)

    if expires_epoch <= 0 and started_epoch <= 0:
        return False

    effective_deadline = (
        expires_epoch if expires_epoch > 0 else (started_epoch + OTA_LOCK_TTL_SECONDS)
    )
    status = str(ota_status.get("status") or "").strip().lower()
    if status == "started" and started_epoch > 0 and OTA_DOWNLOAD_LOCK_SECONDS > 0:
        effective_deadline = max(effective_deadline, started_epoch + int(OTA_DOWNLOAD_LOCK_SECONDS))
    return now_epoch <= effective_deadline
