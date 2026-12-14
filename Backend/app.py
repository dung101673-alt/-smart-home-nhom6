import os
from pathlib import Path 
import os
from flask import Flask, jsonify, request
from flask_cors import CORS

from database import (
    init_database,
    get_latest_data,
    get_connection
)

from mqtt_handler import start_mqtt, control_led


# ==========================================
# FLASK CONFIGURATION
# ==========================================

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "Frontend"
app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
CORS(app)

# ==========================================
# API 1: KIEM TRA BACKEND
# ==========================================

@app.route("/", methods=["GET"])
def home():
    return app.send_static_file("index.html")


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
        return jsonify({
            "success": False,
            "error": str(error)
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

        conn = get_connection()

        try:
            with conn.cursor() as cursor:
                cursor.execute("""
                    SELECT id, temperature, humidity, led, received_at
                    FROM sensor_data
                    ORDER BY received_at DESC, id DESC
                    LIMIT %s;
                """, (limit,))

                rows = cursor.fetchall()

            records = []

            for row in rows:
                records.append({
                    "id": row[0],
                    "temperature": row[1],
                    "humidity": row[2],
                    "led": row[3],
                    "received_at": row[4].isoformat()
                })

        finally:
            conn.close()

        return jsonify({
            "success": True,
            "count": len(records),
            "data": records
        }), 200

    except Exception as error:
        return jsonify({
            "success": False,
            "error": str(error)
        }), 500


# ==========================================
# API 4: DIEU KHIEN LED
# ==========================================

@app.route("/api/led", methods=["POST"])
def led_control():
    try:
        data = request.get_json(silent=True)

        if not isinstance(data, dict) or "state" not in data:
            return jsonify({
                "success": False,
                "error": "Thieu truong state"
            }), 400

        state = data["state"]

        if isinstance(state, bool):
            led_state = state

        elif state in (0, 1):
            led_state = bool(state)

        elif isinstance(state, str):
            value = state.strip().lower()

            if value in ("on", "1"):
                led_state = True
            elif value in ("off", "0"):
                led_state = False
            else:
                return jsonify({
                    "success": False,
                    "error": "State chi nhan ON/OFF hoac 1/0"
                }), 400

        else:
            return jsonify({
                "success": False,
                "error": "State khong hop le"
            }), 400

        result = control_led(led_state)

        if not result:
            return jsonify({
                "success": False,
                "error": "Khong gui duoc lenh MQTT"
            }), 503

        return jsonify({
            "success": True,
            "message": "Da gui lenh dieu khien LED",
            "requested_state": "ON" if led_state else "OFF"
        }), 200

    except Exception as error:
        return jsonify({
            "success": False,
            "error": str(error)
        }), 500


# ==========================================
# KHOI DONG DATABASE VA MQTT
# ==========================================

def initialize_services():
    print("===================================")
    print("       SMART HOME NHOM 6")
    print("===================================")

    # 1. Khoi tao Database
    print("Initializing Database...")
    init_database()

    # 2. Khoi dong MQTT
    print("Starting MQTT...")
    start_mqtt()

    print("Backend services initialized!")


# Chay khi module duoc nap boi Python hoac Gunicorn
initialize_services()


# ==========================================
# MAIN - CHAY LOCAL
# ==========================================

if __name__ == "__main__":

    print("Starting Flask Backend...")

    port = int(os.environ.get("PORT", 5000))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )
