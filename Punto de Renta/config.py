import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))


def _env(nombre: str, defecto: str = '') -> str:
    return os.environ.get(nombre, defecto)


class Config:
    SECRET_KEY = _env('SECRET_KEY') or os.urandom(32).hex()
    DEBUG = _env('FLASK_DEBUG', '0') == '1'
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=int(_env('SESSION_MINUTES', '30')))

    # Servidor de producción (servidor.py)
    SERVER_HOST = _env('SERVER_HOST', '0.0.0.0')
    SERVER_PORT = int(_env('SERVER_PORT', '8080'))
    # 1 cuando la app está detrás de Caddy, Tailscale u otro proxy que agrega X-Forwarded-*
    DETRAS_DE_PROXY = _env('DETRAS_DE_PROXY', '0') == '1'
    # 1 cuando se entra por HTTPS: la cookie de sesión solo viaja cifrada
    SESSION_COOKIE_SECURE = _env('COOKIE_SEGURA', '0') == '1'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'

    # Bloqueo por intentos fallidos de inicio de sesión
    LOGIN_INTENTOS_MAX = int(_env('LOGIN_INTENTOS_MAX', '5'))
    LOGIN_BLOQUEO_MINUTOS = int(_env('LOGIN_BLOQUEO_MINUTOS', '15'))

    DB = {
        'host': _env('DB_HOST', 'localhost'),
        'port': int(_env('DB_PORT', '3306')),
        'user': _env('DB_USER', 'root'),
        'password': _env('DB_PASSWORD'),
        'database': _env('DB_NAME', 'amistoso'),
    }

    # Cuenta administrativa: esquema, usuarios de MySQL, respaldos de prueba. La app no la usa.
    DB_ADMIN = {**DB, 'user': _env('DB_ADMIN_USER', 'root'), 'password': _env('DB_ADMIN_PASSWORD')}

    # Contraseñas de los usuarios definidos en database/usuarios_roles.sql
    DB_USUARIOS = {
        'pr_app': _env('DB_PASSWORD'),
        'pr_reportes': _env('DB_REPORTES_PASSWORD'),
        'pr_respaldo': _env('DB_RESPALDO_PASSWORD'),
        'pr_dba': _env('DB_DBA_PASSWORD'),
    }

    MAIL = {
        'server': _env('MAIL_SERVER', 'smtp.gmail.com'),
        'port': int(_env('MAIL_PORT', '587')),
        'username': _env('MAIL_USERNAME'),
        'password': _env('MAIL_PASSWORD'),
        'sender': _env('MAIL_SENDER') or _env('MAIL_USERNAME'),
    }
