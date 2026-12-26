#include <SoftwareSerial.h>

// ============================================================
// VUON CAY THONG MINH - ARDUINO UNO FIRMWARE
// Giao thuc UART (9600 baud) theo chuan 13 nghiep vu:
//   Len (Arduino -> ESP):
//     S,<soil_percent>   (vi du: S,62.5) hoac S,E (cam bien loi)
//     A,<cmdId>,<0|1>    (phan hoi trang thai thuc cua may bom)
//   Xuong (ESP -> Arduino):
//     P,<cmdId>,<0|1>    (lenh bat/tat may bom - Relay Kenh 1)
//     Q                  (hoi dong bo trang thai may bom -> A,sync,<0|1>)
// ============================================================

// 1. KHAI BAO CHAN PHAN CUNG
#define SOIL_PIN        A0   // Cam bien do am dat (chan AO)
#define RELAY_PUMP_PIN  7    // Module Relay 2 Kenh - IN1 (May bom nuoc mini)
#define RELAY_AUX_PIN   8    // Module Relay 2 Kenh - IN2 (Du phong)

// Da so Module Relay 2 Kenh 5V la Active-LOW (LOW = BAT, HIGH = TAT).
// Neu Relay cua ban la Active-HIGH, doi thanh false.
#define RELAY_ACTIVE_LOW false

// Hieu chuan gia tri Analog cam bien do am dat (0..1023):
// Dat kho hoan toan ~ 1000, ngam nuoc ~ 300 (co the tinh chinh theo cam bien thuc te)
const int SOIL_DRY_VALUE = 1000;
const int SOIL_WET_VALUE = 300;

// Nguong phat hien dut day / chap cam bien (NV13)
const int SOIL_RAW_MIN_VALID = 5;
const int SOIL_RAW_MAX_VALID = 1018;

// UART: Arduino D10 = RX (noi ESP D7 TX), Arduino D11 = TX (qua cau phan ap -> ESP D6 RX)
SoftwareSerial espSerial(10, 11);

// 2. MOC THOI GIAN & BIEN HE THONG
const unsigned long SENSOR_INTERVAL_MS = 5000;   // R1: Chu ky do 5 giay
const unsigned long MAX_PUMP_RUN_MS    = 60000;  // Bao ve an toan: tu tat bom sau 60s chay lien tuc

unsigned long lastSensorMillis = 0;
unsigned long pumpStartedAt = 0;
bool pumpState = false;

char cmdBuffer[48];
byte cmdIndex = 0;
bool cmdOverflow = false;

// ============================================================
// 3. DIEU KHIEN RELAY & DOC TRANG THAI THUC
// ============================================================

void applyPumpHardware(bool turnOn) {
  if (RELAY_ACTIVE_LOW) {
    digitalWrite(RELAY_PUMP_PIN, turnOn ? LOW : HIGH);
  } else {
    digitalWrite(RELAY_PUMP_PIN, turnOn ? HIGH : LOW);
  }
  pumpState = turnOn;
  if (turnOn) {
    pumpStartedAt = millis();
  }
}

bool readActualPumpState() {
  int level = digitalRead(RELAY_PUMP_PIN);
  return RELAY_ACTIVE_LOW ? (level == LOW) : (level == HIGH);
}

void sendPumpAck(const char* cmdId) {
  bool actual = readActualPumpState();
  espSerial.print("A,");
  espSerial.print(cmdId);
  espSerial.print(",");
  espSerial.println(actual ? 1 : 0);

  Serial.print("[UART TX] A,");
  Serial.print(cmdId);
  Serial.print(",");
  Serial.println(actual ? 1 : 0);
}

// ============================================================
// 4. DOC CAM BIEN DO AM DAT (NV7 & NV13)
// ============================================================

void readAndSendSoilMoisture() {
  unsigned long now = millis();
  if (now - lastSensorMillis < SENSOR_INTERVAL_MS) {
    return;
  }
  lastSensorMillis = now;

  // Doc trung binh 5 lan de giam nhieu Analog
  long sum = 0;
  for (int i = 0; i < 5; i++) {
    sum += analogRead(SOIL_PIN);
    delay(5);
  }
  int raw = (int)(sum / 5);

  // Kiem tra loi cam bien (dut day / chap mach -> gui S,E)
  if (raw < SOIL_RAW_MIN_VALID || raw > SOIL_RAW_MAX_VALID) {
    espSerial.println("S,E");
    Serial.print("[SENSOR ERROR] raw=");
    Serial.println(raw);
    return;
  }

  // Quy doi raw sang phan tram do am dat (0.0% .. 100.0%)
  float percent = ((float)(SOIL_DRY_VALUE - raw) * 100.0f) / (float)(SOIL_DRY_VALUE - SOIL_WET_VALUE);
  if (percent < 0.0f) percent = 0.0f;
  if (percent > 100.0f) percent = 100.0f;

  espSerial.print("S,");
  espSerial.println(percent, 1);

  Serial.print("[UART TX] S,");
  Serial.print(percent, 1);
  Serial.print(" (raw=");
  Serial.print(raw);
  Serial.println(")");
}

// ============================================================
// 5. BAO VE AN TOAN TU NGAT BOM SAU 60 GIAY
// ============================================================

void checkPumpSafety() {
  if (pumpState && (millis() - pumpStartedAt >= MAX_PUMP_RUN_MS)) {
    Serial.println("[SAFETY] Pump ran > 60s -> Auto OFF");
    applyPumpHardware(false);
    sendPumpAck("auto");
  }
}

// ============================================================
// 6. XU LY LENH UART TU ESP8266 (NV9 & NV12)
// ============================================================

void processCommand(char* line) {
  Serial.print("[UART RX] ");
  Serial.println(line);

  // Lenh hoi dong bo trang thai: Q
  if (strcmp(line, "Q") == 0) {
    sendPumpAck("sync");
    return;
  }

  // Lenh dieu khien may bom: P,<cmdId>,<0|1>
  if (line[0] == 'P' && line[1] == ',') {
    char* firstComma = strchr(line + 2, ',');
    if (firstComma == NULL) {
      Serial.println("[ERR] Invalid P command format");
      return;
    }

    *firstComma = '\0';
    const char* cmdId = line + 2;
    const char* stateStr = firstComma + 1;

    if (strlen(cmdId) == 0) {
      Serial.println("[ERR] Empty cmdId");
      return;
    }

    if (strcmp(stateStr, "1") == 0) {
      applyPumpHardware(true);
      sendPumpAck(cmdId);
    } else if (strcmp(stateStr, "0") == 0) {
      applyPumpHardware(false);
      sendPumpAck(cmdId);
    } else {
      Serial.println("[ERR] Invalid pump state");
    }
    return;
  }

  Serial.print("[WARN] Unknown command: ");
  Serial.println(line);
}

void receiveUART() {
  while (espSerial.available()) {
    char c = espSerial.read();

    if (c == '\n') {
      if (!cmdOverflow && cmdIndex > 0) {
        cmdBuffer[cmdIndex] = '\0';
        processCommand(cmdBuffer);
      }
      cmdIndex = 0;
      cmdOverflow = false;
    } else if (c != '\r') {
      if (!cmdOverflow) {
        if (cmdIndex < sizeof(cmdBuffer) - 1) {
          cmdBuffer[cmdIndex++] = c;
        } else {
          cmdOverflow = true;
        }
      }
    }
  }
}

// ============================================================
// 7. SETUP & LOOP
// ============================================================

void setup() {
  Serial.begin(9600);
  espSerial.begin(9600);

  pinMode(RELAY_PUMP_PIN, OUTPUT);
  pinMode(RELAY_AUX_PIN, OUTPUT);

  // Mac dinh TAT ca 2 kenh Relay khi khoi dong de an toan
  applyPumpHardware(false);
  digitalWrite(RELAY_AUX_PIN, RELAY_ACTIVE_LOW ? HIGH : LOW);

  delay(300);

  // NV2: Bao trang thai bom ban dau sang ESP8266
  sendPumpAck("sync");

  Serial.println("========================================");
  Serial.println("SMART GARDEN - ARDUINO UNO READY");
  Serial.println("Soil: A0 | Pump Relay: D7 | UART: D10/D11");
  Serial.println("========================================");
}

void loop() {
  receiveUART();
  readAndSendSoilMoisture();
  checkPumpSafety();
}
