# CrisisNet

A hackathon project. During floods and earthquakes, Android phones form an offline mesh (BLE / Wi-Fi Direct via Google Nearby Connections) and relay SOS messages phone to phone (store-and-forward). When any phone regains internet, it becomes a **gateway** and uploads every message it carries to the backend in one batch (`POST /api/v1/sync`). A rescue control room sees the SOSes and sends **ACKs**, which travel back into the mesh through the next gateway sync.

## Repo layout
- `backend/`: FastAPI + SQLAlchemy 2.0 + Pydantic v2 (Python 3.11+, plain venv + requirements.txt). See `backend/README.md`.
- `dashboard/`: control-room web UI. Plain HTML/CSS/ES modules with no build step. Leaflet 1.9.4 comes from unpkg with SRI. FastAPI serves it at `/dashboard/`. `/` redirects to the public page `dashboard/story/` (black-and-white stick-figure story in one full-screen frame that advances as you scroll, no login), which links to the control room.
- `android/`: Kotlin + Jetpack Compose app (minSdk 26, targetSdk 36). Room, WorkManager, Nearby Connections (P2P_CLUSTER), OkHttp, kotlinx-serialization, Android Keystore signing. Package `com.crisisnet.app`: `model/` (wire types), `mesh/` (MeshRules, Frames, MeshManager, MeshService), `data/` (Room, Settings, MeshRepository), `sync/` (Api, Gateway, SyncWorker), `security/`, `map/` (MapLibre offline areas, Geo), `ui/` (tabs SOS · Map · Mesh · Settings). Demo chain mode (`mesh/ChainRules.kt`, Settings → Demo chain position): the position rides in the Nearby endpoint name as `<deviceId>~<n>` and phones only connect to positions ±1, so phones side by side still hop in a line; Off = normal mesh. Map tiles: OpenFreeMap dark style (no key). APK is ARM-only by default; `-Pemulator=true` adds x86_64.
- `Dockerfile`, `render.yaml` (repo root): deployment (one container: API + dashboard; Render blueprint with Postgres).
- `docs/API_CONTRACT.md`: **the source of truth for the wire format.** The Android app mirrors it exactly. Update it in the same change as any schema change.

## Run / test (from `backend/`)
```powershell
python -m venv .venv; .venv\Scripts\activate; pip install -r requirements.txt
uvicorn app.main:app --reload              # dashboard http://127.0.0.1:8000/ · API docs /docs
pytest                                     # in-memory SQLite, frozen clock
python scripts/simulate_mesh.py --count 60 --gateways 4 --duplicate-rate 0.3
python scripts/seed.py --count 50 --reset  # demo data, no server needed
```
No Alembic: after a schema change, delete `crisisnet.db` (or `seed.py --reset`).

Android (from `android/`; Gradle 8.14 needs JDK 17–21, so use Android Studio's JBR, not a newer system JDK):
```bash
JAVA_HOME="/c/Program Files/Android/Android Studio/jbr" ./gradlew testDebugUnitTest assembleDebug [-PserverUrl=http://<host>:8000]
```
The unit tests share the signing test vector with `backend/tests/test_signing.py`; `SigningTest` writes `app/build/android_signed_message.json` and `SealerTest` writes `app/build/android_sealed_message.json`, which are copied to `backend/tests/fixtures/` (cross-language checks).
Config comes from env or `backend/.env`: `DATABASE_URL` (default SQLite, Postgres-ready), `SERVER_KEY_SEED`, `DEMO_MODE` (default off), `OPERATOR_PASSWORD`, `AUTH_SECRET`, `TOKEN_TTL_HOURS`, `SMS_WEBHOOK_KEY`, `INCIDENT_RADIUS_M`, `INCIDENT_WINDOW_MS`, `ACK_TTL_HOURS`, `FUTURE_SKEW_MS`, `MAX_BATCH`.

## Message contract (summary; the full version is in docs/API_CONTRACT.md)
- Mesh message: `id` (UUID from the origin phone, the global dedup key), `type` SOS|STATUS, `ref_id?` (STATUS → SOS), `origin_device_id`, `lat`, `lng`, `accuracy_m`, `urgency` 0/1/2 (required for SOS), `needs[]` (MEDICAL, TRAPPED, FOOD_WATER, EVACUATION, SHELTER, OTHER; ≥1 for SOS), `people_count` ≥1, `note?` ≤200, `created_at`, `expires_at` (epoch ms), `hop_count`, `max_hops`=10, `relay_path[]` (origin first; each device appends itself on receipt), `signature?`, `public_key?` (ECDSA P-256, netstring canonical bytes; verified on sync → `signature_status`, device keys pinned on first use; bad signatures flagged, never dropped).
- ACK (server-only): `id`, `type`="ACK", `ack_for`, `responder`, `message` ≤140, `created_at`, `expires_at`, `signature` (server key, public at `GET /server-key`).
- `/sync` rules: each message is validated alone (`rejected` reasons: invalid | expired | future_dated, where future means more than 5 min ahead). A known id is never overwritten. A sighting is added only for a new (gateway, relay_path), so re-posting is fully idempotent. The response has `accepted`, `duplicates`, `rejected`, `acks`, `server_time`.
- ACK cursor: the gateway sends the previous `server_time` as `last_ack_sync`, and the server returns ACKs with `last_ack_sync <= created_at < server_time` that haven't expired. All gateways get all live ACKs.
- Status: open → acknowledged → dispatched → resolved. Forward skips are allowed; backwards or same gives 409. An ACK moves `open` to `acknowledged` and never moves status backwards.
- `GET /sos` `since` filters on `first_received_at` (server receive time). The default is `type=SOS`.

## Code conventions
- Routers are thin. Logic lives in `app/services/*`, with docstrings.
- Auth (`app/auth.py`): operator accounts with roles viewer < dispatcher < admin; use `require_operator` / `require_dispatcher` / `require_admin`. Every control-room action takes `actor` and calls `audit_service.record` before its commit (same transaction). Accounts live in `operator_service` (the last active admin is protected). Rescue teams live in `team_service` (`Team` + `Assignment` tables; sending a team = assignment + forward to dispatched + optional ACK from the team).
- Type hints everywhere. SQLAlchemy uses the `Mapped[]` style. Timestamps are epoch ms in `BigInteger` columns. Lists use the portable `JSON` type, so SQL stays portable between SQLite and Postgres.
- Time comes from the `app.clock.now_ms` dependency. Never call `time.time()` in services; tests override the clock.
- No Alembic yet (`create_all` on startup). Add Alembic before the schema has to change on a deployed DB.
- Live feed: routers call `app/services/events.py` after a successful change, which publishes to `app/live.py:hub`. `hub.publish` is thread-safe, because sync routers run in a threadpool. Each subscriber has a queue on its own loop. It is single-process only, so use one uvicorn worker.
- Dashboard (`dashboard/js/`): `api.js` (REST, `?api=` override), `live.js` (WS + reconnect + watchdog), `map.js` (Leaflet pins; Esri dark-gray tiles, which need no key, since CARTO now requires one), `app.js` (state, list, detail, actions, send-a-team, toasts), `teams.js` (Teams board), `admin.js` (account menu, Accounts, activity log), `format.js` (`esc()`: **all mesh text is untrusted, so always escape before innerHTML**).
- Client state merges items by `id`, keeping the larger `updated_at`. After the WS `hello`, the client refetches via REST.

## Roadmap (do not start a new phase without the user's go-ahead)
1. **Phase 1, backend core**: ✅ done (sync, SOS list/detail/ack/status, stats, simulator, tests).
2. **Phase 2, dashboard + realtime**: ✅ done (WebSocket feed, Leaflet map with urgency/status pins, Acknowledge/Dispatch/Resolve, toasts, filters, deep links `#sos=<id>`).
3. **Phase 3, Android app**: ✅ done (Nearby mesh with inventory gossip, Room store-and-forward, WorkManager gateway sync, SOS/Mesh/Settings screens, "Help is coming" ACK card).
4. **Phase 4**: ✅ done (incidents within 150 m / 2 h, triage score 0–100 with reasons, ECDSA signing both ways, demo mode, Dockerfile + render.yaml).
5. **Post-review hardening**: ✅ done (operator login on all control-room endpoints + WS, sealed lat/lng/note, SMS fallback webhook + phone sender, share-the-APK button, Hindi UI). Contract v1.3.
6. **Accounts + offline maps + rescue teams**: ✅ done (operator accounts with roles, Accounts panel, audit log + per-report Activity; phone Map tab with saved offline areas; rescue teams with the Teams board and send-a-team from a report or site). Contract v1.4.
Real SMS route: see `docs/SMS_SETUP.md` (gateway phone or Twilio).
Next ideas (not started; ask first): Alembic migrations, a shared broker for multi-worker live feed.
