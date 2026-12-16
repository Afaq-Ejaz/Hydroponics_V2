// Copy to secrets.h (gitignored) and fill in your own values.
#pragma once

// 2.4 GHz network at the plant site (the ESP32-S3 has no 5 GHz radio).
const char *WIFI_SSID = "your-wifi-name";
const char *WIFI_PASSWORD = "your-wifi-password";

// Raw device key. Supabase stores only its SHA-256 (devices.api_key_hash).
const char *API_KEY = "your-device-api-key";
