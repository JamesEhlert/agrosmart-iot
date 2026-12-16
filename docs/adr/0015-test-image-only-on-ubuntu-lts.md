# 0015 — The test image follows Ubuntu LTS only

**Status:** accepted (2026-12-10).

**Context.** The Docker test image runs every test suite locally exactly as CI does. GitHub's `ubuntu-latest` runner
is an LTS release (24.04, with g++ 13). Dependabot proposed moving the image base from 24.04 to 24.10, an interim
release with nine months of support (already out of support) and a different compiler. Accepting it would make the
image and the runner disagree, and a test that passes locally could fail in CI, or the other way around.

**Decision.**
- The image base is pinned by digest and stays on the same LTS as the runner.
- Dependabot keeps proposing new digests of the same tag (security rebuilds from Canonical), but ignores minor and
  major version changes of `ubuntu`. Ubuntu tags are `YY.MM`, so this blocks every non-LTS release without a list to
  maintain.
- Moving to the next LTS is a manual project decision, made together with the runner and the compiler.

**Consequences.**
- Local and CI results match.
- Security fixes still arrive weekly through the digest.
- The next LTS has to be adopted on purpose. It will not arrive by itself.
