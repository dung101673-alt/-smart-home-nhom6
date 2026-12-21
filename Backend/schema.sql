-- 5 bang du lieu chuan theo dac ta Bai tap lon IoT (Vuon Cay Thong Minh)

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(64) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role VARCHAR(16) NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS devices (
    device_id VARCHAR(32) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'offline' CHECK (status IN ('online', 'offline')),
    pump_state BOOLEAN NOT NULL DEFAULT FALSE,
    auto_mode BOOLEAN NOT NULL DEFAULT FALSE,
    min_moisture REAL NOT NULL DEFAULT 30.0,
    max_moisture REAL NOT NULL DEFAULT 65.0,
    wifi_ssid VARCHAR(64),
    last_seen TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS readings (
    id BIGSERIAL PRIMARY KEY,
    device_id VARCHAR(32) NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
    soil_moisture REAL NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_readings_device_time
    ON readings (device_id, recorded_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS pump_commands (
    cmd_id VARCHAR(40) PRIMARY KEY,
    device_id VARCHAR(32) NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    state BOOLEAN NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ack', 'timeout', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pump_commands_device_time
    ON pump_commands (device_id, created_at DESC);

CREATE TABLE IF NOT EXISTS wifi_requests (
    cmd_id VARCHAR(40) PRIMARY KEY,
    device_id VARCHAR(32) NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
    ssid VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ok', 'failed', 'timeout')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
