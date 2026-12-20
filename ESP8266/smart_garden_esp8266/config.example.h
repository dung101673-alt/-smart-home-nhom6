#ifndef CONFIG_H
#define CONFIG_H

// Ma thiet bi khai bao tren Web (NV1) - phai khop 100%
#define DEVICE_ID "garden01"

// Cau hinh MQTT Broker (HiveMQ Cloud TLS cong 8883 hoac EMQX 1883)
#define MQTT_HOST "YOUR_HIVEMQ_CLUSTER.s1.eu.hivemq.cloud"
#define MQTT_PORT 8883
#define MQTT_USE_TLS true
#define MQTT_USER "your_mqtt_username"
#define MQTT_PASS "your_mqtt_password"

// Mat khau OTA (ArduinoOTA & Web OTA /update)
#define OTA_USER "admin"
#define OTA_PASS "gardenota"

#endif
