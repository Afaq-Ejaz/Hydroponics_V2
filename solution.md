# Solution Plan: Run HAT Without the Laptop

## Core problem

The database, auth and realtime are already in the cloud (Supabase). The **FastAPI backend is not**: it runs on the laptop, and both the app and the ESP32 are hardcoded to `http://10.9.26.152:8000`. When the laptop is off, no readings are saved and charts, status, alerts and pump control stop.

**Fix:** host the backend at a public HTTPS URL, then point the ESP32 and the APK at it. No redesign needed.

## Changes

### 1. Backend: make it deployable
- Add `backend/requirements.txt` with the six packages from `DEPLOYMENT.md` §3.1 (`pyproject.toml` lists none).
- Add `backend/Dockerfile`: Python 3.14, one uvicorn worker, port from `$PORT`. This pins the Python version and start command on any host.
- Add `backend/.dockerignore` for `.env` and `.venv`.

### 2. Backend: lock the endpoints
Today only `/ingest` checks a key. Once hosted, anyone with the URL could switch the pump. `DEPLOYMENT.md` suggests keeping the URL private, but it can be extracted from the APK, so I recommend a real check:
- **App endpoints:** require the user's Supabase login token and membership of that system.
- **`/relay-command`:** require the device's existing `X-API-Key`.
- **`/health`:** stays open.

### 3. Host it
- Railway, root directory `backend/`, always on, one instance (the offline watchdog runs inside the server).
- Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` as host variables.

### 4. Firmware (`firmware/src/main.cpp`)
- Use one `BACKEND_BASE` constant for both URLs, over HTTPS (`WiFiClientSecure`).
- Send `X-API-Key` when polling the relay.
- Move the Wi-Fi password and API key to a gitignored `secrets.h`. Both are currently committed to git, so **replace them** too.
- Set the plant site's 2.4 GHz Wi-Fi, reflash, and power from a 5V charger.

### 5. Android app (`client/`)
- Set `backendBaseUrl` in `app_config.dart` to the cloud URL.
- Send the login token with every backend request.
- Add the `INTERNET` permission to the main `AndroidManifest.xml`; release builds lack it.
- Build with `flutter build apk --release` and share the file.

### 6. Teacher access
- Create the teacher's account, then add a `system_members` row with role `operator` (SQL in `DEPLOYMENT.md` §4.3).

## Order

1 → 2 → 3 (gives the URL) → 4 and 5 → 6 → test.

## Who does what

| Code changes (Claude can do) | Needs you |
| :--- | :--- |
| Steps 1 and 2, and the code in 4 and 5 | Hosting account and secrets, new Wi-Fi/API credentials, flashing the ESP32, teacher's account |

## Done when

With the laptop off and the phone on mobile data:
- [ ] `/health` returns `ok`; app endpoints return `401` without a login.
- [ ] Teacher logs in and sees readings update about every 30 s.
- [ ] Pump toggle reaches the relay within about 30 s and appears in History.
- [ ] Charts load and alerts can be acknowledged.
- [ ] Unplugging the ESP32 raises an offline alert after about 5 minutes.

## Not included

Play Store release, iOS/web builds, app signing key, splash screen, pH calibration, and the EC and water-level unit labels. None of these block laptop-free use, but **pH readings and alerts are not reliable until the probe is calibrated**.
