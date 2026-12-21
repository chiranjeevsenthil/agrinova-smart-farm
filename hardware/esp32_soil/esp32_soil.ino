/*
 * =========================================================================
 * AgriNova - Board 2: Sensor ESP32 (Capacitive Soil Moisture V2.0 + DHT11)
 * Hardware: ESP32 Development Board (38-pin / Sri Eshwar IoT-U1.0)
 * Required Libraries (Arduino Library Manager):
 *   1. "DHT sensor library" by Adafruit
 *   2. "Adafruit Unified Sensor" by Adafruit
 *   (WiFi.h and HTTPClient.h are built into the ESP32 Arduino Core)
 *
 * EXACT HARDWARE CONNECTIONS:
 *   1. Capacitive Soil Moisture Sensor V2.0:
 *        VCC  --> ESP32 3V3   (Keeps analog voltage strictly within safe 0-3.3V ADC range)
 *        GND  --> ESP32 GND
 *        AOUT --> ESP32 GPIO34 (ADC1_CH6 - works reliably while Wi-Fi is active)
 *
 *   2. DHT11 Temperature & Humidity Sensor:
 *        VCC (+)  --> ESP32 3V3
 *        DATA (S) --> ESP32 GPIO27
 *        GND (-)  --> ESP32 GND
 *
 * CRITICAL BOARD MARKING NOTE:
 *   - Do NOT confuse GPIO27 with GPIO9!
 *   - On some expansion boards, a printed label "9" is only a physical board row
 *     or pin position number. GPIO9 on ESP32 is internal SPI Flash memory and must
 *     NEVER be connected or used in code. Use GPIO27 for DHT11 DATA!
 *
 * NOTE ON CALIBRATION:
 *   Moisture (%) = ((Dry Value - Current Value) / (Dry Value - Wet Value)) * 100
 *   Clamped to 0..100%. This gives an application-level calibrated index (not
 *   scientific volumetric water content VWC without soil-specific lab calibration).
 * =========================================================================
 */

#include <WiFi.h>
#include <esp_wifi.h>
#include <HTTPClient.h>
#include <DHT.h>
#include <math.h>

// ==========================================
// 1. Wi-Fi & Python Backend Configuration
// ==========================================
const char* primary_ssid = "chiranjeev"; // 2.4 GHz Wi-Fi SSID
const char* password     = "12223333";

// Unique identifier so backend keeps Board 2 separate from Board 1 (ESP32-CAM)
const char* BOARD_ID     = "soil-node-01";

// Local Python Backend URL on the same Wi-Fi network (update IP if hotspot IP changes)
const char* server_url   = "http://10.189.226.169:5000/api/soil/reading";

// ==========================================
// 2. Exact GPIO Pin Definitions (DO NOT MODIFY)
// ==========================================
int soilAdcPin         = 34; // GPIO34 (ADC1_CH6) for Soil Moisture AOUT
const int DHT_DATA_PIN = 27; // GPIO27 for DHT11 DATA (NOT GPIO9)
#define DHTTYPE DHT11
const int STATUS_LED_PIN = 2;

DHT dht(DHT_DATA_PIN, DHTTYPE);

// ==========================================
// 3. Configurable Calibration & Timing
// ==========================================
// Initial factory estimates for Capacitive Soil Moisture Sensor V2.0 on 3.3V:
// Adjust using dry-soil (air/dry pot) & wet-soil/water measurements in Serial Monitor or Website.
int adcDryBaseline = 3450; // Raw ADC in dry soil / dry air (0%)
int adcWetBaseline = 1350; // Raw ADC in saturated wet soil / water (100%)

// Sensible telemetry update interval (15 seconds keeps dashboard live & respects DHT11 2s+ cooldown)
const unsigned long TELEMETRY_INTERVAL_MS = 15000UL;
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

void onWiFiEvent(WiFiEvent_t event, WiFiEventInfo_t info) {
  if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    Serial.printf("\n[WIFI] Disconnected! Reason: %d\n", info.wifi_sta_disconnected.reason);
  } else if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
    Serial.printf("\n[WIFI] Connected! IP: %s\n", WiFi.localIP().toString().c_str());
  }
}

void connectWiFi() {
  Serial.println("\n[WIFI] Scanning 2.4 GHz Wi-Fi networks...");
  WiFi.onEvent(onWiFiEvent);
  WiFi.disconnect(true, true);
  delay(200);
  WiFi.mode(WIFI_STA);
  esp_wifi_set_country_code("IN", true);
  WiFi.setAutoReconnect(true);
  WiFi.persistent(false);
  WiFi.setSleep(false);

  int n = WiFi.scanNetworks();
  String selected_ssid = "";
  String target_lower = String(primary_ssid);
  target_lower.toLowerCase();
  for (int i = 0; i < n; ++i) {
    String found = WiFi.SSID(i);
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
    digitalWrite(STATUS_LED_PIN, !digitalRead(STATUS_LED_PIN));
    delay(400);
    Serial.print(".");
    attempts++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    digitalWrite(STATUS_LED_PIN, HIGH);
    Serial.printf("\n[WIFI] Connected! Board IP: http://%s\n", WiFi.localIP().toString().c_str());
  } else {
    digitalWrite(STATUS_LED_PIN, LOW);
    Serial.println("\n[WIFI] Hotspot offline right now. Background reconnect active.");
  }
}

// Reads GPIO34 with 32-sample trimmed averaging + EMA smoothing and validates disconnection
bool readSoilSensor(int &out_adc, int &out_mv, String &errMsg) {
  const int NUM_SAMPLES = 32;
  const int TRIM = 6;
  int raw_samples[NUM_SAMPLES];
  int mv_samples[NUM_SAMPLES];

  for (int i = 0; i < NUM_SAMPLES; i++) {
    raw_samples[i] = analogRead(soilAdcPin);
    mv_samples[i]  = analogReadMilliVolts(soilAdcPin);
    delay(3);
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

  // Check electrical disconnection or shorted input before smoothing
  if (trimmedAdc <= 40.0f || trimmedAdc >= 4092.0f) {
    errMsg = "Soil probe disconnected or shorted (ADC rail limit)";
    out_adc = (int)roundf(trimmedAdc);
    out_mv  = (int)roundf(trimmedMv);
    return false;
  }

  // Verify ADC input voltage remains safely <= 3.3V (3300 mV)
  if (trimmedMv > 3350.0f) {
    errMsg = "ADC input exceeds safe 3.3V limit - verify VCC is on 3V3 not 5V";
    out_adc = (int)roundf(trimmedAdc);
    out_mv  = (int)roundf(trimmedMv);
    return false;
  }

  if (emaAdc < 0.0f) {
    emaAdc = trimmedAdc;
    emaMv  = trimmedMv;
  } else {
    float alpha = (fabsf(trimmedAdc - emaAdc) > 65.0f) ? 0.80f : 0.30f;
    emaAdc = alpha * trimmedAdc + (1.0f - alpha) * emaAdc;
    emaMv  = alpha * trimmedMv  + (1.0f - alpha) * emaMv;
  }

  out_adc = (int)roundf(emaAdc);
  out_mv  = (int)roundf(emaMv);
  errMsg = "";
  return true;
}

// Exact formula: Moisture (%) = ((Dry Value - Current Value) / (Dry Value - Wet Value)) * 100
float calculateMoisturePercentage(int raw_adc) {
  int dryVal = adcDryBaseline;
  int wetVal = adcWetBaseline;
  if (abs(dryVal - wetVal) < 350) {
    dryVal = 3450;
    wetVal = 1350;
  }
  float pct = ((float)(dryVal - raw_adc) / (float)(dryVal - wetVal)) * 100.0f;
  return constrain(pct, 0.0f, 100.0f);
}

// Reads DHT11 temperature (C) and air humidity (%) on GPIO27 with strict validation
bool readDht11Sensor(float &out_temp_c, float &out_hum_pct, String &errMsg) {
  float h = dht.readHumidity();
  float t = dht.readTemperature(); // Celsius

  if (isnan(h) || isnan(t)) {
    errMsg = "DHT11 read failed (NaN) - check GPIO27 DATA wire & 3V3";
    return false;
  }
  if (t < -10.0f || t > 60.0f || h < 5.0f || h > 99.0f) {
    errMsg = "DHT11 reading out of valid range";
    return false;
  }
  out_temp_c  = t;
  out_hum_pct = h;
  errMsg = "";
  return true;
}

void sendCombinedTelemetry(bool soilValid, int raw_adc, int voltage_mv, float moisture_pct, const String &soilErr,
                           bool dhtValid, float tempC, float humPct, const String &dhtErr) {
  // Build clean JSON matching Python backend /api/soil/reading
  char tempBuf[16];
  char humBuf[16];
  if (dhtValid) {
    snprintf(tempBuf, sizeof(tempBuf), "%.1f", tempC);
    snprintf(humBuf, sizeof(humBuf), "%.1f", humPct);
  } else {
    snprintf(tempBuf, sizeof(tempBuf), "null");
    snprintf(humBuf, sizeof(humBuf), "null");
  }

  char jsonBuffer[420];
  snprintf(jsonBuffer, sizeof(jsonBuffer),
           "{\"board_id\":\"%s\",\"raw_adc\":%d,\"voltage_mv\":%d,\"moisture_pct\":%.1f,\"adc_pin\":%d,\"soil_valid\":%s,"
           "\"dht11\":{\"temperature_c\":%s,\"humidity_pct\":%s,\"valid\":%s,\"pin\":%d,\"error\":\"%s\"}}",
           BOARD_ID,
           raw_adc, voltage_mv, moisture_pct, soilAdcPin, soilValid ? "true" : "false",
           tempBuf, humBuf, dhtValid ? "true" : "false", DHT_DATA_PIN,
           dhtValid ? "" : dhtErr.c_str());

  // Always print JSON to Serial so optional USB Serial bridge works seamlessly too
  Serial.printf("[SOIL_JSON] %s\n", jsonBuffer);

  if (soilValid) {
    Serial.printf("[SOIL GPIO%d] ADC: %d (%d mV) | Moisture: %.1f%% (Dry=%d, Wet=%d)\n",
                  soilAdcPin, raw_adc, voltage_mv, moisture_pct, adcDryBaseline, adcWetBaseline);
  } else {
    Serial.printf("[SOIL ERROR] %s (ADC=%d)\n", soilErr.c_str(), raw_adc);
  }
  if (dhtValid) {
    Serial.printf("[DHT11 GPIO%d] Air Temp: %.1f C | Air Humidity: %.1f%%\n", DHT_DATA_PIN, tempC, humPct);
  } else {
    Serial.printf("[DHT11 ERROR] %s\n", dhtErr.c_str());
  }

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[HTTP WARN] Wi-Fi offline; telemetry queued for next cycle.");
    return;
  }

  digitalWrite(STATUS_LED_PIN, LOW);
  HTTPClient http;
  http.begin(server_url);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Board-ID", BOARD_ID);
  http.setTimeout(5000);

  int httpCode = http.POST(jsonBuffer);
  if (httpCode > 0) {
    String response = http.getString();
    Serial.printf("[HTTP %d] %s\n", httpCode, response.c_str());

    // Sync calibration baselines from website if updated by farmer
    int remoteDry = extractJsonInt(response, "dry_adc", adcDryBaseline);
    int remoteWet = extractJsonInt(response, "wet_adc", adcWetBaseline);
    if (abs(remoteDry - remoteWet) >= 350) {
      adcDryBaseline = remoteDry;
      adcWetBaseline = remoteWet;
    }
  } else {
    Serial.printf("[HTTP ERROR] %s\n", http.errorToString(httpCode).c_str());
  }
  http.end();
  digitalWrite(STATUS_LED_PIN, HIGH);
}

void setup() {
  Serial.begin(115200);
  delay(800);

  pinMode(STATUS_LED_PIN, OUTPUT);
  digitalWrite(STATUS_LED_PIN, LOW);

  // Configure ESP32 ADC1 for 12-bit (0-4095) and 3.3V full-scale attenuation
  analogSetAttenuation(ADC_11db);
  analogReadResolution(12);

  // Initialize DHT11 on GPIO27 (allow 1.5s stabilization after power-up)
  dht.begin();
  delay(1500);

  Serial.println("\n==============================================================");
  Serial.println("  AgriNova Sensor Node (Board 2: Soil GPIO34 + DHT11 GPIO27)  ");
  Serial.println("==============================================================");

  connectWiFi();

  int adc = 0, mv = 0;
  String soilErr, dhtErr;
  bool soilOk = readSoilSensor(adc, mv, soilErr);
  float pct = soilOk ? calculateMoisturePercentage(adc) : 0.0f;

  float tC = 0.0f, hPct = 0.0f;
  bool dhtOk = readDht11Sensor(tC, hPct, dhtErr);

  sendCombinedTelemetry(soilOk, adc, mv, pct, soilErr, dhtOk, tC, hPct, dhtErr);
  lastTelemetryTime = millis();
}

void loop() {
  // Non-blocking Wi-Fi auto-reconnect
  if (WiFi.status() != WL_CONNECTED) {
    static unsigned long lastReconnect = 0;
    if (millis() - lastReconnect >= 6000) {
      lastReconnect = millis();
      Serial.println("[WIFI] Reconnecting...");
      WiFi.reconnect();
    }
  }

  unsigned long now = millis();
  if (now - lastTelemetryTime >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryTime = now;

    int adc = 0, mv = 0;
    String soilErr, dhtErr;
    bool soilOk = readSoilSensor(adc, mv, soilErr);
    float pct = soilOk ? calculateMoisturePercentage(adc) : 0.0f;

    float tC = 0.0f, hPct = 0.0f;
    bool dhtOk = readDht11Sensor(tC, hPct, dhtErr);

    sendCombinedTelemetry(soilOk, adc, mv, pct, soilErr, dhtOk, tC, hPct, dhtErr);
  }

  delay(100);
}
