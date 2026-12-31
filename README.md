# AgroSmart V5 — Precision Irrigation IoT

[![Web app](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/web.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/web.yml)
[![Firmware](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firmware.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firmware.yml)
[![Cloud functions](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/lambdas.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/lambdas.yml)
[![Firestore rules](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firestore-rules.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/firestore-rules.yml)
[![Secret scan](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/security.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/security.yml)
[![Docs](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/docs.yml/badge.svg)](https://github.com/JamesEhlert/agrosmart-iot/actions/workflows/docs.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/JamesEhlert/agrosmart-iot/badge)](https://scorecard.dev/viewer/?uri=github.com/JamesEhlert/agrosmart-iot)
[![Latest release](https://img.shields.io/github/v/release/JamesEhlert/agrosmart-iot?display_name=tag&label=release)](https://github.com/JamesEhlert/agrosmart-iot/releases)
[![Live demo](https://img.shields.io/badge/live-agrosmart--v5.web.app-2E7D32)](https://agrosmart-v5.web.app/sobre)
![License](https://img.shields.io/badge/license-all%20rights%20reserved-lightgrey)

**End-to-end smart irrigation system**: an ESP32 field station, AWS IoT and a serverless back end, Firebase, and a React dashboard — built with a security-first mindset and tested from the microcontroller to the browser.

**Live project page:** https://agrosmart-v5.web.app/sobre · 🇧🇷 [Leia em português](README.pt-BR.md)

> Academic and portfolio project (started as my Systems Analysis and Development capstone). Not affiliated with the company Agrosmart.

## In 60 seconds
A **working** irrigation system, not a mock-up: an ESP32 station with real sensors switching a real relay (an LED
stands in for the 220 V solenoid valve until the permanent garden installation), AWS IoT and serverless functions,
Firebase and a React dashboard. You can operate the real station with a temporary guest pass.
It is built like production software: each claim below points to a test, a measurement or a decision.

![Animation: how a command travels from the click to the valve and back as a confirmation](docs/images/command-flow.en.gif)

| What is proven | Result | Evidence |
|---|---|---|
| No reading lost in a 12.3 h internet outage (bench test) | **1,528/1,528** readings delivered after reconnection, 0 duplicates, checked by sequence number | [Case study 2](docs/estudos-de-caso.md#2-40-horas-sem-internet-e-as-duas-leituras-que-faltaram) |
| A repeated command runs once (tested on the server, the station and the bench) | duplicate confirmations recognised, 0 extra valve openings | [ADR 0002](docs/adr/0002-idempotent-commands-with-durable-ack.md) |
| Click → valve → confirmation from the station | ≈ **1.2 s** (bench, 8 Dec 2026; percentiles from real use are planned) | [Quality scenario Q-05](docs/arquitetura/README.md) |
| A tampered firmware update is refused | signed (ECDSA P-256); in the security test **3/3** tampered images rejected; automatic rollback | [ADR 0004](docs/adr/0004-signed-ota-without-secure-boot.md) |
| A 4,100-line function split in production safely | 0 behaviour tests changed, 0 errors after each deploy | [Case study 4](docs/estudos-de-caso.md#4-dividir-4100-linhas-em-produção-provando-que-nada-mudou) |
| Someone is told when the station goes silent | e-mail ≈ 25 min after the last reading (measured on 11 Dec 2026), and again when it is back | [Failure modes, FM-09](docs/operacao/modos-de-falha.md) |

**Pick your path**
- **1 minute:** the [one-page poster](docs/poster/poster.en.pdf), the screenshots below ([every screen](docs/telas.md), desktop and phone), or open the [live project page](https://agrosmart-v5.web.app/sobre): an interactive
  architecture map and a "what if…?" failure simulator, in Portuguese, no login needed.
- **10 minutes:** nine [case studies](docs/estudos-de-caso.md) (problem → decision → measured result → proof)
  and the [architecture diagrams](docs/arquitetura/README.md). Both in Portuguese.
- **30 minutes:** [run the tests yourself](#run-it-on-your-machine), then read the
  [threat model](docs/seguranca/modelo-de-ameacas.md) and the [failure analysis](docs/operacao/modos-de-falha.md).
- **Every version:** [Releases](https://github.com/JamesEhlert/agrosmart-iot/releases), each with notes,
  the source archive and a signed build provenance.

## Screenshots
Rendered from the web app's code by an automated browser with **sample data** (fictitious station, place and user;
no production access), so they always match the current version. **All screens**, desktop and phone, are in the
[screen gallery](docs/telas.md) (Portuguese).

| Dashboard (desktop) | Operation audit (desktop) |
|---|---|
| ![Real-time dashboard with sensors, weather, irrigation control, water and station health](docs/images/telas/computador/10-monitor.png) | ![Audit of one irrigation command: timeline from request to the station's confirmation, with estimated litres](docs/images/telas/computador/41-auditoria.png) |

| Mobile dashboard | Irrigation confirmed by the station (mobile) |
|---|---|
| <img src="docs/images/telas/celular/10-monitor.png" alt="Mobile dashboard with sensors in two columns and bottom navigation" width="300"> | <img src="docs/images/telas/celular/12-monitor-regando.png" alt="Mobile irrigation card showing the station's confirmation and the stop button" width="300"> |

## For reviewers: where to look
1. **Run the tests yourself:** every part of the system has a one-command test suite — see [Run it on your machine](#run-it-on-your-machine). The badges above run the same commands on every release.
2. **Read the reasoning:** [case studies](docs/estudos-de-caso.md) (Portuguese), [architecture](docs/architecture.md) (full [arc42 architecture with C4 diagrams](docs/arquitetura/README.md) in Portuguese), [security model](docs/security.md) (full [threat model](docs/seguranca/modelo-de-ameacas.md) and [LGPD data inventory](docs/seguranca/privacidade-lgpd.md) in Portuguese), [testing strategy](docs/testing.md) and the [decision records](docs/adr/). Everything is mapped in the [documentation index](docs/README.md).
3. **Check the rules and contracts** (in Portuguese): the [system specification](docs/especificacao/) — business rules, roles and permissions, data model and glossary, each rule linked to the code that enforces it and the test that proves it — and the [API contracts](docs/contratos/) (OpenAPI + AsyncAPI), checked against the code in CI.
4. **See how it is built and run** (in Portuguese): [hardware](docs/hardware/README.md) (parts, pinout, [wiring schematic](docs/hardware/esquema-eletrico.svg) checked against the firmware, bench tests), [troubleshooting](docs/solucao-de-problemas.md), [failure modes (FMEA) and runbooks](docs/operacao/README.md), [versioning policy](docs/versionamento.md) and [how the project is developed](CONTRIBUTING.md).

## What it does
- Monitors air temperature and humidity (AHT20), **barometric pressure** (BMP280), soil moisture, light, UV and rain in real time.
- Shows the standard **3-hour pressure tendency** and raises a **"rain likely"** alert when the station's own pressure drop agrees with the hourly forecast.
- Opens and closes an irrigation valve from the web, from weekly schedules, or from physical buttons on the station.
- Skips scheduled irrigation when rain is forecast (Open-Meteo) or the rain sensor is wet.
- Keeps a full audit trail: every command is confirmed by the station itself (ACK) and logged.
- Estimates the water used by every watering (calibrated flow rate × valve-open time measured by the station) and shows it per watering and per day.
- Charts any period, from the last 6 hours to a whole year, from 15-minute summaries computed in the cloud.
- Lets recruiters operate the real station with a temporary, revocable guest pass.

## Tech stack
| Layer | Technologies |
|---|---|
| Device | ESP32 (C++17, Arduino core, FreeRTOS tasks), PlatformIO, MQTT over mutual TLS, microSD write-ahead queue, NVS, signed OTA (ECDSA P-256), external ESP32-C3 watchdog |
| Cloud (AWS, `us-east-2`) | IoT Core (rules, per-thing policies), Lambda (Python, Node.js authorizer), API Gateway, DynamoDB (+ Streams), S3, CloudWatch alarms, SNS e-mail |
| Firebase | Authentication (Google + custom tokens for guests), Firestore with security rules, Hosting |
| Web | React 18, TypeScript, Vite, TanStack Query, Zod, ECharts, Tailwind CSS |
| Quality | Vitest, Playwright (end to end and [generated screenshots](docs/telas.md)), unittest/pytest with fakes and characterization tests, Firestore emulator, g++ host tests with AddressSanitizer/UBSan and fault injection, OpenAPI/AsyncAPI contracts checked in CI |
| Delivery and security | GitHub Actions (actions pinned by SHA), gitleaks, OpenSSF Scorecard, SBOM, signed build provenance, Dependabot, Docker test image, allowlist-based public exporter |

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
    L[Lambdas<br/>SendCommand · GetTelemetry · Scheduler · Ack · Presence · Rollup]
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
| Command safety | Every command carries a unique `command_id`; the server and the station both deduplicate it (idempotency), and an "on" command expires after 45 s, so a retry does not open the valve twice |
| Offline resilience | Readings go to a write-ahead queue on microSD and are replayed in order after an outage. A 40.7-hour outage with two power cuts was audited by sequence number: **all 4,862 stored readings were delivered, none duplicated**. The audit also found 2 readings that a planned restart had dropped before they were stored ([case 2](docs/estudos-de-caso.md)) |
| Physical safety | Maximum valve-open time, safe OFF state on reboot, brownout or lost connection; stale commands are rejected after reconnection |
| Firmware updates | OTA images are signed (ECDSA P-256) and verified before download and before flashing, with automatic rollback; the download runs right after a clean reboot so TLS gets a large contiguous heap block on a board without PSRAM |
| Access control | Device ownership checked on the server for every route (no IDOR); per-user and per-station rate limits; 67 Firestore rules tests in the emulator; guest passes expire and can be revoked |
| Device identity | One X.509 certificate per station, MQTT over mutual TLS, per-thing topics and policies |
| Sensor health | Per-channel fault detection: humidity frozen while temperature moves, and the two independent thermometers (AHT20 vs BMP280) drifting apart |
| Time-series data | Raw readings are never deleted; a stream-triggered function keeps idempotent 15-minute rollups (count, mean, min, max), so a one-year chart reads about 365 items instead of about a million and still shows real spikes ([ADR 0017](docs/adr/0017-fifteen-minute-rollups-for-long-charts.md)) |
| Web app | React + TypeScript, lazy-loaded pages with a size budget, dark mode, accessible dialogs, keyboard shortcuts, mobile layout, 1059 unit, component and contract tests (web 5.91.0) plus end-to-end tests in a real browser, including 320 px and axe accessibility guards |

## Measured results
| Metric | Value |
|---|---|
| Click → valve open → confirmation | ≈ 1.2 s (bench, 8 Dec 2026) |
| Valve switching at the pin | ≈ 44 ms |
| Signed OTA (1.19 MB, clean-boot download) | ≈ 60 s |
| 12.3-hour internet outage (planned) | 1,528/1,528 readings delivered after reconnection (≈ 1,500 replayed in 12 min) |
| 40.7-hour internet outage (real, 27 Dec 2026) | 4,862/4,862 stored readings delivered in 40 min, 0 duplicated; 2 more were lost before being stored, fix written |
| Web app initial load (gzip) | ≈ 144 KB on the login and About pages; Firestore loads only after sign-in (CI fails above 180 KB) |
| Security tests | 12/12 MQTT injection attempts rejected · 3/3 OTA tampering attempts rejected |

## Run it on your machine
All commands run from the repository root. No cloud account, board or secret is needed.

**Everything with one command (Docker):** the test image has the same tool versions as CI (Node.js 22,
Python 3.11, Java 21, g++, PlatformIO with the ESP32 toolchain) and runs every suite below except the browser one.
With [dev containers](https://containers.dev/), "Reopen in Container" gives you the same environment in the editor.
```bash
docker compose run --rm testes          # everything (first run downloads the tools: a few minutes)
docker compose run --rm testes rapido   # everything except the ESP32 build and the sanitizers
```
It ends with a summary table and exit code 0 only if every suite passed. Without Docker, run any part on
its own:

| Part | You need | Command | What it checks |
|---|---|---|---|
| Web app | Node.js 22 | `cd apps/web && npm ci && npm test && npm run build` | Unit/component tests, type check, production build, bundle budget |
| Web app, end to end | Node.js 22 | `cd apps/web && npx playwright install chromium && npm run test:e2e` | The guest demo in a real browser (desktop and phone) with fake Firebase and API; no station or cloud ([details](docs/testing.md#end-to-end-tests-of-the-guest-demo-playwright)) |
| Firmware logic | g++ (C++17), Python 3, git | see below | More than 20 host test programs (fakes for Arduino, FreeRTOS, I²C and SD): valve, commands, durable ACK, SD queue with power cuts, health supervisor, OTA signature; plus prototype, build-flag and link checks |
| Firmware build | [PlatformIO Core](https://platformio.org/install/cli) | `cd firmware/station && cp include/secrets.example.h include/secrets.h && pio run` | Full ESP32 image with placeholder secrets |
| Cloud functions | Python 3.11+, Node.js 20+ | `python -m unittest discover -s cloud/aws/tests -p "test_*.py"` + `pip install --require-hashes -r cloud/aws/tests/requirements-dev.txt && python -m pytest cloud/aws/tests/caracterizacao` | Lambdas with fake Firestore, IoT and DynamoDB clients |
| Firestore rules | Node.js 22, Java 21 | `bash cloud/firebase/rules-tests/run_testes.sh` | 67 rules tests on the local emulator (demo project) |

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
firmware/supervisor-c3/      External ESP32-C3 watchdog that restarts a frozen station, with its own host tests
firmware/station/test_host/  Firmware logic tests on the PC (g++), with fakes and build checks
cloud/aws/lambdas/           AWS Lambda functions (Python) and the Firebase authorizer (Node.js)
cloud/aws/tests/             Lambda unit and characterization tests (no AWS access)
cloud/aws/layers/            Exact Python libraries of the deployed Lambda layer (watched by Dependabot)
cloud/firebase/              Firestore security rules and their emulator test suite
docs/                        Architecture, security, testing strategy and decision records
docs/especificacao/          System specification: business rules, permissions, data model (Portuguese)
docs/contratos/              API contracts: OpenAPI (REST) and AsyncAPI (MQTT), checked against the code
docs/seguranca/              Threat model (STRIDE + data-flow diagram) and personal-data inventory (LGPD)
docs/hardware/               Station hardware: bill of materials, pinout, generated wiring schematic, bench tests
docs/operacao/               Failure modes (FMEA) and operator runbooks (Portuguese)
docs/estudos-de-caso.md      Nine real problems, each with the measured result and its evidence (Portuguese)
.github/workflows/           CI: web, firmware, cloud functions, Firestore rules, secret scan, docs,
                             lint and coverage, daily live site check, OpenSSF Scorecard, SBOM export and
                             signed releases (actions pinned by SHA)
.github/scripts/             Release notes generator (from CHANGELOG.md) and its tests
tools/qa/                    Coverage floor, file size ceiling, documented clocks, end-of-support calendar, live site check
```
Secrets, certificates, account IDs and endpoints are **not** in this repository. Configuration values are placeholders, and `firmware/station/include/secrets.example.h` shows exactly what a real station needs.

## Challenges and lessons learned
The full stories, each with its evidence, are in the [case studies](docs/estudos-de-caso.md) (Portuguese).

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
- **Now (Dec 2026):** field installation in the garden, on mains power, with the firmware that already passed over-the-air updates with the router dropping mid-download; then the backup battery (power-state firmware) and the external ESP32-C3 watchdog (the station side is already in firmware 5.35.0).
- **Done in December:** 15-minute rollups live, so month and year charts stay light ([ADR 0017](docs/adr/0017-fifteen-minute-rollups-for-long-charts.md)); water use per watering on the dashboard (estimated from a calibrated flow rate); screenshots of every screen generated from the code ([gallery](docs/telas.md)).
- **Next:** more alerts by e-mail (the station-offline alarm is live), a real flow sensor to measure the litres instead of estimating them, and a power-saving mode for the backup battery.
- **Future (V6):** more local autonomy and a real data platform: immutable bronze files, a validated silver layer, a dimensional gold layer, BI dashboards and data science (anomaly detection, soil-moisture forecast, watering recommendations that only suggest). The phased plan, with what each phase must prove, is in [data platform: today and the V6 plan](docs/arquitetura/plataforma-de-dados.md) (Portuguese).

## Author
**James Rafael Ehlert Reinard** — [LinkedIn](https://www.linkedin.com/in/james-ehlert-reinard/) · [GitHub](https://github.com/JamesEhlert)

Copyright © 2026 James Rafael Ehlert Reinard. All rights reserved. See [LICENSE](LICENSE).
