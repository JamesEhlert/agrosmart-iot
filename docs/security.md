# Security overview

The station controls a physical valve, so security here means **data protection and physical safety**. The design assumes the network, the browser and any guest can be hostile (zero trust).

## Threat model (STRIDE, summarized)
The full model (data-flow diagram with trust boundaries, 43 threats with evidence, accepted risks) and the personal-data inventory (LGPD) are in Portuguese: [threat model](seguranca/modelo-de-ameacas.md) · [privacy and LGPD](seguranca/privacidade-lgpd.md).

| Threat | Example | Mitigation |
|---|---|---|
| **S**poofing | A script pretends to be the station or a user | One X.509 certificate per station (mutual TLS); Firebase JWT verified on every API call |
| **T**ampering | A forged or replayed command opens the valve | Unique `command_id` deduplicated on the station; commands expire; reserved prefixes per source; forged commands raise a security alert |
| **R**epudiation | "I never sent that command" | Audit history for every command with source, user role, timestamps and the station's own confirmation |
| **I**nformation disclosure | A guest reads another user's data | Device ownership checked on the server for every route (no IDOR); Firestore rules tested for owner, guest, intruder and anonymous |
| **D**enial of service | Command flooding | Per-user limits (owner 30/min, guest 12/min per session) and per-station limits on the server, API Gateway throttling, and a pause on the station's physical button after repeated presses |
| **E**levation of privilege | A guest acts as the owner | Guests get a temporary, revocable pass with a separate session and a reduced set of actions; revocation is checked on every call |

## Physical safety
- Maximum valve-open time enforced on the station itself.
- Safe OFF state after reboot, brownout or lost connection.
- Commands that arrive late (after an outage) are not executed.

## Firmware integrity
- OTA images signed with ECDSA P-256; the private key never leaves the author's computer.
- Signature and hash verified before download and again before switching partitions; automatic rollback.

## Secrets and supply chain
- Cloud secrets in AWS SSM Parameter Store (SecureString); nothing secret in the web bundle.
- The Python libraries shared by the cloud functions (one Lambda layer) are pinned to exact versions in
  [`cloud/aws/layers/agrosmart-py311-libs/requirements.txt`](../cloud/aws/layers/agrosmart-py311-libs/requirements.txt),
  which mirrors what is deployed. `pip-audit` on 2026-12-09: 0 known vulnerabilities. Dependabot alerts watch
  that file, the web app, the test dependencies and the documentation validators.
  *Correction (repo 1.4.0): earlier versions of this page said "pinned by hash"; the versions are pinned,
  not hashed, and the file that proves it was only published in 1.4.0.*
- Every GitHub Action is pinned to a full commit SHA (with the version in a comment), and every workflow
  token is read-only by default. A moved tag in a third-party action cannot change what runs here.
- [OpenSSF Scorecard](https://scorecard.dev/viewer/?uri=github.com/JamesEhlert/agrosmart-iot) grades these
  practices weekly; results go to the Security tab.
- Each repository release exports an **SBOM** (SPDX 2.3, from GitHub's dependency graph) as a workflow
  artifact: the full list of direct and transitive packages at that release.
- Dependency updates are proposed by Dependabot in the private repository (with a 7-day cooldown before
  a new version is suggested; security fixes do not wait) and arrive here through the normal release.
- This public repository is produced by an exporter with an allowlist, a private list of forbidden values, secret-pattern scanning and a self-test; gitleaks and GitHub push protection run as extra layers.

## OpenSSF Scorecard, read honestly
The first Scorecard run (2026-12-09, repo 1.4.0) gave **4.7/10**. What moved since, and what will stay low on purpose:

| Check | First run | Why, and what changed |
|---|---|---|
| Token-Permissions, Dangerous-Workflow, Binary-Artifacts, Vulnerabilities | 10 | Read-only tokens, no risky triggers, no binaries, no known vulnerable dependency |
| SAST | 0 | **repo 1.5.0:** CodeQL (Python, TypeScript and the workflows themselves) on every push and weekly |
| Pinned-Dependencies | 6 | **repo 1.5.0:** documentation validators installed with `npm ci` from a lockfile; Python test tools and PlatformIO installed with `--require-hashes` |
| Code-Review, Branch-Protection | 0 | Expected: this repository is *generated*. Review happens on pull requests in the private source repository, where each change passes secret scanning, an exporter preview and the tests before it is accepted |
| Dependency-Update-Tool | 0 | Dependabot runs in the private repository (pull requests can only be accepted there); alerts are on here |
| Maintained | 0 | The repository is younger than 90 days |
| CII-Best-Practices, Fuzzing, Signed-Releases | 0 / -1 | Not done yet; the OpenSSF Best Practices self-assessment is on the backlog |

## Tests that back these claims
| Test | Result |
|---|---|
| Firestore security rules (emulator) | 67/67 (R01–R67) |
| MQTT injection (forged, replayed, over-limit commands) | 12/12 handled as expected |
| OTA tampering (bad signature, modified image, old version) | 3/3 rejected |
| 12.3-hour network outage (audited by sequence number in DynamoDB) | 1,528/1,528 readings delivered, 0 lost, 0 duplicated |
| 7-minute outage with a command sent meanwhile | stale command not executed |
| Web app automated tests | 1039 unit tests passing (web 5.90.0) plus the end-to-end guest demo; current numbers in [testing.md](testing.md) |
| Rate limits (SendCommand 5.40.0) | 7th display change in the same minute refused with HTTP 429, nothing published to the station |

Found a problem? See [SECURITY.md](../SECURITY.md).
