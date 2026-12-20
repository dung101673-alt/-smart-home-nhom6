# 🌱 Vườn Cây Thông Minh (Smart Garden IoT)

Dự án Bài tập lớn IoT bám sát đầy đủ **13 nghiệp vụ (NV1–NV13)** theo đặc tả giảng viên (`G1–G5`, `R1–R10`):
- **Phần cứng:** Arduino UNO + ESP8266 NodeMCU + Cảm biến độ ẩm đất (`A0`) + Module Relay 2 kênh 5V (`D7`, `D8`) + Máy bơm nước mini + Nguồn riêng cho máy bơm.
- **Truyền thông:** UART (`9600 baud`, chuẩn `S / P / A / Q`) ↔ MQTT TLS (`HiveMQ Cloud`, cổng `8883`, có Last Will `offline`).
- **Backend & DB:** Python Flask + Flask-SocketIO (WebSocket Broadcast) + PostgreSQL 5 bảng (`users`, `devices`, `readings`, `pump_commands`, `wifi_requests`).
- **Tính năng nâng cao:** Đăng nhập & phân quyền (`admin` / `user`), Timeout lệnh bơm 5s, Cảnh báo mất dữ liệu 30s, Đổi WiFi từ xa có rollback (NV4), Config AP `192.168.4.1` (NV3), và OTA (`ArduinoOTA` + Web OTA `/update`).

---

## 1. Cấu trúc thư mục

```text
SmartGarden/
├── Arduino/smart_garden_arduino/smart_garden_arduino.ino
├── ESP8266/smart_garden_esp8266/
│   ├── smart_garden_esp8266.ino
│   └── config.example.h          # Copy thanh config.h truoc khi nap
├── Backend/
│   ├── app.py                    # Flask REST API + Auth + Socket.IO
│   ├── database.py               # PostgreSQL Connection Pool + 5 bang
│   ├── mqtt_handler.py           # MQTT TLS + Timeout 5s/90s + Monitor 30s
│   ├── schema.sql                # Cau truc 5 bang PostgreSQL
│   ├── requirements.txt
│   ├── .python-version           # 3.12.8 cho Render
│   └── .env.example              # Copy thanh .env khi chay local
├── Frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
└── render.yaml                   # Cau hinh deploy Render.com
```

---

## 2. Đấu nối phần cứng

1. **Cảm biến độ ẩm đất:** `VCC` → `5V`, `GND` → `GND`, `AO` → **`A0`** (Arduino).
2. **Module Relay 2 Kênh 5V (Active-LOW):** `VCC` → `5V`, `GND` → `GND`, `IN1` → **`D7`** (Máy bơm), `IN2` → **`D8`** (Dự phòng).
3. **Nguồn riêng máy bơm (cách ly hoàn toàn Arduino):**
   - Cực `+` nguồn bơm → **`COM1`** (Relay Kênh 1).
   - **`NO1`** (Relay Kênh 1) → Cực `+` máy bơm mini.
   - Cực `-` máy bơm mini → Cực `-` nguồn bơm.
4. **UART Arduino ↔ ESP8266:**
   - `Arduino D11 (TX)` → qua cầu phân áp `5V → 3.3V` → `ESP8266 D6 (RX)`.
   - `Arduino D10 (RX)` → `ESP8266 D7 (TX)`.
   - `Arduino GND` ↔ `ESP8266 GND`.

---

## 3. Hướng dẫn nạp Firmware

1. **Arduino UNO:** Mở `Arduino/smart_garden_arduino/smart_garden_arduino.ino` bằng Arduino IDE và nạp trực tiếp.
2. **ESP8266:**
   - Cài 2 thư viện trong Library Manager: **`PubSubClient`** (Nick O'Leary) và **`ArduinoJson`** (Benoit Blanchon, bản 6.x).
   - Copy `config.example.h` thành **`config.h`** và điền thông tin **HiveMQ Cloud** (host, port `8883`, username, password).
   - Nạp `ESP8266/smart_garden_esp8266/smart_garden_esp8266.ino`.
   - Lần đầu cấp nguồn, dùng điện thoại bắt WiFi **`ESP-garden01-Setup`** (pass `12345678`) → mở **`http://192.168.4.1`** → nhập WiFi 2.4GHz của bạn.

---

## 4. Chạy Backend Local & Deploy Render

### Chạy Local:
```powershell
cd D:\IOT\SmartGarden\Backend
copy .env.example .env
# Sua .env: dien DATABASE_URL (Supabase/Neon) va thong tin HiveMQ Cloud
pip install -r requirements.txt
python app.py
```
Mở trình duyệt tại `http://127.0.0.1:5000` — đăng nhập mặc định: **`admin`** / **`admin123`**.

### Deploy lên Render.com:
- Tạo Web Service nối với repo GitHub, chọn **Root Directory** = `Backend`, **Build Command** = `pip install -r requirements.txt`, **Start Command** = `gunicorn --worker-class gthread --workers 1 --threads 8 --bind 0.0.0.0:$PORT app:app`.
- Thêm các biến môi trường trong `.env.example` (`DATABASE_URL`, `SECRET_KEY`, `MQTT_HOST`, `MQTT_PORT=8883`, `MQTT_USE_TLS=true`, `MQTT_USERNAME`, `MQTT_PASSWORD`).
