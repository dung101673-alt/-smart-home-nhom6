#include <ESP8266WiFi.h>
#include <WiFiClientSecure.h>
#include <ESP8266WebServer.h>
#include <ESP8266HTTPUpdateServer.h>
#include <ArduinoOTA.h>
#include <LittleFS.h>
#include <SoftwareSerial.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

// Tao file config.h tu config.example.h truoc khi nap code
#include "config.h"

// ============================================================
// VUON CAY THONG MINH - ESP8266 NODEMCU FIRMWARE
// Dap ung NV2, NV3 (AP 192.168.4.1), NV4 (Doi WiFi tu xa co rollback),
// NV7, NV9 (Lenh bom co cmdId), NV11 (LWT offline), NV12 (Tu ket noi lai),
// NV13 (Cam bien loi) va OTA (ArduinoOTA + Web OTA /update)
// ============================================================

// UART noi Arduino: ESP D6 = RX, ESP D7 = TX
SoftwareSerial arduinoSerial(D6, D7);

#if MQTT_USE_TLS
WiFiClientSecure netClient;
#else
WiFiClient netClient;
#endif

PubSubClient mqtt(netClient);
ESP8266WebServer webServer(80);
ESP8266HTTPUpdateServer httpUpdater;

// Topic MQTT theo chuan btl/<DEVICE_ID>/...
String TOPIC_SENSOR      = String("btl/") + DEVICE_ID + "/sensor";
String TOPIC_PUMP_SET    = String("btl/") + DEVICE_ID + "/pump/set";
String TOPIC_PUMP_STATE  = String("btl/") + DEVICE_ID + "/pump/state";
String TOPIC_WIFI_SET    = String("btl/") + DEVICE_ID + "/wifi/set";
String TOPIC_WIFI_RESULT = String("btl/") + DEVICE_ID + "/wifi/result";
String TOPIC_STATUS      = String("btl/") + DEVICE_ID + "/status";

// Thong so WiFi luu trong LittleFS (/wifi.json)
String savedSsid = "";
String savedPass = "";
bool hasSavedWifi = false;

// Trang thai AP Config Portal (NV3 & NV12)
bool portalActive = false;
unsigned long portalStartedAt = 0;
unsigned long wifiLostAt = 0;
unsigned long lastMqttTry = 0;

const unsigned long WIFI_LOST_BEFORE_AP_MS = 60000;   // R8: Mat WiFi 60s -> mo AP
const unsigned long AP_TIMEOUT_MS          = 300000;  // NV12: Mo AP 5 phut -> restart thu lai mang cu
const unsigned long MQTT_RETRY_MS          = 5000;    // NV12: Thu lai broker moi 5s

// Trang thai doi WiFi tu xa (NV4)
bool pendingWifiResult = false;
String pendingWifiCmdId = "";
bool pendingWifiOk = false;
String pendingWifiError = "";

// Buffer UART
char uartBuf[64];
byte uartIdx = 0;
bool uartOverflow = false;

// ============================================================
// 1. LUU / DOC WIFI TRONG LITTLEFS (/wifi.json)
// ============================================================

bool loadWifiConfig() {
  if (!LittleFS.exists("/wifi.json")) {
    hasSavedWifi = false;
    return false;
  }

  File f = LittleFS.open("/wifi.json", "r");
  if (!f) return false;

  StaticJsonDocument<256> doc;
  DeserializationError err = deserializeJson(doc, f);
  f.close();

  if (err) return false;

  savedSsid = doc["ssid"] | "";
  savedPass = doc["pass"] | "";
  hasSavedWifi = savedSsid.length() > 0;
  return hasSavedWifi;
}

bool saveWifiConfig(const String& ssid, const String& pass) {
  StaticJsonDocument<256> doc;
  doc["ssid"] = ssid;
  doc["pass"] = pass;

  File f = LittleFS.open("/wifi.json", "w");
  if (!f) return false;

  serializeJson(doc, f);
  f.close();

  savedSsid = ssid;
  savedPass = pass;
  hasSavedWifi = true;
  return true;
}

// ============================================================
// 2. KET NOI WIFI & CHE DO AP CONFIG PORTAL (NV3)
// ============================================================

bool connectWifiBlocking(const String& ssid, const String& pass, unsigned long timeoutMs) {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(ssid.c_str(), pass.c_str());

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - start < timeoutMs)) {
    delay(250);
    yield();
  }
  return WiFi.status() == WL_CONNECTED;
}

void handlePortalRoot() {
  String html = "<!DOCTYPE html><html lang='vi'><head><meta charset='UTF-8'>";
  html += "<meta name='viewport' content='width=device-width,initial-scale=1'>";
  html += "<title>Cau hinh WiFi - " + String(DEVICE_ID) + "</title>";
  html += "<style>body{font-family:Arial,sans-serif;max-width:420px;margin:28px auto;padding:16px;background:#f4f7fb;}";
  html += ".card{background:#fff;padding:20px;border-radius:12px;box-shadow:0 2px 10px rgba(0,0,0,.08);}";
  html += "input,button{width:100%;padding:11px;margin:8px 0;border-radius:8px;box-sizing:border-box;}";
  html += "input{border:1px solid #cbd5e1;}button{border:none;background:#16a34a;color:#fff;font-weight:bold;cursor:pointer;}</style>";
  html += "</head><body><div class='card'><h2>Vuon Cay Thong Minh (" + String(DEVICE_ID) + ")</h2>";
  html += "<p>Nhap WiFi 2.4GHz de ket noi Internet:</p>";
  html += "<form method='POST' action='/save'>";
  html += "<input name='ssid' placeholder='Ten WiFi (SSID 2.4GHz)' required>";
  html += "<input name='pass' type='password' placeholder='Mat khau WiFi'>";
  html += "<button type='submit'>Luu & Ket noi</button></form></div></body></html>";
  webServer.send(200, "text/html", html);
}

void handlePortalSave() {
  String ssid = webServer.arg("ssid");
  String pass = webServer.arg("pass");
  ssid.trim();

  if (ssid.length() == 0) {
    webServer.send(400, "text/plain", "Thieu ten WiFi (SSID)");
    return;
  }

  saveWifiConfig(ssid, pass);
  webServer.send(200, "text/html", "<h3>Da luu WiFi! ESP8266 dang khoi dong lai de ket noi...</h3>");
  delay(1200);
  ESP.restart();
}

void handleStaRoot() {
  String html = "<!DOCTYPE html><html lang='vi'><head><meta charset='UTF-8'>";
  html += "<meta name='viewport' content='width=device-width,initial-scale=1'>";
  html += "<title>Smart Garden ESP8266</title>";
  html += "<style>body{font-family:Arial,sans-serif;max-width:460px;margin:28px auto;padding:16px;background:#f4f7fb;}";
  html += ".card{background:#fff;padding:20px;border-radius:12px;box-shadow:0 2px 10px rgba(0,0,0,.08);}";
  html += "a.btn{display:inline-block;margin:8px 8px 0 0;padding:10px 14px;border-radius:8px;text-decoration:none;color:#fff;background:#2563eb;font-weight:bold;}";
  html += "a.red{background:#dc2626;}</style></head><body><div class='card'>";
  html += "<h2>Smart Garden - " + String(DEVICE_ID) + "</h2>";
  html += "<p><b>WiFi:</b> " + WiFi.SSID() + " (" + WiFi.localIP().toString() + ")</p>";
  html += "<p><b>MQTT:</b> " + String(mqtt.connected() ? "Online" : "Offline") + "</p>";
  html += "<a class='btn' href='/update'>Cap nhat Firmware (Web OTA)</a>";
  html += "<a class='btn red' href='/reset-wifi'>Doi WiFi (Mo AP)</a>";
  html += "</div></body></html>";
  webServer.send(200, "text/html", html);
}

void handleResetWifi() {
  webServer.send(200, "text/html", "<h3>Da xoa WiFi! Dang khoi dong lai vao che do AP...</h3>");
  delay(800);
  LittleFS.remove("/wifi.json");
  ESP.restart();
}

void startConfigPortal() {
  if (portalActive) return;

  portalActive = true;
  portalStartedAt = millis();

  mqtt.disconnect();
  WiFi.disconnect(true);
  WiFi.mode(WIFI_AP);

  String apName = String("ESP-") + DEVICE_ID + "-Setup";
  WiFi.softAP(apName.c_str(), "12345678");

  webServer.stop();
  webServer.on("/", HTTP_GET, handlePortalRoot);
  webServer.on("/save", HTTP_POST, handlePortalSave);
  webServer.begin();

  Serial.print("[AP] Mo cong cau hinh: ");
  Serial.print(apName);
  Serial.println(" | http://192.168.4.1");
}

void setupStaWebAndOTA() {
  ArduinoOTA.setHostname((String("garden-") + DEVICE_ID).c_str());
  ArduinoOTA.setPassword(OTA_PASS);
  ArduinoOTA.begin();

  webServer.stop();
  webServer.on("/", HTTP_GET, handleStaRoot);
  webServer.on("/reset-wifi", HTTP_GET, handleResetWifi);
  httpUpdater.setup(&webServer, "/update", OTA_USER, OTA_PASS);
  webServer.begin();
}

// ============================================================
// 3. DOI WIFI TU XA CO ROLLBACK (NV4)
// ============================================================

void handleRemoteWifiChange(const String& cmdId, const String& newSsid, const String& newPass) {
  Serial.print("[WIFI] Thu doi sang SSID moi: ");
  Serial.println(newSsid);

  String oldSsid = savedSsid;
  String oldPass = savedPass;

  mqtt.disconnect();
  WiFi.disconnect();
  delay(200);

  if (connectWifiBlocking(newSsid, newPass, 20000)) {
    saveWifiConfig(newSsid, newPass);
    pendingWifiCmdId = cmdId;
    pendingWifiOk = true;
    pendingWifiError = "";
    pendingWifiResult = true;
    Serial.println("[WIFI] Doi mang thanh cong!");
  } else {
    Serial.println("[WIFI] Mang moi loi -> quay ve mang cu...");
    connectWifiBlocking(oldSsid, oldPass, 20000);
    pendingWifiCmdId = cmdId;
    pendingWifiOk = false;
    pendingWifiError = "Khong ket noi duoc WiFi moi";
    pendingWifiResult = true;
  }
}

// ============================================================
// 4. MQTT CALLBACK & KET NOI BROKER TLS + LWT (NV9, NV11, NV12)
// ============================================================

void mqttCallback(char* topic, byte* payload, unsigned int length) {
  StaticJsonDocument<256> doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) {
    Serial.println("[MQTT] JSON parse error");
    return;
  }

  String t = String(topic);

  // NV9: Lenh bat/tat may bom -> gui P,<cmdId>,<state> sang Arduino
  if (t == TOPIC_PUMP_SET) {
    const char* cmdId = doc["cmdId"] | "web";
    int state = doc["state"] | 0;
    arduinoSerial.print("P,");
    arduinoSerial.print(cmdId);
    arduinoSerial.print(",");
    arduinoSerial.println(state ? 1 : 0);
    Serial.printf("[UART TX] P,%s,%d\n", cmdId, state ? 1 : 0);
    return;
  }

  // NV4: Lenh doi WiFi tu xa
  if (t == TOPIC_WIFI_SET) {
    String cmdId = doc["cmdId"] | "";
    String newSsid = doc["ssid"] | "";
    String newPass = doc["pass"] | "";
    if (cmdId.length() > 0 && newSsid.length() > 0) {
      handleRemoteWifiChange(cmdId, newSsid, newPass);
    }
  }
}

void ensureMqtt() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (mqtt.connected()) return;

  unsigned long now = millis();
  if (now - lastMqttTry < MQTT_RETRY_MS) return;
  lastMqttTry = now;

  String clientId = String("garden-esp-") + DEVICE_ID + "-" + String(ESP.getChipId(), HEX);
  Serial.print("[MQTT] Connecting to ");
  Serial.println(MQTT_HOST);

  // NV11: Dang ky Last Will (offline, retained = true)
  bool ok = mqtt.connect(
    clientId.c_str(),
    MQTT_USER,
    MQTT_PASS,
    TOPIC_STATUS.c_str(),
    1,
    true,
    "offline"
  );

  if (ok) {
    Serial.println("[MQTT] CONNECTED!");

    // NV11: Publish trang thai online (retained = true)
    mqtt.publish(TOPIC_STATUS.c_str(), "online", true);

    // NV12: Dang ky lai ngay cac topic lenh sau moi lan connect
    mqtt.subscribe(TOPIC_PUMP_SET.c_str());
    mqtt.subscribe(TOPIC_WIFI_SET.c_str());

    // Neu vua doi WiFi tu xa xong, gui ket qua ve Backend
    if (pendingWifiResult) {
      StaticJsonDocument<192> res;
      res["cmdId"] = pendingWifiCmdId;
      res["ok"] = pendingWifiOk;
      if (!pendingWifiOk) res["error"] = pendingWifiError;
      char buf[192];
      serializeJson(res, buf);
      mqtt.publish(TOPIC_WIFI_RESULT.c_str(), buf, false);
      pendingWifiResult = false;
    }

    // NV12: Hoi Arduino dong bo lai trang thai may bom
    arduinoSerial.println("Q");
  } else {
    Serial.print("[MQTT] Failed, rc=");
    Serial.println(mqtt.state());
  }
}

// ============================================================
// 5. DOC UART TU ARDUINO VA PUBLISH MQTT (NV7, NV9, NV13)
// ============================================================

void processUartLine(char* line) {
  if (!mqtt.connected()) return;

  // Ban tin cam bien: S,62.5 hoac S,E
  if (line[0] == 'S' && line[1] == ',') {
    StaticJsonDocument<128> doc;
    if (strcmp(line + 2, "E") == 0) {
      doc["soil"] = nullptr;
      doc["error"] = true;
    } else {
      float soil = atof(line + 2);
      if (soil < 0.0f || soil > 100.0f) return;
      doc["soil"] = soil;
      doc["error"] = false;
    }
    char out[128];
    serializeJson(doc, out);
    mqtt.publish(TOPIC_SENSOR.c_str(), out, false);
    Serial.print("[MQTT TX] sensor: ");
    Serial.println(out);
    return;
  }

  // Ban tin phan hoi trang thai bom: A,<cmdId>,<0|1>
  if (line[0] == 'A' && line[1] == ',') {
    char* comma = strchr(line + 2, ',');
    if (comma == NULL) return;
    *comma = '\0';
    const char* cmdId = line + 2;
    int state = atoi(comma + 1);

    StaticJsonDocument<128> doc;
    doc["cmdId"] = cmdId;
    doc["state"] = state ? 1 : 0;
    char out[128];
    serializeJson(doc, out);
    mqtt.publish(TOPIC_PUMP_STATE.c_str(), out, false);
    Serial.print("[MQTT TX] pump/state: ");
    Serial.println(out);
  }
}

void readUart() {
  while (arduinoSerial.available()) {
    char c = arduinoSerial.read();
    if (c == '\n') {
      if (!uartOverflow && uartIdx > 0) {
        uartBuf[uartIdx] = '\0';
        processUartLine(uartBuf);
      }
      uartIdx = 0;
      uartOverflow = false;
    } else if (c != '\r') {
      if (!uartOverflow) {
        if (uartIdx < sizeof(uartBuf) - 1) {
          uartBuf[uartIdx++] = c;
        } else {
          uartOverflow = true;
        }
      }
    }
  }
}

// ============================================================
// 6. SETUP & LOOP
// ============================================================

void setup() {
  Serial.begin(115200);
  arduinoSerial.begin(9600);
  LittleFS.begin();

#if MQTT_USE_TLS
  netClient.setInsecure(); // Chap nhan chung chi TLS cua HiveMQ Cloud
#endif

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(mqttCallback);
  mqtt.setKeepAlive(15);   // Keepalive 15s -> Broker phat LWT sau ~22s mat mang
  mqtt.setBufferSize(512);

  if (loadWifiConfig() && connectWifiBlocking(savedSsid, savedPass, 15000)) {
    Serial.print("[WIFI] Connected! IP: ");
    Serial.println(WiFi.localIP());
    setupStaWebAndOTA();
  } else {
    startConfigPortal();
  }
}

void loop() {
  // Khi dang mo AP Config Portal (NV3 & NV12)
  if (portalActive) {
    webServer.handleClient();
    if (hasSavedWifi && (millis() - portalStartedAt >= AP_TIMEOUT_MS)) {
      Serial.println("[AP] Het 5 phut -> khoi dong lai thu mang cu");
      ESP.restart();
    }
    yield();
    return;
  }

  // Kiem tra mat WiFi lien tuc 60s -> mo AP (NV12)
  if (WiFi.status() != WL_CONNECTED) {
    if (wifiLostAt == 0) {
      wifiLostAt = millis();
    } else if (millis() - wifiLostAt >= WIFI_LOST_BEFORE_AP_MS) {
      startConfigPortal();
      return;
    }
  } else {
    wifiLostAt = 0;
    ArduinoOTA.handle();
    webServer.handleClient();
    ensureMqtt();
    mqtt.loop();
  }

  readUart();
  yield();
}
