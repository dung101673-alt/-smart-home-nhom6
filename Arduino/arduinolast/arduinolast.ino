
#include <SoftwareSerial.h>
#include <DHT.h>

// =====================================
// 1. KHAI BAO CHAN
// =====================================

#define DHT_PIN 2
#define DHT_TYPE DHT11

#define LED_PIN 8

// UART:
// Arduino D10 = RX
// Arduino D11 = TX
SoftwareSerial espSerial(10, 11);

DHT dht(DHT_PIN, DHT_TYPE);

// =====================================
// 2. BIEN HE THONG
// =====================================

unsigned long previousSensorTime = 0;
const unsigned long SENSOR_INTERVAL = 2000;

bool ledState = false;
float lastTemperature = 0.0;
float lastHumidity = 0.0;
bool hasSensorData = false;

char commandBuffer[32];
byte commandIndex = 0;
bool commandOverflow = false;

void sendUARTPacket(float temperature, float humidity, bool led) {
  espSerial.print(temperature, 1);
  espSerial.print(",");
  espSerial.print(humidity, 1);
  espSerial.print(",");
  espSerial.println(led ? 1 : 0);
}

// =====================================
// 3. GUI DU LIEU CAM BIEN SANG ESP8266
// =====================================

void sendSensorData() {

  unsigned long currentMillis = millis();

  if (currentMillis - previousSensorTime >= SENSOR_INTERVAL) {

    previousSensorTime = currentMillis;

    float temperature = dht.readTemperature();
    float humidity = dht.readHumidity();

    // Kiem tra loi cam bien
    if (isnan(temperature) || isnan(humidity)) {

      Serial.println("DHT11 read failed!");

      return;
    }

    // Dinh dang UART:
    // temperature,humidity,ledState
    lastTemperature = temperature;
    lastHumidity = humidity;
    hasSensorData = true;

    sendUARTPacket(temperature, humidity, ledState);

    // Hien thi tren Serial Monitor Arduino
    Serial.println("========== SENSOR DATA ==========");

    Serial.print("Temperature: ");
    Serial.print(temperature, 1);
    Serial.println(" C");

    Serial.print("Humidity: ");
    Serial.print(humidity, 1);
    Serial.println(" %");

    Serial.print("LED: ");
    Serial.println(ledState ? "ON" : "OFF");

    Serial.println("UART: SENT");
    Serial.println("=================================");
  }
}

// =====================================
// 4. XU LY LENH DIEU KHIEN LED
// =====================================

void processCommand(char *command) {

  // Lenh bat LED
  if (strcmp(command, "1") == 0 ||
      strcmp(command, "LED_ON") == 0) {

    ledState = true;
    digitalWrite(LED_PIN, HIGH);

    if (hasSensorData) {
      sendUARTPacket(lastTemperature, lastHumidity, ledState);
    }

    Serial.println("LED ON");

  }

  // Lenh tat LED
  else if (strcmp(command, "0") == 0 ||
           strcmp(command, "LED_OFF") == 0) {

    ledState = false;
    digitalWrite(LED_PIN, LOW);

    if (hasSensorData) {
      sendUARTPacket(lastTemperature, lastHumidity, ledState);
    }

    Serial.println("LED OFF");

  }

  else {

    Serial.print("Unknown command: ");
    Serial.println(command);

  }
}

// =====================================
// 5. NHAN LENH TU ESP8266 QUA UART
// =====================================

void receiveCommand() {

  while (espSerial.available()) {

    char c = espSerial.read();

    if (c == '\n') {

      if (!commandOverflow && commandIndex > 0) {
        commandBuffer[commandIndex] = '\0';
        processCommand(commandBuffer);
      }

      commandIndex = 0;
      commandOverflow = false;
    }

    else if (c != '\r') {

      if (!commandOverflow) {
        if (commandIndex < sizeof(commandBuffer) - 1) {
          commandBuffer[commandIndex++] = c;
        } else {
          // Bo qua den het dong neu lenh qua dai
          commandOverflow = true;
        }
      }
    }
  }
}

// =====================================
// 6. SETUP
// =====================================

void setup() {

  Serial.begin(9600);

  espSerial.begin(9600);

  dht.begin();

  pinMode(LED_PIN, OUTPUT);

  digitalWrite(LED_PIN, LOW);

  Serial.println();
  Serial.println("=================================");
  Serial.println("ARDUINO UNO IOT SYSTEM STARTED");
  Serial.println("DHT11: D2");
  Serial.println("LED: D8");
  Serial.println("UART RX: D10");
  Serial.println("UART TX: D11");
  Serial.println("UART BAUD: 9600");
  Serial.println("=================================");
}

// =====================================
// 7. LOOP
// =====================================

void loop() {

  // Nhan lenh dieu khien LED
  receiveCommand();

  // Doc DHT11 va gui du lieu
  sendSensorData();

}
