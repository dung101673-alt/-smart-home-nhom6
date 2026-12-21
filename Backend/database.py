import os
from contextlib import contextmanager
from pathlib import Path

import psycopg2
from psycopg2 import pool
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv(dotenv_path=Path(__file__).with_name(".env"))

DATABASE_URL = os.getenv("DATABASE_URL")
_pool = None


def _get_pool():
    global _pool
    if not DATABASE_URL:
        raise RuntimeError("Chua cau hinh DATABASE_URL trong file .env")
    if _pool is None:
        _pool = pool.ThreadedConnectionPool(
            minconn=1,
            maxconn=10,
            dsn=DATABASE_URL,
            connect_timeout=10
        )
    return _pool


@contextmanager
def db_connection():
    conn_pool = _get_pool()
    conn = conn_pool.getconn()

    try:
        if conn.closed:
            conn_pool.putconn(conn, close=True)
            conn = conn_pool.getconn()
        else:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        try:
            conn_pool.putconn(conn, close=True)
        except Exception:
            pass
        conn = psycopg2.connect(DATABASE_URL, connect_timeout=10)
        try:
            yield conn
        finally:
            conn.close()
        return

    broken = False
    try:
        yield conn
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        broken = True
        raise
    finally:
        try:
            if not broken and not conn.closed:
                conn.rollback()
            conn_pool.putconn(conn, close=broken or bool(conn.closed))
        except Exception:
            pass


def init_database():
    schema_path = Path(__file__).with_name("schema.sql")
    sql = schema_path.read_text(encoding="utf-8")

    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)

            # Tu dong bo sung cot che do tu dong (AUTO/Hysteresis) cho DB da ton tai
            cur.execute("ALTER TABLE devices ADD COLUMN IF NOT EXISTS auto_mode BOOLEAN NOT NULL DEFAULT FALSE;")
            cur.execute("ALTER TABLE devices ADD COLUMN IF NOT EXISTS min_moisture REAL NOT NULL DEFAULT 30.0;")
            cur.execute("ALTER TABLE devices ADD COLUMN IF NOT EXISTS max_moisture REAL NOT NULL DEFAULT 65.0;")

            # Khoi tao tai khoan Admin mac dinh neu chua co
            admin_user = os.getenv("DEFAULT_ADMIN_USER", "admin").strip()
            admin_pass = os.getenv("DEFAULT_ADMIN_PASS", "admin123")
            cur.execute("SELECT id FROM users WHERE username = %s;", (admin_user,))
            if cur.fetchone() is None:
                cur.execute(
                    """
                    INSERT INTO users (username, password_hash, role, active)
                    VALUES (%s, %s, 'admin', TRUE);
                    """,
                    (admin_user, generate_password_hash(admin_pass))
                )
                print(f"[DB] Created default admin account: {admin_user}")

            # Khoi tao thiet bi mau garden01 neu chua co thiet bi nao
            cur.execute("SELECT COUNT(*) FROM devices;")
            if cur.fetchone()[0] == 0:
                cur.execute(
                    """
                    INSERT INTO devices (device_id, name, status, pump_state)
                    VALUES ('garden01', 'Vuon cay ban cong', 'offline', FALSE)
                    ON CONFLICT (device_id) DO NOTHING;
                    """
                )
        conn.commit()
    print("[DB] Database initialized (5 tables ready).")


# ============================================================
# USERS (NV5, NV6)
# ============================================================

def authenticate_user(username, password):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, username, password_hash, role, active
                FROM users
                WHERE username = %s;
                """,
                (username,)
            )
            row = cur.fetchone()

    if not row or not row[4]:
        return None
    if not check_password_hash(row[2], password):
        return None

    return {"id": row[0], "username": row[1], "role": row[3], "active": row[4]}


def get_user_by_id(user_id):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, role, active FROM users WHERE id = %s;",
                (user_id,)
            )
            row = cur.fetchone()
    if not row:
        return None
    return {"id": row[0], "username": row[1], "role": row[2], "active": row[3]}


def list_users():
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, role, active, created_at FROM users ORDER BY id ASC;"
            )
            rows = cur.fetchall()
    return [
        {
            "id": r[0],
            "username": r[1],
            "role": r[2],
            "active": r[3],
            "created_at": r[4].isoformat()
        }
        for r in rows
    ]


def create_user(username, password, role="user"):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (username, password_hash, role, active)
                VALUES (%s, %s, %s, TRUE)
                ON CONFLICT (username) DO NOTHING
                RETURNING id, username, role, active, created_at;
                """,
                (username, generate_password_hash(password), role)
            )
            row = cur.fetchone()
        conn.commit()
    if not row:
        return None
    return {
        "id": row[0],
        "username": row[1],
        "role": row[2],
        "active": row[3],
        "created_at": row[4].isoformat()
    }


def set_user_active(user_id, active):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE users SET active = %s
                WHERE id = %s
                RETURNING id, username, role, active;
                """,
                (bool(active), user_id)
            )
            row = cur.fetchone()
        conn.commit()
    if not row:
        return None
    return {"id": row[0], "username": row[1], "role": row[2], "active": row[3]}


# ============================================================
# DEVICES (NV1, NV11)
# ============================================================

def list_devices():
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT device_id, name, status, pump_state, wifi_ssid, last_seen,
                       auto_mode, min_moisture, max_moisture
                FROM devices
                ORDER BY device_id ASC;
                """
            )
            rows = cur.fetchall()
    return [
        {
            "device_id": r[0],
            "name": r[1],
            "status": r[2],
            "pump_state": r[3],
            "wifi_ssid": r[4],
            "last_seen": r[5].isoformat() if r[5] else None,
            "auto_mode": bool(r[6]),
            "min_moisture": float(r[7]),
            "max_moisture": float(r[8])
        }
        for r in rows
    ]


def get_device(device_id):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT device_id, name, status, pump_state, wifi_ssid, last_seen,
                       auto_mode, min_moisture, max_moisture
                FROM devices
                WHERE device_id = %s;
                """,
                (device_id,)
            )
            r = cur.fetchone()
    if not r:
        return None
    return {
        "device_id": r[0],
        "name": r[1],
        "status": r[2],
        "pump_state": r[3],
        "wifi_ssid": r[4],
        "last_seen": r[5].isoformat() if r[5] else None,
        "auto_mode": bool(r[6]),
        "min_moisture": float(r[7]),
        "max_moisture": float(r[8])
    }


def create_device(device_id, name):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO devices (device_id, name, status, pump_state, auto_mode, min_moisture, max_moisture)
                VALUES (%s, %s, 'offline', FALSE, FALSE, 30.0, 65.0)
                ON CONFLICT (device_id) DO NOTHING
                RETURNING device_id, name, status, pump_state, wifi_ssid, last_seen,
                          auto_mode, min_moisture, max_moisture;
                """,
                (device_id, name)
            )
            r = cur.fetchone()
        conn.commit()
    if not r:
        return None
    return {
        "device_id": r[0],
        "name": r[1],
        "status": r[2],
        "pump_state": r[3],
        "wifi_ssid": r[4],
        "last_seen": r[5].isoformat() if r[5] else None,
        "auto_mode": bool(r[6]),
        "min_moisture": float(r[7]),
        "max_moisture": float(r[8])
    }


def update_device_auto_config(device_id, auto_mode, min_moisture, max_moisture):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE devices
                SET auto_mode = %s, min_moisture = %s, max_moisture = %s
                WHERE device_id = %s
                RETURNING device_id, name, status, pump_state, wifi_ssid, last_seen,
                          auto_mode, min_moisture, max_moisture;
                """,
                (bool(auto_mode), float(min_moisture), float(max_moisture), device_id)
            )
            r = cur.fetchone()
        conn.commit()
    if not r:
        return None
    return {
        "device_id": r[0],
        "name": r[1],
        "status": r[2],
        "pump_state": r[3],
        "wifi_ssid": r[4],
        "last_seen": r[5].isoformat() if r[5] else None,
        "auto_mode": bool(r[6]),
        "min_moisture": float(r[7]),
        "max_moisture": float(r[8])
    }


def update_device_status(device_id, status):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE devices
                SET status = %s, last_seen = NOW()
                WHERE device_id = %s
                RETURNING device_id, status, last_seen;
                """,
                (status, device_id)
            )
            r = cur.fetchone()
        conn.commit()
    if not r:
        return None
    return {"device_id": r[0], "status": r[1], "last_seen": r[2].isoformat()}


def update_device_pump_state(device_id, pump_state):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE devices
                SET pump_state = %s, last_seen = NOW()
                WHERE device_id = %s;
                """,
                (bool(pump_state), device_id)
            )
        conn.commit()


# ============================================================
# READINGS & STATISTICS (NV7, NV10)
# ============================================================

def insert_reading(device_id, soil_moisture):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO readings (device_id, soil_moisture)
                VALUES (%s, %s)
                RETURNING id, device_id, soil_moisture, recorded_at;
                """,
                (device_id, float(soil_moisture))
            )
            r = cur.fetchone()
            cur.execute(
                "UPDATE devices SET status = 'online', last_seen = NOW() WHERE device_id = %s;",
                (device_id,)
            )
        conn.commit()
    return {
        "id": r[0],
        "device_id": r[1],
        "soil_moisture": r[2],
        "recorded_at": r[3].isoformat()
    }


def get_latest_reading(device_id):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, device_id, soil_moisture, recorded_at
                FROM readings
                WHERE device_id = %s
                ORDER BY recorded_at DESC, id DESC
                LIMIT 1;
                """,
                (device_id,)
            )
            r = cur.fetchone()
    if not r:
        return None
    return {
        "id": r[0],
        "device_id": r[1],
        "soil_moisture": r[2],
        "recorded_at": r[3].isoformat()
    }


RANGE_SQL_MAP = {
    "1h": "1 hour",
    "24h": "24 hours",
    "7d": "7 days",
    "30d": "30 days"
}


def get_readings_and_stats(device_id, range_key="24h", limit=100):
    interval = RANGE_SQL_MAP.get(range_key, "24 hours")

    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT id, device_id, soil_moisture, recorded_at
                FROM readings
                WHERE device_id = %s
                  AND recorded_at >= NOW() - INTERVAL '{interval}'
                ORDER BY recorded_at DESC, id DESC
                LIMIT %s;
                """,
                (device_id, limit)
            )
            rows = cur.fetchall()

            cur.execute(
                f"""
                SELECT
                    COUNT(*),
                    MIN(soil_moisture),
                    MAX(soil_moisture),
                    AVG(soil_moisture)
                FROM readings
                WHERE device_id = %s
                  AND recorded_at >= NOW() - INTERVAL '{interval}';
                """,
                (device_id,)
            )
            stat = cur.fetchone()

    records = [
        {
            "id": r[0],
            "device_id": r[1],
            "soil_moisture": r[2],
            "recorded_at": r[3].isoformat()
        }
        for r in rows
    ]

    stats = {
        "count": stat[0] or 0,
        "min": round(stat[1], 1) if stat[1] is not None else None,
        "max": round(stat[2], 1) if stat[2] is not None else None,
        "avg": round(stat[3], 1) if stat[3] is not None else None
    }

    return records, stats


# ============================================================
# PUMP COMMANDS & WIFI REQUESTS (NV9, NV4)
# ============================================================

def create_pump_command(cmd_id, device_id, user_id, state):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO pump_commands (cmd_id, device_id, user_id, state, status)
                VALUES (%s, %s, %s, %s, 'pending');
                """,
                (cmd_id, device_id, user_id, bool(state))
            )
        conn.commit()


def update_pump_command_status(cmd_id, status):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE pump_commands SET status = %s WHERE cmd_id = %s;",
                (status, cmd_id)
            )
        conn.commit()


def list_pump_commands(device_id, limit=20):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT c.cmd_id, c.device_id, u.username, c.state, c.status, c.created_at
                FROM pump_commands c
                LEFT JOIN users u ON u.id = c.user_id
                WHERE c.device_id = %s
                ORDER BY c.created_at DESC
                LIMIT %s;
                """,
                (device_id, limit)
            )
            rows = cur.fetchall()
    return [
        {
            "cmd_id": r[0],
            "device_id": r[1],
            "username": r[2] or ("AUTO" if str(r[0]).startswith("a_") else "system"),
            "state": r[3],
            "status": r[4],
            "created_at": r[5].isoformat()
        }
        for r in rows
    ]


def create_wifi_request(cmd_id, device_id, ssid):
    # Luu y bao mat: KHONG luu mat khau WiFi vao Database
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO wifi_requests (cmd_id, device_id, ssid, status)
                VALUES (%s, %s, %s, 'pending');
                """,
                (cmd_id, device_id, ssid)
            )
        conn.commit()


def update_wifi_request_status(cmd_id, status, device_id=None, ssid=None):
    with db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE wifi_requests SET status = %s WHERE cmd_id = %s;",
                (status, cmd_id)
            )
            if status == "ok" and device_id and ssid:
                cur.execute(
                    "UPDATE devices SET wifi_ssid = %s WHERE device_id = %s;",
                    (ssid, device_id)
                )
        conn.commit()
