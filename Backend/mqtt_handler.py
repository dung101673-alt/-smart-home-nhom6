
import json
import paho.mqtt.client as mqtt

from database import insert_sensor_data


# ==========================================
# MQTT CONFIGURATION
# ==========================================

MQTT_BROKER = "broker.emqx.io"
MQTT_PORT = 1883

TOPIC_TELEMETRY = "iot/nhom6-a73d9c45e1/telemetry"
TOPIC_LED_SET = "iot/nhom6-a73d9c45e1/led/set"
TOPIC_LED_STATE = "iot/nhom6-a73d9c45e1/led/state"


# ==========================================
# MQTT CALLBACKS
# ==========================================

def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        print("MQTT CONNECTED!")

        # Dang ky nhan du lieu cam bien tu ESP8266
        client.subscribe(TOPIC_TELEMETRY)

        print("Subscribed:", TOPIC_TELEMETRY)

    else:
        print("MQTT connection failed:", reason_code)


def on_message(client, userdata, msg):
    try:
        payload = msg.payload.decode("utf-8")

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

        # Kiem tra gia tri cam bien
        if not -40 <= temperature <= 125:
            print("Invalid temperature!")
            return

        if not 0 <= humidity <= 100:
            print("Invalid humidity!")
            return

        led_value = data["led"]

        if isinstance(led_value, str):
            led = led_value.strip().lower() in ("1", "on", "true")
        else:
            led = bool(led_value)

        # Luu du lieu vao Neon PostgreSQL
        insert_sensor_data(
            temperature,
            humidity,
            led
        )

        print("Temperature:", temperature, "C")
        print("Humidity:", humidity, "%")
        print("LED:", "ON" if led else "OFF")
        print("DATABASE INSERT: SUCCESS")
        print("===============================\n")

    except Exception as error:
        print("MQTT DATA ERROR:", error)


# ==========================================
# MQTT CLIENT
# ==========================================

client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id="smart-home-nhom6-backend"
)

client.on_connect = on_connect
client.on_message = on_message


def start_mqtt():
    try:
        print("Connecting MQTT Broker...")

        client.connect(
            MQTT_BROKER,
            MQTT_PORT,
            keepalive=60
        )

        client.loop_start()

        print("MQTT Handler started!")

    except Exception as error:
        print("MQTT START ERROR:", error)


# ==========================================
# SEND LED COMMAND
# ==========================================

def control_led(state):
    try:
        payload = "1" if state else "0"

        result = client.publish(
            TOPIC_LED_SET,
            payload,
            qos=0
        )

        if result.rc == mqtt.MQTT_ERR_SUCCESS:
            print("LED COMMAND SENT:", payload)
            return True

        print("LED COMMAND FAILED")
        return False

    except Exception as error:
        print("LED CONTROL ERROR:", error)
        return False
