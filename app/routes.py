# /app/routes.py

import json
import cv2
import os 
import threading 
from flask import render_template, redirect, url_for, Response, request, jsonify, flash, send_from_directory
from . import app 
from modules.camera import Camera
from modules.motion_detector import check_person_detection 
from modules.recording import save_frame_recording
from modules.recording import stop_recording
from modules.recording import is_recording
from modules.alarm import Alarm
import datetime
import time

# --- CONFIGURACIÓN ---
CAMERA_JSON_PATH = os.path.join(os.path.dirname(__file__), '..', 'cameras.json')
POLYGONS_JSON_PATH = os.path.join(os.path.dirname(__file__), '..', 'polygons.json')
LOG_FILE_PATH = os.path.join(os.path.dirname(__file__), '..', 'detection_log.json')
CAPTURE_DIR = os.path.join(os.path.dirname(__file__), '..', 'temp_captures') 


# --- VARIABLES GLOBALES (Inicializadas para evitar NameError) ---
cameras = [] # Lista de objetos Camera.
detection_thread = None # Hilo para la detección continua.
PROCESSED_FRAMES = {} # {camera_id: frame_jpeg_bytes}

alarm = Alarm() # Instancia global de la alarma

# --- Funciones de Utilidad (load/save) ---
def load_cameras_from_json():
    if not os.path.exists(CAMERA_JSON_PATH):
        return []
    try:
        with open(CAMERA_JSON_PATH, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return []

def save_cameras_to_json(cameras_data):
    with open(CAMERA_JSON_PATH, 'w') as f:
        json.dump(cameras_data, f, indent=4)

def load_polygons():
    if not os.path.exists(POLYGONS_JSON_PATH):
        return {}
    try:
        with open(POLYGONS_JSON_PATH, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return {}

def save_polygons(polygons_data):
    with open(POLYGONS_JSON_PATH, 'w') as f:
        json.dump(polygons_data, f, indent=4)

def load_event_log():
    """Carga el historial de detecciones."""
    if not os.path.exists(LOG_FILE_PATH):
        return []
    try:
        with open(LOG_FILE_PATH, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return []
    
def save_event_log(log_data):
    """Guarda el historial de detecciones."""
    try:
        with open(LOG_FILE_PATH, 'w') as f:
            json.dump(log_data, f, indent=4)
    except Exception as e:
        print(f"Error al guardar el log: {e}")

def delete_capture_file(filename):
    """Elimina el archivo de imagen de captura si existe."""
    filepath = os.path.join(CAPTURE_DIR, filename)
    if os.path.exists(filepath):
        try:
            os.remove(filepath)
            return True
        except OSError as e:
            print(f"Error al eliminar el archivo {filename}: {e}")
            return False
    return False


# --- HILO DE DETECCIÓN CONTINUA ---

def detection_loop(camera_list):
    """
    Bucle infinito que ejecuta la detección en segundo plano para todas las cámaras.
    """
    global PROCESSED_FRAMES
    
    while True:
        try:
            cameras_data = load_cameras_from_json()
            
            for camera_id, camera in enumerate(camera_list):
                
                # get_frame() es NO BLOQUEANTE y retorna None si está offline o no hay frame.
                frame = camera.get_frame() 
                
                if frame is None or camera_id >= len(cameras_data):
                    # Si no hay frame (offline), limpiamos el frame cacheado y continuamos.
                    PROCESSED_FRAMES.pop(camera_id, None)
                    continue
                        
                camera_info = cameras_data[camera_id]
                camera_name = camera_info.get('nombre', f'Cámara {camera_id + 1}')
                motion_enabled = camera_info.get('deteccion_movimiento', False)
                grabacion_enabled = camera_info.get('grabacion', False)
                sensibilidad = camera_info.get('sensibilidad', 65)

                if motion_enabled and alarm.get_state_alarm():
                    check_person_detection(frame, camera_id, camera_name, sensibilidad)

                if grabacion_enabled:                    
                    # Si save_frame_recording retorna True, significa que se alcanzó el tamaño máximo
                    # y el archivo fue detenido (rotado).
                    if save_frame_recording(camera_id, camera_info, frame):
                         # Inmediatamente después de la rotación forzada, volvemos a llamar 
                         # para que inicie la grabación del siguiente archivo del buffer circular.
                         save_frame_recording(camera_id, camera_info, frame)
                else:
                    if is_recording(camera_id, camera_info):
                        print(f"[{camera_name}] Grabación deshabilitada en la configuración. Deteniendo el archivo activo.")
                        stop_recording(camera_id)
                        
                        
                # 4. Guardar el frame (procesado o no) para el streaming web
                ret, jpeg = cv2.imencode('.jpg', frame)
                if ret:
                    PROCESSED_FRAMES[camera_id] = jpeg.tobytes()

            time.sleep(0.01)
            
        except Exception as e:
            print(f"Error en el bucle de detección: {e}")
            time.sleep(1)


# --- FUNCIÓN DE INICIALIZACIÓN (Reinicia el sistema) ---

def initialize_cameras():
    """Detiene las cámaras existentes y las reinicia con la nueva configuración."""
    global cameras, detection_thread
    
    # 1. Detener todas las cámaras existentes y limpiar la lista
    for cam in cameras: 
        cam.stop() 
    
    # 2. Cargar la configuración
    cameras_info = load_cameras_from_json()

    # 3. Conectar y crear nuevos objetos Camera
    new_cameras = []
    for cam_info in cameras_info:
        camera = Camera(cam_info)
        # 🚨 connect() ahora solo INICIA el hilo, no espera la conexión.
        camera.connect() 
        new_cameras.append(camera)

    # 4. Iniciar el hilo de detección global
    if detection_thread is None or not detection_thread.is_alive():
         detection_thread = threading.Thread(target=detection_loop, args=(new_cameras,), daemon=True)
         detection_thread.start()

    return new_cameras

# --- INICIALIZACIÓN GLOBAL FINAL ---
cameras = initialize_cameras() 


# --- FUNCIÓN GENERADORA Y RUTAS ---

def get_current_datetime():
    now = datetime.datetime.now()
    return now.strftime("%Y-%m-%d %H:%M:%S")

def gen(camera_id): 
    """Generador que consume frames YA PROCESADOS del hilo de detección."""
    while True:
        jpeg_bytes = PROCESSED_FRAMES.get(camera_id)
        
        if jpeg_bytes is not None:
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + jpeg_bytes + b'\r\n')
        
        time.sleep(0.05) 

@app.route('/')
def index():
    current_time = get_current_datetime()
    
    # Corregido: Calculamos la cuenta para el template
    total_camera_count = len(cameras) 

    return render_template('index.html', 
                           current_time=current_time, 
                           cameras=cameras,
                           camera_count=total_camera_count)


@app.route('/view')
def camera_view():
    return render_template('view.html', cameras=enumerate(cameras))

@app.route('/camera_feed/<int:camera_id>')
def camera_feed(camera_id):
    if 0 <= camera_id < len(cameras):
        # Restricción de acceso 1: Si no hay conexión (is_connected = False)
        if not cameras[camera_id].is_connected():
            return "Cámara desconectada o cargando. Reintentando...", 404 
            
        return Response(gen(camera_id), mimetype='multipart/x-mixed-replace; boundary=frame')
    else:
        return "Cámara no encontrada", 404

# --- RUTAS DE GESTIÓN DE CÁMARAS ---

@app.route('/camera-management')
def camera_management():
    cameras_data = load_cameras_from_json()
    return render_template('camera_management.html', cameras_data=cameras_data)


@app.route('/add-edit-camera', methods=['POST'])
def add_edit_camera():
    
    camera_id = request.form.get('camera_id') 
    ip = request.form['ip']
    port = int(request.form['port'])
    username = request.form['username']
    password = request.form['password']

    nombre = request.form['nombre']
    grabacion = request.form.get('grabacion') == 'on'
    deteccion_movimiento = request.form.get('deteccion_movimiento') == 'on'
    sensibilidad = int(request.form['sensibilidad'])
    tamano_maximo = int(request.form['tamano_maximo'])
    disparo = request.form.get('disparo') == 'on'
    
    cameras_data = load_cameras_from_json()

    new_camera_data = {
        'nombre': nombre,
        'ip': ip,
        'port': port,
        'username': username,
        'password': password,
        'grabacion': grabacion,
        'deteccion_movimiento': deteccion_movimiento,
        'sensibilidad': sensibilidad,
        'tamano_maximo': tamano_maximo,
        'disparo': disparo
    }

    if camera_id is not None and camera_id.isdigit():
        idx = int(camera_id)
        if 0 <= idx < len(cameras_data):
            cameras_data[idx] = new_camera_data
    else:
        cameras_data.append(new_camera_data)

    save_cameras_to_json(cameras_data)
    
    global cameras 
    cameras = initialize_cameras() 

    return redirect(url_for('camera_management'))


@app.route('/delete-camera/<int:camera_id>', methods=['POST'])
def delete_camera(camera_id):
    cameras_data = load_cameras_from_json()
    
    if 0 <= camera_id < len(cameras_data):
        cameras_data.pop(camera_id)
        save_cameras_to_json(cameras_data)
        
        global cameras 
        cameras = initialize_cameras() 
        
    return redirect(url_for('camera_management'))

# --- RUTAS DE ZONA DE DETECCIÓN ---

@app.route('/camera-zone/<int:camera_id>')
def camera_zone(camera_id):
    cameras_data = load_cameras_from_json()
    if camera_id >= len(cameras_data):
        return "Cámara no encontrada", 404
        
    # Restricción de acceso 2: Si no hay conexión, no se permite configurar la zona
    if not cameras[camera_id].is_connected():
        # 🚨 Asegúrate de usar .get_name() del objeto Camera, no la lista de datos JSON
        cam_name = cameras[camera_id].get_name() 
        flash(f"La cámara {cam_name} está OFFLINE. Conéctela para configurar la zona de detección.", 'error')
        return redirect(url_for('camera_management'))

    camera_info = cameras_data[camera_id]
    polygons = load_polygons()
    existing_polygon = polygons.get(str(camera_id), []) 

    return render_template('camera_zone.html', 
                            camera_id=camera_id, 
                            camera_name=camera_info.get('nombre', f'Cámara {camera_id + 1}'),
                            existing_polygon=existing_polygon)


@app.route('/save-zone/<int:camera_id>', methods=['POST'])
def save_zone(camera_id):
    try:
        data = request.get_json()
        if not data or 'polygon' not in data:
            return jsonify({'success': False, 'message': 'Datos de polígono faltantes'}), 400

        polygon_points = data['polygon'] 
        polygons = load_polygons()
        polygons[str(camera_id)] = polygon_points
        save_polygons(polygons)

        return jsonify({'success': True, 'message': f'Zona de detección guardada para la cámara {camera_id + 1}'})

    except Exception as e:
        print(f"Error al guardar zona: {e}")
        return jsonify({'success': False, 'message': f'Error interno: {str(e)}'}), 500

@app.route('/detection-history')
def detection_history():
    """Muestra la tabla de eventos de detección."""
    event_log = load_event_log()
    return render_template('detection_history.html', events=event_log)

@app.route('/temp_captures/<filename>')
def serve_capture(filename):
    """Sirve las imágenes de detección guardadas."""
    return send_from_directory(CAPTURE_DIR, filename)

@app.route('/delete-event/<int:index>', methods=['POST'])
def delete_event(index):
    """Elimina un evento del log por índice y su imagen si se solicita."""
    log = load_event_log()
    
    # Obtener si se debe eliminar el archivo (checkbox)
    delete_file = request.form.get('delete_file') == 'true'

    if 0 <= index < len(log):
        event = log.pop(index)
        
        if delete_file and 'capture_file' in event:
            delete_capture_file(event['capture_file'])
        
        save_event_log(log)
        flash(f"Evento de la cámara '{event.get('camera_name', 'Desconocida')}' del {event['timestamp']} eliminado.", 'success')
    
    return redirect(url_for('detection_history'))


@app.route('/clear-history', methods=['POST'])
def clear_history():
    """Elimina todos los eventos del log, con opción de eliminar las imágenes."""
    log = load_event_log()
    delete_files = request.form.get('delete_files') == 'true'
    
    if delete_files:
        for event in log:
            if 'capture_file' in event:
                delete_capture_file(event['capture_file'])
        
        # Opcional: Eliminar la carpeta y recrearla para asegurar que todo se fue
        if os.path.exists(CAPTURE_DIR):
             import shutil
             shutil.rmtree(CAPTURE_DIR)
             os.makedirs(CAPTURE_DIR, exist_ok=True)
        
    save_event_log([]) # Guardar un log vacío
    
    if delete_files:
        flash("Historial de eventos y todas las imágenes de captura eliminadas.", 'success')
    else:
        flash("Historial de eventos vaciado (las imágenes permanecen en el servidor).", 'success')
        
    return redirect(url_for('detection_history'))

@app.route('/recordings')
def recordings():
    """Muestra la interfaz de grabaciones, agrupadas por cámara."""
    
    global cameras 
    recordings_data = []
    
    for cam in cameras: 
        if cam.config.get('grabacion'):
            recordings_data.append({
                'camera_name': cam.config['nombre'],
                'camera_id': cam.id,
                # Accede a la propiedad de Camera (que llama a get_recording_info en recording.py)
                'log': cam.recording_log, 
                'folder_path': cam.camera_folder 
            })
            
    return render_template('recordings.html', recordings=recordings_data, os=os)

@app.route('/recordings/download/<int:camera_id>/<filename>')
def download_recording(camera_id, filename):
    """Permite la descarga de un archivo de grabación."""
    
    global cameras
    cam = next((c for c in cameras if c.id == camera_id), None)
    
    if not cam:
        flash("Cámara no encontrada.", 'error')
        return redirect(url_for('recordings'))
        
    camera_folder = cam.camera_folder 
    
    try:
        return send_from_directory(
            camera_folder, 
            filename, 
            as_attachment=True
        )
    except FileNotFoundError:
        flash(f"El archivo {filename} no fue encontrado.", 'error')
        return redirect(url_for('recordings'))