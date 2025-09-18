# reset_db.py (Final Version)
import sqlite3
import os

DB_FOLDER = 'data'
DB_FILE = 'attendance1.db'
DB_PATH = os.path.join(DB_FOLDER, DB_FILE)

os.makedirs(DB_FOLDER, exist_ok=True)
print(f"[INFO] Ensuring directory '{DB_FOLDER}' exists...")

try:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    print("[INFO] Database connection successful.")

    cursor.execute("DROP TABLE IF EXISTS attendance")
    cursor.execute("DROP TABLE IF EXISTS faces")
    print("[INFO] Dropped existing tables.")

    cursor.execute('''
        CREATE TABLE faces (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            reg_no TEXT NOT NULL UNIQUE,
            embedding BLOB NOT NULL
        )
    ''')
    print("[SUCCESS] 'faces' table created successfully.")

    cursor.execute('''
        CREATE TABLE attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reg_no TEXT NOT NULL,
            name TEXT NOT NULL,
            type TEXT NOT NULL,      -- 'in', 'out', or 'present'
            time TEXT NOT NULL,
            date TEXT NOT NULL,
            mode TEXT NOT NULL       -- 'offline' or 'online'
        )
    ''')
    print("[SUCCESS] 'attendance' table created successfully with 'mode' column.")

    conn.commit()
    print("[INFO] Changes committed to the database.")

except Exception as e:
    print(f"[ERROR] An error occurred: {e}")

finally:
    if conn:
        conn.close()
        print("[INFO] Database connection closed.")