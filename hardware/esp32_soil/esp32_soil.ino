/*
 * =========================================================================
 * AgriNova - Smart Soil Moisture Node Firmware
 * Board: Sri Eshwar IoT-U1.0 (ESP32-WROOM-32E-N4 on COM4)
 * Sensor: Capacitive Soil Moisture Sensor v1.2 (Connected to ADC1)
 *
 * CRITICAL ESP32 ADC ARCHITECTURE NOTE:
 *   ESP32 has two ADCs: ADC1 and ADC2.
 *   When Wi-Fi is active, the Wi-Fi driver exclusively uses ADC2.
 *   Therefore, the soil moisture sensor MUST be connected to an ADC1 pin
 *   (GPIO 32, 33, 34, 35, 36, or 39).
 *   In this firmware, Default Pin = GPIO 34 (ADC1_CHANNEL_6).
 *
 * PINOUT CONNECTION GUIDE:
 *   Capacitive Sensor VCC  --> ESP32 3.3V (or 5V if 3.3V regulator onboard)
 *   Capacitive Sensor GND  --> ESP32 GND
 *   Capacitive Sensor AOUT --> ESP32 GPIO 34 (ADC1)
 * =========================================================================
 */

#include <WiFi.h>
#include <esp_wifi.h>
#include <HTTPClient.h>

// ==========================================
// 1. Wi-Fi & Laptop Backend Configuration
// ==========================================
const char* primary_ssid = "chiranjeev";
const char* alt_ssid     = "chiranjeev";
const char* password     = "12223333";

// Laptop Backend Address (Hotspot IP: 10.227.27.169, Port 5000)
const char* server_url   = "http://10.227.27.169:5000/api/soil/reading";

// ==========================================
// 2. Hardware Pin & Calibration Definitions
// ==========================================
// Soil Moisture Analog Pin (MUST BE ADC1: GPIO 32, 33, 34, 35, 36, or 39)
// Documented & live-verified sensor channel on Sri Eshwar IoT-U1.0: GPIO 34 (ADC1_CH6)
int soilAdcPin = 34;

// Onboard Status LED (GPIO 2 on ESP32 DevKit / Sri Eshwar IoT-U1.0)
const int STATUS_LED_PIN = 2;

// Calibration baselines for Capacitive Soil Moisture Sensor v1.2 on GPIO 34 (3.3V)
// Can be synced live from backend calibration (/api/soil/calibrate & /api/soil/pin)
int adcDryBaseline = 3450;  // 0% baseline in dry air
int adcWetBaseline = 1350;  // 100% baseline submerged in water

// Telemetry interval (send reading every 1 minute)
const unsigned long TELEMETRY_INTERVAL_MS = 60000UL;
unsigned long lastTelemetryTime = 0;
float emaAdc = -1.0f;
float emaMv  = -1.0f;

bool isValidAdc1Pin(int pin) {
  return (pin == 32 || pin == 33 || pin == 34 || pin == 35 || pin == 36 || pin == 39);
}

int extractJsonInt(const String &body, const char *key, int fallback) {
  String pattern = String("\"") + key + "\":";
  int idx = body.indexOf(pattern);
  if (idx < 0) return fallback;
  int start = idx + pattern.length();
  while (start < (int)body.length() && (body[start] == ' ' || body[start] == '\t')) start++;
  if (start >= (int)body.length()) return fallback;
  bool neg = (body[start] == '-');
  if (neg) start++;
  if (start >= (int)body.length() || !isDigit(body[start])) return fallback;
  long val = 0;
  while (start < (int)body.length() && isDigit(body[start])) {
    val = val * 10 + (body[start] - '0');
    start++;
  }
  return neg ? -(int)val : (int)val;
}

// ==========================================
// 3. Helper Functions
// ==========================================

void onWiFiEvent(WiFiEvent_t event, WiFiEventInfo_t info) {
  if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    Serial.printf("\n[WIFI EVENT] Disconnected! Reason: %d\n", info.wifi_sta_disconnected.reason);
  } else if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
    Serial.printf("\n[WIFI EVENT] Got IP: %s\n", WiFi.localIP().toString().c_str());
  }
}

// Connect to Wi-Fi with auto-detection and reconnect support
void connectWiFi() {
  Serial.println("\n[WIFI] Initializing Wi-Fi connection...");
  WiFi.onEvent(onWiFiEvent);
  WiFi.disconnect(true, true);
  delay(200);
  WiFi.mode(WIFI_STA);
  esp_wifi_set_country_code("IN", true); // Enable Channels 1-13
  WiFi.setAutoReconnect(true);
  WiFi.persistent(false);
  WiFi.setSleep(false); // Disable Wi-Fi sleep for fast, stable telemetry

  // Scan nearby networks to detect exact SSID matching hotspot
  Serial.println("[WIFI] Scanning nearby Wi-Fi networks (2.4 GHz)...");
  int n = WiFi.scanNetworks();
  String selected_ssid = "";
  String target_lower = String(primary_ssid);
  target_lower.toLowerCase();
  for (int i = 0; i < n; ++i) {
    String found = WiFi.SSID(i);
    Serial.printf("  Found: '%s' (RSSI: %d dBm, Ch: %d)\n", found.c_str(), WiFi.RSSI(i), WiFi.channel(i));
    String found_lower = found;
    found_lower.toLowerCase();
    if (found_lower == target_lower || found_lower.indexOf(target_lower) >= 0) {
      selected_ssid = found;
    }
  }

  const char* target_ssid = (selected_ssid.length() > 0) ? selected_ssid.c_str() : primary_ssid;
  Serial.printf("[WIFI] Connecting to '%s'...\n", target_ssid);
  WiFi.begin(target_ssid, password);

  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 25) {
    digitalWrite(STATUS_LED_PIN, !digitalRead(STATUS_LED_PIN)); // Fast blink during connect
    delay(400);
    Serial.print(".");
    attempts++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    digitalWrite(STATUS_LED_PIN, HIGH); // Solid LED when connected
    Serial.println("\n[WIFI] Connected Successfully!");
    Serial.print("[WIFI] IP Address: http://");
    Serial.println(WiFi.localIP());
  } else {
    digitalWrite(STATUS_LED_PIN, LOW);
    Serial.println("\n[WIFI] Connection pending... Auto-reconnect active in background.");
  }
}

// Read Soil Moisture with 64-Sample Trimmed IQR Mean + eFuse mV + Adaptive EMA Filter
void readCalibratedSoilADC(int &out_adc, int &out_mv) {
  const int NUM_SAMPLES = 64;
  const int TRIM = 12;
  int raw_samples[NUM_SAMPLES];
  int mv_samples[NUM_SAMPLES];

  for (int i = 0; i < NUM_SAMPLES; i++) {
    raw_samples[i] = analogRead(soilAdcPin);
    mv_samples[i]  = analogReadMilliVolts(soilAdcPin);
    delay(2);
  }

  auto sortTrimMean = [&](int *arr) -> float {
    for (int i = 1; i < NUM_SAMPLES; i++) {
      int key = arr[i];
      int j = i - 1;
      while (j >= 0 && arr[j] > key) {
        arr[j + 1] = arr[j];
        j--;
      }
      arr[j + 1] = key;
    }
    long sum = 0;
    for (int i = TRIM; i < NUM_SAMPLES - TRIM; i++) sum += arr[i];
    return (float)sum / (float)(NUM_SAMPLES - 2 * TRIM);
  };

  float trimmedAdc = sortTrimMean(raw_samples);
  float trimmedMv  = sortTrimMean(mv_samples);

  if (emaAdc < 0.0f) {
    emaAdc = trimmedAdc;
    emaMv  = trimmedMv;
  } else {
    float delta = fabsf(trimmedAdc - emaAdc);
    // Snap quickly on physical probe immersion (>65 counts), smooth steady micro-jitter
    float alpha = (delta > 65.0f) ? 0.80f : 0.28f;
    emaAdc = alpha * trimmedAdc + (1.0f - alpha) * emaAdc;
    emaMv  = alpha * trimmedMv  + (1.0f - alpha) * emaMv;
  }

  out_adc = (int)roundf(emaAdc);
  out_mv  = (int)roundf(emaMv);
}

// Convert raw 12-bit ADC reading to calibrated Moisture Percentage (0.0% - 100.0%)
float calculateMoisturePercentage(int raw_adc) {
  int dryVal = adcDryBaseline;
  int wetVal = adcWetBaseline;
  if (abs(dryVal - wetVal) < 350) {
    dryVal = 3450;
    wetVal = 1350;
  }

  float linear = 0.0f;
  if (dryVal > wetVal) {
    // Standard capacitive sensor (higher ADC = drier, lower ADC = wetter)
    if (raw_adc >= dryVal) return 0.0f;
    if (raw_adc <= wetVal) return 100.0f;
    linear = ((float)(dryVal - raw_adc) / (float)(dryVal - wetVal));
  } else {
    // Inverted / resistive probe (lower ADC = drier, higher ADC = wetter)
    if (raw_adc <= dryVal) return 0.0f;
    if (raw_adc >= wetVal) return 100.0f;
    linear = ((float)(raw_adc - dryVal) / (float)(wetVal - dryVal));
  }

  linear = constrain(linear, 0.0f, 1.0f);
  // Capacitive permittivity response curve: boosts real damp-to-moist soil accuracy
  float curved = powf(linear, 0.88f) * 100.0f;
  return constrain(curved, 0.0f, 100.0f);
}

// Send telemetry payload to laptop Flask backend and sync calibration/pin
void sendTelemetryToBackend(int raw_adc, int voltage_mv, float moisture_pct) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[HTTP WARNING] Wi-Fi disconnected. Cannot send telemetry.");
    return;
  }

  // Blink LED to indicate transmission
  digitalWrite(STATUS_LED_PIN, LOW);

  HTTPClient http;
  http.begin(server_url);
  http.addHeader("Content-Type", "application/json");
  http.setTimeout(4000);

  // Construct JSON Payload: {"raw_adc": 1906, "voltage_mv": 1659, "moisture_pct": 73.7, "adc_pin": 34}
  char jsonBuffer[192];
  snprintf(jsonBuffer, sizeof(jsonBuffer),
           "{\"raw_adc\":%d,\"voltage_mv\":%d,\"moisture_pct\":%.1f,\"adc_pin\":%d}",
           raw_adc, voltage_mv, moisture_pct, soilAdcPin);

  Serial.printf("[HTTP POST] Sending to %s: %s\n", server_url, jsonBuffer);

  int httpCode = http.POST(jsonBuffer);
  if (httpCode > 0) {
    String response = http.getString();
    Serial.printf("[HTTP SUCCESS] Response Code %d: %s\n", httpCode, response.c_str());

    // Sync active ADC1 pin and calibration bounds from backend if updated on website
    int remotePin = extractJsonInt(response, "adc_pin", soilAdcPin);
    if (isValidAdc1Pin(remotePin) && remotePin != soilAdcPin) {
      Serial.printf("[SYNC] Switching active sensor pin: GPIO %d -> GPIO %d\n", soilAdcPin, remotePin);
      soilAdcPin = remotePin;
      emaAdc = -1.0f;
      emaMv  = -1.0f;
    }
    int remoteDry = extractJsonInt(response, "dry_adc", adcDryBaseline);
    int remoteWet = extractJsonInt(response, "wet_adc", adcWetBaseline);
    if (abs(remoteDry - remoteWet) > 80) {
      adcDryBaseline = remoteDry;
      adcWetBaseline = remoteWet;
    }
  } else {
    Serial.printf("[HTTP ERROR] POST failed: %s\n", http.errorToString(httpCode).c_str());
  }

  http.end();
  digitalWrite(STATUS_LED_PIN, HIGH); // Restore solid LED
}

// ==========================================
// 4. Setup & Main Loop
// ==========================================
void setup() {
  Serial.begin(115200);
  delay(1000);

  pinMode(STATUS_LED_PIN, OUTPUT);
  digitalWrite(STATUS_LED_PIN, LOW);

  Serial.println("\n=======================================================");
  Serial.println("  AgriNova Soil Moisture Node (eFuse mV + IQR Filter)  ");
  Serial.println("=======================================================");

  // Configure ADC for full 3.3V range with 12-bit resolution (0-4095)
  analogSetAttenuation(ADC_11db);
  analogReadResolution(12);

  // Boot ADC1 channel diagnostic: 32-sample stability & voltage scan across all ADC1 pins
  const int adc1Pins[] = {32, 33, 34, 35, 36, 39};
  Serial.println("[ADC1 DIAG] Boot 32-Sample Pin Scan:");
  for (int k = 0; k < 6; k++) {
    int p = adc1Pins[k];
    long sumAdc = 0, sumMv = 0;
    int minA = 4095, maxA = 0;
    for (int s = 0; s < 32; s++) {
      int a = analogRead(p);
      int m = analogReadMilliVolts(p);
      sumAdc += a; sumMv += m;
      if (a < minA) minA = a;
      if (a > maxA) maxA = a;
      delay(2);
    }
    int avgA = (int)(sumAdc / 32);
    int avgM = (int)(sumMv / 32);
    Serial.printf("  GPIO %d -> avg: %d | %d mV | spread: %d (%d..%d)%s\n",
                  p, avgA, avgM, (maxA - minA), minA, maxA,
                  (p == soilAdcPin) ? "  [ACTIVE]" : "");
  }

  // Connect to Wi-Fi
  connectWiFi();

  // Sample initial reading immediately on boot
  int initial_adc = 0, initial_mv = 0;
  readCalibratedSoilADC(initial_adc, initial_mv);
  float initial_pct = calculateMoisturePercentage(initial_adc);
  Serial.printf("[SOIL_JSON] {\"raw_adc\":%d,\"voltage_mv\":%d,\"moisture_pct\":%.1f,\"adc_pin\":%d}\n",
                initial_adc, initial_mv, initial_pct, soilAdcPin);
  sendTelemetryToBackend(initial_adc, initial_mv, initial_pct);
  lastTelemetryTime = millis();
}

void processSerialCommands() {
  while (Serial.available() > 0) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd.startsWith("SET_PIN:")) {
      int p = cmd.substring(8).toInt();
      if (isValidAdc1Pin(p) && p != soilAdcPin) {
        soilAdcPin = p;
        emaAdc = -1.0f;
        emaMv  = -1.0f;
        Serial.printf("[SYNC] USB Serial switched active pin -> GPIO %d\n", soilAdcPin);
      }
    }
  }
}

void loop() {
  processSerialCommands();

  // Maintain Wi-Fi connection asynchronously without blocking sensor sampling
  if (WiFi.status() != WL_CONNECTED) {
    static unsigned long lastReconnect = 0;
    static int retryCount = 0;
    if (millis() - lastReconnect >= 6000) {
      lastReconnect = millis();
      retryCount++;
      Serial.println("[WIFI] Hotspot unavailable. Reconnecting in background (USB Serial telemetry active)...");
      if (retryCount >= 3) {
        retryCount = 0;
        WiFi.disconnect(false);
        delay(50);
        WiFi.begin(primary_ssid, password);
      } else {
        WiFi.reconnect();
      }
    }
  }

  // Always sample & emit Soil Telemetry every 2 seconds (both USB Serial + Wi-Fi HTTP)
  unsigned long currentMillis = millis();
  if (currentMillis - lastTelemetryTime >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryTime = currentMillis;

    // 1. Read calibrated ADC & millivolts
    int raw_adc = 0, voltage_mv = 0;
    readCalibratedSoilADC(raw_adc, voltage_mv);

    // 2. Compute calibrated moisture percentage
    float moisture_pct = calculateMoisturePercentage(raw_adc);

    // 3. Determine status label
    const char* status_label = "OPTIMAL";
    if (moisture_pct < 30.0f) {
      status_label = "LOW (ALERT THRESHOLD REACHED)";
    } else if (moisture_pct > 75.0f) {
      status_label = "SATURATED / HIGH";
    }

    Serial.printf("[SOIL_JSON] {\"raw_adc\":%d,\"voltage_mv\":%d,\"moisture_pct\":%.1f,\"adc_pin\":%d}\n",
                  raw_adc, voltage_mv, moisture_pct, soilAdcPin);
    Serial.printf("[SOIL TELEMETRY] Raw ADC: %d (%d mV | GPIO %d) | Moisture: %.1f%% | Status: %s\n",
                  raw_adc, voltage_mv, soilAdcPin, moisture_pct, status_label);

    // 4. Send to Backend over Wi-Fi if connected
    if (WiFi.status() == WL_CONNECTED) {
      sendTelemetryToBackend(raw_adc, voltage_mv, moisture_pct);
    }
  }

  delay(80);
}
