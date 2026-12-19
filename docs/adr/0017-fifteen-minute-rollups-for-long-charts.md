# 0017 — Fifteen-minute rollups for long charts, raw readings kept

**Status:** accepted (2026-12-18). Code and tests merged with `rollup 5.0.0`, `tel 5.31.0` and `web 5.86.0`.
It is the "silver" step that fits in V5; the full data platform is planned for V6
([data platform: today and the V6 plan](../arquitetura/plataforma-de-dados.md)).

**Context.** On the bench the station stores one reading every 30 seconds (2,880 a day) in the DynamoDB table
`AgroTelemetryData_V5`; in the garden it will be one every 15 minutes. The chart endpoint read the raw rows and kept
1 of every N:
- a 24-hour chart read about 2,900 items to draw 180 points;
- 7 days (about 20,000 items) already hit the 6,000-item guard and came back cut ("partial window");
- a month or a year was impossible, and every extra day made the request slower and more expensive;
- keeping 1 of N also hides what matters in irrigation: a 30-second spike or a short dry spell disappears.

The owner wants months and years on screen, wants to keep every raw reading, and wants the cost near zero.

**Decision.**
- Keep the raw table exactly as it is: nothing is deleted or rewritten.
- Add a derived table, `AgroTelemetryRollup_V5`, with **one item per station per UTC day**. The item holds 96 slots of
  15 minutes; each slot has, for every chart sensor, the count, mean, minimum and maximum. The slots are stored as
  compact JSON compressed with zlib (about 3 KB a day, about 1 MB a year per station).
- A small function, `AgroSmart_V5_TelemetryRollup`, is triggered by the **DynamoDB stream** of the raw table (keys
  only). For each touched slot it **recomputes the slot from the raw readings** and writes the day with an optimistic
  lock (`rev`). The same function fills the history on demand (`backfill`) and can check a day against the raw data
  (`verify`).
- `GET /telemetry?agg=auto` answers a chart from the rollups and reads the raw table only for the **last 30 minutes**
  (the part the rollup may not have yet). The server picks the bucket size (15 min, 30 min, 1 h … 1 day) so that the
  answer has at most 400 points, and aligns buckets to the station's time zone. Each point carries the mean as its
  value plus `agg: { n, min, max }`.
- The validity rules are the same on both sides (a soil reading flagged as faulty, or an air reading with the sensor
  down, never enters a mean), and a test compares the two implementations.
- If the rollup table is missing, empty or unreadable, the endpoint falls back to the previous path and logs a
  warning. Without `agg` nothing changes for existing clients.

**Why recompute instead of adding.** The usual stream recipe increments counters (`ADD sum :v, count :1`). A stream
delivers at least once, the station re-sends readings it could not confirm, and after hours offline it flushes a
queue of late readings from the SD card. Increments would count some readings twice. Recomputing a slot from the raw
rows gives the same answer no matter how many times, or in which order, the events arrive.

**Alternatives considered.**

| Option | Why not (now) |
|---|---|
| Keep decimating raw rows (1 of N) | Still reads everything; cost and latency grow with the window; hides spikes |
| LTTB / M4 on the server | Better looking lines, but the server still has to read every raw row first |
| Scheduled job (every hour or day) | Charts would lag by up to the period; late readings need a second mechanism |
| Increment counters from the stream | Not idempotent with at-least-once delivery and re-sent readings |
| One item per 15-minute slot | 96 items a day instead of 1: more reads for long windows, no real gain |
| Amazon Timestream / TimescaleDB / InfluxDB | Right tools at scale, but a new always-on or paid service for one garden |
| Export to S3 + Athena | The V6 direction (bronze/silver/gold in files); too slow and heavy for an interactive chart |

**Prior art.** The same shape is used by Home Assistant's long-term statistics (hourly mean/min/max kept forever,
raw states purged), Thanos' compactor (5-minute and 1-hour downsampling that stores count, sum, min and max, with raw
kept to zoom in), TimescaleDB real-time aggregates (materialised buckets plus a live tail from raw) and ThingsBoard
(aggregation function per grouping interval with a maximum number of points). The stream trigger follows the AWS
pattern for aggregations on DynamoDB, with recomputation in place of increments.

**Consequences.**
- 24 hours: 2 items read instead of about 2,900. One year: about 365 items instead of about 1,050,000, in one request.
- Minimum and maximum on screen are the real ones of each bucket, so a short spike is not averaged away.
- The rollup is disposable: it can be deleted and rebuilt from the raw table at any time (`backfill`), and `verify`
  proves a stored day equals the raw data.
- A new moving part to operate: one more table, one more function, one stream. Failures of the function show up in
  the existing "any function failed" alarm; a stuck stream makes the rollup stale, which the endpoint hides for the
  last 30 minutes only ([RB-16](../operacao/runbooks/rb-16-resumos-da-telemetria.md)).
- Cost is not zero: a few cents of a dollar per month in on-demand writes.
- The 15-minute grid and the UTC day are fixed. Other grids (per minute, per irrigation event) are V6 work.
- Raw data still grows forever. Expiring raw rows only makes sense after they are archived to cheap storage, which is
  part of the V6 plan.
