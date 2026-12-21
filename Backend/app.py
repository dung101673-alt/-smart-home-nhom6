import encodings.idna  # noqa: F401 - preload idna codec for werkzeug/gunicorn
import os
import re
import uuid
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, request, session, send_from_directory
from flask_cors import CORS
from flask_socketio import SocketIO

from database import (
    init_database,
    authenticate_user,
    get_user_by_id,
    list_users,
    create_user,
    set_user_active,
    list_devices,
    get_device,
    create_device,
    update_device_auto_config,
    get_latest_reading,
    get_readings_and_stats,
    create_pump_command,
    update_pump_command_status,
    list_pump_commands,
    create_wifi_request,
    update_wifi_request_status
)

from mqtt_handler import (
    start_mqtt,
    ensure_mqtt_running,
    is_mqtt_connected,
    get_mqtt_debug_info,
    set_socket_emitter,
    sync_device_auto_cache,
    evaluate_auto_watering,
    send_pump_command,
    send_wifi_change_command
)

# ============================================================
# FLASK & SOCKET.IO CONFIGURATION
# ============================================================

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "Frontend"
DEVICE_ID_REGEX = re.compile(r"^[a-z0-9_-]{3,32}$")

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "smart-garden-dev-secret-change-me")
app.config["SESSION_COOKIE_HTTPONLY"] = True
if os.getenv("RENDER") or os.getenv("COOKIE_SAMESITE_NONE", "").lower() == "true":
    app.config["SESSION_COOKIE_SAMESITE"] = "None"
    app.config["SESSION_COOKIE_SECURE"] = True
else:
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

ALLOWED_ORIGINS = [
    "https://dung101673-alt.github.io",
    "https://nguyenhoangan28.github.io",
    "https://smart-home-nhom6-djkq.onrender.com",
    "http://127.0.0.1:5000",
    "http://localhost:5000"
]
CORS(app, supports_credentials=True, origins=ALLOWED_ORIGINS, max_age=86400)

socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode="threading"
)

set_socket_emitter(lambda event, data: socketio.emit(event, data))


# ============================================================
# AUTH & ROLE DECORATORS (NV5, NV6)
# ============================================================

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user_id = session.get("user_id")
        if not user_id:
            return jsonify({"success": False, "error": "Chua dang nhap"}), 401
        user = get_user_by_id(user_id)
        if not user or not user["active"]:
            session.clear()
            return jsonify({"success": False, "error": "Tai khoan da bi khoa"}), 403
        request.current_user = user
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if request.current_user["role"] != "admin":
            return jsonify({"success": False, "error": "Chi Quan tri vien moi co quyen nay"}), 403
        return fn(*args, **kwargs)
    return wrapper


# ============================================================
# PHUC VU GIAO DIEN WEB (HTTP GET -> index.html)
# ============================================================

@app.route("/", methods=["GET"])
def serve_index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/style.css", methods=["GET"])
def serve_css():
    return send_from_directory(FRONTEND_DIR, "style.css")


@app.route("/script.js", methods=["GET"])
def serve_js():
    return send_from_directory(FRONTEND_DIR, "script.js")


@app.before_request
def _ensure_mqtt_worker():
    ensure_mqtt_running()


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "success": True,
        "system": "SMART GARDEN IOT",
        "mqtt_connected": is_mqtt_connected(),
        "mqtt": get_mqtt_debug_info()
    }), 200


# ============================================================
# AUTH API (NV6)
# ============================================================

@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    if not username or not password:
        return jsonify({"success": False, "error": "Vui long nhap ten dang nhap va mat khau"}), 400

    user = authenticate_user(username, password)
    if not user:
        return jsonify({"success": False, "error": "Sai tai khoan, mat khau hoac tai khoan bi khoa"}), 401

    session["user_id"] = user["id"]
    return jsonify({"success": True, "user": user}), 200


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"success": True}), 200


@app.route("/api/me", methods=["GET"])
def api_me():
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "user": None}), 200
    user = get_user_by_id(user_id)
    if not user or not user["active"]:
        session.clear()
        return jsonify({"success": False, "user": None}), 200
    return jsonify({"success": True, "user": user}), 200


# ============================================================
# USER MANAGEMENT API (NV5 - ADMIN ONLY)
# ============================================================

@app.route("/api/users", methods=["GET"])
@admin_required
def api_list_users():
    return jsonify({"success": True, "data": list_users()}), 200


@app.route("/api/users", methods=["POST"])
@admin_required
def api_create_user():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    role = str(data.get("role", "user")).strip().lower()

    if not re.match(r"^[a-zA-Z0-9_.-]{3,32}$", username):
        return jsonify({"success": False, "error": "Username phai tu 3-32 ky tu (chu, so, _, ., -)"}), 400
    if len(password) < 6:
        return jsonify({"success": False, "error": "Mat khau phai tu 6 ky tu tro len"}), 400
    if role not in ("admin", "user"):
        return jsonify({"success": False, "error": "Role chi nhan admin hoac user"}), 400

    created = create_user(username, password, role)
    if not created:
        return jsonify({"success": False, "error": "Username da ton tai"}), 409

    return jsonify({"success": True, "data": created}), 201


@app.route("/api/users/<int:target_id>", methods=["PATCH"])
@admin_required
def api_toggle_user(target_id):
    if target_id == request.current_user["id"]:
        return jsonify({"success": False, "error": "Khong the tu khoa tai khoan cua chinh minh"}), 400

    data = request.get_json(silent=True) or {}
    if "active" not in data:
        return jsonify({"success": False, "error": "Thieu truong active"}), 400

    updated = set_user_active(target_id, bool(data["active"]))
    if not updated:
        return jsonify({"success": False, "error": "Khong tim thay tai khoan"}), 404

    return jsonify({"success": True, "data": updated}), 200


# ============================================================
# DEVICE API (NV1, NV7, NV8, NV10)
# ============================================================

@app.route("/api/devices", methods=["GET"])
@login_required
def api_list_devices():
    return jsonify({"success": True, "data": list_devices()}), 200


@app.route("/api/devices", methods=["POST"])
@admin_required
def api_create_device():
    data = request.get_json(silent=True) or {}
    device_id = str(data.get("device_id", "")).strip()
    name = str(data.get("name", "")).strip()

    if not DEVICE_ID_REGEX.match(device_id):
        return jsonify({
            "success": False,
            "error": "Ma thiet bi khong hop le (chi dung chu thuong, so, -, _; khong dung /, +, #)"
        }), 400
    if not name:
        return jsonify({"success": False, "error": "Thieu ten thiet bi"}), 400

    created = create_device(device_id, name)
    if not created:
        return jsonify({"success": False, "error": "Ma thiet bi da ton tai"}), 409

    return jsonify({
        "success": True,
        "data": created,
        "topic_base": f"btl/{device_id}"
    }), 201


@app.route("/api/devices/<device_id>/latest", methods=["GET"])
@login_required
def api_device_latest(device_id):
    device = get_device(device_id)
    if not device:
        return jsonify({"success": False, "error": "Khong tim thay thiet bi"}), 404

    reading = get_latest_reading(device_id)
    return jsonify({"success": True, "device": device, "reading": reading}), 200


@app.route("/api/devices/<device_id>/readings", methods=["GET"])
@login_required
def api_device_readings(device_id):
    if not get_device(device_id):
        return jsonify({"success": False, "error": "Khong tim thay thiet bi"}), 404

    range_key = request.args.get("range", "24h")
    limit = request.args.get("limit", default=60, type=int)
    limit = max(1, min(limit or 60, 500))

    records, stats = get_readings_and_stats(device_id, range_key=range_key, limit=limit)
    return jsonify({
        "success": True,
        "range": range_key,
        "stats": stats,
        "data": records
    }), 200


@app.route("/api/devices/<device_id>/commands", methods=["GET"])
@login_required
def api_device_commands(device_id):
    if not get_device(device_id):
        return jsonify({"success": False, "error": "Khong tim thay thiet bi"}), 404
    return jsonify({"success": True, "data": list_pump_commands(device_id)}), 200


# ============================================================
# PUMP CONTROL (NV9 - CO cmdId VA TIMEOUT 5 GIAY)
# ============================================================

@app.route("/api/devices/<device_id>/pump", methods=["POST"])
@login_required
def api_control_pump(device_id):
    device = get_device(device_id)
    if not device:
        return jsonify({"success": False, "error": "Khong tim thay thiet bi"}), 404

    data = request.get_json(silent=True) or {}
    if "state" not in data:
        return jsonify({"success": False, "error": "Thieu truong state (0 hoac 1)"}), 400

    raw_state = data["state"]
    if isinstance(raw_state, bool):
        state = raw_state
    elif isinstance(raw_state, int) and raw_state in (0, 1):
        state = bool(raw_state)
    elif isinstance(raw_state, str) and raw_state.strip().lower() in ("1", "on", "true", "0", "off", "false"):
        state = raw_state.strip().lower() in ("1", "on", "true")
    else:
        return jsonify({"success": False, "error": "State khong hop le"}), 400

    # Khi nguoi dung bam THU CONG, tu dong chuyen sang che do MANUAL de tranh xung dot voi AUTO
    if device.get("auto_mode"):
        updated_dev = update_device_auto_config(
            device_id, False, device.get("min_moisture", 30.0), device.get("max_moisture", 65.0)
        )
        if updated_dev:
            sync_device_auto_cache(updated_dev)
            socketio.emit("auto_config_update", updated_dev)

    cmd_id = "p_" + uuid.uuid4().hex[:8]
    create_pump_command(cmd_id, device_id, request.current_user["id"], state)

    if not send_pump_command(device_id, cmd_id, state):
        update_pump_command_status(cmd_id, "failed")
        return jsonify({"success": False, "error": "Broker MQTT chua ket noi"}), 503

    return jsonify({
        "success": True,
        "cmd_id": cmd_id,
        "state": state,
        "status": "pending"
    }), 202


# ============================================================
# AUTO WATERING CONFIG (CHE DO TU DONG HYSTERESIS 2 NGUONG)
# ============================================================

@app.route("/api/devices/<device_id>/auto", methods=["PATCH"])
@login_required
def api_update_auto_config(device_id):
    device = get_device(device_id)
    if not device:
        return jsonify({"success": False, "error": "Khong tim thay thiet bi"}), 404

    data = request.get_json(silent=True) or {}
    auto_mode = bool(data.get("auto_mode", device.get("auto_mode", False)))
    try:
        min_moisture = float(data.get("min_moisture", device.get("min_moisture", 30.0)))
        max_moisture = float(data.get("max_moisture", device.get("max_moisture", 65.0)))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Nguong do am phai la so hop le"}), 400

    if not (0.0 <= min_moisture <= 95.0) or not (5.0 <= max_moisture <= 100.0):
        return jsonify({"success": False, "error": "Nguong do am phai nam trong khoang 0% - 100%"}), 400
    if max_moisture < min_moisture + 5.0:
        return jsonify({"success": False, "error": "Nguong TAT phai lon hon nguong BAT it nhat 5% (Hysteresis)"}), 400

    updated = update_device_auto_config(device_id, auto_mode, min_moisture, max_moisture)
    sync_device_auto_cache(updated)
    socketio.emit("auto_config_update", updated)

    # Neu vua bat che do AUTO, danh gia ngay theo gia tri do am moi nhat
    if auto_mode:
        latest = get_latest_reading(device_id)
        if latest and latest.get("soil_moisture") is not None:
            evaluate_auto_watering(device_id, float(latest["soil_moisture"]))

    return jsonify({"success": True, "device": updated}), 200


# ============================================================
# REMOTE WIFI CHANGE (NV4 - ADMIN ONLY, TIMEOUT 90S)
# ============================================================

@app.route("/api/devices/<device_id>/wifi", methods=["POST"])
@admin_required
def api_change_wifi(device_id):
    device = get_device(device_id)
    if not device:
        return jsonify({"success": False, "error": "Khong tim thay thiet bi"}), 404

    data = request.get_json(silent=True) or {}
    ssid = str(data.get("ssid", "")).strip()
    password = str(data.get("password", ""))

    if not ssid:
        return jsonify({"success": False, "error": "Vui long nhap ten WiFi moi (SSID)"}), 400

    cmd_id = "w_" + uuid.uuid4().hex[:8]
    create_wifi_request(cmd_id, device_id, ssid)

    if not send_wifi_change_command(device_id, cmd_id, ssid, password):
        update_wifi_request_status(cmd_id, "failed")
        return jsonify({"success": False, "error": "Broker MQTT chua ket noi"}), 503

    return jsonify({
        "success": True,
        "cmd_id": cmd_id,
        "ssid": ssid,
        "status": "pending"
    }), 202


# ============================================================
# SOCKET.IO EVENTS
# ============================================================

@socketio.on("connect")
def on_socket_connect():
    print("[SOCKET] Client connected:", request.sid)


@socketio.on("disconnect")
def on_socket_disconnect():
    print("[SOCKET] Client disconnected:", request.sid)


# ============================================================
# INITIALIZE SERVICES
# ============================================================

_initialized = False


def initialize_services():
    global _initialized
    if _initialized:
        return
    try:
        init_database()
    except Exception as err:
        print("[DB INIT WARNING]", err)
    start_mqtt()
    _initialized = True


initialize_services()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    socketio.run(app, host="0.0.0.0", port=port, debug=False, allow_unsafe_werkzeug=True)
