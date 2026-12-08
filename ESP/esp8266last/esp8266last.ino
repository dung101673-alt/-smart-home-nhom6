#include "secrets.h"
#include <ESP8266WiFi.h>
#include <SoftwareSerial.h>
#include <PubSubClient.h>

// =============================================
// 1. WIFI CONFIGURATION
// =============================================



// =============================================
// 2. MQTT CONFIGURATION
// =============================================

const char* MQTT_SERVER = "broker.emqx.io";
const int MQTT_PORT = 1883;

// MQTT Topics - GIU NGUYEN THEO BAO CAO

const char* TOPIC_TELEMETRY =
  "iot/nhom6-a73d9c45e1/telemetry";

const char* TOPIC_LED_SET =
  "iot/nhom6-a73d9c45e1/led/set";

const char* TOPIC_LED_STATE =
  "iot/nhom6-a73d9c45e1/led/state";

// =============================================
// 3. UART CONFIGURATION
// =============================================

// ESP8266 D6 = RX
// ESP8266 D7 = TX
SoftwareSerial arduinoSerial(D6, D7);

// =============================================
// 4. NETWORK OBJECTS
// =============================================

WiFiClient espClient;
PubSubClient mqttClient(espClient);

// =============================================
// 5. VARIABLES
// =============================================

char uartBuffer[80];
byte uartIndex = 0;

unsigned long lastWifiAttempt = 0;
unsigned long lastMqttAttempt = 0;

const unsigned long RECONNECT_INTERVAL = 5000;

bool lastLedState = false;

// =============================================
// 6. PUBLISH TELEMETRY JSON
// =============================================

void publishTelemetry(
  float temperature,
  float humidity,
  int led
) {

  if (!mqttClient.connected()) {
    return;
  }

  char jsonPayload[150];

  snprintf(
    jsonPayload,
    sizeof(jsonPayload),
    "{\"temperature\":%.1f,\"humidity\":%.1f,\"led\":%d,\"uart\":true}",
    temperature,
    humidity,
    led
  );

  bool success = mqttClient.publish(
    TOPIC_TELEMETRY,
    jsonPayload
  );

  Serial.println();
  Serial.println("========== MQTT TELEMETRY ==========");

  Serial.print("JSON: ");
  Serial.println(jsonPayload);

  Serial.println(
    success ? "MQTT PUBLISH: SUCCESS" :
              "MQTT PUBLISH: FAILED"
  );

  Serial.println("====================================");
}

// =============================================
// 7. PUBLISH LED STATE
// =============================================

void publishLEDState(int led) {

  if (!mqttClient.connected()) {
    return;
  }

  const char* state = led ? "1" : "0";

  mqttClient.publish(
    TOPIC_LED_STATE,
    state
  );

  Serial.print("LED STATE PUBLISHED: ");
  Serial.println(state);
}

// =============================================
// 8. MQTT CALLBACK
// =============================================

void mqttCallback(
  char* topic,
  byte* payload,
  unsigned int length
) {

  char message[32];

  if (length >= sizeof(message)) {
    return;
  }

  memcpy(message, payload, length);
  message[length] = '\0';

  String command = String(message);
  command.trim();
  command.toUpperCase();

  Serial.println();
  Serial.println("========== MQTT COMMAND ==========");

  Serial.print("Topic: ");
  Serial.println(topic);

  Serial.print("Payload: ");
  Serial.println(command);

  if (strcmp(topic, TOPIC_LED_SET) == 0) {

    if (command == "1" || command == "ON") {

      arduinoSerial.println("1");

      Serial.println("UART COMMAND SENT: 1");
    }

    else if (command == "0" || command == "OFF") {

      arduinoSerial.println("0");

      Serial.println("UART COMMAND SENT: 0");
    }

    else {

      Serial.println("Invalid LED command");

    }
  }

  Serial.println("===================================");
}

// =============================================
// 9. CONNECT WIFI
// =============================================

void connectWiFi() {

  if (WiFi.status() == WL_CONNECTED) {
    return;
  }

  unsigned long now = millis();

  if (now - lastWifiAttempt < RECONNECT_INTERVAL) {
    return;
  }

  lastWifiAttempt = now;

  Serial.println("Connecting WiFi...");

  WiFi.mode(WIFI_STA);

  WiFi.begin(
    WIFI_SSID,
    WIFI_PASSWORD
  );
}

// =============================================
// 10. CONNECT MQTT
// =============================================

void connectMQTT() {

  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  if (mqttClient.connected()) {
    return;
  }

  unsigned long now = millis();

  if (now - lastMqttAttempt < RECONNECT_INTERVAL) {
    return;
  }

  lastMqttAttempt = now;

  Serial.println("Connecting MQTT...");

  String clientId = "ESP8266-NHOM8-";
  clientId += String(ESP.getChipId(), HEX);

  if (mqttClient.connect(clientId.c_str())) {

    Serial.println("MQTT CONNECTED!");

    mqttClient.subscribe(TOPIC_LED_SET);

    Serial.print("Subscribed: ");
    Serial.println(TOPIC_LED_SET);
  }

  else {

    Serial.print("MQTT connection failed: ");
    Serial.println(mqttClient.state());

  }
}

// =============================================
// 11. PROCESS UART DATA
// =============================================

void processUARTData(char* data) {

  float temperature;
  float humidity;
  int led;

  // Format:
  // temperature,humidity,led

  int result = sscanf(
    data,
    "%f,%f,%d",
    &temperature,
    &humidity,
    &led
  );

  if (result != 3) {
    Serial.print("Invalid UART data: ");
    Serial.println(data);
    return;
  }

  if (temperature < 0 || temperature > 60 ||
      humidity < 0 || humidity > 100 ||
      (led != 0 && led != 1)) {

    Serial.println("UART data out of range");
    return;
  }

  Serial.println();
  Serial.println("========== UART DATA ==========");

  Serial.print("Temperature: ");
  Serial.print(temperature);
  Serial.println(" C");

  Serial.print("Humidity: ");
  Serial.print(humidity);
  Serial.println(" %");

  Serial.print("LED: ");
  Serial.println(led ? "ON" : "OFF");

  Serial.println("UART RECEIVE: SUCCESS");

  // Publish telemetry to MQTT
  publishTelemetry(
    temperature,
    humidity,
    led
  );

  // Publish LED state when changed
  if (led != lastLedState) {

    lastLedState = led;

    publishLEDState(led);
  }

  Serial.println("================================");
}

// =============================================
// 12. READ UART FROM ARDUINO
// =============================================

void readArduinoUART() {

  while (arduinoSerial.available()) {

    char c = arduinoSerial.read();

    if (c == '\n') {

      uartBuffer[uartIndex] = '\0';

      if (uartIndex > 0) {
        processUARTData(uartBuffer);
      }

      uartIndex = 0;
    }

    else if (c != '\r') {

      if (uartIndex < sizeof(uartBuffer) - 1) {

        uartBuffer[uartIndex++] = c;

      }

      else {

        uartIndex = 0;

      }
    }
  }
}

// =============================================
// 13. SETUP
// =============================================

void setup() {

  Serial.begin(115200);

  arduinoSerial.begin(9600);

  Serial.println();
  Serial.println("================================");
  Serial.println("ESP8266 SMART HOME SYSTEM");
  Serial.println("UART RX: D6");
  Serial.println("UART TX: D7");
  Serial.println("UART BAUD: 9600");
  Serial.println("================================");

  WiFi.mode(WIFI_STA);

  mqttClient.setServer(
    MQTT_SERVER,
    MQTT_PORT
  );

  mqttClient.setCallback(mqttCallback);

  mqttClient.setBufferSize(256);

  connectWiFi();
}

// =============================================
// 14. MAIN LOOP
// =============================================

void loop() {

  connectWiFi();

  if (WiFi.status() == WL_CONNECTED) {

    connectMQTT();

    mqttClient.loop();

  }

  readArduinoUART();

  yield();
}
