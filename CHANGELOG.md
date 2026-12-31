# Changelog

All notable changes to AgroSmart Precision IoT V5 are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and each component
uses [Semantic Versioning](https://semver.org/) with its own tag:

| Component | Tag prefix | Path in this repository |
|---|---|---|
| Web app (React + TypeScript) | `web-v` | `apps/web/` |
| Command function (AWS Lambda, Python) | `cmd-v` | `cloud/aws/lambdas/AgroSmart_V5_SendCommand/` |
| Telemetry reading function (AWS Lambda, Python) | `tel-v` (since 5.29.0) | `cloud/aws/lambdas/AgroSmart_V5_GetTelemetry/` |
| Telemetry summary function (AWS Lambda, Python) | `rollup-v` (since 5.0.0) | `cloud/aws/lambdas/AgroSmart_V5_TelemetryRollup/` |
| Acknowledgement function (AWS Lambda, Python) | `ack-v` | `cloud/aws/lambdas/AgroSmart_V5_AckToFirestore/` |
| Scheduler (AWS Lambda, Python) | `sched-v` | `cloud/aws/lambdas/AgroSmart_Scheduler_Logic/` |
| API authorizer (AWS Lambda, Node.js) | `auth-v` (since 5.34.0) | `cloud/aws/lambdas/AgroSmart_Firebase_Authorizer/` |
| Station firmware (ESP32) | `fw-v` | `firmware/station/` |
| External supervisor firmware (ESP32-C3) | `sup` (version in its `platformio.ini`; published with a `repo-v` release) | `firmware/supervisor-c3/` |
| Firestore rules | `rules-v` | `cloud/firebase/firestore.rules` |
| Repository (CI, docs, published tests) | `repo-v` | `.github/`, `docs/`, test folders |

This repository is generated from a private repository by an allowlist-based exporter with
secret scanning (see [ADR 0005](docs/adr/0005-public-repo-generated-by-exporter.md)), so its
history contains release snapshots rather than every working commit.

## [presence 5.31.0] — 2026-12-31

### Fixed
- **The end of a firmware update no longer depends on the order in which two messages arrive.** When the station
  finishes writing a new firmware it sends an acknowledgement ("written, rebooting") and, once running the new
  firmware, its presence. If the acknowledgement only left after the reboot, the first presence of the new
  firmware was ignored, the late acknowledgement moved the state to "rebooting", and the state stayed there until
  it expired; the web app then reported the version as "installed by other means". The presence function now
  accepts positive evidence: a station that is online **on the requested version** while the request is still open
  closes the update ("observing" while the station is still watching the new firmware, "verified" once it
  approves it), whatever the order. This evidence can only confirm. It never declares a rollback and never
  reopens a finished update.
- **A presence message without the `ota_pending_verify` flag now counts as "observing"**, not "verified". Only an
  explicit `false` confirms the update.
- **A late "offline" from the previous boot no longer marks the station offline after its memory is erased.**
  Erasing the station memory (bench only) restarts the boot counter, so a late last-will message from the
  previous boot, with a higher counter, passed the ordering rule. The previous boot is now retired for 6 hours
  and its events are dropped. The retired identifiers are not copied to the guest view.

### Added
- `OTA_RESULT_WINDOW_SEC` (default 7200) and `RETIRED_BOOT_TTL_SEC` (default 21600). An invalid value falls back
  to the default with a `config_env_invalid` warning that carries only the variable name.
- 49 tests (`cloud/aws/tests/test_presence_v531.py`), including the real message order that exposed the problem.

## [sched 5.36.0] — 2026-12-31

### Fixed
- **A schedule skipped because another schedule held the valve now says which one.** The history entry used to
  read "resource busy (schedule)". It now names the schedule that held the valve and carries
  `skip_code = "schedule_overlap"` plus `blocking_schedule_id`, `blocking_schedule_label` and
  `blocking_command_id`. The name is read from the command that owns the reservation, inside the same
  transaction; if that read fails the entry is still written, without the name. A valve held by a manual command,
  the physical button or the emergency rule keeps the previous text and code (`valve_busy`).
- **An occurrence the scheduler never processed is no longer lost in silence.** The normal cycle only looks at the
  current minute and the previous one, so if the function stopped running for two minutes or more the irrigation
  of that time simply did not happen and left no trace. Every 5 minutes a sweep now looks for occurrences from 3
  to 60 minutes ago that left neither a command nor a history entry and records "not executed"
  (`skip_code = "missed_tick"`). It never irrigates late. Schedules created or changed at or after their own
  time, and stations without an owner or in another time zone, are left out so nothing is flagged by mistake.

- **The scheduler now holds the valve for 15 minutes during a confirmed OTA download, like the command function.**
  The command function has done so since cmd 5.47.0, but the scheduler's copy of the rule still released the lock
  after 5 minutes. A schedule falling between minute 5 and 15 of a download was sent, refused by the station and
  recorded with the wrong reason. It is now skipped with `skip_code = "ota_in_progress"`. A contract test compares
  the decision of both functions (`OTA_DOWNLOAD_LOCK_SECONDS`, default 900, range 300 to 1800).

### Added
- Read-only count of what the sweep would record, by manual invocation (`{"agrosmart_missed_dryrun": true}`).
- 60 tests (`cloud/aws/tests/caracterizacao/test_scheduler_v5_36_0.py`).
- 180 characterization tests of the scheduler cycle (`cloud/aws/tests/caracterizacao/test_scheduler_rede_v5_36_0.py`),
  with no change to the function code: confirmation deadline, unconfirmed manual commands, MQTT publish and its
  single retry, guest schedules, every reservation outcome, and a schedule or station that changes between the
  decision and the reservation. File coverage (lines and branches) goes from 82 % to 95 %. They are the safety net for the planned
  refactoring of `lambda_handler`.

## [repo 1.16.35] — Unreleased

### Changed
- **Firestore backups are now documented as they are.** Point-in-time recovery and delete protection were confirmed on, and a
  daily backup kept for 7 days was turned on (2026-12-29); its first copy was ready by 2026-12-31. The restore runbook, the privacy record (a deleted document can
  live in a copy for up to 7 days) and the cost page say so.

### Fixed
- **Supervisor build check in CI.** The first run of the ESP32-C3 build job rejected the field image because it could not
  find the version text in it. That image is built without the boot log, the only place that prints the version, so the
  check was wrong and the image was right. The version is now required in the bench build only, and the field build fails
  if it carries the bench log.

## [ack 5.39.0] — 2026-12-29

### Fixed
- **A valve that opened during an MQTT reconnection no longer stays shown as "reservation pending".** The `started`
  acknowledgement only marked the valve as open when it came from the same MQTT session the presence function had
  recorded. If the connection dropped and came back between the command and the acknowledgement, the command was
  marked `started` but the device state stayed `valve_pending` until the irrigation ended, so the dashboard offered
  "cancel reservation" while water was running. A `started` from another session now counts when it comes from the
  **same boot**, the command owns the reservation, the station's timestamp is present (at most 120 s ahead) and the
  irrigation should not have ended yet; the expected end is computed from the station's timestamp. An
  acknowledgement from another boot never counts.

- Per-step timestamps of a command are written to a real `status_ts` map. They were going to stray fields with a
  dot in their name (`status_ts.started`), because a merge write does not split a dotted key.

### Added
- 24 tests (`cloud/aws/tests/test_ack_sessao_v539.py`).
- 106 characterization tests of the acknowledgement transaction (`cloud/aws/tests/test_ack_transacao_v539.py`
  and `cloud/aws/tests/test_ack_textos_v539.py`).
  They change no behaviour: they pin what this version does in the paths that had no test (alert for a command the
  server never registered, releasing a pending valve reservation, the valve lock, schedule confirmation,
  configuration reported by the station, entry checks, history texts), as a safety net for a later refactor. Line
  coverage of the function went from 68 % to 92 %.

## [auth 5.34.0] — 2026-12-29

First tagged release of the API authorizer, and the first one deployed by a script instead of by hand.

### Fixed
- **Google's public keys being unreachable no longer looks like an invalid token.** When the authorizer could not
  fetch the keys that verify a Firebase ID token (network error, timeout, a non-200 or malformed answer), the request
  was rejected as `Unauthorized`, so the web app said "your session expired" although the session was fine. A bad
  token is still `401`; a key outage is now a different error (API Gateway answers `500`, "try again") and is logged
  as `authorizer_dependency_unavailable`. Neither case authorizes the call.
- The same for App Check keys: an outage is reported as `unavailable` instead of `invalid`, and in `enforce` mode it
  no longer returns a Deny policy, which API Gateway would cache for minutes.
- A function deployed without its project id answers `500` (broken configuration) instead of `401`.

### Changed
- **Logs carry no full user id and no method ARN.** Each line has the first 8 characters of the user id and a
  truncated SHA-256, the same pseudonym the command and telemetry functions use, and the short route (`GET/telemetry`)
  instead of the ARN with the account and API ids. The reason for a rejection is a code, never free text.
- An unexpected error in the authorizer itself is logged as `authorizer_internal_error` instead of passing for a
  rejected token.
- The warm-up answer includes `version`.

### Added
- **`package.json` and `package-lock.json` pin the only dependency** (`jose`, exact version, sha512 integrity) and
  Dependabot watches the folder. The deployment package is built from the lockfile.
- **46 behaviour tests** (`cloud/aws/tests/authorizer/`, `node:test`, keys generated in the test, fake `fetch`, no
  network): valid owner and guest tokens are allowed on the right resource; expired tokens, wrong audience or issuer,
  algorithm confusion (HS256 signed with the public key, `none`), a missing or unknown key id, a signature from
  another key and a tampered body are rejected; the three App Check modes; key outages; no personal data in any log
  line. They run in the `Cloud functions` workflow on Node.js 20. Until now CI only checked the file's syntax.
- New `auth-v` tag prefix.
- Runbook RB-00 (alarm received) describes the second version of the "silent warnings" alarm: one metric filter per
  function, seven functions instead of four, with the new countable warnings (`config_env_invalid`,
  `presence_unknown_device_ignored`, `rollup_day_repaired`, `rollup_day_close_failed`,
  `authorizer_dependency_unavailable`, `authorizer_internal_error`) and what to do for each. The authorizer runs on
  Node.js, whose log lines reach CloudWatch with a timestamp and request id before the JSON, so its filter matches
  the event name as text instead of as a JSON field.

## [cmd 5.48.0] — 2026-12-29

Hardening of the command function, from the full audit of the Lambda functions (2026-12-23).

### Fixed
- **A dependency failure is answered with 503, never 403 or 500.** When Firestore or AWS IoT cannot be reached the
  API now returns `503` with `Retry-After` and `reason: dependency_unavailable`. "Off" and configuration requests
  used to get `403` ("no permission") when the ownership check could not run, which is not true and made clients
  give up. The same `command_id` can be retried safely: it never runs twice.
- **A publish request refused by the cloud releases the valve reservation at once** (same rule as the scheduler
  5.35.0). When delivery is uncertain the reservation is kept until it expires.
- **A guest can no longer use up the station's configuration rate limit.** The per-station configuration bucket is
  only consumed by the owner; guests were already refused, but each refused request used to count.
- **Malformed pass-claim requests are rate limited before anything else**, so a burst of them gets `429` instead of
  holding the function in its anti-enumeration delay.
- **A deeply nested JSON body returns 400** instead of 500, and a `command_id` in the reserved `__x__` form is refused.

### Tests
- 35 new tests ([`test_sendcommand_v5_48_0.py`](cloud/aws/tests/caracterizacao/test_sendcommand_v5_48_0.py)); 23 of
  them fail against the previous version. The API contract ([`openapi.yaml`](docs/contratos/openapi.yaml)) documents
  the 503 response and the contract checker enforces it.
- 247 characterization tests
  ([`test_sendcommand_rede_v5_48_0.py`](cloud/aws/tests/caracterizacao/test_sendcommand_rede_v5_48_0.py)) with no
  change to the function code. They cover what had no test at all: a guest command with a valid session (expired
  pass, replaced session, duration, cooldown and quota limits), a signed-in user who is not the station owner, a
  `command_id` reused by another author, generating and revoking the guest pass, every `config` field, the MQTT
  publish retry and the firmware update refusals. Coverage of the main file (lines and branches) goes from 69 % to
  90 %; 56 deliberate changes to the code were all caught. No defect was found.

## [tel 5.33.0] — 2026-12-29

### Fixed
- **A dependency failure is answered with 503** (with `Retry-After`): an ownership check that could not run and a
  throttled or briefly unavailable DynamoDB used to be reported as `403` and `500`.
- **"Latest reading" ignores readings from the future.** A request without a time window now asks for readings up
  to "now + 60 s", so one reading from a station with a fast clock no longer shows up as the most recent one.
- **Numeric environment variables are read safely** (an invalid or out-of-range value falls back to the default and
  is logged by name only); the function can no longer fail to load because of a mistyped setting.
- **An unreadable daily summary is logged** (`telemetry_rollup_day_unreadable`) instead of being skipped silently.

### Tests
- 22 new tests ([`test_get_telemetry_v533.py`](cloud/aws/tests/test_get_telemetry_v533.py)); 17 fail against the
  previous version.
- 51 characterization tests ([`test_get_telemetry_rede_v533.py`](cloud/aws/tests/test_get_telemetry_rede_v533.py))
  with no change to the function code. They cover the signed pagination cursor (`next_token`): the second page with
  a valid cursor, and every refusal (altered signature or content, expired, issued in the future, from another
  station, another time window or another person), plus the signing key, the Firebase credential loading at start-up
  and the request validation. Coverage of the file (lines and branches) goes from 79 % to 95 %; 32 deliberate
  changes to the code were all caught. No defect was found.

## [presence 5.30.0] — 2026-12-29

First tagged release of the presence function.

### Fixed
- **Presence from a station that is not registered no longer creates its document.** The document used to be created
  without an owner, and since the Firestore rules only allow registration when the document does not exist, powering
  a new station before registering it blocked the registration. The message is now counted and dropped
  (`presence_unknown_device_ignored`); the first presence after registration is stored normally.
- **A lost "birth" message heals itself.** The first heartbeat of a new boot (different boot id and a higher boot
  counter) is now treated as the birth message: the cloud state of a valve left "open" by the previous boot is
  closed, an expired reservation is released and the post-update check (verifying, confirmed or rolled back) runs.
  A late heartbeat from an older boot never touches the current one.
- **Station input is validated**: counters must be finite and within range (an infinite value used to raise and make
  AWS retry the event), text fields must be text, and an invalid state is truncated in logs and responses.
- **Numeric environment variables are read safely.**

### Added
- A warm-up event used by the deployment script. It neither reads nor writes station data and is ignored for events
  that come from the IoT rule.

### Tests
- 66 new tests ([`test_presence_v530.py`](cloud/aws/tests/test_presence_v530.py)) with an in-memory Firestore; 30
  fail against the previous version. Line coverage of the function went from 21 % to 91 %.

## [rollup 5.2.0] — 2026-12-29

The 15-minute summaries now repair themselves. The summary format is unchanged.

### Fixed
- **An unreadable stored summary is rebuilt from the raw readings.** It used to be treated as an empty day, and the
  next reading rewrote only the intervals it touched, so the rest of the day disappeared until a manual backfill.
- **A lost batch is repaired the next day.** After 10 attempts or 6 hours DynamoDB Streams drops a batch and nothing
  used to redo it. Once a day (from 00:30 UTC) the first batch of each station now re-checks the whole previous day
  against the raw readings, rewrites it if it differs (`rollup_day_repaired`) and marks it as checked. A failure of
  this check never fails the batch. No new AWS resource or permission is needed.
- **A redelivered batch with the same content is not written again** (three deliveries used to mean three writes).
- **Stream records with an invalid key are logged as a countable warning.**

### Tests
- 38 new tests ([`test_telemetry_rollup_v520.py`](cloud/aws/tests/test_telemetry_rollup_v520.py)); 32 fail against
  the previous version.

## [repo 1.16.34] — 2026-12-29 (no tag of its own)

### Added
- **Quality workflow** (`quality.yml`): Python lint with defect rules only (ruff), cppcheck on both firmwares, workflow lint (actionlint, zizmor), a
  coverage floor per Lambda file, a source file ceiling, documented deadlines compared with the code, and a check that
  every business rule points to an existing test or says it has none. Once a week it also looks for known vulnerabilities
  in pinned dependencies and for runtimes about to lose support. The scripts are in `tools/qa/`, with their own tests.
- **Daily live check** (`live-check.yml`): the published site answers, sends its security headers, and the API refuses a
  request without a token and grants no CORS permission to another site. No secret and no write.
- **Firmware CI** builds the station on both Arduino cores (2.0.17 and 3.x) and the ESP32-C3 watchdog, with a ceiling for
  static RAM. The Docker test image runs the watchdog tests too.
- **Dev container** (`.devcontainer/`): the test image, opened in the editor.
- `docs/especificacao/maquinas-de-estado.md`: state machines of the command, the valve and the firmware update, and one
  timeline with all 24 deadlines of the system.
- Runbooks RB-11 (compromised account) and RB-12 (restore from scratch; written, not rehearsed yet).
- [What it costs to run](docs/operacao/custos.md) with 1, 10 and 100 stations, computed by `tools/qa/custos.py` from the
  number of messages, writes and calls the code makes, plus the limits that break before the cost does.
- [Service level objectives](docs/operacao/metas-de-servico.md) and a read-only monthly report (`tools/qa/slo_mensal.py`):
  confirmed commands, readings without gaps, API availability and valve safety. Safety is counted case by case, never averaged,
  by comparing two independent sources: the command records and the valve state inside each reading.
- [One-page poster](docs/poster/poster.en.pdf) of the whole system, in English and Portuguese, printable on A4.
- [ADR 0018](docs/adr/0018-docker-verifies-it-does-not-run-the-system.md): Docker verifies the system, it does not run it.
- Test that the helpers copied across the Lambda functions behave the same and that no log line carries a full user ID,
  e-mail or token.

### Changed
- Every test workflow also runs once a week, and checkouts no longer keep the GitHub token on disk.
- `release_notes.py` warns when a published section still says "Unreleased", appears twice or has text glued to it.
- Contract tooling: Redocly CLI 2.91.0 and jsdom 31.3.0 (0 known vulnerabilities).

### Fixed
- **Claims that went further than the code.** A queued reading leaves the station after 75 seconds of stable connection, not
  "when the cloud confirms it"; the station and scheduler paths do not pass through the JWT authorizer. Case study 2 now
  tells the real 40.7-hour outage of December 27: all 4,862 stored readings arrived, none twice, and 2 readings were lost
  before being stored.

## [web 5.91.0] — 2026-12-31

Power and external supervisor on screen, for station firmware 5.36.0. Read-only; with older firmware the only
difference is a neutral "external supervisor: not detected" line in the health details.

### Added
- **Station power.** The health card shows whether the station runs on mains or on its backup battery, with the cell
  voltage; the estimated percentage appears only on battery, because the voltage rises while charging. On battery, the
  top card, the line under the valve button and the notification bell say that the valve will not open until power
  returns. The button stays enabled on purpose: the reading may be old, and the station is the one that refuses.
- **Low battery and offline.** If the last reading was on a weak battery, the "offline" notice explains that the
  station is probably asleep and wakes up when power returns.
- **Mains sensor fault** has its own alert instead of the generic one.
- **External supervisor (ESP32-C3)** line: watching, irregular signal, just restarted the station, or stopped
  answering, plus how many times it restarted the station. "Absent" is a warning only if it has acted before.
- Plain-language text for the reasons `mains_power_lost`, `power_lost` and `ota_on_battery`.

### Known limits
- Guests do not see the new blocks until the telemetry reading function delivers those fields to them.

### Tests
- 1059 unit tests (87 files) and 33 end-to-end scenarios.

## [web 5.90.0] — 2026-12-29

Structural batch of the front-end audit. No screen changes its layout.

### Added
- **Repeated station crashes have their own alert.** Firmware 5.35.2 and later reports `sys.crash_slow`, a level
  from 0 to 8 that rises on each crash restart and drops by one every 12 hours without a crash. From level 5 the
  app used to show a generic "general alert". It now says what happened, the level and what to check (power
  supply, newer firmware), and that the alert clears after about two days without a crash.
- **A schedule changed on another device is no longer overwritten silently.** Saving an edit runs inside a
  Firestore transaction that compares the stored schedule with what the form was opened with. If it changed,
  nothing is written and the form names the fields that changed; saving again overwrites knowingly. If it was
  deleted, the form says so. Firestore rules are unchanged.
- **Leaving Settings with unsaved changes asks first** on any in-app link, and closing or reloading the tab
  triggers the browser's own warning. The browser's back button is not covered.
- **A misconfigured build says what is missing.** On start the app checks its seven configuration variables.
  Placeholder values, an API address without `https`, or one carrying credentials or query parameters lead to a
  "configuration incomplete" screen that lists variable **names** and the kind of problem, never a value.

### Fixed
- **An absurd number in a sensor reading is shown as "no reading".** A corrupted reading can carry a value such
  as 3.4E+38. Soil, air and pressure already rejected out-of-range values; light, rain and UV pinned the value to
  the edge of the range, so garbage became "100 %", "rain detected" (on screen only: the rain interlock lives in
  the firmware) or, for UV, which had no ceiling, stretched the chart axis. Values outside what the station can
  measure are now left without a reading on cards, charts and CSV; only rounding overshoot is clamped.

### Changed
- **A refused command is explained by a code, not by reading the sentence.** When the command function answers
  409 (station busy), the app used to pick its message by matching the response text with a regular expression.
  It now reads `reason`, the stable code sent by the command function from 5.49.0 on (running schedule, manual
  watering still held by the server, another watering, firmware update in progress, repeated request). Text
  matching remains only as a fallback for an older function or an unknown code, and it is what keeps the
  "send safety stop" shortcut available when the server still holds a manual watering.
- **Layers are enforced by lint.** The session and station contexts moved from `app/` into their features, the
  guest-pass expiry guard became a hook around a pure decision function, and ESLint now fails when `features/`
  imports from `app/` or `pages/`, or when `shared/` imports from any of the three.
- Browser dialogs (`alert`, `confirm`, `prompt`) are forbidden by ESLint (`no-alert`); two tests that read source
  code as text were replaced by behaviour checks.

### Performance
- `npm run perf:lab` measures how long the public pages take to show on a simulated phone (4× slower CPU,
  1.6 Mbps, 150 ms latency) against the production build, with no third-party service. Three cold loads with the
  same ruler: web 5.88.0 takes 2.68 s (login) and 3.28 s (About) to the largest paint; this version takes 1.87 s
  and about 2.5 s (2.48 to 2.57 s over three runs of the tool), with no layout shift. The gain comes from loading Firestore only after sign-in (web 5.89.0). The
  measurement is a local tool, not a CI gate, because timing on shared runners varies too much to fail a build.
- First screen 144.7 KB of JavaScript (gzip; limit 180), signed-in Monitor 324.3 KB (limit 350).

### Tests
- 1039 unit tests (86 files) and 32 end-to-end scenarios.

### Known gap
- The guest (demo) view does not receive `sys.crash_slow` yet: the telemetry function in production projects a fixed
  list of fields for guests and this one is not on it, so the repeated-crash alert shows for the owner only. The
  field joins the guest projection in tel 5.34.0. Until then the projection test names it as decided and pending,
  and fails if the name is no longer read by the app or is already delivered.

## [web 5.89.0] — 2026-12-29 (no tag of its own; shipped inside web 5.90.0)

Second and third batches of the front-end audit: weight, tooling and accessibility guards.

### Performance
- **The first screen is half the size.** The Firestore SDK (about 81 KB gzip) and the frame of the signed-in area
  are now downloaded only after sign-in. The login and About pages load **143.8 KB** of JavaScript (gzip) instead
  of 292.6 KB; the static import graph from the entry file went from 92 to 38 modules. To hide the wait, a browser
  that has had a session before starts the download with the page, and the login screen starts it by itself 2.5 s
  later while idle. If the download fails the user gets the "service unavailable, try again" screen; access is
  never granted on failure. Measured cost: the signed-in Monitor totals 322.1 KB (it was 312.0 KB).
- Validation moved to `zod/mini` (same library, tree-shakeable functional API); same rules, 18 KB less.
- **Tighter build budget:** the initial JavaScript limit went from 300 KB to **180 KB**, the signed-in Monitor has
  its own limit (350 KB), and the build fails if Firestore finds its way back into the first screen.
- The diagnostic log has a `perf.first_screen` line (first paint, largest paint, layout shift, script files and how
  many came from cache), so a real visit can be measured without any third-party service.

### Changed
- **The login page opens on the Guest tab,** which is what a visitor needs. A browser where the owner has signed
  in before opens on the Owner tab.
- **Settings ask before discarding unsaved changes** when switching tabs.

### Accessibility
- Contrast fixes found by axe (command timeline, About page diagram and tags, small text on Schedules in the light
  theme). The command timeline now picks black or white text from each bar colour with the WCAG formula.
- Accessible names now contain the visible label (station button, search, diagnostics, sensor cards, chart chips).
- No sideways scroll at 320 px on any screen, including the internal design page.

### Tooling
- **ESLint is on** (typescript-eslint, React hooks and jsx-a11y) with zero warnings allowed; the 23 existing
  warnings were fixed one by one. It runs in CI before the tests.
- **Four new end-to-end guards:** no sideways scroll at 320 px on public and owner screens, and no serious or
  critical axe violation (WCAG 2.1 A and AA) on public screens and on owner screens in both themes. The guards wait
  for entry animations and loading skeletons to finish, because measuring mid-animation reports false contrast.
- Development dependencies: `jsdom` 31 and `semver` updated; `npm audit` reports 0. Running the unit tests now
  needs Node 22.22.2 or newer.
- 923 unit tests (79 files) and 30 end-to-end scenarios.

## [fw 5.35.3] — 2026-12-25
- **Air sensor readings are checked before they become telemetry.** The AHT20 sends a CRC-8 byte after each
  measurement; the firmware ignored it, so a single flipped bit on the I2C wire could become 149.8 °C on a chart. The
  read now takes 7 bytes, verifies the CRC (polynomial 0x31, init 0xFF), re-reads the same result once on a mismatch
  and rejects values outside the plausible range (−20..70 °C, humidity above 0 and up to 100 %), the same range the
  cloud functions and the web app use.
- **`sys.aht_ok` no longer says "ok" next to a failed reading.** A failed read is sent as 0 °C / 0 % (unchanged); the
  sensor used to be re-initialised in the same cycle, so the flag could be true. The sensor is now re-initialised
  before the next read, and the flag describes the reading it travels with.
## [fw 5.35.2] — 2026-12-25
Shipped to the station as part of fw 5.35.3; there is no separate `fw-v5.35.2` tag.
- **Fast recovery when the MQTT TLS handshake runs out of memory.** After an automatic SD-card remount the heap can be
  left fragmented: plenty of free memory, but no contiguous block large enough for the TLS handshake. On 2026-12-18
  the station had a good Wi-Fi link and still stayed offline for 30 minutes (90 handshakes in a row failed with the
  Mbed TLS "memory allocation failed" error) until the 30-minute "MQTT stuck" rule restarted it; it reconnected 7 s
  after the restart. Only a restart defragments the heap, so the station now asks for a controlled restart after
  three consecutive out-of-memory handshake failures lasting at least one minute. The restart still requires a closed
  valve and no OTA in progress, never closes the valve by itself, and may use at most two of the three controlled
  restarts allowed per 24 h. Network failures, timeouts and credential errors reset the streak: a restart would not
  help there, and the existing 30-minute and 6-hour rules still apply. The reason is reported as
  `sys.rb_why = "tls_mem"`.
- **SD-card remounts that fragment the heap.** Six days of on-card black-box logs (2026-12-16 to 2026-12-21) showed
  37 failed write verifications of the telemetry queue: the card reported a successful write and the file did not
  grow. 33 were fixed by the second or third attempt; 4 ended in a card remount. The remount did not cure the failure
  and cut the largest free heap block at once (38,900 to 20,468 bytes in one case) until the next restart, which is
  what led to the 30-minute outage of 2026-12-18 and to a memory-guard restart on 2026-12-21. The firmware now
  (1) retries the write up to four times with pauses of 60, 250 and 750 ms before remounting (it was two retries
  within about 190 ms); (2) logs the largest free block before and after every remount to the black box
  (`[SD][REMOUNT]`); and (3) when a remount drops the largest block by 8 KB or more and leaves it below what the TLS
  connection needs, asks for a controlled restart right away (`sys.rb_why = "sd_frag"`) instead of waiting for the
  next Wi-Fi drop to expose the problem. That restart keeps the usual guards (closed valve, no OTA in progress,
  readings drained to the card) and is allowed only when no other controlled restart happened in the last 24 hours.
  Why the card drops writes is still open (card module supply or timing is the main suspect) and so is remounting
  without reallocating; the likely cause of the memory cost was checked against the ESP-IDF 4.4.7 sources (the FAT
  context is freed and requested again, and the allocator rounds the request up, so the hole of the same size is not
  reused) but has not been measured on the board yet.
- **OTA command left without a final answer after a power cut at the very end of the update.** When an update
  finished, the "download in progress" mark was erased before the "verification pending" record was written. A power
  cut between the two writes left the OTA command with no final ACK, and the app waited for its 15-minute warning.
  The record is now written first, and at boot a leftover mark for a command that already has a pending
  verification is dropped without a `failed` ACK: the verification of the new version answers. The failure path of
  the OTA is unchanged.
- **Slow crash warning (`sys.crash_slow`).** The crash-loop guard only sees crashes that happen within 10 minutes of
  boot. A station crashing every 20 minutes, or every time a watering ends, would restart forever without any signal
  of its own once the 24-hour OTA probation is over. A long-term count now works like a leaky bucket: each abnormal
  restart (panic or watchdog) adds 1 to a level stored in NVS (capped at 8), and every 12 hours of uninterrupted
  uptime removes 1. At level 5 or above the telemetry reports `health = "alert"`. The level is sent as the new
  optional field `sys.crash_slow`, only when it is above zero. Crashes counted by another firmware version do not
  count for the running one, and the wall clock is not used because it may not be available at boot. This is a
  warning only: it never blocks the valve, because a station that crashes now and then still waters between crashes
  and every restart already begins with the valve closed. The fast crash-loop safe mode is unchanged.
- **Host test for the slow crash rule** (`crash_slow_host_test.cpp`, about 600,000 checks): crash intervals from
  11 minutes to 11 hours raise the alert exactly at the fifth crash, one crash every 12 hours or more never does, a
  year of power cuts and requested restarts stays at level 0 with a single NVS write, the alert clears by itself
  within 48 stable hours, and a corrupted stored value cannot become a permanent alert.
- **Host tests for the stubborn SD write and the remount rule** (`test_host/sd_wal`, 3 new tests): three or four lost
  writes in a row no longer remount the card and the line ends up whole and unique in the queue; five in a row still
  remount without losing the reading; the restart rule is checked with the numbers from the field logs.
- **Caller check for the unlocked network buffers** (`test_host/config/verificar_buffers_rede.py`, part of the host
  suite and of CI). The telemetry, presence and ACK builders share static JSON documents and one static buffer
  without a lock, which is safe only because the network task is their single user. The check counts every use per
  file and fails on any new one, so a call from another task cannot slip in unnoticed.
- **Pure decision header `core/tls_mem_guard.h` with a host test** (`tls_mem_guard_host_test.cpp`, about 1.9 million
  checks): every Mbed TLS allocation-failure code, streak and hold time, long pauses, refused restarts, the 49-day
  millisecond counter wrap-around, and 20,000 random sequences against an independent model. Replaying the
  2026-12-18 incident, the restart request comes after 61 s instead of 1,800 s.

## [repo 1.16.27] — 2026-12-25 (no tag of its own)

### Security
- **Development dependency update.** `postcss-selector-parser` 6.1.5 → 6.1.6 in `apps/web/package-lock.json`
  (GHSA-67xj-gfww-g738, quadratic complexity in selector parsing). It is a transitive, build-time-only dependency of
  Tailwind CSS and is not part of the deployed web app (`npm audit --omit=dev` reports 0). The generated CSS is
  byte-for-byte identical before and after the update.

## [repo 1.16.28] — 2026-12-29 (no tag of its own)

### Documentation
- **General review of the documentation against the code** (requested by the owner, 2026-12-25). The previous review
  was on 2026-12-17; since then six web releases, three firmware versions and eight function versions went out and
  several pages still described the older state.
- `docs/versionamento.md`: the "live versions" table is now dated 2026-12-25.
- `docs/architecture.md` and `docs/arquitetura/README.md` (arc42): the telemetry rollup function and its table are in
  the component tables; the OTA flow shows the 24-hour probation, the 15-minute signed link and the 12-minute resume
  budget; the deployment view counts 7 functions; the ADR table lists 0012 to 0016; the test counts are the current
  ones (67 Firestore rules tests, 31 contract checks); the "20 schedules enforced only in the web app" debt is marked
  as resolved (enforced by the scheduler since 5.34.0).
- `docs/seguranca/modelo-de-ameacas.md` (threat model, v1.6): the rollup function, the DynamoDB stream and the rollup
  table were missing from the model. They are now in the data-flow diagram (F13) with four new threats: T-10 (repeated
  or late readings distorting a rollup), T-11 (impossible readings or test periods entering the averages), D-10 (long
  chart reading the whole table) and E-07 (the rollup role limited to its own tables). 43 threats in total.
- `docs/seguranca/privacidade-lgpd.md`: LGPD-02 said raw telemetry would expire after the rollups; the decision
  recorded in ADR 0017 is the opposite (raw readings are kept). The line now says so.
- `docs/testing.md`: current numbers, two more mutation results (278 planted faults in the cloud functions, 59 %
  caught, and the valve command hook of the web app) and "Release gates" rewritten for the pull-request flow.
- `CONTRIBUTING.md`: the full list of pull-request checks and 11 public workflows.
- `README.md`, `README.pt-BR.md`, `docs/README.md`, `docs/arquitetura/funcao-de-comandos.md`,
  `docs/operacao/modos-de-falha.md`: counts and revision notes.

## [sched 5.35.0] — 2026-12-25

Hardening of the scheduler, from the full audit of the Lambda functions (2026-12-23). Firmware, web app and the
other functions are unchanged.

### Fixed
- **A reading with a timestamp in the future no longer suspends every schedule.** The scheduler now asks for the
  latest reading up to "now + 60 s". It used to take the reading with the highest timestamp, so a single reading
  from a station with a fast clock hid the good ones and every schedule was skipped as "telemetry unavailable".
- **An unexpected weather response no longer cancels the irrigation.** It is treated as "forecast unavailable" and
  the schedule goes on, exactly as when the weather service is down (the forecast saves water; the protections are
  the local sensors).
- **An internal error while processing a schedule is written to the history** ("not executed: internal error", with
  an error code and never the exception text), on the last attempt of that occurrence.
- **A publish request refused by the cloud releases the valve reservation at once.** The command never left the
  cloud, so there is nothing to wait for; it used to block other "on" commands for up to about 17 minutes. When
  delivery is uncertain (timeout, internal error) the reservation is kept, as before.
- **A failed publish is retried only within the original validity of the command**; once expired it is not sent
  again with a new validity.
- **Numeric environment variables are read safely** (an invalid value falls back to the default and is logged by
  name only), and the maximum valve duration can never be raised above 900 s by configuration.

### Tests
- 37 new tests ([`test_scheduler_v5_35_0.py`](cloud/aws/tests/caracterizacao/test_scheduler_v5_35_0.py)); 27 of them
  fail against the previous version.

## [web 5.88.0] — 2026-12-25

Found by a manual test of web 5.87.0 on the real station, plus the low-risk finishing items of the front-end audit.

### Fixed
- **Rapid taps on the valve button turned into opposite commands.** The diagnostic log of a real test showed "start"
  accepted, then "stop" 0.17 s after the button re-enabled, then "start" again 0.05 s after it re-enabled once more
  (the last one refused only by the guest rate limit). Nobody reacts in 0.05 s: they were taps of the same burst,
  each landing on a button whose action had just changed. A one-second pause after confirmation does not stop
  someone who keeps tapping. Now a tap on the disabled button is remembered and a tap within 0.7 s of an ignored
  tap is ignored too; "start" after any stop waits two seconds; a held Enter key never repeats the command.
  **Safety:** a burst can never hold "stop" for more than two seconds, and "start" has no such ceiling. Ignored
  taps are now visible in the diagnostic log.
- **A valve request that got no answer** (timeout, network, 5xx) now listens for the *same* `command_id` instead of
  leaving the screen in doubt forever. The command is never resent; definitive refusals open no listener.
- **Signing out leaves nothing behind in the tab:** the diagnostic log and stored listeners are cleared on sign-out,
  and when a different account signs in on the same tab the previous account's "not confirmed" valve marks go too.
  The tab keeps only a short fingerprint of who signed in, never the user id.
- **Deep links survive the login:** opening an internal page without a session returns to it after signing in. Only
  a fixed list of internal paths is accepted (no absolute URL, `//`, backslash or control characters), and the
  stored value is validated again when used.
- **Focus returns to the opener** when a dialog closes, or to the main region if the opener is gone.
- Valve status times use the station's time zone, like the rest of the screen.

### Accessibility
- The login page has a `main` landmark and a visible level-1 heading at every width; help buttons and inline link
  buttons have a 24 px touch target without changing the layout; the data-flow diagram no longer hides its buttons
  from screen readers.

### Performance
- The diagnostic log is persisted in batches (at most every two seconds, and when the tab is hidden) instead of
  rewriting the whole buffer on every event, and it is no longer mirrored to the console in production.

### Tests
- 35 new unit tests (881 in total), including a test that mounts the real valve card and replays the tap sequence
  from the log. Three new end-to-end scenarios (24 in total, on desktop and phone). Planting the defects back makes
  the new tests fail.

## [ack 5.38.0] — 2026-12-25

Input hardening of the acknowledgement function, from the full audit of the Lambda functions (2026-12-23).
Firmware, web app and the other functions are unchanged.

### Fixed
- **A refused "on" command no longer counts as an irrigation.** When the station refuses an "on" command before the
  valve opens (expired command, superseded by a newer "off", valve cool-down, rate limit, invalid clock or TTL,
  unknown action, invalid payload), the command now gets `water.duration_source = "not_opened"` (0 s, 0 L) and is
  left out of the per-day total (`water_daily`). It used to be counted as one irrigation "without litres". A failure
  reported after the valve opened (for example a reset in the middle of an irrigation) still counts, with unknown
  duration.
- **An acknowledgement from a station that is not registered writes nothing.** It used to create the station
  document without an owner, which then blocked registering that station in the web app. The function logs a warning
  and, for a durable acknowledgement, answers with the `conflict_recorded` receipt so the station drops the event
  from its queue.
- **An unknown status is ignored** (warning in the log, nothing written) instead of overwriting `pending` with
  `unknown`.
- **The same `event_id` with different content no longer raises an exception** (which made the platform retry and
  the station resend forever). The original record is kept, an error is logged and the station receives the
  `conflict_recorded` receipt.
- **Type and size of the input fields are checked:** `reason` and `error` become text of at most 200 characters,
  `evidence` at most 64 (a number becomes text; a list or object is dropped with a warning), `ts` must be an integer,
  and `command_id` only uses the characters the command function accepts, never a name reserved by Firestore.

### Tests
- New contract test between firmware and cloud: it reads every "on" refusal the firmware can send before the valve
  opens and fails if the acknowledgement function would count any of them as an irrigation
  ([`test_ack_robustez_v538.py`](cloud/aws/tests/test_ack_robustez_v538.py), 20 tests).

## [rollup 5.1.1] + [tel 5.32.1] — 2026-12-25

### Fixed
- Data quality: the one-year cards still showed a minimum of −16.4 °C and a maximum of 42.3 °C. Both values are
  inside the physical range, so the 5.1.0 filter kept them, but they came from the owner's bench tests (a cold
  test on 5 Nov and a heat-gun test on the new sensor on 9 Dec). A second run of the read-only summary scan
  (`tools/aws/raio_x_resumos.py` v2, which now lists the coldest and hottest 15-minute slots) found the exact
  slots, and two periods were added to the shared quarantine block of both functions. Raw readings are kept;
  only summaries and chart points leave the periods out.

## [repo 1.16.24] — 2026-12-25 (no tag of its own)

### Tooling
- **Dependency check before local test runs.** `npm run deps:check` (`apps/web/scripts/conferir-dependencias.mjs`)
  compares every direct dependency in `package.json` with the exact version in `package-lock.json` and with what is
  installed in `node_modules`. It only reads files. It exists because a release run stopped with "failed to start
  worker" after a pull request added a dev dependency and the local `node_modules` was stale; the release script
  now runs this check and `npm ci` before the tests. Eight test cases.

## [web 5.87.0] — 2026-12-23

"Honest screen": the web app no longer states what it does not know. These are the medium-severity findings of a
front-end audit of web 5.86.1 (build, tests, 126 screen-size combinations, accessibility scan, station failure
scenarios and six faults planted on purpose).

### Fixed
- **Leaving the dashboard while a valve command was waiting** left the screen stuck on "state not confirmed" even
  though the station had confirmed within seconds. The app now keeps listening for the *same* `command_id` when the
  user changes page and reads the confirmation on the way back. The command is never resent. With no answer from the
  station, the doubt and the safety-stop shortcut remain.
- **A missing sensor value was shown as zero** (0.0 °C, 0 %, soil at 0 % with "all good" on top). Missing is now
  `null` end to end: cards and tables say "no reading", the chart skips the point and the CSV cell is empty. A soil
  value outside 0–100 % is treated as an impossible reading, with a hardware warning. A real zero is still zero.
- **A reading dated in the future** (station clock ahead by more than two minutes) is no longer "recent": the
  freshness badge and the summary say the station clock is ahead.
- **Errors while fetching readings now name the cause**: expired session (with a sign-in button), no permission,
  rate limit (with the wait), cloud unavailable, or no internet. On first load the summary no longer blames the
  station. No internal detail (address, code, raw message) is shown.
- **"Stop" turning into "Start" under the finger:** when a watering ends by itself the same button changes action;
  for two seconds after that change "Start" ignores taps. "Stop" is never blocked.
- **The "now at the station" summary** reports a soil or air sensor without a reading instead of "all good",
  respecting which sensors the station actually has.

### Tests
- The valve command is now tested by mounting the real hook (`valvula_comando_hook.test.ts`, with `jsdom` as a new
  dev dependency) and the reading rules by calling the parsers (`tela_honesta_leituras.test.ts`): 42 new unit tests,
  838 in total. Four new end-to-end scenarios (21 in total, on desktop and phone).
- Mutation check: three of the six planted faults used to pass the whole suite (double-request guard removed, a
  missing value turned into a number, a stop confirmed without checking the action). Each now fails at least one test.

## [repo 1.16.22] — 2026-12-21 (no tag of its own)

### Documentation
- **Screenshots of every screen, rendered from the code.** `npm run prints` (Playwright, `apps/web/e2e/prints/`) opens
  the web app with the same fake Firebase and API as the end-to-end test, fictitious data and a fixed clock, and
  saves each screen on a desktop (1440 × 900) and a phone (390 × 844 at 2×): sign-in, dashboard, irrigation
  confirmed by the station, sensor and forecast dialogs, charts, readings, schedules, logs and the operation audit,
  the five settings tabs, notifications, search, the about page, the guest view and the light theme. Any request
  that tries to leave the machine fails the run. The images (256-colour PNG, no metadata) are in the new
  [screen gallery](docs/telas.md); the README now shows them instead of the four hand-taken screenshots from web
  5.27, which also showed the owner's name.
- **README:** new **Tech stack** table, "What it does" now covers water use per watering and charts from 6 hours to a
  year, the architecture diagram shows the rollup function, and the roadmap is up to date. The opening now says
  exactly what is on the bench: a real relay, with an LED standing in for the 220 V solenoid valve until the
  permanent garden installation.

## [rollup 5.1.0] + [tel 5.32.0] + [web 5.86.1] — 2026-12-21

Physically impossible readings no longer reach the charts.

### Fixed
- **Min/max cards of the 30-day and 1-year charts showed 0 %, 0.0 °C, 149.8 °C and −29.6 °C.** Old readings that the
  firmware had flagged as valid: when an AHT20 read fails the station sends 0.0 °C / 0 % and, if the sensor re-initialises
  right away, `sys.aht_ok = true`; without a CRC check, a corrupted byte on the I2C bus becomes 149.8 °C. The firmware
  fix ships in a later firmware release; this release fixes the derived data and the screen.
- **One plausible range in three places** (the web test reads both Python files and compares the numbers): the whole air
  reading (temperature and humidity come from the same AHT20 read) is dropped when the temperature is outside
  −20..70 °C or the humidity outside (0, 100] %; soil is dropped when `soil_raw` is outside 100..4080 (ADC stuck at the
  top or bottom).
- **Summary function 5.1.0:** a 15-minute slot with one corrupted reading keeps the min, mean and max of the good ones.
  Same stored format. Old days are rebuilt with the manual `backfill` mode from the raw readings, which stay untouched.
- **Telemetry reading function 5.32.0:** same rule for points built from raw readings (up to 6 h and the most recent
  tail of long ranges). Auth, ownership, rate limit and guest projection are unchanged.
### Added
- **Data quarantine by period** (summary 5.1.0 + reading function 5.32.0): periods when the readings were not the
  garden's weather (faulty air sensor, hot-air and fridge tests) are listed in code with a reason and kept out of the
  summaries and charts. The raw readings are never deleted; removing a period and re-running the backfill undoes it.
  First list (from a read-only scan of 113 summary days): the old air sensor's humidity from 6 Mar to 8 Dec 2026
  (stuck near 100 %; replaced by the AHT20+BMP280 on 8 Dec), the fridge test on 3 Jul, the hot-air test on
  5 Nov 15:30–16:45Z and the corrupted 149.8 °C reading on 24 Nov 03:45–04:00Z.

### Fixed (continued)
- **Web 5.86.1:** an impossible air reading counts as an AHT failure (out of charts, averages and CSV, with its own
  alert); an impossible extreme in an old summary is ignored and the point counts by its mean, with the same weight.

## [rollup 5.0.0] + [tel 5.31.0] + [web 5.86.0] — 2026-12-19

Month and year charts without reading a million rows. The raw readings are kept exactly as they are.

### Added
- **Telemetry summary function 5.0.0 (new, `AgroSmart_V5_TelemetryRollup`).** Triggered by the DynamoDB stream of the
  raw readings table (keys only), it keeps one item per station per UTC day with 96 slots of 15 minutes; each slot has
  the count, mean, minimum and maximum of every chart sensor. A touched slot is **recomputed from the raw readings**,
  so a repeated event, a re-sent reading or a late reading from the SD-card queue always gives the same result.
  Writes use an optimistic lock. Manual modes: `backfill` (fill the history, resumable), `verify` (prove a stored day
  equals the raw data) and `bounds`. Least-privilege role: it can only read the raw table.
- **Telemetry reading function 5.31.0:** `GET /telemetry?agg=auto` (+ `tz`) answers a chart from the summaries plus the
  last 30 minutes of raw readings, in at most 400 points, for windows of up to 400 days. Each point carries the mean
  and `agg: { n, min, max }`. Up to 6 hours the answer still comes from raw readings. Same ownership check, rate limit
  and guest field list as before. If the summaries are missing or unreadable, it falls back to the previous path.
  Without `agg`, nothing changes.
- **Web app 5.86.0:** chart periods of 6 h, 24 h, 7 days, 30 days and 1 year (plus custom dates up to 400 days). The
  tooltip says what each point is ("mean of 2 h") with the real minimum and maximum; the summary cards use the real
  extremes and a weighted mean; long periods show the year. Works unchanged with the older reading function.
- **Docs:** [ADR 0017](docs/adr/0017-fifteen-minute-rollups-for-long-charts.md);
  [data platform: today and the V6 plan](docs/arquitetura/plataforma-de-dados.md) (bronze/silver/gold, BI and data
  science roadmap); business rule RN-083; runbook RB-16; data model and OpenAPI updated (checked against the code in CI).

### Why
- A 24-hour chart read about 2,900 raw items; 7 days was cut at 6,000; a month was impossible. Now 24 hours reads
  2 summary items and a year about 365.

### Tests
- 31 for the summary function (validity rules, repeated and late events, deletes, optimistic lock, time budget,
  corrupted stored item, size, backfill/verify), 25 for the reading function (summaries plus tail, time zone, guest
  projection, fallbacks, and the same validity rules on both sides), 22 new for the web app (788 in total).

## [web 5.85.0 + rules 5.37.0] — 2026-12-19

### Added
- **Water use on screen.** A new "Water" card on the dashboard shows today, the last 7 days (bars) and the water saved
  in 30 days by schedules skipped for rain or wet soil, plus the last watering. Every number is an **estimate**
  (calibrated flow × time the valve stayed open, measured by the station) and carries "≈". "Where does this number
  come from?" explains the flow (value, date, method, provisional or not, ±margin) and who asked for the water.
  While the valve is still an LED on the bench, the card says so. The cloud has been computing these numbers since
  ack 5.36.0 / sched 5.33.0.
- **Audit log:** each watering shows its estimated litres; each skipped schedule shows the water it saved; the
  operation detail has a "Water" block.

### Security
- Firestore rules 5.37.0: the daily water totals (`water_daily`) are **read-only** for the owner and for a guest with
  an active pass; nobody writes them from the client. Flow calibrations (with the owner's notes) stay denied to every
  client. Guests never read the station document, so they never see the calibration record. Tests R62–R67.

### Notes
- Tests: 766 unit tests (17 new), 17 end-to-end scenarios (2 new), 67/67 rules tests.

## [web 5.84.0] — 2026-12-19

### Added
- **Schedules can no longer overlap.** Two active schedules of the same station must leave at least 5 minutes between
  the end of one watering and the start of the next, on any day, across midnight and from Sunday to Monday. Before,
  the app only warned; the scheduler already protected the valve by skipping the second watering, so the real risk was
  a watering silently lost (including back-to-back ones such as 06:00 for 10 min and another at 06:10). Paused
  schedules do not count and can still be saved; they can only be switched on without a clash. Guests are checked
  against every active schedule of the station, so a test schedule can never knock out the owner's. See RN-027.
- **The form shows the clash while you type:** clashing weekdays are marked, the other schedule is named, and a
  "Use HH:MM" button picks the next free time. "Duplicate" opens the copy at a free time. Clashes saved before this
  version are listed with a "Resolve" button. Create, edit, switch on and "Switch on all" re-read the schedules from the
  database before writing.

### Notes
- Firestore rules cannot compare one schedule with the others (no queries or loops in rules); a new emulator test (R61)
  documents this limit. Server-side validation of schedule writes is in the backlog.
- Tests: 749 unit tests (36 new), 15 end-to-end scenarios (4 new), 61/61 rules tests.

## [fw 5.35.1] — 2026-12-18

Robustness review of the station firmware: every change either closes the valve sooner or refuses a repeated
command; nothing new can open the valve.

### Fixed
- **A repeated "open valve" command can no longer slip through a busy lock.** The three "have I seen this command?"
  lookups give up when their lock is busy and used to answer "not seen". The durable reservation now re-checks the
  outbox and the idempotency ledger under the same lock as the write, and an already-seen `command_id` is neither
  executed nor answered with a new acknowledgement.
- **Crash-loop detection window is now longer than the watchdog.** The abnormal-reset streak was cleared after 3 min of
  uptime while the task watchdog needs 2 min to fire, so a hang starting after the first minute never counted. The
  streak is now cleared after 10 min, and a compile-time check ties it to the watchdog timeout.
- **Valve state and deadline are published before the relay pin is energized**, so the independent guard watches the
  valve from the first instant.

### Added
- **Independent valve guard reads the pin back.** If the state says "closed" while the pin is at the open level for two
  consecutive checks (1 s), the guard re-asserts the closed level. A boot self-test enables the read-back only when it
  returns the closed level for a closed pin. A stored deadline further ahead than the 900 s ceiling is treated as
  corrupt and closes the valve at once. The guard decision moved to a pure header (`core/valve_guard.h`).
- **Fault-injection campaigns in the host test suite** (run under AddressSanitizer/UBSan in CI): valve guard with a
  stalled task and corrupted variables (6,000 scenarios); power loss at every NVS write of the command store with
  redelivery (12,656 cuts, no command executed twice); power loss at every byte of an SD-card queue append (4,492
  cuts, no corrupted line published, no stored reading lost); and fuzzing of the pure parsers that read untrusted
  data (RTC memory after a brownout, log secret filter, OTA URL, SD line).


## [repo 1.16.16] — 2026-12-19 (no tag of its own)

### Changed
- **Power and backup diagram matches the parts bought for the reference installation.** The relay coil reservoir C1
  is 1000 µF / 25 V (22 µF also works), the bulk capacitor C3 is rated 25 V, and the valve fuse F1 is listed as 1 A
  (a fast-acting fuse works for this valve; use a time-delay one if it ever blows without a short). The mains-sense
  divider is now 100 kΩ over 100 kΩ + 47 kΩ in series (ratio 0.595, about 2.98 V at 5.0 V), built from parts already
  bought when the 68 kΩ resistor was out of stock; a 1:1 divider was ruled out because 2.5 V is too close to the level
  the pin needs to wake the station from deep sleep. Regenerated from `energia.json` 1.7.

## [repo 1.16.15] — 2026-12-17

### Documentation
- **Documentation review after the 16–17 Dec releases.** The versioning policy now lists what is live on 17 Dec
  (web app 5.83.0, firmware 5.35.0, command function 5.47.0, scheduler 5.34.0, acknowledgement function 5.37.0, rules 5.36.0,
  repository 1.16.15) and the external ESP32-C3 supervisor (code 1.0.0, not flashed yet).
- **New case study 9** ("Um LIGAR atrasado não pode virar água agora"): a valve-open command accepted while the router
  was off was delivered 32–62 s after the click by the persistent MQTT session; the server now gives "open" a 45 s
  validity, refuses it while the station is offline and never extends the validity of a resent `command_id`
  (command function 5.47.0). Evidence: RN-004 and `test_sendcommand_v5_47_0.py`.
- README roadmap updated for the garden installation (mains power first; backup battery firmware and the external
  watchdog afterwards). Case-study counts updated in both READMEs and the docs index.

## [web 5.83.0] — 2026-12-17

### Added
- **Collapsible side menu on desktop.** A button in the top bar, the `[` key, or the command palette folds the menu
  into a 72 px icon rail (names show on hover and keyboard focus, and stay available to screen readers). The choice is
  remembered in the browser; with no saved choice, 1024–1279 px screens start folded. The menu never folds by itself
  when changing pages. On a 1440 px screen the charts gain 216 px of width.
- **A notification panel you can act on.** Notifications are grouped into new and read, each one can be dismissed,
  "Clear all" empties the panel, dismissed ones can be brought back, and every action says what it did (announced to
  screen readers). Each notification shows where it leads. Read and dismissed marks live only in the browser: no new
  route, rule, or server data, and the audit log remains the record.
- **The About page says its diagrams are interactive.** An "Interactive" badge, a hint above each diagram that
  bounces until the first tap (honouring reduced motion), a chevron on every piece, and on phones the detail card opens
  right under the tapped piece.

### Changed
- **About page refreshed and shorter.** Long lists show the essentials with "Show all / Hide" (about 25 % shorter on a
  phone), and the content now covers the external ESP32-C3 supervisor, the 24-hour observation after an update, the
  emergency watering rule, and the fifteen architecture decision records.
- "New station" moved from the top bar into the station picker; menu labels now match page titles.
- The diagnostics panel and the "link a station" dialog are downloaded only when opened; the first screen stays at
  286 KB gzip (budget 300).

### Tests
- 19 unit tests and 3 end-to-end scenarios (notification panel, side menu, About page) on desktop and mobile.

## [repo 1.16.13] — 2026-12-17

### Security
- **Vite 6.4.5 → 6.4.6** in the web app's development tooling (`apps/web/package.json` and lock file), fixing
  CVE-2026-140097 / GHSA-p4f5-76q4-ffq7 (critical: a development server exposed on the network allows remote code
  execution; affected `>= 4.0.0, < 6.4.6`). Development scope only: the deployed site is static files built by Vite
  and never runs its server; the dev server and the E2E server bind to `localhost`. Unit tests (694), type check and
  the production build pass with the new version; the build budget is unchanged.

## [cmd 5.47.0] — 2026-12-17

Findings from the 2026-12-16 bench OTA test (router switched off on purpose during the download).

### Changed
- **Shorter validity for "valve on".** An ON accepted while the router was off reached the station up to 62 s later
  and opened the valve. ON commands now expire after 45 s (configurable 20–120 s); OFF and OTA keep 120 s.
- **No "valve on" while the station is offline.** When the stored presence says the station is offline, the command
  function refuses ON with HTTP 409 `station_offline` before reserving or publishing anything. OFF is never blocked.
- **A repeated "valve on" never renews its validity.** Re-sending the same `command_id` of an ON (still pending after
  30 s, or after a failed publish) is only published again inside the original 45 s window. After that the server
  answers HTTP 409 `command_expired` and publishes nothing, so an old intention can never open the valve now. A
  repeated OFF is still always accepted.
- **OTA lock covers the whole download.** While an update is downloading, the server lock now lasts 15 minutes,
  matching the web app's window (it was 5 minutes).

## [fw 5.35.0] — 2026-12-17

### Added
- **Heartbeat for the external ESP32-C3 supervisor.** The station toggles GPIO4 every 10 s only while all five
  critical tasks (valve, sensors, network/storage, display, buttons) checked in within the last 150 s, and samples the
  supervisor's own heartbeat on GPIO13 every 250 ms. Telemetry gains `sys.wdx` (`off`, `ok`, `absent`, `irregular`,
  `reset`) and `sys.wdx_n` (how many reset announcements the station has seen). The station logic includes the same
  protocol header as the supervisor firmware (`firmware/supervisor-c3/include/protocolo/wdx_protocol.h`) and is tested
  on the host against the real supervisor state machine. Without the supervisor wired, nothing changes for the station.
- **Feeding the task watchdog and checking in are now one call**, so a task cannot keep the internal watchdog happy
  while being invisible to the external one.
- **Sleep notice** (burst on GPIO4 before a deliberate deep sleep) ready for the battery firmware.
- **Bench-only fault-injection build** to prove the supervisor: serial commands that silence the heartbeat, stall one
  task, or freeze both cores with the internal watchdogs disabled, each behind a typed confirmation and only with the
  valve closed and latched. It is never built by default, has no remote trigger, and carries a marker string that the
  release script and CI reject in a field image.

### Changed
- The valve pin releases its deep-sleep hold only after it has been driven to the closed level at boot.

## [repo 1.16.12] — 2026-12-16 (published with fw-v5.35.0, no tag of its own)

### Fixed
- **Telemetry function tags now get a GitHub Release.** `tel-v` was documented in `CONTRIBUTING.md` and
  `docs/versionamento.md` but missing from the tag filter of `release.yml` and from the component map of
  `.github/scripts/release_notes.py`, so `tel-v5.29.0` was skipped as "not a release tag" (exit code 0, no release).
  Both now list `tel`; a tag shaped like a component tag with an unknown prefix now fails the plan instead of being
  skipped, and a test checks that the workflow filter and the component map list the same prefixes. Found by an
  external audit (16/12/2026).

## [web 5.82.1] — 2026-12-16

### Fixed
- **No false "no recent readings" alert when coming back to the tab.** After using another tab or app for a few
  minutes, the dashboard's top card briefly turned red ("no recent readings", "old sample") although the station never
  stopped. While a tab is hidden the 30 s polling pauses, but the card measured the age of the cached reading against
  the current clock. The age of a reading now only grows while the app keeps asking the cloud (up to the last API
  answer plus one polling round), and the latest reading is fetched again as soon as the tab is visible. A real outage
  still shows up right away, because every answer (even with the same old reading) renews the evidence; if it is the
  app that cannot reach the cloud, the card says so instead of blaming the station. Covered by unit tests and two
  end-to-end scenarios with a fake clock and a hidden tab (desktop and mobile).

## [tel 5.30.0] — 2026-12-19

_Never deployed on its own: it went live as part of tel 5.31.0 (there is no `tel-v5.30.0` tag)._

### Security
- **Per-person limit on telemetry reads (`GET /telemetry`).** A fixed 60-second window in the same DynamoDB table
  the command function uses: 120 per minute for the owner and 60 per minute per guest session. A short read (latest
  readings, `limit` up to 10) costs 1; a time-window, chart or large-page query costs 5. Over the limit the API
  answers 429 with `Retry-After`, before reading Firestore or DynamoDB. If the limit table is unreachable the
  function falls back to an in-memory counter and logs a throttled warning.
- **Guests only receive the fields the web app shows.** Each reading is filtered through a closed list of fields; a
  new firmware field reaches a guest only after it is added to the list. A test compares the list with the web app's
  parser, so the two cannot drift apart silently. The owner still receives the full reading.
- **No full user IDs in the logs** (first 8 characters plus a short hash, like the command function since 5.46.0).
- **CORS default without localhost:** with no `ALLOWED_ORIGINS` set, only the official domains are allowed.

## [fw 5.34.1] — 2026-12-16

### Fixed
- **The dashboard no longer shows the station online during a firmware download.** To free memory for the download the
  station leaves MQTT with a clean DISCONNECT, which makes the broker discard the last will; the retained presence stayed
  "online" for the whole download (up to 12 minutes plus restarts) and, if the update failed without internet, after it.
  The station now publishes an `offline` presence with `kind=ota_download` right before leaving. A host check fails the
  build if a new disconnect in the OTA code has no offline presence before it.
- **Offline detected in about 45 s instead of 90 s.** The MQTT keep-alive goes from 60 s to 30 s; the broker declares a
  silent client gone after 1.5 × keep-alive. 30 s is the lowest value AWS IoT Core accepts and pings at that rate are not
  billed. The delayed telemetry confirmation window follows it (75 s).
- **Quieter serial monitor.** The end-of-round line of the SD queue is info only when something happened (a failed
  publish, a read error or a backlog still draining); an idle hour drops from about 270 to about 13 lines.
- **Boot text after the EN button.** On the classic ESP32 the EN button reports a power-on reset, so the restart intent
  now reads "power on or EN button".
- **Host tests build with GCC 15.** Date and file-name formatting bound each field to its width, so
  `-Werror=format-truncation` no longer fires under the sanitizer job.

## [web 5.82.0] — 2026-12-16

### Fixed
- **Late confirmations survive a page reload.** When the station does not answer within 20 s but the server accepted
  the command, the web app keeps listening for that same command for up to 65 minutes. Reloading the tab used to drop
  that listener (the "not confirmed" warning stayed, but a confirmation arriving later never cleared it). The command
  being listened to is now kept in the tab's session storage, bound to the station, the action, the deadline and the
  signed-in user and guest session, and the listener resumes after a reload. It only listens: the command is never
  sent again.
- **OTA footer.** "Verified: vX" only appears when X is the target version; during an update it shows the version
  the station reports on connection.
- **Firmware version source.** The station health card says whether the version came from the latest reading or from
  the connection, and shows both when they differ.
- **Guest pass duration.** The owner can create passes of up to 4 hours, the documented limit (RN-050); a refusal for
  duration is shown in plain Portuguese without the field name.
- **Small screens and accessibility.** The calibration save button stacks under the text on 320 px screens and has
  enough contrast; pagination arrows have accessible names on mobile; the pressure column uses a text colour with a
  dark-theme variant.

## [sched 5.34.0] — 2026-12-16

Scheduler hardening before the field install. Only the `AgroSmart_Scheduler_Logic` function changes; times, time
zone, guest rules, forecast, OTA, idempotency and sweeps stay the same.

### Fixed
- **Default moisture target.** Without a stored target the scheduler used 100 % (always watered) while the web app
  showed 60 %. Both now use 60 %; the history records `target_source="default"` and a warning is logged.
- **Settings changed during the decision.** The reservation transaction re-reads the owner and the target. A
  different target triggers one re-evaluation; a second change skips with `skip_code="settings_changed"`; a different
  owner aborts. No HTTP call runs inside the transaction.
- **Error details.** A failed command stores only an error code; logs mask URLs, AWS host names, ARNs and account
  numbers.
- **Water counted twice.** Rewriting the same occurrence keeps the litres already counted.

### Changed
- **Server-side schedule limit.** At most 20 schedules per station (`skip_code="schedule_limit"`; a failed count
  never stops watering) and `duration_s` only from 10 to 900 s, matching the Firestore rules.
- **Unacknowledged command sweep.** The sweep looks only at the last 6 hours, newest first, in pages, using a
  composite index on `commands (last_status ASC, created_epoch DESC)`; without the index it falls back to the old
  query with a warning. A one-off manual invocation marks older commands that were never acknowledged.

## [fw 5.34.0] — 2026-12-16

Station firmware with an on-card black box and a new serial log format. Installed over the air on 2026-12-16
(bench test TB-46: five connection drops during the download, finished in 587 s of the 720 s budget, approved after
the self-test). Valve, schedules, telemetry and cloud behaviour are unchanged.

### Added
- **Black box on the SD card.** Warnings, errors and milestones are written to one file per UTC day (`/bb/YYYYMMDD.txt`),
  keeping 7 days, capped at 1 MB per day and 8 MB in total. A 2 KB ring in RTC memory with a CRC survives panics,
  watchdog resets and software restarts, and whatever is left in it is written on the next boot. Writes happen in
  batches every 5 s from the network task, never during an OTA update, with low memory or while the card is busy.
- **Restart intent.** Every software restart records its reason in RTC memory, and the boot line shows
  `reset=... intencao=...` and how long the previous boot lasted.

### Changed
- **Serial log format.** Every line carries the board's own UTC time, uptime, level and task. Levels are
  separated (errors, warnings, info, debug) plus a milestone level for boot, network, command, valve, OTA, card and
  time events.
- **Masking.** A central filter replaces URLs, signed-URL parameters, AWS host names, IPv4 addresses and long base64
  strings with `<mascarado>` before anything reaches USB or the card.
- **Network lines.** A Wi-Fi drop shows the radio's reason code, RSSI and channel; an MQTT session drop is logged
  immediately with its duration, and the reconnect line says how long the station was away.

### Known issues (fixed in 5.34.1)
- With the station idle, the SD flush summary is logged every 15 s at info level (about 280 lines per hour on the
  serial monitor; target 30). It does not reach the black box.
- Host tests built with GCC 15 under the sanitizers fail on two `-Wformat-truncation` warnings in the log time
  formatter and the black box file name; values are bounded at run time, the fix makes the bounds visible to the
  compiler.

## [sup 1.0.0] — 2026-12-16 (source published with fw-v5.34.0; not flashed yet)

### Added
- **External supervisor (ESP32-C3 SuperMini), firmware 1.0.0, not flashed yet.** A second, radio-less
  microcontroller watches the station: the station toggles a pin every 10 s only while all its critical tasks are
  alive, and after 5 minutes without a toggle the supervisor pulses the station EN pin for 200 ms (open-drain
  only). It never resets a station it has not seen alive since power-on, waits at least 8 minutes between resets,
  never more than 3 in any 60 minutes, and then tries once per hour. It has no wire to the valve; a reset closes
  the valve. A short burst on the same wire tells it the station is going to sleep on a low battery, and it reads
  the backup cell on its own divider, so at the end of the battery it gives at most one reset and then sleeps.
  The wire protocol for both boards lives in one header (`firmware/supervisor-c3/include/protocolo/wdx_protocol.h`);
  host tests run the simulated station against the simulated supervisor (24 h, dead station, power loss, sleep
  notice, battery end, 32-bit timer wrap), and a source guard with a self-test rejects any radio code or any
  other use of the EN pin. CI: a new host-test job in `firmware.yml`.

## [repo 1.16.7] — 2026-12-16 (published with fw-v5.34.0, no tag of its own)

### Changed
- **Power and backup design, revision 1.7: shopping list cut to the essentials.** The reference installation now buys
  only the cheap parts that keep the rails up and the relay isolated: the Schottky diode, the 5.6 V zener, the
  ceramic and bulk capacitors, the 1 % resistors, the battery and valve fuses with holders, and the valve varistor
  (a 275 V AC "431" part). The relay coil reservoir C1 is 22 µF from stock, enough because supply 2 feeds only the
  coil from a few centimetres away. Nothing removed touches the switchover to the battery, the isolated relay supply
  or the protections. The diagram (`energia-reserva.svg`) is regenerated from `energia.json` 1.7, and bench step 1 is
  split into a no-load check and a 1 A check that uses the battery charger itself as the load.

## [repo 1.16.6] — 2026-12-16 (published with fw-v5.34.0, no tag of its own)

### Added
- **README for the web app** (`apps/web/README.md`): how to run and test it, the `VITE_` variables (all public, never a
  secret), why the API host is `your-api-id` in `env.ts` and in the `connect-src` of the Content Security Policy (the
  exporter replaces it; to deploy your own copy, set both), and what the `/design` route is.

### Fixed
- **Out-of-date numbers and statements in the docs**, found by an external review: Firestore rules tests are 60 (R01–R60),
  not 51, in `security.md`, the arc42 document, the business rules, the threat model and the privacy page; web tests are
  670 (web 5.81.3), not 468. The arc42 document no longer says the V5 is frozen (it is active until and after the garden
  installation), that infrastructure as code waits for the V6 (it comes in the V5, after the installation, starting with
  `terraform import`), that the flow sensor is a V6 item, or that "wave (c)" of the command function is the plan (it was
  postponed on purpose; see section 9 of the function guide).
- A stale comment in `playwright.config.ts` pointed to a workflow that only exists in the source repository.

## [repo 1.16.4] — 2026-12-16 (published with fw-v5.34.0, no tag of its own)

### Added
- **Five new architecture decision records.** ADR 0012 (stay on Arduino core 2.0.17 for the field, with the bench
  memory numbers that ruled out 3.3.12), 0013 (no App Check while the public demo exists), 0014 (OTA only in the field,
  with a probation period), 0015 (the test image follows Ubuntu LTS only) and 0016 (manual deploys with a diagnose and
  confirm step). ADR 0011 stays reserved for infrastructure as code.
- **Three new runbooks.** RB-10 (the firmware signing key is lost, leaked or due for rotation), RB-13 (replacing the
  station board in the field) and RB-14 (budget alert or unusual cost).

### Changed
- **Firmware CI checks the embedded version for real.** The build job now fails when `FW_VERSION` cannot be read from
  `platformio.ini`; before, an empty value made the "version is in the image" check always pass.

## [repo 1.16.3] — 2026-12-16 (published with fw-v5.34.0, no tag of its own)

### Added
- **Alert for handled failures (OBS-WARN-01).** Some failures are handled inside a function, which then ends with
  "success": for example, a scheduled irrigation that could not be published to the station, or a rate limit falling
  back to in-memory counters because its table failed. The function error metric stays at zero, so no alarm saw them.
  A ninth alarm now sums 11 such log events from four functions (one JSON metric filter per log group, no code change)
  and sends an e-mail within five minutes. Runbook RB-00 lists each event and what to check.
- **Power and battery backup design (hardware, revision 1.5, approved, not built yet).** New document
  `docs/hardware/energia-e-reserva.md`: mains supply and a lithium cell joined by a Schottky diode, with the boost
  converter idling just below the mains rail; the relay coil has its own second supply on the same outlet, with an
  isolated ground, so the valve cannot be driven on battery even with a firmware bug. Battery states (battery,
  economy below 3.60 V, sleep below 3.45 V) for the station and the external supervisor, each with its own divider.
  The cell keeps its own protection board (DW01 + 8205A) plus a 2 A fuse, and the valve is switched on both wires
  (phase and neutral) because the side of the phase in a common outlet cannot be guaranteed. Current and voltage
  budgets, which supplies to use on the bench and in the field, bench adjustment steps and a failure-mode table.
  The wiring diagram is generated from a netlist (`docs/hardware/esquema/energia.json`) and checked in CI against
  the firmware pins.

### Changed
- **Hardware README.** The solid-state relay is no longer listed as an alternative for this valve: its datasheet
  minimum load (0.1 A) is above the valve current (about 0.03 A).

## [fw 5.33.3, ack 5.37.0, cmd 5.46.1] — 2026-12-16 (fw 5.33.3 ran on the bench station and was superseded by 5.34.0 before publication, so it has no tag)

Findings from the 2026-12-13 bench test (five router drops during one OTA download).

### Fixed
- **OTA download budget.** With five drops the download used 445.6 s of the 480 s budget. The station now allows
  720 s, and the pre-signed download link is valid for 900 s (clamped to 900–1800 s even if an older environment
  value is set). A contract test reads the firmware constants and checks that the budget fits in the link validity
  and in the web app's 15-minute "no answer" window.
- **OTA progress in the web app.** Since 5.30.6 the station reboots before downloading and reports "flashed,
  rebooting" from that clean boot, before its presence message arrives; the acknowledgement function ignored it
  as another session, so the panel stayed on step 2. A `done`/`failed` acknowledgement from another session now
  updates the OTA status only when it carries a boot id and belongs to the OTA command still in progress.
- **History texts** for a rollback after three crashes in the 24-hour probation and for the real cause of an
  interrupted OTA (power loss, crash, software reset, external reset).

## [fw 5.33.2] — 2026-12-13

Hardening of the OTA path for a station that, once in the garden, is only updated over the air.

### Fixed
- **Automatic rollback knows the previous version.** The 24-hour probation rollback read the other partition's
  version from the app descriptor, which the Arduino core fills with the ESP-IDF string, so the "never roll back to
  the same version" check always passed. The previous version is now stored in NVS when an OTA completes; an unknown
  previous version (an update installed by 5.33.0) still allows the rollback.
- **Reboot reason belongs to the current boot only.** `sys.rb_why` used to keep reporting the last controlled reboot
  forever (an old `net_offline_6h` showed up on later boots). The reason is now tied to the boot counter and only
  reported on the boot right after it was recorded; the probation rollback records `probation_crash`.
- **No unguarded window before an OTA download.** A flag set by an RAII guard covers the moment between the job
  leaving the queue and the download starting, so the button, emergency watering and ON commands are refused then.
- **OTA time budget also covers a running transfer.** No new connection is opened with less than 20 s left, and a
  transfer still running 60 s past the deadline ends with `ota_deadline`.
- **Interrupted OTA reports the real cause.** The ACK `detail` now says power loss, crash, software reset or external
  reset (the `reason` stays `ota_power_loss` for compatibility).
- **Watchdog registration is checked.** Each task's `esp_task_wdt_add` result is checked and counted in
  `sys.wdt_add_fail`; a new version with a task outside the watchdog is not approved and rolls back.
- **Emergency watering counts from the real outage.** The "last cloud contact" mark is also written when MQTT drops
  (at most once every 10 minutes), so the 24-hour countdown starts at the outage instead of up to an hour earlier.

### Tests
- New host test suite for these rules (90 checks, including `millis()` wrap-around).

## [cmd 5.46.0] — 2026-12-12

### Security
- **A stranger can no longer lock out a guest.** Redeeming a guest pass now checks the code before the brute-force
  lock. Before, anyone who knew the station ID (it is shown on the site) could send 30 wrong codes and the real
  guest's correct code was refused for 10 minutes. Now the correct code always gets in; wrong codes are still
  refused with the same generic answer and delay, and the lock becomes a warning in the log
  (`demo_pass_bruteforce_signal`). The per-IP limit (6 attempts per minute) and the 32⁸ possible codes are the
  real defence. Setting `DEMO_LOCK_BLOCKS_VALID_CODE=true` restores the old behaviour without a deploy.
- **The shared guest account heals itself.** If a guest deletes the shared demo account with their own session
  token, the next redemption recreates it with the same ID (no e-mail, no password), at most once every 10 minutes,
  and logs an error that can raise an alarm. A disabled account stays refused (that is the owner's off switch).
  An e-mail, phone number or linked provider on the account is reported once in the log, by provider name only.
- **Less personal data in logs.** Log lines carry the first 8 characters of the user ID and a short hash instead
  of the full ID, also when the ID appears inside an error message.
- **CORS default without localhost.** If the allowed-origins setting is ever missing, only the two official site
  addresses are accepted; local development adds `localhost` through the setting.

## [repo 1.16.1] — 2026-12-12

### Documentation
- Testing guide: new section on the end-to-end tests of the guest demo (Playwright on a desktop and a phone screen,
  fake Firebase and API, every outside request blocked), with how to run them; both READMEs list the command.
- Specification: schedule and manual irrigation durations are documented in seconds (`duration_s`, 10–900 s, with
  `duration_minutes` rounded up), with a table of boundary cases for the owner and the guest.
- README "What is proven" table: each claim now states the test, its date and its sample instead of an absolute.
  The offline e-mail alert is documented as about 25 minutes after the last reading, the value measured on the bench,
  instead of 15 minutes. Test counts updated (60 Firestore rules tests, 670 web app tests).

## [web 5.81.3] — 2026-12-12

### Fixed
- The "Now at the station" summary at the top of the Monitor reads the same command state as the irrigation card.
  While a command is on its way it says "Waiting for the station"; when the station did not confirm, it says the
  valve state is not confirmed (the valve may be open), shows the last known value and links to the safety stop.
  It never says "All good / Closed" while the irrigation card says "State not confirmed".
- The end-to-end tests' fake Firestore now understands `onSnapshot(ref, options, next)`, the form used to confirm
  commands. Before, that listener never fired and the test passed through the fallback polling; now a test proves
  the confirmation arrives through the real-time listener, and any error inside the fake fails the run.
- The "Update to vX" button and the "Settings" item of the mobile "More" menu (with the OTA badge) open the
  Firmware tab instead of the Irrigation tab.
- When the station is offline with the valve open or unconfirmed, the irrigation card says the stop cannot be sent
  or confirmed right now and to close the water valve on site.

## [web 5.81.2] — 2026-12-12

### Fixed
- A command that gets no confirmation within 20 s is still watched for up to 65 minutes (the MQTT broker keeps it
  for up to 1 hour with the station's persistent session, firmware 5.33.0). When the station's real confirmation
  arrives late, the "state not confirmed" warning clears by itself and the status line says when the station
  confirmed. Only the server-confirmed command document can resolve it (no cache, no telemetry fallback); an
  incomplete or unknown result keeps the warning and the safety stop button.
- In crash safe mode the station (firmware 5.33.0+) deliberately leaves the SD card unmounted; the health card now
  says "paused by safe mode" (amber) instead of "SD card SPI failure" (red).

## [web 5.81.1] — 2026-12-12

Safety fix: a valve STOP could be shown as confirmed while the station was offline and the valve was still open.

### Fixed
- The fallback confirmation from the station's telemetry (used when the browser's real-time channel is slow) now
  requires a reading that is **newer** than the baseline (`telemetry_seq` greater) and **taken after the command**
  (device time ≥ wait start − 5 s). The old "valve already in the requested state" rule accepted a stale reading
  from the offline SD-card queue, which was hours old.
- A STOP confirmed by telemetry no longer hides an "open" valve reported by Firestore for 5 minutes (now 10 s);
  showing "open" is the safe side because the stop button stays available.
- A 409 "manual reservation" conflict now turns the button into "Send safety stop".
- Diagnostics log the reading as `telemetry_seq`/`device_ts` instead of overwriting the record's own `seq`.

## [ack 5.36.0 + sched 5.33.0] — 2026-12-12

Estimated water use without a flow sensor: litres = calibrated flow rate × how long the valve was open.
Version 5.35.0 of the acknowledgement function was skipped (that tag marks a version reverted on 2026-12-08).

### Added
- Acknowledgement function: the first terminal acknowledgement of an "on" command stores a `water` block on the
  command and in the history (seconds open, where the duration came from, origin, estimated litres and the
  calibration id) and adds it once to a per-day total (`water_daily`, day in the station's time zone). The duration
  comes from the station's clock, never from server receive times, so acknowledgements delayed by the offline queue
  do not inflate it. Without a calibration the litres stay empty. A failure in this calculation is logged and never
  blocks the acknowledgement.
- Acknowledgement contract: optional `valve_open_s` (seconds the valve was open, measured on the station's
  monotonic clock) for a future firmware.
- Scheduler: every skipped schedule carries a machine-readable `skip_code`. Skips caused by forecast rain, the rain
  sensor or wet soil record the water not used and add it once to the per-day total.

## [fw 5.33.0] — 2026-12-12

Field build: the last firmware flashed before the station is installed in the garden; after that, updates arrive
only by signed OTA.

### Added
- **24-hour probation after an OTA update.** Once a new version is approved (90 s with MQTT up), it stays on
  probation for 24 hours. If it crashes three times in that period (panic or watchdog; power loss and brownout do not
  count), the station closes the valve, boots back into the previous version, blocks the new one from being offered
  again, and reports the rollback with the reason `probation_crash`. It only rolls back to a valid image of a
  different version that was not marked as bad.
- **Survival mode.** While the crash-loop safe mode is active the microSD card is neither mounted nor remounted, so a
  failing card cannot keep the board in a reboot loop; Wi-Fi, MQTT, live telemetry and OTA keep working.
- **Emergency watering without internet.** Schedules still run in the cloud. If the station has not reached the
  cloud for 24 hours (by its clock), the soil sensor is healthy with a reading under 10 minutes old and below 35 %,
  and it is not raining, the station waters once a day for the button duration, through the same safety checks as
  the physical button. It is reported as a local event with the reason `offline_emergency` when the link returns.
- Bench-only build flag `FIELD_TEST_CRASH_AFTER_S` (default 0) to crash on purpose and test both features.

### Fixed
- **A STOP sent while the station is offline is no longer lost.** The MQTT connection now uses a persistent
  session (`cleanSession=false`), so AWS IoT keeps unacknowledged QoS 1 commands for up to one hour and delivers
  them on reconnect. Before, a STOP published while the router was down was dropped and the valve ran until its
  requested duration ended. Expired ON commands, ON commands older than the last STOP and repeated `command_id`s
  were already rejected, so a late delivery cannot open the valve.
- **A late STOP cannot close a newer watering.** A STOP issued more than 5 s before the active watering started,
  and not aimed at it, is rejected with the reason `stale_off_newer_irrigation` without touching the valve. When
  in doubt (no valid clock or no `issued_at`) the station still closes the valve.
- **No lost reading when the microSD card fails and the link drops.** With the card out, a reading was published
  straight to the cloud and treated as delivered on "publish OK" (MQTT QoS 0 only means it reached the socket). If
  Wi-Fi dropped seconds later the reading was gone. It now waits in a small RAM ring until the MQTT session has
  stayed alive for the same 135 s confirmation window the card queue uses, and goes back to the queue otherwise.
- **Stricter approval after an OTA update.** A new version whose signature verifier failed its boot self-test is
  never approved (it would otherwise refuse every later update); the 10-minute deadline rolls it back. A bootloader
  error while approving keeps the partition pending and retries, instead of being reported as approved. The
  10-minute rollback deadline now also applies when only the bootloader marks the image as pending (power lost
  right after the switch, before the app wrote its own marker).
- A card pulled out in the middle of a read no longer turns the partial line into a "corrupted record" that gets
  discarded: a mid-line read failure stops the round, and an invalid line is read again before it is dropped.
- Timers that compared against an old `millis()` reference (card remount, card housekeeping, network supervisor,
  NTP, memory guard, presence) could stall for weeks after about 24.8 days of uptime. They now use unsigned elapsed
  time, and the safe-mode, brownout and OTA self-test deadlines use the 64-bit uptime.

### Changed
- Wi-Fi power saving is off (the station runs on mains power), for a steadier link with a weak signal.
- Three NTP servers instead of one.

## [web 5.81.0] — 2026-12-11

### Added
- End-to-end test of the guest demo with Playwright (`apps/web/e2e/`, `npm run test:e2e`), on desktop and on a phone
  viewport: the guest signs in with a pass code, starts the valve for 30 s, the station acknowledgement arrives, the
  guest stops it; a rejected pass code; guest settings are read-only and hide the place name; the server message is
  shown when display changes are rate limited (HTTP 429). Firebase is replaced by in-memory fakes and the API by a
  `.invalid` host answered by the test, and every scenario asserts that no request left the machine.
- The `Web app` workflow runs the end-to-end test after the production build.

## [web 5.80.1] — 2026-12-11

### Changed
- Everything that expands now has a clear way to collapse: a "Hide" button at the end of the expanded area (focus and
  scroll return to the toggle), toggles that say "Hide …" while open, and "Cancel" on the custom date panels.

## [web 5.80.0] — 2026-12-11

### Changed
- Login page in plain language: each highlight has one simple sentence with the technical terms in small print; tabs
  are "Owner | Guest" and the simulated customer sign-up moved to a link.
- Phone layout: sensor card captions wrap to two lines instead of being cut, pressure in the reading list has no
  decimals, page headers show only the title and station, schedule filters fit in two rows with bulk actions in a
  "⋯" menu, and Settings tabs wrap so none is hidden.

## [web 5.79.0] — 2026-12-11

### Changed
- Settings is split into tabs (Watering, Location and forecast, Sensor and display, Firmware, Guest); the tab is kept
  in the URL so notification links land on the right one. Card titles use plain language instead of internal jargon.
- Guests see a short read-only summary of how the station is configured instead of disabled form fields.
- Reading history opens as a table on desktop (list on phones), remembers the chosen view, and shows the firmware
  version only when it changes.
- Home: unavailable forecast is a single quiet line, the rain card no longer shows the raw sensor value, and the
  station health tiles no longer truncate.

### Fixed
- The display card no longer asks to update firmware 5.32.2 to 5.27.0 when the latest packet simply has not reported
  the display state yet.

## [web 5.78.1] — 2026-12-11

### Fixed
- Web app CI: four tests read the Firestore rules, the rules test suite and a Lambda through private-repository
  paths and failed here with `ENOENT`. A small helper now resolves both layouts and fails loudly if a file is
  missing. No user-facing change.

## [web 5.78.0 + rules 5.36.0] — 2026-12-11

### Changed
- Schedules: watering duration now uses the same scale as manual watering: 10–60 s in 1 s steps, then 30 s
  steps up to 15 min (guest: up to 5 min), with −/+ buttons and shortcuts. `duration_s` is written together with
  `duration_minutes` rounded up. Lists, weekly totals and overlap detection count seconds.
- Schedule time: an analog 24 h clock dial (outer ring 12, 1–11; inner ring 00, 13–23). Tap or drag to pick the
  hour, then it switches to minutes (labels every 5, drag in 1-minute steps). Keyboard support and direct typing
  of HH and MM remain available.

### Added
- Firestore rules 5.36.0: optional `duration_s` (integer 10–900) that must match `duration_minutes` = ceil(s/60).
  Emulator tests R57–R60.

## [sched 5.32.0] — 2026-12-11

### Added
- Scheduler: a schedule may carry `duration_s` (integer seconds, same scale as manual watering). A valid
  `duration_s` takes precedence over `duration_minutes`; older schedules are unchanged. Guest and valve caps
  still apply.
- Scheduler: a side-effect-free warm-up event for the deploy smoke test (no scheduling cycle, no command).

## [web 5.77.0] — 2026-12-11

### Changed
- Charts: the chart sits right under the sensor chips (visible without scrolling on a phone); the selected sensor
  is filled with its own colour; short sensor names; period summary as Last/Min/Average/Max tiles; plain coverage
  sentence without internal service names.
- Logs: five main filters plus "More filters" (new "Alerts" filter); entries grouped by day in the station's
  time zone with the time first; operation number moved to the details window; selection checkboxes only after
  "Select".
- Schedules: "climate AI" renamed to what it is, the rain forecast; one tile for active schedules and the limit;
  filters on one line on desktop.
- New schedule time picker: large hour and minute with +/− buttons (1 h and 5 min, 44 px touch targets), direct
  typing with range checks, arrow and Page keys, and six common times. Always 24 h.

## [web 5.76.0] — 2026-12-11

### Changed
- About page (public, no login) brought up to date: firmware 5.32.2 installed over the air only, with the download
  resuming after each of 9 router power cycles; soil sensor that tells "out of the soil" from "no signal"; simpler
  everyday screens; plain error messages; API safety switches that fail closed; every test suite with one command.
  Three new engineering decisions, two new proof tiles, and test counts that are checked against the real suites
  (Firestore rules: 56; cloud functions: 280+).

## [web 5.75.0] — 2026-12-11

### Security
- No screen shows raw error text any more (English Firestore messages, browser errors, internal ids): a single
  helper turns errors into plain Portuguese, and a guard test blocks `err.message` in components.

### Fixed
- Guest pass: tapping a protected owner schedule now shows a visible notice instead of seemingly doing nothing.
- Mobile: chart filters wrap instead of scrolling out of view; weather label no longer truncated.
- Technical jargon removed from everyday screens; test e-mails use example.com.

## [web 5.74.1] — 2026-12-11

### Changed
- The "change in Settings" link on the irrigation card now scrolls straight to the default-duration card,
  highlights it briefly and focuses its control (no flashing when the system asks for reduced motion).

## [web 5.74.0 + rules 5.35.0] — 2026-12-11

### Changed
- **Sensor cards** back to two rows of three on desktop. Clicking a card opens a quick 24-hour chart of that
  sensor (min, average, max); one cached 24 h query (144 points) serves all six cards, loaded only on click.
- **Station health** is a single card: a larger summary (Wi-Fi, SD card, upload queue, firmware) and one
  "show all details" toggle that includes the technical details (the separate dialog is gone).
- **Weather forecast** states it is the forecast for the station's location. The owner can name the place;
  guests only see "station location (approximate area)". Desktop banner shows the next 3 days.
- **Manual irrigation shortcuts** (30 s, 1, 5, 10, 15 min) on the home screen apply to that run only; the
  default and fine-tuning stay in Settings.

### Security
- Firestore rules 5.35.0: optional `settings.location_label` (string up to 60), owner-only; not copied to the
  guest projection (emulator tests R55–R56).

## [web 5.73.0 + rules 5.34.0] — 2026-12-11

### Changed
- **Manual irrigation in seconds.** New duration picker: 10–60 s in 1 s steps, then 30 s steps up to 15 min
  (guest pass capped at 5 min). The command API and firmware already took seconds (max 900 s), so only the web
  app and the Firestore rules changed.
- **One default for both buttons.** The default set in Settings is used by the web button and pushed to the
  station's physical button (whole minutes until firmware 5.33.0), confirmed by the station's ACK.

### Security
- Firestore rules 5.34.0: optional `settings.manual_valve_duration_s`, integer 10..900, owner-only writes
  (emulator tests R52–R54).

## [web 5.72.0] — 2026-12-11

### Changed
- **Leaner screens.** Manual irrigation status shows "Watering until HH:MM:SS" instead of the ACK latency; the
  station display card has a single toggle (light for 5 min, same as the physical button / turn off) and an
  "always on" switch; the station health card collapses to a one-line summary (Wi-Fi, memory card, upload
  queue) and anything not green stays visible while collapsed; the "now at the station" summary is a thin strip
  on desktop; sensor cards are smaller and open the chart for that sensor.

### Security
- The empty-data screen no longer shows an internal cloud table name, and API errors no longer show the raw
  error message (both were visible to guest users).

## [web 5.71.0] — 2026-12-11

### Fixed
- **Soil calibration form showed factory values after a successful calibration.** The form read the values
  stored in the device settings document, which is not updated when the station acknowledges a `config`
  command, so it fell back to 3000/1200 even though the station was using the new pair; saving only the
  telemetry interval would have sent the old pair back. The form now starts from what the station reports
  in every telemetry packet (`sys.soil_dry`, `sys.soil_wet`, `sys.tele_int_ms`), falls back to the stored
  settings only when the firmware does not report them, and stores the confirmed values after the ACK.

## [web 5.70.0] — 2026-12-11

### Added
- **"Water anyway?" confirmation on manual irrigation.** When the latest reading shows soil moisture at or
  above the target, or the station is detecting rain, the start button asks before sending the command
  (same dialog as sign-out, focus on "do not water"). These are the two cases in which a schedule would be
  skipped. It does not block: manual irrigation remains the person's decision. Stopping never asks. With a
  soil sensor fault or a stale reading there is no question. The choice is recorded in the diagnostics
  export (`ui.valve.start_advice`). Interface only: authorization stays on the server.

## [repo 1.15.0] — 2026-12-12

### Security
- The public exporter now has two more fail-closed checks: any file under the private `docs/` folder is refused
  even if an allowlist line covers it by mistake, and any file that carries the private-only marker is refused
  wherever it is copied. Both run before anything is written, and the marker is part of the scanner self-test.

## [repo 1.14.0] — 2026-12-11

### Fixed
- Release notes for `fw-v5.32.2`: the tag was pushed before its changelog section existed, so the release
  workflow refused it ("a tag without a section is not released"). The section below was added afterwards and
  the release is created by the workflow's backfill mode.

### Changed
- Firmware releases now follow the same pull-request flow as the web app: the station is updated by signed OTA
  first, and the firmware tag and this snapshot are published only after the station reports the new version
  and the published code is byte-for-byte the code of the signed build.

## [fw 5.32.2] — 2026-12-11

Station firmware delivered over the air only (signed OTA), as it will be in the field. It also carries the work
of 5.32.0 and 5.32.1, two bench builds flashed over USB and never released.

### Changed
- **Arduino core stays on 2.0.17 for now.** Moving to Arduino ESP32 3.3.12 with its stock precompiled settings
  (5.32.0) failed on the bench for RAM: the base image is about 25 KB heavier and, with the MQTT/TLS session
  open, only about 18 KB stayed free (largest block 7.9 KB), so the memory guard rebooted the board. The 3.3.x
  build keeps compiling in CI for a second phase with a project-tuned ESP-IDF configuration.
- Kept from that work, valid on both cores: a boot self-test of the OTA signature verifier (a known-good
  signature must pass and a tampered one must fail), task watchdog set through a core-independent API, SHA-256
  helpers for Mbed TLS 2.28 and 3.x, a `[CORE]` boot line with the Arduino, ESP-IDF and Mbed TLS versions, and a
  20 KB largest-free-block floor before the MQTT TLS handshake.
- **Soil sensor faults tell "out of the soil" from "no signal".** A reading outside 100..4080 is re-read three
  times within the same packet; a confirmed fault is sent as `sensors.soil_fault_kind` (`high` or `low`), with
  `sensors.soil_mv`. Logged only on transitions; the OLED shows which case it is; schedules keep being skipped
  while the fault lasts. 11 dB attenuation is set explicitly on the analog pins.
- Remote configuration: if a value is saved but cannot be applied in RAM, the previous value is written back;
  the configuration lock is retried before a lock-free read.
- **Memory card:** mounted with 3 file slots instead of 5 (about 8 KB of RAM back); `sys.sd_err_ago` reports
  how long ago the last write error happened, so the web app can show a recovered card as healthy.
- **Real-time clock:** if the DS3231 does not answer at boot, it is probed again every 60 s and set from NTP
  once found, without a reboot.

### Verified on the bench (2026-12-11)
- Signed OTA 5.32.1 → 5.32.2 with the router power-cycled during the download: 9 attempts, each one resuming
  from the bytes already written (HTTP 206), SHA-256 and ECDSA signature checked, 90 s self-test approved.
- Commands sent straight to the station's MQTT command topic, without a download URL: the genuinely signed
  5.31.0 was refused as a downgrade (`ota_downgrade_blocked`) and 5.32.2 with a swapped SHA-256 was refused
  (`ota_signature_invalid`).
- RAM with the MQTT session open: about 52 KB free and a 41 KB largest block (5.32.1: about 44 KB and 33 KB).

### Tests
- Host tests: signature verifier against Mbed TLS 2.28 and 3.6 (29 checks), soil reading (2,310 checks), card
  queue with the file-slot limit enforced (peak: 1 open file).

## [web 5.69.0] — 2026-12-10

### Changed
- **Soil card tells "out of the soil" from "no signal".** A reading above the valid range (the capacitive
  sensor in the air saturates the ESP32 ADC) now shows "FORA DO SOLO"; a reading below it (loose cable or
  unpowered sensor) shows "SEM SINAL". Both show the raw reading and both keep schedules suspended. Before,
  the two cases shared the label "CABO/ADC". Works with older firmware, which does not send the fault kind.

### Added
- **Assisted soil calibration.** The calibration card shows the station's current raw reading and the
  calibration stored on the board, and offers "use current reading as dry / as wet" buttons, enabled only for
  a recent reading without a fault.
- Diagnostics export includes `session_seq`, `soil_fault_kind`, `soil_mv`, `soil_dry` and `soil_wet`.
- Telemetry contract: optional `sensors.soil_fault_kind` (`high` / `low`) and `sensors.soil_mv`, sent by
  station firmware 5.32.2 (sources in this snapshot; release notes follow when it is bench-approved). An
  out-of-range soil reading is re-read three times within the same packet before the fault is raised.
- Hardware guide: voltage divider and pull-down at the soil sensor input (GPIO34).
- **Memory card health recovers by itself.** With firmware 5.32.2 the station reports how long ago the last
  card write error happened (`sys.sd_err_ago`). When the card is working and the last error is more than one
  hour old, the health card goes back to green ("recuperou sozinho") and keeps the count; before, one isolated
  error kept the warning until the next reboot. Older firmware behaves as before.
- Firmware 5.32.2 also mounts the card with 3 file slots instead of 5 (about 8 KB of RAM back); the host test
  of the card queue now enforces that limit (peak: 1 open file).

## [cmd 5.45.0 + tel 5.29.0] — 2026-12-10

Command function 5.44.0 and telemetry function 5.28.0 were never deployed on their own: both changes reached
production together in 5.45.0 and 5.29.0, and are described here.

### Security
- **CORS fails closed on a wildcard (5.44.0 / 5.28.0).** If the allowed-origins setting is ever set to `*` by
  mistake, both functions ignore it and fall back to the official list of site addresses, so a misconfiguration
  can no longer let any website call the API from a browser. One warning (`cors_wildcard_ignored`) is logged
  per container, without the configured value. With the current configuration nothing changes.
- **Authentication and ownership checks are fail-closed (5.45.0 / 5.29.0).** `REQUIRE_AUTH` and
  `ENFORCE_DEVICE_OWNERSHIP` can only be turned off by the exact value `"false"`. Before, any value other than
  `"true"` (such as `"1"` or `"true "`) silently disabled the check that the caller owns the station. Turning a
  check off on purpose now logs the warning `security_flag_disabled`.
- **No internal error text in stored command results (5.45.0).** When an unexpected error happens after a
  command is published, the command document now stores only an error code (exception class plus the AWS error
  code), never the exception message, which could contain internal endpoints. The full text stays in the
  function's log only.

### Tests
- `test_cors_wildcard_v544.py` (10 cases, both functions): `*` alone, `*` inside the list, log without the
  value, unchanged behaviour with the current configuration, and no wildcard in any HTTP response.
- `test_flags_erro_v545.py` (11 cases): the two flags in both functions, the error-code helper, and the
  handler storing only the code. All 11 fail on the previous code and pass on the new one.
- The 82 unit tests and the 201 characterization tests pass.

### Changed (repository tooling, released with these tags, not with a `repo-v` tag)
- The release script can publish **several functions that are already deployed in one release**: one tag and
  one deployment manifest per function, in the same order. Each function's code must match the manifest printed
  by the deployment, every changed production file must belong to one of the listed functions, and each tag
  prefix must match its function.
- New `tel-v` tag prefix for the telemetry reading function.

## [repo 1.13.0] — 2026-12-10

### Added
- **Every test suite with one command, on any machine with Docker:** `docker compose run --rm testes`.
  - `tools/dev/Dockerfile` builds a test image with the CI's own tool versions: Ubuntu 24.04 with g++ 13 (the
    GitHub runner), Python 3.11 (the Lambda runtime), Node.js 22, Java 21, PlatformIO with the ESP32
    toolchain, ArduinoJson v6.21.5, and the hash-pinned Python and npm lock files. The Firestore emulator is
    downloaded while the image is built.
  - `tools/dev/testar.sh` runs the same commands as the workflows: cloud functions, Firestore rules, web app,
    documentation checks, firmware host tests, the same tests under ASan/UBSan, and the ESP32 build with
    placeholder secrets. It ends with a summary table and exit code 0 only if everything passed; `rapido`
    skips the two slow suites, and suites can be named one by one. It also works without Docker.
  - Base images pinned by digest; layers go from stable to volatile, so a code-only change rebuilds in
    seconds.
  - `.dockerignore` keeps secrets, keys and certificates out of the image even if a local copy has them. The
    firmware build uses `secrets.example.h` and refuses to run if a real `secrets.h` is present.
- **"Test image" workflow:** builds the image and runs every suite on `main` and every Monday, so the
  one-command path cannot rot unnoticed.

### Notes
- Building the image found two problems before release:
  - **Different compiler:** the first base (Debian 12, g++ 12) reported a false `-Wformat-truncation` under
    the sanitizers that the CI's g++ 13 does not. Fixed by using the runner's own OS.
  - **Hidden failure:** a `| tee` without `pipefail` kept the step green while a suite failed. Fixed with
    `shell: bash`; every earlier workflow already declared it.
- Measured on a GitHub runner: all seven suites in about 3 min 10 s inside the image.

## [repo 1.12.0] — 2026-12-10

### Added
- **Business-rule tests for the cloud functions** (73 new pytest cases, `cloud/aws/tests/caracterizacao/`):
  - `test_regras_sendcommand.py` proves RN-001, RN-002, RN-004, RN-005, RN-006 and RN-008 through the real
    handler with the in-memory Firestore and a captured MQTT publish: unknown actions (400, nothing
    published), the 1–900 s duration and its ceiling even with a larger environment value, the 120 s
    validity, a busy valve (open or still pending) answered with 409 and who holds it, a stale lock that
    expires, "OFF is always accepted", the 6-in-a-row burst guard with its 30 s refill and `Retry-After`,
    and "valve on" during a firmware update.
  - `test_regras_agendador.py` proves RN-009, RN-022, RN-023, RN-025, RN-032 and RN-062: each reason a
    schedule is skipped (and its history entry), the order of the decision chain, the telemetry age formula
    and the fail-closed cases (old, 61 s in the future, missing or text rain flag, missing soil-fault flag,
    moisture out of range), at most 50 schedules per run and the time budget, Open-Meteo retries and cache,
    and which commands become "unconfirmed".
  - Every rule was also checked the other way round: 14 deliberate code breaks, 14 caught. The telemetry
    tests run on a frozen clock (an early version passed or failed depending on runner speed; found by
    running the suite 15 times).
- Business-rule table: 12 gaps closed; 7 remain (6 firmware rules and RN-026, not yet enforced on the
  server), plus the firmware half of RN-002, RN-004 and RN-006.

### Fixed
- Out-of-date numbers: web tests (455 / ~450 → 468 at web 5.68.0, "460+" in the READMEs), the arc42 header
  (site 5.67.1 → 5.68.0) and threat-model entry P-09, which said the App Check code was "still ready": the web
  app removed it in 5.59.0, so turning it back on means re-implementing it.

## [repo 1.11.0] — 2026-12-10

### Added
- **Command function guide** (`docs/arquitetura/funcao-de-comandos.md`, Portuguese): the function after
  the refactoring into modules. Numbers before and after, a module map, one table per module (lines,
  purpose, business rules, functions), what stayed in the main file and why, every route, a sequence
  diagram of one "valve on" command with every early exit (400, 401, 403, 404, 409, 429, 503), the
  composition root in ten lines, packaging and the deploy with immutable versions, the tests that
  guard it, and what is still left, with a recommendation for each item. Linked from the arc42 document,
  the documentation index and the package README.

## [web 5.68.0] — 2026-12-09

### Added
- **Interactive architecture map** on the project page (`/sobre`, no login): eleven parts of the system
  grouped by where they run. Choosing one shows what it does, its technology, its safeguards, one measured
  or tested fact and the document that explains it; the parts it talks to are marked and clickable, so a
  visitor can follow the data. Keyboard: Tab and the arrow keys. On narrow screens the page scrolls to the
  detail card.
- **"What if…?" failure simulator** (Portuguese, "E se…?"): six situations taken from the failure-mode
  analysis (internet down with the valve open, power loss, a repeated command, rain, a tampered firmware,
  an abusive guest). The steps appear one by one, each marked with who acts (station, cloud, site, person),
  and end in the final state and the evidence. Animations stop with the system's "reduce motion" setting.
- **"Technical documentation"** section linking the case studies, arc42, threat model, FMEA, wiring
  schematic, business rules, API contracts, ADRs and privacy notes.

### Changed
- Content brought up to December 2026: 7 measurements (barometric pressure), "Proofs and tests" with the
  12.3-hour offline result, 180+ cloud-function tests and the 10 CI checks; timeline with the pressure
  sensor, the reproducible repository, the engineering documentation, the refactoring in production and the
  offline alert; next steps without items already done; robustness, security, hardware, data and stack.

### Tests
- 13 new tests (468 in the web app). They check that every architecture link is two-way, that every
  documentation link points to a file that exists in this repository, and that the numbers in the
  scenarios match the business rules (3 minutes offline, 70 % rain forecast, 200 ms rain sampling, guest
  limits). Initial bundle unchanged (281.3 KB gzip); the page chunk is 19.3 KB.

### Hardware documentation
- Wiring schematic 1.1: the microSD module has a 1000 µF / 10 V electrolytic capacitor (installed); a
  100 nF ceramic in parallel is recommended.

## [repo 1.10.0] — 2026-12-09

### Added
- **Wiring schematic generated by code** (`docs/hardware/esquema-eletrico.svg`): the ESP32, the I2C
  modules, the microSD card, the four analog sensors, buttons, the optional battery divider, the relay
  module and the 220 V side with its protections. It is drawn from a small netlist
  (`docs/hardware/esquema/ligacoes.json`) by a dependency-free script, and the Docs workflow fails when a
  GPIO or an I2C address in the netlist differs from the firmware headers (`board_pins.h`, `i2c_bus.h`),
  when the firmware gains a pin the schematic does not show, or when the committed SVG is not what the
  generator produces. Checked with deliberate mistakes (a swapped GPIO, a wrong I2C address).
- **Command-flow animation** in both READMEs (`docs/images/command-flow.*.gif`): eleven frames that
  follow one command from the click to the valve and back as a confirmation, naming the safeguard at each
  hop. It is an illustration drawn by `docs/images/gerar_animacao.py`, not a screen recording.
- **Firmware host tests under AddressSanitizer and UndefinedBehaviorSanitizer** (new CI job). All suites
  are clean. The first run found one item: the BMP280 pressure compensation, taken from the datasheet's
  reference code, left-shifts negative 64-bit values, which is undefined before C++20 (GCC defines it).
  That check is switched off with a comment in the workflow until the next firmware release rewrites
  those shifts as multiplications.

### Changed
- Published configuration: the OTA bucket name in the firmware defaults and the Firebase sender ID in the
  web defaults are now placeholders, like the other environment-specific values. The exporter has a rule
  and a self-test for each.
- Hardware bill of materials: decoupling capacitors on the microSD module.

## [repo 1.9.0] — 2026-12-09

### Added
- **GitHub Releases for every version tag** (`.github/workflows/release.yml`). The notes of each release
  come from its section of this changelog (`.github/scripts/release_notes.py`, 12 tests): shared sections
  say so, a version that a later one rolled back is flagged, and relative links are pinned to the files
  as they were at that tag. A tag without a changelog section stops the workflow before anything is
  created. Each release carries the source archive of the repository at that tag, its SHA-256 and a
  signed build provenance (Sigstore keyless, GitHub artifact attestations), verifiable with
  `gh attestation verify`; repository releases also carry the SBOM. The plan job only reads; only the
  publish job can write, sign and attest. Releases for the 58 existing tags are created by running the
  workflow by hand (preview first, then publish), in tag order, with the newest `repo-v` marked Latest.
- **Case studies** (`docs/estudos-de-caso.md`, Portuguese): eight real problems (OTA memory, 12-hour
  outage with no reading lost, idempotent commands, refactoring in production, the authorizer cache
  decision, open-loop control found by the FMEA, a CI-only failure, dependency alerts), each with the
  measured result and links to its evidence.
- **README "In 60 seconds"** (both languages): six proven results with their evidence, a reading path by
  available time (1, 10 and 30 minutes) and a release badge. The Portuguese README now has the
  screenshots too.

### Changed
- Changelog sections added for releases that had none: web 5.67.0, web 5.67.1 and repo 1.5.2.
- Versioning policy: how releases are built and verified; the presence function's tag is listed.
- The Docs workflow also runs the release notes tests, so a changelog heading the generator cannot read
  fails the build.

## [repo 1.8.0] — 2026-12-09

### Added
- **E-mail when the station goes silent** (failure mode FM-09). A CloudWatch alarm on the free
  `AWS/IoT TopicMatch` metric of the telemetry rule fires after 15 minutes without a single reading and
  sends a second e-mail when readings resume. Missing data counts as a problem, because a silent station
  publishes no metric at all. It reuses the SNS topic of the other alarms: 8 of the 10 free alarms.
  The FMEA detection score for FM-09 drops from 3 to 2; its priority stays Medium, because knowing about
  the outage does not run the missed schedules. Runbooks RB-00 and RB-01 cover the new alarm and its
  known limits (a telemetry interval above 10 minutes would cause false alarms; the metric sums every
  station, which is fine for the single station deployed today).
- **Mermaid check in CI.** Every ```` ```mermaid ```` block in the documentation (19 today) now goes
  through the official Mermaid parser in the Docs workflow. A syntax slip such as a `;` inside a sequence
  message used to reach the page as an error box; now it fails the build. Pinned in
  `docs/contratos/package-lock.json` (mermaid 12.4.1, jsdom, DOMPurify; `npm audit`: 0).

### Changed
- Changelog entries are back in newest-first order.
- Threat model 1.5 (D-05: 8 alarms), FMEA 1.1, privacy notes and the arc42 risk table updated.

## [repo 1.7.0] — 2026-12-09

### Added
- **Architecture document in the arc42 format** (`docs/arquitetura/`, Portuguese), covering:
  - quality goals and constraints;
  - C4 context, containers, and the inside of the station and of the command function, in Mermaid;
  - five runtime views: manual command, offline telemetry, schedule with weather forecast, guest-pass
    claim, signed OTA;
  - deployment, and how each part reaches production and how it is undone;
  - cross-cutting concepts;
  - 16 quality scenarios, each with a measure and its evidence;
  - risks and technical debt, stated plainly: no staging environment, infrastructure by scripts rather
    than IaC, open-loop valve control, Python 3.11 end of support.
- **Documentation index** (`docs/README.md`), organised by Diátaxis: explanation, reference and guides.
- **Four new ADRs:**
  - 0007: every change through a pull request, with three restore layers;
  - 0008: documentation as code, with contracts verified against the code;
  - 0009: a composition root to split the command function;
  - 0010: the station alone guarantees the valve's safe state.

### Changed
- READMEs, the English architecture summary and the specification index link to the new documents.
- Threat model 1.4: P-05 (old service-account credentials) is in progress. Read access was removed from
  five IAM policies; the old Google keys had already been disabled since 22 Nov; deleting them is
  scheduled from 12 Dec.

## [cmd 5.43.0] — 2026-12-09

### Security
- **The IP of someone trying to claim a guest pass is now pseudonymised with HMAC-SHA256 and a secret key.**
  - **Where:** in the attempt counters (DynamoDB, about 2 minutes) and in the function's logs (30 days).
  - **Why:** until 5.42.0 it was a plain SHA-256, which can be reversed by hashing all 2^32 IPv4
    addresses (threat model P-04, LGPD O5).
  - **The key:** 32 random bytes in an SSM SecureString (standard tier, `aws/ssm` key, no cost). It is
    created by a provisioning script that never prints it, only the command function's role can read it,
    and the function reads it once per container.
- **Without the key** (missing parameter, no permission, SSM down, a short or invalid value), the limits
  keep working exactly as before, with SHA-256. One warning is logged and the key is retried every 5
  minutes, so no deployment order can break the guest-pass claim.
- **The warm-up call now loads the key** and reports which pseudonym is in use (`"ip_hash": "hmac"` or
  `"sha256"`), never the value.
- **13 new unit tests** (`test_ip_hmac_v543.py`) cover:
  - HMAC with the key, different from the old hash and from another key;
  - one SSM read per container, and retry only after 5 minutes;
  - every fallback reason;
  - key and IP never logged;
  - the DynamoDB counter key;
  - the warm-up report.

  The 93 characterization tests and 35 guard tests are unchanged.
- **Still out of scope:** the raw IP stays in the API Gateway access log (30 days), recorded as LGPD-04.

## [cmd 5.42.0] — 2026-12-09

### Changed
- **Second wave of the command function split.** 30 more functions move into five new modules inside the
  same Lambda:
  - `limites.py`: rate limits, guest quotas, the per-station relay bucket;
  - `ota.py`: version, server-side ECDSA signature check, S3 artifact, station readiness;
  - `comandos.py`: reserved prefixes, idempotency conflicts, valve lock, MQTT topics, pass code;
  - `respostas.py`: CORS, JSON responses, request body;
  - `demo_view.py`: the guest's reduced station view.

  The main file goes from 3,880 to about 3,250 lines.
- **Each moved function keeps its body unchanged.** Whatever it used from the main file now arrives as a
  keyword-only parameter with the same name: settings read from the environment, AWS clients, other
  functions, the logger. In the main file, a wrapper with the original signature passes those values in.
  - So the main file is the composition root: it alone reads the environment and builds clients.
  - The modules hold no state, read no environment and make no network calls.
  - Tests that patch a name in the main file, or reload it with different environment variables, still
    work, because the wrapper reads the global at call time.
- **Proof:**
  - An AST comparison against 5.41.0 shows identical bodies, injected parameters exactly equal to the
    names each function used, wrappers that only forward, and the rest of the file unchanged.
  - The comparison was tried against deliberate mutations, and every one was caught.
  - 48 unit and 93 characterization tests pass without any change to a behaviour test.
- **The guard tests were rewritten for the new rules (35 tests):**
  - imports limited to the standard library and the package;
  - no module-level state;
  - no free name that is not a parameter or an import;
  - every package name reachable from the main file, either as the same object or as a forwarding-only
    wrapper;
  - one behavioural check that patching a setting in the main file reaches the moved function.

## [repo 1.6.0] — 2026-12-09

### Added
- **Failure modes and runbooks** (`docs/operacao/`, Portuguese).
  - **FMEA:** 27 failure modes across the station, the OTA path and the cloud. Each one lists the effect,
    the automatic reaction and the safe state it ends in, how it is detected, a severity/occurrence/detection
    score and the evidence.
  - **Main finding:** the three high-priority items share one cause, open-loop control. There is no flow
    sensor, so a welded relay, a valve that never opened or a soil probe out of the ground go unnoticed.
    The fix is recorded for V6.
  - **10 runbooks:** triage of the 7 e-mail alarms, station offline, OTA rollback, faulty sensors, SD card,
    weather API down, HTTP 429, station certificate rotation (key generated on the PC, OTA rollback as the
    safety net), Lambda deploy rollback and replay of messages an IoT rule could not deliver.
- **ADR 0006:** keep the API authorizer cache at 300 s. The authorizer only validates the token and grants
  the whole stage; guest sessions and station ownership are checked by the functions on every request. The
  cache's only real effect is that a token can pass the gateway for up to 5 minutes after it expires. The ADR
  lists the conditions for revisiting the decision.

### Changed
- Threat model 1.2: P-01 decided (ADR 0006), P-11 now points to the certificate runbook, D-07 to the replay
  runbook. Specification, troubleshooting guide and READMEs link to the new folder. The versioning table
  showed the repository at 1.4.0; it now shows 1.6.0.

## [repo 1.5.3] — 2026-12-09

### Security
- Dependabot flagged 2 advisories (1 high, 1 low) in `@grpc/grpc-js` 1.9.16, pulled in by the Firebase SDK in
  the Firestore rules **tests** (`cloud/firebase/rules-tests/`), right after their lockfile was published in
  repo 1.5.1. Both affect gRPC *servers* (certificate auth context, error messages); the tests are a gRPC
  client talking to a local emulator, so there was no real exposure. Fixed anyway with an `overrides` entry
  pinning 1.14.7, the same version the web app already uses (`npm audit`: 0).

### Changed
- Threat model 1.1: the AWS hardening package was applied — failures of the IoT rules now raise an alarm,
  the backups bucket refuses non-TLS access, the rate-limit table is protected against deletion and the
  duplicate permission statements are gone (D-05, D-07 and the open items P-06 and P-10 updated).

## [repo 1.5.2] — 2026-12-09

### Changed
- Changelog note: repo 1.5.1 was published together with cmd 5.41.0. The rest of this release (an AWS
  hardening script) lives in the private repository; its results are recorded in repo 1.5.3.

## [cmd 5.41.0] — 2026-12-09

### Changed
- The command function (`AgroSmart_V5_SendCommand`, ~4,100 lines in one file) starts its split into
  modules inside the same Lambda (same name, handler, route, IAM role and settings). First wave: 19 pure
  functions moved, without changing a line, to `sendcommand/ambiente.py`, `regras.py` and `requisicao.py`;
  the main file re-exports them, so callers and tests are unchanged. Proof: the syntax tree of every moved
  function is identical to 5.40.0 and the rest of the file is too, in the same order.
- New guard tests (`test_sendcommand_modulos.py`, 7 tests): a module of the package may only import the
  standard library, every moved name must be the same object in the main file, and no name the tests
  patch may be moved (that comes in the next wave).
- Deployment is now a ZIP with `lambda_function.py` and the `sendcommand/` folder, built reproducibly;
  the stray `__pycache__` from earlier uploads is gone.

## [repo 1.5.1] — 2026-12-09

*Published together with cmd 5.41.0 (tag `cmd-v5.41.0`); there is no separate `repo-v1.5.1` tag.*

### Fixed
- First CodeQL finding (medium, "replacement of a substring with itself") in
  `docs/contratos/verificar_contratos.mjs`: a `.replace()` that turned `\.` into `\.` was removed. The check
  is unchanged and still fails when the OTA version pattern in the contract drifts from the code (tested).

### Security
- `SECURITY.md`: response times (acknowledge in 3 business days, assessment in 7 days, fix for high or
  critical issues in 30 days), coordinated disclosure and scope.
- Firestore rules tests: `npm ci` with a committed lockfile and exact `firebase-tools` versions
  (Scorecard *Pinned-Dependencies* pointed at `run_testes.sh`).

## [repo 1.5.0] — 2026-12-09

### Added
- `docs/seguranca/modelo-de-ameacas.md`: threat model following the OWASP four questions — assets, actors,
  data-flow diagram with trust boundaries, 37 STRIDE threats each with its mitigation and evidence (code,
  tests or a read-only inventory of the AWS account), accepted risks and open items.
- `docs/seguranca/privacidade-lgpd.md`: record of personal-data processing in the spirit of LGPD art. 37 —
  what personal data exists, purpose, legal basis, location, retention (checked in the account: 30-day
  logs), who has access, international transfer, security measures and how data-subject rights are met.
- `docs/seguranca/README.md` index; links from the README, `docs/security.md` and the roles document.
- **CodeQL** workflow (SAST) for the Python cloud functions, the TypeScript web app and the workflows,
  with the `security-extended` queries, on every push and weekly.
- `docs/security.md`: the first OpenSSF Scorecard result (4.7) read check by check, including the ones
  that stay low by design in a generated repository.

### Changed
- Installs pinned end to end: documentation validators with `npm ci` and a committed lockfile; test tools
  (`cloud/aws/tests/requirements-dev.txt`, now compiled from `requirements-dev.in`) and PlatformIO
  (`.github/ci-requirements/platformio.txt`) installed with `--require-hashes`.
- Threat model: the station's MQTT policy (verified in the account) is bound to the certificate's Thing
  name and only to its own topics; TLS 1.2/1.3-only endpoint; daily Device Defender audit; IoT rules
  record failures; new open items for the missing rule-failure alarm and the certificate rotation runbook.

### Found while building the threat model (tracked as open items)
- The API authorizer caches its decision for 300 s per token, while older private notes said 0. Guest
  sessions are still checked again by the functions on every request; the choice will be recorded in an ADR.
- The IP used for claim-attempt limits is an unkeyed SHA-256; it will move to an HMAC with a secret.

## [repo 1.4.0] — 2026-12-09

### Added
- `CONTRIBUTING.md`: how the project is developed (generated public repository, pull-request flow,
  definition of done, standards, production changes with a dry run and an undo script, safety rules that
  also apply to AI assistants).
- `docs/versionamento.md`: versioning policy — one SemVer line per component, where each version lives in
  the code, compatibility rules and how a release is made.
- `docs/solucao-de-problemas.md`: troubleshooting by symptom (station, commands and valve, schedules,
  web/API, guest, OTA, tests and CI) and the station's reason codes.
- `docs/hardware/`: bill of materials, pinout and I²C addresses (from `board_pins.h`), wiring of the relay
  and the 220 V valve, power budget, optional backup battery, bench tests and design decisions.
- `cloud/aws/layers/agrosmart-py311-libs/`: the exact 36 Python packages of the deployed Lambda layer,
  read from AWS, so Dependabot can alert on them (`pip-audit` on 2026-12-09: no known vulnerabilities).
- **Scorecard** workflow (OpenSSF) with results in the Security tab and a README badge, and an **SBOM**
  workflow that exports the dependency graph (SPDX 2.3) at every repository release.

### Changed
- Every GitHub Action in every workflow is pinned to a full commit SHA (same major versions as before).

### Fixed
- `docs/security.md` said the Python dependencies were "pinned by hash"; they are pinned by version, and
  the file proving it is now published.

## [repo 1.3.1] — 2026-12-09

### Security
- Test-only dependencies updated to the latest releases (`pytest` 9.2.0, `cryptography` 51.0.1): the
  first pins were old and Dependabot flagged them. They only run in CI; nothing here is deployed.

## [repo 1.3.0] — 2026-12-09

### Added
- 93 characterization tests (pytest) for the command function and the scheduler in
  `cloud/aws/tests/caracterizacao/`, run by the **Cloud functions** workflow. They are the safety net
  for splitting the command function into modules. Eleven of them had drifted from the code (a fake
  Firestore without batched reads, and expectations from older versions) and were brought up to date
  without changing what they check.
- The business rules now link to these tests as their proof.

## [repo 1.2.1] — 2026-12-09

### Security
- Dependabot reported 8 advisories (1 critical, 7 high) in `websocket-driver` 0.7.5, a transitive
  dependency of the Firebase SDK (`@firebase/database` → `faye-websocket`). The web app does not use the
  Realtime Database and the package only runs on Node.js, so it is not in the browser bundle; it is
  pinned to 0.8.3 anyway through `overrides` (`npm audit`: 0 vulnerabilities).

## [repo 1.2.0] — 2026-12-09

### Added
- API contracts in `docs/contratos/`: OpenAPI 3.1 for the REST API and AsyncAPI 3.0 for the station's
  MQTT messages.
- A checker that reads constants from the Lambdas and the firmware and fails if the contracts disagree
  (25 checks), plus an internal-link checker for all documentation.
- New CI workflow **Docs** running both, with its badge in the README.

## [repo 1.1.0] — 2026-12-09

### Added
- System specification in `docs/especificacao/` (Portuguese): numbered business rules (`RN-xxx`), roles
  and permissions matrix, data model with the command life cycle, and glossary. Each rule points to the
  code that enforces it and to the test that proves it, or is flagged as a gap without a published test.

## [repo 1.0.2] — 2026-12-09

### Fixed
- Firestore rules CI: the owner e-mail placeholder is now `owner@example.com`. The rules compare
  `request.auth.token.email.lower()` with it, so the previous upper-case placeholder could never match
  and every positive owner test failed (42/51). The rules test now fails early with the cause if the
  e-mail in the rules is not lower-case.
- Publishing script: commit and tag messages are passed through a file (PowerShell 5.1 does not escape
  embedded quotes when calling native programs).

## [repo 1.0.1] — 2026-12-09

### Fixed
- Firestore rules CI: Node.js 22 no longer runs a directory passed to `node --test`; the runner now
  passes the test files explicitly (`tests/*.test.mjs`).

## [repo 1.0.0] — 2026-12-08

Reproducible portfolio release: anyone can clone, build and run every test suite without a cloud
account, a board or a secret. No firmware, web, cloud function or rules version changed.

### Added
- `firmware/station/include/secrets.example.h` with placeholders only, so the firmware builds from
  this repository (`cp include/secrets.example.h include/secrets.h && pio run`).
- Firmware host tests (`firmware/station/test_host/`), Lambda unit tests (`cloud/aws/tests/`) and the
  Firestore rules suite (`cloud/firebase/rules-tests/`).
- CI split into five workflows with their own badges: web app, firmware (host tests and PlatformIO
  build with image-size and version checks), cloud functions, Firestore rules on the emulator, and
  secret scanning.
- `docs/testing.md`: testing strategy, mutation checks, bench measurements and release gates.
- README: a 3-minute guide for reviewers and "Run it on your machine".

### Removed
- `firmware/station/test/`, an empty `pio test` skeleton.

## [web 5.67.1] — 2026-12-08

### Changed
- Readings history: the list, cards and table show barometric pressure in place of light when the
  reading has a barometer (same rule as the dashboard). Older readings keep showing light; light stays
  in the CSV and the charts.

### Fixed
- The pressure axis rounded its labels to whole numbers and repeated them ("1012, 1012, 1011, 1011");
  it now keeps the decimal place when the step is 0.5 hPa.

### Tests
- 4 new tests (455 in the web app).

## [web 5.67.0] — 2026-12-08

### Added
- **Barometric pressure on the dashboard** (firmware 5.31.0): with a barometer, the pressure card replaces
  the light card and shows the standard **3-hour tendency** ("Falling · −2.1 hPa in 3 h"). The tendency
  compares the current reading with the median of the readings from about 3 hours earlier; it costs one
  small query every 10 minutes, shared by the dashboard and the notifications.
- **"Rain likely" alert:** raised when the station's pressure fell at least 1.6 hPa in 3 hours and the
  hourly forecast gives at least 50 % in the next 6 hours (or a 3.6 hPa drop with 30 %). A fast drop the
  forecast does not confirm shows as information only. Smaller drops are ignored: the daily atmospheric
  tide moves pressure 1–2 hPa on its own. The forecast hours come from the same Open-Meteo request.
- Air sensor health warnings: barometer without readings, humidity frozen, and the two thermometers
  disagreeing.
- Pressure series in the charts (own right-hand axis) and a `Pressao_hPa` column at the end of the CSV,
  so older columns keep their positions.

### Tests
- 17 new tests (451 in the web app); 10/10 mutations of the alert rules killed.

## [fw 5.31.0] — 2026-12-08

### Added
- Barometric pressure from a BMP280 (AHT20 + BMP280 breakout): bounded-time I2C driver with no new
  library, Bosch integer compensation verified on the PC against the datasheet example, reading sent
  only when valid (300-1100 hPa). The OLED shows pressure instead of light (light is still sent).
- Per-channel air sensor fault flags: humidity stuck while temperature varies (24 h when saturated,
  to avoid fog false alarms) and AHT20 vs BMP280 temperature drift.
- Backup battery support, off by default: voltage divider on GPIO36 (ADC1), eFuse-calibrated reading,
  smoothing, percentage and low-battery flag with hysteresis.
- Minimum free stack per task in telemetry, to resize task stacks from real data.

### Fixed
- The 6-hour offline last-resort reboot now records its reason.
- The network supervisor no longer reports "internet down" in the first seconds after Wi-Fi connects.

### Tests
- 13 new host tests (199 checks) including a register-level fake BMP280; 17/17 mutants killed.

## [web 5.66.1] — 2026-12-08

### Reverted
- The guest history projection (web 5.66.0, ack 5.35.0, scheduler 5.31.0) was rolled back by a
  product decision: guest sessions keep read-only access to the full audit log; deletion remains
  owner-only. The Firestore rules 5.33.0 were never deployed (the deployment script stopped at its
  emulator gate), so production rules stayed at 5.32.0.

## [Guest history — web 5.66.0, rules 5.33.0, ack 5.35.0, scheduler 5.31.0] — 2026-12-08

### Security
- Guest sessions no longer read the full audit history (security alerts, firmware update
  details, configuration changes, internal identifiers and error texts). They read a separate,
  sanitized projection (`history_guest`) built by an allowlist: only valve actions (app, guest,
  schedule and the station button) with their confirmed outcome, plus skipped schedules.
- The projection is written by the backend in the same transaction as the full history entry;
  messages are generated from codes, never copied. A projection failure never blocks the
  command acknowledgement or the schedule.
- Firestore rules: full history is owner-only; the projection is readable by the owner and by an
  active guest session of that station, and nobody can write it from a client.

### Changed
- Web app: guest log pages and notifications read the projection; owner deletions remove the
  guest copy in the same batch.

### Tests
- 21 backend tests (allowlist, exclusions, sanitization, same-transaction writes, failure
  isolation), 14 new rules tests in the emulator and 10 web tests.

## [SendCommand 5.40.0] — 2026-12-08

### Security
- Command API: per-user request limit on `POST /command` (owner 30/min, guest 12/min per guest
  session), stored as fixed 60 s windows in DynamoDB with conditional updates (atomic under
  concurrency, TTL cleanup). Turning the valve OFF is only refused in an obvious flood (3x the limit).
- Command API: at most 6 configuration changes per station per minute.
- Rejections return HTTP 429 with `reason`, `retry_after_sec` and `Retry-After`, before any
  database write or MQTT publish. If DynamoDB fails, a per-container in-memory limiter takes over.
- Guest account: resolved only by its configured UID; the legacy lookup by e-mail address was removed.

### Tests
- 17 new backend tests (limits, windows, OFF allowance, guest sessions, in-memory fallback,
  rejection before any database access, guest account resolution); 8 mutants killed.

## [fw 5.30.6] — 2026-12-08

### Changed
- Firmware: OTA updates now start from a clean boot by default. After the signed OTA command is
  accepted, the job is stored in NVS, the station restarts and downloads right after Wi-Fi comes
  up, before MQTT. The ESP32 heap cannot be defragmented in place; on the bench each HTTPS session
  with S3 peaked at about 65 KB and the largest free block shrank from 43 KB to 37 KB after a
  dropped connection (minimum free heap 13.9 KB). One more clean restart is allowed if memory gets
  fragmented in the middle of a download. A station still validating a freshly installed image
  never restarts for this (it would trigger a rollback), and without the SD card it only restarts
  when memory is actually insufficient.
- Firmware: the OTA deadline now follows the real expiry of the pre-signed URL (`X-Amz-Date` +
  `X-Amz-Expires`); an expired job is rejected immediately instead of retrying into HTTP 403.
- Firmware: configuration changes (display, buttons, interval) trigger at most one extra sensor
  reading every 15 s; changes in between are merged into one deferred reading. The command
  acknowledgement is still immediate.

### Fixed
- Firmware: a stalled OTA download that is resumed by the next attempt is logged as a warning, not
  an error; the TLS handshake is now identified as the point where the memory minimum happened.

### Tests
- Firmware host tests for URL expiry parsing, the clean-boot decisions and the reading
  coalescing rule (58 checks; 10 mutants killed).

## [fw 5.30.5] — 2026-12-08

### Fixed
- Firmware: right after the router comes back, the endpoint's DNS is checked before opening the
  MQTT session; while DNS is not ready the station waits with a warning instead of logging a
  failed connection (and does not consume a session number).
- Firmware: waiting for Wi-Fi during an OTA no longer consumes a download attempt; the OTA
  deadline remains the real limit.
- Cloud (presence Lambda): OTA history messages are now properly accented in Portuguese.

### Changed
- Firmware: long network outages are logged in summary form (the first three radio restarts one
  by one, then one summary line every 5 minutes; the "no MQTT session" warning every 30 s for two
  minutes, then every 5 minutes). Recovery behaviour is unchanged.

### Added
- Cloud: an alarm when the IoT rule fails to store telemetry in DynamoDB, an end-to-end alarm
  test, and an idempotent tool that re-inserts only the readings missing from the table
  (conditional writes; never overwrites).

### Tests
- Firmware host tests for the log summarising rule (19 checks, 5 mutants killed).

## [fw 5.30.4 + web 5.65.0] — 2026-12-08

### Added
- Firmware: display button protection. The screen toggles at most every 400 ms; more than 10
  toggles in 60 s pause the button for 30 s (the screen stays as it is, and the pause always
  ends by itself). A burst of presses becomes a single cloud record (closed 3 s after the last
  accepted press, or 30 s after the first) with the final state, toggles, duration and ignored
  presses, dated by the last press. A bench test on the previous version turned ~110 presses in
  100 s into ~110 flash writes and ~110 database writes.
- Firmware: telemetry fields `sys.disp_tap_ign` and `sys.disp_pause` (only when non-zero).
- Cloud (acknowledgement Lambda): validates and stores the burst summary (strict integer
  types and ranges; an invalid summary is dropped without rejecting the event).
- Web: the station health card shows pauses and ignored presses; the event audit shows the
  burst summary.

### Fixed
- Firmware: a display button record is no longer dropped when the acknowledgement outbox has
  little room left; it waits for a free slot and later presses are merged into it.

### Changed
- Firmware: the burst summary uses the reserved bytes of the durable record, so the flash format
  (version, size and checksum) is unchanged and a rollback still reads every record.

### Tests
- Firmware host tests for the new rule (89 checks, 11 mutants killed); web: 431 unit tests.

## [fw 5.30.3 + web 5.64.0] — 2026-12-07

### Fixed
- Firmware: a display button event that had to wait for the acknowledgement outbox was dropped
  as "too old" in the same millisecond it was queued (unsigned age of an event stamped after the
  loop's clock). The age is now signed and the queue reads its own clock.
- Web: the station health card no longer reports "0 of 8 free slots" for a healthy outbox. With
  firmware 5.30.3+ it shows the real free slots (and warns when none are left); with older
  firmware it shows stored records instead of claiming free slots.

### Added
- Firmware: telemetry field `sys.ack_outbox_free` (reusable acknowledgement slots).

## [fw 5.30.2 + web 5.63.0] — 2026-12-07

### Fixed
- Firmware: telemetry is now really tagged schema 3 (5.30.1 sent 2 because a `-D` build flag
  overrides the header default); a new check (`test_host/config/verificar_flags.py`) compares
  every `-D` flag with its header default on each release.
- Firmware: while an OTA waits for Wi-Fi, the radio is no longer switched off and on before
  every attempt (heap minimum dropped from 22.6 to 16.4 KB over two OTAs). It now waits for the
  core's auto-reconnect, re-associates once per wait and restarts the radio at most once per
  OTA; each attempt logs free heap and largest block.
- Firmware: a microSD write verification that is corrected right away is logged as a warning.

### Added
- Web: OTA progress and outcome are recorded in the exportable diagnostics log (one line per
  real change of `ota_status` or installed firmware, warnings for failures).

## [web 5.62.0] — 2026-12-07

### Added
- "Memory card" section in the station health card (firmware 5.30.0+): usage bar, free MB,
  history days kept (max 180) and old days deleted, send queue and unconfirmed readings,
  write verifications auto-corrected, write errors, queue-full and lost segments, with
  green/amber/red tones that mirror the firmware cleanup thresholds.
- "Self-diagnostics" line: automatic I2C bus recoveries, consecutive abnormal resets and
  trimmed diagnostic fields.

### Fixed
- Safe mode now shows its cause (unstable power, crash loop or both) instead of a generic
  alert; a frozen air sensor shows an explained alert; `station_unstable` is translated and
  treated as a protection alert.
- Telemetry schema 3 (firmware 5.30.1): missing error counters are read as 0.

## [fw 5.30.1] — 2026-12-07

### Changed
- Telemetry schema 3: twenty error counters that are almost always zero are sent only when
  greater than zero (absent = 0). The typical line drops from ~1,450 to ~1,130 bytes, leaving
  room under the 1,500-byte microSD line limit for diagnostics on bad days, and the offline
  queue lasts longer (~20 days in 64 MB). State fields are always present.

### Fixed
- A display-button event is no longer dropped when the durable ACK outbox is only busy (lock
  timeout was read as "zero free slots"); it waits in a small RAM queue and is recorded in order.
- OTA download retries now wait (up to 20 s) for DNS to answer after Wi-Fi comes back, instead
  of spending an attempt while the router is still booting.
- Logs: the oldest history day is reported during partial cleanup passes; no "no MQTT session
  for 0s" warning at boot.

## [fw 5.30.0] — 2026-12-07

### Fixed
- **Offline queue now lasts weeks, not ~4 days.** The microSD queue cap was a fixed 16 MB
  (~3.9 MB of telemetry per day). It now grows while 8 MB stay free on the card, up to 64 MB
  (~16 days), using the card usage and the queue size measured at the same instant; if the card
  cannot be measured, the old 16 MB cap applies. Hitting the cap asks for an urgent history
  cleanup: the queue matters more than the local CSV, which is already in the cloud.
- A spurious `nvs_get_blob len fail` line on every clean boot (`isKey()` is now checked first).

### Added
- **History retention on the microSD card.** Every 6 hours, daily CSV files older than 180 days
  are deleted; below 20% free space, the oldest days go first until 20% is free again. The current
  day, the queue, undated files and unknown files are never touched, nothing is deleted without
  a valid clock, and cleanup waits while the valve is open or an OTA is running. At most 40 files
  per pass, empty month/year folders are removed, and urgent passes are rate-limited.
- Card usage in telemetry: `sys.sd_free_mb`, `sys.sd_used_pct`, `sys.hist_days`, `sys.hist_del`
  (trimmed first if a line would exceed 1,500 bytes).
- **Frozen air sensor detection.** Identical temperature and humidity for 6 hours sets
  `sys.aht_frozen=1` (100% humidity alone does not count).
- Host tests: 46 microSD tests (341 checks) and 26 health tests (108 checks); 13 deliberate
  mutations were all caught.

## [PresenceToFirestore 5.29.0] — 2026-12-07

### Fixed
- The presence Lambda now retries the whole Firestore transaction (up to 3 times, 120/240/480 ms
  with jitter) when it loses a write contention (`409 Aborted`) to an ACK or the scheduler on the
  same device document. Before, AWS retried the invocation a minute later and the error alarm
  fired (4 times in 7 days). Same strategy as the ACK Lambda, which has had zero errors since.

## [fw 5.29.1] — 2026-12-07

### Fixed
- **Air sensor read could freeze the station.** The AHT library waits for the sensor with an
  unbounded `while (status & BUSY)` loop; a failed I2C read returns 0xFF (busy), so the sensor
  task stayed stuck holding the I2C mutex until the watchdog rebooted the board. The same
  commands and formula now run with a 250 ms deadline (bit-exact with the library over 20,000
  samples).
- The TLS log no longer reports a fake "PADLOCK" error: the stored value was the socket number
  of the last successful connection (positive); only negative values are real errors.

### Added
- **I2C bus recovery without rebooting.** Devices found at boot are probed (address only) at most
  every 2 s; if none answers 5 times in a row (or for 30 s), the firmware clocks SCL up to 9
  times, issues a STOP, restarts `Wire`, re-initializes the sensor and the display, and backs off
  (1, 2, 4, 8, up to 10 minutes) if the bus stays dead. `sys.i2c_err`, `sys.i2c_rec`.
- 100 ms settle time, with the bus reserved, after turning the OLED panel on (SSD1306 charge pump).
- **Crash-loop safe mode:** 3 consecutive panic/watchdog resets with less than 3 minutes of uptime
  block valve ON for 30 minutes (remote and button); network, telemetry and OTA keep working.
  `sys.safe`, `sys.crash_streak`, "MODO SEGURO" on the display.
- Every new all-time minimum of free heap (1 KB steps) is logged with the code location and
  station state; `sys.heap_min_up` records when it happened.
- Telemetry never exceeds the SD queue line limit (1,500 bytes): sensor values with 2 decimals
  and, if still too long, diagnostic counters are dropped (`sys.tel_trim`) instead of the reading.

## [web 5.61.0 + SendCommand 5.39.0 + Scheduler 5.30.0] — 2026-12-07

### Fixed
- **OTA requests are only sent to a ready station.** A lost request was traced to a command
  published 0.6 s before the station rebooted (MQTT clean session). The API now rejects OTA with
  HTTP 409 (`ota_station_offline` / `ota_station_starting`, with `Retry-After`) unless the station
  is online, at least 30 s after its last `birth` and with at least 30 s of uptime. The web app
  applies the same rule to the button and shows when it will be enabled.
- **OTA requests without a station response no longer stay pending forever.** The scheduler
  marks `pending` requests older than 120 s as `ota_not_delivered` and stalled ones older than
  15 min as `ota_no_ack_timeout`, in a re-reading transaction that never overwrites a final
  status; a late acknowledgement still wins.
- The OTA button stays locked for 20 s after an accepted request, and an old failed request no
  longer shows as an error when the target version is already installed (for example over USB).

## [fw 5.29.0] — 2026-12-07

### Fixed
- **OTA no longer fails when the internet drops mid-download.** The flash partition and the
  SHA-256 context stay open across attempts; each retry waits for Wi-Fi and requests only the
  missing bytes (`Range: bytes=N-`), validating `Content-Range`. If the server ignores the range,
  the download restarts from zero. Up to 10 attempts within 8 minutes (the pre-signed URL lasts
  10). SHA-256 and ECDSA are still verified at the end.
- A failed SD write is retried a third time after 60 ms before remounting the card (remounting
  with MQTT active dropped the minimum free heap to 15 KB).

### Added
- Controlled reboot, only with the valve closed and no OTA running, at most 3 per 24 h, with the
  reason stored in NVS (`sys.rb_why`, `sys.rb_24h`): fragmented heap (largest free block below
  16 KB for 5 minutes) and MQTT down for 30 minutes while Wi-Fi and DNS work.

## [fw 5.28.2] — 2026-12-07

### Fixed
- **One reading lost at the exact moment the internet dropped** (found in a 32-hour offline test:
  3,921 of 3,922 readings delivered, 0 duplicates, 0 corrupted). Telemetry uses MQTT QoS 0, so a
  successful `publish()` only means the bytes left the board. The queue now advances a RAM-only send
  cursor; the persisted cursor (which allows segments to be deleted) only moves after the same MQTT
  session has stayed alive for 2 × keepalive + 15 s (135 s). If the session drops before that, the
  lines are sent again; the cloud stores by `device_id` + `timestamp`, so resending never duplicates.

### Added
- `sys.tel_unconf` (sent, awaiting confirmation) and `sys.tel_resent` (lines returned for resend).
  `sys.pending_bytes` now counts only data never sent.

## [web 5.60.0] — 2026-12-06

### Fixed
- **The OTA panel could spin forever on "Requested".** If the update request was sent while the
  station was rebooting, the MQTT message was lost and the device never acknowledged it. The
  backend already released its lock after 5 minutes (`expires_epoch`), but the web app only read
  `in_progress`, so the panel, the update button and even the valve control stayed blocked. Every
  OTA phase now has a deadline (request: `expires_epoch`; download and reboot: 15 minutes since
  the last signal); after it, the panel shows "No response", explains what to do and unlocks.

### Tests
- 386 web tests (10 new).

## [fw 5.28.1] — 2026-12-06

### Fixed
- **OTA refused for lack of RAM that was actually available.** Free heap was checked before the
  MQTT TLS session (~42 KB) was released, so an idle station (~54 KB free) refused updates that
  would have had ~93 KB for the download. Memory is now checked after the release (free ≥ 70 KB and
  largest block ≥ 20 KB). If it is still short, the job is stored in NVS and the station reboots to
  download right after Wi-Fi comes up, before MQTT, with a clean heap (once per command).
- **The SD card failed to mount at boot** and only recovered 30 s later. Boot now retries with
  increasing delays, and auto-recovery runs every 5 s during the first two minutes.
- The one-time move of old CSV files into `/historico` now runs on the first successful mount.
- Samples are no longer discarded when neither the card nor MQTT is available: they wait in the RAM
  queue, and the pre-reboot drain remounts the card or publishes directly.
- **A queue line could be silently lost** when a previous append vanished from the card. Every
  append is now verified against the real file size, the last lines are kept in RAM, and missing
  lines are rewritten.

### Added
- `sys.heap_min`, `sys.heap_blk`, `sys.sd_repair`, `sys.sd_lost`, `sys.sd_vfail`, `sys.sd_boot_try`.

### Tests
- Firmware host tests: 25 tests, 132 checks (7 new).

## [fw 5.28.0] — 2026-12-06

### Fixed
- **The SD card root directory would have filled up.** The card is FAT16, whose root directory
  holds at most 512 entries; one CSV per day would have exhausted it in about two months, and a
  CSV that failed to open used to disable the offline queue. Daily history now lives in
  `/historico/YYYY/MM/`, existing root CSVs are moved there once at boot (never deleted, never
  overwritten), and a CSV failure only increments a counter.
- The offline queue now tells a transient read error from end-of-file, so a failed read can no
  longer skip a segment; segment deletion is verified and retried; a line torn by a power loss is
  sealed at boot so it cannot corrupt the next sample; every new CSV gets its header.

### Unchanged
- Queue format and location, NVS keys and the telemetry contract (only new `sys` counters), so
  rolling back to 5.27.0 keeps working.

### Tests
- Firmware: host tests compile the real queue module against an in-memory FAT with injected
  faults (18 tests, 84 checks).

## [web 5.59.0] — 2026-12-05

### Removed
- Firebase App Check and the reCAPTCHA Enterprise loader were removed from the web app (they
  had been disabled since 5.55.0 so that nothing third-party can block a visitor). API calls
  keep the Firebase ID token in `Authorization`; the guest pass route keeps its server-side
  rate limit.

### Security
- Tighter Content Security Policy: reCAPTCHA origins removed from `script-src`, `connect-src`
  and `frame-src`.

### Tests
- Web: 376 unit tests (tests of the removed code were replaced by checks of what still applies).

## [web 5.58.0] — 2026-12-05

### Fixed
- **Charts use a real time axis.** The x axis used to be categorical, so 10 minutes and 7 hours
  without data took the same width. Each point is now placed at its timestamp, and a period with
  no readings breaks the line; the coverage bar reports how many gaps there are and the longest.
- Axis labels, tooltip and zoom labels use the station's time zone, not the viewer's.

### Changed
- Mobile charts: the sensor chips are the legend and scroll in one row; summaries become a
  swipeable carousel; the chart is 300 px tall on phones.
- Readings: new compact "List" view (default on phones), one row per reading, grouped by day.

### Tests
- Web: 394 unit tests.

## [web 5.57.0] — 2026-12-05

### Added
- The About page links to the undergraduate thesis where the project started (IFSul, 2024),
  adds a 30-second summary, and documents the fallback valve confirmation as an engineering
  decision.
- Notification links now take you to the exact card (or schedule/event), scroll to it,
  highlight it briefly and move focus there, even when you are already on that page.

### Changed
- The project timeline shows dates (2024 to Dec 2026) and three new milestones.
- The test count shown on the About page is checked by a test, so it cannot silently go stale.

### Fixed
- "Pause all" / "Resume all" schedules is a single atomic write: either every schedule changes
  or none does.
- Removed leftover mentions of a simulator that no longer exists.

### Tests
- Web: 382 unit tests.

## [web 5.56.2] — 2026-12-05

Fix for the field report described in 5.56.1: valve confirmation no longer depends only on
the real-time database channel.

### Fixed
- **Second, independent confirmation path.** If the real-time confirmation does not arrive,
  after 3 s the app polls the station's latest reading through the AWS API (the same path that
  sends the commands) until the 20 s deadline. The station publishes a reading the moment the
  valve changes, so this is a real hardware confirmation. A reading only counts if it shows the
  requested state and is newer than the baseline taken when the wait started (or the valve was
  already in that state); a rejected command never turns into success.
- **Honest UI:** when the confirmation came this way, the message says so and warns that the
  browser's real-time updates are slow or blocked; the displayed valve state is held until the
  database catches up.

### Tests
- Web: 367 unit tests (new ones simulate a real-time channel that only serves cache).

## [web 5.56.1] — 2026-12-04

Diagnostics for a field report: a guest on another browser/network could send commands (the
valve responded instantly and every acknowledgement was stored in under a second), but their
page never received the real-time updates.

### Added
- The diagnostics log is now available to guests too.
- Firebase SDK warnings and errors are captured in the log (with burst de-duplication).
- A real-time channel probe (no extra database reads) logs the first sync, keep-alives and a
  warning after 20 s without any sync.
- The log header records network type and whether browser storage is available (private
  windows and strict privacy modes block it).

### Tests
- Web: 356 unit tests.

## [web 5.56.0] — 2026-12-01

Lighter mobile layout.

### Changed
- **Mobile bottom bar:** Monitor · Charts · Readings · Schedules · More. The audit log moved into
  "More" (it is an investigation screen).
- **"More" sheet:** a short list of screens plus one row of tools, instead of large tiles.
- **"Right now" card:** on phones, the headline plus the four key values in a single row, with
  "Show details" to expand; shorter on desktop.
- **Monitor header on phones:** shorter status text and an icon-only refresh button (accessible
  name kept). Weather banner is shorter on desktop.

### Fixed
- The drag handle of mobile sheets was invisible.

### Tests
- Web: 349 unit tests (an existing readability test caught a 10 px label during development).

## [web 5.55.0] — 2026-12-01

Demo robustness.

### Fixed
- **Valve confirmation on mobile.** A log review showed the whole chain worked (command published,
  station executed it, acknowledgement stored in under a second), but a phone's real-time
  connection had silently stalled and only delivered cached data, which never counts as a
  confirmation. The page now also reads the command document directly from the server every few
  seconds after the first 5 s, using exactly the same validation rules, until the 20 s deadline.
  A permission error still fails immediately.

### Removed
- **Firebase App Check** (owner's decision: nothing may block a reviewer during a live demo; the
  reCAPTCHA script is a third-party dependency that can fail or be blocked). The site no longer
  loads reCAPTCHA; the back-end verification is switched off by configuration and no Firebase
  service enforces it. The code stays ready to be re-enabled.

### Tests
- Web: 342 unit tests, including a simulated stalled real-time connection.

## [web 5.54.0] — 2026-12-01

Guest experience, part two: first and last impressions. Front-end only.

### Added
- **Mobile login intro** (the large presentation column is desktop-only).
- **"Guest" tab** explaining in plain words what the pass allows.
- **Friendlier pass-code field:** accepts lowercase, spaces, missing dashes or just the last
  8 characters, finds the code inside a pasted message, and gives live hints (characters missing,
  characters the code never uses, valid format). Validation still happens on the server.
- **Farewell screen:** when a guest session ends (time is up, a new pass was issued, the owner
  revoked it, or the guest left), the login page now says thank you, explains why, and links to
  the project page and contacts, instead of showing a red error.
- **Tour shortcut** that opens the Monitor page and scrolls straight to the valve control card.

### Changed
- A session-end notice is no longer overwritten by a later one (leaving voluntarily could be
  reported as "expired" if a permission error arrived during sign-out).

### Tests
- Web: 331 unit tests.

## [web 5.53.0] — 2026-12-01

Guest (recruiter) experience, part one. Front-end only: the guest pass, Firestore rules and
back-end are unchanged, and the server is still the one that ends the session.

### Added
- **Guest session bar:** "Guest access until HH:MM · time left: 1 h 12 min", shown in the
  visitor's own clock (they may be in another time zone) and rounded down. In the last 10 minutes
  it switches to a warning color.
- **3-step guided tour** ("A real station", "You can irrigate", "Everything is audited"): opens
  once per pass, can be reopened from the bar ("How it works"), can be skipped at any time and
  each step links to the page it describes. The limits it mentions are asserted against the same
  constants the pages use.

### Fixed
- Top banners (offline, new version, guest) are stacked in a single sticky block instead of
  overlapping.
- "Right now" card: percentages are written like the rest of the Monitor page ("73%").

### Tests
- Web: 318 unit tests.

## [web 5.52.0] — 2026-12-01

### Added
- **"New version available" banner.** Each build publishes a small static `version.json`
  (version + build time, the same instant embedded in the bundle). An open tab checks it
  shortly after loading, every 15 minutes while visible, when the tab regains focus and when
  the connection comes back (at most once a minute), and offers "Update now / Later". It never
  reloads on its own. This came from a real finding: a tab left open across a deploy kept
  running the previous release for hours.

### Fixed
- "Right now" card: with no active schedule, the soil summary no longer promises that "the next
  watering will run"; it now says that no active schedule will water.

### Validation
- The scheduler release from earlier the same day was validated in production with the
  end-to-end robot (UTC−3, UTC−4, UTC−5): each schedule fired 30 s after its local time, the
  station's offset was stored with each event, and the control schedules never fired.

### Tests
- Web: 306 unit tests.

## [web 5.51.0] / [sched 5.29.0] — 2026-12-01

Follow-ups from the end-to-end time zone test run against the real station.

### Added
- **"Right now" card on the Monitor page**: one line answering "is everything OK?"
  (ok / attention / problem) plus valve state (with end time), soil moisture vs. target
  (and whether the next watering will run or be skipped), next scheduled watering, and the
  **station clock with its UTC offset**. The wording mirrors the scheduler's real rules.
- Scheduler: `schedule_dispatched` INFO log (schedule, command, time zone, local time,
  duration) whenever a scheduled command is published.
- Scheduler: the station's UTC offset **at the time of the event** is stored with each
  scheduled watering (history entry and command), including skipped ones.

### Fixed
- Event history is now shown in the time zone in which each event happened. Previously,
  after changing a station's time zone, older events were displayed shifted to the new one.

### Tests
- Web: 296 unit tests. Scheduler: 36 offline tests (fixed clock, fake Firestore/IoT/HTTP).
- End-to-end run on the real station (UTC−3, UTC−4, UTC−5): each schedule fired 30 s after
  its local time, the "wrong time zone" control schedules never fired, the valve opened within
  ~45 ms of the command, and every acknowledgment was durably committed.

## [web 5.50.0] / [sched 5.28.0] — 2026-11-30

### Fixed
- **Schedules now run in each station's local time.** The scheduler used a single clock
  (UTC−3) and ignored the station's configured offset, so a 06:00 schedule on a UTC−4
  station ran at 05:00 local time. It now groups stations by offset, queries each group with
  its local day/time (same index), only fires a schedule in its own station's group
  (re-checked inside the transaction), keeps command IDs identical for UTC−3 stations, and
  compares the rain forecast in UTC.
- Saving a city could leave the time zone behind (two cards, two save buttons).

### Added
- Single **"Station location"** card: city search, GPS, coordinates, time zone and rain
  forecast with one save button; picking a city fills the time zone (still editable;
  half-hour zones are not auto-filled) and warns when schedules will shift.

### Changed
- The schedule form shows the station's time zone instead of a fixed "UTC−3".

## [web 5.47.0 – 5.49.0] — 2026-11-26 to 2026-11-28

- **5.49.0**: worldwide city search (Open-Meteo Geocoding) and all 27 whole-hour time zones.
- **5.48.x**: mobile layout refinements, contact without e-mail, "View the code on GitHub".
- **5.47.0**: accessibility and resilience pass (native `<dialog>`, per-screen titles,
  visible focus, labels, reduced motion, offline banner, 44 px touch targets) and the mobile shell.
