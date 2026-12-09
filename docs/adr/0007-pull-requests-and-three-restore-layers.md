# 0007 — Every change through a pull request, with three restore layers

**Status:** accepted (2026-12-09)

**Context.** One person maintains the whole system, with help from AI assistants. The system runs in
production on two clouds and drives a physical valve, and there is no staging environment. AI-generated
changes can look right and still be wrong. A mistake in production has to be cheap to undo, and nobody
should depend on remembering how the system was before.

**Decision.**
- **Pull requests:**
  - Agents work only on `claude/<topic>` branches and open a pull request to `main`. They never push to
    `main`, never create or delete tags and never rewrite history.
  - A pull request is merged only by the owner, after three checks pass: secret scanning, a dry run of
    the public export, and the function tests.
- **Production changes:** code that runs in production (firmware, website, functions, rules) is deployed
  with generated scripts in three modes:
  - `DIAGNOSTICO` is read-only;
  - `CONFIRMO` applies the change after the owner reads the diagnostic;
  - `CONFERIR` checks the result.

  Infrastructure scripts add an SDK guard that allows only the writes of the current mode and never reads
  secret values.
- **Restore layers:** every change gets all three before it happens.
  1. **Git:** an annotated `ponto-restauracao-*` tag on the previous state.
  2. **Outside Git:** a ZIP of the files that will change, kept in a folder the owner does not clean.
  3. **Production:** the code that is live is saved and an immutable version is published. A generated
     undo script restores it and checks the hash. For firmware, the previous partition stays on the
     station with automatic rollback.

**Consequences.**
- Every incident so far was undone in minutes, and each pull request is a reviewable record of why
  something changed.
- The diagnostic step is a real gate, not a formality. On 2026-12-09 it stopped a key-disabling command
  that would have locked the functions out of Firestore. The tool had misread a usage report that was
  7 days behind; the owner did not run it, and the tool was fixed.
- Slower than pushing directly. That is acceptable for a system that controls water.
