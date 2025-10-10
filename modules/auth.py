import json
from flask_login import UserMixin
from werkzeug.security import check_password_hash

USERS_JSON = "users.json"

class User(UserMixin):
    def __init__(self, username):
        self.id = username

def load_users():
    try:
        with open(USERS_JSON, "r") as f:
            return json.load(f)
    except Exception:
        return []

def get_user(username):
    users = load_users()
    for user in users:
        if user["username"] == username:
            return user
    return None

def validate_login(username, password):
    user = get_user(username)
    if user and check_password_hash(user["password"], password):
        return User(username)
    return None