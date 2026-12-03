"""
AgriNova Cloud Hardware Relay
Bridges local ESP32-CAM (Wi-Fi) and ESP32 Soil Moisture Node (USB COM4 / Wi-Fi)
to both the local AgriNova server and the live Railway cloud deployment.
"""

import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

CLOUD_URL = os.environ.get("AGRINOVA_CLOUD_URL", "https://agrinova-web-production.up.railway.app").rstrip("/")
LOCAL_URL = os.environ.get("AGRINOVA_LOCAL_URL", "http://127.0.0.1:5000").rstrip("/")
DEFAULT_CAM_IP = os.environ.get("AGRINOVA_CAM_IP", "10.224.157.117")

_cam_ip_lock = threading.Lock()
_active_cam_ip = DEFAULT_CAM_IP
_active_clients = 0


def _http_json(method, url, payload=None, timeout=5.0):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"User-Agent": "AgriNova-Hardware-Relay/1.0"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _probe_cam(ip):
    try:
        with urllib.request.urlopen(f"http://{ip}/status", timeout=0.6) as resp:
            if resp.status == 200 and b"ESP32-CAM" in resp.read():
                return ip
    except Exception:
        pass
    return None


def discover_camera_ip():
    global _active_cam_ip
    candidates = []
    try:
        hw = _http_json("GET", f"{LOCAL_URL}/api/hardware/connections", timeout=2.5)
        cfg_ip = (hw.get("esp32_cam") or {}).get("ip")
        if cfg_ip:
            candidates.append(cfg_ip)
    except Exception:
        pass

    with _cam_ip_lock:
        if _active_cam_ip not in candidates:
            candidates.append(_active_cam_ip)
    if DEFAULT_CAM_IP not in candidates:
        candidates.append(DEFAULT_CAM_IP)

    for ip in candidates:
        if _probe_cam(ip):
            with _cam_ip_lock:
                _active_cam_ip = ip
            return ip

    # Subnet scan on current local IPv4 if needed
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        prefix = ".".join(local_ip.split(".")[:3])
        scan_ips = [f"{prefix}.{i}" for i in range(1, 255) if f"{prefix}.{i}" != local_ip]
        with ThreadPoolExecutor(max_workers=48) as ex:
            for hit in ex.map(_probe_cam, scan_ips):
                if hit:
                    with _cam_ip_lock:
                        _active_cam_ip = hit
                    try:
                        _http_json("POST", f"{LOCAL_URL}/api/settings", {"camera_ip": hit}, timeout=2.5)
                    except Exception:
                        pass
                    return hit
    except Exception:
        pass
    return None


def soil_relay_loop():
    last_push_ts = 0.0
    last_adc = None
    while True:
        try:
            hw = _http_json("GET", f"{LOCAL_URL}/api/hardware/connections", timeout=3.0)
            soil = hw.get("soil_board") or {}
            raw_adc = soil.get("raw_adc")
            voltage_mv = soil.get("voltage_mv") or 0
            online = soil.get("status") == "online"
            pin_match = re.search(r"(\d+)", str(soil.get("adc_pin") or "34"))
            pin = int(pin_match.group(1)) if pin_match else 34

            now = time.time()
            if online and raw_adc is not None:
                if raw_adc != last_adc or (now - last_push_ts) >= 20.0:
                    _http_json(
                        "POST",
                        f"{CLOUD_URL}/api/soil/reading",
                        {"raw_adc": int(raw_adc), "voltage_mv": int(voltage_mv), "adc_pin": pin},
                        timeout=6.0,
                    )
                    last_adc = raw_adc
                    last_push_ts = now
                    print(f"[SOIL-RELAY] Pushed raw_adc={raw_adc} voltage_mv={voltage_mv} pin={pin} -> cloud")
        except Exception as e:
            print(f"[SOIL-RELAY WARN] {e}")
        time.sleep(5.0)


def camera_relay_loop():
    global _active_clients
    last_discovery = 0.0
    cam_ip = None

    while True:
        now = time.time()
        if not cam_ip or (now - last_discovery) > 20.0:
            found = discover_camera_ip()
            if found:
                cam_ip = found
            last_discovery = now

        if not cam_ip:
            time.sleep(3.0)
            continue

        try:
            t0 = time.time()
            raw_st = _http_json("GET", f"http://{cam_ip}/status", timeout=2.0)
            latency_ms = round((time.time() - t0) * 1000, 1)
            status_payload = {
                "ip": cam_ip,
                "uptime_sec": raw_st.get("uptime_sec", 0),
                "rssi_dbm": raw_st.get("rssi"),
                "ssid": raw_st.get("ssid", ""),
                "sensor_pid": raw_st.get("sensor_pid", "0x2145"),
                "latency_ms": latency_ms,
            }
            req_cap = urllib.request.Request(f"http://{cam_ip}/capture?t={int(time.time() * 1000)}")
            with urllib.request.urlopen(req_cap, timeout=3.0) as r:
                jpg = r.read()

            push_req = urllib.request.Request(
                f"{CLOUD_URL}/api/camera/bridge/push",
                data=jpg,
                method="POST",
                headers={
                    "Content-Type": "image/jpeg",
                    "X-Cam-Status": json.dumps(status_payload),
                    "User-Agent": "AgriNova-Hardware-Relay/1.0",
                },
            )
            with urllib.request.urlopen(push_req, timeout=6.0) as pr:
                res = json.loads(pr.read().decode("utf-8"))
                _active_clients = int(res.get("active_clients") or 0)
                flash_cmd = res.get("flash_cmd")
                if flash_cmd is not None:
                    try:
                        urllib.request.urlopen(f"http://{cam_ip}/flash?state={flash_cmd}", timeout=2.0).read()
                    except Exception:
                        pass
        except Exception as e:
            print(f"[CAM-RELAY WARN] ({cam_ip}) {e}")
            cam_ip = None
            time.sleep(2.0)
            continue

        time.sleep(0.25 if _active_clients > 0 else 2.5)


if __name__ == "__main__":
    print(f"[AgriNova Relay] Bridging local hardware -> {CLOUD_URL}")
    threading.Thread(target=soil_relay_loop, daemon=True).start()
    camera_relay_loop()
