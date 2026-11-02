# F07.01-A Web Support Management Core Design

**Status:** approved by the user's request to implement the management-side conversation core before the public visitor entry.

## Goal

Provide tenant members with an internal web-support conversation workspace: claim, transfer, wait, resolve, close, idempotent member messages, independent member read cursors, hidden history, and a real management page.

## Scope

- Create `visitor_conversations`, `visitor_messages`, and `visitor_conversation_views`.
- Add M permissions and menu for web-support conversation work.
- Add list/detail/message APIs and optimistic version transitions.
- Replace the `/customer-service` demo with a real API-backed page.
- Keep public visitor session creation, public inquiries, invitations, and publication binding out of this batch.

## A/B boundary

`visitor_conversations.visitor_session_id` is an opaque UUID and `publication_id` is nullable in A. Neither has a public-domain foreign key yet. Only tenant services and test fixtures create conversations in A. F07.01-B will create visitor sessions/public inquiry APIs, bind `publication_id`, backfill data, and add the final foreign keys.

## Data model

| Table | Key fields | Constraints |
| --- | --- | --- |
| `visitor_conversations` | visitor_session_id, publication_id?, previous_conversation_id?, assignee_id?, status, last_message_seq, last_message_at?, version | tenant+id PK; assignee and previous conversation are tenant-bound FKs; status open/assigned/waiting/resolved/closed |
| `visitor_messages` | conversation_id, sender_type, sender_id, client_message_id, seq, body, occurred_at | tenant+conversation+sender+client ID unique; tenant+conversation+seq unique; body <= 4096 |
| `visitor_conversation_views` | membership_id, conversation_id, read_seq, hidden_before_seq, version | tenant+membership+conversation unique; both parent references tenant-bound |

`member` messages use the membership FK. `visitor` messages use an opaque visitor-session UUID until B creates the visitor identity FK.

## Read and hidden semantics

- Each member has one view row. Read cursors never affect another member.
- `POST /read {message_id}` sets `read_seq=max(current,message.seq)` only after proving the message belongs to that conversation.
- Claim, transfer, wait, resolve, close, hide, and background GET never advance `read_seq`.
- `POST /hide-before {message_id}` sets `hidden_before_seq` to the target seq. Hidden messages are omitted from that member's message pages but remain stored/auditable.
- `unread_count` counts surviving `visitor` messages with `seq > read_seq`.

## State transitions and authorization

| Action | Permission | Rule |
| --- | --- | --- |
| list/detail/messages/read/hide | `visitor_conversations.read` | tenant scope; another tenant is 404 |
| claim | `.write` | only open; `If-Match` CAS; current member becomes assignee |
| transfer | `.assign` | current assignee; target active member in same tenant |
| wait | `.write` | current assignee; assigned -> waiting |
| resolve | `.write` | current assignee; assigned/waiting -> resolved |
| close | `.write` | current assignee; any nonclosed -> closed |
| member message | `.write` | current assignee; closed rejects; message+last_seq update atomically |

Missing `If-Match` is 428 and stale version is 409 `VERSION_CONFLICT`.

## Message idempotency

The database unique `(tenant,conversation,sender_type,sender_id,client_message_id)` is authoritative. Same ID and same text returns the original message without incrementing sequence. Same ID with different text is 409. New messages lock the conversation, reserve the next sequence, and update `last_message_at`.

## API

- `GET /visitor-conversations`
- `GET /visitor-conversations/{id}`
- `POST /visitor-conversations/{id}/claim`
- `POST /visitor-conversations/{id}/transfer`
- `POST /visitor-conversations/{id}/wait`
- `POST /visitor-conversations/{id}/resolve`
- `POST /visitor-conversations/{id}/close`
- `GET|POST /visitor-conversations/{id}/messages`
- `POST /visitor-conversations/{id}/read`
- `POST /visitor-conversations/{id}/hide-before`

## Verification

- Real MySQL migration/index/FK tests.
- API tests for cross-tenant isolation, permission/CSRF/MFA boundaries, two-member claim CAS, transfer, status transitions, idempotent messages, independent read, hidden history, and closed rejection.
- API Client and Admin tests.
- Real browser test of list/detail/claim/message/read/hide and a second member observing independent unread.

