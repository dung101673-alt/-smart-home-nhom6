
const API_BASE_URL = "http://127.0.0.1:5000";

const $ = (id) => document.getElementById(id);

let sensorChart = null;
let isControllingLED = false;

// ========================================
// 1. GỌI API
// ========================================

async function apiRequest(endpoint, options = {}) {
    const response = await fetch(`${API_BASE_URL}${endpoint}`, options);

    if (!response.ok) {
        throw new Error(`HTTP Error: ${response.status}`);
    }

    return await response.json();
}

// ========================================
// 2. TRẠNG THÁI KẾT NỐI BACKEND
// ========================================

function updateConnectionStatus(isOnline) {
    $("sidebarDot").className = isOnline
        ? "status-dot online"
        : "status-dot offline";

    $("connectionBadge").innerHTML = `
        <span class="status-dot ${isOnline ? "online" : "offline"}"></span>
        ${isOnline ? "Backend Online" : "Backend Offline"}
    `;

    $("sidebarStatus").textContent = isOnline
        ? "Đã kết nối"
        : "Mất kết nối";
}

// ========================================
// 3. LẤY DỮ LIỆU MỚI NHẤT
// ========================================

async function loadLatestData() {
    try {
        const result = await apiRequest("/api/latest");

        if (!result.success || !result.data) {
            throw new Error("Chưa có dữ liệu cảm biến");
        }

        const data = result.data;

        const temperature = Number(data.temperature);
        const humidity = Number(data.humidity);

        $("temperature").textContent = temperature.toFixed(1);
        $("humidity").textContent = humidity.toFixed(1);

        const ledIsOn = data.led === true ||
            data.led === 1 ||
            data.led === "1";

        $("ledStatus").textContent = ledIsOn ? "ON" : "OFF";

        $("ledStatus").style.color = ledIsOn
            ? "#16a34a"
            : "#dc2626";

        $("ledDescription").textContent = ledIsOn
            ? "Đèn đang bật"
            : "Đèn đang tắt";

        $("lastUpdate").textContent =
            "Cập nhật: " + formatDate(data.received_at);

        updateConnectionStatus(true);

        return data;

    } catch (error) {
        console.error("LOAD LATEST ERROR:", error);
        updateConnectionStatus(false);
        $("lastUpdate").textContent = "Không lấy được dữ liệu";
        throw error;
    }
}

// ========================================
// 4. ĐIỀU KHIỂN LED
// ========================================

async function controlLED(state) {
    if (isControllingLED) return;

    isControllingLED = true;

    const onButton = $("turnOnBtn");
    const offButton = $("turnOffBtn");
    const message = $("controlMessage");

    onButton.disabled = true;
    offButton.disabled = true;

    message.textContent = "Đang gửi lệnh đến ESP8266...";

    try {
        const result = await apiRequest("/api/led", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                state: state
            })
        });

        if (!result.success) {
            throw new Error(result.message || "Không gửi được lệnh");
        }

        message.textContent =
            `Đã gửi lệnh ${state} đến hệ thống. Đang chờ dữ liệu xác nhận LED.`;

        setTimeout(() => {
            loadLatestData().catch(() => {});
        }, 1200);

    } catch (error) {
        console.error("LED CONTROL ERROR:", error);
        message.textContent =
            "Lỗi điều khiển LED: " + error.message;

    } finally {
        isControllingLED = false;
        onButton.disabled = false;
        offButton.disabled = false;
    }
}

$("turnOnBtn").addEventListener("click", () => {
    controlLED("ON");
});

$("turnOffBtn").addEventListener("click", () => {
    controlLED("OFF");
});

// ========================================
// 5. LẤY LỊCH SỬ DỮ LIỆU
// ========================================

async function loadHistory() {
    const table = $("historyTable");

    try {
        const result = await apiRequest("/api/history?limit=20");

        const records = result.data || [];

        if (records.length === 0) {
            table.innerHTML = `
                <tr>
                    <td colspan="5" class="empty-message">
                        Chưa có dữ liệu lịch sử
                    </td>
                </tr>
            `;
            return;
        }

        table.innerHTML = records.map(item => {
            const ledIsOn = item.led === true ||
                item.led === 1 ||
                item.led === "1";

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

    } catch (error) {
        console.error("LOAD HISTORY ERROR:", error);

        table.innerHTML = `
            <tr>
                <td colspan="5" class="empty-message">
                    Không thể tải lịch sử dữ liệu
                </td>
            </tr>
        `;
    }
}

$("refreshHistory").addEventListener("click", loadHistory);

// ========================================
// 6. BIỂU ĐỒ CẢM BIẾN
// ========================================

async function loadChartData() {
    try {
        const result = await apiRequest("/api/history?limit=30");
        const records = (result.data || []).slice().reverse();

        if (!sensorChart) return;

        sensorChart.data.labels = records.map(item => {
            const date = new Date(item.received_at);
            return date.toLocaleTimeString("vi-VN");
        });

        sensorChart.data.datasets[0].data =
            records.map(item => Number(item.temperature));

        sensorChart.data.datasets[1].data =
            records.map(item => Number(item.humidity));

        sensorChart.update();

    } catch (error) {
        console.error("CHART ERROR:", error);
    }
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

// ========================================
// 7. HÀM HỖ TRỢ
// ========================================

function formatDate(value) {
    if (!value) return "--";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) return "--";

    return date.toLocaleString("vi-VN");
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[character]);
}

// ========================================
// 8. KHỞI ĐỘNG WEBSITE
// ========================================

async function initializeDashboard() {
    initializeChart();

    await Promise.allSettled([
        loadLatestData(),
        loadHistory(),
        loadChartData()
    ]);

    // Cập nhật dữ liệu cảm biến mỗi 2 giây
    setInterval(() => {
        loadLatestData().catch(() => {});
    }, 2000);

    // Cập nhật biểu đồ mỗi 5 giây
    setInterval(loadChartData, 5000);

    // Cập nhật lịch sử mỗi 10 giây
    setInterval(loadHistory, 10000);
}

document.addEventListener("DOMContentLoaded", initializeDashboard);
