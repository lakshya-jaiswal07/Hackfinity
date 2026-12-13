# CrisisNet API Contract — v1.4

**This file is the source of truth for the Android app and the dashboard.** If the code and this file disagree, raise it. Don't guess.

- Base path: `/api/v1`
- JSON only, `snake_case` keys.
- **Every timestamp is epoch milliseconds (UTC, integer).**
- Unknown fields in a mesh message are ignored. You can add fields on the phone without breaking the server.
- Interactive docs are at `/docs` while the server is running.
- **Operator login (v1.3):** `/sos/*`, `/incidents/*`, `/stats`, the demo actions and `WS /ws` need `Authorization: Bearer <token>` from `POST /auth/login` (`401` otherwise). Phones never log in: `/sync`, `/server-key`, `/health` and the SMS webhook (its own `?key=`) stay open. See section 9. **Roles (v1.4):** `viewer` can read everything; `dispatcher` can also ACK, change status and run demos; `admin` can also manage accounts, read the audit log and reset demo data. A missing role gives `403`.

---

## 1. Mesh message (phone → server, via a gateway)

| field | type | required | rules |
|---|---|---|---|
| `id` | string (UUID) | ✅ | Generated **once** on the origin phone. It is the global dedup key and is never changed by relays. The server stores it in lowercase canonical form. |
| `type` | `"SOS"` \| `"STATUS"` | ✅ | `ACK` is server-only and is rejected if a phone sends it. |
| `ref_id` | string (UUID) | – | STATUS only: the `id` of the SOS this update refers to. |
| `origin_device_id` | string (1–128) | ✅ | |
| `lat` | float | ✅ | −90 … 90 |
| `lng` | float | ✅ | −180 … 180 |
| `accuracy_m` | float | ✅ | ≥ 0 |
| `urgency` | int | SOS ✅ / STATUS – | `0` = critical, `1` = high, `2` = medium |
| `needs` | string[] | SOS ✅ (≥1) / STATUS – | Any of `MEDICAL`, `TRAPPED`, `FOOD_WATER`, `EVACUATION`, `SHELTER`, `OTHER`. Duplicates are collapsed. |
| `people_count` | int | – (default 1) | ≥ 1 |
| `note` | string | – | Max 200 chars. |
| `created_at` | int (ms) | ✅ | Set at the origin and **never modified**. |
| `expires_at` | int (ms) | ✅ | Must be > `created_at`. |
| `hop_count` | int | – (default 0) | ≥ 0 and ≤ `max_hops`. |
| `max_hops` | int | – (default 10) | |
| `relay_path` | string[] | – | Origin first. **Each device appends its own id when it receives the message**, so the gateway is the last entry, and `hop_count == len(relay_path) - 1`. A message uploaded by its own origin phone has `[origin]` and hop 0. |
| `signature` | string | – | base64 DER ECDSA P-256/SHA-256 signature over the canonical bytes (section 6). |
| `public_key` | string | – | base64 X.509 DER public key of the origin phone. |

**STATUS** is a later update from a device, for example "we are safe now" or "head count changed to 5". Set `ref_id` to the SOS it updates.

```json
{
  "id": "3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f",
  "type": "SOS",
  "origin_device_id": "phone-a1b2c3d4",
  "lat": 12.9716,
  "lng": 77.5946,
  "accuracy_m": 18.5,
  "urgency": 0,
  "needs": ["MEDICAL", "TRAPPED"],
  "people_count": 3,
  "note": "Building partially collapsed, grandmother trapped",
  "created_at": 1765526400000,
  "expires_at": 1765612800000,
  "hop_count": 2,
  "max_hops": 10,
  "relay_path": ["phone-a1b2c3d4", "relay-17", "gw-phone-77"],
  "signature": null,
  "public_key": null
}
```
Optional `sealed` (v1.3): `lat`, `lng` and `note` encrypted to the control room, so relaying phones can't read them. When present, the plaintext `lat`/`lng` are `0` and `note` is absent; the server decrypts before validating and checking the signature (which covers the plaintext). A blob that fails to decrypt is `rejected` as `invalid`. Format in section 10.

## 2. ACK (server → mesh)

| field | type | notes |
|---|---|---|
| `id` | string (UUID) | |
| `type` | `"ACK"` | |
| `ack_for` | string (UUID) | The SOS `id`. |
| `responder` | string | Max 128 chars. |
| `message` | string | Max 140 chars. |
| `created_at` | int (ms) | Server clock. |
| `expires_at` | int (ms) | `created_at` + `ACK_TTL_HOURS` (default 24 h). |

```json
{
  "id": "b7e0c1d2-3a4f-4e5b-8c6d-7e8f9a0b1c2d",
  "type": "ACK",
  "ack_for": "3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f",
  "responder": "NDRF Team 4",
  "message": "Boat dispatched, ETA 20 min",
  "created_at": 1765527000000,
  "expires_at": 1765613400000
}
```

Phones should relay ACKs through the mesh just like SOSes, deduplicated by `id` and dropped after `expires_at`. The phone whose SOS matches `ack_for` shows the message to the user.

---

## 3. Endpoints

### `POST /sync` — gateway upload

A phone that regains internet uploads every message it carries and receives the ACKs it should spread back into the mesh.

Request:
```json
{
  "gateway_device_id": "gw-phone-77",
  "last_ack_sync": 1765526000000,
  "messages": [ { "...mesh message..." } ]
}
```
- `messages`: max **500** per request. More than that gives **413** for the whole request (split into several requests).
- `last_ack_sync`: the `server_time` from this gateway's previous `/sync` response, or `null` on the first sync. See the ACK cursor protocol below.

Response `200`:
```json
{
  "accepted":   ["3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f"],
  "duplicates": ["9d8c7b6a-5f4e-4d3c-2b1a-0f9e8d7c6b5a"],
  "rejected": [
    { "id": "11111111-2222-4333-8444-555555555555", "reason": "expired",
      "detail": "expires_at 1765400000000 <= server_time 1765527100000" },
    { "id": null, "reason": "invalid", "detail": "id: Field required" }
  ],
  "acks": [ { "...ACK..." } ],
  "server_time": 1765527100000
}
```

How the server handles each message (each one is independent, so one bad message never fails the batch):

| outcome | when | server effect |
|---|---|---|
| `accepted` | `id` never seen before | Message stored with status `open`, plus its first sighting. |
| `duplicates` | `id` already known (from any gateway, or earlier in the same batch) | The message is **never overwritten**. A new sighting is added only if this `(gateway_device_id, relay_path)` combination is new. An identical retry changes nothing. |
| `rejected` | See the reason codes below | Nothing stored. |

**After a successful response, the gateway can treat both `accepted` and `duplicates` ids as delivered.** Re-sending a batch is always safe (idempotent).

Rejection reason codes:

| `reason` | meaning |
|---|---|
| `invalid` | Schema or validation failure: missing or wrong-typed field, lat/lng out of range, unknown `need`, `note` > 200, `people_count` < 1, SOS without `urgency`/`needs`, `expires_at <= created_at`, `hop_count > max_hops`, `type` = `ACK`, or the entry is not an object. `id` is `null` if it couldn't be read. `detail` gives up to 3 errors. |
| `expired` | `expires_at <= server_time` |
| `future_dated` | `created_at > server_time + 5 min` (the phone clock is badly off) |

#### ACK cursor protocol
- The server returns every live ACK with **`last_ack_sync <= created_at < server_time`** (and `expires_at > server_time`), oldest first. With `last_ack_sync = null` it returns all live ACKs.
- The gateway **stores `server_time`** and sends it as `last_ack_sync` next time. Consecutive windows have no gaps or overlaps, and only the server clock is involved, so phone clock skew doesn't matter.
- ACKs are **not** filtered to the messages this gateway carried. Every gateway receives every live ACK, because the target phone may be anywhere in the mesh.

---

### `GET /sos` — list

Query params (all optional):

| param | type | default | notes |
|---|---|---|---|
| `status` | `open`\|`acknowledged`\|`dispatched`\|`resolved` | – | |
| `urgency` | 0–2 | – | |
| `since` | int (ms) | – | `first_received_at >= since`, i.e. **when the server received it**. Use it to poll for new arrivals. |
| `type` | `SOS`\|`STATUS`\|`ALL` | `SOS` | |
| `limit` | 1–500 | 50 | |
| `offset` | ≥0 | 0 | |
| `sort` | `urgency`\|`triage` | `urgency` | `triage` = highest `triage_score` first. |

Default sort order: `urgency` ascending (critical first), then `created_at` ascending (oldest first). STATUS messages, which have no urgency, come last.

Response `200`:
```json
{
  "items": [
    {
      "id": "3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f",
      "type": "SOS", "ref_id": null,
      "origin_device_id": "phone-a1b2c3d4",
      "lat": 12.9716, "lng": 77.5946, "accuracy_m": 18.5,
      "urgency": 0, "needs": ["MEDICAL", "TRAPPED"], "people_count": 3,
      "note": "Building partially collapsed, grandmother trapped",
      "created_at": 1765526400000, "expires_at": 1765612800000,
      "hop_count": 2, "max_hops": 10,
      "relay_path": ["phone-a1b2c3d4", "relay-17", "gw-phone-77"],
      "signature": null, "public_key": null,
      "status": "open",
      "signature_status": "verified",
      "incident_id": 7, "incident_size": 3,
      "triage_score": 89,
      "triage_reasons": ["Critical +50", "Trapped +15", "Medical +15", "3 people +6", "3 reports here +8"],
      "first_received_at": 1765527100000,
      "first_gateway_device_id": "gw-phone-77",
      "sighting_count": 2,
      "updated_at": 1765527400000,
      "team": {"id": 1, "name": "Boat Alpha", "kind": "BOAT"}, "assigned_at": 1765527400000
    }
  ],
  "total": 1, "limit": 50, "offset": 0
}
```
`hop_count` and `relay_path` on the message come from its **first** arrival. Every arrival is listed under `sightings` in the detail view. `updated_at` changes on any server-side change (new sighting, status, ACK).

### `GET /sos/{id}` — detail

Returns the same fields as a list item, plus `sightings` (sorted by `received_at`) and `acks`. Unknown id gives `404`.
```json
{
  "id": "3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f",
  "...": "all list fields",
  "sightings": [
    { "gateway_device_id": "gw-phone-77", "hop_count": 2,
      "relay_path": ["phone-a1b2c3d4", "relay-17", "gw-phone-77"], "received_at": 1765527100000 },
    { "gateway_device_id": "gw-phone-12", "hop_count": 4,
      "relay_path": ["phone-a1b2c3d4", "relay-03", "relay-21", "relay-08", "gw-phone-12"], "received_at": 1765527400000 }
  ],
  "acks": [ { "...ACK..." } ]
}
```

### `POST /sos/{id}/ack` — acknowledge

Request:
```json
{ "responder": "NDRF Team 4", "message": "Boat dispatched, ETA 20 min" }
```
Response `201`: the ACK object (section 2).
- If the status is `open`, it becomes `acknowledged`. A `dispatched` or `resolved` SOS keeps its status, because status never moves backwards.
- `404` if the SOS is unknown. `422` if `message` > 140 chars or a field is empty.
- The ACK reaches the mesh on the next `/sync` from any gateway.

### `PATCH /sos/{id}/status` — status change

Request:
```json
{ "status": "dispatched" }
```
Response `200`: the updated SOS (list-item shape).
- Lifecycle: `open → acknowledged → dispatched → resolved`. **Any forward move is allowed, skips included.** Moving backwards or setting the same status gives `409`:
  ```json
  { "detail": "cannot change status from dispatched to acknowledged" }
  ```
- `404` if the SOS is unknown. `422` if the status value is invalid.

### `GET /stats`

Counts cover `type = SOS` only.
```json
{
  "total": 30,
  "by_status": { "open": 24, "acknowledged": 3, "dispatched": 2, "resolved": 1 },
  "by_urgency": { "0": 5, "1": 9, "2": 16 },
  "total_people_affected": 87,
  "avg_hop_count": 3.23,
  "total_sightings": 45,
  "total_acks": 3,
  "incidents": 4,
  "verified": 21
}
```
`avg_hop_count` uses the first-arrival `hop_count`. `total_sightings` and `total_acks` count across all messages. `incidents` = incidents with 2+ reports; `verified` = SOS with `signature_status = verified`.

### `WS /ws` — live feed (dashboard)

`ws://<host>/api/v1/ws?token=<operator token>` (`wss://` behind TLS). Without a valid token the handshake is refused (close code 4401). Server → client JSON events. Anything the client sends is ignored.

| event | payload | sent when |
|---|---|---|
| `hello` | `{"type":"hello","server_time":ms}` | Right after connecting. The subscription is already active, so **fetch full state via REST after `hello`** and no change can slip between the fetch and the feed. |
| `sos.upsert` | `{"type":"sos.upsert","items":[SosOut, ...]}` | A message was created or changed: new SOS, new sighting, ACK, or status change. One event per `/sync` batch. An identical retry sends nothing. |
| `ack.created` | `{"type":"ack.created","item":ACK}` | `POST /sos/{id}/ack` succeeded. It is followed by a `sos.upsert` for that SOS. |
| `stats` | `{"type":"stats","item":StatsOut}` | After every change (same shape as `GET /stats`). |
| `teams` | `{"type":"teams","items":[TeamOut, ...]}` | A team was added or edited (v1.4). Sending a team arrives as `sos.upsert` (the report's `team`). |
| `ping` | `{"type":"ping"}` | Every 25 s when the feed is idle. If a client hears nothing for about 60 s, it should reconnect. |
| `resync` | `{"type":"resync"}` | The client fell more than 1000 events behind. Its backlog was dropped, so it must refetch full state. |
| `reset` | `{"type":"reset"}` | Demo reset deleted all data. Clear local state. |
| `demo.step` / `demo.done` | `{"type":"demo.step","scenario":"story","step":3,"total":9,"title":...,"text":...}` | Demo scenario progress (section 8). Ignore if you don't show a demo overlay. |

Client rules:
- Merge items by `id` and **keep the one with the larger `updated_at`**. This makes it safe for REST responses and live events to arrive in any order.
- On disconnect, reconnect with backoff and wait for `hello`, then refetch.
- The feed is in-process. Run the server as a **single worker**.

### `GET /health`
```json
{ "status": "ok", "server_time": 1765527100000 }
```
Phones can use `server_time` to estimate their clock offset.

### `GET /server-key`
```json
{ "algorithm": "ECDSA_P256_SHA256", "public_key": "MFkwEwYHKoZIzj0CAQYIKoZI...", "encryption_key": "MFkwEwYHKoZIzj0CAQYIKoZI..." }
```
`encryption_key` (v1.3) is a separate P-256 key that phones seal `lat`/`lng`/`note` to (section 10). It can be built into the app with `-PserverEncKey=...`.
The control room's public key. A phone saves it on every gateway sync (it can also be built into the app with `-PserverKey=...`). A phone that holds the key drops any ACK that wasn't signed with it, so nobody in the mesh can fake "help is coming". A phone that has never been online and has no built-in key shows ACKs as *unverified*. The key is deliberately **not** passed phone to phone, because a key received from a stranger proves nothing. It is stable while `SERVER_KEY_SEED` (or the key file) stays the same.

### Incidents
Reports close together are grouped into an **incident** (section 7).

| endpoint | what it does |
|---|---|
| `GET /incidents?min_reports=2` | Incidents with at least `min_reports` reports that are not fully resolved, most recent first. |
| `GET /incidents/{id}` | One incident (`404` if unknown). |
| `POST /incidents/{id}/ack` | Body like `POST /sos/{id}/ack`. Creates **one ACK per unresolved report** in the incident, so each phone hears back. `201` with the list of ACKs. |
| `PATCH /incidents/{id}/status` | Body `{"status": "dispatched"}`. Moves every report forward to that status; reports already there or past it are left alone. `409` if nothing changed. |

```json
{
  "id": 7, "lat": 12.93522, "lng": 77.62449, "report_count": 3,
  "people_reported": 7, "max_urgency": 0, "needs": ["MEDICAL", "TRAPPED"],
  "status": "open", "status_counts": {"open": 2, "acknowledged": 1},
  "first_report_at": 1765526400000, "last_report_at": 1765526700000,
  "triage_score": 89, "sos_ids": ["3f1c2a9e-...", "..."]
}
```

---

## 4. Errors
- `422`: request body or query failed validation (FastAPI's standard `{"detail": [...]}` shape). For `/sync` this happens only if the *envelope* is malformed. Bad individual messages go in `rejected` instead.
- `401`: no or invalid operator token. `403`: the operator's role is too low for this action.
- `404`: unknown SOS id. `409`: invalid status transition. `413`: more than 500 messages in one `/sync`.

## 5. Changelog
- **v1.4**: operator accounts with roles (viewer / dispatcher / admin). `POST /auth/login` now takes `username` instead of `name` and returns `username`, `name`, `role`. New `POST /auth/password`, `/operators` (admin), `GET /audit` (admin). `GET /sos/{id}` gains `history` (audit entries). Rescue teams (section 12): `/teams`, `POST /sos/{id}/assign`, `POST /incidents/{id}/assign`, `team` + `assigned_at` on every SOS, the `teams` live event. ACK, status and demo actions need `dispatcher` (`403` otherwise), `POST /demo/reset` needs `admin` and keeps accounts, teams and the audit log. The phone-facing endpoints are unchanged.
- **v1.3**: operator login (`POST /auth/login`, `GET /auth/me`, bearer token on control-room endpoints and `?token=` on `WS /ws`), optional `sealed` field on mesh messages, `encryption_key` on `GET /server-key`, SMS fallback webhook `POST /sms/inbound`. Phones built for v1.2 keep working unchanged.
- **v1.2 (Phases 3 + 4)**: signatures are now verified (`signature_status`), ACKs carry a server `signature`, new `GET /server-key`, incidents (`incident_id`, `incident_size`, `/incidents`), triage (`triage_score`, `triage_reasons`, `sort=triage`), stats `incidents` and `verified`, demo endpoints and the `reset` / `demo.*` live events. All additions are backwards compatible.
- **v1.1 (Phase 2)**: added the `WS /ws` live feed. The REST API is unchanged.
- **v1 (Phase 1)**: initial contract. Additions to the original draft: `ref_id` (STATUS), `updated_at`, `rejected[].detail`, `type` filter on `GET /sos`, the half-open ACK window, and sighting dedupe by (gateway, relay_path).

## 6. Signing

Algorithm: **ECDSA P-256 with SHA-256**. Keys are base64 X.509 DER (`SubjectPublicKeyInfo`); signatures are base64 DER. Android signs with a key kept in the Android Keystore.

**Canonical bytes**: each field is converted to a string and written as a netstring, `<utf-8 byte length>:<value>,`, concatenated. No separators can be confused, and JSON formatting doesn't matter.

SOS / STATUS fields, in this order (relay fields `hop_count`, `relay_path` are **not** signed, because relays change them):
```
"crisisnet-sos-v1", id, type, ref_id or "", origin_device_id,
round(lat * 1e6), round(lng * 1e6), urgency or "", sorted(needs) joined with ",",
people_count, note or "", created_at, expires_at
```
ACK fields: `"crisisnet-ack-v1", id, ack_for, responder, message, created_at, expires_at`.

Test vector (both `backend/tests/test_signing.py` and the Android `SigningTest` assert it):
```
16:crisisnet-sos-v1,36:3f1c2a9e-8d4b-4c1e-9a7f-2b6d5e8c1a0f,3:SOS,0:,8:phone-a1,8:12971600,8:77594600,1:0,15:MEDICAL,TRAPPED,1:3,21:Help | ünïcode 🌊,13:1765526400000,13:1765612800000,
```

`signature_status` on each stored message:

| value | meaning |
|---|---|
| `verified` | Signature is valid, and the key matches the one first seen for this `origin_device_id`. |
| `unsigned` | No signature sent (older or simulated phones). |
| `invalid` | Signature doesn't match the content: it was altered on the way. |
| `key_mismatch` | Valid signature, but a **different key** than this device used before (possible impersonation). |

Bad signatures are **flagged, never dropped**: in a disaster, a possibly-real SOS is still shown, with a warning. Device keys are pinned on first use (trust on first use). Phones drop ACKs whose signature doesn't match the server key they hold.

## 7. Incidents and triage

**Incidents.** When a new SOS arrives, the server looks for an active incident within **150 m** (`INCIDENT_RADIUS_M`) whose last report was within **2 h** (`INCIDENT_WINDOW_MS`) and which still has an unresolved report. The nearest one wins; otherwise a new incident starts. The incident centre is the running average of its reports. `incident_size` on an SOS is the number of reports in its incident.

**Triage score (0–100)**, computed when read, so the waiting-time part keeps growing. `triage_reasons` lists each part:

| part | points |
|---|---|
| Urgency | critical 50, high 30, medium 15 |
| Needs (max 25) | TRAPPED 15, MEDICAL 15, EVACUATION 8, FOOD_WATER 5, SHELTER 4, OTHER 2 |
| People | +3 per person beyond the first (max 15) |
| Waiting (only while `open`) | +1 per 10 min since `created_at` (max 10) |
| Several reports from the same spot | +4 per extra report in the incident (max 10) |

## 8. Demo mode (`DEMO_MODE=true`)

Scripted scenarios that go through the **real** `/sync` code path, so everything on the dashboard is genuine. Off by default (`DEMO_MODE=false`). The actions need a `dispatcher` token (`401` / `403`) and return `404` when demo mode is off.

| endpoint | what it does |
|---|---|
| `GET /demo` | `{"enabled": true, "running": "story" \| "flood" \| null}` |
| `POST /demo/story?pace=1` | The Asha → Ravi → Meera story in 9 steps: SOS hops across offline phones, reaches a gateway, the control room ACKs (waits ~12 s for the presenter, else auto-ACKs), the ACK travels back. `pace` 0 = instant. |
| `POST /demo/flood?count=40&duration_s=60` | Many SOS trickle in through several gateways, with duplicates, incidents, STATUS updates and one tampered message. |
| `POST /demo/stop` | Stops the running scenario. |
| `POST /demo/reset` | Admin only. Stops the scenario and **deletes all mesh data** (accounts, teams and the audit log are kept). With demo mode on, the server also creates 5 sample teams at startup if there are none. Sends the `reset` live event. |

## 9. Operator accounts, roles and the audit log (v1.4)

**Login.** `POST /auth/login` with `{"username": "priya", "password": "..."}` returns `{"token": "...", "username": "priya", "name": "Priya Nair", "role": "dispatcher", "expires_at": 1765..}`, or `401` (wrong username or password, or a disabled account); `429` after 10 failures from one client in 5 minutes. Usernames are case-insensitive. `GET /auth/me` returns `{"username", "name", "role"}`. `POST /auth/password` with `{"current_password", "new_password"}` (min 8 chars) changes your own password, signs out your other sessions and returns a fresh login response; `400` if the current password is wrong.

**First start.** If there are no accounts, the server creates `admin` (role admin) with `OPERATOR_PASSWORD`, or a random password printed in the server log.

**Tokens.** HMAC-signed `<username_b64>.<token_version>.<expires_ms>.<mac>`, valid `TOKEN_TTL_HOURS` (default 12). The account is re-read on every request, so a role change applies at once; disabling an account or resetting its password bumps `token_version` and signs it out everywhere.

| role | can |
|---|---|
| `viewer` | read SOS, incidents, stats, the live feed |
| `dispatcher` | + ACK, change status (one report or an incident), run demo scenarios |
| `admin` | + manage accounts, read the audit log, reset demo data |

**Accounts (admin).** `GET /operators` → list of `{username, name, role, active, created_at, last_login_at}`. `POST /operators` with `{username, name, role, password}` → `201` (`409` if the username is taken; usernames match `^[A-Za-z0-9._-]{2,64}$`). `PATCH /operators/{username}` with any of `{name, role, active, password}`. `409` if the change would leave no active admin.

**Audit log (admin).** `GET /audit?action=&actor=&target_type=&target_id=&limit=50&offset=0` → `{items, total}`, newest first. `action` is a prefix (`sos.` matches `sos.ack` and `sos.status`). Each item: `{id, at, actor, actor_name, actor_role, action, target_type, target_id, detail}`. Actions: `sos.ack`, `sos.status`, `sos.assign`, `sos.unassign`, `incident.ack`, `incident.status`, `incident.assign`, `incident.unassign`, `team.create`, `team.update`, `operator.create`, `operator.update`, `operator.password`, `auth.login`, `auth.login_failed`, `demo.story`, `demo.flood`, `demo.stop`, `demo.reset`. Entries are written in the same transaction as the action and are never edited.

`GET /sos/{id}` includes `history`: the audit entries for that report and its incident, oldest first.

## 10. Sealed fields (location + note encryption)

ECIES on P-256, identical on Android (`security/Sealer.kt`) and server (`app/security.py`):
```
blob      = base64( 0x01 | ephemeral public point, uncompressed (65 bytes) | nonce (12 bytes) | AES-256-GCM ciphertext + 16-byte tag )
key       = HKDF-SHA256(ikm = ECDH shared secret (x coordinate), salt = the 65-byte ephemeral point, info = "crisisnet-seal-v1", length 32)
AAD       = the message id (UTF-8), so a blob can't be moved onto another message
plaintext = JSON {"lat": 12.9716, "lng": 77.5946, "note": "..." }
```
The origin phone keeps its own message in plain text and seals it each time it sends it (once it knows `encryption_key`). Relays forward the sealed copy unchanged. `backend/tests/fixtures/android_sealed_message.json` is a blob made by the Android code (`SealerTest`), checked by `test_sealed.py`.

## 11. SMS fallback

`POST /sms/inbound?key=<SMS_WEBHOOK_KEY>` (`404` if the key isn't configured, `403` if wrong). Accepts Twilio's form post (`Body` field; replies with TwiML) or JSON from an SMS-gateway phone app (replies `{"ok": bool, "reply": "..."}`). The text is read from `body`, `text` or `message`, also inside `payload` (`{"event": "sms:received", "payload": {"message": ...}}`), so "SMS to URL Forwarder" and "SMS Gateway for Android" work unchanged. Texts that aren't a CrisisNet SOS (OTPs, chat) get `ok: false` and nothing is stored. The body is one SOS:
```
CN1|<id>|<origin_device_id>|<lat_e6>|<lng_e6>|<accuracy_m>|<urgency>|<needs>|<people>|<created_at>|<expires_at>|<signature>|<note>
```
`needs` = letters `M T F E S O` (MEDICAL, TRAPPED, FOOD_WATER, EVACUATION, SHELTER, OTHER); coordinates are integer micro-degrees. The note is last and may contain `|`. It is stored through the normal `/sync` rules with gateway `sms-gateway` and relay path `[origin, "sms-gateway"]`, so the same SOS arriving by SMS and by the mesh is stored once. The SMS has no room for the public key: the signature is checked against the key the device used before (pinned on first use); from an unknown device it counts as `unsigned`.

## 12. Rescue teams (v1.4)

A team is a unit the control room can send: a boat crew, medics, a search team. Teams are never deleted; an off-duty team (`active: false`) keeps the reports it has but cannot be sent to new ones.

| endpoint | who | what |
|---|---|---|
| `GET /teams` | any operator | Every team, on duty first, then by name: `{id, name, kind, contact, active, created_at, updated_at, assigned, people, sos_ids}`. `assigned` / `people` / `sos_ids` are its **unresolved** reports. |
| `POST /teams` | admin | `{name (1–64), kind, contact? (≤64)}` → `201`. `409` if the name is taken (ignoring case). |
| `PATCH /teams/{id}` | admin | Any of `{name, kind, contact, active}`. `contact: ""` clears it. |
| `POST /sos/{id}/assign` | dispatcher | `{team_id, message?}` → SosOut. `team_id: null` takes the team off. |
| `POST /incidents/{id}/assign` | dispatcher | Same body; applies to every unresolved report at the site → IncidentOut. |

`kind` is one of `BOAT`, `MEDICAL`, `SEARCH`, `FIRE`, `SUPPLIES`, `OTHER`.

Sending a team:
- sets the report's `team` and `assigned_at` (one team per report; sending another replaces it),
- moves the report forward to `dispatched` (never backwards; taking the team off leaves the status alone),
- with `message`, also creates a signed ACK with `responder` = the team's name, so the person's phone shows e.g. "Boat Alpha: Boat Alpha is on the way to you." after the next gateway sync,
- is logged (`sos.assign` / `incident.assign` with the team and the message).

`409` when the team is off duty, the report is resolved or is a STATUS update, the same team is already on it (and no `message` was given), or there is no team to take off. `404` for an unknown report, site or team.

