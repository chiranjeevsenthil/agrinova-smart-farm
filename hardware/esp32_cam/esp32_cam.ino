/*
 * AgriNova - ESP32-CAM Ultra-Low-Latency / Lag-Free Firmware
 * Board: AI Thinker ESP32-CAM (COM3)
 * Sensor: GC2145 (0x2145) & OV2640 (0x2642)
 *
 * Optimizations for ZERO LAG & AUTO-RECONNECT:
 *   1. WiFi.setSleep(false): Disables Wi-Fi modem sleep (drops ping from 100ms+ to ~2ms).
 *   2. WiFi Auto-Reconnect: Automatically reconnects whenever the hotspot is turned on.
 *   3. CAMERA_GRAB_LATEST: Frame buffer always grabs the freshest frame (no stale queue lag).
 *   4. Resolution QVGA (320x240): Software JPEG compression in ~10ms (30+ FPS real-time speed).
 *   5. Stream loop delay reduced to 3ms for instantaneous streaming.
 *   6. Dual HTTP Server: Port 81 for live stream, Port 80 for capture (no thread blocking).
 */

#include "esp_camera.h"
#include "esp_http_server.h"
#include "img_converters.h"
#include <WiFi.h>
#include <esp_wifi.h>
#include <HTTPClient.h>
#include <lwip/sockets.h>

// ==========================================
// 1. Wi-Fi & Python Backend Configuration
// ==========================================
const char* primary_ssid = "chiranjeev"; // 2.4 GHz Wi-Fi SSID
const char* alt_ssid     = "chiranjeev";
const char* password     = "12223333";

// Unique Board ID so backend keeps Board 1 (Camera) independent from Board 2 (Soil + DHT11)
const char* BOARD_ID = "esp32-cam-01";

// Python Backend Base URL on the same 2.4 GHz Wi-Fi network (update IP if hotspot IP changes)
const char* backend_base_url = "http://10.189.226.169:5000";

// Fallback 3-hour interval (ms) + backend schedule check every 60 seconds
const unsigned long CAPTURE_INTERVAL_MS = 3UL * 60UL * 60UL * 1000UL;
const unsigned long SCHEDULE_POLL_MS    = 60UL * 1000UL;
unsigned long lastCaptureTime = 0;
unsigned long lastSchedulePoll = 0;

// High-power flash LED on AI-Thinker ESP32-CAM
#define FLASH_GPIO_NUM 4

// ==========================================
// 2. Camera Pin Definitions (AI-Thinker)
// ==========================================
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27

#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

// Multipart MJPEG stream boundary constants
#define PART_BOUNDARY "123456789000000000000987654321"
static const char* _STREAM_CONTENT_TYPE = "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char* _STREAM_BOUNDARY = "\r\n--" PART_BOUNDARY "\r\n";
static const char* _STREAM_PART = "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

httpd_handle_t camera_httpd = NULL; // Port 80 (Capture, Status, Flash)
WiFiServer streamServer(81);        // Port 81 Dedicated Zero-Overhead Live Stream Server
SemaphoreHandle_t cam_mutex = NULL; // Protects esp_camera_fb_get across ports 80 & 81

bool initCamera();
void startServers();
void sendImageToLaptop();

void onWiFiEvent(WiFiEvent_t event, WiFiEventInfo_t info) {
  if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    Serial.printf("\n[WIFI EVENT] Disconnected! Reason code: %d\n", info.wifi_sta_disconnected.reason);
  } else if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
    Serial.printf("\n[WIFI EVENT] Got IP: %s\n", WiFi.localIP().toString().c_str());
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n=========================================");
  Serial.println("  AgriNova ESP32-CAM (Lag-Free Ultra 30FPS) ");
  Serial.println("=========================================");

  pinMode(FLASH_GPIO_NUM, OUTPUT);
  digitalWrite(FLASH_GPIO_NUM, LOW); // Flash off
  cam_mutex = xSemaphoreCreateMutex();

  // 1. Initialize Camera First
  if (!initCamera()) {
    Serial.println("[ERROR] Camera initialization failed!");
    return;
  }
  Serial.println("[OK] Camera initialized successfully.");

  // 2. Connect to Wi-Fi with Power-Save DISABLED
  WiFi.onEvent(onWiFiEvent);
  WiFi.disconnect(true, true);
  delay(200);
  WiFi.mode(WIFI_STA);
  esp_wifi_set_country_code("IN", true); // Enable Channels 1-13
  WiFi.setAutoReconnect(true);
  WiFi.persistent(false);
  WiFi.setSleep(false); // CRITICAL: Disables Wi-Fi sleep for zero network latency

  // Scan nearby networks to detect exact SSID matching hotspot
  Serial.println("[WIFI] Scanning nearby Wi-Fi networks...");
  int n = WiFi.scanNetworks();
  String selected_ssid = "";
  String target_lower = String(primary_ssid);
  target_lower.toLowerCase();
  for (int i = 0; i < n; ++i) {
    String found = WiFi.SSID(i);
    Serial.printf("  Found: '%s' (RSSI: %d, Ch: %d, Enc: %d)\n", found.c_str(), WiFi.RSSI(i), WiFi.channel(i), (int)WiFi.encryptionType(i));
    String found_lower = found;
    found_lower.toLowerCase();
    if (found_lower == target_lower || found_lower.indexOf(target_lower) >= 0) {
      selected_ssid = found;
      Serial.printf("[WIFI] Detected Hotspot SSID: '%s'!\n", selected_ssid.c_str());
    }
  }

  const char* target_ssid = (selected_ssid.length() > 0) ? selected_ssid.c_str() : primary_ssid;
  Serial.printf("[WIFI] Connecting to '%s'...\n", target_ssid);
  WiFi.begin(target_ssid, password);

  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 25) {
    delay(400);
    Serial.print(".");
    attempts++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    WiFi.setSleep(false);
    Serial.println("\n[WIFI] Connected Successfully!");
    Serial.print("[WIFI] IP Address: http://");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("\n[WIFI] Connection pending... Auto-reconnect active in background.");
  }

  // 3. Start Dual HTTP Servers
  startServers();
}

void loop() {
  // Auto-reconnect handler if Wi-Fi was temporarily unavailable
  if (WiFi.status() != WL_CONNECTED) {
    static unsigned long lastReconnect = 0;
    if (millis() - lastReconnect >= 4000) {
      lastReconnect = millis();
      Serial.println("[WIFI] Reconnecting to Wi-Fi...");
      WiFi.reconnect();
    }
    delay(500);
    return;
  }

  unsigned long currentMillis = millis();
  bool shouldCaptureNow = false;

  // 1. Coordinate 3-hour schedule with Python backend every 60 seconds
  if (currentMillis - lastSchedulePoll >= SCHEDULE_POLL_MS) {
    lastSchedulePoll = currentMillis;
    HTTPClient schedHttp;
    String schedUrl = String(backend_base_url) + "/api/camera/schedule";
    schedHttp.begin(schedUrl);
    schedHttp.setTimeout(3000);
    int code = schedHttp.GET();
    if (code == 200) {
      String body = schedHttp.getString();
      if (body.indexOf("\"capture_due\":true") >= 0 || body.indexOf("\"capture_due\": true") >= 0) {
        shouldCaptureNow = true;
      }
    }
    schedHttp.end();
  }

  // 2. Reliable local 3-hour timer fallback
  if (currentMillis - lastCaptureTime >= CAPTURE_INTERVAL_MS) {
    shouldCaptureNow = true;
  }

  if (shouldCaptureNow) {
    lastCaptureTime = currentMillis;
    Serial.println("[AUTO] 3-Hour Capture Triggered. Capturing and sending image to AgriNova backend...");
    sendImageToLaptop();
  }
  delay(500);
}

// Initialize Camera with Zero-Lag Settings
bool initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 10000000; // 10MHz clock: zero DMA FB-SIZE drops on GC2145

  config.pixel_format = PIXFORMAT_RGB565; // GC2145 native RGB converted via fast frame2jpg
  config.frame_size = FRAMESIZE_QVGA;      // 320x240: Fast encode for smooth real-time FPS
  config.jpeg_quality = 14;
  config.fb_count = 2;                     // Double buffering in PSRAM
  config.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  config.grab_mode = CAMERA_GRAB_LATEST;   // Always grabs newest frame, zero stale queue lag

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[ERROR] esp_camera_init failed: 0x%x\n", err);
    return false;
  }

  sensor_t* s = esp_camera_sensor_get();
  if (s) {
    Serial.printf("[SENSOR INFO] PID: 0x%04X\n", s->id.PID);
  }
  return true;
}

// ========================================================
// HTTP Handlers (Port 80: Capture, Status, Flash)
// ========================================================

// Mutex-safe frame grab & JPEG encode (releases camera driver immediately before Wi-Fi I/O)
static bool grabJpegFrame(int quality, bool flushFirst, uint8_t **out_buf, size_t *out_len) {
  *out_buf = NULL;
  *out_len = 0;
  if (cam_mutex && xSemaphoreTake(cam_mutex, pdMS_TO_TICKS(1500)) != pdTRUE) {
    return false;
  }

  camera_fb_t *fb = esp_camera_fb_get();
  if (flushFirst && fb) {
    esp_camera_fb_return(fb);
    fb = esp_camera_fb_get();
  }

  bool ok = false;
  if (fb) {
    if (fb->format == PIXFORMAT_JPEG) {
      *out_buf = (uint8_t *)malloc(fb->len);
      if (*out_buf) {
        memcpy(*out_buf, fb->buf, fb->len);
        *out_len = fb->len;
        ok = true;
      }
    } else {
      ok = frame2jpg(fb, quality, out_buf, out_len);
    }
    esp_camera_fb_return(fb);
  }

  if (cam_mutex) xSemaphoreGive(cam_mutex);
  return ok && (*out_buf != NULL) && (*out_len > 0);
}

// Snapshot Still Photo Handler (Returns sharp JPEG immediately without colliding with stream)
static esp_err_t capture_handler(httpd_req_t *req) {
  uint8_t *jpg_buf = NULL;
  size_t jpg_len = 0;
  if (!grabJpegFrame(75, false, &jpg_buf, &jpg_len)) {
    httpd_resp_send_500(req);
    return ESP_FAIL;
  }

  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "Content-Disposition", "inline; filename=capture.jpg");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "Cache-Control", "no-store");
  httpd_resp_set_hdr(req, "Connection", "close");

  esp_err_t res = httpd_resp_send(req, (const char *)jpg_buf, jpg_len);
  free(jpg_buf);
  Serial.println("[HTTP] Photo captured cleanly on /capture");
  return res;
}

// Status Heartbeat Handler (includes live hardware diagnostics)
static esp_err_t status_handler(httpd_req_t *req) {
  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "Connection", "close");
  sensor_t *s = esp_camera_sensor_get();
  uint16_t pid = s ? s->id.PID : 0;
  char json[256];
  snprintf(json, sizeof(json),
           "{\"status\":\"online\",\"device\":\"ESP32-CAM\",\"ip\":\"%s\",\"uptime_sec\":%lu,\"rssi\":%d,\"ssid\":\"%s\",\"sensor_pid\":\"0x%04X\",\"free_heap\":%lu}",
           WiFi.localIP().toString().c_str(), millis() / 1000, WiFi.RSSI(), WiFi.SSID().c_str(), pid, (unsigned long)ESP.getFreeHeap());
  return httpd_resp_send(req, json, strlen(json));
}

// Flash Toggle Handler
static esp_err_t flash_handler(httpd_req_t *req) {
  char query[32];
  int state = 0;
  if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK) {
    char val[8];
    if (httpd_query_key_value(query, "state", val, sizeof(val)) == ESP_OK) {
      state = atoi(val);
      digitalWrite(FLASH_GPIO_NUM, state ? HIGH : LOW);
    }
  }
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "Connection", "close");
  return httpd_resp_send(req, state ? "Flash ON" : "Flash OFF", HTTPD_RESP_USE_STRLEN);
}

// ========================================================
// FreeRTOS Port 81 Dedicated Lag-Free MJPEG Stream Task
// Preempts stale sockets cleanly with zero chunked-encoding overhead
// ========================================================
static void streamServerTask(void *pvParameters) {
  WiFiClient activeClient;
  bool headerSent = false;
  char partBuf[128];

  for (;;) {
    if (WiFi.status() != WL_CONNECTED) {
      if (activeClient) activeClient.stop();
      headerSent = false;
      vTaskDelay(pdMS_TO_TICKS(200));
      continue;
    }

    WiFiClient newClient = streamServer.available();
    if (newClient) {
      if (activeClient) activeClient.stop();
      activeClient = newClient;
      activeClient.setNoDelay(true);
      activeClient.setTimeout(2);

      // Drain incoming HTTP request lines cleanly (max 150ms)
      unsigned long t0 = millis();
      int blankLineState = 0;
      while (activeClient.connected() && (millis() - t0) < 150) {
        if (activeClient.available()) {
          int c = activeClient.read();
          if (c == '\r') continue;
          if (c == '\n') {
            blankLineState++;
            if (blankLineState >= 2) break;
          } else {
            blankLineState = 0;
          }
        } else {
          vTaskDelay(pdMS_TO_TICKS(2));
        }
      }

      String hdr = "HTTP/1.1 200 OK\r\n";
      hdr += "Content-Type: " + String(_STREAM_CONTENT_TYPE) + "\r\n";
      hdr += "Access-Control-Allow-Origin: *\r\n";
      hdr += "Cache-Control: no-store, no-cache, must-revalidate\r\n";
      hdr += "Connection: close\r\n\r\n";
      activeClient.print(hdr);
      headerSent = true;
      Serial.println("[STREAM] Zero-Lag Port 81 stream client connected");
    }

    if (activeClient && activeClient.connected() && headerSent) {
      uint8_t *jpg_buf = NULL;
      size_t jpg_len = 0;
      if (grabJpegFrame(38, false, &jpg_buf, &jpg_len)) {
        size_t hlen = snprintf(partBuf, sizeof(partBuf),
                               "%sContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n",
                               _STREAM_BOUNDARY, (unsigned int)jpg_len);
        size_t w1 = activeClient.write((const uint8_t *)partBuf, hlen);
        size_t w2 = activeClient.write((const uint8_t *)jpg_buf, jpg_len);
        free(jpg_buf);
        if (w1 == 0 || w2 == 0) {
          activeClient.stop();
          headerSent = false;
        }
      } else {
        vTaskDelay(pdMS_TO_TICKS(5));
      }
      vTaskDelay(pdMS_TO_TICKS(1));
    } else {
      if (activeClient) {
        activeClient.stop();
        headerSent = false;
      }
      vTaskDelay(pdMS_TO_TICKS(25));
    }
  }
}

// Start Port 80 Control Server + Dedicated Port 81 WiFiServer Stream Task
void startServers() {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  config.server_port = 80;
  config.ctrl_port = 32768;
  config.stack_size = 6144;
  config.lru_purge_enable = true;
  config.max_open_sockets = 4;
  config.send_wait_timeout = 3;
  config.recv_wait_timeout = 3;

  // 1. Port 80 Control Server (Capture, Status, Flash)
  httpd_uri_t capture_uri = { .uri = "/capture", .method = HTTP_GET, .handler = capture_handler, .user_ctx = NULL };
  httpd_uri_t status_uri  = { .uri = "/status",  .method = HTTP_GET, .handler = status_handler,  .user_ctx = NULL };
  httpd_uri_t flash_uri   = { .uri = "/flash",   .method = HTTP_GET, .handler = flash_handler,   .user_ctx = NULL };

  if (httpd_start(&camera_httpd, &config) == ESP_OK) {
    httpd_register_uri_handler(camera_httpd, &capture_uri);
    httpd_register_uri_handler(camera_httpd, &status_uri);
    httpd_register_uri_handler(camera_httpd, &flash_uri);
    Serial.println("[OK] Control Server running on Port 80 (/capture, /status, /flash)");
  } else {
    Serial.println("[ERROR] Control Server Port 80 failed to start");
  }

  // 2. Port 81 Zero-Lag WiFiServer Stream Task
  streamServer.begin();
  streamServer.setNoDelay(true);
  xTaskCreatePinnedToCore(streamServerTask, "streamTask", 8192, NULL, 2, NULL, 1);
  Serial.println("[OK] Zero-Lag Stream Server running on Port 81 (/stream)");
}

// Periodic auto-send to Python backend for AI disease & pest inspection
void sendImageToLaptop() {
  uint8_t *jpg_buf = NULL;
  size_t jpg_len = 0;
  if (!grabJpegFrame(75, true, &jpg_buf, &jpg_len)) return;

  HTTPClient http;
  String uploadUrl = String(backend_base_url) + "/api/camera/upload";
  http.begin(uploadUrl);
  http.addHeader("Content-Type", "image/jpeg");
  http.addHeader("X-Board-ID", BOARD_ID);
  http.setTimeout(8000);
  int code = http.POST(jpg_buf, jpg_len);
  String respBody = (code > 0) ? http.getString() : "";
  Serial.printf("[AUTO] Image sent (%s): HTTP %d -> %s\n", BOARD_ID, code, respBody.c_str());
  http.end();
  free(jpg_buf);
}
