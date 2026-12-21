# AgriNova Smart Farm Care

Full-stack smart agriculture web application with:
- **AI Crop Doctor** — MobileNetV2 + visual leaf/pest analysis with biological plant-first guardrail & conditional diseased-image storage
- **Smart Watering Advisor** — 14-crop evapotranspiration model + ESP32 soil moisture 1-minute telemetry logging
- **Interactive Farm Map, Weather & 6-Language Support** (EN, TA, HI, TE, KN, ML)
- **Live Push & Alert Notifications** (`ntfy.sh`, Browser Push, Webhook)
- **Cloud Ready** — Production WSGI (`gunicorn` / `waitress`) + CPU PyTorch Docker container
