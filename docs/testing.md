# Testing strategy

The system moves water through a real valve, so a bug can flood a garden or leave it dry. Tests are
layered so that each risk is caught as early and as cheaply as possible: pure logic on the PC first,
then the cloud functions and security rules with fakes and emulators, then the real board on the
bench, with measurements recorded in UTC.

| Layer | Where | Runs on | Command |
|---|---|---|---|
| Web app | `apps/web/src/test/` | Node.js (Vitest) | `cd apps/web && npm test` |
| Web app, end to end | `apps/web/e2e/` | Playwright + Chromium (desktop and phone), fake Firebase and API | `cd apps/web && npx playwright install chromium && npm run test:e2e` |
| Firmware logic | `firmware/station/test_host/` | g++ on the PC, no board | `bash firmware/station/test_host/rodar_todos.sh` |
| Watchdog logic (ESP32-C3) | `firmware/supervisor-c3/test_host/` | g++ on the PC, no board | `bash firmware/supervisor-c3/test_host/rodar_todos.sh` |
| Firmware build | `firmware/station/`, `firmware/supervisor-c3/` | PlatformIO | `pio run` with `secrets.example.h` |
| Cloud functions | `cloud/aws/tests/` | Python `unittest` + `pytest` (characterization), no AWS access | `python -m unittest discover -s cloud/aws/tests -p "test_*.py"` + `pip install -r cloud/aws/tests/requirements-dev.txt && python -m pytest cloud/aws/tests/caracterizacao` |
| Security rules | `cloud/firebase/rules-tests/` | Firestore emulator (demo project) | `bash cloud/firebase/rules-tests/run_testes.sh` |
| Hardware and cloud | bench station + production cloud | real ESP32, real AWS and Firebase | serial logs, DynamoDB audits (below) |

Every row except the last runs in GitHub Actions on each release (see the badges in the README) and once a week,
so a change outside this repository (a toolchain, a runner image) shows up even when nothing is published.

## Everything with one command (Docker)
`docker compose run --rm testes` builds the test image (`tools/dev/Dockerfile`) and runs
`tools/dev/testar.sh` inside it: the same commands as the CI workflows, in this order — cloud functions,
Firestore rules, web app (tests, build, bundle budget), documentation checks, firmware host tests, the same
tests under AddressSanitizer + UndefinedBehaviorSanitizer, and the ESP32 build with placeholder secrets. The
ESP32-C3 watchdog tests run right after the station's.
`docker compose run --rm testes rapido` skips the last two; `docker compose run --rm testes nuvem site`
runs only the suites named.

- **Same versions as CI:** Ubuntu 24.04 with g++ 13 (the GitHub runner), Node.js 22, Python 3.11 (the Lambda
  runtime), Java 21, the PlatformIO and Python
  test packages from the same hash-pinned lists, ArduinoJson v6.21.5, the npm lock files. The Firestore
  emulator is downloaded while the image is built; the rules suite still installs its npm packages on its first
  run, so that run needs the network.
- **What stays in CI only:**

  | Check | Why it is not in the image |
  |---|---|
  | End-to-end browser tests | They need Chromium; one command installs it (table above) |
  | gitleaks, CodeQL, OpenSSF Scorecard | They read the Git history or GitHub's own data |
  | Lint, coverage floor, vulnerability scan (`quality.yml`) | They check the code, not the behaviour; each is one command in `tools/qa/` or `ruff check .` |
  | Arduino core 3 build and ESP32-C3 build | Each needs another toolchain of about 1 GB |

- **Layers from stable to volatile:** tools, then pinned dependencies, then the code. Changing only code
  rebuilds in seconds.
- **No secrets inside:** `.dockerignore` keeps out `secrets.h`, `.env` files, keys and certificates even if a
  local copy has them; the firmware build copies `secrets.example.h` and refuses to run if a real
  `secrets.h` is present. Nothing talks to AWS, Firebase or the station.
- **Why the same OS matters:** the first build used Debian 12 (g++ 12). With the sanitizers on, g++ 12
  reported a false `-Wformat-truncation` in a test that passes a deliberately small buffer, while the CI's
  g++ 13 does not — exactly the "works on my machine" difference the image exists to remove. The base is
  now the runner's own Ubuntu 24.04.
- **Editor:** `.devcontainer/` opens the same image in VS Code or GitHub Codespaces.
- **It verifies, it does not run the product:** the reason is in [ADR 0018](adr/0018-docker-verifies-it-does-not-run-the-system.md).
- **It does not rot:** the "Test image" workflow builds it and runs every suite on `main` and every Monday.
- **Windows:** install Docker Desktop (free for personal use; it uses WSL 2), open a terminal in the
  repository folder and run the same command.

## Quality gates and upkeep
`quality.yml` and `live-check.yml` keep watch over what the suites do not see. Each line is a small script in
`tools/qa/`, with its own tests, that runs on any PC:

| Gate | What fails |
|---|---|
| Lint (`ruff.toml`, cppcheck, actionlint, zizmor) | Defect rules only, no style: undefined names, unused code, out-of-bounds and uninitialised C++, unsafe workflow patterns |
| Coverage floor per Lambda file (`conferir_cobertura.py`) | A file that drops below its recorded floor. The floor is what exists today, not a target |
| Source file ceiling (`tamanho_arquivos.py`) | A new file above 1,500 lines, or one of the listed exceptions growing |
| Documented clocks (`conferir_relogios.py`) | A deadline in [state machines and clocks](especificacao/maquinas-de-estado.md) that differs from the code |
| Rule traceability (`rastreabilidade.py`) | A business rule without a test that does not say so, or that points to a test that no longer exists |
| End-of-support calendar (`calendario.py`) | A runtime, toolchain or certificate past its date without a recorded decision; warns 120 days before |
| Static RAM of the firmware (`firmware.yml`) | A build that leaves less room for the heap than TLS needs |
| Live site (`vigia_site.py`, daily) | The published site, its security headers, the 401 of the API without a token or its CORS answer to another site |

## Firmware: test the logic without the board
Decision rules live in small modules under `firmware/station/include/core/` and `src/core/`
(command parsing, durable ACK outbox, valve controller, reboot guard, sensor health, OTA clean
boot, BMP280 compensation, battery math, telemetry JSON budget). The FreeRTOS tasks only call
them. That keeps the rules deterministic and testable on a PC:

- **Fakes instead of hardware.** `test_host/*/mocks` provide just enough of Arduino, FreeRTOS,
  `Wire` (with a register-level fake BMP280), `SD`, MQTT and NVS to run the real source files.
  The real microSD write-ahead log (`sd_telemetry_wal.cpp`) runs against an in-memory FAT with
  injected faults: failed mounts, writes that report success but never reach the card, a tail cut
  by a power loss, a full queue and refused renames.
- **Datasheet checks.** The BMP280 integer compensation is compared with the example in the Bosch
  datasheet (25.08 °C, 1006.53 hPa).
- **Build guards.** `verificar_declaracoes.py` flags a function prototype copied into a `.cpp` that
  no longer matches its header. `verificar_flags.py` checks that the version and feature flags in
  `platformio.ini` agree with the firmware defaults. `link/checar_link.sh` compiles every firmware source
  file (27 in December 2026) with `-Werror` against stub libraries and reports any call that would fail at link time.
  It also proves that the public `secrets.example.h` compiles. That check exists because a real
  build once passed the syntax check and failed in the linker.
- **Sanitizers.** CI runs the same suites a second time compiled with AddressSanitizer and
  UndefinedBehaviorSanitizer (buffer overflows, use-after-free, leaks, undefined behaviour). One
  exception is documented in the workflow: the BMP280 compensation is the datasheet's reference
  code and left-shifts negative values, which the sanitizer reports; it is tracked for the next
  firmware release.

## Web app
Vitest covers schemas (Zod parsing of every telemetry field, including missing and out-of-range
values), pure models (pressure tendency, rain risk, notifications, schedule conflicts, CSV export
with formula-injection protection), API clients with mocked `fetch`, and contracts on the source
itself (for example: a guest never sees the delete action, no page imports a forbidden collection,
the dark theme stays in sync with the color classes, color pairs keep a minimum contrast). ESLint
(typescript-eslint, React hooks and jsx-a11y) runs first with zero warnings allowed; since web 5.90.0 it also
enforces the layers (a feature never imports from `app/` or `pages/`) and forbids browser dialogs.

The production build has a **size budget** (`apps/web/scripts/check-budget.mjs`): it fails if the initial
JavaScript exceeds 180 KB gzip (it is about 144 KB since web 5.89.0), if any page exceeds 60 KB, or if the
signed-in Monitor exceeds 350 KB. Since web 5.89.0 the Firestore SDK loads only after sign-in, and two guards keep
it that way: the build fails if Firestore is reachable from what the first screen loads, and a unit test walks
the static import graph from the entry file and fails if it reaches Firestore or the signed-in frame.

`npm run perf:lab` (`apps/web/scripts/medir-abertura.mjs`, since web 5.90.0) times the two public pages on a
simulated phone (4× slower CPU, 1.6 Mbps, 150 ms latency, cold cache) against the production build and prints the
largest paint, first paint and layout shift. It is a local comparison tool and **not** a CI gate: timing on shared
runners varies too much to fail a build, so the size budget above is what blocks a regression.

Since web 5.87.0 the valve command is also tested **by running the real hook** (`valvula_comando_hook.test.ts`,
mounted with `jsdom`, cloud calls replaced by stubs): two requests in a row send one command, a confirmation
of "on" never confirms a stop, and leaving the screen mid-wait keeps listening for the same command without
resending it. These tests came from a mutation check: six faults were planted on purpose and three slipped
through the suite; each of the three now fails at least one test.

Since web 5.88.0 the valve **card** is mounted too (`valvula_rajada_toques.test.ts`): the test replays a tap
sequence taken from the diagnostic log of a real manual test (start accepted, then taps landing 0.17 s and 0.05 s
after the button re-enabled with the opposite action) and checks that a burst of taps sends one command, that
"stop" works on the first tap after a short pause, and that a burst can never hold "stop" for more than two
seconds.

### End-to-end tests of the guest demo (Playwright)
The same site a recruiter opens is started on `localhost` and driven by a real browser (Chromium), once
as a desktop (1440 × 900) and once as a phone (Pixel 7). **No station, cloud account or secret is needed:**

- `apps/web/e2e/vite.e2e.config.ts` builds the real app but swaps `firebase/app`, `firebase/auth` and
  `firebase/firestore` for in-memory fakes (`apps/web/e2e/fakes/`). The production build never sees them.
- The API points at a non-existent `.invalid` address that the test answers itself. Every request to any
  other host is blocked and recorded, and the test fails if one happened, so a run can never touch
  production.
- Data is fictitious (`apps/web/e2e/fixtures.ts`): example station, example coordinates, example names.

What it proves (33 scenarios; 28 run on both screen sizes and 5 on one only = 61 runs):

| Scenario | What must happen |
|---|---|
| Guest redeems a pass, turns the valve on and off | The Monitor shows the request, then the station's confirmation, then the valve closed |
| Confirmation arrives through the real-time listener | The fake Firestore pushes the update; the 30 s fallback query is not what makes the test pass |
| No answer from the station | The top of the Monitor stays "uncertain" together with the valve card, never "all good" |
| Wrong pass code | The warning appears and the guest does not get in |
| Guest settings | Read-only, without the owner's location name |
| Display adjusted too fast | The server's 429 message is shown as it came |
| Back to the tab after 10 minutes (fake clock, hidden tab) | No false "no recent readings" alert while the station is up |
| The station really stopped while the tab was hidden | The alert shows as soon as the tab is visible again |
| Notification panel | Mark all as read, dismiss one, clear all, survive a reload, bring back, and a click lands on the event in the audit log; no command is ever sent |
| Side menu (desktop only) | Folds to 72 px, the page gains the width, the choice survives a reload and a page change, and the `[` key reopens it |
| About page | The diagrams announce they are interactive, the tapped piece shows its detail card inside the viewport, and long lists open and close |
| Overlapping schedules: owner | The clash shows while typing (days marked, the other schedule named); saving an active schedule on top of another writes nothing; "Use HH:MM" picks the next free time and saves |
| Overlapping schedules: duplicate | The copy opens at the next free time, not on top of the original |
| Overlapping schedules: old clashes | Clashes saved before 5.84.0 are listed with "Resolve"; a paused schedule cannot be switched on while it clashes |
| Overlapping schedules: guest | The guest cannot place a schedule on top of the owner's; at the suggested time it is created in the session slot |
| Water use: owner | The "Water" card shows today, 7 days and the water saved, the flow with its margin and the bench notice; the explanation opens; the audit log shows the litres of the watering; nothing is written |
| Water use: guest | Same totals; the flow comes from the last watering in the log (the guest never reads the calibration); no command is sent |
| Leaving the Monitor while a command waits (web 5.87.0) | Start watering, go to Charts, the station confirms meanwhile, come back: the Monitor shows "watering", not a stuck "not confirmed", and exactly one command was sent |
| Leaving the Monitor and the station never answers | Back on the Monitor the doubt and the safety-stop shortcut are still there; nothing is resent |
| Expired session while fetching readings | The banner and the top card say "session expired" with a sign-in button; the station is not blamed |
| Reading without the soil moisture field | The top card says "soil without a reading"; it never shows 0 % or "all good" |
| Rapid taps on the valve button (web 5.88.0) | Tapping every 150 ms while the station confirms sends exactly one "on"; after a short pause "stop" works on the first tap; tapping on after the stop never starts another watering |
| Closing a dialog | After closing the schedule form and the station picker with Esc, focus is back on the button that opened them |
| Login opens on the Guest tab (web 5.89.0) | A first-time visitor lands on the Guest tab, which is the left one; nothing is requested from any other host |
| Unsaved settings | Switching tabs in Settings with an unsaved change asks first; "keep editing" keeps what was typed, "discard" switches, and nothing is written |
| Leaving Settings by a menu link (web 5.90.0) | With an unsaved change, a menu link asks first; "keep editing" stays on the page with what was typed, "discard and leave" goes to the other page, and nothing is written |
| Station on battery (web 5.91.0) | With firmware 5.36.0 fields saying "no mains", the top card, the health card and the line under the valve button say so; pressing start still sends the command and the station's refusal appears in plain language; no sideways scroll and no serious axe violation with the details open |
| Schedule changed on another device | The edit form is open, another device changes the same schedule, and saving writes nothing and names what changed; saving again overwrites knowingly |
| 320 px wide: owner screens | No screen of the signed-in area scrolls sideways at 320 px |
| 320 px wide and axe: public screens | Login and About do not scroll sideways at 320 px and axe finds no serious or critical violation (WCAG 2.1 A and AA) |
| axe: owner screens, dark theme | No serious or critical violation on the 8 screens of the signed-in area (Monitor, Charts, Readings, Schedules, Logs, Settings, About and the design page) |
| axe: owner screens, light theme | Same check with the light theme, where small coloured text is most likely to lose contrast |
| Deep link without a session | Opening `/charts` signed out lands on the login (which has a `main` landmark and one visible level-1 heading) and, after signing in, on `/charts` |

How to run it:
```bash
cd apps/web
npm ci
npx playwright install chromium   # once; on Linux CI add --with-deps for the system libraries
npm run test:e2e                  # both screen sizes; add --project=computador or --project=celular for one
```
The test starts the dev server on port 5199 by itself (the port must be free). On a failure, Playwright saves
a screenshot in `apps/web/test-results/`. CI runs the same command in the "Web" workflow. The Docker test
image has no browser yet, so `docker compose run --rm testes` does not run this suite.

## Cloud functions and rules
- **Lambdas** are loaded straight from their source files with fake `firebase_admin`, `boto3` and IoT
  clients. Suites cover per-user and per-station rate limits, OTA command robustness, the station
  presence handler and the display-button burst ACK.
- **Business-rule tests** (`cloud/aws/tests/caracterizacao/test_regras_sendcommand.py` and
  `test_regras_agendador.py`, 73 tests, pytest) prove one rule each, named after it (`test_rn005_...`):
  allowed actions, 1–900 s duration, command validity (45 s for ON, 120 s for the others), busy valve and "OFF is always accepted", per-station
  burst guard, OTA lock, the scheduler's decision chain and its order, fail-closed telemetry, the per-run
  limits, Open-Meteo outages and the unconfirmed-command sweep. Each was checked against deliberately broken
  code (14 of 14 mutations caught) and against a frozen clock, so no test depends on how fast the runner is.
- **Characterization tests** (`cloud/aws/tests/caracterizacao/`, 272 tests plus 35 guard tests for the module split, pytest; counted in December 2026) pin down what the
  command function and the scheduler do today, before they are split into modules: command
  authorship and reserved prefixes, guest-pass claim and lockout, guest limits at their exact
  boundaries, OTA refusals (same version, downgrade, unknown version, missing or tampered signature),
  time zones per station and rain forecast. They are the safety net for refactoring: same inputs,
  same outputs. Each one is linked from the business rule it proves (`docs/especificacao/`).
- **Firestore rules** run in the official emulator with owner, owner with an unverified e-mail,
  guest pass (current and replaced session), intruder and anonymous contexts (R01–R67), including
  the rule that only the owner may delete audit history.

## Documentation as tested code
- **API contracts** ([`docs/contratos/`](contratos/)): the OpenAPI file is linted with Redocly and
  the AsyncAPI file with the official parser. A checker reads constants straight from the Lambdas and
  the firmware (accepted actions, duration limits, ID patterns, setting ranges, telemetry query limits,
  MQTT topics, receipt dispositions) and fails if the contract disagrees. It was itself tested with
  deliberately wrong contracts.
- **Links:** every internal link of every Markdown file, including `#anchors`, is checked.

## How strong are the tests? Mutation checks
Before a release, the rules that matter are broken on purpose (a threshold moved, a comparison
flipped, a branch removed) and the suite must fail. Recent examples:

| Change | Mutants | Caught |
|---|---|---|
| Firmware 5.31.0: BMP280 driver, per-channel sensor faults, battery math | 17 | 17 |
| Web 5.67.0: pressure tendency and rain-risk rules | 10 | 10 |
| Web 5.84.0: overlapping schedules (5-minute gap, circular week, paused, self-edit) | 10 | 9 (+1 equivalent: whole-minute durations give the same answer with whole-minute start times) |
| SendCommand 5.40.0: rate limiter | 8 | 8 |
| Cloud functions audit, 23 Dec 2026: the rollup function and two rule modules of SendCommand | 278 | 163 (59 %); the 115 survivors became the list of tests to add, and line coverage alone (70.5 %) had not shown them |
| Web 5.87.0: the valve command hook (two requests in a row, an "on" confirmation taken for a stop, leaving the screen mid-wait) | 6 | 3 at first; each of the 3 that slipped through now fails at least one test |

## On the bench and in the cloud
Some properties only exist on real hardware, so they are measured there:

- **No reading lost or duplicated.** Every reading carries a `telemetry_seq`. After an outage, a
  script compares the sequence numbers stored in DynamoDB with the expected range. A 12.3-hour outage
  with two watchdog reboots gave 1,528/1,528 readings, 0 missing, 0 duplicated.
- **OTA under bad networks.** The router was unplugged in the middle of downloads. The station resumed
  with HTTP range requests from the exact byte (295,154 and 851,371 in one run), verified SHA-256 and
  the ECDSA signature, and confirmed the new version only after 90 s of stable MQTT.
- **Idempotency.** A confirmation re-sent after a reboot is recognized as a duplicate by the cloud.
- **Timing.** Click → valve → confirmation ≈ 1.2 s in a bench measurement on 8 Dec 2026 (not yet a
  percentile over many commands; a p50/p95 from the real command history is planned); valve switching at
  the pin ≈ 44 ms.

## Release gates
Every change reaches `main` of the private repository through a pull request, and every release runs one script on
the author's computer that will not publish unless every step passes:

1. The pull-request checks: secret scan, a preview of this public repository (exporter, gitleaks, contracts, links
   and diagrams), cloud-function tests, Firestore rules in the emulator and the end-to-end test of the web app;
   firmware changes also run the host tests, the OTA signature test with real Mbed TLS and the PlatformIO build.
2. The release script refuses production code that does not match the release type (web app, rules, firmware
   already on the station through the signed OTA, cloud function already deployed with a matching manifest).
3. Restore-point tag pushed to GitHub and a ZIP backup of every file about to change.
4. Tests on the author's computer (cloud functions always; web tests, type check, production build and bundle
   budget when the web app changed), then guards on the built site: no owner e-mail in the bundle, the expected
   version in `version.json`.
5. Deploy with a typed confirmation (rules before the web app), then confirm that the version served online is
   exactly the one just built. Cloud functions are deployed earlier, from AWS CloudShell, with a read-only
   diagnosis, a confirmation, an immutable version and a generated undo script
   ([ADR 0016](adr/0016-manual-deploys-with-diagnose-and-confirm.md)).
6. Public export: allowlist, private list of forbidden values, secret patterns, a self-test that must
   catch fake secrets, and gitleaks. Only then is this repository updated.
