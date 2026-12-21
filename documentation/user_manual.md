# AgriNova User & Operator Manual

Welcome to **AgriNova – AI-Powered Smart Farming Assistant for Crop Disease, Pest and Soil Moisture Monitoring**.

---

## 1. System Requirements & Network Setup

### Prerequisites
- Laptop running Windows 10/11 with Python 3.12.
- 2.4 GHz Wi-Fi Hotspot (Phone or Router):
  - **SSID:** `chiranjeev`
  - **Password:** `12223333`
  - *Important:* Ensure the hotspot is operating in 2.4 GHz mode (on smartphones, enable "Maximize Compatibility" or select "2.4 GHz AP Band"). ESP32 hardware radios cannot detect 5 GHz-only Wi-Fi.

### Network Address Map
- **Laptop Host IP:** `http://10.227.27.169:5000` (Local access: `http://localhost:5000`)
- **ESP32-CAM Node:** `http://10.227.27.117`
  - Live Stream: `http://10.227.27.117/stream`
  - Snapshot Capture: `http://10.227.27.117/capture`
  - Heartbeat Status: `http://10.227.27.117/status`
- **Soil Moisture Node (Sri Eshwar IoT-U1.0):** `http://10.227.27.95`
  - Telemetry: Transmits readings every 10 seconds to `http://10.227.27.169:5000/api/soil/reading`

---

## 2. Quick-Start Guide

### Starting the AgriNova Backend Server
1. Open PowerShell or Terminal.
2. Navigate to the project root:
   ```powershell
   cd C:\Users\chira\OneDrive\Desktop\AgriNova
   ```
3. Start the Flask application:
   ```powershell
   python backend\app.py
   ```
4. Open your browser and navigate to:
   ```
   http://localhost:5000
   ```

---

## 3. Web Dashboard Features

### 1. Home Overview (`🏡 Home`)
- Displays live status pills for ESP32-CAM and Sri Eshwar IoT-U1.0 board.
- Shows current soil moisture level and quick navigation links.

### 2. Farm Dashboard (`📊 Dashboard`)
- Unified operations overview: Live camera preview, real-time moisture gauge, historical soil trend mini-chart, and recent alert log.

### 3. Crop Disease Detection (`🍃 Disease Detection`)
- **Upload Leaf Photo:** Drag-and-drop or browse an image from disk.
- **Import from ESP32-CAM:** Directly imports the freshest snapshot captured by the field camera.
- **Run AI Diagnosis:** Evaluates the leaf against 38 plant disease classes using MobileNetV2.
- **Safety Guardrail:** Ambiguous or low-confidence (<70%) images immediately display *"Unable to identify reliably"* with instructions to retake a clearer photo.

### 4. Pest Detection (`🐛 Pest Detection`)
- Analyzes leaf damage patterns and pest signatures (Aphids, Whiteflies, Caterpillars, Spider Mites) with organic and biological control recommendations.

### 5. Camera Monitoring (`📷 Camera Monitoring`)
- **Real-Time Live Video:** Continuous lag-free MJPEG stream running at 30 FPS.
- **Capture High-Res Photo:** Fetches an instant snapshot and clears stale camera frame buffers.
- **Flash Toggle:** Remotely switches the high-power onboard LED on/off for night crop monitoring.

### 6. Soil Monitoring (`💧 Soil Monitoring`)
- **Live Circular Moisture Gauge:** Updates every 6 seconds from incoming capacitive sensor telemetry.
- **Interactive Alert Threshold Slider:** Adjust between 10% and 80%. When soil moisture falls below the threshold, dynamic alerts trigger across the dashboard and in the notifications center.
- **24-Hour Timeline Chart:** Chart.js trend visualization displaying real-time moisture readings and threshold boundaries.

### 7. AI Agriculture Assistant (`🤖 AI Assistant`)
- Interactive farming chatbot providing agronomic advice on crop care, irrigation, organic fertilizers, and pest management.

### 8. Notifications & Alerts (`🔔 Notifications`)
- Centralized log of low moisture warnings, disease alerts, and storage policy confirmations. Includes a *"Clear All"* button.

### 9. Settings (`⚙️ Settings`)
- View and update camera IP address, backend server URL, and automatic capture intervals.
- Overview of project architecture and hardware specifications.

---

## 4. Hardware Calibration & Sensor Tips

- **Capacitive Soil Sensor:** Insert into moist root-zone soil avoiding direct contact between terminal wires and water.
- **Cleaning:** Wipe probe plates before season changes to avoid mineral buildup.
- **NPK Sensor Future Module:** The NPK status banner is prominently displayed. When RS485 hardware is connected in future phases, the modular architecture enables instant activation without core code rewrites.
