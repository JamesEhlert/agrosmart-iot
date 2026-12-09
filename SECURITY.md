# Security policy

If you find a security issue, please **do not open a public issue**. Contact the author privately through [LinkedIn](https://www.linkedin.com/in/james-ehlert-reinard/) with a short description and steps to reproduce.

## What to expect
| Step | Target time |
|---|---|
| Acknowledge your report | 3 business days |
| First assessment (is it real, how severe, which part) | 7 days |
| Fix or mitigation in production for high or critical issues | 30 days |
| Public note (CHANGELOG entry crediting you, if you want) | after the fix is live |

Please give the fix time to reach production before disclosing details (coordinated disclosure, 90 days at most).

## Scope
- In scope: the web app, the API, the cloud functions, the Firestore rules, the station firmware and this repository.
- Out of scope: denial-of-service volume tests, social engineering, and physical attacks on the station.
- Testing the live system: use the guest pass flow only; do not try to access data of other accounts.

This repository never contains secrets, certificates, account IDs, endpoints or personal data. It is generated from a private repository by an exporter that uses an allowlist, a list of forbidden values kept outside any repository, secret-pattern scanning and a self-test before every publication. GitHub push protection and secret scanning are enabled as an extra layer.
