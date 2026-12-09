# 0010 — The station alone guarantees the valve's safe state

**Status:** accepted

**Context.** The valve controls real water. The station depends on Wi-Fi, an MQTT broker, cloud
functions and a website, and any of them can fail. Each failure can lose the command that would close
the valve. A design where the cloud is responsible for closing the valve fails exactly when the cloud is
unreachable.

**Decision.** The firmware enforces the safe state, **valve closed**, without waiting for any external
order.
- **Boot:**
  - the valve starts closed;
  - the relay input is active-low on a pin that is high-impedance during reset, and it uses the
    normally-open contact;
  - an interrupted irrigation is never resumed.
- **Time limits:**
  - every opening has a deadline, capped at 900 s both on the server and in the firmware;
  - commands older than 120 s are refused.
- **Losing the cloud:** with no cloud for 3 minutes while the valve is open, the station closes it.
- **Watchdogs:**
  - an independent timer guard checks every 500 ms. If the valve task stops reporting or the deadline
    passes by 5 s, the guard closes the valve;
  - task watchdogs restart the board.
- **Unstable hardware:**
  - after a series of brownouts or crashes, "on" is refused for 30 minutes;
  - with an invalid clock, remote "on" is refused.
- **Rain:** confirmed rain closes the valve within a second.

**Consequences.**
- Every network or cloud failure ends with the valve closed. The cost is an occasional missed irrigation,
  never an endless one.
- The station needs a working clock and some local state (NVS), which adds firmware complexity and
  tests.
- This protects against software and connectivity failures, but not against hardware ones: a welded
  relay or a stuck valve. The station cannot see those without a flow sensor, which is the main open
  risk in the failure-mode analysis.
