# F10-A Contact and Consent Core Design

**Status:** approved by the user's instruction to continue development without waiting for GPT capacity.

## Goal

Deliver tenant-scoped contact management and append-only consent/opt-out facts independent of file import, campaigns, templates, exports and external providers.

## Scope

- Add contact tags.
- Add `consent_events` and M-only consent APIs.
- Add contact list/detail/create/update APIs with separate PII permission.
- Add `contacts.read`, `contacts.write`, `contacts.pii.read`, `contacts.consent` and two menus.
- Replace `/contacts` and `/consents` demos with real pages.

Out of scope: file/manual imports, consent verification for public subscribers, campaign eligibility, exports/download tickets, media and outbound marketing.

## Data

| Table / field | Rule |
| --- | --- |
| `contacts.tags` | JSON string array, default empty; labels only, not consent |
| `consent_events` | append-only tenant+contact event with channel, purpose, action, source, evidence_ref, policy_version and occurred_at |

Latest decision for a purpose is ordered by `occurred_at DESC,id DESC`. A withdraw event sets `contacts.suppressed=true`; a later explicit marketing grant may clear suppression. Contact upsert/import must never clear it.

## API

- `GET /contacts`: q/tag/cursor/limit; masked phone by default.
- `POST /contacts`: normalize with `phonenumbers`; duplicate tenant phone returns existing contact.
- `GET /contacts/{id}`: ETag/version; full phone only with `contacts.pii.read`.
- `PATCH /contacts/{id}`: If-Match; display_name/tags only.
- `GET|POST /contacts/{id}/consents`.
- `POST /contacts/{id}/opt-out`.

Permissions:

- read detail/list: `contacts.read`
- full phone: `contacts.pii.read`
- create/update: `contacts.write`
- consent and opt-out: `contacts.consent`

## Validation

- Phone is parsed by the mature `phonenumbers` library using optional default_region; invalid input is 422/400, and format validity is never presented as WhatsApp account validity.
- Display name <=80; tags max 20, each 1-40 characters, normalized unique.
- Consent policy version/source/evidence are required non-empty strings; future occurred_at beyond 5 minutes is rejected.
- Cross-tenant contact is 404.

## Frontend

`/contacts` supports list, search, masked phone, tag display, creation and editing. `/consents` selects a contact, reads append-only consent history, records grant/withdraw and opt-out, and displays PII/permission boundaries. No import, campaign, send or provider controls appear.

## Verification

- rev19 real-MySQL migration round trip.
- API tests for PII visibility, tenant isolation, normalization, idempotent duplicate create, tags, append-only consent, latest-state ordering, suppression and opt-out.
- API Client/Admin tests and production build.
- Real browser create/edit/consent/opt-out flow.

