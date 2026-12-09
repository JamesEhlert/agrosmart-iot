#pragma once

/*
  AgroSmart Precision IoT V5 — secrets template (placeholders only, safe to publish)

  How to use
    1) Copy this file to firmware/include/secrets.h   (secrets.h is git-ignored).
    2) Replace every placeholder below with your own values.
    3) Never commit secrets.h.

  The CI pipeline copies this file to secrets.h to prove that the firmware builds without any
  real secret. A station flashed with these placeholders compiles and boots, but cannot join
  Wi-Fi or AWS IoT Core.
*/

// Wi-Fi network (2.4 GHz; the ESP32 has no 5 GHz radio).
static const char* WIFI_SSID     = "YOUR_WIFI_SSID";
static const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// AWS IoT Core data endpoint (ATS). Get yours with:
//   aws iot describe-endpoint --endpoint-type iot:Data-ATS
static const char* AWS_IOT_ENDPOINT = "YOUR_AWS_IOT_ENDPOINT";

// Topic names kept for reference. The firmware builds per-station topics from THINGNAME
// (agrosmart/v5/<THINGNAME>/telemetry, /command, /ack, /ack_receipt and /presence).
static const char* AWS_IOT_PUBLISH_TOPIC   = "agrosmart/v5/telemetry";
static const char* AWS_IOT_SUBSCRIBE_TOPIC = "agrosmart/v5/command";

// Thing name = device_id. Must match the AWS IoT Thing and the clientId allowed by its policy.
static const char* THINGNAME = "ESP32-AgroSmart-Station-V5";

/*
  Certificates in PEM format, used by
    net.setCACert(AWS_CERT_CA);  net.setCertificate(AWS_CERT_CRT);  net.setPrivateKey(AWS_CERT_PRIVATE);

  Paste the complete PEM text of each file, including its first and last marker lines and
  every line break, between the R"EOF( and )EOF" delimiters:
    AWS_CERT_CA       Amazon Root CA 1
    AWS_CERT_CRT      this station's device certificate
    AWS_CERT_PRIVATE  this station's private key (one key per station; never reuse it)
*/
static const char AWS_CERT_CA[] = R"EOF(
PASTE_AMAZON_ROOT_CA_1_PEM_HERE
)EOF";

static const char AWS_CERT_CRT[] = R"EOF(
PASTE_DEVICE_CERTIFICATE_PEM_HERE
)EOF";

static const char AWS_CERT_PRIVATE[] = R"EOF(
PASTE_DEVICE_PRIVATE_KEY_PEM_HERE
)EOF";
