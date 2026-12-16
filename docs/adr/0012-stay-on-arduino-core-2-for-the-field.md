# 0012 — Stay on Arduino core 2.0.17 for the field installation

**Status:** accepted (2026-12-10). Revisit after the station is installed.

**Context.** The firmware is built on the Arduino-ESP32 core 2.0.17 (ESP-IDF 4.4.7, Mbed TLS 2.28.7). That line no
longer receives fixes, and the Mbed TLS 2.28 branch has reached its end of life. An audit of the known CVEs found one
that is reachable here (CVE-2025-27810, a memory fault in the TLS handshake that needs an attacker on the network
path). The obvious fix is to move to the 3.3.x core. Firmware 5.32.0 did that (core 3.3.12) and was flashed on the
bench on 2026-12-10:

| With MQTT connected | 5.31.0 (core 2.0.17) | 5.32.0 (core 3.3.12) |
|---|---|---|
| Free heap | ~44 KB | ~18 KB |
| Largest free block | 34,804 B | 7,924 B |
| Lowest free heap | 24,300 B | 3,284 B |

Five minutes later the memory guard restarted the board for fragmentation. TLS costs the same on both cores; the
3.3.12 base is about 25 KB heavier because of its precompiled configuration.

**Decision.**
- The station keeps core 2.0.17 (firmware 5.32.1 onwards) for the garden installation.
- Everything 5.32.0 added that does not depend on the core stays: the boot self-test of the OTA signature verifier,
  compatible watchdog and SHA-256 calls, and a **20 KB free-heap floor before the MQTT handshake**, which keeps the
  reachable CVE contained until the migration.
- The 3.3.12 build keeps compiling in CI as a second environment (never flashed), so API breaks show up early.
- The migration becomes its own phased project with its own memory budget, not a side effect of a feature release.

**Consequences.**
- The field station runs a TLS library with known, unpatched issues. The one that applies needs a man-in-the-middle
  on the station's network and is mitigated, not fixed.
- Memory headroom, which protects OTA and TLS reconnections in the field, is kept (accepted lowest free heap
  ≥ 20 KB on the bench).
- Future CVEs in Mbed TLS 2.28 will not be fixed upstream. The migration cannot be postponed indefinitely.
