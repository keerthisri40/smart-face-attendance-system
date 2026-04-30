from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import numpy as np
import torch
import sqlite3
from facenet_pytorch import MTCNN, InceptionResnetV1
from sklearn.metrics.pairwise import cosine_similarity
from datetime import datetime
import os
from PIL import Image
import io

# ---------------- DEVICE SETUP ----------------
device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
print(f"[INFO] Running on device: {device}")

# Face detection + recognition models
mtcnn = MTCNN(image_size=160, margin=0, min_face_size=20, device=device, keep_all=False)
model = InceptionResnetV1(pretrained='vggface2').eval().to(device)

# ---------------- FLASK SETUP ----------------
app = Flask(__name__, static_folder='.', static_url_path='')
CORS(app)

DB_PATH = "data/attendance1.db"


# ---------------- LOAD EMBEDDINGS ----------------
def load_known_embeddings():

    if not os.path.exists(DB_PATH):
        return np.array([]), [], []

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    try:
        c.execute("SELECT name, reg_no, embedding FROM faces")
        data = c.fetchall()
    except:
        conn.close()
        return np.array([]), [], []

    conn.close()

    known_embeddings = []
    known_names = []
    known_regs = []

    for name, reg_no, embedding_blob in data:
        embedding = np.frombuffer(embedding_blob, dtype=np.float32).reshape(1, -1)
        known_embeddings.append(embedding)
        known_names.append(name)
        known_regs.append(reg_no.lower())

    if len(known_embeddings) == 0:
        return np.array([]), [], []

    print(f"[INFO] Loaded {len(known_names)} faces from database")

    return np.vstack(known_embeddings), known_names, known_regs


known_embeddings, known_names, known_regs = load_known_embeddings()


# ---------------- FACE PROCESSING ----------------
def process_face(image_file):

    try:
        img_bytes = image_file.read()
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")

        boxes, _ = mtcnn.detect(img)

        if boxes is None:
            return None

        face = mtcnn(img)

        if face is None:
            return None

        embedding = model(face.unsqueeze(0).to(device)).detach().cpu().numpy()

        if len(known_embeddings) == 0:
            return None

        similarities = cosine_similarity(embedding, known_embeddings)[0]

        best_idx = np.argmax(similarities)
        confidence = similarities[best_idx]

        # Improved threshold
        if confidence > 0.75:
            return {
                "name": known_names[best_idx],
                "reg_no": known_regs[best_idx],
                "confidence": float(confidence)
            }

        return None

    except Exception as e:
        print("[ERROR]", e)
        return None


# ---------------- DUPLICATE PROTECTION ----------------
def cooldown_check(cursor, reg_no, date_str, time_str):

    cursor.execute("""
        SELECT time FROM attendance
        WHERE reg_no=? AND date=? AND mode='offline'
        ORDER BY id DESC LIMIT 1
    """, (reg_no, date_str))

    last = cursor.fetchone()

    if last:

        last_time = datetime.strptime(last[0], "%H:%M:%S")
        current = datetime.strptime(time_str, "%H:%M:%S")

        if (current - last_time).seconds < 10:
            return True

    return False


# ---------------- ATTENDANCE HANDLER ----------------
def handle_attendance(endpoint, image_file):

    face_data = process_face(image_file)

    if face_data is None:
        return jsonify({
            "message": "Face not recognized",
            "box_color": "red"
        })

    reg_no = face_data["reg_no"]
    name = face_data["name"]

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M:%S")

    if cooldown_check(c, reg_no, date_str, time_str):
        conn.close()
        return jsonify({
            "message": "Please wait before marking again",
            "box_color": "orange"
        })

    c.execute("""
        SELECT type FROM attendance
        WHERE reg_no=? AND date=? AND mode='offline'
        ORDER BY id DESC LIMIT 1
    """, (reg_no, date_str))

    last = c.fetchone()
    last_state = last[0] if last else None

    message = ""

    if endpoint == "/mark_in":

        if last_state != "in":

            c.execute("""
                INSERT INTO attendance
                (reg_no,name,type,time,date,mode)
                VALUES (?,?,?,?,?,?)
            """, (reg_no, name, "in", time_str, date_str, "offline"))

            message = f"IN marked for {name}"

        else:
            message = f"{name} already checked IN"

    if endpoint == "/mark_out":

        if last_state == "in":

            c.execute("""
                INSERT INTO attendance
                (reg_no,name,type,time,date,mode)
                VALUES (?,?,?,?,?,?)
            """, (reg_no, name, "out", time_str, date_str, "offline"))

            message = f"OUT marked for {name}"

        else:
            message = f"{name} must check IN first"

    conn.commit()
    conn.close()

    return jsonify({
        "message": message,
        "name": name,
        "reg_no": reg_no,
        "confidence": face_data["confidence"],
        "box_color": "green"
    })


# ---------------- ROUTES ----------------
@app.route('/')
def home():
    return send_from_directory('.', 'index.html')


@app.route('/<path:filename>')
def static_files(filename):
    return send_from_directory('.', filename)


@app.route('/mark_in', methods=['POST'])
def mark_in():
    if "image" not in request.files:
        return jsonify({"message": "No image provided"}), 400

    return handle_attendance("/mark_in", request.files["image"])


@app.route('/mark_out', methods=['POST'])
def mark_out():
    if "image" not in request.files:
        return jsonify({"message": "No image provided"}), 400

    return handle_attendance("/mark_out", request.files["image"])


# ---------------- HISTORY API ----------------
@app.route('/get_history/<reg_no>')
def get_history(reg_no):

    reg_no = reg_no.strip().lower()

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute("""
        SELECT reg_no,name,type,time,date,mode
        FROM attendance
        WHERE LOWER(reg_no)=?
        ORDER BY date DESC,time DESC
    """, (reg_no,))

    rows = c.fetchall()

    conn.close()

    return jsonify({
        "count": len(rows),
        "history": [dict(r) for r in rows]
    })


# ---------------- ONLINE ATTENDANCE ----------------
@app.route('/mark_online', methods=['POST'])
def mark_online():

    if "image" not in request.files or "reg_no" not in request.form:
        return jsonify({"success": False, "message": "Missing data"}), 400

    reg_no = request.form["reg_no"].lower()

    face_data = process_face(request.files["image"])

    if face_data is None:
        return jsonify({"success": False, "message": "Face not recognized"})

    if face_data["reg_no"] != reg_no:
        return jsonify({"success": False, "message": "Face mismatch"})

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    today = datetime.now().strftime("%Y-%m-%d")
    time_str = datetime.now().strftime("%H:%M:%S")

    c.execute("""
        SELECT id FROM attendance
        WHERE reg_no=? AND date=? AND mode='online'
    """, (reg_no, today))

    exists = c.fetchone()

    if exists:
        message = "Presence re-verified"
    else:
        c.execute("""
            INSERT INTO attendance
            (reg_no,name,type,time,date,mode)
            VALUES (?,?,?,?,?,?)
        """, (reg_no, face_data["name"], "present", time_str, today, "online"))

        conn.commit()

        message = "Online attendance marked"

    conn.close()

    return jsonify({
        "success": True,
        "message": message
    })


# ---------------- TODAY SUMMARY ----------------
@app.route('/today_summary')
def today_summary():

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    today = datetime.now().strftime("%Y-%m-%d")

    c.execute("""
        SELECT COUNT(DISTINCT reg_no)
        FROM attendance
        WHERE date=?
    """, (today,))

    present = c.fetchone()[0]

    conn.close()

    return jsonify({
        "present_today": present
    })


# ---------------- RUN SERVER ----------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)