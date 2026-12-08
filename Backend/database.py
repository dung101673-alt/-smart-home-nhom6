
import os
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

# Đọc file .env nằm cùng thư mục với database.py
load_dotenv(dotenv_path=Path(__file__).with_name(".env"))

DATABASE_URL = os.getenv("DATABASE_URL")


def get_connection():
    if not DATABASE_URL or DATABASE_URL == "CONNECTION_STRING_CUA_NEON":
        raise RuntimeError("Chua cau hinh DATABASE_URL trong file .env")

    return psycopg2.connect(DATABASE_URL)


def init_database():
    conn = get_connection()

    try:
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

        conn.commit()
        print("Tao bang sensor_data thanh cong!")

    finally:
        conn.close()


def insert_sensor_data(temperature, humidity, led):
    conn = get_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO sensor_data
                (temperature, humidity, led)
                VALUES (%s, %s, %s);
            """, (temperature, humidity, bool(led)))

        conn.commit()

    finally:
        conn.close()


def get_latest_data():
    conn = get_connection()

    try:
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

    finally:
        conn.close()
