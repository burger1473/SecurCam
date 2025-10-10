# /SecurCam/modules/recording.py

import cv2
import os
import json
from datetime import datetime

# --- Definiciones de Ruta y Estado Global ---
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORDINGS_DIR = os.path.join(BASE_DIR, 'grabaciones')
os.makedirs(RECORDINGS_DIR, exist_ok=True)

# Diccionario global para mantener el estado de grabación de cada cámara
# Estructura: {camera_id: {'writer': VideoWriter, 'file_path': str, 'index': int, 'frame_count': int, 'start_time': datetime}}
RECORDING_STATES = {}
LOGS_CACHE = {} # Cache para almacenar el log cargado y evitar lecturas constantes

# --- Constantes y Utilidades ---
MAX_FILES = 10
FPS = 20
FOURCC = cv2.VideoWriter_fourcc(*'XVID')

def get_camera_paths(camera_id, config):
    """Calcula las rutas de carpeta y log para una cámara."""
    sanitized_name = config['nombre'].replace(' ', '_').replace('/', '_')
    camera_folder = os.path.join(RECORDINGS_DIR, f"cam_{camera_id}_{sanitized_name}")
    log_file_path = os.path.join(camera_folder, 'record_log.json')
    os.makedirs(camera_folder, exist_ok=True)
    return camera_folder, log_file_path

def load_recording_log(camera_id, log_file_path):
    """Carga el log de grabaciones para determinar el próximo índice."""
    if camera_id in LOGS_CACHE:
        return LOGS_CACHE[camera_id]

    log = []
    current_file_index = 0
    if os.path.exists(log_file_path):
        try:
            with open(log_file_path, 'r') as f:
                log = json.load(f)
            if log:
                max_index = max(entry.get('file_index', -1) for entry in log)
                current_file_index = (max_index + 1) % MAX_FILES
        except (json.JSONDecodeError, FileNotFoundError):
            log = []
    
    LOGS_CACHE[camera_id] = {'log': log, 'index': current_file_index}
    return LOGS_CACHE[camera_id]

def save_recording_log(camera_id, new_entry=None):
    """Guarda el log de grabaciones, manteniendo el buffer circular."""
    if camera_id not in LOGS_CACHE:
        # Esto no debería pasar si se llama load_recording_log antes de grabar
        return 

    config = RECORDING_STATES[camera_id]['config']
    _, log_file_path = get_camera_paths(camera_id, config)
    
    state = LOGS_CACHE[camera_id]
    log = state['log']
    
    if new_entry:
        index_to_overwrite = new_entry['file_index']
        # Reemplaza la entrada antigua por la nueva (buffer circular)
        log = [entry for entry in log if entry.get('file_index') != index_to_overwrite]
        log.append(new_entry)
        log.sort(key=lambda x: x.get('file_index', 0))
        state['log'] = log

    try:
        with open(log_file_path, 'w') as f:
            json.dump(log, f, indent=4)
    except Exception as e:
        print(f"Error al guardar el log de grabación para cam {camera_id}: {e}")

def start_recording(camera_id, config, frame):
    """Inicializa VideoWriter para la grabación."""
    
    camera_folder, _ = get_camera_paths(camera_id, config)
    log_state = load_recording_log(camera_id, os.path.join(camera_folder, 'record_log.json'))
    
    # Índice rotatorio
    index = log_state['index']
    
    file_name = f"cam_{camera_id}_{index:02d}.avi"
    file_path = os.path.join(camera_folder, file_name)

    if frame is None:
        # print(f"[{config['nombre']}] No se puede iniciar grabación: frame es None")
        return False
    print(f"[{config['nombre']}] Iniciando nueva grabación.")
    height, width, _ = frame.shape
    frame_size = (width, height) 

    try:
        video_writer = cv2.VideoWriter(file_path, FOURCC, FPS, frame_size)
        
        # Guardar el estado
        RECORDING_STATES[camera_id] = {
            'writer': video_writer,
            'file_path': file_path,
            'index': index,
            'frame_count': 0,
            'start_time': datetime.now(),
            'config': config
        }
        
        print(f"[{config['nombre']}] Iniciando grabación: {file_name}")
        return True
        
    except Exception as e:
        print(f"[{config['nombre']}] Error al iniciar grabación: {e}")
        return False

def stop_recording(camera_id):
    """Detiene la grabación y guarda el registro en el log."""
    if camera_id not in RECORDING_STATES or RECORDING_STATES[camera_id]['writer'] is None:
        return None

    state = RECORDING_STATES[camera_id]
    state['writer'].release()
    state['writer'] = None
    
    end_time = datetime.now()
    duration = (end_time - state['start_time']).total_seconds()
    file_size_bytes = os.path.getsize(state['file_path']) if os.path.exists(state['file_path']) else 0
    
    log_entry = {
        'file_index': state['index'],
        'filename': os.path.basename(state['file_path']),
        'start_time': state['start_time'].strftime('%Y-%m-%d %H:%M:%S'),
        'end_time': end_time.strftime('%Y-%m-%d %H:%M:%S'),
        'duration_sec': round(duration, 2),
        'size_mb': round(file_size_bytes / (1024 * 1024), 2),
        'camera_name': state['config']['nombre']
    }
    
    save_recording_log(camera_id, log_entry)
    
    # Actualizar el índice en el cache para la próxima grabación
    log_state = LOGS_CACHE[camera_id]
    log_state['index'] = (log_state['index'] + 1) % MAX_FILES
    
    del RECORDING_STATES[camera_id] # Limpiar el estado activo
    
    print(f"[{state['config']['nombre']}] Grabación detenida. Próximo índice: {log_state['index']}")
    return log_entry

def save_frame_recording(camera_id, config, frame):
    """
    Escribe un frame en el archivo activo.
    Retorna True si la grabación fue detenida por rotación de tamaño.
    """
    
    is_recording = camera_id in RECORDING_STATES and RECORDING_STATES[camera_id]['writer'] is not None
    
    # Si la grabación no está activa, iniciarla (solo se hace una vez al inicio del evento)
    if not is_recording:
        # Si no hay movimiento o grabación continua habilitada, no deberíamos llegar aquí
        
        return start_recording(camera_id, config, frame) # Retorna True si inicia
    
    if frame is not None and (len(frame.shape) == 2 or frame.shape[2] == 1):
        frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
        
    state = RECORDING_STATES[camera_id]
    state['writer'].write(frame)
    state['frame_count'] += 1

    # Verificar tamaño cada 500 frames
    if state['frame_count'] % 500 == 0:
        max_file_size_mb = config['tamano_maximo'] / MAX_FILES
        current_size_bytes = os.path.getsize(state['file_path']) if os.path.exists(state['file_path']) else 0
        current_size_mb = current_size_bytes / (1024 * 1024)
        
        if current_size_mb >= max_file_size_mb:
            print(f"[{config['nombre']}] Límite de tamaño alcanzado. Rotando.")
            stop_recording(camera_id)
            return True # Indica que rotó y se detuvo
            
    return False # Continúa grabando

def get_recording_info(camera_id, config):
    """Obtiene el log y la ruta de la carpeta para la interfaz de usuario."""
    camera_folder, log_file_path = get_camera_paths(camera_id, config)
    log_state = load_recording_log(camera_id, log_file_path)
    return log_state['log'], camera_folder

def is_recording(camera_id, config):
    """
    Devuelve si esta grabando o no.
    """
    
    return camera_id in RECORDING_STATES and RECORDING_STATES[camera_id]['writer'] is not None