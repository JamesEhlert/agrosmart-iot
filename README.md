# AgroSmart V5 — Precision Irrigation IoT

[![Web app](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/web.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/web.yml)
[![Firmware](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firmware.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firmware.yml)
[![Cloud functions](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/lambdas.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/lambdas.yml)
[![Firestore rules](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firestore-rules.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firestore-rules.yml)
[![Secret scan](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/security.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/security.yml)
[![Docs](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/docs.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/docs.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/JamesEhlert/agrosmart-iot/badge)](https://scorecard.dev/viewer/?uri=github.com/JamesEhlert/agrosmart-iot)
[![Live demo](https://img.shields.io/badge/live-agrosmart--v5.web.app-2E7D32)](https://agrosmart-v5.web.app/sobre)
![License](https://img.shields.io/badge/license-all%20rights%20reserved-lightgrey)

**End-to-end smart irrigation system**: an ESP32 field station, AWS IoT and a serverless back end, Firebase, and a React dashboard — built with a security-first mindset and tested from the microcontroller to the browser.

**Live project page:** https://agrosmart-v5.web.app/sobre · 🇧🇷 [Leia em português](README.pt-BR.md)

> Academic and portfolio project (started as my Systems Analysis and Development capstone). Not affiliated with the company Agrosmart.

## For reviewers: 3 minutes
1. **See it running:** open the [live project page](https://agrosmart-v5.web.app/sobre). A guest pass lets you operate the real station (temporary and revocable).
2. **Run the tests yourself:** every part of the system has a one-command test suite — see [Run it on your machine](#run-it-on-your-machine). The badges above run the same commands on every release.
3. **Read the reasoning:** [architecture](docs/architecture.md) (full [arc42 architecture with C4 diagrams](docs/arquitetura/README.md) in Portuguese), [security model](docs/security.md) (full [threat model](docs/seguranca/modelo-de-ameacas.md) and [LGPD data inventory](docs/seguranca/privacidade-lgpd.md) in Portuguese), [testing strategy](docs/testing.md) and the [decision records](docs/adr/). Everything is mapped in the [documentation index](docs/README.md).
4. **Check the rules and contracts** (in Portuguese): the [system specification](docs/especificacao/) — business rules, roles and permissions, data model and glossary, each rule linked to the code that enforces it and the test that proves it — and the [API contracts](docs/contratos/) (OpenAPI + AsyncAPI), checked against the code in CI.
5. **See how it is built and run** (in Portuguese): [hardware](docs/hardware/README.md) (parts, pinout, wiring, bench tests), [troubleshooting](docs/solucao-de-problemas.md), [failure modes (FMEA) and runbooks](docs/operacao/README.md), [versioning policy](docs/versionamento.md) and [how the project is developed](CONTRIBUTING.md).

## Screenshots
| Dashboard (desktop) | Operation audit (desktop) |
|---|---|
| ![Real-time dashboard with sensors, weather, irrigation control and station health](docs/images/desktop-monitor.png) | ![Audit of one irrigation command: timeline from request to the station's confirmation](docs/images/desktop-audit.png) |

| Mobile dashboard | Mobile audit: physical button refused by a safety rule |
|---|---|
| <img src="docs/images/mobile-monitor.png" alt="Mobile dashboard with sensors in two columns and bottom navigation" width="300"> | <img src="docs/images/mobile-audit.png" alt="Mobile audit sheet showing a refused button press and its timeline" width="300"> |

## What it does
- Monitors air temperature and humidity (AHT20), **barometric pressure** (BMP280), soil moisture, light, UV and rain in real time.
- Shows the standard **3-hour pressure tendency** and raises a **"rain likely"** alert when the station's own pressure drop agrees with the hourly forecast.
- Opens and closes an irrigation valve from the web, from weekly schedules, or from physical buttons on the station.
- Skips scheduled irrigation when rain is forecast (Open-Meteo) or the rain sensor is wet.
- Keeps a full audit trail: every command is confirmed by the station itself (ACK) and logged.
- Lets recruiters operate the real station with a temporary, revocable guest pass.

## Architecture
```mermaid
flowchart LR
  subgraph Field
    ST[ESP32 station<br/>FreeRTOS · microSD queue]
  end
  subgraph AWS
    IOT[IoT Core<br/>MQTT + mTLS]
    DDB[(DynamoDB<br/>telemetry)]
    API[API Gateway<br/>+ Firebase authorizer]
    L[Lambdas<br/>SendCommand · GetTelemetry · Scheduler · Ack · Presence]
    S3[(S3<br/>signed OTA)]
  end
  subgraph Firebase
    AUTH[Auth]
    FS[(Firestore<br/>devices · commands · history)]
    HOST[Hosting]
  end
  WEB[React dashboard]
  ST -- telemetry --> IOT --> DDB
  WEB -- HTTPS + JWT --> API --> L
  L -- command --> IOT -- command --> ST
  ST -- ACK --> IOT --> L --> FS
  WEB <--> FS
  WEB --> AUTH
  ST -. firmware .-> S3
  HOST --> WEB
```

## Engineering highlights
| Area | What was done |
|---|---|
| Command safety | Every command carries a unique `command_id`; the station deduplicates it (idempotency), so a retry never opens the valve twice |
| Offline resilience | Readings go to a write-ahead queue on microSD and are replayed in order after an outage; a 12-hour outage was audited by sequence number with **1,528/1,528 readings delivered, none lost or duplicated** |
| Physical safety | Maximum valve-open time, safe OFF state on reboot, brownout or lost connection; stale commands are rejected after reconnection |
| Firmware updates | OTA images are signed (ECDSA P-256) and verified before download and before flashing, with automatic rollback; the download runs right after a clean reboot so TLS gets a large contiguous heap block on a board without PSRAM |
| Access control | Device ownership checked on the server for every route (no IDOR); per-user and per-station rate limits; 51 Firestore rules tests in the emulator; guest passes expire and can be revoked |
| Device identity | One X.509 certificate per station, MQTT over mutual TLS, per-thing topics and policies |
| Sensor health | Per-channel fault detection: humidity frozen while temperature moves, and the two independent thermometers (AHT20 vs BMP280) drifting apart |
| Web app | React + TypeScript, lazy-loaded pages with a size budget, dark mode, accessible dialogs, keyboard shortcuts, mobile layout, ~450 automated tests |

## Measured results
| Metric | Value |
|---|---|
| Click → valve open → confirmation | ≈ 1.2 s |
| Valve switching at the pin | ≈ 44 ms |
| Signed OTA (1.19 MB, clean-boot download) | ≈ 60 s |
| 12-hour internet outage | 1,528/1,528 readings delivered after reconnection (≈ 1,500 replayed in 12 min) |
| Web app initial load (gzip) | ≈ 281 KB (CI fails above 300 KB) |
| Security tests | 12/12 MQTT injection attempts rejected · 3/3 OTA tampering attempts rejected |

## Run it on your machine
All commands run from the repository root. No cloud account, board or secret is needed.

| Part | You need | Command | What it checks |
|---|---|---|---|
| Web app | Node.js 22 | `cd apps/web && npm ci && npm test && npm run build` | Unit/component tests, type check, production build, bundle budget |
| Firmware logic | g++ (C++17), Python 3, git | see below | 7 host test suites (fakes for Arduino, FreeRTOS, I²C and SD), prototype, build-flag and link checks |
| Firmware build | [PlatformIO Core](https://platformio.org/install/cli) | `cd firmware/station && cp include/secrets.example.h include/secrets.h && pio run` | Full ESP32 image with placeholder secrets |
| Cloud functions | Python 3.11+, Node.js 20+ | `python -m unittest discover -s cloud/aws/tests -p "test_*.py"` + `pip install -r cloud/aws/tests/requirements-dev.txt && python -m pytest cloud/aws/tests/caracterizacao` | Lambdas with fake Firestore, IoT and DynamoDB clients |
| Firestore rules | Node.js 22, Java 21 | `bash cloud/firebase/rules-tests/run_testes.sh` | 51 rules tests on the local emulator (demo project) |

Firmware logic tests (they only need the ArduinoJson headers, pinned to the same version as the firmware):
```bash
git clone --depth 1 --branch v6.21.5 https://github.com/bblanchon/ArduinoJson.git /tmp/ArduinoJson
ARDUINOJSON_SRC=/tmp/ArduinoJson/src bash firmware/station/test_host/rodar_todos.sh
```
On Windows, run the bash commands in WSL or Git Bash (PlatformIO and the web app also work natively). Test names and output are mostly in Brazilian Portuguese, my native language.

## Repository layout
```
apps/web/                    React dashboard (Vite, TanStack Query, Zod, ECharts, Tailwind) + Vitest suites
firmware/station/            ESP32 firmware (PlatformIO, Arduino, FreeRTOS)
firmware/station/test_host/  Firmware logic tests on the PC (g++), with fakes and build checks
cloud/aws/lambdas/           AWS Lambda functions (Python) and the Firebase authorizer (Node.js)
cloud/aws/tests/             Lambda unit and characterization tests (no AWS access)
cloud/aws/layers/            Exact Python libraries of the deployed Lambda layer (watched by Dependabot)
cloud/firebase/              Firestore security rules and their emulator test suite
docs/                        Architecture, security, testing strategy and decision records
docs/especificacao/          System specification: business rules, permissions, data model (Portuguese)
docs/contratos/              API contracts: OpenAPI (REST) and AsyncAPI (MQTT), checked against the code
docs/seguranca/              Threat model (STRIDE + data-flow diagram) and personal-data inventory (LGPD)
docs/hardware/               Station hardware: bill of materials, pinout, wiring, power, bench tests
docs/operacao/               Failure modes (FMEA) and operator runbooks (Portuguese)
.github/workflows/           CI: web, firmware, cloud functions, Firestore rules, secret scan, docs,
                             OpenSSF Scorecard and SBOM export (every action pinned by commit SHA)
```
Secrets, certificates, account IDs and endpoints are **not** in this repository. Configuration values are placeholders, and `firmware/station/include/secrets.example.h` shows exactly what a real station needs.

## Challenges and lessons learned
| Problem found | What I learned and changed |
|---|---|
| The readings page fired ~500 requests in 20 s and hit rate limits | A React effect depended on a list rebuilt on every render. Memoized it, added a circuit breaker (max 12 queries per 10 s) and a test that reproduces the loop |
| OTA updates sometimes left less than 16 KB of RAM during the TLS handshake | The ESP32 heap never defragments. The station now saves the update job, reboots, and downloads before anything else connects: the largest free block went from ~35 KB to ~82 KB |
| Two simultaneous confirmations caused write contention in Firestore (HTTP 409) | Added a transaction retry with jittered backoff only for contention errors; later confirmations ran with 0 errors |
| The old air sensor got stuck near 100% humidity and nothing flagged it | Replaced it with AHT20 + BMP280 and added per-channel checks: frozen humidity while temperature moves, and two independent thermometers that must agree |
| A multi-cloud release was applied in the wrong order and broke the guest view for a few minutes | Rolled back cleanly using the restore-point tag every release creates, and adopted a rule: a new web release must keep working with the previous cloud configuration |
| My owner e-mail was hard-coded in a cloud function | Built the exporter that publishes this repository and blocks personal values and secrets before anything leaves the private repo |

## How AI was used
AI assistants generated a large part of the code. I defined the requirements and architecture, reviewed every change, ran the tests on real hardware and cloud resources, audited security, and made the decisions. This repository is published by an automated exporter that blocks secrets and personal data before anything leaves my private repository.

## Roadmap
- **Now:** field installation in the garden; backup battery monitoring (already supported in the firmware).
- **Next:** hourly/daily aggregates for long-range charts; alerts delivered outside the dashboard.
- **Future (V6):** more local autonomy, data engineering (bronze/silver/gold) and BI dashboards.

## Author
**James Rafael Ehlert Reinard** — [LinkedIn](https://www.linkedin.com/in/james-ehlert-reinard/) · [GitHub](https://github.com/JamesEhlert)

Copyright © 2026 James Rafael Ehlert Reinard. All rights reserved. See [LICENSE](LICENSE).
