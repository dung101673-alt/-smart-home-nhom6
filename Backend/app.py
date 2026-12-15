import encodings.idna  # noqa: F401 - preload idna codec for werkzeug/gunicorn
import os
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_socketio import SocketIO

from database import (
    init_database,
    get_latest_data,
    get_history_data
)

from mqtt_handler import (
    start_mqtt,
    control_led,
    is_mqtt_connected,
    set_telemetry_callback,
    set_led_state_callback
)


# ==========================================
# FLASK & SOCKET.IO CONFIGURATION
# ==========================================

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "Frontend"

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})

socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode="threading"
)


# ==========================================
# SOCKET BROADCAST CALLBACKS (MQTT -> CLIENTS)
# ==========================================

def broadcast_sensor_update(record):
    socketio.emit("sensor_update", record)


def broadcast_led_state(led_state):
    socketio.emit("led_state_update", {"led": bool(led_state)})


set_telemetry_callback(broadcast_sensor_update)
set_led_state_callback(broadcast_led_state)


# ==========================================
# PHUC VU FRONTEND (HTTP GET -> index.html)
# ==========================================

@app.route("/", methods=["GET"])
def serve_index():
    if (FRONTEND_DIR / "index.html").exists():
        return send_from_directory(FRONTEND_DIR, "index.html")
    return jsonify({
        "system": "SMART HOME NHOM 6",
        "status": "running",
        "message": "Flask Backend + Socket.IO is working"
    })


@app.route("/style.css", methods=["GET"])
def serve_css():
    return send_from_directory(FRONTEND_DIR, "style.css")


@app.route("/script.js", methods=["GET"])
def serve_js():
    return send_from_directory(FRONTEND_DIR, "script.js")


# ==========================================
# API 1: KIEM TRA TRANG THAI BACKEND
# ==========================================

@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify({
        "success": True,
        "system": "SMART HOME NHOM 6",
        "status": "running",
        "mqtt_connected": is_mqtt_connected()
    }), 200


# ==========================================
# API 2: LAY DU LIEU MOI NHAT
# ==========================================

@app.route("/api/latest", methods=["GET"])
def latest_data():
    try:
        data = get_latest_data()

        if data is None:
            return jsonify({
                "success": True,
                "message": "Chua co du lieu cam bien",
                "data": None
            }), 200

        return jsonify({
            "success": True,
            "data": data
        }), 200

    except Exception as error:
        print("API /api/latest ERROR:", error)
        return jsonify({
            "success": False,
            "error": "Khong the doc du lieu moi nhat tu Database"
        }), 500


# ==========================================
# API 3: LAY LICH SU CAM BIEN
# ==========================================

@app.route("/api/history", methods=["GET"])
def history_data():
    try:
        limit = request.args.get("limit", default=50, type=int)

        if limit is None or limit < 1 or limit > 1000:
            return jsonify({
                "success": False,
                "error": "Limit phai tu 1 den 1000"
            }), 400

        records = get_history_data(limit=limit)

        return jsonify({
            "success": True,
            "count": len(records),
            "data": records
        }), 200

    except Exception as error:
        print("API /api/history ERROR:", error)
        return jsonify({
            "success": False,
            "error": "Khong the doc lich su tu Database"
        }), 500


# ==========================================
# API 4: DIEU KHIEN LED
# ==========================================

def _parse_led_request_state(state):
    if isinstance(state, bool):
        return state
    if isinstance(state, int) and state in (0, 1):
        return bool(state)
    if isinstance(state, str):
        value = state.strip().lower()
        if value in ("on", "1", "true"):
            return True
        if value in ("off", "0", "false"):
            return False
    return None


@app.route("/api/led", methods=["POST"])
def led_control():
    try:
        data = request.get_json(silent=True)

        if not isinstance(data, dict) or "state" not in data:
            return jsonify({
                "success": False,
                "error": "Thieu truong state"
            }), 400

        led_state = _parse_led_request_state(data["state"])
        if led_state is None:
            return jsonify({
                "success": False,
                "error": "State chi nhan ON/OFF hoac 1/0"
            }), 400

        result = control_led(led_state)

        if not result:
            return jsonify({
                "success": False,
                "error": "Khong gui duoc lenh MQTT (Broker chua ket noi)"
            }), 503

        return jsonify({
            "success": True,
            "message": "Da gui lenh dieu khien LED",
            "requested_state": "ON" if led_state else "OFF"
        }), 200

    except Exception as error:
        print("API /api/led ERROR:", error)
        return jsonify({
            "success": False,
            "error": "Loi he thong khi dieu khien LED"
        }), 500


# ==========================================
# SOCKET.IO EVENTS (CLIENT <-> SERVER)
# ==========================================

@socketio.on("connect")
def handle_socket_connect():
    print("Socket.IO client connected:", request.sid)
    try:
        latest = get_latest_data()
        if latest is not None:
            socketio.emit("sensor_update", latest, to=request.sid)
    except Exception as error:
        print("Socket connect initial fetch error:", error)


@socketio.on("disconnect")
def handle_socket_disconnect():
    print("Socket.IO client disconnected:", request.sid)


@socketio.on("control_led")
def handle_socket_control_led(data):
    if not isinstance(data, dict) or "state" not in data:
        return {"success": False, "error": "Thieu truong state"}

    led_state = _parse_led_request_state(data["state"])
    if led_state is None:
        return {"success": False, "error": "State khong hop le"}

    ok = control_led(led_state)
    return {
        "success": ok,
        "requested_state": "ON" if led_state else "OFF"
    }


# ==========================================
# KHOI DONG DATABASE VA MQTT
# ==========================================

_services_initialized = False


def initialize_services():
    global _services_initialized
    if _services_initialized:
        return

    print("===================================")
    print("       SMART HOME NHOM 6")
    print("===================================")

    try:
        print("Initializing Database...")
        init_database()
    except Exception as error:
        print("DATABASE INIT WARNING:", error)

    print("Starting MQTT...")
    start_mqtt()

    _services_initialized = True
    print("Backend services initialized!")


initialize_services()


# ==========================================
# MAIN - CHAY LOCAL
# ==========================================

if __name__ == "__main__":
    print("Starting Flask + Socket.IO Backend...")
    port = int(os.environ.get("PORT", 5000))
    socketio.run(
        app,
        host="0.0.0.0",
        port=port,
        debug=False,
        allow_unsafe_werkzeug=True
    )
