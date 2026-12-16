# 0014 — OTA only in the field, with a probation period

**Status:** accepted (2026-12-12, firmware 5.33.0).

**Context.** Once the station is closed in its box in the garden, nobody will plug a USB cable into it. Every update
after the installation goes over the air, to the only station, which controls real water. A bad version must not
leave the garden without a working station or with the valve in an unknown state. Secure Boot is out of scope
([ADR 0004](0004-signed-ota-without-secure-boot.md)), so the safety net has to come from the update process itself.

**Decision.**
- **Only signed images:** the server and the station both check the ECDSA P-256 signature, the SHA-256 and the size.
- **No downgrade:** the server refuses the same version, an older version, or a station whose current version is
  unknown or that has just reconnected (RN-081). An older version can only come back through the automatic rollback.
- **Approval gate:** after the reboot, the new version must connect to MQTT within 90 s, stay connected for 90 s in a
  row and end with at least 25 KB of free memory. Otherwise the bootloader returns to the previous partition and the
  version is blocked.
- **24-hour probation:** after approval, three crashes (panic or watchdog; a power cut does not count) close the
  valve, roll back to the previous version and block the new one (`probation_crash`).
- **Downloads survive the network:** the download resumes after a router drop and has its own time budget, smaller
  than the signed link's validity. Each release is first proven on the bench with the router being switched off in
  the middle of the download.
- **Release in a few steps:** one script builds and signs, one packages, one publishes in AWS CloudShell, and the
  owner presses "Update" in the web app.

**Consequences.**
- A version that boots but misbehaves is caught by the gate or the probation, and the station returns on its own to a
  version that worked.
- A version that boots, passes the gate and is subtly wrong (for example, a wrong sensor reading) is not caught
  automatically. An "OTA ring" with a second bench board that receives every version first is in the backlog.
- Losing the signing key means losing remote updates. A second, offline key accepted by the firmware is in the
  backlog, and the procedure is in [RB-10](../operacao/runbooks/rb-10-chave-do-ota.md).
