import os
from contextlib import contextmanager
from pathlib import Path

import psycopg2
from psycopg2 import pool
from dotenv import load_dotenv

# Đọc file .env nằm cùng thư mục với database.py
load_dotenv(dotenv_path=Path(__file__).with_name(".env"))

DATABASE_URL = os.getenv("DATABASE_URL")

_connection_pool = None


def _get_pool():
    global _connection_pool

    if not DATABASE_URL or DATABASE_URL == "CONNECTION_STRING_CUA_NEON":
        raise RuntimeError("Chua cau hinh DATABASE_URL trong file .env")

    if _connection_pool is None:
        _connection_pool = pool.ThreadedConnectionPool(
            minconn=1,
            maxconn=10,
            dsn=DATABASE_URL
        )

    return _connection_pool


def get_connection():
    """Lấy 1 kết nối trực tiếp (giữ tương thích ngược)."""
    if not DATABASE_URL or DATABASE_URL == "CONNECTION_STRING_CUA_NEON":
        raise RuntimeError("Chua cau hinh DATABASE_URL trong file .env")

    return psycopg2.connect(DATABASE_URL)


@contextmanager
def db_connection():
    """Context manager mượn kết nối từ pool, tự khôi phục nếu Neon đóng kết nối idle."""
    conn_pool = _get_pool()
    conn = conn_pool.getconn()

    # Kiểm tra kết nối còn sống không (Neon có thể đóng kết nối sau thời gian idle)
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
        conn = psycopg2.connect(DATABASE_URL)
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
    with db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sensor_data (
                    id BIGSERIAL PRIMARY KEY,
                    temperature REAL NOT NULL,
                    humidity REAL NOT NULL,
                    led BOOLEAN NOT NULL DEFAULT FALSE,
                    received_at TIMESTAMPTZ DEFAULT NOW()
                );
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_sensor_data_received_at
                ON sensor_data (received_at DESC, id DESC);
            """)
        conn.commit()
        print("Khoi tao bang sensor_data va index thanh cong!")


def insert_sensor_data(temperature, humidity, led):
    with db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO sensor_data (temperature, humidity, led)
                VALUES (%s, %s, %s)
                RETURNING id, temperature, humidity, led, received_at;
            """, (temperature, humidity, bool(led)))
            row = cursor.fetchone()
        conn.commit()

    return {
        "id": row[0],
        "temperature": row[1],
        "humidity": row[2],
        "led": row[3],
        "received_at": row[4].isoformat()
    }


def get_latest_data():
    with db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT id, temperature, humidity, led, received_at
                FROM sensor_data
                ORDER BY received_at DESC, id DESC
                LIMIT 1;
            """)
            row = cursor.fetchone()

    if row is None:
        return None

    return {
        "id": row[0],
        "temperature": row[1],
        "humidity": row[2],
        "led": row[3],
        "received_at": row[4].isoformat()
    }


def get_history_data(limit=50):
    with db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT id, temperature, humidity, led, received_at
                FROM sensor_data
                ORDER BY received_at DESC, id DESC
                LIMIT %s;
            """, (limit,))
            rows = cursor.fetchall()

    return [
        {
            "id": row[0],
            "temperature": row[1],
            "humidity": row[2],
            "led": row[3],
            "received_at": row[4].isoformat()
        }
        for row in rows
    ]
