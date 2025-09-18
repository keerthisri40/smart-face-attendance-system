import cv2
import torch
import sqlite3
import numpy as np
from facenet_pytorch import MTCNN, InceptionResnetV1
import os
import time

# --- INITIALIZATION ---
device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
mtcnn = MTCNN(image_size=160, margin=0, min_face_size=20, device=device, keep_all=False)
model = InceptionResnetV1(pretrained='vggface2').eval().to(device)
DB_PATH = 'data/attendance1.db'
SAMPLE_COUNT = 50

# --- MAIN FUNCTION ---
def register_new_face():
    # Get user input
    name = input("Enter the person's name: ")
    reg_no = input("Enter the person's registration number: ")

    if not name or not reg_no:
        print("[ERROR] Name and registration number cannot be empty.")
        return

    # Start webcam
    cap = cv2.VideoCapture(0)
    print("[INFO] Webcam opened. Please look at the camera and hold still.")
    
    embeddings_list = []
    last_capture_time = time.time()

    while len(embeddings_list) < SAMPLE_COUNT:
        ret, frame = cap.read()
        if not ret:
            print("[ERROR] Failed to capture frame.")
            break
        
        # Detect face
        img_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        face_tensor = mtcnn(img_rgb)
        
        # We only capture a sample if a face is detected and it's been a moment since the last capture
        current_time = time.time()
        if face_tensor is not None and (current_time - last_capture_time) > 0.1: # At most 10 frames per second
            
            # Get embedding for the detected face
            embedding = model(face_tensor.unsqueeze(0).to(device)).detach().cpu().numpy()
            embeddings_list.append(embedding)
            last_capture_time = current_time
            
            # Visual feedback
            print(f"[INFO] Sample {len(embeddings_list)}/{SAMPLE_COUNT} captured.")
            
        # Display progress on the screen
        progress_text = f"Samples: {len(embeddings_list)} / {SAMPLE_COUNT}"
        cv2.putText(frame, progress_text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv2.putText(frame, "Hold still...", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv2.imshow('Register Face', frame)
        
        # Allow quitting with 'q' key
        if cv2.waitKey(1) & 0xFF == ord('q'):
            print("[INFO] Registration cancelled by user.")
            cap.release()
            cv2.destroyAllWindows()
            return

    cap.release()
    cv2.destroyAllWindows()

    if len(embeddings_list) < SAMPLE_COUNT:
        print("[ERROR] Could not collect enough samples. Please try again.")
        return

    # --- Process and Save the Embedding ---
    try:
        # Calculate the average embedding for greater accuracy
        final_embedding = np.mean(embeddings_list, axis=0)
        
        # Save to database
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO faces (name, reg_no, embedding) VALUES (?, ?, ?)",
                       (name, reg_no, final_embedding.tobytes()))
        conn.commit()
        conn.close()
        print(f"\n[SUCCESS] Face for {name} ({reg_no}) saved successfully!")

    except Exception as e:
        print(f"[ERROR] Could not save to database: {e}")

if __name__ == '__main__':
    if not os.path.exists(DB_PATH):
        print("[ERROR] Database not found. Please run reset_db.py first.")
    else:
        register_new_face()