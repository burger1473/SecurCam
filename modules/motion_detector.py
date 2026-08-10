# /modules/motion_detector.py

import cv2
import numpy as np
import json
import os
import time 
from ultralytics import YOLO 
from datetime import datetime 
from .alarm import Alarm

# --- CONFIGURACIÓN DE RUTAS Y MODELO ---
BASE_DIR = os.path.join(os.path.dirname(__file__), '..') 
POLYGONS_PATH = os.path.join(BASE_DIR, 'polygons.json') 
CAPTURE_DIR = os.path.join(BASE_DIR, 'temp_captures') 
LOG_FILE_PATH = os.path.join(BASE_DIR, 'detection_log.json') 

os.makedirs(CAPTURE_DIR, exist_ok=True) 

YOLO_MODEL = YOLO('yolov8n.pt') 
PERSON_CLASS_ID = 0 

# --- VARIABLES GLOBALES DE CONTROL (Persistentes) ---
LAST_FRAME_GRAY = {} 
FRAME_DIFFERENCE_THRESHOLD = 20 

LAST_CAPTURE_TIME = {} 
COOLDOWN_PERIOD_SECONDS = 2.0 

DETECTION_START_TIME = {} 
REQUIRED_PERSISTENCE_SECONDS = 1.0 

# --- Funciones de Utilidad (Log y Polígonos) ---

def load_polygons():
    if not os.path.exists(POLYGONS_PATH):
        return {}
    try:
        with open(POLYGONS_PATH, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return {}

def load_event_log():
    if not os.path.exists(LOG_FILE_PATH):
        return []
    try:
        with open(LOG_FILE_PATH, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return []

def log_detection_event(camera_id, camera_name, filename):
    log = load_event_log()
    
    # 1. Verificar si ya existe un evento con el mismo 'capture_file'
    # Esta verificación es crucial para evitar duplicados si el guardado se llama dos veces
    # accidentalmente para la misma imagen.
    for event in log:
        if event.get("capture_file") == filename:
            # Si el archivo ya existe en el log, salimos sin hacer nada.
            print(f"[{datetime.now().strftime('%H:%M:%S')}] INFO Cámara {camera_id+1}: Evento ya registrado para {filename}. Omitiendo log.")
            return

    # 2. Si no existe, creamos y agregamos el nuevo evento
    timestamp = datetime.now()
    new_event = {
        "timestamp": timestamp.strftime("%Y-%m-%d %H:%M:%S"),
        "camera_id": camera_id,
        "camera_name": camera_name,
        "event_type": "Persona Detectada",
        "capture_file": filename,
        "capture_path": f"/temp_captures/{filename}" 
    }
    
    log.insert(0, new_event)
    
    # 3. Mantenemos el log limitado a 1000 entradas
    if len(log) > 1000:
        log = log[:1000]
        
    # 4. Guardamos el archivo
    try:
        with open(LOG_FILE_PATH, 'w') as f:
            json.dump(log, f, indent=4)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] ALARMA Cámara {camera_id+1}: Evento registrado: {filename}")
    except Exception as e:
        print(f"Error al guardar el log de eventos: {e}")


# --- FUNCIÓN PRINCIPAL DE DETECCIÓN (SIN CAMBIOS) ---

def check_person_detection(frame, camera_id, camera_name, sensibility):
    """
    Combina YOLO, Persistencia (1s), Detección de Cambio de Frame (20%) y Cooldown (2s).
    """
    
    if frame is None:
        return False

    YOLO_CONFIDENCE_THRESHOLD = sensibility / 100.0 if sensibility > 0 else sensibility
    camera_id_str = str(camera_id)
    polygons_data = load_polygons()
    polygon_points = polygons_data.get(camera_id_str, [])
    
    frame_height, frame_width, _ = frame.shape
    current_time = time.time()
    
    # --- PREPROCESAMIENTO DE POLÍGONO (Necesario para la verificación de zona) ---
    pixel_polygon = []
    for p in polygon_points:
        x = int(p['x'] * frame_width)
        y = int(p['y'] * frame_height)
        pixel_polygon.append([x, y])
    
    polygon_np = np.array(pixel_polygon, np.int32)
    
    mask = np.zeros((frame_height, frame_width), dtype=np.uint8)
    if len(polygon_np) >= 3:
        cv2.fillPoly(mask, [polygon_np], 255) 
    
    # --- 1. PROCESAMIENTO INICIAL PARA DETECCIÓN DE CAMBIO (20%) ---
    current_frame_gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    
    motion_detected_20_percent = False
    
    if camera_id in LAST_FRAME_GRAY:
        prev_frame_gray = LAST_FRAME_GRAY[camera_id]
        
        if prev_frame_gray.shape == current_frame_gray.shape:
            frame_diff = cv2.absdiff(prev_frame_gray, current_frame_gray)
            _, thresh = cv2.threshold(frame_diff, 25, 255, cv2.THRESH_BINARY) 
            
            total_pixels = frame_height * frame_width
            changed_pixels = np.sum(thresh == 255)
            change_percentage = (changed_pixels / total_pixels) * 100
            
            if change_percentage > FRAME_DIFFERENCE_THRESHOLD:
                motion_detected_20_percent = True
            
    LAST_FRAME_GRAY[camera_id] = current_frame_gray


    # --- 2. CLASIFICACIÓN DE OBJETOS (YOLO) ---
    person_found_in_zone_in_this_frame = False 
    best_match_coords = None
    
    # OPTIMIZACIÓN CPU: Solo ejecutar YOLO si hay movimiento previo detectado
    if motion_detected_20_percent: 
        
        # Redimensionar fotograma a 320x320 para acelerar la inferencia en CPUs de bajos recursos
        input_yolo_size = (320, 320)
        resized_frame = cv2.resize(frame, input_yolo_size)
        scale_x = frame_width / input_yolo_size[0]
        scale_y = frame_height / input_yolo_size[1]

        results = YOLO_MODEL(resized_frame, verbose=False)

        for r in results:
            for box in r.boxes:
                class_id = int(box.cls.cpu().numpy()[0]) 
                confidence = box.conf.cpu().numpy()[0]
                
                if class_id == PERSON_CLASS_ID and confidence > YOLO_CONFIDENCE_THRESHOLD: 
                    
                    rx1, ry1, rx2, ry2 = box.xyxy[0].cpu().numpy().astype(int)
                    # Escalar coordenadas de vuelta al tamaño original
                    x1 = int(rx1 * scale_x)
                    y1 = int(ry1 * scale_y)
                    x2 = int(rx2 * scale_x)
                    y2 = int(ry2 * scale_y)

                    center_x = (x1 + x2) // 2
                    center_y = y2 

                    # Verificar Polígono
                    is_in_zone = (len(polygon_np) < 3) or \
                                 (center_x < frame_width and center_y < frame_height and mask[center_y, center_x] == 255)
                    
                    if is_in_zone:
                        person_found_in_zone_in_this_frame = True 
                        best_match_coords = (x1, y1, x2, y2)
                        
                        cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 255, 0), 1) 
                        break 
            
            if person_found_in_zone_in_this_frame:
                break 


    # --- 3. Lógica de Persistencia Basada en Tiempo y Cooldown ---
    
    if person_found_in_zone_in_this_frame:
        
        if camera_id not in DETECTION_START_TIME:
            DETECTION_START_TIME[camera_id] = current_time
        
        start_time = DETECTION_START_TIME[camera_id]
        time_elapsed = current_time - start_time
        
        if time_elapsed >= REQUIRED_PERSISTENCE_SECONDS:
            
            last_time = LAST_CAPTURE_TIME.get(camera_id, 0)
            
            if (current_time - last_time) > COOLDOWN_PERIOD_SECONDS:
                
                # --- ACCIÓN DE ALARMA (Guardar y Registrar) ---
                DETECTION_START_TIME.pop(camera_id, None) 
                LAST_CAPTURE_TIME[camera_id] = current_time
                
                if best_match_coords:
                     cv2.rectangle(frame, best_match_coords[:2], best_match_coords[2:], (0, 0, 255), 2)
                
                timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"cam_{camera_id+1}_{timestamp_str}.jpg"
                filepath = os.path.join(CAPTURE_DIR, filename)
                cv2.imwrite(filepath, frame)
                log_detection_event(camera_id, camera_name, filename)
                Alarm().trigger_alarm("Movimiento detectado en la cámara {camera_id+1}")
                
                return True 

    else:
        DETECTION_START_TIME.pop(camera_id, None)
        
    return False