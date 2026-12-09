#pragma once
#include <cstddef>
#include "md.h"
typedef struct { int x; } mbedtls_pk_context;
typedef enum { MBEDTLS_PK_NONE, MBEDTLS_PK_RSA, MBEDTLS_PK_ECKEY, MBEDTLS_PK_ECKEY_DH, MBEDTLS_PK_ECDSA } mbedtls_pk_type_t;
void mbedtls_pk_init(mbedtls_pk_context*); void mbedtls_pk_free(mbedtls_pk_context*); int mbedtls_pk_can_do(const mbedtls_pk_context*, mbedtls_pk_type_t);
int mbedtls_pk_parse_public_key(mbedtls_pk_context*, const unsigned char*, size_t);
int mbedtls_pk_verify(mbedtls_pk_context*, mbedtls_md_type_t, const unsigned char*, size_t, const unsigned char*, size_t);
