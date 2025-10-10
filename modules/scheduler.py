import schedule
import time
import json
import threading
import os
from datetime import datetime
import sys


TAREAS_JSON = "tareas.json"
CAMERAS_JSON = os.path.join(os.path.dirname(__file__), '..', 'cameras.json')

# Parámetros permitidos y sus valores posibles
PARAMETROS_PERMITIDOS = {
    "grabacion": [True, False],
    "deteccion_movimiento": [True, False],
    "sensibilidad": list(range(0, 101))
}


def cargar_camaras_y_parametros():
    try:
        with open(CAMERAS_JSON, "r") as f:
            camaras = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        camaras = []
    cam_info = []
    for idx, cam in enumerate(camaras):
        cam_info.append({
            "id": idx,
            "nombre": cam.get("nombre", f"Camara {idx}"),
            "parametros": {k: v for k, v in cam.items() if k in PARAMETROS_PERMITIDOS}
        })
    return cam_info

def obtener_parametros_permitidos():
    return PARAMETROS_PERMITIDOS

def cambiar_parametro_camara(camara_id, parametro, valor):
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

    from app.routes import aplicar_cambio_parametro
    aplicar_cambio_parametro(camara_id, parametro, valor)

def cargar_tareas():
    try:
        with open(TAREAS_JSON, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []

def guardar_tareas(tareas):
    with open(TAREAS_JSON, "w") as f:
        json.dump(tareas, f, indent=2)

def programar_tarea(tarea):
    def tarea_func():
        cambiar_parametro_camara(
            tarea["camara_id"], tarea["parametro"], tarea["valor"]
        )
    if tarea["dia"] == "everyday":
        schedule.every().day.at(tarea["hora"]).do(tarea_func)
    else:
        getattr(schedule.every(), tarea["dia"]).at(tarea["hora"]).do(tarea_func)

def cargar_y_programar_todas():
    tareas = cargar_tareas()
    for tarea in tareas:
        programar_tarea(tarea)

def agregar_tarea(tarea):
    tareas = cargar_tareas()
    tareas.append(tarea)
    guardar_tareas(tareas)
    programar_tarea(tarea)

def eliminar_tarea(idx):
    tareas = cargar_tareas()
    if 0 <= idx < len(tareas):
        tareas.pop(idx)
        guardar_tareas(tareas)
        schedule.clear()  # Limpia todas las tareas programadas
        cargar_y_programar_todas()

def ejecutar_scheduler():
    # time.sleep(5)
    tareas = cargar_tareas()
    ahora = datetime.now()
    dia_actual = ahora.strftime("%A").lower()  # Ejemplo: 'monday'
    hora_actual = ahora.strftime("%H:%M")

    for tarea in tareas:
        # Verifica si la tarea es para hoy o para "everyday"
        if tarea["dia"] == "everyday" or tarea["dia"] == dia_actual:
            # Si la hora de la tarea es menor a la actual
            if tarea["hora"] < hora_actual:
                print(f"Ejecutando tarea pendiente: {tarea}")
                cambiar_parametro_camara(
                    tarea["camara_id"], tarea["parametro"], tarea["valor"]
                )
    
    cargar_y_programar_todas()
    while True:
        schedule.run_pending()
        time.sleep(1)

def iniciar_scheduler_en_thread():
    t = threading.Thread(target=ejecutar_scheduler, daemon=True)
    t.start()