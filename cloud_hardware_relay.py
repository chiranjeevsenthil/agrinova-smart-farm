"""
AgriNova Cloud Hardware Relay (Low-Latency MJPEG + Keep-Alive Pipeline)
Bridges local ESP32-CAM (:81/stream) and ESP32 Soil Moisture Node (USB COM4 / Wi-Fi)
to both the local AgriNova server and the live Railway cloud deployment.
"""

import http.client
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)

CLOUD_URL = os.environ.get("AGRINOVA_CLOUD_URL", "https://agrinova-web-production.up.railway.app").rstrip("/")
LOCAL_URL = os.environ.get("AGRINOVA_LOCAL_URL", "http://127.0.0.1:5000").rstrip("/")
DEFAULT_CAM_IP = os.environ.get("AGRINOVA_CAM_IP", "10.189.226.117")
UPLOAD_WORKERS = 6

_parsed_cloud = urllib.parse.urlparse(CLOUD_URL)
CLOUD_HOST = _parsed_cloud.netloc
CLOUD_HTTPS = _parsed_cloud.scheme == "https"

_state_lock = threading.Condition()
_active_cam_ip = DEFAULT_CAM_IP
_cam_status = None
_latest_jpg = None
_latest_seq = 0
_last_dispatched_seq = 0
_active_clients = 0
_last_active_client_ts = 0.0


def _http_json(method, url, payload=None, timeout=5.0):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"User-Agent": "AgriNova-Hardware-Relay/2.0"}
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
        hw = _http_json("GET", f"{LOCAL_URL}/api/hardware/connections", timeout=2.0)
        cfg_ip = (hw.get("esp32_cam") or {}).get("ip")
        if cfg_ip:
            candidates.append(cfg_ip)
    except Exception:
        pass

    with _state_lock:
        if _active_cam_ip and _active_cam_ip not in candidates:
            candidates.append(_active_cam_ip)
    if DEFAULT_CAM_IP not in candidates:
        candidates.append(DEFAULT_CAM_IP)

    for ip in candidates:
        if _probe_cam(ip):
            with _state_lock:
                _active_cam_ip = ip
            return ip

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
                    with _state_lock:
                        _active_cam_ip = hit
                    try:
                        _http_json("POST", f"{LOCAL_URL}/api/settings", {"camera_ip": hit}, timeout=2.0)
                    except Exception:
                        pass
                    return hit
    except Exception:
        pass
    return None


def _make_cloud_conn():
    if CLOUD_HTTPS:
        return http.client.HTTPSConnection(CLOUD_HOST, timeout=6.0)
    return http.client.HTTPConnection(CLOUD_HOST, timeout=6.0)


def soil_relay_loop():
    last_push_ts = 0.0
    last_adc = None
    last_dht_ts = 0.0
    last_dht_pair = None
    while True:
        try:
            hw = _http_json("GET", f"{LOCAL_URL}/api/hardware/connections", timeout=8.0)
            soil = hw.get("soil_board") or {}
            dht = hw.get("dht11") or {}
            raw_adc = soil.get("raw_adc")
            voltage_mv = soil.get("voltage_mv") or 0
            online = soil.get("status") in ("online", "invalid")
            soil_valid = bool(soil.get("valid", soil.get("status") == "online"))
            pin_match = re.search(r"(\d+)", str(soil.get("adc_pin") or "34"))
            pin = int(pin_match.group(1)) if pin_match else 34

            now = time.time()
            if online and raw_adc is not None:
                if raw_adc != last_adc or (now - last_push_ts) >= 20.0:
                    payload = {
                        "board_id": soil.get("board_id", "soil-node-01"),
                        "raw_adc": int(raw_adc),
                        "voltage_mv": int(voltage_mv),
                        "adc_pin": pin,
                        "soil_valid": soil_valid,
                    }
                    if dht.get("valid") and dht.get("temperature_c") is not None:
                        payload["dht11"] = {
                            "temperature_c": dht["temperature_c"],
                            "humidity_pct": dht["humidity_pct"],
                            "valid": True,
                            "pin": 27,
                        }
                    _http_json("POST", f"{CLOUD_URL}/api/soil/reading", payload, timeout=6.0)
                    last_adc = raw_adc
                    last_push_ts = now
                    print(f"[SOIL-RELAY] Pushed raw_adc={raw_adc} valid={soil_valid} -> cloud")

            # Also forward standalone DHT11 updates when valid
            dht_pair = (dht.get("temperature_c"), dht.get("humidity_pct")) if dht.get("valid") else None
            if dht_pair is not None and (dht_pair != last_dht_pair or (now - last_dht_ts) >= 20.0):
                _http_json(
                    "POST",
                    f"{CLOUD_URL}/api/sensors/dht11",
                    {
                        "board_id": dht.get("board_id", "soil-node-01"),
                        "temperature_c": dht_pair[0],
                        "humidity_pct": dht_pair[1],
                        "valid": True,
                        "pin": 27,
                    },
                    timeout=6.0,
                )
                last_dht_pair = dht_pair
                last_dht_ts = now
                print(f"[DHT-RELAY] Pushed temp={dht_pair[0]}C hum={dht_pair[1]}% -> cloud")
        except Exception as e:
            print(f"[SOIL-RELAY WARN] {e}")
        time.sleep(5.0)


def camera_status_loop():
    global _active_cam_ip, _cam_status
    last_discovery = 0.0
    while True:
        with _state_lock:
            cam_ip = _active_cam_ip
        now = time.time()
        if not cam_ip or (now - last_discovery) > 25.0:
            found = discover_camera_ip()
            if found:
                cam_ip = found
            last_discovery = now

        if cam_ip:
            try:
                t0 = time.time()
                raw_st = _http_json("GET", f"http://{cam_ip}/status", timeout=2.0)
                latency_ms = round((time.time() - t0) * 1000, 1)
                with _state_lock:
                    _cam_status = {
                        "ip": cam_ip,
                        "uptime_sec": raw_st.get("uptime_sec", 0),
                        "rssi_dbm": raw_st.get("rssi"),
                        "ssid": raw_st.get("ssid", ""),
                        "sensor_pid": raw_st.get("sensor_pid", "0x2145"),
                        "latency_ms": latency_ms,
                    }
            except Exception:
                pass
        time.sleep(4.0)


def _publish_local_frame(jpg_bytes):
    global _latest_jpg, _latest_seq
    if not jpg_bytes or len(jpg_bytes) < 200:
        return
    with _state_lock:
        _latest_jpg = jpg_bytes
        _latest_seq = int(time.time() * 1000000)
        _state_lock.notify_all()


def _is_streaming_active():
    return _active_clients > 0 or (time.time() - _last_active_client_ts) <= 6.0


def _read_mjpeg_stream(url):
    with urllib.request.urlopen(url, timeout=5.0) as resp:
        buf = bytearray()
        read_fn = resp.read1 if hasattr(resp, "read1") else resp.read
        while True:
            with _state_lock:
                still_streaming = _is_streaming_active()
            if not still_streaming:
                return
            chunk = read_fn(4096)
            if not chunk:
                return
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
                _publish_local_frame(latest_jpg)


def camera_grabber_loop():
    """Grabs live frames via local fan-out hub (or ESP32-CAM :81/stream) when viewers are active."""
    while True:
        with _state_lock:
            cam_ip = _active_cam_ip
            streaming = _is_streaming_active()

        if not streaming:
            # Lightweight idle snapshot so Railway has a fresh thumbnail while ESP32 :81 stays free
            if cam_ip:
                try:
                    with urllib.request.urlopen(f"http://{cam_ip}/capture?t={int(time.time() * 1000)}", timeout=2.5) as r:
                        _publish_local_frame(r.read())
                except Exception:
                    pass
            with _state_lock:
                if not _is_streaming_active():
                    _state_lock.wait(timeout=1.5)
            continue

        # Active cloud viewer: read local Waitress fan-out stream (zero port-81 conflict), else ESP32 :81
        for stream_url in (f"{LOCAL_URL}/api/camera/stream", f"http://{cam_ip}:81/stream" if cam_ip else None):
            if not stream_url:
                continue
            try:
                print(f"[CAM-GRAB] Streaming from {stream_url}")
                _read_mjpeg_stream(stream_url)
                break
            except Exception as e:
                print(f"[CAM-GRAB WARN] ({stream_url}) {e}")
        time.sleep(0.15)


def cloud_upload_worker(worker_id):
    """Persistent TLS Keep-Alive worker uploading newest camera frame whenever needed."""
    global _last_dispatched_seq, _active_clients, _last_active_client_ts
    conn = None
    last_heartbeat_push = 0.0

    while True:
        with _state_lock:
            while True:
                streaming = _is_streaming_active()
                has_new = _latest_jpg is not None and _latest_seq > _last_dispatched_seq
                heartbeat_due = (worker_id == 0) and (_latest_jpg is not None) and ((time.time() - last_heartbeat_push) >= 0.6)

                if (streaming and has_new) or heartbeat_due:
                    jpg = _latest_jpg
                    seq = _latest_seq
                    _last_dispatched_seq = seq
                    cam_ip = _active_cam_ip
                    st = dict(_cam_status) if _cam_status else None
                    break
                _state_lock.wait(timeout=0.5 if worker_id == 0 else 2.0)

        try:
            if conn is None:
                conn = _make_cloud_conn()
            headers = {
                "Content-Type": "image/jpeg",
                "X-Frame-Seq": str(seq),
                "Connection": "keep-alive",
                "User-Agent": "AgriNova-Hardware-Relay/2.1",
            }
            if st and (worker_id == 0 or streaming):
                headers["X-Cam-Status"] = json.dumps(st)

            conn.request("POST", "/api/camera/bridge/push", body=jpg, headers=headers)
            resp = conn.getresponse()
            body = resp.read()
            if resp.status == 200:
                res = json.loads(body.decode("utf-8"))
                last_heartbeat_push = time.time()
                clients = int(res.get("active_clients") or 0)
                with _state_lock:
                    prev = _active_clients
                    _active_clients = clients
                    if clients > 0:
                        _last_active_client_ts = time.time()
                    if clients > 0 and prev == 0:
                        _state_lock.notify_all()
                flash_cmd = res.get("flash_cmd")
                if flash_cmd is not None and cam_ip:
                    try:
                        urllib.request.urlopen(f"http://{cam_ip}/flash?state={flash_cmd}", timeout=2.0).read()
                    except Exception:
                        pass
            else:
                conn.close()
                conn = None
                time.sleep(0.4)
        except Exception as e:
            if worker_id == 0:
                print(f"[CAM-PUSH WARN] {e}")
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
                conn = None
            time.sleep(0.2)


if __name__ == "__main__":
    print(f"[AgriNova Relay v2] Bridging 30FPS local MJPEG + Soil -> {CLOUD_URL} ({UPLOAD_WORKERS} Keep-Alive workers)")
    threading.Thread(target=soil_relay_loop, daemon=True).start()
    threading.Thread(target=camera_status_loop, daemon=True).start()
    threading.Thread(target=camera_grabber_loop, daemon=True).start()
    for wid in range(UPLOAD_WORKERS):
        threading.Thread(target=cloud_upload_worker, args=(wid,), daemon=True).start()
    while True:
        time.sleep(60.0)
