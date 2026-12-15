import json
import os
import uuid
import paho.mqtt.client as mqtt

from database import insert_sensor_data


# ==========================================
# MQTT CONFIGURATION
# ==========================================

MQTT_BROKER = os.getenv("MQTT_BROKER", "broker.emqx.io")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

TOPIC_TELEMETRY = os.getenv("TOPIC_TELEMETRY", "iot/nhom6-a73d9c45e1/telemetry")
TOPIC_LED_SET = os.getenv("TOPIC_LED_SET", "iot/nhom6-a73d9c45e1/led/set")
TOPIC_LED_STATE = os.getenv("TOPIC_LED_STATE", "iot/nhom6-a73d9c45e1/led/state")

_telemetry_callback = None
_led_state_callback = None
_mqtt_started = False


def set_telemetry_callback(callback):
    global _telemetry_callback
    _telemetry_callback = callback


def set_led_state_callback(callback):
    global _led_state_callback
    _led_state_callback = callback


def _parse_led_value(led_value):
    if isinstance(led_value, str):
        return led_value.strip().lower() in ("1", "on", "true")
    return bool(led_value)


# ==========================================
# MQTT CALLBACKS
# ==========================================

def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        print("MQTT CONNECTED!")
        client.subscribe(TOPIC_TELEMETRY)
        client.subscribe(TOPIC_LED_STATE)
        print("Subscribed:", TOPIC_TELEMETRY, "and", TOPIC_LED_STATE)
    else:
        print("MQTT connection failed:", reason_code)


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    print("MQTT DISCONNECTED:", reason_code)


def on_message(client, userdata, msg):
    try:
        payload = msg.payload.decode("utf-8").strip()

        if msg.topic == TOPIC_LED_STATE:
            led = _parse_led_value(payload)
            print(f"[MQTT] LED STATE: {'ON' if led else 'OFF'}")
            if _led_state_callback:
                _led_state_callback(led)
            return

        if msg.topic != TOPIC_TELEMETRY:
            return

        print("\n========== MQTT DATA ==========")
        print("Topic:", msg.topic)
        print("Payload:", payload)

        data = json.loads(payload)

        # Chi chap nhan du lieu tu UART
        if data.get("uart") is not True:
            print("Invalid UART data!")
            return

        temperature = float(data["temperature"])
        humidity = float(data["humidity"])

        if not -40 <= temperature <= 125:
            print("Invalid temperature!")
            return

        if not 0 <= humidity <= 100:
            print("Invalid humidity!")
            return

        led = _parse_led_value(data["led"])

        # Luu du lieu vao Neon PostgreSQL va lay ban ghi vua luu
        record = insert_sensor_data(temperature, humidity, led)

        print("Temperature:", temperature, "C")
        print("Humidity:", humidity, "%")
        print("LED:", "ON" if led else "OFF")
        print("DATABASE INSERT: SUCCESS")
        print("===============================\n")

        # Broadcast real-time xuong tat ca Client qua Socket.IO
        if _telemetry_callback:
            _telemetry_callback(record)

    except Exception as error:
        print("MQTT DATA ERROR:", error)


# ==========================================
# MQTT CLIENT (UNIQUE CLIENT ID)
# ==========================================

client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id=f"smart-home-nhom6-backend-{uuid.uuid4().hex[:8]}"
)

client.on_connect = on_connect
client.on_disconnect = on_disconnect
client.on_message = on_message
client.reconnect_delay_set(min_delay=1, max_delay=30)


def start_mqtt():
    global _mqtt_started
    if _mqtt_started:
        return

    try:
        print("Connecting MQTT Broker asynchronously...")
        client.connect_async(
            MQTT_BROKER,
            MQTT_PORT,
            keepalive=60
        )
        client.loop_start()
        _mqtt_started = True
        print("MQTT Handler started!")
    except Exception as error:
        print("MQTT START ERROR:", error)


def is_mqtt_connected():
    return client.is_connected()


# ==========================================
# SEND LED COMMAND
# ==========================================

def control_led(state):
    try:
        if not client.is_connected():
            print("LED COMMAND FAILED: MQTT not connected")
            return False

        payload = "1" if state else "0"
        result = client.publish(
            TOPIC_LED_SET,
            payload,
            qos=0
        )

        if result.rc == mqtt.MQTT_ERR_SUCCESS:
            print("LED COMMAND SENT:", payload)
            return True

        print("LED COMMAND FAILED:", result.rc)
        return False

    except Exception as error:
        print("LED CONTROL ERROR:", error)
        return False
