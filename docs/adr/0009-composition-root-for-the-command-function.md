# 0009 — A composition root to split the command function

**Status:** accepted (2026-12-09, SendCommand 5.42.0)

**Context.** `SendCommand` was a single file of about 4,100 lines. It is the function that opens the
valve, so it is hard to review and risky to change. The tests replace about 30 names of the module, such
as `mod.ddb_client = fake`. They also reload the file with different environment variables. Moving a
function together with its configuration would break both:
- a replaced name in the main file would not reach another module;
- a package module is loaded once per process, so it would keep the first environment.

**Decision.**
- **One Lambda:** keep a single function, with the same name, handler, IAM role and route. Split it into
  a `sendcommand/` package inside the same deployment package.
- **Move code unchanged:** each moved function keeps its exact body.
- **Pass in dependencies:** whatever it used from the main file arrives as a keyword-only parameter with
  the same name. That includes settings read from the environment, AWS clients, other functions and the
  logger.
- **Main file:** it keeps a wrapper with the original signature that only forwards the arguments and
  injects those globals. It is the composition root: the only place that reads the environment, builds
  clients and wires the pieces.
- **Package rules,** checked by guard tests:
  - modules import only the standard library and the package itself;
  - modules hold no state;
  - no function uses a name that is not a parameter, an import or another function of the same module;
  - every wrapper only forwards.

**Consequences.**
- 30 functions moved in five modules, and the main file went from 3,880 to 3,241 lines.
- No behaviour test changed. An AST comparison with the previous version proves identical bodies,
  injected parameters equal to the names each function used, and the rest of the file unchanged. The
  comparison was itself tested with deliberate mutations.
- The wrappers add about 245 lines of plumbing.
- Large Firestore handlers use 7 to 16 names each, so they need a different tool: an explicit
  dependency object in a later wave. That changes their bodies, so it will be proved by the
  characterization tests instead of AST identity.
