// ========================================
// CẤU HÌNH ĐỊA CHỈ BACKEND (FLASK + SOCKET.IO)
// ========================================
// Sau khi deploy Backend lên Render.com, dán link HTTPS của Render vào đây
// (ví dụ: "https://smart-home-nhom6-backend.onrender.com")
const DEFAULT_BACKEND_URL = "https://smart-home-nhom6-djkq.onrender.com";

function resolveApiBaseUrl() {
    const params = new URLSearchParams(window.location.search);
    const apiParam = params.get("api");
    if (apiParam) {
        const cleaned = apiParam.replace(/\/+$/, "");
        localStorage.setItem("smart_home_api_url", cleaned);
        return cleaned;
    }

    const isHttp = window.location.protocol === "http:" || window.location.protocol === "https:";
    const isGitHubPages = window.location.hostname.endsWith("github.io");

    // Nếu mở trực tiếp từ Flask Backend (localhost:5000 hoặc Render), dùng luôn origin hiện tại
    if (isHttp && !isGitHubPages) {
        return window.location.origin;
    }

    // Nếu mở từ GitHub Pages hoặc file://, dùng URL đã lưu hoặc DEFAULT_BACKEND_URL
    return (localStorage.getItem("smart_home_api_url") || DEFAULT_BACKEND_URL).replace(/\/+$/, "");
}

const API_BASE_URL = resolveApiBaseUrl();
const MAX_HISTORY_CACHE = 50;
const MAX_TABLE_ROWS = 20;
const MAX_CHART_POINTS = 30;

const $ = (id) => document.getElementById(id);

let socket = null;
let sensorChart = null;
let isControllingLED = false;
let historyRecords = [];

// ========================================
// 1. GỌI REST API BACKEND
// ========================================

async function apiRequest(endpoint, options = {}) {
    const response = await fetch(`${API_BASE_URL}${endpoint}`, options);

    let payload = null;
    try {
        payload = await response.json();
    } catch {
        payload = null;
    }

    if (!response.ok) {
        const errorMessage =
            (payload && (payload.error || payload.message)) ||
            `HTTP Error: ${response.status}`;
        throw new Error(errorMessage);
    }

    return payload;
}

// ========================================
// 2. TRẠNG THÁI KẾT NỐI BACKEND & SOCKET
// ========================================

function updateConnectionStatus(state) {
    const dotClass =
        state === "online"
            ? "status-dot online"
            : state === "offline"
                ? "status-dot offline"
                : "status-dot";

    const badgeText =
        state === "online"
            ? "Socket Online"
            : state === "offline"
                ? "Backend Offline"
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
// 3. KẾT NỐI SOCKET.IO (SOCKET BROADCAST)
// ========================================

function connectSocketIO() {
    if (typeof io === "undefined") {
        console.error("Không tải được thư viện socket.io-client");
        return;
    }

    updateConnectionStatus("connecting");

    socket = io(API_BASE_URL, {
        transports: ["websocket", "polling"],
        reconnection: true,
        reconnectionDelay: 2000
    });

    socket.on("connect", () => {
        console.log("Socket.IO connected:", socket.id);
        updateConnectionStatus("online");
    });

    socket.on("disconnect", (reason) => {
        console.warn("Socket.IO disconnected:", reason);
        updateConnectionStatus("offline");
    });

    socket.on("connect_error", (err) => {
        console.error("Socket.IO connect error:", err.message);
        updateConnectionStatus("offline");
    });

    // Nhận dữ liệu cảm biến broadcast real-time từ Backend (sau khi lưu DB)
    socket.on("sensor_update", (record) => {
        if (!record) return;

        renderLatestSensor(record);

        const exists = historyRecords.some((item) => item.id === record.id);
        if (!exists) {
            historyRecords.unshift(record);
            if (historyRecords.length > MAX_HISTORY_CACHE) {
                historyRecords.length = MAX_HISTORY_CACHE;
            }
            renderHistoryTable();
            renderChart();
        }
    });

    // Nhận xác nhận trạng thái LED broadcast real-time từ Backend
    socket.on("led_state_update", (data) => {
        if (!data || typeof data.led === "undefined") return;
        const ledIsOn = parseLedValue(data.led);
        renderLedStatus(ledIsOn);
        $("controlMessage").textContent = ledIsOn
            ? "Socket Broadcast: Đèn đã BẬT."
            : "Socket Broadcast: Đèn đã TẮT.";
    });
}

// ========================================
// 4. LẤY DỮ LIỆU BAN ĐẦU TỪ POSTGRESQL
// ========================================

async function loadLatestData() {
    try {
        const result = await apiRequest("/api/latest");

        updateConnectionStatus("online");

        if (!result.success || !result.data) {
            $("lastUpdate").textContent = "Chưa có dữ liệu cảm biến";
            return null;
        }

        renderLatestSensor(result.data);
        return result.data;
    } catch (error) {
        console.error("LOAD LATEST ERROR:", error);
        updateConnectionStatus("offline");
        $("lastUpdate").textContent = "Không kết nối được Backend";
        return null;
    }
}

async function loadHistoryAndChart() {
    const table = $("historyTable");

    try {
        const result = await apiRequest(`/api/history?limit=${MAX_CHART_POINTS}`);
        historyRecords = Array.isArray(result.data) ? result.data : [];

        renderHistoryTable();
        renderChart();
    } catch (error) {
        console.error("LOAD HISTORY ERROR:", error);
        table.innerHTML = `
            <tr>
                <td colspan="5" class="empty-message">
                    Không thể tải lịch sử từ Backend
                </td>
            </tr>
        `;
    }
}

function renderLatestSensor(record) {
    $("temperature").textContent = Number(record.temperature).toFixed(1);
    $("humidity").textContent = Number(record.humidity).toFixed(1);
    renderLedStatus(parseLedValue(record.led));
    $("lastUpdate").textContent = "Cập nhật: " + formatDate(record.received_at);
}

function renderLedStatus(ledIsOn) {
    $("ledStatus").textContent = ledIsOn ? "ON" : "OFF";
    $("ledStatus").style.color = ledIsOn ? "#16a34a" : "#dc2626";
    $("ledDescription").textContent = ledIsOn ? "Đèn đang bật" : "Đèn đang tắt";
}

// ========================================
// 5. ĐIỀU KHIỂN LED (HTTP POST -> BACKEND -> MQTT)
// ========================================

async function controlLED(state) {
    if (isControllingLED) return;

    isControllingLED = true;

    const onButton = $("turnOnBtn");
    const offButton = $("turnOffBtn");
    const message = $("controlMessage");

    onButton.disabled = true;
    offButton.disabled = true;
    message.textContent = "Đang gửi lệnh tới Backend...";

    try {
        const result = await apiRequest("/api/led", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ state })
        });

        if (!result.success) {
            throw new Error(result.error || result.message || "Không gửi được lệnh");
        }

        message.textContent = `Đã gửi lệnh ${state} qua Backend. Đang chờ xác nhận từ ESP8266...`;
    } catch (error) {
        console.error("LED CONTROL ERROR:", error);
        message.textContent = "Lỗi điều khiển LED: " + error.message;
    } finally {
        setTimeout(() => {
            isControllingLED = false;
            onButton.disabled = false;
            offButton.disabled = false;
        }, 400);
    }
}

$("turnOnBtn").addEventListener("click", () => controlLED("ON"));
$("turnOffBtn").addEventListener("click", () => controlLED("OFF"));
$("refreshHistory").addEventListener("click", loadHistoryAndChart);

// ========================================
// 6. HIỂN THỊ BẢNG LỊCH SỬ & BIỂU ĐỒ
// ========================================

function renderHistoryTable() {
    const table = $("historyTable");
    const rows = historyRecords.slice(0, MAX_TABLE_ROWS);

    if (rows.length === 0) {
        table.innerHTML = `
            <tr>
                <td colspan="5" class="empty-message">
                    Chưa có dữ liệu lịch sử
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

async function initializeDashboard() {
    setupNavigation();
    initializeChart();

    await Promise.allSettled([
        loadLatestData(),
        loadHistoryAndChart()
    ]);

    connectSocketIO();
}

document.addEventListener("DOMContentLoaded", initializeDashboard);
