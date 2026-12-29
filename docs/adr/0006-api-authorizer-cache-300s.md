# 0006 — Keep the API authorizer cache at 300 seconds

**Status:** accepted (2026-12-09). Note of 2026-12-28: where this record says App Check "only logs", read "off":
[ADR 0013](0013-no-app-check-for-the-public-demo.md) turned it off, and the web app no longer sends the header.

**Context.** Every REST route goes through one Lambda authorizer (`FirebaseBearer`, type REQUEST).
Its identity source is the `Authorization` header, so API Gateway caches each decision per token.
The AWS inventory of 2026-12-09 showed a cache TTL of **300 s**, while older private notes said 0.
The setting had drifted without a recorded decision, so it is decided and recorded here.

The decision depends on what the authorizer actually checks. Checked against the code (authorizer 5.32.0):

- **It checks the token itself:** the Firebase ID token signature (RS256 against Google's published keys),
  issuer, audience and expiry, plus `email_verified`. Guest tokens must also carry the session claims.
- **It returns one policy for the whole stage** (`/*/*`), with the user ID in the context. A cached
  decision therefore never blocks a route the user is allowed to call.
- **It never reads Firestore.** It cannot know whether a guest session was revoked or whether the user
  owns a station. Those checks run in the Lambdas on every request, and in the Firestore rules
  ([roles and permissions](../especificacao/papeis-e-permissoes.md)).

So the authorizer's answer depends only on the token and the clock. A cache in front of a pure
function changes much less than it seems.

**Options.**
1. **TTL 0:** run the authorizer on every request.
2. **TTL 300 s:** the current setting.
3. **TTL 300 s with `X-Firebase-AppCheck` added to the identity source.**

**What the 300 s cache changes, item by item:**

| Concern | Effect of the cache |
|---|---|
| Guest session revoked by the owner | **None.** The authorizer never checked sessions. The Lambdas do, on every request. GetTelemetry may reuse a positive ownership check for up to 30 s per instance. |
| User disabled in Firebase | **None.** The authorizer does not call Firebase's revocation check. A token stays valid until its own expiry (at most 1 h), cached or not. |
| Token expiry | **Up to 300 s more.** A token first cached just before its `exp` keeps passing the gateway until the cache entry ends. Worst case: 1 h 5 min instead of 1 h. |
| Routes | **None.** The policy covers the whole stage. A legacy guest pass used as a bearer is the exception: the authorizer returns a policy only for `POST /command`, so a cached pass is still refused on other routes. |
| Requests without `Authorization` | **Better.** With caching on, API Gateway answers 401 itself, without invoking the authorizer. |
| App Check | **Matters only if App Check is enforced.** Today it only logs ([P-09](../seguranca/modelo-de-ameacas.md#6-riscos-aceitos-e-pendências)). The `appcheck` value seen by the Lambdas is the one from the first request in each cache window. If App Check were enforced, a cached Allow would let a request without an App Check token through. The guest-pass claim checks App Check again inside SendCommand, so that path does not rely on the cache. |
| Cost | **Not a deciding factor.** About 340 authorizer calls per day were measured. TTL 0 would raise that to one call per API request, still far inside the free tier. |
| Latency | **Lower.** Dashboard polling reuses the decision instead of paying for another Lambda call, and sometimes a cold start. |

Option 3 is not available now. With caching on, API Gateway refuses a request that lacks *any*
identity source. Adding the App Check header would therefore refuse every visitor whose browser fails
App Check (VPNs, ad blockers). That is exactly why App Check stays in log mode.

**Decision.** Keep **300 s** (option 2). The only real cost is the extra 5 minutes after a token expires.
That window is small next to the token's own 1 h lifetime, and it gives no access the user did not
already have.

**Consequences.**
- Revoking a guest takes effect on the next request (or within 30 s for telemetry reads). This is
  because the session check lives in the Lambdas, not in the authorizer. That design must stay. If a
  future route skips the session check, the cache would let a revoked guest call it for up to 5 minutes.
- The private API notes that said TTL 0 were corrected in the same change.
- **Revisit this decision if any of these happens:**
  - App Check moves to `enforce`: then use TTL 0, or add the header to the identity source and accept
    the refusals;
  - the authorizer starts checking revocation or sessions, which would make its answer change
    while a token is still valid;
  - the authorizer starts returning a per-route policy;
  - the 1 h token lifetime changes.
