# CrisisNet

**SOS that works when the mobile network is down.**

▶ **Demo video (4 min):** [youtu.be/sTiTT9Lsn5g](https://youtu.be/sTiTT9Lsn5g): the control-room website and the Android app, end to end.

During a flood or an earthquake the cell towers fail first. CrisisNet turns ordinary Android phones into an offline mesh:

1. Asha has no signal. She taps **SEND SOS**: urgency, needs, number of people, GPS.
2. Her phone passes the SOS to any phone nearby over Bluetooth / Wi-Fi (no internet, no SIM). That phone passes it on, and so on.
3. As soon as **any** phone carrying it gets internet, it becomes a **gateway** and uploads everything it carries.
4. The rescue **control room** sees the SOS on a live map, ranked by priority, and replies "Boat on the way".
5. The reply travels back the same way, and Asha's phone shows **Help is coming ✓ Signed by the control room**.

```
 Asha (offline) ──BLE/Wi-Fi──▶ Ravi (offline) ──▶ Meera (has internet = gateway) ──HTTPS──▶ Server ──WebSocket──▶ Dashboard
      ▲                                                                                     │
      └──────────── ACK "Help is coming" goes back through the next gateway sync ◀──────────┘
```

| part | folder | tech |
|---|---|---|
| Android app | [android/](android/) | Kotlin, Jetpack Compose, Google Nearby Connections (BLE + Wi-Fi Direct), Room, WorkManager, Android Keystore |
| Server | [backend/](backend/) | Python, FastAPI, SQLAlchemy (SQLite or Postgres), WebSocket |
| Control-room dashboard | [dashboard/](dashboard/) | Plain HTML/JS + Leaflet map, served by the server |
| Wire format | [docs/API_CONTRACT.md](docs/API_CONTRACT.md) | The one contract both sides follow |

---

## Features

**On the phone**
- **SOS screen**: urgency (critical / high / medium), needs (medical, trapped, food & water, evacuation, shelter, other), people count, short note, GPS. Works fully offline.
- **Mesh**: the phone advertises and discovers nearby CrisisNet phones and connects automatically. On connect, the two phones compare lists of message ids and send each other only what the other is missing (gossip). New messages are pushed on to every other neighbour straight away.
- **Store and forward**: every message is saved in a local database (Room) and carried until it expires (24 h), even across app restarts. A foreground service keeps the mesh running with the screen off.
- **Gateway**: whenever the phone has internet, it uploads everything it carries (WorkManager; runs on connectivity changes, when something new arrives, and every 15 min). It then downloads ACKs and the control-room key.
- **Delivery receipts**: once the server has a message, the phones that hear about it mark it "Delivered" and stop uploading it, and the news spreads back through the mesh.
- **"Help is coming"**: an ACK meant for this phone shows as a big green card and a notification. "I'm safe now" sends a STATUS update back.
- **Signing**: each SOS is signed with a key kept in the Android Keystore. ACKs signed with a different key than the control room's are dropped, so a fake "help is coming" can't spread.
- **Mesh screen**: who is nearby, what this phone carries, the gateway state, a live activity log, and **Sync now**. **Settings**: server URL, mesh on/off, **relay-only mode** (makes a phone act offline, for demos), and a **demo chain position** (see below).

- **Encrypted location**: once the phone has been online once, its SOS location and note are encrypted for the control room. Phones relaying it see 🔒 instead of where the person is.
- **SMS fallback**: no data but a text can get out? The SOS is also sent as one compact SMS to the control room's number (Settings → SMS fallback, or `-PsmsNumber=+91...`). An "Also send by SMS" button works too, even without the SMS permission.
- **Share the app offline**: Mesh → *Share the app* sends the APK to a phone next to you over Quick Share / Bluetooth, no internet or Play Store needed.
- **Map tab**: every SOS the phone carries on a dark street map, with your own position. Tap a pin for who needs what, how far away it is and in which direction. 🔒 sealed reports are counted but not placed.
- **Offline maps**: *Save this area* downloads the streets you are looking at (up to ~40 km across, usually 5–30 MB) while there is internet, so the map still works in a flood with no network. Saved areas are listed with their size and can be deleted.
- **Hindi**: the whole app is in English and Hindi, with icons on every need. Switch in Settings → Language (Android 13+) or via the phone's language.

**On the server**
- **`POST /sync`**: one batch upload per gateway. Each message is checked on its own: a bad one is rejected with a reason and the rest still go in. The same SOS arriving through 5 phones is stored once, and each new route is recorded as a *sighting*. Re-sending a batch changes nothing.
- **ACKs back into the mesh**: every gateway gets all live ACKs since its last sync. A cursor based on server time means no gaps and no repeats.
- **Incidents**: reports within 150 m of each other (within 2 h) are grouped. The dashboard shows a circle, and one click can ACK, dispatch or resolve everyone there.
- **Triage score 0–100** with readable reasons, e.g. `Critical +50 · Trapped +15 · Medical +15 · 3 people +6 · waiting 40 min +4`. The list can sort by it.
- **Signature check**: every SOS is shown as ✓ Verified sender, Unsigned, ⚠ Signature invalid (changed on the way) or ⚠ Device key changed. Bad signatures are flagged but never dropped, because a real SOS must never be lost.
- **Status flow**: open → acknowledged → dispatched → resolved (forward only).

- **Operator accounts with roles**: everything except the phones' endpoints needs a login. *Viewer* can watch, *dispatcher* can reply and change status, *admin* can also add people, reset passwords and disable accounts. Without a login nobody can read victims' locations, send a fake "help is coming", or wipe the data.
- **Rescue teams**: the boats, medics and search teams the control room can send. Sending one marks the report dispatched and (optionally) tells the person *"Boat Alpha is on the way to you"*, signed, through the mesh. One click can send a team to a whole site. A team's workload is its reports that are not resolved yet.
- **Audit log**: every reply, status change, login and demo action is recorded with who did it and when. It is shown per report and in the admin's *Activity log*.
- **SMS webhook**: `POST /api/v1/sms/inbound?key=...` takes Twilio's webhook (or JSON from any SMS-gateway app) and stores the SOS through the normal sync rules.

**On the dashboard**
- Live map with pins coloured by urgency, a list ranked by triage, KPIs, and filters. Updates arrive over WebSocket without refreshing.
- Detail panel: route the message took (each hop), every sighting, triage breakdown, signature, other reports at the same spot, and updates from the same person.
- Actions: Acknowledge (with message), Dispatch, Resolve, for one report or the whole incident. The detail panel shows an *Activity* timeline of who did what.
- **Teams**: in a report, *Rescue team* suggests a team that fits the needs (trapped → search & rescue, medical → medics, evacuation → boat), least busy first. The **Teams** board (top bar) shows who is free and what each team is on; admins add teams and put them on or off duty. The queue can filter by team or "No team yet", and pins with a team on the way get a small blue flag.
- Account menu (top right): change your password; admins also get **Team** (add operators, change roles, reset passwords, disable) and **Activity log** (filter by action or person, jump to the report).
- **▶ Demo** menu for presentations (see below).

---

## Run it locally

**Server + dashboard** (Python 3.11+):
```powershell
cd backend
python -m venv .venv; .venv\Scripts\activate; pip install -r requirements.txt
$env:OPERATOR_PASSWORD="choose-one"; $env:DEMO_MODE="true"   # optional; without a password one is printed in the log
uvicorn app.main:app --port 8000
```
Open **http://127.0.0.1:8000/** and log in as **`admin`** with the operator password, then add your colleagues under the account menu → *Accounts*, and your rescue units under **Teams** (demo mode starts with 5 sample teams). Tests: `pytest`. If you ran an older version before, delete `backend/crisisnet.db` first (the schema changed).

**Android app** (Android Studio, or the command line):
```bash
cd android
# Gradle needs JDK 17–21; Android Studio's bundled JBR works:
JAVA_HOME="/c/Program Files/Android/Android Studio/jbr" ./gradlew assembleDebug -PserverUrl=http://<your-laptop-ip>:8000
adb install -r app/build/outputs/apk/debug/app-debug.apk
```
- Emulator: the default URL `http://10.0.2.2:8000` already points at your laptop. The APK is built for real phones (ARM, ~22 MB); for a fast x86 emulator add `-Pemulator=true`.
- Real phones on the same Wi-Fi: start the server with `--host 0.0.0.0` and use your laptop's IP, or use a deployed / tunnelled URL (below). The URL can also be changed in the app's **Settings**.
- The mesh needs **real phones** (emulators have no Bluetooth). Android 8.0+, Google Play services.

---

## The 3-phone test (offline relay)

1. Install the app on 3 phones and open it once on each (accept the permissions).
2. **Phone A and B**: airplane mode on, then turn **Bluetooth and Wi-Fi back on** (needed for the mesh; they stay offline). Or simply turn on **Relay-only mode** in Settings.
3. **Phone C** (the gateway): keep internet. To force a real chain, keep A out of C's range (~50+ m, or another room) with B in between.
4. On A, send an SOS. On the Mesh tab you'll see `Connected to …` and `Got Critical SOS from …, passing it on`.
5. The SOS appears on the dashboard within seconds. The detail shows the route `A → B → C` and a ✓ Verified sender badge.
6. Click **Acknowledge** and type a message. C downloads it on its next sync (or tap **Sync now**) and passes it back, and A shows **Help is coming**.

**Filming hops with phones side by side:** phones next to each other all connect directly, so a message takes 0 hops. In **Settings → Mesh → Demo chain position**, number the phones 1, 2, 3, 4: each one then only connects to the numbers next to it, so an SOS from phone 1 hops 1 → 2 → 3 → 4 (the Mesh tab shows the position, and the log shows skipped non-neighbours). Set it back to **Off** afterwards for the normal mesh.

## Demo mode (remote presentation)

No phones needed. Everything goes through the real sync code, so what the audience sees is genuine.

Open the dashboard and click **▶ Demo**:
- **Play the story**: 9 steps with a progress overlay. Asha's SOS hops Asha → Ravi → Meera while offline, reaches a gateway, and appears on the map (with two neighbours reporting the same building, so an incident forms). Then the overlay asks **you** to reply: the ACK form is pre-filled, just press Send (it auto-sends after ~12 s). The ACK travels back, and a phone mock-up shows "Help is coming ✓ Signed by the control room".
- **Flood of reports**: 40 SOS over 60 s from 4 gateways, with duplicates, incidents, "I'm safe" updates and one tampered message.
- **Reset**: clears everything for the next run.

Suggested 3-minute pitch: problem (towers down) → Play the story → open the incident and show triage reasons + verified badge → Flood → sort by triage → "and here is the real app" (screenshot or live phone).

---

## Deploy

So that judges can open it from anywhere:

**A. Render (free, with Postgres)**: push this repo to GitHub, then on render.com choose **New → Blueprint** and pick the repo. [render.yaml](render.yaml) creates the web service from the [Dockerfile](Dockerfile), a Postgres database and a random `SERVER_KEY_SEED`. Then build the app with `-PserverUrl=https://<your-service>.onrender.com`.

**B. Any Docker host**:
```bash
docker build -t crisisnet .
docker run -p 8000:8000 -e SERVER_KEY_SEED=<some-secret> -e DATABASE_URL=postgresql://... crisisnet
```
Without `DATABASE_URL` it uses SQLite inside the container (lost on redeploy).

**C. From your laptop in 1 minute** (Cloudflare quick tunnel, no account):
```powershell
uvicorn app.main:app --port 8000          # in backend/
cloudflared tunnel --url http://localhost:8000
```
It prints an `https://….trycloudflare.com` URL that works for the dashboard and as the phone's server URL.

Production notes: run **one** worker (the live feed is in-memory), set `DEMO_MODE=false` (the demo menu can delete all data), and keep `SERVER_KEY_SEED` secret and fixed. Otherwise phones that cached the old key reject new ACKs.

---

## Limits (honest list)
- Nearby Connections range is ~50–100 m per hop. Messages travel as people move, so delivery is "eventually", not instant.
- Messages expire after 24 h and a message makes at most 10 hops. When two phones meet, they compare at most 600 message ids (newest first), so very large backlogs spread more slowly.
- The dashboard map tiles and Leaflet load from the internet (the control room is assumed to be online).
- Phones that have never been online can only verify ACKs if the control-room key was built into the app (`-PserverKey=…` from `GET /api/v1/server-key`).
- Map tiles on the phone come from OpenFreeMap: an area must be saved while online to be usable offline.
