# AgroSmart V5 — web app

React + TypeScript + Vite single-page app for the irrigation station: live readings, valve control with
confirmed acknowledgements, schedules, firmware updates and the recruiter guest demo. It talks to the AWS API
(commands, readings) and reads Firebase (Auth + Firestore) directly, under the Firestore rules in
[`cloud/firebase/firestore.rules`](../../cloud/firebase/firestore.rules).

## Run and test

```bash
npm ci
npm test            # Vitest unit tests
npm run test:e2e    # Playwright: guest demo end to end, with fake Firebase and API (no network)
npm run prints      # Playwright: screenshots of every screen (desktop + phone) with sample data, same fakes
npm run build       # type check + production build + bundle size budget
npm run lint        # ESLint with zero warnings allowed (also enforces the layer rule: features never import app/)
npm run perf:lab    # lab timing of the public pages on a simulated phone (needs a configured build)
npm run dev         # local dev server (needs the configuration below)
```

In this repository the same commands run in the **Web app** workflow (`.github/workflows/web.yml`). Test
counts and what each layer proves: [`docs/testing.md`](../../docs/testing.md).
`npm run prints` is not part of CI: it is run by hand when a screen changes and writes the images shown in the
[screen gallery](../../docs/telas.md) (`e2e/prints/`; fictitious data, a fixed clock, and any request that tries to
leave the machine fails the run).

## Configuration and the placeholders you will see

Everything a browser app receives is public by nature, so there are **no secrets** here: no variable that
starts with `VITE_` may ever hold a key, token or password. The values are read in
[`src/shared/config/env.ts`](src/shared/config/env.ts):

| Variable | What it is |
|---|---|
| `VITE_AWS_API_BASE_URL` | Base URL of your API Gateway stage, e.g. `https://<api-id>.execute-api.<region>.amazonaws.com/prod` |
| `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_APP_ID`, `VITE_FIREBASE_MESSAGING_SENDER_ID`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_STORAGE_BUCKET` | Firebase web app configuration (public identifiers, protected by Auth and the Firestore rules) |

This repository is **generated** from a private one by an exporter that replaces real identifiers with
examples ([ADR 0005](../../docs/adr/0005-public-repo-generated-by-exporter.md)). That is why you see:

- `your-api-id` in the default API URL of `env.ts` **and in the `connect-src` of the Content Security Policy in
  [`firebase.json`](firebase.json)**. It is not a forgotten value: the deployed site uses the real API host,
  which is kept out of the public tree. To deploy your own copy, set `VITE_AWS_API_BASE_URL` **and** put the
  same host in `connect-src`, or the browser will block every API call.
- `YOUR_FIREBASE_WEB_API_KEY`, `YOUR_FIREBASE_APP_ID` and zeros in the sender ID: same reason.

Since web 5.90.0 the app checks these values when it starts
([`src/shared/config/envCheck.ts`](src/shared/config/envCheck.ts)). With the placeholders above, an API address
without `https`, or one that carries credentials or query parameters, it shows a "configuration incomplete" screen
that lists the **names** of the variables to fix and never prints a value. So a clone that runs `npm run dev`
without a `.env` gets that screen instead of a login that cannot work. The tests and the screenshots do not need
any configuration: they run with fake values defined in `e2e/vite.e2e.config.ts`.

## Routes worth knowing

- `/design` is the design system showcase (colors, components, states). It sits behind login like every
  other page, shows no station data and is **kept in production on purpose**, as a portfolio piece.
- The guest demo starts from a pass created by the owner; limits and expiry are enforced on the server, not
  in this app ([roles and permissions](../../docs/especificacao/papeis-e-permissoes.md)).
