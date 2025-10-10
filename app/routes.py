# /app/routes.py

import json
import cv2
import os 
import threading 
from flask import render_template, redirect, url_for, Response, request, jsonify, flash, send_from_directory
from . import app
from flask_login import login_user, logout_user, login_required, current_user
from modules.camera import Camera
from modules.motion_detector import check_person_detection 
from modules.recording import save_frame_recording
from modules.recording import stop_recording
from modules.recording import is_recording
from modules.alarm import Alarm
from modules.scheduler import iniciar_scheduler_en_thread
from modules.scheduler import cargar_tareas
from modules.scheduler import eliminar_tarea
from modules.scheduler import agregar_tarea
from modules.scheduler import cargar_camaras_y_parametros, obtener_parametros_permitidos
import datetime
import time
import numpy as np
from modules.auth import User, validate_login, get_user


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
iniciar_scheduler_en_thread()

# Variables globales para estado de conexión y manipulación
CAMERA_STATUS = {}  # {camera_id: {"disconnected_since": None, "manipulated_since": None}}

def is_frame_manipulated(frame, threshold=0.9):
    """Devuelve True si una de las mitades del frame está tapada/pintada."""
    h, w = frame.shape[:2]
    mitad1 = frame[0:h//2, :]
    mitad2 = frame[h//2:, :]

    def check_manip(mitad):
        gray = cv2.cvtColor(mitad, cv2.COLOR_BGR2GRAY)
        # Considera "oscuro" si el pixel < 30, "claro" si > 225
        negros = np.mean(gray < 30)
        blancos = np.mean(gray > 225)
        return negros > threshold or blancos > threshold

    return check_manip(mitad1) or check_manip(mitad2)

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
    global PROCESSED_FRAMES, CAMERA_STATUS
    
    while True:
        try:
            cameras_data = load_cameras_from_json()
            now = time.time()
            
            for camera_id, camera in enumerate(camera_list):
                
                # get_frame() es NO BLOQUEANTE y retorna None si está offline o no hay frame.
                frame = camera.get_frame() 


                camera_info = cameras_data[camera_id]
                camera_name = camera_info.get('nombre', f'Cámara {camera_id + 1}')
                motion_enabled = camera_info.get('deteccion_movimiento', False)
                grabacion_enabled = camera_info.get('grabacion', False)
                sensibilidad = camera_info.get('sensibilidad', 65)
                disparo = camera_info.get('disparo', False)
                status = CAMERA_STATUS.setdefault(camera_id, {"disconnected_since": None, "manipulated_since": None, "alarm_trigger": None})

                # --- Detección de desconexión ---
                if frame is None and cameras[camera_id].is_firstconnected() == True:
                    if status["disconnected_since"] is None:
                        status["disconnected_since"] = now
                    elif now - status["disconnected_since"] > 30:
                        if disparo:
                            if status["alarm_trigger"] == None:
                                # alarm.trigger("Desconexión de cámara", camera_id)
                                status["alarm_trigger"] = True
                                print(f"[ALERTA] Cámara {camera_id} desconectada >30s")
                                Alarm().trigger_alarm("Cámara {camera_id} desconectada")
                else:
                    status["disconnected_since"] = None

                # --- Detección de manipulación ---
                if frame is not None and is_frame_manipulated(frame) and  cameras[camera_id].is_firstconnected() == True:
                    if status["manipulated_since"] is None:
                        status["manipulated_since"] = now
                    elif now - status["manipulated_since"] > 10:
                        if disparo:
                            if status["alarm_trigger"] == None:
                                status["alarm_trigger"] = True
                                # alarm.trigger("Manipulación de video", camera_id)
                                print(f"[ALERTA] Manipulación detectada en cámara {camera_id} >10s")
                                
                                Alarm().trigger_alarm("Manipulación detectada en cámara {camera_id}")
                else:
                    status["manipulated_since"] = None

                # if frame is None or camera_id >= len(cameras_data):
                #     # Si no hay frame (offline), limpiamos el frame cacheado y continuamos.
                #     PROCESSED_FRAMES.pop(camera_id, None)
                #     continue
                        

                if motion_enabled and alarm.get_state_alarm():
                    check_person_detection(frame, camera_id, camera_name, sensibilidad)

                if grabacion_enabled:                    
                    ## Convierte a BGR si el frame es de 1 canal
                    if frame is not None and (len(frame.shape) == 2 or frame.shape[2] == 1):
                        frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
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
                # ret, jpeg = cv2.imencode('.jpg', frame)
                # if ret:
                #     PROCESSED_FRAMES[camera_id] = jpeg.tobytes()

                if frame is not None:
                    if len(frame.shape) == 2 or frame.shape[2] == 1:
                        # Convertir de escala de grises a BGR
                        frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
                    ret, jpeg = cv2.imencode('.jpg', frame)
                    if ret:
                        PROCESSED_FRAMES[camera_id] = jpeg.tobytes()
                else:
                    PROCESSED_FRAMES.pop(camera_id, None)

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
        
        time.sleep(0.1) 


def aplicar_cambio_parametro(camara_id, parametro, valor):
    try:
        with open(CAMERA_JSON_PATH, "r") as f:
            camaras = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        print("No se pudo cargar cameras.json")
        return False

    camara_id = int(camara_id)
    if not (0 <= camara_id < len(camaras)):
        print("ID de cámara inválido")
        return False

    # Convertir valor a tipo correcto
    if parametro in ["grabacion", "deteccion_movimiento"]:
        valor = True if str(valor).lower() == "true" else False
    elif parametro == "sensibilidad":
        valor = int(valor)

    camaras[camara_id][parametro] = valor

    with open(CAMERA_JSON_PATH, "w") as f:
        json.dump(camaras, f, indent=4)

    # 2. Actualizar variable global cameras en routes.py
    try:
        from app.routes import cameras, initialize_cameras
        cameras[camara_id].config[parametro] = valor
        # Si el parámetro afecta el funcionamiento inmediato, puedes recargar la cámara:
        # cameras = initialize_cameras()
    except Exception as e:
        print(f"No se pudo actualizar la variable global cameras: {e}")

    print(f"Parámetro '{parametro}' de la cámara {camara_id} actualizado a {valor}")
    return True

def get_grabaciones_size():
    grabaciones_dir = os.path.join(os.path.dirname(__file__), '..', 'grabaciones')
    total_size = 0
    for dirpath, dirnames, filenames in os.walk(grabaciones_dir):
        for f in filenames:
            fp = os.path.join(dirpath, f)
            if os.path.isfile(fp):
                total_size += os.path.getsize(fp)
    # Formatea a GB, MB, etc.
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if total_size < 1024:
            return f"{total_size:.2f} {unit}"
        total_size /= 1024
    return f"{total_size:.2f} PB"

@app.route('/')
@login_required
def index():
    current_time = get_current_datetime()
    
    # Corregido: Calculamos la cuenta para el template
    total_camera_count = len(cameras) 
    espacio_grabaciones = get_grabaciones_size()
    alarma_activada= alarm.get_state_alarm()
    return render_template('index.html',
                           current_time=current_time,
                           cameras=cameras,
                           camera_count=total_camera_count,
                           alarma_activada=alarma_activada,
                           espacio_grabaciones=espacio_grabaciones)


@app.route('/view')
@login_required
def camera_view():
    return render_template('view.html', cameras=enumerate(cameras))

@app.route('/camera_feed/<int:camera_id>')
@login_required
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
@login_required
def camera_management():
    cameras_data = load_cameras_from_json()
    return render_template('camera_management.html', cameras_data=cameras_data)


@app.route('/add-edit-camera', methods=['POST'])
@login_required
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
@login_required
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
@login_required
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
@login_required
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
@login_required
def detection_history():
    """Muestra la tabla de eventos de detección."""
    event_log = load_event_log()
    return render_template('detection_history.html', events=event_log)

@app.route('/temp_captures/<filename>')
@login_required
def serve_capture(filename):
    """Sirve las imágenes de detección guardadas."""
    return send_from_directory(CAPTURE_DIR, filename)

@app.route('/delete-event/<int:index>', methods=['POST'])
@login_required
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
@login_required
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

@app.route('/programar')
@login_required
def tareas():
    return render_template('tareas.html')

@app.route('/opciones-tareas')
@login_required
def opciones_tareas():
    camaras = cargar_camaras_y_parametros()
    parametros = obtener_parametros_permitidos()
    # Solo enviamos id y nombre de cada cámara
    camaras_simple = [{"id": c["id"], "nombre": c["nombre"]} for c in camaras]
    return jsonify({
        "camaras": camaras_simple,
        "parametros": parametros
    })
    
@app.route("/tareas", methods=["GET"])
@login_required
def listar_tareas():
    return jsonify(cargar_tareas())

@app.route("/tareas", methods=["POST"])
@login_required
def agregar_tarea_route():
    tarea = request.json
    agregar_tarea(tarea)  # Esta sí es la función importada del scheduler
    return jsonify({"ok": True})

@app.route("/tareas/<int:idx>", methods=["DELETE"])
@login_required
def eliminar_tarea_route(idx):
    eliminar_tarea(idx)
    return jsonify({"ok": True})

@app.route('/recordings')
@login_required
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
@login_required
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

@app.route('/toggle-alarm', methods=['POST'])
@login_required
def toggle_alarm():
    state = request.form.get('state')
    if state == 'on':
        alarm.set_alarm(True)
        flash("Alarma ACTIVADA.", "success")
    else:
        alarm.set_alarm(False)
        flash("Alarma DESACTIVADA.", "success")
    return redirect(url_for('index'))

@app.route('/reset-alarm', methods=['POST'])
@login_required
def reset_alarm_camera():
    alarm.reset_alarm()
    flash(f"Reset de alarma de central", "success")
    return redirect(url_for('index'))

@app.route('/reset-system', methods=['POST'])
@login_required
def reset_system():
    global cameras, detection_thread, alarm

    # 1. Detener cámaras y hilos de detección
    for cam in cameras:
        cam.stop()
    if detection_thread and detection_thread.is_alive():
        # No hay método estándar para detener un thread en Python,
        # pero puedes dejar que termine solo si usas un flag de control.
        pass

    # 2. Detener alarma si tiene método stop
    if hasattr(alarm, "stop"):
        alarm.stop()

    # 3. Volver a crear la instancia de alarma y reiniciar cámaras
    alarm = Alarm()
    cameras = initialize_cameras()
    flash(f"Reset de systema realizado con exito", "success")
    return redirect(url_for('index'))

@app.route('/firebase-messaging-sw.js')
def service_worker():
    from flask import send_from_directory
    return send_from_directory(
        os.path.join(app.root_path, '..'),  # un nivel arriba de /app/
        'firebase-messaging-sw.js',
        mimetype='application/javascript'
    )

@app.route('/subscribe', methods=['POST'])
@login_required
def subscribe():
    data = request.get_json()
    token = data.get('token')
    username = current_user.id
    if not token or not username:
        return jsonify({'success': False, 'error': 'No token or username provided'}), 400

    tokens_file = 'fcm_tokens.json'
    try:
        with open(tokens_file, 'r') as f:
            tokens = json.load(f)
    except Exception:
        tokens = []

    # tokens será una lista de dicts: [{ "username": ..., "token": ... }]
    if not any(t['token'] == token for t in tokens):
        tokens.append({'username': username, 'token': token})
        with open(tokens_file, 'w') as f:
            json.dump(tokens, f)

    return jsonify({'success': True})

@app.route('/unsubscribe', methods=['POST'])
@login_required
def unsubscribe():
    data = request.get_json()
    token = data.get('token')
    username = current_user.id
    if not token or not username:
        return jsonify({'success': False, 'error': 'No token or username provided'}), 400

    tokens_file = 'fcm_tokens.json'
    try:
        with open(tokens_file, 'r') as f:
            tokens = json.load(f)
    except Exception:
        tokens = []

    # Elimina el token para ese usuario
    tokens = [t for t in tokens if not (t['token'] == token and t['username'] == username)]
    with open(tokens_file, 'w') as f:
        json.dump(tokens, f)

    return jsonify({'success': True})

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = validate_login(username, password)
        if user:
            login_user(user)
            return redirect(url_for('index'))
        else:
            flash('Usuario o contraseña incorrectos', 'error')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Sesión cerrada.', 'success')
    return redirect(url_for('login'))