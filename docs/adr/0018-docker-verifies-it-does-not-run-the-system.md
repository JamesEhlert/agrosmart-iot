# 0018 — Docker verifies the system, it does not run it

**Status:** accepted (2026-12-28; describes how the project has worked since the test image was created).

**Context.** Reviewers of this repository often ask for a `docker compose up` that starts the whole product. What the
repository offers is `docker compose run --rm testes`: one image with every compiler and runtime, which runs the test
suites and exits. The difference is deliberate, and it was never written down.

Running the system locally would need stand-ins for the parts that make it what it is:

- the station: a C++ program for one microcontroller, with a relay and sensors attached;
- AWS IoT Core: mutual TLS per device, per-topic policies, rules that write to DynamoDB, persistent sessions;
- the guest flow, which claims a pass in a Lambda and signs in with a custom Firebase token;
- the acknowledgement path, in which only the station can say that the valve moved.

A compose file could fake all of that. The result would be a second system, with its own bugs, that nobody operates.

**Decision.**
- The image exists to **verify**: same suites, same compiler and same versions as CI, on any machine with Docker, without
  an account or a secret.
- What can be emulated honestly is emulated inside a suite: the Firestore rules run against Google's own emulator, the
  firmware logic runs on the PC against simulated hardware, and the Lambdas run against fakes of the AWS and Firestore clients.
- What cannot is shown working for real: the public site with a guest pass, plus evidence from the bench and from CI.
- There is no local stack that pretends to be the product.

**Consequences.**
- Anyone can check the claims of this repository with one command and no credentials.
- Nobody can click through the product offline. A demo with simulated data inside the web app would solve that better than
  a fake cloud, and it stays in the backlog as its own decision.
- Some suites stay in CI only: end-to-end browser tests, secret scanning and static analysis.
  [Testing](../testing.md) has the list.
- The image and CI have to move together. [ADR 0015](0015-test-image-only-on-ubuntu-lts.md) covers the base system.
