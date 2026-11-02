# Reusable acceptance environment

The acceptance environment keeps the expensive infrastructure alive between
feature slices while application test data remains isolated in `*_test`
schemas.

## Start once

```bash
cp infra/evolution-smoke/.env.example infra/evolution-smoke/.env.local
cp infra/t03/.env.example infra/t03/.env.local
# Replace EVOLUTION_API_KEY and EVOLUTION_WEBHOOK_TOKEN in the local env file.
make acceptance-up
make acceptance-health
```

The fixed endpoints are:

| Component | Endpoint |
| --- | --- |
| API | `http://127.0.0.1:8100` |
| Evolution API | `http://127.0.0.1:8201` |
| SMTP capture | `smtp://127.0.0.1:1025` |
| ClamAV | `127.0.0.1:3310` from containers |
| Chrome CDP | `http://127.0.0.1:19226` |

MySQL, Evolution session data, ClamAV signatures and Redis/Postgres data use
named volumes. `make acceptance-down` stops containers without deleting those
volumes. Application test databases must still end in `_test` and are reset by
the relevant test or acceptance fixture.

## Reuse from a slice

Run a slice-specific seed and browser script against the fixed services. Pass
`--cdp-url http://127.0.0.1:19226` to browser scripts whose historical default
used another port. Use only the dedicated acceptance WhatsApp account and the
allowlisted test recipients.

The SMTP provider points at the private capture container by default. Captured
messages stay in the `smtp-capture` named volume and are never committed. A
real-provider smoke test may
override the SMTP variables with the dedicated acceptance mailbox and must be
recorded separately; local capture is not proof of real delivery.

## Stop

```bash
make acceptance-down
```

This removes stopped containers and the isolated networks but keeps named
volumes. Never point this environment at production credentials or data.
