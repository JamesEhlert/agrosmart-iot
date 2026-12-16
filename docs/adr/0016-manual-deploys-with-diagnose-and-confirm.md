# 0016 — Manual deploys with a diagnose and confirm step

**Status:** accepted (2026-12-10). Continuous deployment is deferred, not rejected.

**Context.** One person operates the system, and the system drives a physical valve. The cloud functions are
deployed from AWS CloudShell, the web app from the owner's PC, and the firmware over the air. Continuous deployment
from GitHub Actions (with OIDC, so no stored keys) is the usual answer, but it would put production changes one merge
away, and the owner is a beginner who reviews every change.

**Decision.**
- Every production change runs from a generated script with two modes:
  - `DIAGNOSTICO` reads and prints what is live and what would change, and changes nothing;
  - `CONFIRMO` saves a backup, publishes an immutable version of the function, writes an undo script, deploys, and
    checks the hash of what is live.
- The publication script refuses to tag a release whose code is not exactly what is in production (compared by a
  manifest of the deployed package), and refuses to publish anything else while a merged function is not deployed.
- A pull request never deploys anything. Merging is a separate, later decision.
- Infrastructure as code (Terraform, ADR 0011, reserved) and continuous deployment with OIDC are planned after it.

**Consequences.**
- Every deploy has a human confirmation, a backup and a one-command way back
  ([ADR 0007](0007-pull-requests-and-three-restore-layers.md), [RB-08](../operacao/runbooks/rb-08-desfazer-deploy-lambda.md)).
- Deploys are slower and depend on the owner following a script. Mistakes are limited by the scripts' guards, not by
  a pipeline.
- What is live can drift from the repository between a merge and its deploy. The publication gate makes that drift
  visible and blocks other releases until it is closed.
