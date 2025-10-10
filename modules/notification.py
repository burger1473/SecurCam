import json
import firebase_admin
from firebase_admin import credentials, messaging

# Inicializa Firebase solo una vez
if not firebase_admin._apps:
    cred = credentials.Certificate("securcam-3e04a-firebase-adminsdk-fbsvc-ff85abf4f4.json")  # Cambia el path
    firebase_admin.initialize_app(cred)

TOKENS_FILE = "fcm_tokens.json"

def get_token_for_user(username):
    try:
        with open(TOKENS_FILE, "r") as f:
            tokens = json.load(f)
    except Exception:
        return None
    for entry in tokens:
        if entry.get("username") == username:
            return entry.get("token")
    return None

def send_notification_to_user(username, title, body):
    token = get_token_for_user(username)
    if not token:
        print(f"No se encontró token para el usuario: {username}")
        return False
    message = messaging.Message(
        notification=messaging.Notification(
            title=title,
            body=body
        ),
        token=token
    )
    try:
        response = messaging.send(message)
        print(f"Notificación enviada a {username}: {response}")
        return True
    except Exception as e:
        print(f"Error enviando notificación: {e}")
        return False