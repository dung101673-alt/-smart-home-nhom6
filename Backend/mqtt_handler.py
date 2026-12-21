import json
import os
import ssl
import threading
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).with_name(".env"))

from database import (
    get_device,
    insert_reading,
    create_pump_command,
    update_device_status,
    update_device_pump_state,
    update_pump_command_status,
    update_wifi_request_status
)

MQTT_HOST = os.getenv("MQTT_HOST", "broker.emqx.io").strip()
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883").strip() or "1883")
MQTT_USE_TLS = os.getenv("MQTT_USE_TLS", "false").strip().lower() == "true"
MQTT_TRANSPORT = os.getenv(
    "MQTT_TRANSPORT",
    "websockets" if MQTT_PORT in (8083, 8084, 443) else "tcp"
).strip().lower()
MQTT_WS_PATH = os.getenv("MQTT_WS_PATH", "/mqtt").strip()
MQTT_USERNAME = os.getenv("MQTT_USERNAME", "").strip()
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "").strip()

PUMP_TIMEOUT_SEC = 5.0
WIFI_TIMEOUT_SEC = 90.0
STALE_SENSOR_SEC = 30.0

_emit_fn = None
_started_pid = None
_mqtt_thread = None
_stale_thread = None
_client = None
_mqtt_stage = "init"
_last_mqtt_error = None
_last_mqtt_log = None
_lock = threading.Lock()
_pending_pump_timers = {}   # cmdId -> (Timer, device_id, state)
_pending_wifi_timers = {}   # cmdId -> (Timer, device_id, ssid)
_last_sensor_ts = {}        # device_id -> monotonic timestamp
_stale_warned = set()       # device_ids currently warned
_known_devices = set()      # cache device_id da ton tai trong DB de giam tre Neon
_device_cache = {}          # device_id -> {auto_mode, min_moisture, max_moisture, pump_state}
_last_auto_cmd_ts = {}      # device_id -> monotonic timestamp (chong gui trung lenh auto)


def sync_device_auto_cache(device_dict):
    if not device_dict:
        return
    dev_id = device_dict["device_id"]
    _known_devices.add(dev_id)
    _device_cache[dev_id] = {
        "auto_mode": bool(device_dict.get("auto_mode", False)),
        "min_moisture": float(device_dict.get("min_moisture", 30.0)),
        "max_moisture": float(device_dict.get("max_moisture", 65.0)),
        "pump_state": bool(device_dict.get("pump_state", False)),
    }


def evaluate_auto_watering(device_id, soil):
    dev = _device_cache.get(device_id)
    if dev is None:
        fresh = get_device(device_id)
        if not fresh:
            return
        sync_device_auto_cache(fresh)
        dev = _device_cache[device_id]

    if not dev.get("auto_mode"):
        return

    min_m = float(dev.get("min_moisture", 30.0))
    max_m = float(dev.get("max_moisture", 65.0))
    pump_on = bool(dev.get("pump_state", False))

    now = time.monotonic()
    if now - _last_auto_cmd_ts.get(device_id, 0.0) < 10.0:
        return

    # Hysteresis 2 nguong: < min -> BAT bom, >= max -> TAT bom
    target_state = None
    if soil < min_m and not pump_on:
        target_state = True
    elif soil >= max_m and pump_on:
        target_state = False

    if target_state is None:
        return

    _last_auto_cmd_ts[device_id] = now
    cmd_id = "a_" + uuid.uuid4().hex[:8]
    try:
        create_pump_command(cmd_id, device_id, None, target_state)
        if not send_pump_command(device_id, cmd_id, target_state):
            update_pump_command_status(cmd_id, "failed")
        else:
            print(
                f"[AUTO] {device_id} soil={soil:.1f}% (min={min_m}%, max={max_m}%) "
                f"-> {'BAT' if target_state else 'TAT'} ({cmd_id})"
            )
    except Exception as err:
        print("[AUTO WATERING ERROR]", err)


def set_socket_emitter(fn):
    global _emit_fn
    _emit_fn = fn


def _emit(event_name, payload):
    if _emit_fn:
        try:
            _emit_fn(event_name, payload)
        except Exception as err:
            print(f"[SOCKET EMIT ERROR] {event_name}: {err}")


# ============================================================
# MQTT CALLBACKS (SUBSCRIBE WILDCARD btl/+/...)
# ============================================================

def on_connect(client, userdata, flags, reason_code, properties):
    global _last_mqtt_error, _mqtt_stage
    if reason_code == 0:
        _last_mqtt_error = None
        _mqtt_stage = "connected"
        print(f"[MQTT] Connected to {MQTT_HOST}:{MQTT_PORT} (transport={MQTT_TRANSPORT}, TLS={MQTT_USE_TLS})")
        client.subscribe("btl/+/sensor")
        client.subscribe("btl/+/pump/state")
        client.subscribe("btl/+/wifi/result")
        client.subscribe("btl/+/status")
    else:
        _mqtt_stage = "connect_failed"
        _last_mqtt_error = f"connect_failed:{reason_code}"
        print("[MQTT] Connection failed:", reason_code)


def on_connect_fail(client, userdata):
    global _last_mqtt_error, _mqtt_stage
    _mqtt_stage = "connect_fail"
    _last_mqtt_error = f"tcp_connect_failed:{MQTT_HOST}:{MQTT_PORT}"
    print(f"[MQTT] Connect fail (TCP/TLS): {MQTT_HOST}:{MQTT_PORT} (TLS={MQTT_USE_TLS})")


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    global _last_mqtt_error, _mqtt_stage
    _mqtt_stage = "disconnected"
    _last_mqtt_error = f"disconnected:{reason_code}"
    print("[MQTT] Disconnected:", reason_code)


def on_message(client, userdata, msg):
    try:
        parts = msg.topic.split("/")
        if len(parts) < 3 or parts[0] != "btl":
            return

        device_id = parts[1]
        subtopic = "/".join(parts[2:])
        payload_text = msg.payload.decode("utf-8").strip()

        # Chi xu ly thiet bi da khai bao trong DB (NV1) - co cache RAM de khong bi tre 1-2s khi ACK
        if device_id not in _known_devices:
            if not get_device(device_id):
                return
            _known_devices.add(device_id)

        # 1. NV11: Trang thai online/offline (LWT retained)
        if subtopic == "status":
            status = "online" if payload_text == "online" else "offline"
            updated = update_device_status(device_id, status)
            if status == "online":
                _last_sensor_ts[device_id] = time.monotonic()
                _stale_warned.discard(device_id)
            else:
                _last_sensor_ts.pop(device_id, None)
                _stale_warned.discard(device_id)
            if updated:
                _emit("device_status", updated)
            return

        data = json.loads(payload_text)

        # 2. NV7 & NV13: Du lieu cam bien do am dat
        if subtopic == "sensor":
            _last_sensor_ts[device_id] = time.monotonic()
            _stale_warned.discard(device_id)

            if data.get("error") is True or data.get("soil") is None:
                _emit("sensor_warning", {
                    "device_id": device_id,
                    "type": "sensor_error",
                    "message": "Cam bien do am dat bi loi hoac dut day!"
                })
                return

            soil = float(data["soil"])
            if not 0.0 <= soil <= 100.0:
                return

            record = insert_reading(device_id, soil)
            _emit("sensor_update", record)
            evaluate_auto_watering(device_id, soil)
            return

        # 3. NV9 & NV12: Phan hoi trang thai thuc cua may bom
        if subtopic == "pump/state":
            cmd_id = str(data.get("cmdId", "sync"))
            state = bool(int(data.get("state", 0)))

            # Huy timer 5s NGAY LAP TUC truoc khi ghi Neon DB de khong bi timeout gia
            with _lock:
                timer_entry = _pending_pump_timers.pop(cmd_id, None)
            if timer_entry:
                timer_entry[0].cancel()

            update_device_pump_state(device_id, state)
            if device_id in _device_cache:
                _device_cache[device_id]["pump_state"] = state
            if timer_entry:
                update_pump_command_status(cmd_id, "ack")

            _emit("pump_update", {
                "device_id": device_id,
                "cmd_id": cmd_id,
                "state": state,
                "status": "ack" if cmd_id not in ("sync", "auto") else cmd_id
            })
            return

        # 4. NV4: Ket qua doi WiFi tu xa
        if subtopic == "wifi/result":
            cmd_id = str(data.get("cmdId", ""))
            ok = bool(data.get("ok", False))
            err_msg = data.get("error", "")

            with _lock:
                timer_entry = _pending_wifi_timers.pop(cmd_id, None)
            ssid = None
            if timer_entry:
                timer_entry[0].cancel()
                ssid = timer_entry[2]

            status = "ok" if ok else "failed"
            update_wifi_request_status(cmd_id, status, device_id=device_id, ssid=ssid)
            _emit("wifi_result", {
                "device_id": device_id,
                "cmd_id": cmd_id,
                "ok": ok,
                "status": status,
                "ssid": ssid,
                "error": err_msg
            })

    except Exception as error:
        print("[MQTT MESSAGE ERROR]", error)


# ============================================================
# MQTT CLIENT & BACKGROUND STALE MONITOR (FORK-SAFE)
# ============================================================

def on_log(client, userdata, level, buf):
    global _last_mqtt_log
    _last_mqtt_log = str(buf)[:160]


def _create_client():
    global _mqtt_stage
    _mqtt_stage = "creating_client"
    c = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"smart-garden-backend-{uuid.uuid4().hex[:8]}",
        transport=MQTT_TRANSPORT
    )
    c.on_connect = on_connect
    c.on_connect_fail = on_connect_fail
    c.on_disconnect = on_disconnect
    c.on_message = on_message
    c.on_log = on_log
    c.reconnect_delay_set(min_delay=1, max_delay=30)
    if hasattr(c, "connect_timeout"):
        c.connect_timeout = 10.0

    if MQTT_TRANSPORT == "websockets":
        c.ws_set_options(path=MQTT_WS_PATH)

    if MQTT_USERNAME:
        c.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD)

    if MQTT_USE_TLS:
        _mqtt_stage = "tls_setup"
        ctx = ssl.create_default_context()
        c.tls_set_context(ctx)

    return c


def _stale_sensor_loop():
    while True:
        time.sleep(5)
        now = time.monotonic()
        for dev_id, last_ts in list(_last_sensor_ts.items()):
            if now - last_ts >= STALE_SENSOR_SEC and dev_id not in _stale_warned:
                _stale_warned.add(dev_id)
                _emit("sensor_warning", {
                    "device_id": dev_id,
                    "type": "stale",
                    "message": "Thiet bi online nhung qua 30 giay khong co du lieu do (kiem tra UART/Arduino)."
                })


def _mqtt_runner(target_pid):
    global _last_mqtt_error, _mqtt_stage, _client
    time.sleep(0.5)  # Cho import app hoan tat truoc khi mo TLS socket
    while _started_pid == target_pid:
        try:
            c = _create_client()
            _client = c
            _mqtt_stage = "connecting_broker"
            print(
                f"[MQTT] Connecting PID={target_pid} to {MQTT_HOST}:{MQTT_PORT} "
                f"(transport={MQTT_TRANSPORT}, TLS={MQTT_USE_TLS}, auth={'yes' if MQTT_USERNAME else 'no'})..."
            )
            rc = c.connect(MQTT_HOST, MQTT_PORT, keepalive=30)
            _mqtt_stage = f"loop_running(rc={rc})"
            c.loop_forever()
        except Exception as err:
            _mqtt_stage = "error"
            _last_mqtt_error = f"{type(err).__name__}: {err}"
            print("[MQTT RUNNER ERROR]", _last_mqtt_error)
            time.sleep(5)


def start_mqtt():
    global _started_pid, _mqtt_thread, _stale_thread
    pid = os.getpid()
    with _lock:
        if _started_pid == pid and _mqtt_thread is not None and _mqtt_thread.is_alive():
            return
        try:
            _started_pid = pid
            _mqtt_thread = threading.Thread(target=_mqtt_runner, args=(pid,), daemon=True)
            _mqtt_thread.start()

            if _stale_thread is None or not _stale_thread.is_alive():
                _stale_thread = threading.Thread(target=_stale_sensor_loop, daemon=True)
                _stale_thread.start()

            print(f"[MQTT] Background runner started in PID={pid}.")
        except Exception as err:
            print("[MQTT START ERROR]", err)


def ensure_mqtt_running():
    if _started_pid != os.getpid() or _mqtt_thread is None or not _mqtt_thread.is_alive():
        start_mqtt()


def _wait_for_mqtt(timeout_sec=3.0):
    ensure_mqtt_running()
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if _client is not None and _client.is_connected():
            return True
        time.sleep(0.1)
    return bool(_client is not None and _client.is_connected())


def is_mqtt_connected():
    ensure_mqtt_running()
    return bool(_client is not None and _client.is_connected())


def get_mqtt_debug_info():
    ensure_mqtt_running()
    return {
        "host": MQTT_HOST,
        "port": MQTT_PORT,
        "transport": MQTT_TRANSPORT,
        "tls": MQTT_USE_TLS,
        "has_auth": bool(MQTT_USERNAME),
        "pid": os.getpid(),
        "thread_alive": bool(_mqtt_thread and _mqtt_thread.is_alive()),
        "stage": _mqtt_stage,
        "connected": bool(_client is not None and _client.is_connected()),
        "last_error": _last_mqtt_error,
        "last_log": _last_mqtt_log
    }


# ============================================================
# GUI LENH BOM (CO TIMEOUT 5S - NV9) & DOI WIFI (TIMEOUT 90S - NV4)
# ============================================================

def _on_pump_timeout(cmd_id, device_id, state):
    with _lock:
        entry = _pending_pump_timers.pop(cmd_id, None)
    if not entry:
        return
    update_pump_command_status(cmd_id, "timeout")
    _emit("pump_update", {
        "device_id": device_id,
        "cmd_id": cmd_id,
        "state": state,
        "status": "timeout",
        "error": "Qua 5 giay khong nhan duoc phan hoi tu thiet bi!"
    })


def send_pump_command(device_id, cmd_id, state):
    if not _wait_for_mqtt(3.0):
        return False

    payload = json.dumps({"cmdId": cmd_id, "state": 1 if state else 0})
    result = _client.publish(f"btl/{device_id}/pump/set", payload, qos=1)
    if result.rc != mqtt.MQTT_ERR_SUCCESS:
        return False

    timer = threading.Timer(PUMP_TIMEOUT_SEC, _on_pump_timeout, args=(cmd_id, device_id, bool(state)))
    timer.daemon = True
    with _lock:
        _pending_pump_timers[cmd_id] = (timer, device_id, bool(state))
    timer.start()
    return True


def _on_wifi_timeout(cmd_id, device_id, ssid):
    with _lock:
        entry = _pending_wifi_timers.pop(cmd_id, None)
    if not entry:
        return
    update_wifi_request_status(cmd_id, "timeout")
    _emit("wifi_result", {
        "device_id": device_id,
        "cmd_id": cmd_id,
        "ok": False,
        "status": "timeout",
        "ssid": ssid,
        "error": "Qua 90 giay khong nhan duoc ket qua doi WiFi!"
    })


def send_wifi_change_command(device_id, cmd_id, ssid, password):
    if not _wait_for_mqtt(3.0):
        return False

    payload = json.dumps({"cmdId": cmd_id, "ssid": ssid, "pass": password})
    result = _client.publish(f"btl/{device_id}/wifi/set", payload, qos=1, retain=False)
    if result.rc != mqtt.MQTT_ERR_SUCCESS:
        return False

    timer = threading.Timer(WIFI_TIMEOUT_SEC, _on_wifi_timeout, args=(cmd_id, device_id, ssid))
    timer.daemon = True
    with _lock:
        _pending_wifi_timers[cmd_id] = (timer, device_id, ssid)
    timer.start()
    return True
