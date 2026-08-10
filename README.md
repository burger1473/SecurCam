# SecurCam 📹 Shield & Monitoring System

**SecurCam** es un sistema inteligente de monitoreo de seguridad y videovigilancia basado en **Flask**, **OpenCV** y detecciones por inteligencia artificial con **YOLOv8** (`ultralytics`). 

Permite la gestión de cámaras IP / RTSP / Webcams, la definición de polígonos de detección de movimiento personalizados por cámara, el grabado automático ante eventos, la activación de alarmas y el envío de notificaciones push móviles mediante **Firebase Cloud Messaging (FCM)**.

---

## 🚀 ¿Para qué sirve?

1. **Monitoreo en Tiempo Real**: Transmisión en directo (streaming MJPEG) de múltiples fuentes de video/cámaras IP.
2. **Detección Inteligente de Movimiento y Objetos (YOLOv8)**: Análisis en zonas específicas mediante polígonos delimitadores definidos dinámicamente.
3. **Gestión de Alarmas y Notificaciones**: Disparo de alarmas visuales/sonoras y alertas en segundo plano en dispositivos móviles vía **Firebase FCM**.
4. **Grabación Automática de Eventos**: Captura y almacenamiento en el servidor de clips de video (`.mp4` / `.avi`) e imágenes cuando ocurre un evento o detección.
5. **Programador de Tareas (Scheduler)**: Planificación de armado/desarmado automático de cámaras en horarios predeterminados.
6. **Panel Web de Control**: Interfaz con autenticación de usuarios para configurar cámaras, dibujar polígonos de detección, ver historial de detecciones y reproducir grabaciones.

---

## 🛠️ Requisitos Previos

- **Python 3.9+** (si se ejecuta localmente sin Docker).
- **Docker & Docker Compose** (recomendado para despliegues rápidos).
- Dispositivo con soporte OpenCV o stream accesible (por ej. cámara RTSP `rtsp://...`, webcam integrada `/dev/video0`, o archivo MP4 de prueba).
- *(Opcional)* Cuenta y credenciales de **Firebase (Service Account JSON)** para habilitar las notificaciones push FCM.

---

## 📦 Estructura del Proyecto

```text
SecurCam/
├── app/                        # Aplicación Flask principal
│   ├── __init__.py             # Inicialización de Flask y módulos
│   ├── routes.py               # Enrutamiento de la API web e interfaz de usuario
│   ├── static/                 # Archivos estáticos (CSS, JS, iconos)
│   └── templates/              # Plantillas HTML (Dashboard, Cámaras, Polígonos)
├── modules/                    # Módulos del sistema
│   ├── camera.py               # Gestión de captura de video y hilos de transmisión
│   ├── motion_detector.py      # Detección de objetos/movimiento con YOLOv8 y polígonos
│   ├── alarm.py                # Lógica del sistema de alarma y disparo de alertas
│   ├── notification.py         # Integración con Firebase Cloud Messaging (FCM)
│   ├── recording.py            # Manejo de grabaciones de video y capturas temporales
│   ├── scheduler.py            # Programador automático de armados/desarmados
│   └── auth.py                 # Autenticación y gestión de usuarios
├── grabaciones/                # Clips de video guardados ante eventos
├── temp_captures/              # Capturas y fotogramas temporales
├── cameras.json                # Configuración de cámaras registradas
├── polygons.json               # Coordenadas de zonas de detección (polígonos) por cámara
├── users.json                  # Credenciales de usuarios del sistema
├── tareas.json                 # Tareas programadas de activación/desactivación
├── fcm_tokens.json             # Tokens de dispositivos móviles suscritos a notificaciones
├── yolov8n.pt                  # Modelo liviano de IA (YOLOv8 Nano)
├── Dockerfile                  # Configuración del contenedor Docker
├── docker-compose.yml          # Orquestación Docker con redes/puertos
├── requirements.txt            # Librerías Python necesarias
└── run.py                      # Punto de entrada de la aplicación Flask
```

---

## ⚙️ Configuración e Instalación

### Opción 1: Ejecución con Docker (Recomendado)

1. Clonar el repositorio y navegar a la carpeta:
   ```bash
   git clone <URL_DEL_REPOSITO>
   cd SecurCam
   ```

2. Construir e iniciar el contenedor:
   ```bash
   docker-compose up -d --build
   ```

3. Acceder al dashboard desde el navegador en `http://localhost:5000`.

---

### Opción 2: Instalación Local (Python Virtualenv)

1. Crear y activar un entorno virtual:
   ```bash
   python3 -m venv venv
   source venv/bin/activate  # En Linux/macOS
   # venv\Scripts\activate   # En Windows
   ```

2. Instalar las dependencias:
   ```bash
   pip install -r requirements.txt
   ```

3. Iniciar la aplicación:
   ```bash
   python3 run.py
   ```

4. Abrir en el navegador: `http://localhost:5000`

---

## 💻 ¿Cómo se utiliza SecurCam?

### 1. Inicio de Sesión
Ingresa al sistema utilizando las credenciales registradas (por defecto gestionadas en `users.json`).

### 2. Configurar Cámaras
- En la sección **Cámaras**, añade tus fuentes de video (IPs RTSP, HTTP Streams o índices de cámara webcam local).
- Habilita o deshabilita el monitoreo por cámara según se requiera.

### 3. Delimitar Zonas de Detección (Polígonos)
- Ingresa a la interfaz de ajuste de **Polígonos**.
- Selecciona una cámara y dibuja con el ratón los límites de las áreas vulnerables (ej. puertas, ventanas, accesos).
- Solo los movimientos o presencia de objetos dentro de estos polígonos activarán las alarmas y grabaciones.

### 4. Notificaciones Push (Firebase)
- Vincula tu archivo de Service Account Firebase (`securcam-*.json`) en el proyecto.
- Cuando una persona o movimiento rompa la zona de control, el módulo `notification.py` enviará automáticamente una alerta con la imagen capturada a los dispositivos registrados en `fcm_tokens.json`.

### 5. Revisar Eventos y Grabaciones
- En el panel de **Grabaciones**, podrás visualizar y descargar los clips guardados cuando el sistema detectó una intromisión.

---

## 🛡️ Seguridad y Credenciales

> ⚠️ **Nota Importante**: Mantén tus archivos de credenciales (`users.json`, `securcam-*-firebase-*.json`) protegidos y **fuera del control de versiones público** (`.gitignore`).