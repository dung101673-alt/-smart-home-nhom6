#include <ESP8266WiFi.h>
#include <ESP8266WebServer.h>
#include <ESP8266HTTPUpdateServer.h>
#include <ArduinoOTA.h>
#include <WiFiManager.h>
#include <SoftwareSerial.h>
#include <PubSubClient.h>

// =============================================
// 1. CAU HINH CONFIG SSID & OTA
// =============================================

const char* AP_NAME = "SmartHome-Nhom6-Setup";
const char* AP_PASSWORD = "12345678";

const char* OTA_HOSTNAME = "smarthome-nhom6";
const char* OTA_USER = "admin";
const char* OTA_PASSWORD = "nhom6ota";

// =============================================
// 2. MQTT CONFIGURATION
// =============================================

const char* MQTT_SERVER = "broker.emqx.io";
const int MQTT_PORT = 1883;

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
// 4. NETWORK & SERVER OBJECTS
// =============================================

WiFiClient espClient;
PubSubClient mqttClient(espClient);

ESP8266WebServer webServer(80);
ESP8266HTTPUpdateServer httpUpdater;

// =============================================
// 5. VARIABLES
// =============================================

char uartBuffer[80];
byte uartIndex = 0;
bool uartOverflow = false;

unsigned long lastMqttAttempt = 0;
bool mqttAttempted = false;
const unsigned long MQTT_RECONNECT_INTERVAL = 5000;

bool lastLedState = false;
bool ledStateInitialized = false;

float currentTemp = 0.0;
float currentHum = 0.0;

// =============================================
// 6. PUBLISH TELEMETRY JSON
// =============================================

void publishTelemetry(float temperature, float humidity, int led) {
  if (!mqttClient.connected()) {
    Serial.println("MQTT disconnected - telemetry skipped");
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

  bool success = mqttClient.publish(TOPIC_TELEMETRY, jsonPayload);

  Serial.println();
  Serial.println("========== MQTT TELEMETRY ==========");
  Serial.print("JSON: ");
  Serial.println(jsonPayload);
  Serial.println(success ? "MQTT PUBLISH: SUCCESS" : "MQTT PUBLISH: FAILED");
  Serial.println("====================================");
}

// =============================================
// 7. PUBLISH LED STATE
// =============================================

bool publishLEDState(int led) {
  if (!mqttClient.connected()) {
    return false;
  }

  const char* state = led ? "1" : "0";
  bool ok = mqttClient.publish(TOPIC_LED_STATE, state);

  Serial.print("LED STATE PUBLISHED: ");
  Serial.println(ok ? state : "FAILED");

  return ok;
}

// =============================================
// 8. MQTT CALLBACK
// =============================================

void mqttCallback(char* topic, byte* payload, unsigned int length) {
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
    } else if (command == "0" || command == "OFF") {
      arduinoSerial.println("0");
      Serial.println("UART COMMAND SENT: 0");
    } else {
      Serial.println("Invalid LED command");
    }
  }

  Serial.println("===================================");
}

// =============================================
// 9. CONFIG SSID (WIFIMANAGER CAPTIVE PORTAL)
// =============================================

void setupWiFiWithConfigPortal() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);

  WiFiManager wm;
  wm.setConfigPortalTimeout(180); // 3 phut cho nguoi dung cau hinh WiFi

  Serial.println("Khoi dong WiFiManager (Config SSID)...");
  Serial.print("Neu chua co WiFi, ket noi AP: ");
  Serial.print(AP_NAME);
  Serial.print(" | Pass: ");
  Serial.println(AP_PASSWORD);

  bool connected = wm.autoConnect(AP_NAME, AP_PASSWORD);

  if (!connected) {
    Serial.println("Khong ket noi duoc WiFi sau timeout -> khoi dong lai ESP8266...");
    delay(2000);
    ESP.restart();
  }

  Serial.println("WiFi CONNECTED!");
  Serial.print("SSID: ");
  Serial.println(WiFi.SSID());
  Serial.print("IP Address: ");
  Serial.println(WiFi.localIP());
}

// =============================================
// 10. LOCAL WEBSERVER + WEB OTA + ARDUINO OTA
// =============================================

void handleRootPage() {
  String html = "<!DOCTYPE html><html lang='vi'><head><meta charset='UTF-8'>";
  html += "<meta name='viewport' content='width=device-width,initial-scale=1'>";
  html += "<title>ESP8266 Smart Home - Nhom 6</title>";
  html += "<style>body{font-family:Arial,sans-serif;max-width:520px;margin:30px auto;padding:16px;background:#f4f7fb;color:#172033;}";
  html += ".card{background:#fff;border-radius:12px;padding:20px;box-shadow:0 2px 10px rgba(0,0,0,.06);}";
  html += "a.btn{display:inline-block;margin:8px 8px 0 0;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:bold;color:#fff;background:#2563eb;}";
  html += "a.danger{background:#dc2626;}</style></head><body><div class='card'>";
  html += "<h2>ESP8266 SMART HOME - NHOM 6</h2>";
  html += "<p><b>WiFi SSID:</b> " + WiFi.SSID() + "</p>";
  html += "<p><b>IP:</b> " + WiFi.localIP().toString() + "</p>";
  html += "<p><b>MQTT:</b> " + String(mqttClient.connected() ? "Connected" : "Disconnected") + "</p>";
  html += "<p><b>Nhiet do / Do am:</b> " + String(currentTemp, 1) + " &deg;C / " + String(currentHum, 1) + " %</p>";
  html += "<p><b>LED:</b> " + String(lastLedState ? "ON" : "OFF") + "</p>";
  html += "<a class='btn' href='/update'>Cap nhat Firmware (Web OTA)</a>";
  html += "<a class='btn danger' href='/reset-wifi'>Doi WiFi (Config SSID)</a>";
  html += "</div></body></html>";

  webServer.send(200, "text/html", html);
}

void handleResetWiFi() {
  webServer.send(
    200,
    "text/html",
    "<h3>Da xoa cau hinh WiFi! ESP8266 dang khoi dong lai vao che do Config SSID (AP: SmartHome-Nhom6-Setup)...</h3>"
  );
  delay(1000);
  WiFiManager wm;
  wm.resetSettings();
  ESP.restart();
}

void setupOTAAndWebServer() {
  // 1. ArduinoOTA (nap code truc tiep tu Arduino IDE qua WiFi)
  ArduinoOTA.setHostname(OTA_HOSTNAME);
  ArduinoOTA.setPassword(OTA_PASSWORD);

  ArduinoOTA.onStart([]() {
    Serial.println("[OTA] Bat dau cap nhat firmware...");
  });

  ArduinoOTA.onEnd([]() {
    Serial.println("\n[OTA] Cap nhat thanh cong!");
  });

  ArduinoOTA.onProgress([](unsigned int progress, unsigned int total) {
    Serial.printf("[OTA] Tien do: %u%%\r", (progress / (total / 100)));
  });

  ArduinoOTA.onError([](ota_error_t error) {
    Serial.printf("[OTA] Loi [%u]\n", error);
  });

  ArduinoOTA.begin();

  // 2. WebServer + Web OTA (/update)
  webServer.on("/", HTTP_GET, handleRootPage);
  webServer.on("/reset-wifi", HTTP_GET, handleResetWiFi);
  httpUpdater.setup(&webServer, "/update", OTA_USER, OTA_PASSWORD);
  webServer.begin();

  Serial.print("WebServer & Web OTA san sang tai: http://");
  Serial.print(WiFi.localIP());
  Serial.println("/update");
}

// =============================================
// 11. CONNECT MQTT
// =============================================

void connectMQTT() {
  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  if (mqttClient.connected()) {
    return;
  }

  unsigned long now = millis();
  if (mqttAttempted && (now - lastMqttAttempt < MQTT_RECONNECT_INTERVAL)) {
    return;
  }

  mqttAttempted = true;
  lastMqttAttempt = now;

  Serial.println("Connecting MQTT...");

  String clientId = "ESP8266-NHOM6-";
  clientId += String(ESP.getChipId(), HEX);

  if (mqttClient.connect(clientId.c_str())) {
    Serial.println("MQTT CONNECTED!");
    mqttClient.subscribe(TOPIC_LED_SET);
    Serial.print("Subscribed: ");
    Serial.println(TOPIC_LED_SET);
  } else {
    Serial.print("MQTT connection failed: ");
    Serial.println(mqttClient.state());
  }
}

// =============================================
// 12. PROCESS UART DATA
// =============================================

void processUARTData(char* data) {
  float temperature;
  float humidity;
  int led;

  int result = sscanf(data, "%f,%f,%d", &temperature, &humidity, &led);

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

  currentTemp = temperature;
  currentHum = humidity;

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

  publishTelemetry(temperature, humidity, led);

  if (!ledStateInitialized || (bool)led != lastLedState) {
    if (publishLEDState(led)) {
      lastLedState = (bool)led;
      ledStateInitialized = true;
    }
  }

  Serial.println("================================");
}

// =============================================
// 13. READ UART FROM ARDUINO
// =============================================

void readArduinoUART() {
  while (arduinoSerial.available()) {
    char c = arduinoSerial.read();

    if (c == '\n') {
      if (!uartOverflow && uartIndex > 0) {
        uartBuffer[uartIndex] = '\0';
        processUARTData(uartBuffer);
      }
      uartIndex = 0;
      uartOverflow = false;
    } else if (c != '\r') {
      if (!uartOverflow) {
        if (uartIndex < sizeof(uartBuffer) - 1) {
          uartBuffer[uartIndex++] = c;
        } else {
          uartOverflow = true;
        }
      }
    }
  }
}

// =============================================
// 14. SETUP
// =============================================

void setup() {
  Serial.begin(115200);
  arduinoSerial.begin(9600);

  Serial.println();
  Serial.println("================================");
  Serial.println("ESP8266 SMART HOME SYSTEM");
  Serial.println("Config SSID + OTA + MQTT");
  Serial.println("UART RX: D6 | TX: D7 | 9600");
  Serial.println("================================");

  setupWiFiWithConfigPortal();
  setupOTAAndWebServer();

  mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
  mqttClient.setCallback(mqttCallback);
  mqttClient.setBufferSize(256);
}

// =============================================
// 15. MAIN LOOP
// =============================================

void loop() {
  ArduinoOTA.handle();
  webServer.handleClient();

  if (WiFi.status() == WL_CONNECTED) {
    connectMQTT();
    mqttClient.loop();
  }

  readArduinoUART();
  yield();
}
