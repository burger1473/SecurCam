# /modules/camera.py

import cv2
import time
import threading # 🚨 NECESARIO PARA OPERACIONES ASÍNCRONAS
from urllib.parse import quote

class Camera:
    def __init__(self, cam_info):
        self.ip = cam_info['ip']
        self.port = cam_info['port']
        self.username = cam_info['username']
        self.password = cam_info['password']
        self.nombre = cam_info.get('nombre', 'Cámara sin nombre')
        self.stream = None
        self.max_retries = 0  # Ya no se usa un límite fijo, se reintenta indefinidamente
        self.retry_interval = 5  # Intervalo en segundos entre reintentos
        
        # 🚨 VARIABLES DE HILO Y ESTADO
        self.thread = None
        self.is_running = False # Controla la vida del hilo de captura
        self.is_connected_flag = False # Estado actual de la conexión
        self.is_firstconnected_flag = False # Estado de la primera conexión
        self.frame = None
        self.lock = threading.Lock() # Para acceso seguro al frame

    def _build_rtsp_url(self):
        """Construye la URL RTSP."""
        username = quote(self.username.strip())
        password = quote(self.password.strip())
        return f"rtsp://{username}:{password}@{self.ip.strip()}:{str(self.port).strip()}/stream3"

    def connect(self):
        """
        🚨 NO BLOQUEANTE: Inicia el hilo de captura y reconexión.
        """
        if self.thread is None or not self.thread.is_alive():
            self.is_running = True
            self.thread = threading.Thread(target=self._capture_loop, daemon=True)
            self.thread.start()
            print(f"Iniciando hilo de captura para {self.nombre} ({self.ip})...")
            
    def _attempt_connection(self):
        """Intenta una única conexión. Retorna True si tiene éxito."""
        rtsp_url = self._build_rtsp_url()
        
        try:
            stream = cv2.VideoCapture(rtsp_url, cv2.CAP_FFMPEG)
            stream.set(cv2.CAP_PROP_BUFFERSIZE, 3)
            stream.set(cv2.CAP_PROP_FPS, 30)

            if stream.isOpened():
                print(f"Conexión exitosa a la cámara {self.nombre} ({self.ip}).")
                self.is_firstconnected_flag = True
                return stream
            else:
                raise IOError("No se pudo abrir el stream de video.")

        except Exception as e:
            print(f"Error de conexión para {self.nombre} ({self.ip}): {e}. Reintentando...")
            return None

    def _capture_loop(self):
        """
        🚨 HILO DE FONDO: Bucle continuo que maneja la conexión, reconexión y captura.
        """
        cap = None
        
        while self.is_running:
            if not self.is_connected_flag:
                # 1. Intentar Reconexión
                cap = self._attempt_connection()
                if cap:
                    self.is_connected_flag = True
                    self.stream = cap
                else:
                    # Falló la reconexión, esperar antes del próximo intento
                    time.sleep(self.retry_interval)
                    continue

            # 2. Si estamos conectados, intentamos leer el frame
            if self.is_connected_flag and self.stream and self.stream.isOpened():
                ret, frame = self.stream.read()
                
                if ret:
                    with self.lock:
                        self.frame = frame
                    time.sleep(0.01) # Pausa mínima para no saturar la CPU
                else:
                    # El stream se perdió: Marcar como desconectado y esperar el ciclo de reconexión
                    print(f"Pérdida de stream detectada en {self.nombre}. Reiniciando conexión...")
                    self.is_connected_flag = False
                    self.release() 
                    # El bucle volverá a intentar la conexión en el siguiente ciclo.
            else:
                # Si llegamos aquí sin conexión, esperamos un momento antes del siguiente check/reintento
                if not self.is_connected_flag:
                    time.sleep(0.1) # Pausa breve para el ciclo de reconexión

        # Limpieza al salir del bucle principal
        self.release()


    def get_frame(self):
        """
        Captura un frame de la cámara. Retorna None si está offline o no hay frame.
        """
        if not self.is_connected_flag or self.frame is None:
            return None
            
        with self.lock:
            # Retorna una copia segura
            return self.frame

    def is_connected(self):
        """Verifica si la cámara sigue conectada (estado del hilo)."""
        return self.is_connected_flag

    def is_firstconnected(self):
        """Verifica si la cámara sigue conectada (estado del hilo)."""
        return self.is_firstconnected_flag
        
    def get_name(self):
        """Devuelve nombre camara."""
        return self.nombre

    def release(self):
        """Libera la cámara y cierra la conexión."""
        # Limpieza segura del stream
        if self.stream:
            self.stream.release()
            self.stream = None
            print(f"Conexión con la cámara {self.nombre} ({self.ip}) liberada.")
            
    def stop(self):
        """Detiene el hilo de captura."""
        self.is_running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2)
        self.release()