"""
AgriNova Mobile Alert Dispatcher
Sends mobile alerts on verified crop disease or pest detections via:
  1. Mobile Push Notification (ntfy topic - zero API key needed, Android/iOS/Browser)
  2. Twilio SMS / WhatsApp (when TWILIO_* env vars and user phone number exist)
  3. Custom SMS / WhatsApp Gateway Webhook URL (optional URL or template in settings)
"""

import base64
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import db


def _build_ntfy_url(topic_or_url):
    raw = (topic_or_url or "").strip()
    if not raw:
        return ""
    if raw.startswith("http://") or raw.startswith("https://"):
        return raw
    safe_topic = urllib.parse.quote(raw.strip("/"), safe="-_.")
    return f"https://ntfy.sh/{safe_topic}"


def _send_ntfy_push(topic_or_url, ascii_title, body_text, category):
    url = _build_ntfy_url(topic_or_url)
    if not url:
        return None
    tags = "bug,warning" if category == "pest" else ("bell,seedling" if category == "test" else "rotating_light,leaves")
    req = urllib.request.Request(
        url,
        data=body_text.encode("utf-8"),
        method="POST",
        headers={
            "Title": ascii_title,
            "Priority": "high",
            "Tags": tags,
            "Content-Type": "text/plain; charset=utf-8",
            "User-Agent": "AgriNova-Alert/1.0"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            code = getattr(resp, "status", 200)
            res = {"channel": "mobile_push", "target": url, "status": "sent", "details": f"HTTP {code}"}
    except Exception as e:
        res = {"channel": "mobile_push", "target": url, "status": "error", "details": str(e)}
    db.insert_mobile_alert_log(res["channel"], res["target"], ascii_title, body_text, res["status"], res["details"])
    return res


def _send_twilio_sms(phone, ascii_title, body_text):
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    from_num = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    if not (sid and token and from_num and phone):
        return None

    api_url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    form = urllib.parse.urlencode({
        "From": from_num,
        "To": phone,
        "Body": f"{ascii_title}\n{body_text}"
    }).encode("utf-8")
    auth_b64 = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        api_url,
        data=form,
        method="POST",
        headers={
            "Authorization": f"Basic {auth_b64}",
            "Content-Type": "application/x-www-form-urlencoded"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            res = {"channel": "sms", "target": phone, "status": "sent", "details": f"HTTP {getattr(resp, 'status', 201)}"}
    except Exception as e:
        res = {"channel": "sms", "target": phone, "status": "error", "details": str(e)}
    db.insert_mobile_alert_log(res["channel"], res["target"], ascii_title, body_text, res["status"], res["details"])
    return res


def _send_custom_webhook(webhook_url, phones, ascii_title, body_text, payload_extra):
    raw_url = (webhook_url or "").strip()
    if not raw_url or not (raw_url.startswith("http://") or raw_url.startswith("https://")):
        return None

    phone_str = phones[0] if phones else ""
    try:
        if "{message}" in raw_url or "{text}" in raw_url or "{phone}" in raw_url:
            formatted = (
                raw_url
                .replace("{phone}", urllib.parse.quote(phone_str))
                .replace("{message}", urllib.parse.quote(body_text))
                .replace("{text}", urllib.parse.quote(body_text))
                .replace("{title}", urllib.parse.quote(ascii_title))
            )
            req = urllib.request.Request(formatted, method="GET", headers={"User-Agent": "AgriNova-Alert/1.0"})
        else:
            payload = {
                "title": ascii_title,
                "message": body_text,
                "phone": phone_str,
                "phones": phones,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                **payload_extra
            }
            req = urllib.request.Request(
                raw_url,
                data=json.dumps(payload).encode("utf-8"),
                method="POST",
                headers={"Content-Type": "application/json", "User-Agent": "AgriNova-Alert/1.0"}
            )
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            res = {"channel": "sms_webhook", "target": phone_str or raw_url[:60], "status": "sent", "details": f"HTTP {getattr(resp, 'status', 200)}"}
    except Exception as e:
        res = {"channel": "sms_webhook", "target": phone_str or raw_url[:60], "status": "error", "details": str(e)}
    db.insert_mobile_alert_log(res["channel"], res["target"], ascii_title, body_text, res["status"], res["details"])
    return res


def _dispatch_sync(category, issue_label, crop_name, confidence, recommendation, phone, source):
    enabled = (db.get_setting("mobile_alerts_enabled", "true") or "true").strip().lower()
    if enabled not in ("1", "true", "yes", "on"):
        return []

    topic = db.get_setting("mobile_push_topic", "") or ""
    webhook_url = db.get_setting("mobile_webhook_url", "") or ""
    phones = db.get_notification_phones(preferred_phone=phone)

    if category == "pest":
        ascii_title = f"AgriNova Pest Alert: {issue_label}"
        emoji_head = "🐛 Pest Detected"
    elif category == "test":
        ascii_title = "AgriNova Mobile Alert Test"
        emoji_head = "🔔 Test Alert"
    else:
        ascii_title = f"AgriNova Disease Alert: {issue_label}"
        emoji_head = "🚨 Disease Detected"

    # Keep title strictly ASCII for HTTP headers
    ascii_title = ascii_title.encode("ascii", "ignore").decode("ascii").strip() or "AgriNova Crop Alert"

    clean_tip = " ".join(str(recommendation or "").split())[:160]
    lines = [f"{emoji_head}: {issue_label}"]
    if crop_name and crop_name not in ("Unknown", "Crop Foliage"):
        lines.append(f"Crop: {crop_name}")
    if confidence is not None:
        lines.append(f"Confidence: {float(confidence):.1f}%")
    if phones:
        lines.append(f"Registered Mobile: {phones[0]}")
    if clean_tip:
        lines.append(f"Action: {clean_tip}")
    body_text = "\n".join(lines)

    results = []
    if topic:
        r = _send_ntfy_push(topic, ascii_title, body_text, category)
        if r:
            results.append(r)

    for p in phones[:2]:
        r = _send_twilio_sms(p, ascii_title, body_text)
        if r:
            results.append(r)

    if webhook_url:
        r = _send_custom_webhook(
            webhook_url, phones, ascii_title, body_text,
            {"category": category, "issue": issue_label, "crop": crop_name, "confidence": confidence, "source": source}
        )
        if r:
            results.append(r)

    return results


def send_mobile_detection_alert(category, issue_label, crop_name="", confidence=None, recommendation="", phone="", source="scan", sync=False):
    """
    Sends mobile alerts when disease or pest is detected.
    Runs asynchronously by default so scan endpoints remain instant.
    """
    if sync:
        return _dispatch_sync(category, issue_label, crop_name, confidence, recommendation, phone, source)
    t = threading.Thread(
        target=_dispatch_sync,
        args=(category, issue_label, crop_name, confidence, recommendation, phone, source),
        daemon=True
    )
    t.start()
    return None


def send_custom_mobile_alert(title, message, phone="", push_topic="", webhook_url=""):
    """Dispatches a user-initiated alert from the website directly to configured phone channels."""
    topic = (push_topic or db.get_setting("mobile_push_topic", "") or "").strip()
    hook = (webhook_url or db.get_setting("mobile_webhook_url", "") or "").strip()
    phones = db.get_notification_phones(preferred_phone=phone)

    ascii_title = (title or "AgriNova Farm Alert").encode("ascii", "ignore").decode("ascii").strip() or "AgriNova Farm Alert"
    body_text = " ".join(str(message or "").split())[:500]
    if phones:
        body_text = f"{body_text}\nRegistered Mobile: {phones[0]}"

    results = []
    if topic:
        r = _send_ntfy_push(topic, ascii_title, body_text, "test")
        if r:
            results.append(r)

    for p in phones[:2]:
        r = _send_twilio_sms(p, ascii_title, body_text)
        if r:
            results.append(r)

    if hook:
        r = _send_custom_webhook(
            hook, phones, ascii_title, body_text,
            {"category": "manual_phone_alert", "title": ascii_title, "source": "website"}
        )
        if r:
            results.append(r)

    return results
