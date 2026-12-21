const DEFAULT_BACKEND_URL = "https://smart-home-nhom6-djkq.onrender.com";

function resolveApiBaseUrl() {
    const params = new URLSearchParams(window.location.search);
    const apiParam = params.get("api");
    if (apiParam) {
        const cleaned = apiParam.replace(/\/+$/, "");
        localStorage.setItem("smart_garden_api_url", cleaned);
        return cleaned;
    }
    const isHttp = window.location.protocol === "http:" || window.location.protocol === "https:";
    const isGitHubPages = window.location.hostname.endsWith("github.io");
    if (isHttp && !isGitHubPages) {
        return "";
    }
    return (localStorage.getItem("smart_garden_api_url") || DEFAULT_BACKEND_URL).replace(/\/+$/, "");
}

const API_BASE_URL = resolveApiBaseUrl();
const $ = (id) => document.getElementById(id);

let currentUser = null;
let devices = [];
let currentDeviceId = null;
let socket = null;
let soilChart = null;
let readingsCache = [];
let lastSocketSensorAt = 0;
let lastStatsFetchAt = 0;
let isRefreshingDevice = false;
let fallbackPollTimer = null;

// ============================================================
// 1. API HELPER (GUI KEM SESSION COOKIE)
// ============================================================

async function api(url, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.body && !headers["Content-Type"]) {
        headers["Content-Type"] = "application/json";
    }
    const res = await fetch(`${API_BASE_URL}${url}`, {
        credentials: "include",
        ...options,
        headers
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
        throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
}

// ============================================================
// 2. DANG NHAP / DANG XUAT (NV6)
// ============================================================

async function checkSession() {
    try {
        const res = await api("/api/me");
        if (res.success && res.user) {
            onLoggedIn(res.user);
        } else {
            showLogin();
        }
    } catch {
        showLogin();
    }
}

function showLogin() {
    currentUser = null;
    if (socket) {
        socket.disconnect();
        socket = null;
    }
    $("loginView").classList.remove("hidden");
    $("appView").classList.add("hidden");
}

async function onLoggedIn(user) {
    currentUser = user;
    $("loginView").classList.add("hidden");
    $("appView").classList.remove("hidden");
    $("userBadge").textContent = `${user.username} (${user.role})`;

    if (user.role === "admin") {
        $("adminSection").classList.remove("hidden");
        loadUsers();
    } else {
        $("adminSection").classList.add("hidden");
    }

    initChart();
    await loadDevices();
    connectSocket();

    if (fallbackPollTimer) clearInterval(fallbackPollTimer);
    fallbackPollTimer = setInterval(() => {
        if (!currentUser || !currentDeviceId || isRefreshingDevice) return;
        // Neu qua 15 giay khong nhan sensor_update qua Socket, tu dong dong bo lai tu DB
        if (Date.now() - lastSocketSensorAt > 15000) {
            refreshCurrentDevice().catch(() => {});
        }
    }, 15000);
}

$("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("loginError").textContent = "";
    try {
        const res = await api("/api/login", {
            method: "POST",
            body: JSON.stringify({
                username: $("loginUsername").value.trim(),
                password: $("loginPassword").value
            })
        });
        onLoggedIn(res.user);
    } catch (err) {
        $("loginError").textContent = err.message;
    }
});

$("logoutBtn").addEventListener("click", async () => {
    await api("/api/logout", { method: "POST" }).catch(() => {});
    showLogin();
});

// ============================================================
// 3. DANH SACH THIET BI & DU LIEU (NV1, NV8, NV10)
// ============================================================

async function loadDevices() {
    const res = await api("/api/devices");
    devices = res.data || [];

    const sel = $("deviceSelect");
    sel.innerHTML = devices.map((d) =>
        `<option value="${escapeHtml(d.device_id)}">${escapeHtml(d.name)} (${escapeHtml(d.device_id)})</option>`
    ).join("");

    if (devices.length > 0) {
        if (!currentDeviceId || !devices.some((d) => d.device_id === currentDeviceId)) {
            currentDeviceId = devices[0].device_id;
        }
        sel.value = currentDeviceId;
        await refreshCurrentDevice();
    }
}

async function refreshCurrentDevice() {
    if (!currentDeviceId || isRefreshingDevice) return;
    isRefreshingDevice = true;
    try {
        hideWarning();

        const [latestRes, statsRes, cmdRes] = await Promise.all([
            api(`/api/devices/${currentDeviceId}/latest`),
            api(`/api/devices/${currentDeviceId}/readings?range=${$("rangeSelect").value}&limit=60`),
            api(`/api/devices/${currentDeviceId}/commands`)
        ]);

        renderDeviceMeta(latestRes.device);
        if (latestRes.reading) {
            renderSoil(latestRes.reading.soil_moisture, latestRes.reading.recorded_at);
        } else {
            $("soilValue").textContent = "--";
            $("soilBar").style.width = "0%";
            $("lastUpdate").textContent = "Chưa có dữ liệu";
        }

        readingsCache = statsRes.data || [];
        renderStats(statsRes.stats);
        renderChart();
        renderReadingsTable();
        renderCommandsTable(cmdRes.data || []);
        lastStatsFetchAt = Date.now();
    } finally {
        isRefreshingDevice = false;
    }
}

$("deviceSelect").addEventListener("change", () => {
    currentDeviceId = $("deviceSelect").value;
    refreshCurrentDevice();
});

$("rangeSelect").addEventListener("change", refreshCurrentDevice);
$("refreshStatsBtn").addEventListener("click", refreshCurrentDevice);

function renderDeviceMeta(device) {
    if (!device) return;
    const isOnline = device.status === "online";
    $("deviceStatusBadge").textContent = isOnline ? "Online" : "Offline";
    $("deviceStatusBadge").className = `badge ${isOnline ? "online" : "offline"}`;
    renderPumpBadge(Boolean(device.pump_state));
    renderAutoConfig(device);
}

function renderAutoConfig(device) {
    if (!device) return;
    const isAuto = Boolean(device.auto_mode);
    const toggle = $("autoModeToggle");
    if (toggle) toggle.checked = isAuto;
    const badge = $("autoModeBadge");
    if (badge) {
        badge.textContent = isAuto ? "TỰ ĐỘNG" : "THỦ CÔNG";
        badge.className = `badge ${isAuto ? "auto" : "off"}`;
    }
    if (device.min_moisture !== undefined && $("minMoistureInput")) {
        $("minMoistureInput").value = Math.round(Number(device.min_moisture));
    }
    if (device.max_moisture !== undefined && $("maxMoistureInput")) {
        $("maxMoistureInput").value = Math.round(Number(device.max_moisture));
    }
}

function renderSoil(value, recordedAt) {
    const num = Number(value);
    $("soilValue").textContent = num.toFixed(1);
    $("soilBar").style.width = `${Math.max(0, Math.min(100, num))}%`;
    $("lastUpdate").textContent = "Cập nhật: " + formatDate(recordedAt);

    let desc = "Độ ẩm đất bình thường";
    if (num < 30) desc = "Đất khô — nên bật máy bơm tưới cây";
    else if (num > 75) desc = "Đất rất ẩm — không cần tưới thêm";
    $("soilStatusText").textContent = desc;
}

function renderPumpBadge(isOn) {
    $("pumpBadge").textContent = isOn ? "ĐANG CHẠY" : "ĐANG TẮT";
    $("pumpBadge").className = `badge ${isOn ? "on" : "off"}`;
}

function renderStats(stats) {
    if (!stats) return;
    $("statMin").textContent = stats.min !== null ? `${stats.min}%` : "--";
    $("statAvg").textContent = stats.avg !== null ? `${stats.avg}%` : "--";
    $("statMax").textContent = stats.max !== null ? `${stats.max}%` : "--";
    $("statCount").textContent = stats.count ?? 0;
}

function renderReadingsTable() {
    const tbody = $("readingsTable");
    const rows = readingsCache.slice(0, 15);
    if (rows.length === 0) {
        tbody.innerHTML = `<tr><td colspan="3" class="muted">Chưa có dữ liệu trong khoảng thời gian này</td></tr>`;
        return;
    }
    tbody.innerHTML = rows.map((r) => `
        <tr>
            <td>${r.id}</td>
            <td><strong>${Number(r.soil_moisture).toFixed(1)}%</strong></td>
            <td>${formatDate(r.recorded_at)}</td>
        </tr>
    `).join("");
}

function renderCommandsTable(cmds) {
    const tbody = $("commandsTable");
    if (!cmds.length) {
        tbody.innerHTML = `<tr><td colspan="4" class="muted">Chưa có lệnh điều khiển nào</td></tr>`;
        return;
    }
    tbody.innerHTML = cmds.map((c) => `
        <tr>
            <td><code>${escapeHtml(c.cmd_id)}</code></td>
            <td>${escapeHtml(c.username)}</td>
            <td>${c.state ? "BẬT" : "TẮT"}</td>
            <td>${escapeHtml(c.status)}</td>
        </tr>
    `).join("");
}

// ============================================================
// 4. DIEU KHIEN MAY BOM (NV9 - CO PHAN HOI & TIMEOUT 5S)
// ============================================================

async function sendPump(state) {
    if (!currentDeviceId) return;
    $("pumpOnBtn").disabled = true;
    $("pumpOffBtn").disabled = true;
    $("pumpMessage").textContent = `Đang gửi lệnh ${state ? "BẬT" : "TẮT"} máy bơm (chờ xác nhận 5s)...`;

    try {
        const res = await api(`/api/devices/${currentDeviceId}/pump`, {
            method: "POST",
            body: JSON.stringify({ state: state ? 1 : 0 })
        });
        $("pumpMessage").textContent = `Đã gửi lệnh ${res.cmd_id}. Đang chờ Arduino phản hồi...`;
    } catch (err) {
        $("pumpMessage").textContent = "Lỗi: " + err.message;
    } finally {
        setTimeout(() => {
            $("pumpOnBtn").disabled = false;
            $("pumpOffBtn").disabled = false;
        }, 500);
    }
}

$("pumpOnBtn").addEventListener("click", () => sendPump(true));
$("pumpOffBtn").addEventListener("click", () => sendPump(false));

async function saveAutoConfig() {
    if (!currentDeviceId) return;
    const autoMode = $("autoModeToggle").checked;
    const minM = Number($("minMoistureInput").value);
    const maxM = Number($("maxMoistureInput").value);
    $("autoMessage").textContent = "Đang lưu cấu hình tự động...";
    try {
        const res = await api(`/api/devices/${currentDeviceId}/auto`, {
            method: "PATCH",
            body: JSON.stringify({
                auto_mode: autoMode,
                min_moisture: minM,
                max_moisture: maxM
            })
        });
        renderAutoConfig(res.device);
        $("autoMessage").textContent = autoMode
            ? `✅ Đã BẬT chế độ TỰ ĐỘNG (Bật < ${minM}%, Tắt ≥ ${maxM}%).`
            : "✅ Đã chuyển về chế độ THỦ CÔNG.";
    } catch (err) {
        $("autoMessage").textContent = "❌ " + err.message;
        refreshCurrentDevice().catch(() => {});
    }
}

$("autoModeToggle").addEventListener("change", saveAutoConfig);
$("saveAutoBtn").addEventListener("click", saveAutoConfig);

// ============================================================
// 5. SOCKET.IO BROADCAST (NV8, NV9, NV11, NV13)
// ============================================================

function connectSocket() {
    if (socket) socket.disconnect();
    socket = io(API_BASE_URL || undefined, {
        transports: ["websocket", "polling"],
        withCredentials: true
    });

    // Chi tai bu du lieu khi Socket reconnect sau khi mat ket noi (tranh goi lap luc moi dang nhap)
    let hasConnectedOnce = false;
    socket.on("connect", () => {
        if (hasConnectedOnce) {
            refreshCurrentDevice().catch(console.error);
        }
        hasConnectedOnce = true;
    });
    socket.on("connect_error", (e) => console.error("Socket lỗi:", e.message));

    socket.on("sensor_update", (record) => {
        if (record.device_id !== currentDeviceId) return;
        lastSocketSensorAt = Date.now();
        hideWarning();
        renderSoil(record.soil_moisture, record.recorded_at);
        readingsCache.unshift(record);
        if (readingsCache.length > 60) readingsCache.length = 60;
        renderChart();
        renderReadingsTable();

        // Co du lieu nghia la thiet bi dang Online
        $("deviceStatusBadge").textContent = "Online";
        $("deviceStatusBadge").className = "badge online";

        // Cap nhat thong ke toi da 30 giay/lan de khong gay qua tai server Render
        if (Date.now() - lastStatsFetchAt > 30000) {
            lastStatsFetchAt = Date.now();
            api(`/api/devices/${currentDeviceId}/readings?range=${$("rangeSelect").value}&limit=1`)
                .then((r) => renderStats(r.stats))
                .catch(console.error);
        }
    });

    socket.on("pump_update", (data) => {
        if (data.device_id !== currentDeviceId) return;
        if (data.status === "timeout") {
            $("pumpMessage").textContent = `⚠️ Hết 5 giây thiết bị không phản hồi (${data.cmd_id})!`;
        } else if (data.status === "auto") {
            renderPumpBadge(Boolean(data.state));
            $("pumpMessage").textContent = "🛡️ An toàn: Máy bơm tự ngắt sau 60 giây chạy liên tục.";
        } else {
            renderPumpBadge(Boolean(data.state));
            $("pumpMessage").textContent = `✅ Đã xác nhận từ Arduino: Máy bơm ${data.state ? "ĐANG CHẠY" : "ĐÃ TẮT"} (${data.cmd_id}).`;
        }
        api(`/api/devices/${currentDeviceId}/commands`).then((r) => renderCommandsTable(r.data || [])).catch(() => {});
    });

    socket.on("device_status", (data) => {
        if (data.device_id !== currentDeviceId) return;
        const isOnline = data.status === "online";
        $("deviceStatusBadge").textContent = isOnline ? "Online" : "Offline";
        $("deviceStatusBadge").className = `badge ${isOnline ? "online" : "offline"}`;
    });

    socket.on("auto_config_update", (data) => {
        if (data.device_id !== currentDeviceId) return;
        renderAutoConfig(data);
        $("autoMessage").textContent = data.auto_mode
            ? `🤖 Đang bật TỰ ĐỘNG (Bật < ${data.min_moisture}%, Tắt ≥ ${data.max_moisture}%).`
            : "✋ Đã chuyển sang chế độ THỦ CÔNG.";
    });

    socket.on("sensor_warning", (data) => {
        if (data.device_id !== currentDeviceId) return;
        showWarning("⚠️ " + data.message);
    });

    socket.on("wifi_result", (data) => {
        if (data.device_id !== currentDeviceId) return;
        $("wifiMsg").textContent = data.ok
            ? `✅ Đổi WiFi sang "${data.ssid}" thành công!`
            : `❌ Đổi WiFi thất bại (${data.status}): ${data.error || "ESP đã quay về mạng cũ"}`;
    });
}
// ============================================================
// 6. QUAN TRI VIEN: NV1 (THEM THIET BI), NV4 (DOI WIFI), NV5 (USERS)
// ============================================================

$("addDeviceForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("addDeviceMsg").textContent = "";
    try {
        const res = await api("/api/devices", {
            method: "POST",
            body: JSON.stringify({
                device_id: $("newDeviceId").value.trim(),
                name: $("newDeviceName").value.trim()
            })
        });
        $("addDeviceMsg").textContent = `✅ Đã tạo ${res.data.device_id} — Topic: ${res.topic_base}/...`;
        $("addDeviceForm").reset();
        await loadDevices();
    } catch (err) {
        $("addDeviceMsg").textContent = "❌ " + err.message;
    }
});

$("wifiForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!currentDeviceId) return;
    $("wifiMsg").textContent = "Đang gửi lệnh đổi WiFi (chờ tối đa 90 giây)...";
    try {
        await api(`/api/devices/${currentDeviceId}/wifi`, {
            method: "POST",
            body: JSON.stringify({
                ssid: $("wifiSsid").value.trim(),
                password: $("wifiPass").value
            })
        });
        $("wifiForm").reset();
    } catch (err) {
        $("wifiMsg").textContent = "❌ " + err.message;
    }
});

async function loadUsers() {
    try {
        const res = await api("/api/users");
        const tbody = $("usersTable");
        tbody.innerHTML = (res.data || []).map((u) => `
            <tr>
                <td>${u.id}</td>
                <td>${escapeHtml(u.username)}</td>
                <td>${escapeHtml(u.role)}</td>
                <td>${u.active ? "Hoạt động" : "Đã khóa"}</td>
                <td>
                    ${u.id !== currentUser.id
                        ? `<button class="btn btn-outline" onclick="toggleUser(${u.id}, ${!u.active})">${u.active ? "Khóa" : "Mở khóa"}</button>`
                        : "-"}
                </td>
            </tr>
        `).join("");
    } catch (err) {
        console.error(err);
    }
}

window.toggleUser = async (id, active) => {
    await api(`/api/users/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ active })
    });
    loadUsers();
};

$("addUserForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("addUserMsg").textContent = "";
    try {
        await api("/api/users", {
            method: "POST",
            body: JSON.stringify({
                username: $("newUsername").value.trim(),
                password: $("newPassword").value,
                role: $("newUserRole").value
            })
        });
        $("addUserMsg").textContent = "✅ Tạo tài khoản thành công!";
        $("addUserForm").reset();
        loadUsers();
    } catch (err) {
        $("addUserMsg").textContent = "❌ " + err.message;
    }
});

// ============================================================
// 7. BIEU DO CHART.JS & HAM HO TRO
// ============================================================

function initChart() {
    if (soilChart) return;
    const ctx = $("soilChart").getContext("2d");
    soilChart = new Chart(ctx, {
        type: "line",
        data: {
            labels: [],
            datasets: [{
                label: "Độ ẩm đất (%)",
                data: [],
                borderColor: "#16a34a",
                backgroundColor: "rgba(22,163,74,0.12)",
                borderWidth: 2,
                tension: 0.35,
                fill: true
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: { y: { min: 0, max: 100 } }
        }
    });
}

function renderChart() {
    if (!soilChart) return;
    const pts = readingsCache.slice(0, 30).reverse();
    soilChart.data.labels = pts.map((r) => new Date(r.recorded_at).toLocaleTimeString("vi-VN"));
    soilChart.data.datasets[0].data = pts.map((r) => Number(r.soil_moisture));
    soilChart.update("none");
}

function showWarning(msg) {
    const el = $("warningBanner");
    el.textContent = msg;
    el.classList.remove("hidden");
}

function hideWarning() {
    $("warningBanner").classList.add("hidden");
}

function formatDate(v) {
    if (!v) return "--";
    const d = new Date(v);
    return Number.isNaN(d.getTime()) ? "--" : d.toLocaleString("vi-VN");
}

function escapeHtml(v) {
    return String(v ?? "").replace(/[&<>"']/g, (c) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
    })[c]);
}

document.addEventListener("DOMContentLoaded", checkSession);
