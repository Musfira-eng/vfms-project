import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "database", "vfms.db")


def get_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()

    # ===== USERS TABLE =====
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT
        )
    """)

    # ===== ITEMS TABLE (with owner_id) =====
    conn.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER,
            name TEXT NOT NULL,
            type TEXT NOT NULL,
            content TEXT DEFAULT '',
            size INTEGER DEFAULT 0,
            parent_id INTEGER DEFAULT NULL,
            permissions TEXT DEFAULT 'rwx',
            created_at TEXT,
            modified_at TEXT
        )
    """)

    # ===== TRASH TABLE (with owner_id) =====
    conn.execute("""
        CREATE TABLE IF NOT EXISTS trash (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER,
            name TEXT NOT NULL,
            type TEXT NOT NULL,
            content TEXT DEFAULT '',
            size INTEGER DEFAULT 0,
            parent_id INTEGER DEFAULT NULL,
            permissions TEXT DEFAULT 'rwx',
            created_at TEXT,
            modified_at TEXT
        )
    """)

    # ===== Migration: agar purani DB hai bina owner_id ke =====
    for table in ("items", "trash"):
        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        if "owner_id" not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN owner_id INTEGER")

    conn.commit()
    conn.close()