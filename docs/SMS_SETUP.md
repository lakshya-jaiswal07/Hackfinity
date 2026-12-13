# Real SMS route

When a phone has no data and no mesh neighbours, the app texts the SOS (one `CN1|...` SMS) to the
control room's number. Something has to receive that SMS and pass it to the server:

```
victim's phone ──SMS──▶ control-room number ──HTTPS──▶ POST /api/v1/sms/inbound?key=<SMS_WEBHOOK_KEY>
```

Pick one receiver. Both feed the same endpoint and the same `/sync` rules.

## Option A: a spare Android phone (free, Indian number, recommended)

Any Android phone with a SIM that can receive SMS. Use a SIM bought for this: the app forwards
every text the phone receives (ordinary texts are ignored by the server and not stored, but they
still leave the phone).

1. **Server key.** Set `SMS_WEBHOOK_KEY` on Render (service → Environment) to the value in
   `backend/.env`. Render redeploys by itself.
2. **Forwarder app.** On the spare phone install **"SMS to URL Forwarder"**
   (Play Store / F-Droid, open source, free). Allow SMS permission.
3. **Add a forwarding rule:**
   - Sender: `*` (all)
   - URL: `https://<your-render-host>/api/v1/sms/inbound?key=<SMS_WEBHOOK_KEY>`
   - Leave the JSON template as it is (`{"from":"%from%","text":"%text%",...}`); the server reads `text`.
4. **Keep it alive.** Settings → Apps → the forwarder → Battery → **Unrestricted**. Keep the phone
   charging and on Wi-Fi or mobile data.
5. **Point the app at it.** In CrisisNet → Settings → *SMS number*, enter the spare phone's number
   (with `+91`). To build it in for every phone: `./gradlew assembleDebug -PsmsNumber=+91XXXXXXXXXX`.

"SMS Gateway for Android" (sms-gate.app) also works: register a webhook for `sms:received` to the
same URL; the server reads `payload.message`.

Limit: the forwarder does not text back. The person's phone learns the SOS arrived when a reply
(ACK) reaches it through the mesh or its next sync.

## Option B: Twilio (paid, replies by SMS)

1. Buy a number that can receive SMS (Indian numbers need Twilio's regulatory bundle; a US/UK
   number works but texting it from India costs the sender international SMS rates).
2. Number → Messaging → *A message comes in* → Webhook, **HTTP POST**,
   `https://<your-render-host>/api/v1/sms/inbound?key=<SMS_WEBHOOK_KEY>`.
3. Set `SMS_WEBHOOK_KEY` on Render and the number in the app as in option A.

Twilio sends the server's reply ("SOS received by the control room…") back to the person as an SMS.

## Check it works

1. Turn off Wi-Fi and mobile data on a phone with the CrisisNet app (keep the SIM on).
2. Send an SOS. The app sends the SMS itself (or opens the SMS app if it has no SMS permission).
3. Within seconds the report appears on the dashboard with gateway `sms-gateway`.

Without a phone at hand, test the route directly:

```bash
curl -X POST "https://<host>/api/v1/sms/inbound?key=<KEY>" -H "content-type: application/json" \
  -d '{"from":"+91","text":"CN1|<uuid>|phone-test|12971600|77594600|10|0|MT|2|<now_ms>|<now_ms+3600000>||test"}'
```
