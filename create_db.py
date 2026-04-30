import sqlite3
import os

if not os.path.exists("data"):
    os.makedirs("data")

conn = sqlite3.connect("data/attendance1.db")
c = conn.cursor()

c.execute("""
CREATE TABLE IF NOT EXISTS faces(
id INTEGER PRIMARY KEY AUTOINCREMENT,
name TEXT,
reg_no TEXT UNIQUE,
embedding BLOB
)
""")

c.execute("""
CREATE TABLE IF NOT EXISTS attendance(
id INTEGER PRIMARY KEY AUTOINCREMENT,
reg_no TEXT,
name TEXT,
type TEXT,
time TEXT,
date TEXT,
mode TEXT
)
""")

conn.commit()
conn.close()

print("Database created successfully")