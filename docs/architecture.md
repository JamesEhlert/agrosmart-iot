# Architecture

> The complete architecture document (arc42, with C4 context and container diagrams, runtime views,
> deployment, quality scenarios, risks and technical debt) is in Portuguese: [arquitetura/](arquitetura/README.md).

AgroSmart V5 connects one ESP32 field station to two clouds: **AWS** handles device traffic (MQTT, telemetry, commands, firmware) and **Firebase** handles people (login, real-time state, audit history, hosting). Each cloud does what it is best at, and the web app talks to both.

## Components
| Component | Responsibility |
|---|---|
| ESP32 station (FreeRTOS) | Reads air temperature and humidity (AHT20), barometric pressure (BMP280), soil moisture, light, UV and rain; drives the valve relay, keeps a write-ahead queue on microSD, stores pending ACKs in NVS, handles physical buttons and the OLED display |
| AWS IoT Core | MQTT over mutual TLS, one X.509 certificate and policy per station, rules that route messages to DynamoDB and Lambda |
| API Gateway + Firebase authorizer | Validates the user's Firebase JWT (RS256, JWKS) before a request from a person reaches a Lambda. Functions triggered by the station (IoT rules), by the scheduler and by the database stream do not pass through it: they are only reachable from those AWS services |
| `SendCommand` | Checks device ownership and rate limits, records the command, publishes it to the station |
| `AckToFirestore` | Applies the station's confirmation to the command and the audit history, then sends an ACK receipt back |
| `GetTelemetry` | Returns readings after checking device ownership: latest values from the raw table, long ranges from the 15-minute rollups (at most 400 points per chart), with a per-person rate limit |
| `TelemetryRollup` | Triggered by the DynamoDB stream of the raw table; keeps one item per station per UTC day with 96 slots of 15 minutes (count, mean, minimum and maximum per sensor). Raw readings are never deleted ([ADR 0017](adr/0017-fifteen-minute-rollups-for-long-charts.md)) |
| `Scheduler_Logic` | Runs weekly schedules in the cloud, skips irrigation when rain is forecast, flags commands the station never confirmed |
| `PresenceToFirestore` | Turns MQTT connect/disconnect events into online/offline status |
| DynamoDB | Raw time series of readings, the derived 15-minute rollups and the rate-limit counters |
| Firestore | Devices, commands, audit history, schedules, presence; protected by security rules tested in the emulator |
| S3 | Signed firmware images for OTA |

## 1. A manual command (click → valve → confirmation, ≈ 1.2 s)
```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant W as Web app
  participant G as API Gateway + authorizer
  participant S as SendCommand
  participant F as Firestore
  participant I as IoT Core
  participant E as ESP32 station
  participant A as AckToFirestore
  U->>W: Start irrigation (3 min)
  W->>G: POST /command {command_id, action, duration} + JWT
  G->>G: verify Firebase JWT
  G->>S: invoke
  S->>F: owns this device? rate limit ok?
  S->>F: create command (pending)
  S->>I: publish to the station's command topic
  I->>E: deliver (mutual TLS)
  E->>E: dedupe command_id, check expiry, open valve with max-time guard
  E->>I: ACK {command_id, result} (kept in NVS until receipt)
  I->>A: rule triggers
  A->>F: command = confirmed, history entry
  A->>I: ACK receipt
  I->>E: receipt → clear the stored ACK
  F-->>W: real-time update: "confirmed by the station"
```

## 2. Telemetry that survives a network outage
```mermaid
sequenceDiagram
  participant E as ESP32 station
  participant SD as microSD queue
  participant I as IoT Core
  participant D as DynamoDB
  loop every reading
    E->>SD: append (telemetry_seq, boot_id)
    alt connected
      SD->>I: publish oldest first
      I->>D: store
      Note over SD,I: no per-reading receipt: the batch leaves the queue<br/>after 75 s of stable connection, otherwise it is sent again
      SD->>SD: advance the queue
    else offline
      SD->>SD: keep queued
    end
  end
  Note over E,D: 40.7-hour outage (Dec 27): all 4,862 stored readings delivered, 0 duplicates
```

## 3. Signed firmware update (OTA)
```mermaid
sequenceDiagram
  actor O as Owner
  participant W as Web app
  participant S as SendCommand
  participant E as ESP32 station
  participant B as S3
  O->>W: Update firmware
  W->>S: OTA command (owner only)
  S->>E: signed manifest (version, size, SHA-256, ECDSA P-256 signature)
  E->>E: verify signature and version before downloading
  E->>B: download image over HTTPS
  E->>E: verify hash and signature again before switching partitions
  E->>E: boot new partition, observe for 90 s
  alt healthy
    E->>E: mark image valid, start a 24 h probation
  else failure
    E->>E: automatic rollback to the previous partition
  end
```

After the 90-second check the new version stays on probation for 24 hours: three crashes (panic or watchdog; a
power cut does not count) in that window close the valve, send the station back to the previous version on its own
and block the new one ([ADR 0014](adr/0014-ota-only-in-the-field-with-probation.md)).

## Design decisions
See [adr/](adr/README.md) for the reasoning behind the main choices (16 records, 0001 to 0017; 0011 is reserved).
