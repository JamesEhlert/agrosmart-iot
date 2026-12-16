# 0013 — No Firebase App Check while the public demo exists

**Status:** accepted (2026-12-01; code removed from the web app in 5.59.0).

**Context.** Firebase App Check attests that a request comes from the official web app, using reCAPTCHA Enterprise in
the browser. It was enabled in "log only" mode in November 2026 and was about to be enforced. The project's main
audience is people evaluating it: a recruiter opens the site with a guest pass and tries the valve. reCAPTCHA is a
third-party script that can fail, be blocked by an extension or a corporate proxy, or score a legitimate visitor as a
bot. Under enforcement, any of those would block the demo with no useful message, and nobody would report it.

**Decision.** Turn App Check off everywhere and remove it from the web app.
- The web app does not load reCAPTCHA and does not send the `X-Firebase-AppCheck` header.
- The authorizer and the command function run with App Check off. No Firebase service requires it.
- Abuse is handled by controls that do not depend on the browser:
  - every API call needs a valid Firebase ID token, checked by the authorizer;
  - guest passes are short-lived, hashed, and protected against brute force without locking out the valid code;
  - rate limits per user, session and IP hash, backed by DynamoDB;
  - CORS only for the two official domains;
  - Firestore rules give the guest read-only access to the owner's data.

**Consequences.**
- A script with a stolen or guest token can call the API from outside the browser. It is still bound by the same
  authentication, authorization and rate limits as the web app.
- One less third-party dependency on the critical path of the demo, and no quota to exhaust.
- Turning App Check back on means re-implementing it (the code was removed, not hidden behind a flag). A production
  product without a public demo should reconsider it.
