#pragma once
/**
 * ===================================================================================
 * PROJETO: AgroSmart Precision IoT V5
 * ARQUIVO: firmware/include/core/sha256_compat.h
 * VERSAO DO FIRMWARE: 5.32.0 (FW-CORE-01: migracao do nucleo Arduino ESP32 2.0.17 -> 3.3.x)
 * PROPOSITO: SHA-256 incremental com o mesmo codigo nos dois nucleos.
 *   - Mbed TLS 2.28 (nucleo 2.0.17): mbedtls_sha256_starts_ret/update_ret/finish_ret
 *     (as versoes sem "_ret" existem, mas devolvem void e estao obsoletas).
 *   - Mbed TLS 3.x (nucleo 3.3.x): as "_ret" foram REMOVIDAS; starts/update/finish devolvem int.
 *   As tres funcoes devolvem 0 em sucesso, como o Mbed TLS. Compilar nos dois nucleos e a rota
 *   de fuga "rolar para frente" (env esp32doit-devkit-v1-core2 do platformio.ini).
 * ===================================================================================
 */
#include <mbedtls/sha256.h>
#include <mbedtls/version.h>
#include <stddef.h>

namespace shacompat {

inline int starts(mbedtls_sha256_context* ctx) {
#if defined(MBEDTLS_VERSION_MAJOR) && MBEDTLS_VERSION_MAJOR >= 3
  return mbedtls_sha256_starts(ctx, 0);
#else
  return mbedtls_sha256_starts_ret(ctx, 0);
#endif
}

inline int update(mbedtls_sha256_context* ctx, const unsigned char* data, size_t len) {
#if defined(MBEDTLS_VERSION_MAJOR) && MBEDTLS_VERSION_MAJOR >= 3
  return mbedtls_sha256_update(ctx, data, len);
#else
  return mbedtls_sha256_update_ret(ctx, data, len);
#endif
}

inline int finish(mbedtls_sha256_context* ctx, unsigned char out[32]) {
#if defined(MBEDTLS_VERSION_MAJOR) && MBEDTLS_VERSION_MAJOR >= 3
  return mbedtls_sha256_finish(ctx, out);
#else
  return mbedtls_sha256_finish_ret(ctx, out);
#endif
}

}  // namespace shacompat
