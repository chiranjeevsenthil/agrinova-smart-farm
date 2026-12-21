"""
AgriNova - Main Backend Server (Python Flask)
Coordinates ESP32-CAM, Soil Sensor Node, AI Detection, and Web Dashboard
"""

import os
import sys
import json
import math
import time
import threading
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone

# Include project virtual environment site-packages
VENV_PACKAGES = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".venv", "Lib", "site-packages"))
if os.path.exists(VENV_PACKAGES) and VENV_PACKAGES not in sys.path:
    sys.path.insert(0, VENV_PACKAGES)

# Include database connector
DB_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "database"))
if DB_DIR not in sys.path:
    sys.path.insert(0, DB_DIR)

import db

# Include AI Engine & Chatbot Engine
from ai_engine import ai_engine
from chatbot_engine import generate_chat_reply
from mobile_notifier import send_mobile_detection_alert

from flask import Flask, request, jsonify, send_from_directory, send_file, Response
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash

# Project Paths
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
UPLOADS_DIR = os.path.abspath(os.environ.get("AGRINOVA_UPLOADS_DIR") or os.path.join(BASE_DIR, "uploads", "diseased_crops"))
CONFIG_PATH = os.path.join(BASE_DIR, "config", "config.json")

# Ensure required directories exist
os.makedirs(UPLOADS_DIR, exist_ok=True)

# Load Configuration
def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    return {
        "camera": {"ip": "10.23.203.117", "port": 80},
        "soil": {"moisture_threshold": 30},
        "server": {"host": "0.0.0.0", "port": 5000}
    }

config = load_config()

# Initialize Flask App
app = Flask(__name__, static_folder=FRONTEND_DIR)
CORS(app)

# Ensure Database is initialized and seed default farmer account
db.init_db()
db.seed_default_user(generate_password_hash("agrinova123"))

@app.after_request
def add_no_cache_headers(response):
    """Prevent stale browser caching of HTML/CSS/JS during updates."""
    if response.mimetype in ("text/html", "text/css", "application/javascript", "text/javascript"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response

# ========================================================
# 0. AUTHENTICATION ENDPOINTS (LOGIN / REGISTER / SESSION)
# ========================================================
def _extract_bearer_token(req):
    auth = req.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth.split(" ", 1)[1].strip()
    return None

def _get_current_user():
    token = _extract_bearer_token(request)
    return db.get_user_by_token(token) if token else None

def _client_ip():
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "").split(",")[0].strip()

@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    data = request.get_json(silent=True) or {}
    identifier = db.normalize_username(data.get("username") or data.get("email") or "")
    password = data.get("password")
    if password is None:
        password = ""
    if not isinstance(password, str):
        password = str(password)

    if not identifier or not password:
        return jsonify({"status": "error", "message": "Username (or email) and password are required"}), 400

    # Collect all candidate accounts matching username or registered email (handles duplicate emails & email logins safely)
    candidates = []
    seen_ids = set()
    primary = db.get_user_by_username(identifier)
    if primary:
        candidates.append(primary)
        seen_ids.add(primary["id"])
    if "@" in identifier:
        for row in db.get_users_by_email(identifier):
            if row["id"] not in seen_ids:
                candidates.append(row)
                seen_ids.add(row["id"])

    verified = [u for u in candidates if u.get("password_hash") and check_password_hash(u["password_hash"], password)]
    if len(verified) == 1:
        user = verified[0]
    elif len(verified) > 1:
        return jsonify({
            "status": "error",
            "message": "Multiple accounts share this email and password. Please sign in using your exact username."
        }), 409
    else:
        return jsonify({"status": "error", "message": "Invalid username or password"}), 401

    db.record_user_login(user["id"], _client_ip())
    token = db.create_session(user["id"])
    full_user = db.get_user_with_profile(user["id"])
    fields = db.get_user_fields(user["id"])
    return jsonify({
        "status": "success",
        "token": token,
        "user": full_user,
        "fields": fields
    })

@app.route("/api/auth/reset-password", methods=["POST"])
def auth_reset_password():
    """Allows verified password reset using exact registered username and matching email."""
    data = request.get_json(silent=True) or {}
    username = db.normalize_username(data.get("username") or "")
    email = db.normalize_email(data.get("email") or "")
    new_pw = data.get("new_password")
    if new_pw is None:
        new_pw = ""
    if not isinstance(new_pw, str):
        new_pw = str(new_pw)

    if not username or not email:
        return jsonify({"status": "error", "message": "Enter both your registered username and email address."}), 400
    if len(new_pw) < 4:
        return jsonify({"status": "error", "message": "New password must be at least 4 characters."}), 400

    raw_user = db.get_user_by_username(username)
    if not raw_user:
        return jsonify({"status": "error", "message": "No account found matching that username and email."}), 404

    full_user = db.get_user_with_profile(raw_user["id"])
    stored_email = db.normalize_email((full_user or {}).get("profile", {}).get("email") or "")
    if not stored_email or stored_email != email:
        return jsonify({"status": "error", "message": "Username and registered email do not match."}), 403

    db.update_user_password(raw_user["id"], generate_password_hash(new_pw))
    db.insert_user_activity(raw_user["id"], "password_reset", "Reset password via username & email check", _client_ip())
    return jsonify({"status": "success", "message": "Password updated. You can now sign in with your new password."})

@app.route("/api/auth/register", methods=["POST"])
def auth_register():
    data = request.get_json(silent=True) or {}
    username = db.normalize_username(data.get("username") or "")
    full_name = (data.get("full_name") or username).strip()
    password = data.get("password")
    if password is None:
        password = ""
    if not isinstance(password, str):
        password = str(password)
    email = db.normalize_email(data.get("email") or "")
    phone = (data.get("phone") or "").strip()
    farm_name = (data.get("farm_name") or "").strip()
    farm_location = (data.get("farm_location") or "").strip()
    preferred_theme = data.get("preferred_theme") or "emerald"
    preferred_lang = data.get("preferred_lang") or "en"

    if len(username) < 3:
        return jsonify({"status": "error", "message": "Username must be at least 3 characters"}), 400
    if any(ch.isspace() for ch in username):
        return jsonify({"status": "error", "message": "Username cannot contain spaces"}), 400
    if len(password) < 4:
        return jsonify({"status": "error", "message": "Password must be at least 4 characters"}), 400
    if email and ("@" not in email or "." not in email.split("@", 1)[-1]):
        return jsonify({"status": "error", "message": "Please enter a valid email address"}), 400

    if db.get_user_by_username(username):
        return jsonify({"status": "error", "message": "Username already exists. Try signing in instead."}), 409
    if email and db.get_users_by_email(email):
        return jsonify({"status": "error", "message": "Email is already registered to an existing account."}), 409

    try:
        uid = db.create_user(
            username, full_name, generate_password_hash(password),
            email=email, phone=phone, farm_name=farm_name,
            farm_location=farm_location, preferred_theme=preferred_theme,
            preferred_lang=preferred_lang
        )
    except Exception as exc:
        if "unique" in str(exc).lower():
            return jsonify({"status": "error", "message": "Username already exists"}), 409
        return jsonify({"status": "error", "message": "Could not register account"}), 500

    db.insert_user_activity(uid, "register", f"Registered account '{username}'", _client_ip())
    token = db.create_session(uid)
    full_user = db.get_user_with_profile(uid)
    fields = db.get_user_fields(uid)
    return jsonify({
        "status": "success",
        "token": token,
        "user": full_user,
        "fields": fields
    })

@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    user = _get_current_user()
    if not user:
        return jsonify({"status": "error", "authenticated": False}), 401
    return jsonify({
        "status": "success",
        "authenticated": True,
        "user": user,
        "fields": db.get_user_fields(user["id"])
    })

@app.route("/api/auth/change-password", methods=["POST"])
def auth_change_password():
    """Allows an authenticated user to safely update their password."""
    user = _get_current_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401
    data = request.get_json(silent=True) or {}
    current_pw = str(data.get("current_password") or "")
    new_pw = str(data.get("new_password") or "")
    if len(new_pw) < 4:
        return jsonify({"status": "error", "message": "New password must be at least 4 characters"}), 400
    raw_user = db.get_user_by_username(user["username"])
    if not raw_user or not check_password_hash(raw_user["password_hash"], current_pw):
        return jsonify({"status": "error", "message": "Current password is incorrect"}), 401
    db.update_user_password(user["id"], generate_password_hash(new_pw))
    db.insert_user_activity(user["id"], "password_change", "Updated account password", _client_ip())
    return jsonify({"status": "success", "message": "Password updated successfully"})

@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    token = _extract_bearer_token(request)
    user = db.get_user_by_token(token) if token else None
    if user:
        db.insert_user_activity(user["id"], "logout", "User signed out", _client_ip())
    db.delete_session(token)
    return jsonify({"status": "success"})

# ========================================================
# 0B. USER PROFILE, PREFERENCES, CHAT HISTORY & ACTIVITY DB APIs
# ========================================================
@app.route("/api/user/profile", methods=["GET", "PUT", "POST"])
def user_profile():
    """Fetches or updates the authenticated user's profile and farm details in SQLite."""
    user = _get_current_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401

    if request.method == "GET":
        return jsonify({"status": "success", "user": user})

    data = request.get_json(silent=True) or {}
    updated = db.update_user_profile(
        user["id"],
        full_name=data.get("full_name"),
        email=data.get("email"),
        phone=data.get("phone"),
        farm_name=data.get("farm_name"),
        farm_location=data.get("farm_location"),
        farm_size_acres=data.get("farm_size_acres"),
        primary_crops=data.get("primary_crops"),
        soil_type=data.get("soil_type"),
        preferred_theme=data.get("preferred_theme"),
        preferred_lang=data.get("preferred_lang")
    )
    db.insert_user_activity(user["id"], "profile_update", f"Updated farm profile ({updated['profile'].get('farm_name') or 'personal'})", _client_ip())
    return jsonify({"status": "success", "user": updated, "message": "User profile saved to database"})

@app.route("/api/user/preferences", methods=["POST"])
def user_preferences():
    """Persists UI theme and language choice for the authenticated user in SQLite."""
    user = _get_current_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401
    data = request.get_json(silent=True) or {}
    updated = db.update_user_profile(
        user["id"],
        preferred_theme=data.get("preferred_theme"),
        preferred_lang=data.get("preferred_lang")
    )
    return jsonify({"status": "success", "profile": updated["profile"]})

@app.route("/api/user/chat", methods=["GET", "POST", "DELETE"])
def user_chat_storage():
    """Reads, saves, or clears the authenticated user's AI Assistant chat history in SQLite."""
    user = _get_current_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401

    if request.method == "GET":
        limit = int(request.args.get("limit", 40))
        return jsonify({"status": "success", "messages": db.get_user_chat_history(user["id"], limit=limit)})

    if request.method == "DELETE":
        db.clear_user_chat_history(user["id"])
        db.insert_user_activity(user["id"], "chat_clear", "Cleared saved assistant chat history", _client_ip())
        return jsonify({"status": "success", "message": "Chat history cleared from database"})

    data = request.get_json(silent=True) or {}
    sender = (data.get("sender") or "").strip().lower()
    content = data.get("content") or ""
    if sender not in ("user", "bot") or not content:
        return jsonify({"status": "error", "message": "Valid sender and content required"}), 400
    cid = db.insert_user_chat_message(user["id"], sender, content, data.get("category", "general"))
    return jsonify({"status": "success", "id": cid})

@app.route("/api/user/activity", methods=["GET"])
def user_activity_summary():
    """Returns only the authenticated user's own activity logs and summary (plus users table for admins)."""
    user = _get_current_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401
    activity = db.get_user_activity(user["id"], limit=20)
    is_admin = user.get("role") == "admin"
    accounts = db.list_registered_users_summary() if is_admin else [{
        "id": user["id"],
        "username": user["username"],
        "full_name": user["full_name"],
        "role": user["role"],
        "farm_name": (user.get("profile") or {}).get("farm_name", ""),
        "farm_location": (user.get("profile") or {}).get("farm_location", ""),
        "preferred_lang": (user.get("profile") or {}).get("preferred_lang", "en"),
        "preferred_theme": (user.get("profile") or {}).get("preferred_theme", "emerald"),
        "last_login_local": (user.get("profile") or {}).get("last_login_at", "")
    }]
    return jsonify({
        "status": "success",
        "user": user,
        "fields": db.get_user_fields(user["id"]),
        "summary": activity["summary"],
        "logs": activity["logs"],
        "registered_users": accounts
    })

@app.route("/api/fields", methods=["GET", "POST", "PUT"])
def user_fields_endpoint():
    """Lists or updates fields & crop/threshold configuration for the signed-in farmer."""
    user = _get_current_user()
    if not user:
        return jsonify({"status": "error", "message": "Authentication required"}), 401
    if request.method == "GET":
        return jsonify({"status": "success", "fields": db.get_user_fields(user["id"])})
    data = request.get_json(silent=True) or {}
    field = db.upsert_user_field(
        user["id"],
        field_id=data.get("id") or data.get("field_id"),
        field_name=data.get("field_name"),
        crop_type=data.get("crop_type"),
        growth_stage=data.get("growth_stage"),
        moisture_min=data.get("moisture_min"),
        moisture_max=data.get("moisture_max"),
        soil_type=data.get("soil_type")
    )
    if data.get("crop_type"):
        db.set_setting("soil_crop_type", str(data.get("crop_type")).strip().lower())
    if data.get("growth_stage"):
        db.set_setting("soil_growth_stage", str(data.get("growth_stage")).strip().lower())
    return jsonify({"status": "success", "field": field, "fields": db.get_user_fields(user["id"])})

# ========================================================
# 1. FRONTEND STATIC FILE ROUTES
# ========================================================
@app.route("/")
def serve_frontend_index():
    """Serves the main AgriNova SPA dashboard."""
    return send_from_directory(FRONTEND_DIR, "index.html")

def extract_image_bytes(req):
    """Helper to extract raw image bytes from multipart, JSON base64, or raw body."""
    if "file" in req.files:
        return req.files["file"].read()
    if "image" in req.files:
        return req.files["image"].read()
    
    json_data = req.get_json(silent=True)
    if json_data is not None:
        if "image" in json_data and json_data["image"]:
            b64_str = json_data["image"]
            if "," in b64_str:
                b64_str = b64_str.split(",", 1)[1]
            import base64
            return base64.b64decode(b64_str)
        return None

    if req.data and (req.content_type or "").startswith("image/"):
        return req.data

    if req.data and not req.data.lstrip().startswith(b"{"):
        return req.data

    return None

# ========================================================
# 2. HARDWARE SYSTEM STATUS & HEARTBEAT
# ========================================================
@app.route("/api/status", methods=["GET"])
def get_system_status():
    """
    Returns real-time verified status of all hardware nodes.
    Rule: Never claim connected unless verified via ping.
    """
    cam_ip = db.get_setting("camera_ip", config.get("camera", {}).get("ip", "10.23.203.117"))
    cam_online = False
    cam_uptime = 0

    # 1. Verify ESP32-CAM via active cloud bridge first, otherwise direct LAN ping
    bridge = stream_hub.get_bridge_snapshot()
    if bridge:
        cam_online = True
        cam_uptime = bridge.get("uptime_sec", 0)
        cam_ip = bridge.get("ip", cam_ip)
    elif os.environ.get("RAILWAY_ENVIRONMENT"):
        cam_online = False
    else:
        try:
            req = urllib.request.Request(f"http://{cam_ip}/status")
            with urllib.request.urlopen(req, timeout=0.9) as resp:
                if resp.status == 200:
                    cam_data = json.loads(resp.read().decode())
                    cam_online = True
                    cam_uptime = cam_data.get("uptime_sec", 0)
        except Exception:
            cam_online = False

    # 2. Board 2 Soil Moisture Status (GPIO 34 ADC1)
    recent_soil = db.get_recent_soil_readings(limit=1)
    soil_fresh = (time.time() - soil_live_state["last_live_ts"]) <= 180
    last_soil_reading = soil_live_state["latest"] or (recent_soil[0] if recent_soil else None)
    soil_valid = bool(soil_live_state.get("valid", True)) if soil_fresh else True
    if not soil_fresh and recent_soil:
        try:
            ts = datetime.strptime(recent_soil[0]["timestamp"], "%Y-%m-%d %H:%M:%S")
            now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
            if (now_utc - ts) <= timedelta(seconds=180):
                soil_fresh = True
        except Exception:
            soil_fresh = False

    soil_status_str = "invalid" if (soil_fresh and not soil_valid) else ("online" if soil_fresh else "offline")

    # 3. Board 2 DHT11 Air Temp & Humidity Status (GPIO 27)
    dht_state = _get_dht_status_snapshot()

    return jsonify({
        "status": "success",
        "esp32_cam": {
            "board_id": "esp32-cam-01",
            "status": "online" if cam_online else "offline",
            "ip": cam_ip,
            "uptime_sec": cam_uptime,
            "verified": True
        },
        "soil_board": {
            "board_id": "soil-node-01",
            "status": soil_status_str,
            "valid": soil_valid if soil_fresh else False,
            "error_reason": soil_live_state.get("error_reason", "") if soil_fresh else "No recent telemetry received",
            "device": "Field Soil & Climate Monitor",
            "last_reading": last_soil_reading
        },
        "dht11": dht_state,
        "npk_sensor": {
            "status": "NOT_CONNECTED",
            "message": "NPK SENSOR NOT CONNECTED – FUTURE INTEGRATION",
            "hardware_enabled": False
        }
    })

@app.route("/api/hardware/connections", methods=["GET"])
def check_hardware_connections():
    """Runs live connectivity, port, latency, RSSI, and pin-mapping diagnostics across all hardware."""
    import socket
    cam_ip = db.get_setting("camera_ip", config.get("camera", {}).get("ip", "10.227.27.117"))

    cam_info = {
        "ip": cam_ip,
        "port_80_status": "offline",
        "port_81_stream": "offline",
        "latency_ms": None,
        "uptime_sec": 0,
        "rssi_dbm": None,
        "ssid": "",
        "sensor_pid": "HD Crop Camera",
        "pins": "Wi-Fi Connected"
    }
    bridge = stream_hub.get_bridge_snapshot()
    if bridge:
        cam_info["ip"] = bridge.get("ip", cam_ip)
        cam_info["port_80_status"] = "online"
        cam_info["port_81_stream"] = "online" if stream_hub.get_fresh_frame(max_age=18.0) else "offline"
        cam_info["latency_ms"] = bridge.get("latency_ms")
        cam_info["uptime_sec"] = bridge.get("uptime_sec", 0)
        cam_info["rssi_dbm"] = bridge.get("rssi_dbm")
        cam_info["ssid"] = bridge.get("ssid", "")
        if bridge.get("sensor_pid"):
            cam_info["sensor_pid"] = bridge["sensor_pid"]
    elif not os.environ.get("RAILWAY_ENVIRONMENT"):
        t0 = time.time()
        try:
            with urllib.request.urlopen(f"http://{cam_ip}/status", timeout=2.0) as r:
                if r.status == 200:
                    cam_info["latency_ms"] = round((time.time() - t0) * 1000, 1)
                    cam_info["port_80_status"] = "online"
                    d = json.loads(r.read().decode())
                    cam_info["uptime_sec"] = d.get("uptime_sec", 0)
                    cam_info["rssi_dbm"] = d.get("rssi")
                    cam_info["ssid"] = d.get("ssid", "")
                    if d.get("sensor_pid"):
                        cam_info["sensor_pid"] = d["sensor_pid"]
        except Exception:
            pass

        try:
            s = socket.create_connection((cam_ip, 81), timeout=1.5)
            s.close()
            cam_info["port_81_stream"] = "online"
        except Exception:
            cam_info["port_81_stream"] = "offline"

    recent_soil = db.get_recent_soil_readings(limit=1)
    soil_row = recent_soil[0] if recent_soil else None
    soil_online = False
    age_sec = None
    if soil_row and soil_row.get("timestamp"):
        try:
            ts = datetime.strptime(soil_row["timestamp"], "%Y-%m-%d %H:%M:%S")
            age_sec = round((datetime.now(timezone.utc).replace(tzinfo=None) - ts).total_seconds(), 1)
            soil_online = age_sec <= 120
        except Exception:
            pass

    http_age = round(time.time() - soil_serial_bridge.last_http_ts, 1) if soil_serial_bridge.last_http_ts > 0 else None
    live_soil_fresh = soil_live_state["last_live_ts"] > 0 and (time.time() - soil_live_state["last_live_ts"]) <= 180
    if live_soil_fresh:
        soil_online = True
        age_sec = round(time.time() - soil_live_state["last_live_ts"], 1)
    transport = "Wi-Fi HTTP" if (http_age is not None and http_age < 120.0) else ("USB Serial COM4" if soil_online else "Disconnected")
    soil_latest = soil_live_state["latest"] or soil_row
    soil_info = {
        "board_id": "soil-node-01",
        "device": "Field Soil & Climate Monitor",
        "status": "invalid" if (live_soil_fresh and not soil_live_state.get("valid", True)) else ("online" if soil_online else "offline"),
        "valid": bool(soil_live_state.get("valid", True)) if soil_online else False,
        "error_reason": soil_live_state.get("error_reason", "") if live_soil_fresh else "",
        "transport": transport,
        "adc_pin": f"Channel {_get_active_soil_pin()}",
        "last_age_sec": age_sec,
        "raw_adc": soil_latest.get("raw_adc") if soil_latest else None,
        "voltage_mv": soil_latest.get("voltage_mv") if soil_latest else None,
        "moisture_pct": soil_latest.get("moisture_pct") if soil_latest else None,
        "pins": "Connected via Wireless Link"
    }
    dht_info = _get_dht_status_snapshot()

    # Check active Windows COM ports cleanly via registry
    com_ports = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            i = 0
            while True:
                try:
                    _, val, _ = winreg.EnumValue(key, i)
                    com_ports.append(val)
                    i += 1
                except OSError:
                    break
    except Exception:
        pass

    return jsonify({
        "status": "success",
        "esp32_cam": {**cam_info, "board_id": "esp32-cam-01"},
        "soil_board": soil_info,
        "dht11": dht_info,
        "npk_sensor": {
            "status": "NOT_CONNECTED",
            "pins": "RS485 A/B disabled (future integration)",
            "hardware_enabled": False
        },
        "com_ports": sorted(set(com_ports))
    })

@app.route("/api/camera/schedule", methods=["GET"])
def camera_capture_schedule():
    """Coordinates 3-hour automatic capture interval between Python backend and ESP32-CAM."""
    try:
        interval_hours = max(0.25, float(db.get_setting("auto_interval_hours", "3") or "3"))
    except (TypeError, ValueError):
        interval_hours = 3.0
    interval_sec = int(interval_hours * 3600)
    monitoring_active = str(db.get_setting("monitoring_active", "1")).strip() in ("1", "true", "True")
    last_ts = float(camera_schedule_state.get("last_auto_upload_ts") or 0.0)
    elapsed = (time.time() - last_ts) if last_ts > 0 else interval_sec
    capture_due = monitoring_active and (last_ts == 0.0 or elapsed >= interval_sec)
    return jsonify({
        "status": "success",
        "board_id": "esp32-cam-01",
        "monitoring_active": monitoring_active,
        "interval_hours": interval_hours,
        "interval_seconds": interval_sec,
        "capture_due": capture_due,
        "next_due_in_sec": max(0, int(interval_sec - elapsed)) if not capture_due else 0,
        "server_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    })

# ========================================================
# 3. ESP32-CAM INGESTION & TRIGGER
# ========================================================
camera_schedule_state = {
    "last_auto_upload_ts": 0.0,
    "last_board_id": "esp32-cam-01"
}

@app.route("/api/camera/upload", methods=["POST"])
def camera_periodic_upload():
    """
    Ingestion endpoint for ESP32-CAM periodic upload (every 3 hours) or Wi-Fi camera push.
    Strict Rule:
      - Camera captures & stores an image ONLY if verified plant disease OR pest is detected.
      - Healthy or unclear frames are discarded from memory without storing an image or history photo.
    """
    image_bytes = extract_image_bytes(request)
    if not image_bytes:
        return jsonify({"status": "error", "message": "No image payload received"}), 400

    board_id = (request.headers.get("X-Board-ID") or request.args.get("board_id") or "esp32-cam-01").strip()
    try:
        field_id = int(request.headers.get("X-Field-ID") or request.args.get("field_id")) if (request.headers.get("X-Field-ID") or request.args.get("field_id")) else None
    except (TypeError, ValueError):
        field_id = None
    camera_schedule_state["last_auto_upload_ts"] = time.time()
    camera_schedule_state["last_board_id"] = board_id
    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")

    disease_res = ai_engine.classify_disease(image_bytes)
    if not disease_res.get("plant_detected", False):
        return jsonify({
            "status": disease_res.get("status", "discarded"),
            "board_id": board_id,
            "plant_detected": False,
            "human_detected": bool(disease_res.get("human_detected", False)),
            "image_action": disease_res.get("image_action", "discarded"),
            "event_id": None,
            "captured": False,
            "is_diseased": False,
            "is_pest": False,
            "is_reliable": False,
            "diagnosis": disease_res.get("diagnosis"),
            "confidence": disease_res.get("confidence", 0.0),
            "image_stored": False
        })

    pest_res = ai_engine.classify_pest(image_bytes)

    is_diseased = 1 if (disease_res.get("is_diseased", False) and disease_res.get("is_reliable", False) and disease_res.get("confidence", 0) >= 70.0) else 0
    is_pest = 1 if (pest_res.get("is_pest", False) and pest_res.get("is_reliable", False) and pest_res.get("confidence", 0) >= 70.0) else 0
    has_defect = bool(is_diseased or is_pest)
    is_uncertain = bool(not has_defect and not disease_res.get("is_reliable", False))

    crop = disease_res.get("crop", "Unknown")
    disease_label = disease_res.get("diagnosis", "Unknown") if is_diseased else None
    pest_label = pest_res.get("pest_name", "Unknown") if is_pest else None
    confidence = max(float(disease_res.get("confidence", 0.0)), float(pest_res.get("confidence", 0.0)))
    image_path = None
    event_id = None

    if has_defect:
        filename = f"capture_{timestamp_str}.jpg"
        save_path = os.path.join(UPLOADS_DIR, filename)
        with open(save_path, "wb") as f:
            f.write(image_bytes)
        image_path = f"uploads/diseased_crops/{filename}"

        alert_label = disease_label if is_diseased else pest_label
        db.insert_notification(
            "alert",
            f"Field Issue Detected: {alert_label}",
            f"{crop} displayed {alert_label} ({confidence}% confidence). Image saved for plant health review."
        )
        send_mobile_detection_alert(
            category="disease" if is_diseased else "pest",
            issue_label=alert_label,
            crop_name=crop,
            confidence=confidence,
            recommendation=disease_res.get("treatment", "") if is_diseased else pest_res.get("control", ""),
            source="auto_camera"
        )
        event_id = db.insert_camera_event(
            capture_type="auto_3h",
            crop_detected=crop,
            disease_label=disease_label,
            confidence=confidence,
            is_diseased=is_diseased,
            is_pest=is_pest,
            pest_label=pest_label,
            image_path=image_path,
            board_id=board_id,
            field_id=field_id
        )
        if is_diseased and float(disease_res.get("confidence", 0)) >= 82.0:
            ai_engine.train_from_image(
                image_bytes, "disease", disease_label,
                label_key=disease_res.get("raw_label"), event_id=event_id, weight=0.7
            )
        if is_pest and float(pest_res.get("confidence", 0)) >= 82.0:
            ai_engine.train_from_image(
                image_bytes, "pest", pest_label,
                label_key=pest_res.get("pest_key"), event_id=event_id, weight=0.7
            )

    return jsonify({
        "status": "uncertain" if is_uncertain else "success",
        "board_id": board_id,
        "event_id": event_id,
        "captured": has_defect,
        "is_diseased": bool(is_diseased),
        "is_pest": bool(is_pest),
        "is_reliable": not is_uncertain,
        "diagnosis": disease_label or pest_label or ("Uncertain / Low Confidence – Retake Leaf Photo" if is_uncertain else disease_res.get("diagnosis", "Healthy Plant")),
        "confidence": confidence,
        "image_stored": image_path is not None
    })

# ========================================================
# 3. AI PLANT DISEASE & PEST DETECTION ENDPOINTS
# ========================================================
@app.route("/api/ai/disease", methods=["POST"])
def ai_classify_disease():
    """
    On-Demand Plant Leaf Disease Classification.
    Accepts: Multipart Form-Data (file), JSON (image: base64), or raw bytes.
    Enforces strict <70% safety confidence guardrail.
    """
    image_bytes = extract_image_bytes(request)
    if not image_bytes:
        return jsonify({"status": "error", "message": "No image provided"}), 400

    json_body = request.get_json(silent=True) or {}
    crop_hint = (request.form.get("crop_hint") or request.args.get("crop_hint") or json_body.get("crop_hint") or "").strip()
    result = ai_engine.classify_disease(image_bytes, crop_hint=crop_hint)
    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    current_user = _get_current_user()
    uid = current_user["id"] if current_user else None
    user_phone = (current_user.get("profile") or {}).get("phone", "") if current_user else ""

    # Step 1: Reject human/person without plant or discard non-plant image immediately
    if not result.get("plant_detected", False):
        result["event_id"] = None
        result["image_stored"] = False
        result["image_path"] = None
        return jsonify(result)

    # Conditional Storage: Save ONLY when verified diseased
    image_path = None
    if result.get("is_diseased", False) and result.get("is_reliable", False):
        filename = f"disease_{timestamp_str}.jpg"
        save_path = os.path.join(UPLOADS_DIR, filename)
        with open(save_path, "wb") as f:
            f.write(image_bytes)
        image_path = f"uploads/diseased_crops/{filename}"
        
        # Insert alert notification
        db.insert_notification(
            "alert",
            f"Disease Detected: {result.get('diagnosis')}",
            f"Diagnosis: {result.get('diagnosis')} ({result.get('confidence')}%). Recommended treatment: {result.get('treatment', '')[:100]}..."
        )
        send_mobile_detection_alert(
            category="disease",
            issue_label=result.get("diagnosis", "Crop Disease"),
            crop_name=result.get("crop", ""),
            confidence=result.get("confidence"),
            recommendation=result.get("organic_treatment") or result.get("treatment", ""),
            phone=user_phone,
            source="disease_scan"
        )
    elif not result.get("is_diseased", False) and result.get("is_reliable", False):
        # Healthy plant: Do not store image
        image_path = None
        db.insert_notification(
            "info",
            f"Healthy Plant Verified ({result.get('crop', 'Crop')})",
            f"Analysis confirmed healthy foliage ({result.get('confidence')}%). Image not saved to storage."
        )

    # Log plant check into SQLite events
    event_id = db.insert_camera_event(
        capture_type="manual_ai",
        crop_detected=result.get("crop", "Unknown"),
        disease_label=result.get("diagnosis", "Unknown"),
        confidence=result.get("confidence", 0.0),
        is_diseased=1 if result.get("is_diseased", False) else 0,
        is_pest=0,
        pest_label=None,
        image_path=image_path,
        user_id=uid
    )
    if uid:
        db.insert_user_activity(uid, "disease_scan", f"{result.get('diagnosis')} ({result.get('confidence')}%)", _client_ip())
    if image_path and float(result.get("confidence", 0)) >= 82.0:
        ai_engine.train_from_image(
            image_bytes, "disease", result.get("diagnosis", "Unknown"),
            label_key=result.get("raw_label"), event_id=event_id, weight=0.7
        )

    result["event_id"] = event_id
    result["image_stored"] = image_path is not None
    result["image_action"] = "saved" if image_path is not None else "not_saved"
    result["image_path"] = image_path
    return jsonify(result)

@app.route("/api/ai/pest", methods=["POST"])
def ai_classify_pest():
    """
    On-Demand Agricultural Pest Classification.
    Accepts: Multipart Form-Data (file), JSON (image: base64), or raw bytes.
    Enforces strict <70% safety confidence guardrail.
    """
    image_bytes = extract_image_bytes(request)
    if not image_bytes:
        return jsonify({"status": "error", "message": "No image provided"}), 400

    result = ai_engine.classify_pest(image_bytes)
    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    current_user = _get_current_user()
    uid = current_user["id"] if current_user else None
    user_phone = (current_user.get("profile") or {}).get("phone", "") if current_user else ""

    # Step 1: Reject human/person without plant or discard non-plant image immediately
    if not result.get("plant_detected", False):
        result["event_id"] = None
        result["image_stored"] = False
        result["image_path"] = None
        return jsonify(result)

    # Conditional Storage: Save ONLY when verified pest infestation
    image_path = None
    if result.get("is_pest", False) and result.get("is_reliable", False):
        filename = f"pest_{timestamp_str}.jpg"
        save_path = os.path.join(UPLOADS_DIR, filename)
        with open(save_path, "wb") as f:
            f.write(image_bytes)
        image_path = f"uploads/diseased_crops/{filename}"
        
        # Insert alert notification
        db.insert_notification(
            "alert",
            f"Pest Infestation Alert: {result.get('pest_name')}",
            f"Risk Level: {result.get('risk_level')} ({result.get('confidence')}%). Recommended control: {result.get('control', '')[:100]}..."
        )
        send_mobile_detection_alert(
            category="pest",
            issue_label=result.get("pest_name", "Crop Pest"),
            crop_name="Crop Foliage",
            confidence=result.get("confidence"),
            recommendation=result.get("organic_control") or result.get("control", ""),
            phone=user_phone,
            source="pest_scan"
        )

    # Log plant check into SQLite events
    event_id = db.insert_camera_event(
        capture_type="manual_pest",
        crop_detected="Crop Foliage",
        disease_label=None,
        confidence=result.get("confidence", 0.0),
        is_diseased=0,
        is_pest=1 if result.get("is_pest", False) else 0,
        pest_label=result.get("pest_name", "Unknown"),
        image_path=image_path,
        user_id=uid
    )
    if uid:
        db.insert_user_activity(uid, "pest_scan", f"{result.get('pest_name')} ({result.get('confidence')}%)", _client_ip())
    if image_path and float(result.get("confidence", 0)) >= 82.0:
        ai_engine.train_from_image(
            image_bytes, "pest", result.get("pest_name", "Unknown"),
            label_key=result.get("pest_key"), event_id=event_id, weight=0.7
        )

    result["event_id"] = event_id
    result["image_stored"] = image_path is not None
    result["image_action"] = "saved" if image_path is not None else "not_saved"
    result["image_path"] = image_path
    return jsonify(result)

@app.route("/api/ai/history", methods=["GET"])
def ai_scan_history():
    """Returns recent AI scan history scoped to authorized images and analytics."""
    limit = int(request.args.get("limit", 20))
    current_user = _get_current_user()
    is_admin = bool(current_user and current_user.get("role") == "admin")
    events = db.get_recent_camera_events(
        limit=limit,
        user_id=current_user["id"] if current_user else None,
        include_all=is_admin
    )
    for ev in events:
        owner_id = ev.get("user_id")
        ev["can_delete"] = bool(
            current_user
            and ev.get("image_path")
            and (is_admin or owner_id is None or owner_id == current_user["id"])
        )
    analytics = db.get_ai_analytics()
    return jsonify({
        "status": "success",
        "events": events,
        "analytics": analytics
    })

def _safe_delete_upload_file(image_path):
    """Deletes a saved crop photo only if it resides safely inside UPLOADS_DIR."""
    if not image_path:
        raise ValueError("Invalid empty image path")
    uploads_real = os.path.realpath(UPLOADS_DIR)
    rel_norm = image_path.lstrip("/\\").replace("/", os.sep).replace("\\", os.sep)
    candidate_real = os.path.realpath(os.path.join(BASE_DIR, rel_norm))
    if os.path.commonpath([uploads_real, candidate_real]) != uploads_real or candidate_real == uploads_real:
        raise ValueError("Image path outside allowed upload directory")
    if os.path.isfile(candidate_real):
        os.remove(candidate_real)
        return True
    return False

@app.route("/api/ai/history/<int:event_id>", methods=["DELETE"])
def delete_ai_history_item(event_id):
    """Deletes a single authorized saved detection image from storage and database."""
    current_user = _get_current_user()
    if not current_user:
        return jsonify({"status": "error", "message": "Authentication required to delete images."}), 401

    event = db.get_camera_event(event_id)
    if not event:
        return jsonify({"status": "error", "message": "Saved image record not found."}), 404

    if not event.get("image_path"):
        return jsonify({"status": "error", "message": "This record does not contain a saved image."}), 400

    is_admin = current_user.get("role") == "admin"
    owner_id = event.get("user_id")
    if not is_admin and owner_id is not None and owner_id != current_user["id"]:
        return jsonify({"status": "error", "message": "You are not authorized to delete this image."}), 403

    try:
        file_removed = _safe_delete_upload_file(event["image_path"])
    except Exception as exc:
        return jsonify({"status": "error", "message": f"Failed to delete image from storage: {exc}"}), 500

    deleted, _ = db.delete_camera_event(event_id)
    if not deleted:
        return jsonify({"status": "error", "message": "Failed to update database record."}), 500

    db.insert_user_activity(current_user["id"], "image_delete", f"Deleted saved image #{event_id}", _client_ip())
    return jsonify({
        "status": "success",
        "message": "Image deleted successfully.",
        "deleted_id": event_id,
        "deleted_image_path": event["image_path"],
        "file_removed": file_removed
    })

@app.route("/api/ai/saved-images", methods=["DELETE"])
def clear_saved_ai_images():
    """Deletes all saved crop images that the authenticated user is authorized to manage."""
    current_user = _get_current_user()
    if not current_user:
        return jsonify({"status": "error", "message": "Authentication required to delete images."}), 401

    is_admin = current_user.get("role") == "admin"
    paths = db.clear_saved_camera_images(user_id=current_user["id"], include_all=is_admin)
    removed_count = 0
    for p in paths:
        try:
            if _safe_delete_upload_file(p):
                removed_count += 1
        except Exception:
            pass

    db.insert_user_activity(current_user["id"], "images_clear", f"Deleted all saved images ({len(paths)})", _client_ip())
    return jsonify({
        "status": "success",
        "message": "All saved images deleted successfully.",
        "deleted_count": len(paths),
        "files_removed": removed_count
    })

@app.route("/api/ai/catalog", methods=["GET"])
def ai_knowledge_catalog():
    """Searches or lists the SQLite crop disease (52+) & pest entomology (10) catalog."""
    q = request.args.get("q", "").strip()
    data = db.search_ai_catalog(q)
    return jsonify({
        "status": "success",
        "query": q,
        "disease_count": len(data["diseases"]),
        "pest_count": len(data["pests"]),
        "diseases": data["diseases"],
        "pests": data["pests"]
    })

@app.route("/api/ai/feedback", methods=["POST"])
def ai_scan_feedback():
    """Records farmer confirmation or correction for an AI prediction in SQLite."""
    data = request.get_json(silent=True) or {}
    predicted = (data.get("predicted_label") or "").strip()
    if not predicted:
        return jsonify({"status": "error", "message": "predicted_label is required"}), 400
    current_user = _get_current_user()
    uid = current_user["id"] if current_user else None
    fid = db.insert_ai_feedback(
        event_id=data.get("event_id"),
        predicted_label=predicted,
        is_accurate=1 if data.get("is_accurate", True) else 0,
        corrected_label=data.get("corrected_label"),
        notes=data.get("notes"),
        user_id=uid
    )
    if uid:
        db.insert_user_activity(uid, "ai_feedback", f"{predicted} ({'accurate' if data.get('is_accurate', True) else 'corrected'})", _client_ip())

    # Train AI visual memory directly from confirmed/corrected saved plant images
    trained_sample = False
    ev_id = data.get("event_id")
    if ev_id:
        ev = db.get_camera_event(ev_id)
        if ev and ev.get("image_path"):
            img_abs = os.path.realpath(os.path.join(BASE_DIR, ev["image_path"].lstrip("/\\").replace("/", os.sep).replace("\\", os.sep)))
            uploads_real = os.path.realpath(UPLOADS_DIR)
            if os.path.commonpath([uploads_real, img_abs]) == uploads_real and os.path.isfile(img_abs):
                target_label = (data.get("corrected_label") or predicted).strip()
                sample_type = "pest" if ev.get("is_pest") and not ev.get("is_diseased") else "disease"
                trained_sample = ai_engine.train_from_image(
                    img_abs,
                    sample_type=sample_type,
                    display_label=target_label,
                    label_key=data.get("corrected_label") or target_label,
                    event_id=ev_id,
                    weight=1.8
                )

    return jsonify({
        "status": "success",
        "feedback_id": fid,
        "trained_from_sample": trained_sample,
        "analytics": db.get_ai_analytics()
    })

@app.route("/api/camera/trigger", methods=["GET"])
def trigger_camera_capture():
    """
    Proxies live snapshot from ESP32-CAM (or bridged stream hub frame on cloud).
    """
    if stream_hub.is_bridge_online():
        frame = stream_hub.get_fresh_frame(max_age=15.0)
        if frame:
            return Response(frame, mimetype="image/jpeg")
    cam_ip = db.get_setting("camera_ip", config.get("camera", {}).get("ip", "10.224.157.117"))
    try:
        req = urllib.request.Request(f"http://{cam_ip}/capture?t={int(time.time())}")
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            image_bytes = resp.read()
            return Response(image_bytes, mimetype="image/jpeg")
    except Exception as e:
        frame = stream_hub.get_fresh_frame(max_age=15.0)
        if frame:
            return Response(frame, mimetype="image/jpeg")
        return jsonify({"status": "error", "message": f"Could not reach Plant Camera at {cam_ip}: {str(e)}"}), 502

def _inspect_and_archive_frame(image_bytes, capture_type="live_scout", record_unreliable=False, user_id=None):
    """
    Runs dual disease + pest AI models on `image_bytes`, saves defective plant
    photos ONLY when disease or pest is detected (and trains AI from verified samples),
    discards healthy/non-plant frames, and returns a unified diagnostic dictionary.
    """
    import base64

    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    time_label = datetime.now().strftime("%I:%M:%S %p")

    disease_res = ai_engine.classify_disease(image_bytes)
    if not disease_res.get("plant_detected", False):
        is_human = bool(disease_res.get("human_detected", False))
        b64_img = base64.b64encode(image_bytes).decode("utf-8")
        return {
            "status": disease_res.get("status", "discarded"),
            "verdict": "REJECTED" if is_human else "DISCARDED",
            "plant_detected": False,
            "human_detected": is_human,
            "image_action": "rejected" if is_human else "discarded",
            "has_defect": False,
            "defect_type": "rejected" if is_human else "discarded",
            "primary_title": disease_res.get("diagnosis"),
            "event_id": None,
            "timestamp": time_label,
            "image_stored": False,
            "image_path": None,
            "image_data_url": f"data:image/jpeg;base64,{b64_img}",
            "disease": disease_res,
            "pest": None
        }

    pest_res = ai_engine.classify_pest(image_bytes)

    is_disease_defect = bool(
        disease_res.get("is_diseased", False)
        and disease_res.get("is_reliable", False)
        and disease_res.get("confidence", 0) >= 70.0
    )
    is_pest_defect = bool(
        pest_res.get("is_pest", False)
        and pest_res.get("is_reliable", False)
        and pest_res.get("confidence", 0) >= 70.0
    )
    has_defect = is_disease_defect or is_pest_defect
    is_clean = bool(
        (not is_disease_defect and disease_res.get("is_reliable", False))
        and (not is_pest_defect and pest_res.get("is_reliable", False))
    )

    image_path = None
    image_stored = False
    event_id = None

    if has_defect:
        filename = f"{capture_type}_{timestamp_str}.jpg"
        save_path = os.path.join(UPLOADS_DIR, filename)
        with open(save_path, "wb") as f:
            f.write(image_bytes)
        image_path = f"uploads/diseased_crops/{filename}"
        image_stored = True

        defect_title = disease_res.get("diagnosis") if is_disease_defect else pest_res.get("pest_name")
        conf_val = max(disease_res.get("confidence", 0), pest_res.get("confidence", 0))
        db.insert_notification(
            "alert",
            f"Auto-Captured Defect: {defect_title}" if capture_type == "auto_defect" else f"Field Defect: {defect_title}",
            f"Detected {defect_title} ({conf_val}%) during live camera stream. Photo archived."
        )
        send_mobile_detection_alert(
            category="disease" if is_disease_defect else "pest",
            issue_label=defect_title,
            crop_name=disease_res.get("crop", ""),
            confidence=conf_val,
            recommendation=disease_res.get("treatment", "") if is_disease_defect else pest_res.get("control", ""),
            source=capture_type
        )

    if has_defect:
        event_id = db.insert_camera_event(
            capture_type=capture_type,
            crop_detected=disease_res.get("crop", "Field Foliage"),
            disease_label=disease_res.get("diagnosis") if is_disease_defect else None,
            confidence=max(disease_res.get("confidence", 0), pest_res.get("confidence", 0)),
            is_diseased=1 if is_disease_defect else 0,
            is_pest=1 if is_pest_defect else 0,
            pest_label=pest_res.get("pest_name") if is_pest_defect else None,
            image_path=image_path,
            user_id=user_id
        )
        if is_disease_defect and float(disease_res.get("confidence", 0)) >= 82.0:
            ai_engine.train_from_image(
                image_bytes, "disease", disease_res.get("diagnosis"),
                label_key=disease_res.get("raw_label"), event_id=event_id, weight=0.7
            )
        if is_pest_defect and float(pest_res.get("confidence", 0)) >= 82.0:
            ai_engine.train_from_image(
                image_bytes, "pest", pest_res.get("pest_name"),
                label_key=pest_res.get("pest_key"), event_id=event_id, weight=0.7
            )

    b64_img = base64.b64encode(image_bytes).decode("utf-8")
    data_url = f"data:image/jpeg;base64,{b64_img}"

    if is_disease_defect and is_pest_defect:
        verdict = "DEFECT_DETECTED"
        primary_title = f"{disease_res.get('diagnosis')} & {pest_res.get('pest_name')}"
        primary_type = "both"
    elif is_disease_defect:
        verdict = "DEFECT_DETECTED"
        primary_title = disease_res.get("diagnosis")
        primary_type = "disease"
    elif is_pest_defect:
        verdict = "DEFECT_DETECTED"
        primary_title = pest_res.get("pest_name")
        primary_type = "pest"
    elif is_clean:
        verdict = "HEALTHY_PLANT"
        primary_title = disease_res.get("diagnosis", "Healthy Plant Foliage")
        primary_type = "healthy"
    else:
        verdict = "UNRELIABLE"
        primary_title = "Unable to identify reliably (<70% Guardrail)"
        primary_type = "unreliable"

    return {
        "status": "success",
        "verdict": verdict,
        "has_defect": has_defect,
        "defect_type": primary_type,
        "primary_title": primary_title,
        "event_id": event_id,
        "timestamp": time_label,
        "image_stored": image_stored,
        "image_path": image_path,
        "image_data_url": data_url,
        "disease": disease_res,
        "pest": pest_res
    }


class CameraStreamHub:
    """
    Single-upstream MJPEG frame hub with continuous Auto-Defect Capture Watcher:
    maintains one connection to ESP32-CAM (:81/stream with /capture fallback),
    fans out frames to unlimited browser clients, and automatically captures &
    archives photos whenever pest or plant disease is detected in the live stream.
    """
    def __init__(self):
        self.lock = threading.Condition()
        self.latest_frame = None
        self.latest_frame_ts = 0.0
        self.frame_id = 0
        self.active_clients = 0
        self.last_client_ts = 0.0
        self.worker_running = False
        self.watcher_running = False
        self.auto_watch_enabled = True
        self.last_defect_capture_ts = 0.0
        self.auto_defect_seq = 0
        self.last_auto_defect = None
        self.bridge_ts = 0.0
        self.bridge_seq = 0
        self.bridge_status = {}
        self.pending_flash = None

    def is_bridge_online(self, max_age=18.0):
        with self.lock:
            return self.bridge_ts > 0 and (time.time() - self.bridge_ts) <= max_age

    def get_bridge_snapshot(self, max_age=18.0):
        with self.lock:
            if self.bridge_ts > 0 and (time.time() - self.bridge_ts) <= max_age:
                return dict(self.bridge_status)
            return None

    def queue_flash(self, state):
        with self.lock:
            self.pending_flash = str(state)

    def push_bridge(self, jpg_bytes=None, status_info=None, frame_seq=None):
        now = time.time()
        skip_frame = False
        with self.lock:
            if (now - self.bridge_ts) > 5.0:
                self.bridge_seq = 0
            self.bridge_ts = now
            if isinstance(status_info, dict):
                self.bridge_status = dict(status_info)
            flash_cmd = self.pending_flash
            self.pending_flash = None
            clients = self.active_clients
            if jpg_bytes and frame_seq is not None:
                if frame_seq <= self.bridge_seq:
                    skip_frame = True
                else:
                    self.bridge_seq = frame_seq
        if jpg_bytes and not skip_frame:
            self._publish(jpg_bytes)
        return {"active_clients": clients, "flash_cmd": flash_cmd}

    def ensure_worker(self):
        with self.lock:
            self.last_client_ts = time.time()
            if not self.worker_running:
                self.worker_running = True
                threading.Thread(target=self._run, daemon=True).start()
            if self.auto_watch_enabled and not self.watcher_running:
                self.watcher_running = True
                threading.Thread(target=self._watch_defects, daemon=True).start()

    def get_fresh_frame(self, max_age=2.0):
        with self.lock:
            if self.latest_frame and (time.time() - self.latest_frame_ts) <= max_age:
                return self.latest_frame
            return None

    def _publish(self, jpg_bytes):
        if not jpg_bytes or len(jpg_bytes) < 200:
            return
        with self.lock:
            self.latest_frame = jpg_bytes
            self.latest_frame_ts = time.time()
            self.frame_id += 1
            self.lock.notify_all()

    def _watch_defects(self):
        """Inspects live stream frames every ~3.5s and auto-captures photos ONLY when verified crop pest/disease appears."""
        try:
            while True:
                time.sleep(3.5)
                with self.lock:
                    if not self.worker_running or not self.auto_watch_enabled:
                        return
                if (time.time() - self.last_defect_capture_ts) < 15.0:
                    continue

                frame = self.get_fresh_frame(max_age=2.0)
                if not frame:
                    continue

                try:
                    d_res = ai_engine.classify_disease(frame)
                    # Skip pest pass completely if frame failed non-plant/human subject guardrail
                    if d_res.get("crop") in ("Human / Non-Plant Subject", "Non-Agricultural Image"):
                        continue
                    p_res = ai_engine.classify_pest(frame)
                    d_hit = bool(d_res.get("is_diseased") and d_res.get("is_reliable") and d_res.get("confidence", 0) >= 70.0)
                    p_hit = bool(p_res.get("is_pest") and p_res.get("is_reliable") and p_res.get("confidence", 0) >= 70.0)
                    if not (d_hit or p_hit):
                        continue

                    res = _inspect_and_archive_frame(frame, capture_type="auto_defect", record_unreliable=False)
                    if res.get("has_defect"):
                        self._record_auto_defect(res)
                except Exception as e:
                    print(f"[AUTO-WATCH WARN] {e}")
        finally:
            with self.lock:
                self.watcher_running = False

    def _record_auto_defect(self, result):
        with self.lock:
            self.last_defect_capture_ts = time.time()
            self.auto_defect_seq += 1
            result["auto_seq_id"] = self.auto_defect_seq
            result["auto_captured"] = True
            self.last_auto_defect = result

    def _run(self):
        while True:
            with self.lock:
                if self.active_clients == 0 and (time.time() - self.last_client_ts) > 12.0:
                    self.worker_running = False
                    return
            if self.is_bridge_online(max_age=8.0):
                time.sleep(0.25)
                continue
            cam_ip = db.get_setting("camera_ip", config.get("camera", {}).get("ip", "10.224.157.117"))
            try:
                with urllib.request.urlopen(f"http://{cam_ip}:81/stream", timeout=5.0) as resp:
                    buf = bytearray()
                    read_fn = resp.read1 if hasattr(resp, "read1") else resp.read
                    while True:
                        with self.lock:
                            if self.active_clients == 0 and (time.time() - self.last_client_ts) > 12.0:
                                self.worker_running = False
                                return
                        chunk = read_fn(32768)
                        if not chunk:
                            break
                        buf.extend(chunk)
                        latest_jpg = None
                        while True:
                            start = buf.find(b"\xff\xd8")
                            if start == -1:
                                if len(buf) > 65536:
                                    buf = buf[-2:]
                                break
                            end = buf.find(b"\xff\xd9", start + 2)
                            if end == -1:
                                if start > 0:
                                    del buf[:start]
                                break
                            latest_jpg = bytes(buf[start:end + 2])
                            del buf[:end + 2]
                        if latest_jpg is not None:
                            self._publish(latest_jpg)
            except Exception:
                # Fast /capture snapshot fallback only when stream port is temporarily unreachable
                try:
                    with urllib.request.urlopen(f"http://{cam_ip}/capture?t={int(time.time()*1000)}", timeout=3.0) as r:
                        self._publish(r.read())
                    time.sleep(0.05)
                except Exception:
                    time.sleep(0.4)

stream_hub = CameraStreamHub()

@app.route("/api/camera/stream", methods=["GET"])
def proxy_camera_stream():
    """Multi-client MJPEG fan-out stream with zero-buffer headers and clean 'frame' boundaries."""
    stream_hub.ensure_worker()

    def generate():
        with stream_hub.lock:
            stream_hub.active_clients += 1
        last_id = -1
        started_ts = time.time()
        idle_misses = 0
        try:
            while True:
                if (time.time() - started_ts) > 600.0:
                    break
                with stream_hub.lock:
                    stream_hub.last_client_ts = time.time()
                    if stream_hub.frame_id == last_id:
                        stream_hub.lock.wait(timeout=2.5)
                    if stream_hub.latest_frame is None or stream_hub.frame_id == last_id:
                        idle_misses += 1
                        if idle_misses >= 12:
                            break
                        continue
                    idle_misses = 0
                    frame = stream_hub.latest_frame
                    last_id = stream_hub.frame_id
                header = (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii")
                )
                yield header + frame + b"\r\n"
        except GeneratorExit:
            pass
        finally:
            with stream_hub.lock:
                stream_hub.active_clients = max(0, stream_hub.active_clients - 1)
                stream_hub.last_client_ts = time.time()

    return Response(
        generate(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "X-Accel-Buffering": "no"}
    )

@app.route("/api/camera/bridge/push", methods=["POST"])
def push_camera_bridge():
    """Accepts live camera status + JPEG frame from the local hardware relay for cloud streaming."""
    import base64

    jpg_bytes = None
    status_info = None
    if request.content_type and "application/json" in request.content_type:
        data = request.get_json(silent=True) or {}
        status_info = data.get("status")
        b64 = data.get("frame_b64")
        if b64:
            try:
                jpg_bytes = base64.b64decode(b64)
            except Exception:
                jpg_bytes = None
    else:
        raw = request.get_data()
        if raw and len(raw) >= 200:
            jpg_bytes = raw
        hdr = request.headers.get("X-Cam-Status", "")
        if hdr:
            try:
                status_info = json.loads(hdr)
            except Exception:
                status_info = None

    seq_hdr = request.headers.get("X-Frame-Seq", "")
    try:
        frame_seq = int(seq_hdr) if seq_hdr else None
    except ValueError:
        frame_seq = None

    res = stream_hub.push_bridge(jpg_bytes=jpg_bytes, status_info=status_info, frame_seq=frame_seq)
    return jsonify({"status": "success", **res})

@app.route("/api/camera/flash", methods=["GET"])
def trigger_camera_flash():
    """Toggles ESP32-CAM Flash LED (0=Off, 1=On)."""
    state = request.args.get("state", "0")
    if stream_hub.is_bridge_online():
        stream_hub.queue_flash(state)
        return jsonify({"status": "success", "flash_state": str(state), "bridged": True})
    cam_ip = db.get_setting("camera_ip", config.get("camera", {}).get("ip", "10.224.157.117"))
    try:
        req = urllib.request.Request(f"http://{cam_ip}/flash?state={state}")
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            return jsonify({"status": "success", "flash_state": str(state)})
    except Exception as e:
        return jsonify({"status": "error", "message": f"Flash toggle error: {str(e)}"}), 502

@app.route("/api/camera/auto_defect", methods=["GET"])
def get_latest_auto_defect():
    """Returns the latest automatically captured pest/disease defect from the live stream."""
    return jsonify({
        "status": "success",
        "auto_watch": stream_hub.auto_watch_enabled,
        "latest_defect": stream_hub.last_auto_defect
    })

@app.route("/api/camera/auto_watch", methods=["POST"])
def toggle_auto_defect_watch():
    """Enables or pauses automatic defect detection & photo capture during live streaming."""
    data = request.get_json(silent=True) or {}
    enabled = bool(data.get("enabled", not stream_hub.auto_watch_enabled))
    stream_hub.auto_watch_enabled = enabled
    if enabled:
        stream_hub.ensure_worker()
    return jsonify({"status": "success", "auto_watch": stream_hub.auto_watch_enabled})

@app.route("/api/camera/scout", methods=["GET", "POST"])
def live_camera_scout():
    """
    Live Camera Field Scout & Defect Inspector:
    Takes a photo directly during the livestream (or receives client frame),
    runs dual AI models for plant disease and pest detection, provides complete
    explanations, and conditionally archives defective images to uploads/diseased_crops/.
    Rule: Defective images are stored; healthy/clean images are discarded from disk.
    """
    image_bytes = None

    if request.method == "POST":
        image_bytes = extract_image_bytes(request)

    if not image_bytes and stream_hub.is_bridge_online():
        image_bytes = stream_hub.get_fresh_frame(max_age=15.0)

    if not image_bytes:
        cam_ip = db.get_setting("camera_ip", config.get("camera", {}).get("ip", "10.224.157.117"))
        try:
            req = urllib.request.Request(f"http://{cam_ip}/capture?t={int(time.time() * 1000)}")
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                image_bytes = resp.read()
        except Exception as e:
            image_bytes = stream_hub.get_fresh_frame(max_age=15.0)
            if not image_bytes:
                return jsonify({
                    "status": "error",
                    "message": f"Could not capture frame from Plant Camera at {cam_ip}: {str(e)}"
                }), 502

    current_user = _get_current_user()
    uid = current_user["id"] if current_user else None
    return jsonify(_inspect_and_archive_frame(image_bytes, capture_type="live_scout", record_unreliable=False, user_id=uid))

# ========================================================
# 4. SOIL MOISTURE TELEMETRY
# ========================================================
DEFAULT_SOIL_DRY_ADC = 3450
DEFAULT_SOIL_WET_ADC = 1350
DEFAULT_SOIL_ADC_PIN = 34
DEFAULT_DHT_PIN = 27
SOIL_RECORD_INTERVAL_SEC = 60
MIN_SOIL_CALIBRATION_SPAN = 350
VALID_ADC1_PINS = {32, 33, 34, 35, 36, 39}

GROWTH_STAGE_OFFSETS = {
    "seedling": {"label": "Seedling / Germination", "min_delta": 5, "max_delta": 0},
    "vegetative": {"label": "Vegetative Growth", "min_delta": 0, "max_delta": 0},
    "flowering": {"label": "Flowering / Fruit Set", "min_delta": 5, "max_delta": 5},
    "maturity": {"label": "Maturity / Pre-Harvest", "min_delta": -5, "max_delta": -5}
}

CROP_MOISTURE_PROFILES = {
    "tomato": {"name": "Tomato", "min": 45, "max": 70, "tip": "Keep root moisture steady; avoid dry spells that stress fruiting plants."},
    "rice": {"name": "Rice (Paddy)", "min": 65, "max": 90, "tip": "Keep paddy soil consistently wet during active growth and grain filling."},
    "wheat": {"name": "Wheat", "min": 35, "max": 60, "tip": "Water well at root and flowering stages while avoiding standing water."},
    "corn": {"name": "Corn (Maize)", "min": 45, "max": 70, "tip": "Even root moisture supports strong leaf growth and cob development."},
    "potato": {"name": "Potato", "min": 55, "max": 75, "tip": "Steady moisture supports smooth tubers; avoid waterlogged soil."},
    "chili": {"name": "Chili / Pepper", "min": 40, "max": 65, "tip": "Moderate moisture supports flowering without causing root rot."},
    "cotton": {"name": "Cotton", "min": 35, "max": 60, "tip": "Maintain moderate moisture during flowering and boll formation."},
    "banana": {"name": "Banana", "min": 60, "max": 80, "tip": "Shallow roots dry fast and need regular watering to stay moist."},
    "okra": {"name": "Okra (Ladies Finger)", "min": 40, "max": 65, "tip": "Water steadily during pod growth and avoid soggy soil."},
    "onion": {"name": "Onion", "min": 45, "max": 70, "tip": "Light, regular watering helps bulb sizing; reduce near harvest."},
    "sugarcane": {"name": "Sugarcane", "min": 55, "max": 80, "tip": "Keep soil evenly moist during tillering and rapid stem growth."},
    "groundnut": {"name": "Groundnut (Peanut)", "min": 30, "max": 55, "tip": "Prefers well-drained moderately moist soil without over-watering."},
    "grape": {"name": "Grape", "min": 35, "max": 60, "tip": "Moderate root moisture supports fruit quality without soggy roots."},
    "apple": {"name": "Apple", "min": 45, "max": 70, "tip": "Provide steady root moisture during flowering and fruit growth."}
}

soil_live_state = {
    "last_db_ts": 0.0,
    "last_live_ts": 0.0,
    "last_client_seq_ts": "",
    "valid": True,
    "error_reason": "",
    "latest": None
}

dht_live_state = {
    "last_db_ts": 0.0,
    "last_live_ts": 0.0,
    "valid": False,
    "error_reason": "Awaiting live air temperature and humidity update",
    "latest": None
}

def _get_dht_status_snapshot():
    """Returns verified air temperature & humidity state without exposing invalid readings."""
    recent_dht = db.get_recent_dht_readings(limit=1)
    dht_fresh = dht_live_state["last_live_ts"] > 0 and (time.time() - dht_live_state["last_live_ts"]) <= 180
    latest = dht_live_state["latest"] if dht_fresh else (recent_dht[-1] if recent_dht else None)
    if not dht_fresh and latest and latest.get("timestamp"):
        try:
            ts = datetime.strptime(latest["timestamp"], "%Y-%m-%d %H:%M:%S")
            dht_fresh = (datetime.now(timezone.utc).replace(tzinfo=None) - ts).total_seconds() <= 180
        except Exception:
            dht_fresh = False

    is_valid = bool(dht_live_state["valid"]) if dht_live_state["last_live_ts"] > 0 and dht_fresh else bool(latest and latest.get("is_valid"))
    status = "online" if (dht_fresh and is_valid) else ("sensor_error" if dht_fresh and not is_valid else "offline")
    return {
        "board_id": (latest or {}).get("board_id", "soil-node-01"),
        "status": status,
        "valid": bool(is_valid and dht_fresh),
        "temperature_c": latest.get("temperature_c") if (is_valid and latest) else None,
        "humidity_pct": latest.get("humidity_pct") if (is_valid and latest) else None,
        "timestamp": (latest or {}).get("timestamp"),
        "time_label": (latest or {}).get("time_label"),
        "error_reason": dht_live_state.get("error_reason", "") if status == "sensor_error" else ("Air weather monitor offline" if status == "offline" else ""),
        "note": "Live ambient temperature and humidity around your crops."
    }

def _build_crop_watering_advice(moisture_pct, soil_valid=True, soil_online=True, field_override=None):
    """
    Evaluates irrigation recommendation using soil moisture as primary input,
    crop + growth-stage configurable thresholds, and DHT11 air context when valid.
    Produces exact 4 statuses:
      - Water Needed
      - Moisture Optimal
      - Soil Too Wet
      - Unable to Calculate – Check Sensor
    """
    raw_crop = (db.get_setting("soil_crop_type", "tomato") or "tomato").strip().lower()
    raw_stage = (db.get_setting("soil_growth_stage", "vegetative") or "vegetative").strip().lower()
    if field_override and field_override.get("crop_type"):
        raw_crop = str(field_override["crop_type"]).strip().lower()
    if field_override and field_override.get("growth_stage"):
        raw_stage = str(field_override["growth_stage"]).strip().lower()

    if raw_crop not in CROP_MOISTURE_PROFILES:
        raw_crop = "tomato"
    if raw_stage not in GROWTH_STAGE_OFFSETS:
        raw_stage = "vegetative"

    profile = CROP_MOISTURE_PROFILES[raw_crop]
    stage_meta = GROWTH_STAGE_OFFSETS[raw_stage]

    custom_min = db.get_setting(f"crop_min_{raw_crop}", "")
    custom_max = db.get_setting(f"crop_max_{raw_crop}", "")
    if field_override and field_override.get("moisture_min") is not None:
        custom_min = field_override["moisture_min"]
    if field_override and field_override.get("moisture_max") is not None:
        custom_max = field_override["moisture_max"]

    try:
        req_min = float(custom_min) if str(custom_min).strip() != "" else max(15.0, min(85.0, float(profile["min"]) + stage_meta["min_delta"]))
        req_max = float(custom_max) if str(custom_max).strip() != "" else max(req_min + 10.0, min(95.0, float(profile["max"]) + stage_meta["max_delta"]))
    except (TypeError, ValueError):
        req_min = float(profile["min"])
        req_max = float(profile["max"])

    dht = _get_dht_status_snapshot()
    env_context = None
    if dht["valid"] and dht["temperature_c"] is not None and dht["humidity_pct"] is not None:
        t_c = float(dht["temperature_c"])
        h_p = float(dht["humidity_pct"])
        if t_c >= 33.0 and h_p <= 45.0:
            env_context = f"Warm dry air ({t_c:.1f}°C, {h_p:.0f}% RH) increases soil evaporation; monitor top root zone closely."
        elif h_p >= 85.0:
            env_context = f"Humid air ({t_c:.1f}°C, {h_p:.0f}% RH) slows evaporation and increases fungal risk on wet foliage."
        else:
            env_context = f"Ambient conditions: {t_c:.1f}°C air temp, {h_p:.0f}% relative humidity."

    if not soil_online or not soil_valid or moisture_pct is None:
        return {
            "crop_key": raw_crop,
            "crop_name": profile["name"],
            "growth_stage": raw_stage,
            "growth_stage_label": stage_meta["label"],
            "required_min_pct": int(round(req_min)),
            "required_max_pct": int(round(req_max)),
            "needs_water": False,
            "status": "unable_to_calculate",
            "status_label": "Unable to Calculate – Check Connection",
            "reason": soil_live_state.get("error_reason") or "Live moisture update unavailable right now. Please check field connectivity.",
            "deficit_pct": 0.0,
            "env_context": env_context,
            "tip": profile["tip"],
            "threshold_note": "Target ranges can be adjusted above to match your soil and local crop needs."
        }

    pct = float(moisture_pct)
    if pct < req_min:
        status = "water_needed"
        status_label = "Water Needed"
        needs_water = True
        deficit = round(req_min - pct, 1)
        reason = f"Soil moisture ({pct:.1f}%) is {deficit}% below {profile['name']} ({stage_meta['label']}) minimum target ({int(round(req_min))}%)."
    elif pct > req_max:
        status = "soil_too_wet"
        status_label = "Soil Too Wet"
        needs_water = False
        deficit = 0.0
        reason = f"Soil moisture ({pct:.1f}%) exceeds {profile['name']} ({stage_meta['label']}) upper target ({int(round(req_max))}%). Pause watering to protect roots."
    else:
        status = "moisture_optimal"
        status_label = "Moisture Optimal"
        needs_water = False
        deficit = 0.0
        reason = f"Soil moisture ({pct:.1f}%) is within the configured target range ({int(round(req_min))}%–{int(round(req_max))}%) for {profile['name']}."

    return {
        "crop_key": raw_crop,
        "crop_name": profile["name"],
        "growth_stage": raw_stage,
        "growth_stage_label": stage_meta["label"],
        "required_min_pct": int(round(req_min)),
        "required_max_pct": int(round(req_max)),
        "needs_water": needs_water,
        "status": status,
        "status_label": status_label,
        "reason": reason,
        "deficit_pct": deficit,
        "env_context": env_context,
        "tip": profile["tip"],
        "threshold_note": "Target ranges can be adjusted to match your crop and soil."
    }

def _get_active_soil_bounds():
    """Returns active (dry_adc, wet_adc, is_custom) calibration bounds."""
    d_raw = db.get_setting("soil_dry_adc") or ""
    w_raw = db.get_setting("soil_wet_adc") or ""
    try:
        if d_raw != "" and w_raw != "":
            d_val = float(d_raw)
            w_val = float(w_raw)
            if abs(d_val - w_val) >= MIN_SOIL_CALIBRATION_SPAN:
                return d_val, w_val, True
    except (TypeError, ValueError):
        pass
    return float(DEFAULT_SOIL_DRY_ADC), float(DEFAULT_SOIL_WET_ADC), False

def _get_active_soil_pin():
    raw_pin = db.get_setting("soil_adc_pin", str(DEFAULT_SOIL_ADC_PIN))
    try:
        pin = int(raw_pin)
        if pin in VALID_ADC1_PINS:
            return pin
    except (TypeError, ValueError):
        pass
    return DEFAULT_SOIL_ADC_PIN

def _compute_soil_moisture_pct(raw_adc, dry_adc=None, wet_adc=None):
    """
    Computes calibrated soil moisture percentage (0.0-100.0) using:
      Moisture (%) = ((Dry Value - Current Value) / (Dry Value - Wet Value)) * 100
    Note: This is an application-level calibrated index, not laboratory VWC.
    """
    if dry_adc is None or wet_adc is None:
        dry_adc, wet_adc, _ = _get_active_soil_bounds()
    d_val = float(dry_adc)
    w_val = float(wet_adc)
    if abs(d_val - w_val) < MIN_SOIL_CALIBRATION_SPAN:
        d_val = float(DEFAULT_SOIL_DRY_ADC)
        w_val = float(DEFAULT_SOIL_WET_ADC)

    adc = float(raw_adc)
    pct = ((d_val - adc) / (d_val - w_val)) * 100.0
    return round(max(0.0, min(100.0, pct)), 1)

def _validate_soil_adc(raw_adc, soil_valid_flag=True, is_custom_cal=False):
    """Detects disconnected, floating, shorted, or out-of-range soil probe readings."""
    if not soil_valid_flag:
        return False, "Soil reading out of range"
    try:
        adc = int(round(float(raw_adc)))
    except (TypeError, ValueError):
        return False, "Invalid soil reading format"
    if adc < 0 or adc > 4095:
        return False, f"Soil reading ({adc}) outside valid operating range"
    if not is_custom_cal and (adc <= 40 or adc >= 4092):
        return False, "Soil probe disconnected or needs check"
    return True, ""

def _store_dht_telemetry(temperature_c, humidity_pct, dht_valid=True, error_reason="", board_id="soil-node-01", sensor_pin=DEFAULT_DHT_PIN, field_id=None, user_id=None):
    """Validates and stores air temperature and humidity readings independently."""
    now_ts = time.time()
    now_local = datetime.now()
    valid = bool(dht_valid)
    t_val = None
    h_val = None
    err = (error_reason or "").strip()

    if valid:
        try:
            t_val = float(temperature_c)
            h_val = float(humidity_pct)
            if math.isnan(t_val) or math.isnan(h_val) or math.isinf(t_val) or math.isinf(h_val):
                valid = False
                err = "Air temperature or humidity value is invalid"
            elif not (-10.0 <= t_val <= 60.0) or not (5.0 <= h_val <= 99.0):
                valid = False
                err = f"Air reading out of physical range ({t_val}C, {h_val}%)"
        except (TypeError, ValueError):
            valid = False
            err = err or "Missing or invalid air climate reading"

    dht_live_state["last_live_ts"] = now_ts
    dht_live_state["valid"] = valid
    dht_live_state["error_reason"] = "" if valid else (err or "Air climate read failed")

    if valid:
        t_round = round(t_val, 1)
        h_round = round(h_val, 1)
        dht_live_state["latest"] = {
            "temperature_c": t_round,
            "humidity_pct": h_round,
            "is_valid": 1,
            "board_id": board_id or "soil-node-01",
            "sensor_pin": int(sensor_pin or DEFAULT_DHT_PIN),
            "field_id": field_id,
            "time_label": now_local.strftime("%H:%M:%S"),
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        }
        if (now_ts - dht_live_state["last_db_ts"]) >= SOIL_RECORD_INTERVAL_SEC:
            db.insert_dht_reading(
                t_round, h_round, is_valid=1, board_id=board_id,
                sensor_pin=sensor_pin, field_id=field_id, user_id=user_id
            )
            dht_live_state["last_db_ts"] = now_ts
    return _get_dht_status_snapshot()

def _store_soil_telemetry(raw_adc, voltage_mv=0, reported_pin=None, board_id="soil-node-01", field_id=None, user_id=None, soil_valid=True):
    """Validates and updates live soil moisture state and logs valid 1-minute snapshots to SQLite."""
    dry_val, wet_val, is_custom = _get_active_soil_bounds()
    configured_pin = _get_active_soil_pin()
    pin_val = int(reported_pin or configured_pin)
    is_valid, err_reason = _validate_soil_adc(raw_adc, soil_valid_flag=soil_valid, is_custom_cal=is_custom)

    now_ts = time.time()
    now_local = datetime.now()
    soil_live_state["last_live_ts"] = now_ts
    soil_live_state["valid"] = is_valid
    soil_live_state["error_reason"] = err_reason

    if not is_valid:
        return {
            "status": "sensor_error",
            "sensor_status": "invalid",
            "valid": False,
            "message": err_reason,
            "moisture_pct": None,
            "dry_adc": int(round(dry_val)),
            "wet_adc": int(round(wet_val)),
            "adc_pin": configured_pin
        }

    moisture_pct = _compute_soil_moisture_pct(raw_adc, dry_val, wet_val)
    threshold = float(db.get_setting("moisture_threshold", 30))
    is_low = 1 if moisture_pct < threshold else 0

    soil_live_state["latest"] = {
        "raw_adc": int(round(float(raw_adc))),
        "voltage_mv": int(voltage_mv or 0),
        "moisture_pct": moisture_pct,
        "adc_pin": pin_val,
        "board_id": board_id or "soil-node-01",
        "field_id": field_id,
        "is_low": is_low,
        "is_valid": 1,
        "time_label": now_local.strftime("%H:%M:%S"),
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    }

    reading_id = None
    if (now_ts - soil_live_state["last_db_ts"]) >= SOIL_RECORD_INTERVAL_SEC:
        prev_readings = db.get_recent_soil_readings(limit=1)
        prev_was_low = bool(prev_readings and prev_readings[0].get("is_low"))

        reading_id = db.insert_soil_reading(
            int(round(float(raw_adc))), moisture_pct, is_low=is_low,
            voltage_mv=int(voltage_mv or 0), adc_pin=pin_val,
            board_id=board_id, field_id=field_id, user_id=user_id, is_valid=1
        )
        soil_live_state["last_db_ts"] = now_ts

        if is_low and not prev_was_low:
            db.insert_notification(
                "warning",
                "Low Soil Moisture Alert ⚠️",
                f"Soil moisture dropped to {moisture_pct}% (Below configured threshold of {threshold}%). Please inspect and water crops."
            )

    return {
        "status": "success",
        "sensor_status": "valid",
        "valid": True,
        "reading_id": reading_id,
        "stored_in_history": reading_id is not None,
        "record_interval_seconds": SOIL_RECORD_INTERVAL_SEC,
        "moisture_pct": moisture_pct,
        "alert_triggered": bool(is_low),
        "dry_adc": int(round(dry_val)),
        "wet_adc": int(round(wet_val)),
        "adc_pin": configured_pin
    }

class SoilSerialBridge:
    """
    Zero-dependency Windows Win32 USB Serial bridge for COM4 (Sri Eshwar IoT-U1.0).
    Automatically ingests [SOIL_JSON] telemetry over USB whenever Wi-Fi HTTP posts pause
    (for example when laptop switches to a 5 GHz Wi-Fi network), and yields COM4 when Wi-Fi resumes.
    """
    def __init__(self, port_name="COM4", baud=115200):
        self.port_name = port_name
        self.baud = baud
        self.last_http_ts = 0.0
        self.pause_until = 0.0
        self.pending_cmd = None
        self.lock = threading.Lock()
        self._started = False

    def mark_http_alive(self):
        self.last_http_ts = time.time()

    def pause(self, seconds=45):
        self.pause_until = time.time() + seconds

    def queue_pin_sync(self, pin):
        with self.lock:
            self.pending_cmd = f"SET_PIN:{int(pin)}\n".encode("ascii")

    def start(self):
        if self._started or sys.platform != "win32":
            return
        self._started = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        GENERIC_READ = 0x80000000
        GENERIC_WRITE = 0x40000000
        OPEN_EXISTING = 3
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

        class DCB(ctypes.Structure):
            _fields_ = [
                ("DCBlength", wintypes.DWORD),
                ("BaudRate", wintypes.DWORD),
                ("fBitFields", wintypes.DWORD),
                ("wReserved", wintypes.WORD),
                ("XonLim", wintypes.WORD),
                ("XoffLim", wintypes.WORD),
                ("ByteSize", wintypes.BYTE),
                ("Parity", wintypes.BYTE),
                ("StopBits", wintypes.BYTE),
                ("XonChar", ctypes.c_char),
                ("XoffChar", ctypes.c_char),
                ("ErrorChar", ctypes.c_char),
                ("EofChar", ctypes.c_char),
                ("EvtChar", ctypes.c_char),
                ("wReserved1", wintypes.WORD),
            ]

        class COMMTIMEOUTS(ctypes.Structure):
            _fields_ = [
                ("ReadIntervalTimeout", wintypes.DWORD),
                ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
                ("ReadTotalTimeoutConstant", wintypes.DWORD),
                ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
                ("WriteTotalTimeoutConstant", wintypes.DWORD),
            ]

        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.GetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
        kernel32.SetCommState.argtypes = [wintypes.HANDLE, ctypes.POINTER(DCB)]
        kernel32.SetCommTimeouts.argtypes = [wintypes.HANDLE, ctypes.POINTER(COMMTIMEOUTS)]
        kernel32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        kernel32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]

        handle = None
        buf = b""
        while True:
            try:
                now = time.time()
                http_fresh = (now - self.last_http_ts) < 5.0
                paused = now < self.pause_until
                if http_fresh or paused:
                    if handle is not None:
                        kernel32.CloseHandle(handle)
                        handle = None
                        buf = b""
                    time.sleep(1.0)
                    continue

                if handle is None:
                    h = kernel32.CreateFileW(f"\\\\.\\{self.port_name}", GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
                    if h == INVALID_HANDLE_VALUE or not h:
                        time.sleep(3.0)
                        continue
                    dcb = DCB()
                    dcb.DCBlength = ctypes.sizeof(DCB)
                    if kernel32.GetCommState(h, ctypes.byref(dcb)):
                        dcb.BaudRate = self.baud
                        dcb.ByteSize = 8
                        dcb.Parity = 0
                        dcb.StopBits = 0
                        # Keep fBinary=1, fDtrControl=0, fRtsControl=0 so ESP32 does not reset
                        dcb.fBitFields = 0x00000001
                        kernel32.SetCommState(h, ctypes.byref(dcb))
                    to = COMMTIMEOUTS(20, 0, 200, 0, 200)
                    kernel32.SetCommTimeouts(h, ctypes.byref(to))
                    handle = h
                    buf = b""

                with self.lock:
                    cmd = self.pending_cmd
                    self.pending_cmd = None
                if cmd:
                    written = wintypes.DWORD(0)
                    kernel32.WriteFile(handle, cmd, len(cmd), ctypes.byref(written), None)

                raw_buf = ctypes.create_string_buffer(512)
                read_bytes = wintypes.DWORD(0)
                ok = kernel32.ReadFile(handle, raw_buf, 512, ctypes.byref(read_bytes), None)
                if not ok:
                    kernel32.CloseHandle(handle)
                    handle = None
                    time.sleep(2.0)
                    continue

                if read_bytes.value > 0:
                    buf += raw_buf.raw[:read_bytes.value]
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        text = line.decode("utf-8", errors="ignore").strip()
                        if "[SOIL_JSON]" in text:
                            jtxt = text.split("[SOIL_JSON]", 1)[1].strip()
                            try:
                                payload = json.loads(jtxt)
                                if payload.get("raw_adc") is not None:
                                    _store_soil_telemetry(
                                        payload["raw_adc"],
                                        voltage_mv=payload.get("voltage_mv", 0),
                                        reported_pin=payload.get("adc_pin", 34),
                                        board_id=payload.get("board_id", "soil-node-01"),
                                        soil_valid=payload.get("soil_valid", True)
                                    )
                                if "temperature_c" in payload or "dht_valid" in payload:
                                    _store_dht_telemetry(
                                        payload.get("temperature_c"),
                                        payload.get("humidity_pct"),
                                        dht_valid=payload.get("dht_valid", True),
                                        error_reason=payload.get("dht_error", ""),
                                        board_id=payload.get("board_id", "soil-node-01"),
                                        sensor_pin=payload.get("dht_pin", DEFAULT_DHT_PIN)
                                    )
                            except Exception:
                                pass
                else:
                    time.sleep(0.15)
            except Exception:
                if handle is not None:
                    try:
                        kernel32.CloseHandle(handle)
                    except Exception:
                        pass
                    handle = None
                time.sleep(2.0)

soil_serial_bridge = SoilSerialBridge("COM4", 115200)
soil_serial_bridge.start()

@app.route("/api/soil/reading", methods=["POST"])
def ingest_soil_reading():
    """
    Ingestion endpoint for Sensor ESP32 (Board 2: Soil GPIO34 + optional bundled DHT11 GPIO27).
    Validates raw ADC, handles invalid/disconnected sensor states, stores valid soil telemetry,
    and updates DHT11 environmental state independently when included.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid JSON payload"}), 400

    board_id = str(data.get("board_id") or "soil-node-01").strip()
    try:
        field_id = int(data["field_id"]) if data.get("field_id") is not None else None
    except (TypeError, ValueError):
        field_id = None

    raw_adc = data.get("raw_adc")
    if raw_adc is None and isinstance(data.get("soil"), dict):
        raw_adc = data["soil"].get("raw_adc")
    try:
        voltage_mv = int(data.get("voltage_mv") or (data.get("soil") or {}).get("voltage_mv") or 0)
    except (TypeError, ValueError):
        voltage_mv = 0
    try:
        reported_pin = int(data.get("adc_pin") or (data.get("soil") or {}).get("adc_pin") or _get_active_soil_pin())
    except (TypeError, ValueError):
        reported_pin = _get_active_soil_pin()

    soil_valid = data.get("soil_valid")
    if soil_valid is None and isinstance(data.get("soil"), dict):
        soil_valid = data["soil"].get("valid")
    if soil_valid is None:
        soil_valid = True

    if raw_adc is None and soil_valid:
        return jsonify({"status": "error", "message": "Missing raw_adc"}), 400

    soil_serial_bridge.mark_http_alive()
    res = _store_soil_telemetry(
        raw_adc if raw_adc is not None else -1,
        voltage_mv=voltage_mv,
        reported_pin=reported_pin,
        board_id=board_id,
        field_id=field_id,
        soil_valid=bool(soil_valid)
    )

    # Process optional bundled DHT11 reading independently without conflating soil & air humidity
    dht_block = data.get("dht11") if isinstance(data.get("dht11"), dict) else None
    if dht_block is not None or ("temperature_c" in data or "dht_valid" in data):
        src = dht_block if dht_block is not None else data
        res["dht11"] = _store_dht_telemetry(
            src.get("temperature_c"),
            src.get("humidity_pct"),
            dht_valid=src.get("valid", src.get("dht_valid", True)),
            error_reason=src.get("error", src.get("dht_error", "")),
            board_id=board_id,
            sensor_pin=src.get("pin", DEFAULT_DHT_PIN),
            field_id=field_id
        )

    return jsonify(res), (200 if res.get("valid", True) else 422)

@app.route("/api/sensors/dht11", methods=["GET", "POST"])
def dht11_telemetry_endpoint():
    """Receives or returns standalone DHT11 air temperature & relative humidity readings (GPIO27)."""
    if request.method == "GET":
        limit = min(100, max(1, int(request.args.get("limit", 24))))
        return jsonify({
            "status": "success",
            "dht11": _get_dht_status_snapshot(),
            "readings": db.get_recent_dht_readings(limit=limit)
        })

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid JSON payload"}), 400
    board_id = str(data.get("board_id") or "soil-node-01").strip()
    try:
        field_id = int(data["field_id"]) if data.get("field_id") is not None else None
    except (TypeError, ValueError):
        field_id = None
    snap = _store_dht_telemetry(
        data.get("temperature_c"),
        data.get("humidity_pct"),
        dht_valid=data.get("valid", data.get("dht_valid", True)),
        error_reason=data.get("error", data.get("error_reason", "")),
        board_id=board_id,
        sensor_pin=data.get("pin", DEFAULT_DHT_PIN),
        field_id=field_id
    )
    return jsonify({"status": "success" if snap["valid"] else "sensor_error", "dht11": snap}), (200 if snap["valid"] else 422)

@app.route("/api/soil/serial_release", methods=["POST"])
def release_soil_serial():
    """Temporarily pauses USB serial COM4 bridge (e.g. before Arduino firmware upload)."""
    data = request.get_json(silent=True) or {}
    secs = min(180, max(5, int(data.get("seconds", 45))))
    soil_serial_bridge.pause(secs)
    return jsonify({"status": "success", "paused_seconds": secs})

@app.route("/api/soil/pin", methods=["POST"])
def set_soil_pin():
    """Updates the target ADC1 GPIO pin (32, 33, 34, 35, 36, or 39) synced to ESP32."""
    data = request.get_json(silent=True) or {}
    try:
        pin = int(data.get("pin"))
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "Invalid GPIO pin"}), 400
    if pin not in VALID_ADC1_PINS:
        return jsonify({"status": "error", "message": "Pin must be an ADC1 pin (32, 33, 34, 35, 36, 39)"}), 400
    db.set_setting("soil_adc_pin", str(pin))
    soil_serial_bridge.queue_pin_sync(pin)
    user = _get_current_user()
    if user:
        db.insert_user_activity(user["id"], "soil_pin_change", f"Set active soil pin to GPIO {pin}", _client_ip())
    return jsonify({"status": "success", "adc_pin": pin})

@app.route("/api/soil/calibrate", methods=["POST"])
def calibrate_soil_sensor():
    """Calibrates Dry (0%), Wet (100%), manual custom ADC bounds, or resets calibration baseline."""
    data = request.get_json(silent=True) or {}
    point = data.get("point")
    recent = db.get_recent_soil_readings(limit=1)

    if point == "reset":
        db.set_setting("soil_dry_adc", "")
        db.set_setting("soil_wet_adc", "")
        new_pct = _compute_soil_moisture_pct(recent[0]["raw_adc"], DEFAULT_SOIL_DRY_ADC, DEFAULT_SOIL_WET_ADC) if recent else 0.0
        return jsonify({
            "status": "success",
            "point": "reset",
            "moisture_pct": new_pct,
            "soil_dry_adc": str(DEFAULT_SOIL_DRY_ADC),
            "soil_wet_adc": str(DEFAULT_SOIL_WET_ADC),
            "message": f"Restored factory calibration (Dry: {DEFAULT_SOIL_DRY_ADC}, Wet: {DEFAULT_SOIL_WET_ADC})"
        })

    if point == "manual":
        try:
            d_val = int(round(float(data.get("dry_adc"))))
            w_val = int(round(float(data.get("wet_adc"))))
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "Enter numeric dry and wet calibration values (0-4095)."}), 400
        if not (0 <= d_val <= 4095 and 0 <= w_val <= 4095) or abs(d_val - w_val) < MIN_SOIL_CALIBRATION_SPAN:
            return jsonify({"status": "error", "message": f"Dry and Wet calibration values must differ by at least {MIN_SOIL_CALIBRATION_SPAN}."}), 400
        db.set_setting("soil_dry_adc", str(d_val))
        db.set_setting("soil_wet_adc", str(w_val))
        latest_source = soil_live_state["latest"] or (recent[0] if recent else None)
        new_pct = _compute_soil_moisture_pct(latest_source["raw_adc"], d_val, w_val) if latest_source else None
        return jsonify({
            "status": "success",
            "point": "manual",
            "moisture_pct": new_pct,
            "soil_dry_adc": str(d_val),
            "soil_wet_adc": str(w_val),
            "message": f"Saved custom calibration (Dry: {d_val}, Wet: {w_val})"
        })

    latest_source = soil_live_state["latest"] or (recent[0] if recent else None)
    if not latest_source:
        return jsonify({"status": "error", "message": "No moisture reading available yet"}), 400

    latest_adc = int(round(float(latest_source["raw_adc"])))
    if point == "dry":
        wet_cur = db.get_setting("soil_wet_adc") or str(DEFAULT_SOIL_WET_ADC)
        if abs(latest_adc - int(float(wet_cur or DEFAULT_SOIL_WET_ADC))) < MIN_SOIL_CALIBRATION_SPAN:
            wet_cur = str(DEFAULT_SOIL_WET_ADC)
            db.set_setting("soil_wet_adc", wet_cur)
        db.set_setting("soil_dry_adc", str(latest_adc))
    elif point == "wet":
        dry_cur = db.get_setting("soil_dry_adc") or str(DEFAULT_SOIL_DRY_ADC)
        if abs(int(float(dry_cur or DEFAULT_SOIL_DRY_ADC)) - latest_adc) < MIN_SOIL_CALIBRATION_SPAN:
            return jsonify({
                "status": "error",
                "message": "Current reading is too close to the dry baseline. Place the probe in water or wet soil first before marking Wet."
            }), 400
        db.set_setting("soil_wet_adc", str(latest_adc))
        if not db.get_setting("soil_dry_adc"):
            db.set_setting("soil_dry_adc", str(DEFAULT_SOIL_DRY_ADC))
    else:
        return jsonify({"status": "error", "message": "Invalid calibration point"}), 400

    dry_val, wet_val, _ = _get_active_soil_bounds()
    new_pct = _compute_soil_moisture_pct(latest_adc, dry_val, wet_val)
    return jsonify({
        "status": "success",
        "point": point,
        "adc": latest_adc,
        "moisture_pct": new_pct,
        "soil_dry_adc": str(int(round(dry_val))),
        "soil_wet_adc": str(int(round(wet_val)))
    })

@app.route("/api/soil/history", methods=["GET"])
def get_soil_history():
    """Returns recent soil moisture readings, DHT11 air state, trend, calibration & crop+stage irrigation advice."""
    limit = int(request.args.get("limit", 24))
    current_user = _get_current_user()
    readings = db.get_recent_soil_readings(limit=limit)
    threshold = float(db.get_setting("moisture_threshold", 30))

    pcts = [float(r.get("moisture_pct", 0)) for r in readings]
    trend = "steady"
    if len(pcts) >= 4:
        early = sum(pcts[:len(pcts)//2]) / max(1, len(pcts)//2)
        recent_avg = sum(pcts[len(pcts)//2:]) / max(1, len(pcts) - len(pcts)//2)
        if recent_avg - early >= 1.5:
            trend = "rising"
        elif early - recent_avg >= 1.5:
            trend = "drying"

    dry_val, wet_val, is_custom = _get_active_soil_bounds()
    active_pin = _get_active_soil_pin()
    soil_fresh = soil_live_state["last_live_ts"] > 0 and (time.time() - soil_live_state["last_live_ts"]) <= 180
    live_reading = soil_live_state["latest"] if soil_fresh else (readings[-1] if readings else None)
    if not soil_fresh and live_reading and live_reading.get("timestamp"):
        try:
            ts = datetime.strptime(live_reading["timestamp"], "%Y-%m-%d %H:%M:%S")
            soil_fresh = (datetime.now(timezone.utc).replace(tzinfo=None) - ts).total_seconds() <= 180
        except Exception:
            soil_fresh = False

    soil_valid = bool(soil_live_state.get("valid", True)) if soil_fresh else False
    cur_pct = float(live_reading.get("moisture_pct")) if (live_reading and soil_valid and live_reading.get("moisture_pct") is not None) else None

    user_fields = db.get_user_fields(current_user["id"]) if current_user else []
    active_field = user_fields[0] if user_fields else None
    crop_watering = _build_crop_watering_advice(
        cur_pct, soil_valid=soil_valid, soil_online=soil_fresh, field_override=active_field
    )
    dht_state = _get_dht_status_snapshot()

    return jsonify({
        "status": "success",
        "threshold": threshold,
        "interval_seconds": SOIL_RECORD_INTERVAL_SEC,
        "sensor_status": "invalid" if (soil_fresh and not soil_valid) else ("online" if soil_fresh else "offline"),
        "sensor_valid": soil_valid,
        "sensor_error": soil_live_state.get("error_reason", "") if not soil_valid else "",
        "live_reading": live_reading,
        "readings": readings,
        "dht11": dht_state,
        "crop_watering": crop_watering,
        "crop_profiles": CROP_MOISTURE_PROFILES,
        "growth_stages": GROWTH_STAGE_OFFSETS,
        "fields": user_fields,
        "stats": {
            "min_pct": round(min(pcts), 1) if pcts else 0.0,
            "max_pct": round(max(pcts), 1) if pcts else 0.0,
            "avg_pct": round(sum(pcts) / len(pcts), 1) if pcts else 0.0,
            "trend": trend,
            "calibration_mode": "custom" if is_custom else "factory",
            "dry_adc": str(int(round(dry_val))),
            "wet_adc": str(int(round(wet_val))),
            "adc_pin": active_pin,
            "formula": "Moisture (%) = ((Dry Value - Current Value) / (Dry Value - Wet Value)) × 100",
            "vwc_note": "Calibrated relative percentage (not laboratory volumetric water content without soil-specific calibration)."
        }
    })

# ========================================================
# 5. NOTIFICATIONS ENDPOINTS
# ========================================================
@app.route("/api/notifications", methods=["GET"])
def get_notifications():
    """Fetches system notifications from SQLite."""
    limit = int(request.args.get("limit", 20))
    notifs = db.get_all_notifications(limit=limit)
    return jsonify({
        "status": "success",
        "notifications": notifs
    })

@app.route("/api/notifications/clear", methods=["POST"])
def clear_notifications():
    """Clears all notifications."""
    db.clear_all_notifications()
    return jsonify({"status": "success", "message": "All notifications cleared"})

@app.route("/api/mobile-alerts/config", methods=["GET", "POST"])
def mobile_alerts_config():
    """Reads or updates mobile push/SMS alert settings and recent delivery logs."""
    current_user = _get_current_user()
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if "enabled" in data:
            db.set_setting("mobile_alerts_enabled", "true" if data.get("enabled") else "false")
        if "push_topic" in data:
            topic = str(data.get("push_topic") or "").strip()
            if topic:
                db.set_setting("mobile_push_topic", topic)
        if "webhook_url" in data:
            db.set_setting("mobile_webhook_url", str(data.get("webhook_url") or "").strip())
        if current_user and "phone" in data:
            db.update_user_profile(current_user["id"], phone=str(data.get("phone") or "").strip())

    enabled = (db.get_setting("mobile_alerts_enabled", "true") or "true").strip().lower() in ("1", "true", "yes", "on")
    topic = db.get_setting("mobile_push_topic", "") or ""
    webhook_url = db.get_setting("mobile_webhook_url", "") or ""
    push_url = topic if topic.startswith("http") else (f"https://ntfy.sh/{topic}" if topic else "")
    user_phone = (current_user.get("profile") or {}).get("phone", "") if current_user else ""
    phones = db.get_notification_phones(preferred_phone=user_phone)
    twilio_ready = bool(os.environ.get("TWILIO_ACCOUNT_SID") and os.environ.get("TWILIO_AUTH_TOKEN") and os.environ.get("TWILIO_FROM_NUMBER"))

    return jsonify({
        "status": "success",
        "enabled": enabled,
        "push_topic": topic,
        "push_url": push_url,
        "webhook_url": webhook_url,
        "phone": user_phone or (phones[0] if phones else ""),
        "sms_gateway_ready": bool(twilio_ready or webhook_url),
        "recent_logs": db.get_recent_mobile_alert_logs(limit=10)
    })

@app.route("/api/mobile-alerts/test", methods=["POST"])
def test_mobile_alert():
    """Sends a live test mobile alert immediately across configured channels."""
    current_user = _get_current_user()
    data = request.get_json(silent=True) or {}
    if "push_topic" in data and str(data.get("push_topic") or "").strip():
        db.set_setting("mobile_push_topic", str(data.get("push_topic")).strip())
    if "webhook_url" in data:
        db.set_setting("mobile_webhook_url", str(data.get("webhook_url") or "").strip())
    db.set_setting("mobile_alerts_enabled", "true")

    user_phone = (data.get("phone") or ((current_user.get("profile") or {}).get("phone", "") if current_user else "") or "").strip()
    db.insert_notification(
        "alert",
        "Mobile Alert Test Sent",
        "AgriNova verified mobile disease & pest notification delivery."
    )
    results = send_mobile_detection_alert(
        category="test",
        issue_label="Mobile Alert Connected",
        crop_name="Tomato",
        confidence=100.0,
        recommendation="Your phone will now receive instant alerts whenever crop disease or pests are detected.",
        phone=user_phone,
        source="manual_test",
        sync=True
    ) or []
    return jsonify({
        "status": "success",
        "results": results,
        "recent_logs": db.get_recent_mobile_alert_logs(limit=10)
    })

# ========================================================
# 6. SETTINGS ENDPOINTS
# ========================================================
@app.route("/api/settings", methods=["GET"])
def get_settings():
    """Retrieves all system settings."""
    settings = db.get_all_settings()
    return jsonify({"status": "success", "settings": settings})

@app.route("/api/settings", methods=["POST"])
def update_settings():
    """Updates system settings."""
    data = request.get_json(silent=True) or {}
    for k, v in data.items():
        db.set_setting(k, v)
    current_user = _get_current_user()
    if current_user:
        db.insert_user_activity(current_user["id"], "settings_update", ", ".join(data.keys()), _client_ip())
    return jsonify({"status": "success", "message": "Settings updated successfully"})

# ========================================================
# 7. FUTURE NPK MODULE ENDPOINT
# ========================================================
@app.route("/api/health", methods=["GET"])
def health_check():
    """Production readiness & health check endpoint."""
    return jsonify({
        "status": "healthy",
        "service": "AgriNova Smart Farm Care",
        "ai_loaded": bool(ai_engine.is_loaded)
    })

@app.route("/api/project/download-package", methods=["GET"])
def download_project_package():
    """Downloads the packaged AgriNova Viva project ZIP for signed-in users."""
    import io
    import zipfile

    user = _get_current_user()
    if not user:
        return jsonify({"status": "error", "message": "Please sign in to download the project package."}), 401
    db.insert_user_activity(user["id"], "package_download", "Downloaded AgriNova_Viva_Package.zip", _client_ip())

    pkg_path = os.path.join(BASE_DIR, "AgriNova_Viva_Package.zip")
    if os.path.isfile(pkg_path):
        return send_file(
            pkg_path,
            as_attachment=True,
            download_name="AgriNova_Viva_Package.zip",
            mimetype="application/zip"
        )

    # Cloud-container fallback: build clean ZIP on the fly from active codebase
    buf = io.BytesIO()
    include_dirs = ("backend", "frontend", "database", "hardware", "config", "documentation", "ai_models")
    include_files = ("wsgi.py", "requirements.txt", "Dockerfile", "Procfile", "render.yaml", "start_agrinova.bat", "start_agrinova_public.bat")
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in include_files:
            fpath = os.path.join(BASE_DIR, fname)
            if os.path.isfile(fpath):
                zf.write(fpath, f"AgriNova_Package/{fname}")
        for dname in include_dirs:
            dpath = os.path.join(BASE_DIR, dname)
            if not os.path.isdir(dpath):
                continue
            for root_d, dirs, files in os.walk(dpath):
                dirs[:] = [d for d in dirs if d != "__pycache__"]
                for fn in files:
                    if fn.endswith((".pyc", ".db-wal", ".db-shm")) or fn == "agrinova.db":
                        continue
                    full_f = os.path.join(root_d, fn)
                    rel_f = os.path.relpath(full_f, BASE_DIR)
                    zf.write(full_f, f"AgriNova_Package/{rel_f}")
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name="AgriNova_Viva_Package.zip",
        mimetype="application/zip"
    )

@app.route("/api/npk/status", methods=["GET"])
def get_npk_status():
    """
    Guaranteed rule compliance:
    Displays 'NPK SENSOR NOT CONNECTED – FUTURE INTEGRATION'.
    Physical communication is strictly disabled.
    """
    return jsonify({
        "status": "NOT_CONNECTED",
        "message": "NPK SENSOR NOT CONNECTED – FUTURE INTEGRATION",
        "nitrogen_ppm": None,
        "phosphorus_ppm": None,
        "potassium_ppm": None,
        "hardware_active": False
    })

# ========================================================
# 8. AI AGRICULTURE ASSISTANT CHATBOT ENDPOINT
# ========================================================
@app.route("/api/assistant/chat", methods=["POST"])
def assistant_chat():
    """
    Live-telemetry-aware AI Agronomy Assistant endpoint.
    Supports:
      - Text Q&A across 38+ crop diseases, pests, irrigation, NPK, pH, IPM, and live farm status
      - Optional multipart image upload OR `use_live_camera=true` for inline disease/pest scan
    """
    import base64
    import html as html_mod

    data = request.get_json(silent=True) or {}
    query = (request.form.get("message") or data.get("message") or "").strip()
    lang = (request.form.get("lang") or data.get("lang") or "en").strip().lower()
    use_live_cam = bool(data.get("use_live_camera")) or (request.form.get("use_live_camera") == "true")

    # 1. Check for Image Analysis inside Chatbot (uploaded photo or live ESP32-CAM snapshot)
    image_bytes = extract_image_bytes(request)
    if not image_bytes and (use_live_cam or any(p in query.lower() for p in ["scan live camera", "analyze current camera", "check live camera", "capture photo"])):
        cam_ip = db.get_setting("camera_ip", config.get("camera", {}).get("ip", "10.23.203.117"))
        try:
            req = urllib.request.Request(f"http://{cam_ip}/capture?t={int(time.time() * 1000)}")
            with urllib.request.urlopen(req, timeout=4.5) as resp:
                image_bytes = resp.read()
        except Exception:
            image_bytes = stream_hub.get_fresh_frame(max_age=3.0)
            if not image_bytes:
                return jsonify({
                    "status": "success",
                    "reply": "📷 Plant Camera is not connected right now. Connect your Plant Camera, or upload a leaf photo directly using the 📷 button below for instant Plant Health Analysis!",
                    "category": "camera_offline",
                    "followups": ["How is my farm right now?", "Does Tomato need water?", "Tomato Early Blight treatment"]
                })

    current_user = _get_current_user()
    uid = current_user["id"] if current_user else None

    if image_bytes:
        crop_hint = db.get_setting("soil_crop_type", "") or ""
        d_res = ai_engine.classify_disease(image_bytes, crop_hint=crop_hint)
        b64_img = base64.b64encode(image_bytes).decode("ascii")

        # Step 1: Reject human without plant or discard non-plant image immediately
        if not d_res.get("plant_detected", False):
            is_human = bool(d_res.get("human_detected", False))
            reply = (
                "🚫 <strong>Image Rejected:</strong> A human face or person was detected without a plant or crop. "
                "Please point the camera directly at a plant leaf."
                if is_human else
                "🗑️ <strong>Image Discarded:</strong> No plant or crop foliage detected in this image. "
                "Please upload a clear close-up photo of a crop leaf."
            )
            if uid:
                db.insert_user_chat_message(uid, "user", html_mod.escape(query or "📸 Plant Photo Check"), "image_scan")
                db.insert_user_chat_message(uid, "bot", reply, "image_rejected" if is_human else "image_discarded")
            return jsonify({
                "status": d_res.get("status"),
                "plant_detected": False,
                "human_detected": is_human,
                "image_action": d_res.get("image_action"),
                "image_stored": False,
                "reply": reply,
                "category": "image_rejected" if is_human else "image_discarded",
                "image_data_url": f"data:image/jpeg;base64,{b64_img}",
                "followups": ["How is my farm right now?", "Does Tomato need water?", "AgriNova Farm Guide"]
            })

        # Step 2: Plant detected -> run pest check too
        p_res = ai_engine.classify_pest(image_bytes)
        d_title = html_mod.escape(str(d_res.get("diagnosis", "Unknown")))
        p_title = html_mod.escape(str(p_res.get("pest_name", "None")))
        d_conf = d_res.get("confidence", 0)
        p_conf = p_res.get("confidence", 0)
        treat = html_mod.escape(str(p_res.get("control") if p_res.get("is_pest") else (d_res.get("organic_treatment") or d_res.get("treatment", ""))))
        symp = html_mod.escape(str(d_res.get("symptoms", "")))

        d_hit = bool(d_res.get("is_diseased") and d_res.get("is_reliable") and float(d_res.get("confidence", 0)) >= 70.0)
        p_hit = bool(p_res.get("is_pest") and p_res.get("is_reliable") and float(p_res.get("confidence", 0)) >= 70.0)
        saved_path = None
        if d_hit or p_hit:
            issue = d_res.get("diagnosis") if d_hit else p_res.get("pest_name")
            conf_v = d_conf if d_hit else p_conf
            ts_chat = datetime.now().strftime("%Y%m%d_%H%M%S")
            prefix = "disease" if d_hit else "pest"
            fname = f"{prefix}_chat_{ts_chat}.jpg"
            with open(os.path.join(UPLOADS_DIR, fname), "wb") as f:
                f.write(image_bytes)
            saved_path = f"uploads/diseased_crops/{fname}"

            db.insert_camera_event(
                capture_type="chat_scan",
                crop_detected=d_res.get("crop", "Crop Foliage"),
                disease_label=d_res.get("diagnosis") if d_hit else None,
                confidence=conf_v,
                is_diseased=1 if d_hit else 0,
                is_pest=1 if p_hit else 0,
                pest_label=p_res.get("pest_name") if p_hit else None,
                image_path=saved_path,
                user_id=uid
            )
            db.insert_notification(
                "alert",
                f"{'Disease' if d_hit else 'Pest'} Detected: {issue}",
                f"Detected {issue} ({conf_v}%) during Assistant photo check."
            )
            user_phone = (current_user.get("profile") or {}).get("phone", "") if current_user else ""
            send_mobile_detection_alert(
                category="disease" if d_hit else "pest",
                issue_label=str(issue),
                crop_name=str(d_res.get("crop", "")),
                confidence=conf_v,
                recommendation=str(p_res.get("control") if p_hit else (d_res.get("organic_treatment") or d_res.get("treatment", ""))),
                phone=user_phone,
                source="assistant_scan"
            )
        badge = "🚨 Plant Issue Detected" if (d_hit or p_hit) else ("🌿 Healthy Plant" if d_res.get("is_reliable") else "⚠️ Unclear Image — Please Retake")
        reply = (
            f"🔬 <strong>Plant Health Check — {badge}</strong><br>"
            f"• <strong>Disease Check:</strong> {d_title} (<strong>{d_conf}%</strong> confidence)<br>"
            f"• <strong>Pest Check:</strong> {p_title} (<strong>{p_conf}%</strong>)<br>"
            f"• <strong>Observations:</strong> {symp}<br>"
            f"• <strong>Recommended Care:</strong> {treat}"
        )
        if uid:
            db.insert_user_chat_message(uid, "user", html_mod.escape(query or "📸 Plant Photo Check"), "image_scan")
            db.insert_user_chat_message(uid, "bot", reply, "image_scan")
            db.insert_user_activity(uid, "chat_scan", f"In-chat image scan: {d_title}", _client_ip())
        return jsonify({
            "status": "success",
            "plant_detected": True,
            "human_detected": False,
            "image_action": "saved" if saved_path else "not_saved",
            "image_stored": saved_path is not None,
            "image_path": saved_path,
            "reply": reply,
            "category": "image_scan",
            "image_data_url": f"data:image/jpeg;base64,{b64_img}",
            "followups": ["How is my farm right now?", "Organic Neem + Soap recipe", "How to prevent this?"]
        })

    if not query:
        return jsonify({
            "status": "success",
            "reply": "Ask me about your farm status, crop watering needs, plant diseases or pests, or attach a leaf photo for instant care advice!",
            "followups": ["How is my farm right now?", "Does Tomato need water?", "Soil nutrient deficiency guide"]
        })

    # 2. Gather Live Farm Telemetry Context for Data-Driven Advice
    recent_soil = db.get_recent_soil_readings(limit=1)
    latest_soil = soil_live_state["latest"] or (recent_soil[-1] if recent_soil else None)
    soil_online = (time.time() - soil_live_state["last_live_ts"]) <= 180
    if not soil_online and latest_soil and latest_soil.get("timestamp"):
        try:
            dt = datetime.strptime(latest_soil["timestamp"], "%Y-%m-%d %H:%M:%S")
            soil_online = (datetime.now(timezone.utc).replace(tzinfo=None) - dt).total_seconds() < 180
        except Exception:
            pass

    cam_ip = db.get_setting("camera_ip", config.get("camera", {}).get("ip", "10.23.203.117"))
    cam_online = False
    try:
        with urllib.request.urlopen(f"http://{cam_ip}/status", timeout=0.8) as r:
            cam_online = (r.status == 200)
    except Exception:
        pass

    latest_event = db.get_latest_camera_event()
    detections = []
    if latest_event:
        detections.append({
            "prediction": latest_event.get("disease_label") or latest_event.get("pest_label") or "Plant Check",
            "confidence": latest_event.get("confidence", 0),
            "time_label": latest_event.get("timestamp", "")
        })

    cur_pct = float(latest_soil.get("moisture_pct", 0.0)) if latest_soil else 0.0
    crop_watering = _build_crop_watering_advice(cur_pct)
    recent_history = db.get_user_chat_history(uid, limit=6) if uid else []

    live_ctx = {
        "soil": latest_soil,
        "soil_online": soil_online,
        "threshold": float(db.get_setting("moisture_threshold", 30)),
        "camera": {"ip": cam_ip, "online": cam_online},
        "notifications": db.get_all_notifications(limit=3),
        "detections": detections,
        "crop_watering": crop_watering,
        "crop_profiles": CROP_MOISTURE_PROFILES,
        "profile": current_user.get("profile") if current_user else {},
        "recent_history": recent_history
    }

    result = generate_chat_reply(query, live_context=live_ctx, lang=lang)
    if uid:
        db.insert_user_chat_message(uid, "user", html_mod.escape(query), result.get("category", "general"))
        db.insert_user_chat_message(uid, "bot", result["reply"], result.get("category", "general"))
    return jsonify({
        "status": "success",
        "reply": result["reply"],
        "category": result.get("category", "general"),
        "followups": result.get("followups", [])
    })

# ========================================================
# CATCH-ALL STATIC ASSET ROUTE (Must be defined last)
# ========================================================
@app.route("/uploads/diseased_crops/<path:filename>")
def serve_saved_crop_image(filename):
    """Serves saved defective plant images from configured UPLOADS_DIR (local or persistent cloud volume)."""
    if os.path.exists(os.path.join(UPLOADS_DIR, filename)):
        return send_from_directory(UPLOADS_DIR, filename)
    fallback_dir = os.path.join(BASE_DIR, "uploads", "diseased_crops")
    if os.path.exists(os.path.join(fallback_dir, filename)):
        return send_from_directory(fallback_dir, filename)
    return jsonify({"status": "error", "message": "Image not found"}), 404

@app.route("/<path:path>")
def serve_frontend_assets(path):
    """Serves CSS, JS, and asset files."""
    if os.path.exists(os.path.join(FRONTEND_DIR, path)):
        return send_from_directory(FRONTEND_DIR, path)
    elif path.startswith("uploads/") and os.path.exists(os.path.join(BASE_DIR, path)):
        return send_from_directory(BASE_DIR, path)
    return send_from_directory(FRONTEND_DIR, "index.html")

# ========================================================
# ENTRY POINT
# ========================================================
if __name__ == "__main__":
    import socket
    host = config.get("server", {}).get("host", "0.0.0.0")
    port = config.get("server", {}).get("port", 5000)
    try:
        local_ip = socket.gethostbyname(socket.gethostname())
    except Exception:
        local_ip = "10.23.203.169"
    print("\n" + "="*50)
    print(f"       AgriNova Backend Server Running       ")
    print(f"  Local Dashboard: http://localhost:{port}   ")
    print(f"  Network Access:  http://{local_ip}:{port} ")
    print("="*50 + "\n")
    app.run(host=host, port=port, debug=False, threaded=True)
