// =====================================================================================
// AgroSmart V5 - TA-18 (fw 5.32.0, FW-CORE-01): verificador de assinatura do OTA com o Mbed TLS real.
// O mesmo ota_signature.cpp do firmware, compilado no PC contra o Mbed TLS 2.28 (nucleo 2.0.17) e o
// 3.6 (nucleo 3.3.x). Se a troca de nucleo quebrar a verificacao (aceitar tudo ou recusar tudo),
// este teste falha antes de qualquer gravacao na placa.
// =====================================================================================
#include "services/ota_signature.h"
#include "config/ota_signing_pubkey.h"
#include "casos.h"

#include <mbedtls/version.h>

#include <cstdio>
#include <cstring>
#include <string>

static int g_ok = 0;
static int g_falhas = 0;

static void confere(bool cond, const char* nome) {
  if (cond) {
    g_ok++;
  } else {
    g_falhas++;
    std::printf("FALHOU: %s\n", nome);
  }
}

static bool verifica(const char* ver, const char* sha, uint32_t tam, const char* sig, const char* alg,
                     const char** motivo) {
  return otaVerifyManifestSignature(ver, sha, tam, sig, alg, motivo);
}

int main() {
  const char* alg = "ecdsa-p256-sha256-v1";
  const char* motivo = nullptr;

  // 1. Auto-teste do boot (vetores embutidos no firmware) tem de passar neste Mbed TLS.
  confere(otaSignatureSelfTest(), "auto-teste do boot aprovado");

  // 2. Manifesto valido.
  confere(verifica("5.32.0", T_SHA, 1234567, T_SIG_OK, alg, &motivo), "manifesto valido aceito");
  confere(motivo == nullptr, "aceito sem motivo de recusa");
  confere(verifica("v5.32.0", T_SHA, 1234567, T_SIG_OK, alg, &motivo), "prefixo v aceito (contrato v1)");

  // SHA em maiusculas e normalizado para minusculas antes de montar a mensagem.
  std::string shaMaiusc(T_SHA);
  for (auto& c : shaMaiusc) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
  confere(verifica("5.32.0", shaMaiusc.c_str(), 1234567, T_SIG_OK, alg, &motivo), "sha maiusculo normalizado");

  // 3. Cada campo trocado tem de ser recusado (a assinatura cobre todos).
  confere(!verifica("5.32.1", T_SHA, 1234567, T_SIG_OK, alg, &motivo), "versao trocada recusada");
  confere(motivo && std::strcmp(motivo, "ota_signature_invalid") == 0, "motivo = ota_signature_invalid");
  std::string shaTrocado(T_SHA);
  shaTrocado[0] = (shaTrocado[0] == 'a') ? 'b' : 'a';
  confere(!verifica("5.32.0", shaTrocado.c_str(), 1234567, T_SIG_OK, alg, &motivo), "sha trocado recusado");
  confere(!verifica("5.32.0", T_SHA, 1234568, T_SIG_OK, alg, &motivo), "tamanho trocado recusado");
  confere(!verifica("5.32.0", T_SHA, 1234567, T_SIG_OUTRA, alg, &motivo), "assinatura de outra chave recusada");

  // Um bit trocado dentro da assinatura DER (base64 ainda valido).
  std::string sigMexida(T_SIG_OK);
  sigMexida[20] = (sigMexida[20] == 'A') ? 'B' : 'A';
  confere(!verifica("5.32.0", T_SHA, 1234567, sigMexida.c_str(), alg, &motivo), "assinatura com bit trocado recusada");

  // 4. Entradas malformadas: fail-closed.
  confere(!verifica("5.32.0", T_SHA, 1234567, "", alg, &motivo), "sem assinatura recusado");
  confere(motivo && std::strcmp(motivo, "ota_signature_missing") == 0, "motivo = ota_signature_missing");
  confere(!verifica("5.32.0", T_SHA, 1234567, nullptr, alg, &motivo), "assinatura nula recusada");
  confere(!verifica("5.32.0", T_SHA, 1234567, T_SIG_OK, "rsa-sha256", &motivo), "algoritmo desconhecido recusado");
  confere(!verifica("5.32.0", T_SHA, 1234567, "!!!!", alg, &motivo), "base64 invalido recusado");
  confere(!verifica("5.32.0", T_SHA, 1234567, "QUJD", alg, &motivo), "DER curto demais recusado");
  std::string longa(120, 'A');
  confere(!verifica("5.32.0", T_SHA, 1234567, longa.c_str(), alg, &motivo), "base64 longo demais recusado");
  confere(!verifica("5.32", T_SHA, 1234567, T_SIG_OK, alg, &motivo), "versao fora do SemVer recusada");
  confere(!verifica("5.32.0", "abc", 1234567, T_SIG_OK, alg, &motivo), "sha curto recusado");
  confere(!verifica("5.32.0", T_SHA, 0, T_SIG_OK, alg, &motivo), "tamanho zero recusado");

  // 5. Chave publica invalida: recusa, nunca aceita.
  confere(!otaVerifyManifestSignatureWithKeyForTest("-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n",
                                                    "5.32.0", T_SHA, 1234567, T_SIG_OK, alg, &motivo),
          "chave publica invalida recusa");

  // 6. Anti-downgrade (SemVer estrito) que o OTA usa antes de baixar.
  uint16_t a[3], b[3];
  confere(otaParseSemverStrict("5.32.0", a) && otaParseSemverStrict("5.31.0", b) && otaCompareSemver(a, b) == 1,
          "5.32.0 > 5.31.0");
  confere(otaParseSemverStrict("5.31.9", a) && otaParseSemverStrict("5.32.0", b) && otaCompareSemver(a, b) == -1,
          "5.31.9 < 5.32.0 (volta por OTA recusada)");
  confere(otaParseSemverStrict("5.32.1", a) && otaParseSemverStrict("5.32.0", b) && otaCompareSemver(a, b) == 1,
          "5.32.1 > 5.32.0 (rolar para frente)");
  confere(otaParseSemverStrict("5.10.0", a) && otaParseSemverStrict("5.9.0", b) && otaCompareSemver(a, b) == 1,
          "comparacao numerica, nao de texto (5.10 > 5.9)");
  confere(!otaParseSemverStrict("5.32.0-rc1", a), "pre-release recusada");
  confere(!otaParseSemverStrict("5.32.0 ", a), "espaco no fim recusado");
  confere(!otaParseSemverStrict("65536.0.0", a), "componente acima de 65535 recusado");

  std::printf("ota_sig (Mbed TLS %s): %d verificacoes OK, %d falhas\n", MBEDTLS_VERSION_STRING, g_ok, g_falhas);
  return g_falhas == 0 ? 0 : 1;
}
