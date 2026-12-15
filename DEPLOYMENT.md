# HAT — "Off-Laptop" Deployment Guide (Direct APK for Teacher Monitoring)

> **Goal:** Move the **HAT / MATH** system off your laptop so your teacher can install the Android app directly via **APK** (no Google Play Store) and monitor live plant telemetry + control the pump from anywhere — **even when your laptop is completely turned off.**

---

## 1. Why It Only Works on Your Laptop Right Now

Currently, **two components are tied to your laptop**:

1. **FastAPI Backend (`backend/`)** runs locally at `http://10.9.26.152:8000` (hardcoded in both the Flutter app and ESP32 firmware). When your laptop sleeps, changes Wi-Fi, or shuts down, Charts, Device Status, Pump Control, Pump History, and Alert Acknowledgement stop working.
2. **ESP32-S3 Hardware (`firmware/`)** is configured for one local Wi-Fi (`"UCP"`) and normally powered via laptop USB.

*(Good news: your **PostgreSQL database, Auth, and Realtime streams are already in the cloud** on Supabase project `vijkujtwbotqcnoviodd`, so you do NOT need to deploy a database server.)*

```mermaid
flowchart LR
    ESP["ESP32-S3 + Sensors\n(Powered by 5V Charger / Battery\non Plant Site Wi-Fi)"]
    API["FastAPI Backend + 60s Watchdog\n(Hosted on Railway / Render / VPS\n— NOT your laptop)"]
    DB["Supabase Cloud (Already Live)\nPostgreSQL 17 + Auth + Realtime\nref: vijkujtwbotqcnoviodd"]
    APK["Teacher's Phone (Android APK)\nShared via WhatsApp / Drive\n(No Play Store needed)"]

    ESP -- "HTTPS POST /ingest + GET /relay-command\n(every 30s)" --> API
    API -- "service_role key" --> DB
    APK -- "HTTPS REST (Status, Charts, Relay, History, Alerts)" --> API
    APK -- "Supabase Auth + Live Realtime Stream (anon key)" --> DB
```

---

## 2. The 6 Exact Things Required to Make It Independent of Your Laptop

| # | Blocker / Task | Where in Repo | Why It Matters |
| :--- | :--- | :--- | :--- |
| **1** | **Declare Python runtime dependencies** | [backend/pyproject.toml](file:///c:/HAT/backend/pyproject.toml#L5) | `dependencies = []` is currently empty! Cloud hosts will fail to start FastAPI unless runtime packages are listed (or a `requirements.txt` is added). |
| **2** | **Host `backend/` in the cloud** | [backend/](file:///c:/HAT/backend) | Gives you a permanent public `https://...` URL so your laptop never needs to run `uvicorn`. |
| **3** | **Update hardcoded `10.9.26.152:8000` URL (3 places)** | [app_config.dart](file:///c:/HAT/client/lib/core/config/app_config.dart#L19), [main.cpp](file:///c:/HAT/firmware/src/main.cpp#L52), [main.cpp](file:///c:/HAT/firmware/src/main.cpp#L116) | Both the Flutter APK and ESP32 must point to the new cloud backend URL. |
| **4** | **Update ESP32 for HTTPS, site Wi-Fi & 5V power** | [firmware/src/main.cpp](file:///c:/HAT/firmware/src/main.cpp) | Cloud hosts use `https://` (ESP32 needs `WiFiClientSecure`), Wi-Fi must match where the plant is kept, and ESP32 needs wall/battery 5V power. |
| **5** | **Add `INTERNET` permission to Android release manifest** | [AndroidManifest.xml](file:///c:/HAT/client/android/app/src/main/AndroidManifest.xml) | Currently missing from the `main/` manifest (only in `debug/` and `profile/`). Without it, a release APK cannot reach Supabase or the backend! |
| **6** | **Link your teacher's account to the plant system** | Supabase `system_members` table | New users have no system assigned by default and get stuck on `NoSystemScreen` (which also has no Sign Out button). Linking the teacher's user ID in Supabase fixes this in 30 seconds. |

---

## 3. Step 1 — Prepare & Host the FastAPI Backend (`backend/`)

### 3.1 Fix Missing Dependencies Before Pushing

In [backend/pyproject.toml](file:///c:/HAT/backend/pyproject.toml), `requires-python = ">=3.14"` and `dependencies = []` is empty (runtime libraries were only installed inside your local `backend/.venv`).

Create `c:\HAT\backend\requirements.txt` (or add these to `dependencies` in `pyproject.toml`) using the exact packages currently installed in `backend/.venv`:

```txt
fastapi>=0.141.1
uvicorn[standard]>=0.52.4
supabase>=2.31.0
pydantic>=2.13.5
pydantic-settings>=2.15.0
python-dotenv>=1.2.3
```

> [!NOTE]
> Most cloud PaaS builders default to Python `3.12`/`3.13`. If deploying with `pyproject.toml` on a host without Python `3.14`, either configure the host's Python version to `3.14` or relax `requires-python` if compatible with your dependencies. Using `requirements.txt` + a `Procfile` (`web: uvicorn src.main:app --host 0.0.0.0 --port $PORT --workers 1`) avoids `pyproject.toml` version rejection on many hosts.

### 3.2 Recommended Hosting Options (No Play Store / No Laptop)

| Host | Cost | Pros / Cons for ESP32 + Teacher Monitoring |
| :--- | :--- | :--- |
| **Railway.app** *(Recommended)* | Free trial / ~$5/mo | Zero server setup, automatic HTTPS, fast deploy from GitHub `backend/` folder. |
| **Fly.io** | Free allowance | Always-on micro-VM, automatic HTTPS, great for 24/7 IoT polling. |
| **Render.com** | Free tier | **Caveat:** Free web services sleep after 15 min of no inbound HTTP traffic (30s cold start). If the ESP32 is powered on and sending every 30s it stays awake, but when ESP32 turns off, the first app open takes ~30s. |
| **Any Linux VPS** | ~$4–6/mo | Full control, never sleeps; run `uvicorn` under `systemd` behind Nginx/Caddy for HTTPS. |

### 3.3 Start Command & Single-Worker Rule

Run with **exactly 1 worker**:

```bash
uvicorn src.main:app --host 0.0.0.0 --port $PORT --workers 1
```

Why `--workers 1`? [backend/src/main.py](file:///c:/HAT/backend/src/main.py#L49-L83) launches an in-process background task (`_watchdog_loop`) inside `lifespan` that scans `devices.last_seen` every **60 seconds**. Multiple workers would run duplicate watchdog loops.

### 3.4 Cloud Environment Variables to Configure

Copy these keys into your cloud host's **Variables / Secrets** dashboard (values are in your local [backend/.env](file:///c:/HAT/backend/.env) — **never commit `.env` to git**):

| Variable | Required | Current Local / Default Value | Purpose |
| :--- | :--- | :--- | :--- |
| `SUPABASE_URL` | **Yes** | `https://vijkujtwbotqcnoviodd.supabase.co` | Hosted Supabase endpoint |
| `SUPABASE_SERVICE_ROLE_KEY` | **Yes** | *(Copy from `backend/.env`)* | Server key used by FastAPI to write readings & acknowledge alerts |
| `ALERT_PH_MIN` | No | `5.5` | Critical low-pH threshold |
| `ALERT_PH_MAX` | No | `6.5` | Critical high-pH threshold |
| `ALERT_WATER_TEMP_MIN` | No | `16.0` | Warning low water-temp threshold (°C) |
| `ALERT_WATER_TEMP_MAX` | No | `26.0` | Warning high water-temp threshold (°C) |
| `DEVICE_OFFLINE_THRESHOLD_MINUTES` | No | `5` | Minutes of silence before `OFFLINE` status & alert |

### 3.5 Verify Backend Deployment

Once deployed, open this URL in any browser (even on phone data):
```text
https://<your-cloud-backend-url>/health
```
Expected response: `{"status": "ok", "timestamp": "..."}`.

> [!WARNING]
> **Security Note:** Currently only `POST /ingest` checks `X-API-Key`. Endpoints like `GET /alerts`, `PUT /devices/{id}/relay-state`, and `GET /systems/{id}/telemetry/hourly` do not yet enforce a Supabase user JWT. Since this is only for you and your teacher (not public Play Store release), keep your cloud backend URL private between you and your teacher — and avoid sharing the URL publicly so strangers cannot toggle `ESP32_01`'s pump.

### 3.6 Backend Endpoints Reference (What Depends on This Server)

| Endpoint | Called By | Purpose |
| :--- | :--- | :--- |
| `GET /health` | You / Cloud host | Confirms server is alive |
| `POST /ingest` | ESP32-S3 (every 30s) | Saves sensor readings, touches `last_seen`, evaluates pH/water temp alerts |
| `GET /devices/{id}/relay-command` | ESP32-S3 (every 30s) | Polls `{"relay_on": true/false}` |
| `GET /devices/{id}/status` | Flutter APK (every 60s) | Computes `ONLINE` / `OFFLINE` status badge & banner |
| `GET /devices/{id}/relay-state` & `PUT /devices/{id}/relay-state` | Flutter APK | Reads/toggles pump relay & writes `"Pump turned ON/OFF (manual)"` to `alerts` |
| `GET /devices/{id}/pump-history` | Flutter APK | Powers the **History** tab |
| `GET /systems/{id}/telemetry/hourly` | Flutter APK | Powers the **Charts** tab (`24h`, `7D`, `30D`) |
| `GET /alerts`, `PATCH /alerts/{id}/acknowledge`, `POST /alerts/acknowledge-all` | Flutter APK | Powers the **Alerts** tab (note: `alerts` table has **no RLS `UPDATE` policy**, so acknowledging alerts depends on FastAPI being online) |

---

## 4. Step 2 — Check Supabase & Provision Your Teacher's Account (`supabase/`)

### 4.1 Hosted Supabase Already Active

Your database is already hosted in the cloud:
- **Project Name:** `smart-hydroponics`
- **Project Ref:** `vijkujtwbotqcnoviodd` ([linked-project.json](file:///c:/HAT/supabase/.temp/linked-project.json))
- **URL:** `https://vijkujtwbotqcnoviodd.supabase.co`
- **Migrations (`supabase/migrations/`):** 5 SQL files (`initial_schema`, `telemetry_rollups`, `telemtry_rollups`, `add_moisture_flow_columns`, `add_relay_state_to_devices`). Confirm all 5 are already applied on the remote project.

### 4.2 Important: Why Your Teacher Needs Manual Linking in Supabase

In the Flutter app, when someone signs up via `SignupScreen`:
- Supabase creates their row in `auth.users` and `public.profiles` (via `on_auth_user_created` trigger).
- **No `hydroponic_systems` or `system_members` row is created automatically**, and the app has no UI to create/claim a system.
- Without a `system_members` row, `GoRouter` redirects the user to [no_system_screen.dart](file:///c:/HAT/client/lib/features/system/screens/no_system_screen.dart) (which also has no Sign Out button).

### 4.3 How to Give Your Teacher Access (Takes 30 Seconds)

1. Either create a dedicated user in **Supabase Dashboard → Authentication → Users → Add User** (e.g., `teacher@example.com` + a password, with **Auto Confirm User** checked), **or** have your teacher register once on the app's **Sign Up** screen.
2. Copy your teacher's **User UID** from **Authentication → Users** and your existing **System ID** from **Table Editor → `hydroponic_systems`** (or from your `devices` row for `ESP32_01`).
3. Run this in **Supabase SQL Editor**:

```sql
-- Link your teacher to the existing hydroponic system (view + control pump + ack alerts)
INSERT INTO public.system_members (system_id, user_id, role)
VALUES ('<EXISTING_SYSTEM_UUID>', '<TEACHER_USER_UUID>', 'operator')
ON CONFLICT (system_id, user_id) DO NOTHING;
```

*(Note: Check **Supabase Dashboard → Authentication → Providers → Email**: if "Confirm email" is enabled, either disable it for easy testing or tell your teacher to click the confirmation email link before logging in, because [signup_screen.dart](file:///c:/HAT/client/lib/features/auth/screens/signup_screen.dart#L51) expects an immediate session on signup.)*

---

## 5. Step 3 — Update & Reflash the ESP32-S3 Firmware (`firmware/`)

Your ESP32-S3 cannot talk to your cloud backend or run without your laptop unless you update [firmware/src/main.cpp](file:///c:/HAT/firmware/src/main.cpp) and reflash it once.

### 5.1 Required Code Changes in `firmware/src/main.cpp`

1. **Point URLs to your cloud backend** (lines 52 & 116):
   ```cpp
   // Line 52:
   const char *BACKEND_URL = "https://<your-cloud-backend-url>/ingest";

   // Line 116:
   String RELAY_POLL_URL = String("https://<your-cloud-backend-url>/devices/") + DEVICE_ID + "/relay-command";
   ```

2. **Add HTTPS/TLS support for `HTTPClient`** (because Railway/Render/Fly use `https://`, not `http://`):
   - In `sendToBackend()` (line 411) and `pollRelayCommand()` (line 262), use `WiFiClientSecure`:
     ```cpp
     #include <WiFiClientSecure.h>
     // Inside sendToBackend() and pollRelayCommand():
     WiFiClientSecure client;
     client.setInsecure(); // Acceptable for classroom/demo setup; skips CA bundle maintenance
     HTTPClient http;
     http.begin(client, BACKEND_URL); // or RELAY_POLL_URL
     ```

3. **Set Wi-Fi for wherever the plant sits** (lines 48–49):
   - Currently hardcoded to `WIFI_SSID = "UCP"`. Change `WIFI_SSID` and `WIFI_PASSWORD` to the lab/greenhouse/teacher's Wi-Fi network (2.4 GHz — ESP32-S3 does not support 5 GHz Wi-Fi).

4. **Check Sensor Calibration & Hardware Notes before flashing:**
   - **pH calibration placeholders:** Lines 74–75 (`PH_NEUTRAL_VOLTAGE = 2.50`, `PH_SLOPE = 3.50`) are placeholders marked `CALIBRATE ME` — calibrate with pH 7.0 & 4.0 buffer solutions if pH probe is connected.
   - **Unit differences to be aware of when reading the app:**
     - `main.cpp` sends `ec` in `mS/cm`, while the Flutter UI ([sensor_meta.dart](file:///c:/HAT/client/lib/features/dashboard/models/sensor_meta.dart#L62)) prints `µS/cm` next to the number (charts target `1.2–2.0`, matching `mS/cm`).
     - `main.cpp` sends ultrasonic distance in `cm` into `water_level`, while the Flutter UI labels `water_level` with `%`.
     - `SensorMeta` currently marks `ph` and `flow_rate` under `inactiveSensors` (`*` footnote), even though `main.cpp` samples `GPIO 6` and `GPIO 19` when connected.
   - **Local Auto-Pump:** Even if Wi-Fi drops, `main.cpp` turns the pump ON when `moisture < 20.0%` and OFF at `>= 70.0%` (unless overridden manually from the app).

### 5.2 Pinout & Flashing Rules ([firmware/platformio.ini](file:///c:/HAT/firmware/platformio.ini))

- **Board:** `esp32-s3-devkitc-1` (`CDC_ON_BOOT=0`, `115200` baud).
- **Important Port Warning:** `GPIO 19` (Flow Sensor) shares the ESP32-S3 native USB `D-` pin. Always flash and monitor via the **UART/COM USB port**, never the native USB port while the flow sensor is wired.
- **Pin Map:** Moisture `GPIO 1` | Relay `GPIO 2` (`RELAY_ACTIVE_LOW = true`) | EC/TDS `GPIO 3` | DHT22 `GPIO 4` | Ultrasonic Trig `GPIO 5` / Echo `GPIO 18` | pH `GPIO 6` | Flow `GPIO 19`.
- **Flash command** (from `c:\HAT\firmware`):
  ```powershell
  pio run -t upload
  pio device monitor
  ```
  Confirm Serial Monitor prints `[HTTP] ✅ 201` and `[Relay] Polled: ...` with **no** local laptop server running.

### 5.3 Standalone Power (No Laptop USB)

Power the ESP32-S3 independently using either:
- **Wall Outlet (easiest indoors):** Any **5V / 2A USB phone charger** plugged into the ESP32-S3's UART USB port.
- **12V Battery / Off-Grid Setup:** Follow [Progress/off_grid_power_setup_guide.md](file:///c:/HAT/Progress/off_grid_power_setup_guide.md) (12V battery → Solar Charge Controller → 12V-to-5V Buck Converter verified at `5.0V ± 0.2V` with a multimeter → ESP32-S3 `5V` & `GND` pins).

---

## 6. Step 4 — Update Flutter Config & Build the Shareable Android APK (`client/`)

You do **not** need Google Play Store, a Play Console account, or iOS Xcode to share an Android app with your teacher. You simply build a release `.apk` and send the file.

### 6.1 Required Edits in `client/` Before Building

1. **Set the Cloud Backend URL** in [client/lib/core/config/app_config.dart](file:///c:/HAT/client/lib/core/config/app_config.dart#L19):
   ```dart
   // Change from:
   // static const String backendBaseUrl = 'http://10.9.26.152:8000';
   // To (no trailing slash):
   static const String backendBaseUrl = 'https://<your-cloud-backend-url>';
   ```

2. **Add `INTERNET` Permission to Release `AndroidManifest.xml`** ([client/android/app/src/main/AndroidManifest.xml](file:///c:/HAT/client/android/app/src/main/AndroidManifest.xml)):
   Add these two lines **above** `<application`:
   ```xml
   <uses-permission android:name="android.permission.INTERNET"/>
   <uses-permission android:name="android.permission.ACCESS_NETWORK_STATE"/>
   ```
   *(Because your cloud backend is `https://`, you do **not** need `android:usesCleartextTraffic="true"`.)*

### 6.2 Optional Quick Polish (Not Strictly Required for Teacher Testing)

- **App Name & Icons:**
  - App display name is currently `MATH` in [AndroidManifest.xml](file:///c:/HAT/client/android/app/src/main/AndroidManifest.xml#L3) and [app.dart](file:///c:/HAT/client/lib/app.dart#L18) (while [settings_screen.dart](file:///c:/HAT/client/lib/features/settings/screens/settings_screen.dart#L136) shows `HAT v2.0.0` and [pubspec.yaml](file:///c:/HAT/client/pubspec.yaml#L5) is `1.0.0+1`).
  - Your custom green leaf/sprout icon is **already replaced** across all Android launcher icon sizes (`mipmap-*`), Web, iOS, macOS, and Windows.
  - Note: [launch_background.xml](file:///c:/HAT/client/android/app/src/main/res/drawable/launch_background.xml) currently shows a plain white/solid splash background while the app boots (the `<bitmap>` line is commented out). Leave as-is unless you want your icon shown on the Android boot screen.
- **APK Signing (Debug key vs. Self-Signed `.jks`):**
  - Currently [client/android/app/build.gradle.kts](file:///c:/HAT/client/android/app/build.gradle.kts#L36) signs release APKs with the debug key. For sharing a direct APK with your teacher, **this works fine** (Android will simply prompt your teacher to allow *"Install unknown apps"* once).
  - *Only if you plan to send future APK updates without asking your teacher to uninstall first:* generate a one-time `.jks` keystore (`keytool -genkey -v -keystore hat-key.jks -keyalg RSA -keysize 2048 -validity 10000 -alias hat-key`), add `client/android/key.properties` (already gitignored in [client/android/.gitignore](file:///c:/HAT/client/android/.gitignore#L12-L14)), and point `build.gradle.kts` `release` signing to it.
- **Fonts Note:** [app_theme.dart](file:///c:/HAT/client/lib/core/theme/app_theme.dart) uses `GoogleFonts.inter` (fetched over HTTPS on first launch, which works as soon as `INTERNET` permission is added above).

### 6.3 Build the APK (Run on Your Dev Machine)

From `c:\HAT\client` (Flutter `3.47.1`, Dart `^3.13.1`, Gradle `9.3.1`, AGP `9.1.0`, Kotlin `2.4.0`):

```powershell
cd c:\HAT\client
flutter pub get
flutter analyze
flutter test

# Option 1 (Recommended — smaller ~13 MB APK for almost all modern Android phones):
flutter build apk --split-per-abi
# Send this file to your teacher:
#   c:\HAT\client\build\app\outputs\flutter-apk\app-arm64-v8a-release.apk

# Option 2 (Single universal APK ~20-25 MB if unsure of phone CPU):
flutter build apk --release
# Send this file to your teacher:
#   c:\HAT\client\build\app\outputs\flutter-apk\app-release.apk
```

### 6.4 Installing on Your Teacher's Phone (No Play Store)

1. Send `app-arm64-v8a-release.apk` (or `app-release.apk`) via **WhatsApp**, **Telegram**, **Email**, or **Google Drive**.
2. On the Android phone, tap the downloaded `.apk` file.
3. When Android asks *"For your security, your phone currently isn't allowed to install unknown apps from this source"*, tap **Settings → Allow from this source**, then tap **Install**.
4. *(If Google Play Protect pops up "Unrecognized app" because it isn't from Play Store, tap **More details → Install anyway**.)*

*(Alternative if your teacher uses an iPhone or prefers zero installation: deploy the Flutter Web build with `flutter build web --release` to Vercel/Netlify/Cloudflare Pages — just note you must add FastAPI `CORSMiddleware` in [backend/src/main.py](file:///c:/HAT/backend/src/main.py) first so the browser allows requests to your cloud backend.)*

---

## 7. Quick "Laptop Turned Off" Verification Checklist

Before handing the phone / APK to your teacher, **shut down your laptop completely** (or disconnect it from Wi-Fi and unplug the ESP32 USB from your laptop), then test on a phone using **mobile cellular data (4G/5G)**:

- [ ] **Cloud Backend Alive:** `https://<your-cloud-backend-url>/health` returns `{"status": "ok"}` from the phone browser.
- [ ] **ESP32 Independent:** ESP32 is powered from a wall USB charger / battery and connected to the plant site's Wi-Fi.
- [ ] **Teacher Login Works:** Sign in with your teacher's email/password in the APK; app goes straight to **Dashboard** (not `NoSystemScreen`).
- [ ] **Live Updates Work:** Dashboard shows `ONLINE` badge and sensor cards update every ~30 seconds via Supabase Realtime.
- [ ] **Remote Pump Control Works:** Toggle **Actuator Relay** ON/OFF in the app → ESP32 physically switches the relay within ~30 seconds → **History** tab logs the event.
- [ ] **Charts & Alerts Work:** **Charts** tab loads `24h` graphs from `/systems/{id}/telemetry/hourly`; **Alerts** tab loads and acknowledges alerts cleanly.
- [ ] **Offline Watchdog Works:** Unplug ESP32 power for >5 minutes → backend watchdog marks it `OFFLINE` and raises a critical alert visible on the teacher's phone.
