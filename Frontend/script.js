// ========================================
// CẤU HÌNH MQTT OVER WEBSOCKET (SSL)
// Chạy trực tiếp trên GitHub Pages (HTTPS)
// ========================================

const MQTT_BROKER_URL = "wss://broker.emqx.io:8084/mqtt";
const TOPIC_TELEMETRY = "iot/nhom6-a73d9c45e1/telemetry";
const TOPIC_LED_SET = "iot/nhom6-a73d9c45e1/led/set";
const TOPIC_LED_STATE = "iot/nhom6-a73d9c45e1/led/state";

const STORAGE_KEY = "smart_home_nhom6_history";
const MAX_HISTORY = 50;
const MAX_TABLE_ROWS = 20;
const MAX_CHART_POINTS = 30;

const $ = (id) => document.getElementById(id);

let mqttClient = null;
let sensorChart = null;
let isControllingLED = false;
let historyRecords = loadStoredHistory();
let nextRecordId = historyRecords.length > 0 ? historyRecords[0].id + 1 : 1;

// ========================================
// 1. TRẠNG THÁI KẾT NỐI MQTT
// ========================================

function updateConnectionStatus(state) {
    // state: "online" | "connecting" | "offline"
    const dotClass =
        state === "online"
            ? "status-dot online"
            : state === "offline"
                ? "status-dot offline"
                : "status-dot";

    const badgeText =
        state === "online"
            ? "MQTT Online"
            : state === "offline"
                ? "MQTT Offline"
                : "Đang kết nối...";

    const sidebarText =
        state === "online"
            ? "Đã kết nối"
            : state === "offline"
                ? "Mất kết nối"
                : "Đang kết nối...";

    $("sidebarDot").className = dotClass;
    $("connectionBadge").innerHTML = `
        <span class="${dotClass}"></span>
        ${badgeText}
    `;
    $("sidebarStatus").textContent = sidebarText;
}

// ========================================
// 2. KẾT NỐI MQTT BROKER (EMQX WSS)
// ========================================

function connectMQTT() {
    if (typeof mqtt === "undefined") {
        console.error("Không tải được thư viện mqtt.js");
        updateConnectionStatus("offline");
        $("lastUpdate").textContent = "Lỗi tải thư viện MQTT";
        return;
    }

    const clientId = "smart-home-web-nhom6-" + Math.random().toString(16).slice(2, 10);

    updateConnectionStatus("connecting");

    mqttClient = mqtt.connect(MQTT_BROKER_URL, {
        clientId,
        clean: true,
        connectTimeout: 8000,
        reconnectPeriod: 3000
    });

    mqttClient.on("connect", () => {
        console.log("MQTT WebSocket connected:", clientId);
        updateConnectionStatus("online");

        mqttClient.subscribe([TOPIC_TELEMETRY, TOPIC_LED_STATE], { qos: 0 }, (err) => {
            if (err) {
                console.error("MQTT subscribe error:", err);
            } else {
                console.log("Subscribed:", TOPIC_TELEMETRY, TOPIC_LED_STATE);
            }
        });
    });

    mqttClient.on("reconnect", () => {
        updateConnectionStatus("connecting");
    });

    mqttClient.on("offline", () => {
        updateConnectionStatus("offline");
    });

    mqttClient.on("close", () => {
        updateConnectionStatus("offline");
    });

    mqttClient.on("error", (err) => {
        console.error("MQTT ERROR:", err);
        updateConnectionStatus("offline");
    });

    mqttClient.on("message", (topic, payloadBuffer) => {
        const payload = payloadBuffer.toString("utf-8").trim();

        if (topic === TOPIC_TELEMETRY) {
            handleTelemetryMessage(payload);
        } else if (topic === TOPIC_LED_STATE) {
            handleLedStateMessage(payload);
        }
    });
}

// ========================================
// 3. XỬ LÝ DỮ LIỆU CẢM BIẾN & LED TỪ MQTT
// ========================================

function handleTelemetryMessage(payload) {
    try {
        const data = JSON.parse(payload);

        if (data.uart !== true) {
            return;
        }

        const temperature = Number(data.temperature);
        const humidity = Number(data.humidity);

        if (
            Number.isNaN(temperature) ||
            Number.isNaN(humidity) ||
            temperature < -40 ||
            temperature > 125 ||
            humidity < 0 ||
            humidity > 100
        ) {
            return;
        }

        const ledIsOn = parseLedValue(data.led);
        const nowIso = new Date().toISOString();

        const record = {
            id: nextRecordId++,
            temperature,
            humidity,
            led: ledIsOn,
            received_at: nowIso
        };

        renderLatestSensor(record);

        historyRecords.unshift(record);
        if (historyRecords.length > MAX_HISTORY) {
            historyRecords.length = MAX_HISTORY;
        }

        saveStoredHistory();
        renderHistoryTable();
        renderChart();
    } catch (error) {
        console.error("TELEMETRY PARSE ERROR:", error);
    }
}

function handleLedStateMessage(payload) {
    const ledIsOn = parseLedValue(payload);
    renderLedStatus(ledIsOn);
    $("controlMessage").textContent = ledIsOn
        ? "Đã xác nhận từ thiết bị: Đèn đang BẬT."
        : "Đã xác nhận từ thiết bị: Đèn đang TẮT.";
}

function renderLatestSensor(record) {
    $("temperature").textContent = Number(record.temperature).toFixed(1);
    $("humidity").textContent = Number(record.humidity).toFixed(1);
    renderLedStatus(record.led);
    $("lastUpdate").textContent = "Cập nhật: " + formatDate(record.received_at);
}

function renderLedStatus(ledIsOn) {
    $("ledStatus").textContent = ledIsOn ? "ON" : "OFF";
    $("ledStatus").style.color = ledIsOn ? "#16a34a" : "#dc2626";
    $("ledDescription").textContent = ledIsOn ? "Đèn đang bật" : "Đèn đang tắt";
}

// ========================================
// 4. ĐIỀU KHIỂN LED QUA MQTT
// ========================================

function controlLED(state) {
    if (isControllingLED) return;

    const message = $("controlMessage");

    if (!mqttClient || !mqttClient.connected) {
        message.textContent = "Chưa kết nối được MQTT Broker. Vui lòng đợi kết nối lại.";
        return;
    }

    isControllingLED = true;

    const onButton = $("turnOnBtn");
    const offButton = $("turnOffBtn");
    onButton.disabled = true;
    offButton.disabled = true;

    const payload = state === "ON" ? "1" : "0";
    message.textContent = "Đang gửi lệnh đến ESP8266...";

    mqttClient.publish(TOPIC_LED_SET, payload, { qos: 0 }, (err) => {
        if (err) {
            console.error("LED PUBLISH ERROR:", err);
            message.textContent = "Lỗi gửi lệnh MQTT: " + err.message;
        } else {
            message.textContent = `Đã gửi lệnh ${state} đến ESP8266. Đang chờ thiết bị xác nhận...`;
        }

        setTimeout(() => {
            isControllingLED = false;
            onButton.disabled = false;
            offButton.disabled = false;
        }, 400);
    });
}

$("turnOnBtn").addEventListener("click", () => controlLED("ON"));
$("turnOffBtn").addEventListener("click", () => controlLED("OFF"));

// ========================================
// 5. LỊCH SỬ DỮ LIỆU (LOCAL STORAGE)
// ========================================

function loadStoredHistory() {
    try {
        const raw = localStorage.getItem(STORAGE_KEY);
        if (!raw) return [];
        const parsed = JSON.parse(raw);
        return Array.isArray(parsed) ? parsed.slice(0, MAX_HISTORY) : [];
    } catch {
        return [];
    }
}

function saveStoredHistory() {
    try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(historyRecords));
    } catch (error) {
        console.warn("Không thể lưu localStorage:", error);
    }
}

function renderHistoryTable() {
    const table = $("historyTable");
    const rows = historyRecords.slice(0, MAX_TABLE_ROWS);

    if (rows.length === 0) {
        table.innerHTML = `
            <tr>
                <td colspan="5" class="empty-message">
                    Đang chờ dữ liệu cảm biến từ ESP8266...
                </td>
            </tr>
        `;
        return;
    }

    table.innerHTML = rows.map((item) => {
        const ledIsOn = parseLedValue(item.led);

        return `
            <tr>
                <td>${escapeHTML(item.id)}</td>
                <td>${Number(item.temperature).toFixed(1)} °C</td>
                <td>${Number(item.humidity).toFixed(1)} %</td>
                <td class="${ledIsOn ? "led-on" : "led-off"}">
                    ${ledIsOn ? "ON" : "OFF"}
                </td>
                <td>${formatDate(item.received_at)}</td>
            </tr>
        `;
    }).join("");
}

$("clearHistory").addEventListener("click", () => {
    historyRecords = [];
    nextRecordId = 1;
    saveStoredHistory();
    renderHistoryTable();
    renderChart();
});

// ========================================
// 6. BIỂU ĐỒ CẢM BIẾN
// ========================================

function initializeChart() {
    const ctx = $("sensorChart").getContext("2d");

    sensorChart = new Chart(ctx, {
        type: "line",
        data: {
            labels: [],
            datasets: [
                {
                    label: "Nhiệt độ (°C)",
                    data: [],
                    borderColor: "#f97316",
                    backgroundColor: "rgba(249,115,22,0.10)",
                    borderWidth: 2,
                    tension: 0.35,
                    fill: true
                },
                {
                    label: "Độ ẩm (%)",
                    data: [],
                    borderColor: "#2563eb",
                    backgroundColor: "rgba(37,99,235,0.08)",
                    borderWidth: 2,
                    tension: 0.35,
                    fill: true
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: {
                intersect: false,
                mode: "index"
            },
            plugins: {
                legend: {
                    position: "top"
                }
            },
            scales: {
                y: {
                    beginAtZero: false
                }
            }
        }
    });
}

function renderChart() {
    if (!sensorChart) return;

    const points = historyRecords.slice(0, MAX_CHART_POINTS).reverse();

    sensorChart.data.labels = points.map((item) => {
        const date = new Date(item.received_at);
        return date.toLocaleTimeString("vi-VN");
    });

    sensorChart.data.datasets[0].data = points.map((item) => Number(item.temperature));
    sensorChart.data.datasets[1].data = points.map((item) => Number(item.humidity));

    sensorChart.update("none");
}

// ========================================
// 7. HÀM HỖ TRỢ & ĐIỀU HƯỚNG
// ========================================

function parseLedValue(value) {
    if (typeof value === "boolean") return value;
    if (typeof value === "number") return value === 1;
    if (typeof value === "string") {
        const normalized = value.trim().toLowerCase();
        return normalized === "1" || normalized === "on" || normalized === "true";
    }
    return false;
}

function formatDate(value) {
    if (!value) return "--";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "--";
    return date.toLocaleString("vi-VN");
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[character]);
}

function setupNavigation() {
    const navItems = document.querySelectorAll(".nav-item");
    navItems.forEach((item) => {
        item.addEventListener("click", () => {
            navItems.forEach((el) => el.classList.remove("active"));
            item.classList.add("active");
        });
    });
}

// ========================================
// 8. KHỞI ĐỘNG WEBSITE
// ========================================

function initializeDashboard() {
    setupNavigation();
    initializeChart();

    if (historyRecords.length > 0) {
        renderLatestSensor(historyRecords[0]);
    }
    renderHistoryTable();
    renderChart();

    connectMQTT();
}

document.addEventListener("DOMContentLoaded", initializeDashboard);
