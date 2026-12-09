# 0008 — Documentation as code, with contracts verified against the code

**Status:** accepted (2026-12-09)

**Context.** API and protocol documents usually drift from the code without anyone noticing. A reviewer
then reads limits that are no longer true. This project has several limits that matter for safety and
cost, for example: a maximum irrigation time, command expiry, rate limits, payload sizes and MQTT topics.

**Decision.**
- **Location:** documentation lives in the same repository and changes in the same pull request as the
  code.
- **Format:**
  - Markdown, with Mermaid diagrams that GitHub renders;
  - Portuguese for the specification, operations, security and architecture;
  - English for the README summary, the ADRs and the security policy.
- **Machine-readable contracts:** OpenAPI 3.1 for the REST API and AsyncAPI 3.0 for MQTT.
- **Checks in CI:**
  - a checker reads the constants from the function and firmware code and compares them with the
    contracts (25 checks);
  - Redocly lints the OpenAPI file;
  - another checker verifies every internal link and anchor.
- **Business rules:** each rule has an ID (`RN-xxx`) and points to the code that enforces it and to the
  test that proves it, or says plainly that the test is missing.

**Consequences.**
- Changing a limit in the code without updating the contract turns CI red. The checker was tested with
  deliberately wrong contracts.
- Gaps are visible instead of hidden ("Lacuna" in the rules table, "FALTAM EVIDÊNCIAS" in audits).
- Writing documentation is part of the definition of done, which costs time on every change.
