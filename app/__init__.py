# /app/__init__.py
from flask import Flask

app = Flask(__name__)

app.config['SECRET_KEY'] = 'UnaCadenaMuyLargaYSecretaParaProteccionDeSesiones' 

# Importa las rutas después de haber creado la aplicación
from app import routes
