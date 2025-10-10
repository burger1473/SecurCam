from flask import Flask
from flask_login import LoginManager
from modules.auth import User, get_user

app = Flask(__name__)
app.config['SECRET_KEY'] = 'UnaCadenaMuyLargaYSecretaParaProteccionDeSesiones'

login_manager = LoginManager()
login_manager.login_view = 'login'
login_manager.init_app(app)

@login_manager.user_loader
def load_user(username):
    if get_user(username):
        return User(username)
    return None

from app import routes