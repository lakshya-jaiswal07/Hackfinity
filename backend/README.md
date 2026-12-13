# CrisisNet backend

FastAPI + SQLAlchemy 2.0 backend that receives store-and-forward SOS batches from mesh gateways and sends ACKs back. The API contract is in [../docs/API_CONTRACT.md](../docs/API_CONTRACT.md).

## Setup (Windows, plain venv)
```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # optional; defaults work without it
```

## Run
```powershell
uvicorn app.main:app --reload --port 8000
```
- **Dashboard: http://127.0.0.1:8000/** (redirects to `/dashboard/`, a live map that needs internet for tiles and Leaflet)
- Swagger UI: http://127.0.0.1:8000/docs
- Live feed: `ws://127.0.0.1:8000/api/v1/ws`. Run with **one worker**, because the feed is in-process.
- The DB defaults to SQLite (`backend/crisisnet.db`). Tables are created on startup.
- For PostgreSQL, set `DATABASE_URL=postgresql://user:pass@host:5432/crisisnet` (the driver `psycopg` is in requirements; `postgres://` URLs are accepted too).
- **Upgrading from an older version?** There is no Alembic yet and `create_all` doesn't add columns, so delete `crisisnet.db` (or run `python scripts/seed.py --reset`) after pulling schema changes.

## Settings (env or `.env`)
| name | default | meaning |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./crisisnet.db` | SQLite or Postgres |
| `SERVER_KEY_SEED` | – | Any secret string. Makes the ACK signing key stable across restarts and redeploys. Without it, a key is saved to `server_key.pem` on first start. |
| `DEMO_MODE` | `true` | Enables `/api/v1/demo/*` (scenario player and **reset**). Set `false` for real use. |
| `OPERATOR_PASSWORD` | – | Password of the first account, `admin`, created when no accounts exist (empty = random, printed in the log). Add more people in the dashboard (account menu → Team). |
| `AUTH_SECRET`, `TOKEN_TTL_HOURS` | random, 12 | Token signing secret (set it so logins survive restarts) and token lifetime |
| `INCIDENT_RADIUS_M` / `INCIDENT_WINDOW_MS` | 150 / 2 h | How close reports must be to merge into one incident |
| `ACK_TTL_HOURS`, `FUTURE_SKEW_MS`, `MAX_BATCH` | 24, 5 min, 500 | Sync rules |
| `CORS_ORIGINS`, `DASHBOARD_DIR` | – | Other front-end hosts; custom dashboard folder |

## Test
```powershell
pytest
```
Each test runs against a fresh in-memory SQLite DB with a frozen clock (`tests/conftest.py`).

## Simulate mesh traffic
The server must be running.
```powershell
python scripts/simulate_mesh.py --count 60 --gateways 4 --duplicate-rate 0.3
python scripts/simulate_mesh.py --count 100 --interval 3 --batch-size 5      # trickle in for a live demo
python scripts/simulate_mesh.py --invalid-rate 0.1                           # include some bad messages
```
Flags: `--count --center-lat --center-lng --radius-km --gateways --duplicate-rate --interval --batch-size --invalid-rate --signed-rate --seed --base-url`.

## Demo mode (best for presenting)
Open the dashboard and click **▶ Demo**:
- **Story**: Asha's SOS hops Asha → Ravi → Meera (all offline), reaches a gateway, appears on the map. The overlay asks *you* to send the ACK (the form is pre-filled); after ~12 s it auto-sends. Then the ACK travels back and Asha's phone shows "Help is coming ✓ Signed by the control room".
- **Flood**: 40 SOS over 60 s from several gateways: duplicates, incidents, STATUS updates and one tampered message (shows "⚠ Signature invalid").
- **Reset**: deletes everything.

The same with curl: `curl -X POST "http://127.0.0.1:8000/api/v1/demo/story?pace=1"`.

## Live demo with the simulator
1. `python scripts/seed.py --count 40 --reset` (optional: a pre-populated map)
2. `uvicorn app.main:app --port 8000`, then open http://127.0.0.1:8000/
3. `python scripts/simulate_mesh.py --count 80 --interval 3 --batch-size 4 --gateways 4 --duplicate-rate 0.3`
4. Click a pin and send an ACK. The simulator's next batch prints `<- ACK for …` (the ACK going back into the mesh).

## Deploy
See the root [README](../README.md#deploy): Docker image (`Dockerfile` at the repo root), Render blueprint (`render.yaml`, with Postgres), or a Cloudflare quick tunnel from your laptop.

## Seed demo data
No server is needed; this writes straight to `DATABASE_URL`.
```powershell
python scripts/seed.py --count 50 --reset
```

## Layout
```
app/
  main.py          app factory, routers, create_all on startup
  config.py        settings from env (.env)
  db.py            engine, session, Base
  clock.py         now_ms() dependency (overridden in tests)
  models.py        SosMessage, Sighting, Ack, Incident, Device
  schemas.py       Pydantic wire contract
  security.py      canonical bytes, ECDSA sign/verify, server key
  live.py          in-process pub/sub hub for the WebSocket feed
  routers/         thin HTTP layer: sync, sos, incidents, stats, health (+server-key), live, demo
  services/        business logic: sync_service, ack_service, sos_service, stats_service,
                   incident_service (grouping), triage_service (score), events (live feed)
  demo/            generator.py (fake signed phones/messages), scenarios.py (story, flood, reset)
tests/             pytest suite (+ fixtures/android_signed_message.json, signed by the Android code)
scripts/           simulate_mesh.py, seed.py
```
