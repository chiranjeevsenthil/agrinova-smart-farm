"""
AgriNova Database Connector (SQLite)
Manages local SQLite database (agrinova.db)
"""

import sqlite3
import os
import secrets
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "agrinova.db")
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")

def get_connection():
    """Returns a connection to the SQLite database with row dictionary access."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def _ensure_column(cur, table, column, col_def):
    cur.execute(f"PRAGMA table_info({table})")
    cols = {r["name"] for r in cur.fetchall()}
    if column not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")

def init_db():
    """Initializes tables from schema.sql, migrates user columns, and seeds defaults."""
    conn = get_connection()
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema_sql = f.read()
    conn.executescript(schema_sql)

    cur = conn.cursor()
    _ensure_column(cur, "soil_readings", "voltage_mv", "INTEGER DEFAULT 0")
    _ensure_column(cur, "soil_readings", "adc_pin", "INTEGER DEFAULT 34")
    _ensure_column(cur, "camera_events", "user_id", "INTEGER DEFAULT NULL")
    _ensure_column(cur, "ai_scan_feedback", "user_id", "INTEGER DEFAULT NULL")
    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('soil_adc_pin', '34')")
    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('mobile_alerts_enabled', 'true')")
    default_topic = f"agrinova-{secrets.token_hex(4)}"
    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('mobile_push_topic', ?)", (default_topic,))
    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('mobile_webhook_url', '')")
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS mobile_alert_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel TEXT NOT NULL,
            target TEXT DEFAULT '',
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL,
            details TEXT DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_training_samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER DEFAULT NULL,
            sample_type TEXT NOT NULL,
            label_key TEXT DEFAULT NULL,
            display_label TEXT NOT NULL,
            feature_json TEXT NOT NULL,
            weight REAL DEFAULT 1.0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    # Backfill profile rows for any existing users in the database
    cur.execute("SELECT id, username FROM users")
    for row in cur.fetchall():
        email_guess = row["username"] if "@" in (row["username"] or "") else ""
        cur.execute(
            """
            INSERT OR IGNORE INTO user_profiles (user_id, email, preferred_theme, preferred_lang)
            VALUES (?, ?, 'emerald', 'en')
            """,
            (row["id"], email_guess)
        )

    conn.commit()
    conn.close()
    seed_ai_catalog()
    print(f"[OK] Database initialized at: {DB_PATH}")

# Soil Readings
def insert_soil_reading(raw_adc, moisture_pct, is_low=0, voltage_mv=0, adc_pin=34):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO soil_readings (raw_adc, moisture_pct, is_low, voltage_mv, adc_pin) VALUES (?, ?, ?, ?, ?)",
        (raw_adc, moisture_pct, is_low, voltage_mv or 0, adc_pin or 34)
    )
    reading_id = cur.lastrowid
    conn.commit()
    conn.close()
    return reading_id

def get_recent_soil_readings(limit=24):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, strftime('%H:%M:%S', timestamp, 'localtime') as time_label, timestamp, raw_adc, moisture_pct, is_low, COALESCE(voltage_mv, 0) as voltage_mv, COALESCE(adc_pin, 34) as adc_pin FROM soil_readings ORDER BY id DESC LIMIT ?",
        (limit,)
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return list(reversed(rows))

# Camera & AI Events
def insert_camera_event(capture_type, crop_detected, disease_label, confidence, is_diseased, is_pest, pest_label, image_path, user_id=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO camera_events 
        (capture_type, crop_detected, disease_label, confidence, is_diseased, is_pest, pest_label, image_path, user_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (capture_type, crop_detected, disease_label, confidence, is_diseased, is_pest, pest_label, image_path, user_id)
    )
    event_id = cur.lastrowid
    conn.commit()
    conn.close()
    return event_id

def get_latest_camera_event():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM camera_events ORDER BY id DESC LIMIT 1")
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None

def get_recent_camera_events(limit=20, user_id=None, include_all=True):
    conn = get_connection()
    cur = conn.cursor()
    if include_all:
        cur.execute(
            """
            SELECT id, strftime('%H:%M:%S', timestamp, 'localtime') as time_label,
                   timestamp, capture_type, crop_detected, disease_label,
                   confidence, is_diseased, is_pest, pest_label, image_path, user_id
            FROM camera_events
            ORDER BY id DESC LIMIT ?
            """,
            (limit,)
        )
    elif user_id is not None:
        cur.execute(
            """
            SELECT id, strftime('%H:%M:%S', timestamp, 'localtime') as time_label,
                   timestamp, capture_type, crop_detected, disease_label,
                   confidence, is_diseased, is_pest, pest_label, image_path, user_id
            FROM camera_events
            WHERE user_id IS NULL OR user_id = ?
            ORDER BY id DESC LIMIT ?
            """,
            (user_id, limit)
        )
    else:
        cur.execute(
            """
            SELECT id, strftime('%H:%M:%S', timestamp, 'localtime') as time_label,
                   timestamp, capture_type, crop_detected, disease_label,
                   confidence, is_diseased, is_pest, pest_label, image_path, user_id
            FROM camera_events
            WHERE user_id IS NULL
            ORDER BY id DESC LIMIT ?
            """,
            (limit,)
        )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def get_camera_event(event_id):
    """Fetches a single camera_events row by id."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, timestamp, capture_type, crop_detected, disease_label,
               confidence, is_diseased, is_pest, pest_label, image_path, user_id
        FROM camera_events
        WHERE id = ?
        """,
        (event_id,)
    )
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None

def delete_camera_event(event_id):
    """Deletes a saved detection record and returns (deleted, image_path)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT image_path FROM camera_events WHERE id = ?", (event_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return False, None
    img_path = row["image_path"]
    cur.execute("DELETE FROM ai_scan_feedback WHERE event_id = ?", (event_id,))
    cur.execute("DELETE FROM ai_training_samples WHERE event_id = ?", (event_id,))
    cur.execute("DELETE FROM camera_events WHERE id = ?", (event_id,))
    conn.commit()
    conn.close()
    return True, img_path

def clear_saved_camera_images(user_id=None, include_all=False):
    """Deletes saved image detection rows that this user is authorized to manage."""
    if not include_all and user_id is None:
        return []
    conn = get_connection()
    cur = conn.cursor()
    if include_all:
        cur.execute("SELECT id, image_path FROM camera_events WHERE image_path IS NOT NULL AND image_path != ''")
    else:
        cur.execute(
            "SELECT id, image_path FROM camera_events WHERE image_path IS NOT NULL AND image_path != '' AND (user_id IS NULL OR user_id = ?)",
            (user_id,)
        )
    rows = cur.fetchall()
    event_ids = [r["id"] for r in rows]
    paths = [r["image_path"] for r in rows]
    if event_ids:
        placeholders = ",".join("?" for _ in event_ids)
        cur.execute(f"DELETE FROM ai_scan_feedback WHERE event_id IN ({placeholders})", event_ids)
        cur.execute(f"DELETE FROM ai_training_samples WHERE event_id IN ({placeholders})", event_ids)
        cur.execute(f"DELETE FROM camera_events WHERE id IN ({placeholders})", event_ids)
        conn.commit()
    conn.close()
    return paths

def upsert_ai_training_sample(event_id, sample_type, label_key, display_label, feature_json, weight=1.0):
    """Stores or updates a visual training sample extracted from a saved diseased/pest plant photo."""
    conn = get_connection()
    cur = conn.cursor()
    if event_id is not None:
        cur.execute("SELECT id FROM ai_training_samples WHERE event_id = ? AND sample_type = ?", (event_id, sample_type))
        existing = cur.fetchone()
        if existing:
            cur.execute(
                """
                UPDATE ai_training_samples
                SET label_key = ?, display_label = ?, feature_json = ?, weight = ?
                WHERE id = ?
                """,
                (label_key, display_label, feature_json, float(weight), existing["id"])
            )
            sid = existing["id"]
            conn.commit()
            conn.close()
            return sid
    cur.execute(
        """
        INSERT INTO ai_training_samples (event_id, sample_type, label_key, display_label, feature_json, weight)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (event_id, sample_type, label_key, display_label, feature_json, float(weight))
    )
    sid = cur.lastrowid
    conn.commit()
    conn.close()
    return sid

def get_ai_training_samples(sample_type=None, limit=120):
    """Returns recent saved-image visual training samples for online AI adaptation."""
    conn = get_connection()
    cur = conn.cursor()
    if sample_type:
        cur.execute(
            "SELECT * FROM ai_training_samples WHERE sample_type = ? ORDER BY weight DESC, id DESC LIMIT ?",
            (sample_type, limit)
        )
    else:
        cur.execute("SELECT * FROM ai_training_samples ORDER BY weight DESC, id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

# AI Agronomy Knowledge Catalog & Feedback
def seed_ai_catalog():
    """Seeds expanded crop disease entries, pest entomology entries & visual signatures idempotently."""
    from ai_catalog_seed import DISEASE_CATALOG_SEED, PEST_CATALOG_SEED, VISUAL_SIGNATURES_SEED
    conn = get_connection()
    cur = conn.cursor()
    cur.executemany(
        """
        INSERT INTO ai_disease_catalog
        (label_key, display_name, crop, pathogen, severity, is_diseased,
         symptoms, treatment, organic_treatment, prevention, favorable_conditions)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(label_key) DO UPDATE SET
            display_name=excluded.display_name,
            crop=excluded.crop,
            pathogen=excluded.pathogen,
            severity=excluded.severity,
            is_diseased=excluded.is_diseased,
            symptoms=excluded.symptoms,
            treatment=excluded.treatment,
            organic_treatment=excluded.organic_treatment,
            prevention=excluded.prevention,
            favorable_conditions=excluded.favorable_conditions
        """,
        DISEASE_CATALOG_SEED
    )
    cur.executemany(
        """
        INSERT INTO ai_pest_catalog
        (pest_key, pest_name, scientific_name, risk_level, target_crops,
         damage, treatment, organic_control, prevention, traps_and_lures)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(pest_key) DO UPDATE SET
            pest_name=excluded.pest_name,
            scientific_name=excluded.scientific_name,
            risk_level=excluded.risk_level,
            target_crops=excluded.target_crops,
            damage=excluded.damage,
            treatment=excluded.treatment,
            organic_control=excluded.organic_control,
            prevention=excluded.prevention,
            traps_and_lures=excluded.traps_and_lures
        """,
        PEST_CATALOG_SEED
    )
    cur.executemany(
        """
        INSERT INTO ai_visual_signatures
        (label_key, signature_type, dominant_cue, secondary_cue, target_crop, notes)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(label_key) DO UPDATE SET
            signature_type=excluded.signature_type,
            dominant_cue=excluded.dominant_cue,
            secondary_cue=excluded.secondary_cue,
            target_crop=excluded.target_crop,
            notes=excluded.notes
        """,
        VISUAL_SIGNATURES_SEED
    )
    conn.commit()
    conn.close()

def match_visual_signatures(dominant_cue, secondary_cue="", crop_hint=None, limit=6):
    """Queries SQLite visual signature atlas + disease catalog for image-matched differential diagnoses."""
    conn = get_connection()
    cur = conn.cursor()
    crop_str = (crop_hint or "").strip()
    if crop_str and crop_str.lower() != "auto":
        crop_q = f"%{crop_str}%"
        healthy_first = 0 if dominant_cue == "healthy_green" else 1
        cur.execute(
            """
            SELECT d.label_key, d.display_name, d.crop, d.pathogen, d.severity, d.is_diseased,
                   d.symptoms, d.treatment, d.organic_treatment, d.prevention, d.favorable_conditions,
                   COALESCE(s.dominant_cue, '') as dominant_cue, COALESCE(s.notes, '') as visual_notes
            FROM ai_disease_catalog d
            LEFT JOIN ai_visual_signatures s ON s.label_key = d.label_key
            WHERE (d.crop LIKE ? OR d.display_name LIKE ? OR d.label_key LIKE ?)
            ORDER BY
                CASE WHEN d.is_diseased = ? THEN 0 ELSE 1 END,
                CASE WHEN s.dominant_cue = ? THEN 0
                     WHEN s.secondary_cue = ? THEN 1
                     WHEN s.dominant_cue = ? THEN 2
                     ELSE 3 END,
                d.display_name ASC
            LIMIT ?
            """,
            (crop_q, crop_q, crop_q, healthy_first, dominant_cue, dominant_cue, secondary_cue, limit)
        )
    else:
        cur.execute(
            """
            SELECT d.label_key, d.display_name, d.crop, d.pathogen, d.severity, d.is_diseased,
                   d.symptoms, d.treatment, d.organic_treatment, d.prevention, d.favorable_conditions,
                   s.dominant_cue, s.notes as visual_notes
            FROM ai_visual_signatures s
            JOIN ai_disease_catalog d ON d.label_key = s.label_key
            WHERE s.signature_type = 'disease'
              AND (s.dominant_cue = ? OR s.secondary_cue = ? OR s.dominant_cue = ?)
            ORDER BY
                CASE WHEN s.dominant_cue = ? THEN 0
                     WHEN s.dominant_cue = ? THEN 1
                     ELSE 2 END,
                d.is_diseased DESC
            LIMIT ?
            """,
            (dominant_cue, dominant_cue, secondary_cue, dominant_cue, secondary_cue, limit)
        )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def get_disease_record(label_key):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM ai_disease_catalog WHERE label_key = ?", (label_key,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None

def get_all_diseases():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM ai_disease_catalog ORDER BY crop, display_name")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def get_pest_record(pest_key):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM ai_pest_catalog WHERE pest_key = ?", (pest_key,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None

def get_all_pests():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM ai_pest_catalog ORDER BY pest_name")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def search_ai_catalog(query=""):
    q = f"%{(query or '').strip()}%"
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT * FROM ai_disease_catalog
        WHERE display_name LIKE ? OR crop LIKE ? OR pathogen LIKE ? OR symptoms LIKE ?
        ORDER BY crop, display_name
        """,
        (q, q, q, q)
    )
    diseases = [dict(r) for r in cur.fetchall()]
    cur.execute(
        """
        SELECT * FROM ai_pest_catalog
        WHERE pest_name LIKE ? OR scientific_name LIKE ? OR target_crops LIKE ? OR damage LIKE ?
        ORDER BY pest_name
        """,
        (q, q, q, q)
    )
    pests = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"diseases": diseases, "pests": pests}

def insert_ai_feedback(event_id, predicted_label, is_accurate=1, corrected_label=None, notes=None, user_id=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO ai_scan_feedback (event_id, predicted_label, user_corrected_label, is_accurate, notes, user_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (event_id, predicted_label, corrected_label, 1 if is_accurate else 0, notes, user_id)
    )
    fid = cur.lastrowid
    conn.commit()
    conn.close()
    return fid

def get_ai_analytics():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) as total, SUM(is_diseased) as diseased, SUM(is_pest) as pests, AVG(confidence) as avg_conf FROM camera_events")
    ev = dict(cur.fetchone() or {})
    cur.execute("SELECT COUNT(*) as fb_total, SUM(is_accurate) as fb_ok FROM ai_scan_feedback")
    fb = dict(cur.fetchone() or {})
    cur.execute("SELECT COUNT(*) as d_count FROM ai_disease_catalog")
    dc = (cur.fetchone() or {})["d_count"]
    cur.execute("SELECT COUNT(*) as p_count FROM ai_pest_catalog")
    pc = (cur.fetchone() or {})["p_count"]
    cur.execute("SELECT COUNT(*) as v_count FROM ai_visual_signatures")
    vc = (cur.fetchone() or {})["v_count"]
    cur.execute("SELECT COUNT(*) as t_count FROM ai_training_samples")
    tc = (cur.fetchone() or {})["t_count"]
    conn.close()
    fb_total = fb.get("fb_total") or 0
    fb_ok = fb.get("fb_ok") or 0
    return {
        "total_scans": ev.get("total") or 0,
        "disease_hits": ev.get("diseased") or 0,
        "pest_hits": ev.get("pests") or 0,
        "avg_confidence": round(float(ev.get("avg_conf") or 0.0), 1),
        "feedback_count": fb_total,
        "user_accuracy_pct": round((fb_ok / fb_total) * 100.0, 1) if fb_total > 0 else 100.0,
        "catalog_diseases": dc,
        "catalog_pests": pc,
        "visual_signatures": vc,
        "trained_samples": tc
    }

# Notifications
def insert_notification(notif_type, title, message):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO notifications (type, title, message) VALUES (?, ?, ?)",
        (notif_type, title, message)
    )
    notif_id = cur.lastrowid
    conn.commit()
    conn.close()
    return notif_id

def get_all_notifications(limit=20):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, timestamp, type, title, message, is_read FROM notifications ORDER BY id DESC LIMIT ?",
        (limit,)
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def clear_all_notifications():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM notifications")
    conn.commit()
    conn.close()

# Settings
def get_setting(key, default=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row["value"] if row else default

def set_setting(key, value):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value))
    )
    conn.commit()
    conn.close()

def get_all_settings():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT key, value FROM settings")
    rows = {r["key"]: r["value"] for r in cur.fetchall()}
    conn.close()
    return rows

# Users, Profiles, Sessions, Preferences, Chat History & Activity Logs
def _format_user_row(row):
    if not row:
        return None
    d = dict(row)
    return {
        "id": d["id"],
        "username": d["username"],
        "full_name": d["full_name"],
        "role": d["role"],
        "created_at": d.get("created_at"),
        "profile": {
            "email": d.get("email") or "",
            "phone": d.get("phone") or "",
            "farm_name": d.get("farm_name") or "",
            "farm_location": d.get("farm_location") or "",
            "farm_size_acres": float(d.get("farm_size_acres") or 0),
            "primary_crops": d.get("primary_crops") or "",
            "soil_type": d.get("soil_type") or "",
            "preferred_theme": d.get("preferred_theme") or "emerald",
            "preferred_lang": d.get("preferred_lang") or "en",
            "last_login_at": d.get("last_login_at"),
            "updated_at": d.get("updated_at"),
        }
    }

def seed_default_user(password_hash):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE username = ?", ("farmer",))
    row = cur.fetchone()
    if not row:
        cur.execute(
            "INSERT INTO users (username, full_name, password_hash, role) VALUES (?, ?, ?, ?)",
            ("farmer", "AgriNova Farmer", password_hash, "farmer")
        )
        uid = cur.lastrowid
    else:
        uid = row["id"]
    cur.execute(
        """
        INSERT OR IGNORE INTO user_profiles
        (user_id, farm_name, primary_crops, preferred_theme, preferred_lang)
        VALUES (?, 'AgriNova Demo Farm', 'Tomato, Bell Pepper, Potato', 'emerald', 'en')
        """,
        (uid,)
    )
    conn.commit()
    conn.close()

def create_user(username, full_name, password_hash, role="farmer", email="", phone="", farm_name="", farm_location="", preferred_theme="emerald", preferred_lang="en"):
    uname = username.strip().lower()
    email_val = (email or "").strip() or (uname if "@" in uname else "")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (username, full_name, password_hash, role) VALUES (?, ?, ?, ?)",
        (uname, full_name.strip(), password_hash, role)
    )
    uid = cur.lastrowid
    cur.execute(
        """
        INSERT INTO user_profiles
        (user_id, email, phone, farm_name, farm_location, preferred_theme, preferred_lang, last_login_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """,
        (uid, email_val, (phone or "").strip(), (farm_name or "").strip(), (farm_location or "").strip(), preferred_theme or "emerald", preferred_lang or "en")
    )
    conn.commit()
    conn.close()
    return uid

def get_user_by_username(username):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = ?", (username.strip().lower(),))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None

def get_user_with_profile(user_id):
    if not user_id:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT u.id, u.username, u.full_name, u.role, u.created_at,
               p.email, p.phone, p.farm_name, p.farm_location, p.farm_size_acres,
               p.primary_crops, p.soil_type, p.preferred_theme, p.preferred_lang,
               p.last_login_at, p.updated_at
        FROM users u
        LEFT JOIN user_profiles p ON p.user_id = u.id
        WHERE u.id = ?
        """,
        (user_id,)
    )
    row = cur.fetchone()
    conn.close()
    return _format_user_row(row)

def update_user_profile(user_id, full_name=None, email=None, phone=None, farm_name=None,
                        farm_location=None, farm_size_acres=None, primary_crops=None,
                        soil_type=None, preferred_theme=None, preferred_lang=None):
    if not user_id:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO user_profiles (user_id) VALUES (?)", (user_id,))

    if full_name is not None and str(full_name).strip():
        cur.execute("UPDATE users SET full_name = ? WHERE id = ?", (str(full_name).strip(), user_id))

    updates = {}
    if email is not None:
        updates["email"] = str(email).strip()
    if phone is not None:
        updates["phone"] = str(phone).strip()
    if farm_name is not None:
        updates["farm_name"] = str(farm_name).strip()
    if farm_location is not None:
        updates["farm_location"] = str(farm_location).strip()
    if farm_size_acres is not None and str(farm_size_acres).strip() != "":
        try:
            updates["farm_size_acres"] = max(0.0, float(farm_size_acres))
        except (TypeError, ValueError):
            pass
    if primary_crops is not None:
        updates["primary_crops"] = str(primary_crops).strip()
    if soil_type is not None:
        updates["soil_type"] = str(soil_type).strip()
    if preferred_theme in ("emerald", "midnight", "harvest"):
        updates["preferred_theme"] = preferred_theme
    if preferred_lang in ("en", "ta", "hi", "te", "kn", "es"):
        updates["preferred_lang"] = preferred_lang

    if updates:
        set_clause = ", ".join(f"{col} = ?" for col in updates.keys()) + ", updated_at = CURRENT_TIMESTAMP"
        cur.execute(f"UPDATE user_profiles SET {set_clause} WHERE user_id = ?", (*updates.values(), user_id))

    conn.commit()
    conn.close()
    return get_user_with_profile(user_id)

def create_session(user_id):
    token = secrets.token_urlsafe(32)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO user_sessions (token, user_id) VALUES (?, ?)", (token, user_id))
    conn.commit()
    conn.close()
    return token

def get_user_by_token(token):
    if not token:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT u.id, u.username, u.full_name, u.role, u.created_at,
               p.email, p.phone, p.farm_name, p.farm_location, p.farm_size_acres,
               p.primary_crops, p.soil_type, p.preferred_theme, p.preferred_lang,
               p.last_login_at, p.updated_at
        FROM user_sessions s
        JOIN users u ON u.id = s.user_id
        LEFT JOIN user_profiles p ON p.user_id = u.id
        WHERE s.token = ?
        """,
        (token,)
    )
    row = cur.fetchone()
    conn.close()
    return _format_user_row(row)

def delete_session(token):
    if not token:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM user_sessions WHERE token = ?", (token,))
    conn.commit()
    conn.close()

def record_user_login(user_id, ip_address=""):
    if not user_id:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO user_profiles (user_id) VALUES (?)", (user_id,))
    cur.execute("UPDATE user_profiles SET last_login_at = CURRENT_TIMESTAMP WHERE user_id = ?", (user_id,))
    cur.execute(
        "INSERT INTO user_activity_logs (user_id, action, details, ip_address) VALUES (?, 'login', 'User signed in', ?)",
        (user_id, ip_address or "")
    )
    conn.commit()
    conn.close()

def insert_user_activity(user_id, action, details="", ip_address=""):
    if not user_id:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO user_activity_logs (user_id, action, details, ip_address) VALUES (?, ?, ?, ?)",
        (user_id, action, (details or "")[:300], ip_address or "")
    )
    aid = cur.lastrowid
    conn.commit()
    conn.close()
    return aid

def get_user_activity(user_id, limit=20):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, action, details, ip_address,
               strftime('%Y-%m-%d %H:%M:%S', created_at, 'localtime') as time_local,
               created_at
        FROM user_activity_logs
        WHERE user_id = ?
        ORDER BY id DESC LIMIT ?
        """,
        (user_id, limit)
    )
    logs = [dict(r) for r in cur.fetchall()]
    cur.execute("SELECT COUNT(*) as c FROM user_chat_history WHERE user_id = ?", (user_id,))
    chat_count = cur.fetchone()["c"]
    cur.execute("SELECT COUNT(*) as c FROM ai_scan_feedback WHERE user_id = ?", (user_id,))
    fb_count = cur.fetchone()["c"]
    cur.execute("SELECT COUNT(*) as c FROM camera_events WHERE user_id = ?", (user_id,))
    scan_count = cur.fetchone()["c"]
    cur.execute("SELECT COUNT(*) as c FROM users")
    total_users = cur.fetchone()["c"]
    conn.close()
    return {
        "logs": logs,
        "summary": {
            "chat_messages": chat_count,
            "feedback_submitted": fb_count,
            "user_scans": scan_count,
            "total_registered_users": total_users
        }
    }

def list_registered_users_summary():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT u.id, u.username, u.full_name, u.role,
               strftime('%Y-%m-%d %H:%M', u.created_at, 'localtime') as created_local,
               COALESCE(p.farm_name, '') as farm_name,
               COALESCE(p.farm_location, '') as farm_location,
               COALESCE(p.preferred_lang, 'en') as preferred_lang,
               COALESCE(p.preferred_theme, 'emerald') as preferred_theme,
               strftime('%Y-%m-%d %H:%M', p.last_login_at, 'localtime') as last_login_local
        FROM users u
        LEFT JOIN user_profiles p ON p.user_id = u.id
        ORDER BY u.id ASC
        """
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def insert_user_chat_message(user_id, sender, content, category="general"):
    if not user_id or not content:
        return None
    safe_content = content
    if "data:image/" in safe_content and len(safe_content) > 80000:
        safe_content = "<em>[Analyzed plant image saved to session]</em>"
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO user_chat_history (user_id, sender, content, category) VALUES (?, ?, ?, ?)",
        (user_id, sender, safe_content, category or "general")
    )
    cid = cur.lastrowid
    conn.commit()
    conn.close()
    return cid

def get_user_chat_history(user_id, limit=40):
    if not user_id:
        return []
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, sender, content, category,
               strftime('%H:%M', created_at, 'localtime') as time_label
        FROM user_chat_history
        WHERE user_id = ?
        ORDER BY id DESC LIMIT ?
        """,
        (user_id, limit)
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return list(reversed(rows))

def clear_user_chat_history(user_id):
    if not user_id:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM user_chat_history WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

def insert_mobile_alert_log(channel, target, title, message, status, details=""):
    """Records each mobile notification dispatch attempt and delivery status."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO mobile_alert_logs (channel, target, title, message, status, details)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (channel, target or "", title, message, status, (details or "")[:240])
    )
    lid = cur.lastrowid
    conn.commit()
    conn.close()
    return lid

def get_recent_mobile_alert_logs(limit=12):
    """Returns recent mobile notification delivery attempts with local timestamps."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, channel, target, title, message, status, details,
               strftime('%H:%M:%S', created_at, 'localtime') as time_label
        FROM mobile_alert_logs
        ORDER BY id DESC LIMIT ?
        """,
        (limit,)
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def get_notification_phones(preferred_phone=""):
    """Returns deduplicated user phone numbers for SMS/WhatsApp/webhook alerts."""
    phones = []
    pref = (preferred_phone or "").strip()
    if pref:
        phones.append(pref)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT TRIM(phone) AS phone FROM user_profiles WHERE phone IS NOT NULL AND TRIM(phone) != ''")
    for row in cur.fetchall():
        p = (row["phone"] or "").strip()
        if p and p not in phones:
            phones.append(p)
    conn.close()
    return phones

if __name__ == "__main__":
    init_db()
