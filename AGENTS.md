# AGENTS.md — public repository

This repository is **generated automatically** from a private repository by a security exporter.

- Do **not** edit files here directly: changes are overwritten on the next sync. Make changes in the private repository.
- Never add secrets, certificates, account IDs, endpoints, IP addresses, coordinates, user IDs or personal data.
- Test commands (same as CI, see README "Run it on your machine"). All of them at once, in the CI tool
  versions: `docker compose run --rm testes` (`rapido` skips the ESP32 build and sanitizers):
  - Web app: `cd apps/web && npm ci && npm test && npm run build`
  - Firmware logic: `ARDUINOJSON_SRC=<ArduinoJson v6.21.5>/src bash firmware/station/test_host/rodar_todos.sh`
  - Firmware build: `cd firmware/station && cp include/secrets.example.h include/secrets.h && pio run`
  - Cloud functions: `python -m unittest discover -s cloud/aws/tests -p "test_*.py"`; characterization: `pip install --require-hashes -r cloud/aws/tests/requirements-dev.txt && python -m pytest cloud/aws/tests/caracterizacao`
  - Firestore rules: `bash cloud/firebase/rules-tests/run_testes.sh` (Java 21 + Node.js 22)
  - Docs (contracts vs code, links): `cd docs/contratos && npm install && npx redocly lint openapi.yaml && node verificar_contratos.mjs && node ../verificar_links.mjs ../..`
- Changing a limit, route, field or MQTT topic in code? Update `docs/contratos/` and `docs/especificacao/` in the same change (the Docs workflow fails otherwise).
- Changed a GPIO or an I2C address in the firmware? Update `docs/hardware/esquema/ligacoes.json`, run `python3 docs/hardware/esquema/esquema.py gerar` and commit the SVG (`... esquema.py verificar` runs in the Docs workflow).
- Every component tag needs its own section in `CHANGELOG.md` (`## [web 5.67.1] — date`): the Release workflow builds the GitHub Release notes from it and refuses a tag without one (`python -m unittest discover -s .github/scripts`).
- Definition of done, change flow and safety rules: [CONTRIBUTING.md](CONTRIBUTING.md) (Portuguese). Versioning: [docs/versionamento.md](docs/versionamento.md).
- GitHub Actions are pinned by full commit SHA with the version in a comment; keep it that way when adding a workflow.
- Commit style: Conventional Commits (`feat(web): …`, `fix(fw): …`); tags per component (`web-vX.Y.Z`, `fw-vX.Y.Z`, `repo-vX.Y.Z` for repository-wide changes such as CI and docs).
