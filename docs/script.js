// Web chi goi Backend qua HTTP, Backend moi noi chuyen voi MQTT Broker

const MAX_TABLE_ROWS = 20;
const MAX_CHART_POINTS = 30;

const $ = (id) => document.getElementById(id);

let sensorChart = null;
let historyRecords = [];

// ========================================
// 1. TRẠNG THÁI KẾT NỐI BACKEND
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
            ? "Backend Online"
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
// 2. LẤY DỮ LIỆU TỪ BACKEND (GET)
// ========================================

async function refreshData() {
    try {
        const res = await fetch("/api/history?limit=50");
        const json = await res.json();
        if (!json.success) throw new Error(json.error);

        historyRecords = json.data; // moi nhat dung dau
        if (historyRecords.length > 0) renderLatestSensor(historyRecords[0]);
        renderHistoryTable();
        renderChart();
        updateConnectionStatus("online");
    } catch (error) {
        console.error("GET DATA ERROR:", error);
        updateConnectionStatus("offline");
    }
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

async function controlLED(state) {
    const message = $("controlMessage");
    message.textContent = "Đang gửi lệnh...";

    try {
        const res = await fetch("/api/led", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ state })
        });
        const json = await res.json();
        message.textContent = json.success
            ? `Đã gửi lệnh ${state}. Trạng thái đèn sẽ tự cập nhật.`
            : json.error;
    } catch (error) {
        message.textContent = "Không kết nối được Backend.";
    }
}

$("turnOnBtn").addEventListener("click", () => controlLED("ON"));
$("turnOffBtn").addEventListener("click", () => controlLED("OFF"));

// ========================================
// 5. BẢNG LỊCH SỬ
// ========================================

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

    refreshData();
    setInterval(refreshData, 2000);
}

document.addEventListener("DOMContentLoaded", initializeDashboard);
