# server.py (Updated Version)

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

# --- MODEL AND DEVICE INITIALIZATION ---
device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
print(f"Running on device: {device}")
mtcnn = MTCNN(image_size=160, margin=0, min_face_size=20, device=device, keep_all=False)
model = InceptionResnetV1(pretrained='vggface2').eval().to(device)

# --- FLASK APP SETUP ---
app = Flask(__name__, static_folder='.', static_url_path='')
CORS(app)

# --- DATABASE HELPER FUNCTION ---
def load_known_embeddings():
    db_path = 'data/attendance1.db'
    if not os.path.exists(db_path):
        return np.array([]), [], []
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    try:
        c.execute("SELECT name, reg_no, embedding FROM faces")
        data = c.fetchall()
    except sqlite3.OperationalError:
        return np.array([]), [], []
    finally:
        conn.close()
    known_embeddings, known_names, known_regs = [], [], []
    for name, reg_no, embedding_blob in data:
        embedding = np.frombuffer(embedding_blob, dtype=np.float32).reshape(1, -1)
        known_embeddings.append(embedding)
        known_names.append(name)
        known_regs.append(reg_no)
    print(f"[INFO] Loaded {len(known_names)} known faces from the database.")
    if len(known_embeddings) == 0:
        return np.array([]), [], []
    return np.vstack(known_embeddings), known_names, known_regs

known_embeddings, known_names, known_regs = load_known_embeddings()

# --- HELPER FUNCTIONS FOR FACE PROCESSING ---
def process_face_and_return_data(image_file):
    try:
        img_bytes = image_file.read()
        img = Image.open(io.BytesIO(img_bytes)).convert('RGB')
        boxes, _ = mtcnn.detect(img)
        if boxes is None:
            return {"name": "No face detected", "reg_no": "N/A", "box_color": "red"}
        face_tensor = mtcnn(img)
        if face_tensor is None:
            return {"name": "Face tensor not created", "reg_no": "N/A", "box_color": "red"}
        face_embedding = model(face_tensor.unsqueeze(0).to(device)).detach().cpu().numpy()
        if known_embeddings.shape[0] > 0:
            similarities = cosine_similarity(face_embedding, known_embeddings)[0]
            best_match_idx = np.argmax(similarities)
            if similarities[best_match_idx] > 0.7:
                return {
                    "name": known_names[best_match_idx],
                    "reg_no": known_regs[best_match_idx],
                    "box_color": "green"
                }
        return {"name": "Unknown", "reg_no": "N/A", "box_color": "red"}
    except Exception as e:
        print(f"[ERROR] Error processing image: {e}")
        return None

# MODIFIED for offline mode
def handle_attendance(endpoint, image_file):
    data = process_face_and_return_data(image_file)
    if data is None or data['box_color'] == 'red':
        return jsonify({"message": "Face not recognized.", "recognized_id": "N/A", "box_color": 'red'})

    conn = sqlite3.connect('data/attendance1.db')
    c = conn.cursor()
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M:%S")
    c.execute("SELECT type FROM attendance WHERE reg_no = ? AND date = ? AND mode = 'offline' ORDER BY id DESC LIMIT 1", (data['reg_no'], date_str))
    last_record = c.fetchone()
    message = ""
    last_state = last_record[0] if last_record else None
    
    if endpoint == '/mark_in':
        if not last_state or last_state == 'out':
            c.execute("INSERT INTO attendance (reg_no, name, type, time, date, mode) VALUES (?, ?, ?, ?, ?, ?)",
                      (data['reg_no'], data['name'], 'in', time_str, date_str, 'offline'))
            message = f"IN attendance marked for {data['name']}."
        else:
            message = f"{data['name']} is already checked IN."
            data['box_color'] = 'orange'
    elif endpoint == '/mark_out':
        if last_state == 'in':
            c.execute("INSERT INTO attendance (reg_no, name, type, time, date, mode) VALUES (?, ?, ?, ?, ?, ?)",
                      (data['reg_no'], data['name'], 'out', time_str, date_str, 'offline'))
            message = f"OUT attendance marked for {data['name']}."
        else:
            message = f"{data['name']} needs to check IN first."
            data['box_color'] = 'orange'
            
    conn.commit()
    conn.close()
    return jsonify({"message": message, "recognized_id": f"{data['name']} ({data['reg_no']})", "box_color": data['box_color']})


# --- API ENDPOINTS / ROUTES ---
@app.route('/')
def home():
    return send_from_directory(app.static_folder, 'index.html')

@app.route('/<path:filename>')
def serve_static(filename):
    return send_from_directory(app.static_folder, filename)

@app.route('/mark_in', methods=['POST'])
def mark_in():
    if 'image' not in request.files: return jsonify({"message": "No image file provided."}), 400
    return handle_attendance('/mark_in', request.files['image'])

@app.route('/mark_out', methods=['POST'])
def mark_out():
    if 'image' not in request.files: return jsonify({"message": "No image file provided."}), 400
    return handle_attendance('/mark_out', request.files['image'])

@app.route('/get_history/<reg_no>', methods=['GET'])
def get_history(reg_no):
    # This can be enhanced later to show 'mode' as well
    conn = sqlite3.connect('data/attendance1.db')
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("SELECT reg_no, name, type, time, date, mode FROM attendance WHERE reg_no = ? ORDER BY date DESC, time DESC", (reg_no,))
    records = c.fetchall()
    conn.close()
    return jsonify([dict(row) for row in records])

# NEW ENDPOINT for online verification
@app.route('/mark_online', methods=['POST'])
def mark_online():
    if 'image' not in request.files or 'reg_no' not in request.form:
        return jsonify({"message": "Missing image or registration number.", "success": False}), 400
    
    image_file = request.files['image']
    reg_no_from_student = request.form['reg_no']
    
    # Process the face from the image
    recognized_data = process_face_and_return_data(image_file)
    
    if recognized_data is None or recognized_data['box_color'] == 'red':
        return jsonify({"message": "Face not recognized.", "success": False})

    # VERIFY: Does the recognized face match the registration number sent by the student?
    if recognized_data['reg_no'] != reg_no_from_student:
        return jsonify({"message": "Face does not match the registration number.", "success": False})

    # If they match, mark attendance
    conn = sqlite3.connect('data/attendance1.db')
    c = conn.cursor()
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    
    # Check if online attendance was already marked for today
    c.execute("SELECT id FROM attendance WHERE reg_no = ? AND date = ? AND mode = 'online'", (reg_no_from_student, date_str))
    already_marked = c.fetchone()
    
    if already_marked:
        message = f"Presence re-verified for {recognized_data['name']} at {now.strftime('%H:%M:%S')}."
    else:
        # First verification of the day, insert a new record
        time_str = now.strftime("%H:%M:%S")
        c.execute("INSERT INTO attendance (reg_no, name, type, time, date, mode) VALUES (?, ?, ?, ?, ?, ?)",
                  (reg_no_from_student, recognized_data['name'], 'present', time_str, date_str, 'online'))
        conn.commit()
        message = f"Attendance marked for {recognized_data['name']}. You are now checked in."
        
    conn.close()
    return jsonify({"message": message, "success": True})


# --- RUN THE APP ---
if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)