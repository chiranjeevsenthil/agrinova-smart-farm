-- AgriNova SQLite Database Schema
-- Lightweight, local, zero-maintenance database

-- 1. Soil Moisture Telemetry
CREATE TABLE IF NOT EXISTS soil_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    raw_adc INTEGER NOT NULL,
    moisture_pct REAL NOT NULL,
    is_low INTEGER DEFAULT 0,
    voltage_mv INTEGER DEFAULT 0,
    adc_pin INTEGER DEFAULT 34
);

-- 2. Camera Captures & AI Detection Events
-- Policy: image_path is NULL for healthy plants (image discarded to save storage)
CREATE TABLE IF NOT EXISTS camera_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    capture_type TEXT NOT NULL,          -- 'auto_3h' or 'manual_web'
    crop_detected TEXT,                  -- 'Tomato', 'Potato', 'Bell Pepper', etc.
    disease_label TEXT,                  -- Disease class or 'Healthy'
    confidence REAL,                     -- Prediction confidence %
    is_diseased INTEGER DEFAULT 0,       -- 1 if disease detected, 0 if healthy
    is_pest INTEGER DEFAULT 0,           -- 1 if pest detected, 0 otherwise
    pest_label TEXT,                     -- Identified pest name
    image_path TEXT                      -- File path inside uploads/diseased_crops/ (NULL if healthy)
);

-- 3. In-App Notifications
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    type TEXT NOT NULL,                  -- 'alert', 'warning', 'info', 'success'
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    is_read INTEGER DEFAULT 0
);

-- 4. System Settings
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- 5. Users & Sessions (End-to-End Authentication)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT DEFAULT 'farmer',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME DEFAULT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- DHT11 Environmental Telemetry (Air Temperature & Relative Humidity ONLY)
CREATE TABLE IF NOT EXISTS environment_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    temperature_c REAL,
    humidity_pct REAL,
    is_valid INTEGER DEFAULT 1,
    error_reason TEXT DEFAULT '',
    board_id TEXT DEFAULT 'soil-node-01',
    sensor_pin INTEGER DEFAULT 27,
    field_id INTEGER DEFAULT NULL,
    user_id INTEGER DEFAULT NULL
);

-- Farmer Fields & Crop Threshold Configuration
CREATE TABLE IF NOT EXISTS fields (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    field_name TEXT NOT NULL DEFAULT 'Main Field',
    crop_type TEXT NOT NULL DEFAULT 'tomato',
    growth_stage TEXT NOT NULL DEFAULT 'vegetative',
    moisture_min REAL DEFAULT NULL,
    moisture_max REAL DEFAULT NULL,
    soil_type TEXT DEFAULT '',
    board_cam_id TEXT DEFAULT 'esp32-cam-01',
    board_soil_id TEXT DEFAULT 'soil-node-01',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id INTEGER PRIMARY KEY,
    email TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    farm_name TEXT DEFAULT '',
    farm_location TEXT DEFAULT '',
    farm_size_acres REAL DEFAULT 0,
    primary_crops TEXT DEFAULT '',
    soil_type TEXT DEFAULT '',
    preferred_theme TEXT DEFAULT 'emerald',
    preferred_lang TEXT DEFAULT 'en',
    last_login_at DATETIME,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_chat_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    sender TEXT NOT NULL,
    content TEXT NOT NULL,
    category TEXT DEFAULT 'general',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    details TEXT DEFAULT '',
    ip_address TEXT DEFAULT '',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 6. AI Disease Knowledge Database (50+ crop conditions)
CREATE TABLE IF NOT EXISTS ai_disease_catalog (
    label_key TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    crop TEXT NOT NULL,
    pathogen TEXT,
    severity TEXT,
    is_diseased INTEGER DEFAULT 1,
    symptoms TEXT,
    treatment TEXT,
    organic_treatment TEXT,
    prevention TEXT,
    favorable_conditions TEXT,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 7. AI Pest Entomology Database
CREATE TABLE IF NOT EXISTS ai_pest_catalog (
    pest_key TEXT PRIMARY KEY,
    pest_name TEXT NOT NULL,
    scientific_name TEXT,
    risk_level TEXT,
    target_crops TEXT,
    damage TEXT,
    treatment TEXT,
    organic_control TEXT,
    prevention TEXT,
    traps_and_lures TEXT,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 8. AI Scan Feedback (Human-in-the-loop accuracy log)
CREATE TABLE IF NOT EXISTS ai_scan_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    event_id INTEGER,
    predicted_label TEXT NOT NULL,
    user_corrected_label TEXT,
    is_accurate INTEGER DEFAULT 1,
    notes TEXT,
    user_id INTEGER DEFAULT NULL
);

-- 9. AI Visual Feature Signatures (Links image color/lesion cues to expanded catalog)
CREATE TABLE IF NOT EXISTS ai_visual_signatures (
    label_key TEXT PRIMARY KEY,
    signature_type TEXT NOT NULL,   -- 'disease' or 'pest'
    dominant_cue TEXT NOT NULL,     -- 'necrotic_brown', 'chlorotic_yellow', 'powdery_white', 'rust_orange', 'water_soaked_dark', 'purple_red', 'mosaic_mottled', 'healthy_green', 'shot_hole', 'silver_scrape', 'tunnel_mine', 'cottony_wax'
    secondary_cue TEXT DEFAULT '',
    target_crop TEXT DEFAULT '',
    notes TEXT DEFAULT ''
);

-- Default Settings Pre-population
INSERT OR IGNORE INTO settings (key, value) VALUES ('camera_ip', '10.227.27.117');
INSERT OR IGNORE INTO settings (key, value) VALUES ('moisture_threshold', '30');
INSERT OR IGNORE INTO settings (key, value) VALUES ('soil_adc_pin', '34');
INSERT OR IGNORE INTO settings (key, value) VALUES ('auto_interval_hours', '3');
INSERT OR IGNORE INTO settings (key, value) VALUES ('monitoring_active', '1');
INSERT OR IGNORE INTO settings (key, value) VALUES ('npk_status', 'DISABLED_FUTURE');

-- Initial System Notifications
INSERT OR IGNORE INTO notifications (type, title, message) 
VALUES ('info', 'ESP32-CAM Registered', 'Camera node initialized on http://10.227.27.117 (GC2145 2MP Sensor).');
INSERT OR IGNORE INTO notifications (type, title, message) 
VALUES ('warning', 'Soil Node Awaiting Setup', 'ESP32-WROOM-32E (Sri Eshwar IoT-U1.0) will be configured in Stage 6.');
INSERT OR IGNORE INTO notifications (type, title, message) 
VALUES ('info', 'NPK Module Status', 'NPK Sensor physically disabled. Future integration architecture active.');
