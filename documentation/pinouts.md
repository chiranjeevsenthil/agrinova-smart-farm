# AgriNova Hardware Pinouts & Wiring Guide

This guide provides exact pin connections, voltage specifications, and electrical schematics for the microcontrollers and sensors deployed in the **AgriNova** smart farming platform.

---

## 1. Node A: ESP32-CAM (AI-Thinker Module on COM3)

The AI-Thinker ESP32-CAM captures high-resolution plant imagery and provides a 30 FPS QVGA MJPEG live stream over 2.4 GHz local Wi-Fi.

### Onboard Camera Pinout (OmniVision OV2640 / GalaxyCore GC2145)
| Camera Signal | ESP32 GPIO Pin | Function |
|:---|:---|:---|
| **D0** | GPIO 5 | Parallel Data Bit 0 |
| **D1** | GPIO 18 | Parallel Data Bit 1 |
| **D2** | GPIO 19 | Parallel Data Bit 2 |
| **D3** | GPIO 21 | Parallel Data Bit 3 |
| **D4** | GPIO 36 | Parallel Data Bit 4 |
| **D5** | GPIO 39 | Parallel Data Bit 5 |
| **D6** | GPIO 34 | Parallel Data Bit 6 |
| **D7** | GPIO 35 | Parallel Data Bit 7 |
| **XCLK** | GPIO 0 | Master External Clock (10 MHz) |
| **PCLK** | GPIO 22 | Pixel Clock |
| **VSYNC** | GPIO 25 | Vertical Sync Frame Signal |
| **HREF** | GPIO 23 | Horizontal Reference Signal |
| **SIOD** | GPIO 26 | SCCB / I2C Data Line |
| **SIOC** | GPIO 27 | SCCB / I2C Clock Line |
| **PWDN** | GPIO 32 | Power Down Control |
| **FLASH LED**| GPIO 4 | Ultra-Bright White Flash Illuminator |

### Power Supply & Flashing Connections
- **VCC:** 5V DC (Minimum 2A recommended to prevent brownouts during Wi-Fi transmission).
- **GND:** Common ground with power supply.
- **Flashing / Download Mode:** Connect **IO0 to GND** before power cycling into UART download mode. Remove IO0 jumper for normal SPI boot mode (`0x13`).

---

## 2. Node B: Sri Eshwar IoT-U1.0 Soil Moisture Node (ESP32-WROOM-32E on COM4)

The Sri Eshwar IoT-U1.0 board monitors real-time volumetric soil moisture using an analog capacitive soil moisture sensor.

### Critical ADC Architecture Requirement
The ESP32 microcontroller features two separate Analog-to-Digital Converter peripherals:
- **ADC2:** Shared internally with the 2.4 GHz Wi-Fi radio baseband. When Wi-Fi is actively transmitting, the ESP32 Wi-Fi driver takes exclusive ownership of ADC2, rendering GPIOs 0, 2, 4, 12, 13, 14, 15, 25, 26, and 27 unable to perform reliable analog reads.
- **ADC1:** Fully independent from the Wi-Fi subsystem. Always safe for continuous analog sensing.

### Capacitive Soil Moisture Sensor V2.0 Wiring
| Sensor Pin | ESP32 Pin | Description |
|:---|:---|:---|
| **VCC** | **3V3** | Sensor Power Supply (keeps AOUT safely inside 0–3.3V ADC range) |
| **GND** | **GND** | Ground Reference |
| **AOUT** | **GPIO 34 (ADC1_CH6)** | Analog Voltage Output |

### DHT11 Temperature & Relative Humidity Wiring
| DHT11 Pin | ESP32 Pin | Description |
|:---|:---|:---|
| **VCC (+)** | **3V3** | 3.3V Power Supply |
| **DATA (S)** | **GPIO 27** | Single-wire Digital Data Signal |
| **GND (-)** | **GND** | Ground Reference |

> **Important Board Marking Warning:** Do **not** confuse **GPIO 27** with **GPIO 9**. On some expansion boards, a printed `9` is a physical row/position marking, whereas internal ESP32 GPIO 9 is wired to SPI Flash and must never be used.

### Calibration Reference
- Formula: `Moisture (%) = ((Dry Value - Current Value) / (Dry Value - Wet Value)) × 100` (clamped 0–100%)
- **Default Dry Baseline (0%):** Raw ADC ≈ **3450** (adjustable per sensor & pot soil)
- **Default Wet Baseline (100%):** Raw ADC ≈ **1350** (adjustable per sensor & pot soil)
- 32-sample trimmed averaging + EMA smoothing is applied in firmware; note calibrated `%` is an application index, not lab volumetric water content (VWC) without gravimetric soil calibration.

---

## 3. Decoupled NPK Sensor Architecture (Future Plug-In)

| Probe Signal | Sri Eshwar Board Header | Hardware State |
|:---|:---|:---|
| **RS485 A (+)** | Terminal Header A | Physically Unconnected |
| **RS485 B (-)** | Terminal Header B | Physically Unconnected |
| **VCC (5V-12V)** | Power Bus | Disabled |
| **GND** | GND | Common Ground |

> **Notice:** The NPK hardware interface is safely decoupled. The web dashboard permanently displays `NPK SENSOR NOT CONNECTED – FUTURE INTEGRATION` until physical sensor hardware is procured and commissioned.
