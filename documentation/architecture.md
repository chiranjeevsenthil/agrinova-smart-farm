# AgriNova System Architecture

AgriNova is an end-to-end, edge-to-cloud AI-powered smart agriculture assistant designed for smallholder farmers and college research evaluations.

---

## 1. High-Level Dataflow

```mermaid
flowchart TD
    subgraph Edge Layer [Edge Microcontrollers 2.4 GHz Wi-Fi]
        A[ESP32-CAM AI-Thinker<br>COM3: 10.227.27.117] -->|Live MJPEG Stream Port 80/81| WEB[AgriNova Web Dashboard]
        A -->|High-Res Snapshots /capture| BE[Python Flask Backend<br>Port 5000: 10.227.27.169]
        B[Sri Eshwar IoT-U1.0 ESP32-WROOM-32E<br>COM4: 10.227.27.95] -->|HTTP POST /api/soil/reading| BE
    end

    subgraph Laptop Intelligence [Local Processing & Storage - Zero Cloud Cost]
        BE --> DB[(SQLite Database<br>agrinova.db)]
        BE --> AI[MobileNetV2 Deep Learning Engine<br>38 PlantVillage Classes + Safety Guardrail]
        AI -->|Diseased Crop Images Only| STO[uploads/diseased_crops/]
        AI -->|Healthy Crop Images| DIS[Discarded from Memory]
        BE --> NOTIF[Dynamic In-App Alerts<br>Low Moisture & Crop Disease]
    end

    subgraph Decoupled Future Layer
        NPK[NPK RS485 Sensor] -.->|Physically Disabled| NPK_MOD[NPK Software Module<br>Banner: FUTURE INTEGRATION]
    end

    subgraph Presentation Layer
        BE --> WEB
        NOTIF --> WEB
        DB --> WEB
    end
```

---

## 2. Core Architectural Principles

1. **100% Free & Open-Source:** Zero paid APIs, zero cloud subscriptions, zero external telemetry dependencies. All deep learning inference runs locally on the laptop CPU using PyTorch and Torchvision.
2. **Conditional Disk Storage Policy:**
   - **Healthy Plants:** Discarded immediately from memory once classified to conserve disk space.
   - **Diseased / Pest-Infested Plants:** Saved to `uploads/diseased_crops/` with automatic timestamps and logged into SQLite.
3. **Safety Guardrail (< 70% Confidence Threshold):**
   - Any leaf image yielding less than 70% model confidence or non-vegetation input returns `"Unable to identify reliably"` rather than risking incorrect chemical recommendations.
4. **Decoupled Future-Proof NPK Architecture:**
   - The NPK nutrient interface is physically isolated with dedicated endpoints returning HTTP 200 and explicit status `"NOT_CONNECTED"`. Zero simulated or fabricated nutrient readings are ever shown as real data.
5. **Verified Live Hardware Heartbeats:**
   - Hardware status indicators in the dashboard reflect active network pings and heartbeat responses. Devices are never displayed as online unless confirmed over the network.
