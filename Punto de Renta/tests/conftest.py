"""Las pruebas usan una base MySQL aparte (DB_TEST_NAME, por defecto amistoso_test)
que se crea desde database/schema.sql al iniciar y se borra al terminar.
Nunca tocan la base real."""
import os
import sys

import mysql.connector
import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, 'database'))

from config import Config  # noqa: E402
from database import DatabaseConnection  # noqa: E402
from aplicar_esquema import aplicar_esquema  # noqa: E402
from crear_usuarios_bd import crear_usuarios, borrar_usuarios  # noqa: E402
from auth_service import hashear  # noqa: E402

NOMBRE_BD = os.environ.get('DB_TEST_NAME', 'amistoso_test')
if NOMBRE_BD == Config.DB['database']:
    raise RuntimeError("DB_TEST_NAME no puede ser la misma base que DB_NAME.")

# Las fixtures preparan datos con la cuenta administrativa; la app y los servicios se prueban
# con un usuario de privilegios mínimos (pr_app_test), igual que en producción.
SUFIJO = '_test'
CLAVES_BD = {'pr_app': 'PruebaApp123!', 'pr_reportes': 'PruebaRep123!',
             'pr_respaldo': 'PruebaRes123!', 'pr_dba': 'PruebaDba123!'}
CFG_ADMIN = {**Config.DB_ADMIN, 'database': NOMBRE_BD}
CFG = {**Config.DB, 'database': NOMBRE_BD, 'user': 'pr_app' + SUFIJO, 'password': CLAVES_BD['pr_app']}
CLAVE_ADMIN = 'Admin123'
CLAVE_AUX = 'Auxiliar1'

# Se calculan una sola vez porque bcrypt es lento a propósito
_HASH_ADMIN = hashear(CLAVE_ADMIN)
_HASH_AUX = hashear(CLAVE_AUX)


def _conectar(con_base=True):
    cfg = dict(CFG_ADMIN)
    if not con_base:
        cfg.pop('database')
    return mysql.connector.connect(**cfg)


@pytest.fixture(scope='session', autouse=True)
def base_de_prueba():
    try:
        conn = _conectar(con_base=False)
    except mysql.connector.Error as e:
        pytest.skip(f"MySQL no disponible para pruebas: {e}")
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS `{NOMBRE_BD}`")
    conn.commit()
    aplicar_esquema(NOMBRE_BD, CFG_ADMIN)
    crear_usuarios(NOMBRE_BD, CLAVES_BD, SUFIJO, CFG_ADMIN)
    yield
    borrar_usuarios(SUFIJO, CFG_ADMIN)
    cur.execute(f"DROP DATABASE IF EXISTS `{NOMBRE_BD}`")
    conn.commit()
    conn.close()


@pytest.fixture(autouse=True)
def datos():
    """Deja la base con datos conocidos antes de cada prueba."""
    conn = _conectar()
    cur = conn.cursor()
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    for tabla in ('historial_bateria', 'renta_detalles', 'rentas', 'articulos', 'categorias', 'auditoria_login', 'usuarios'):
        cur.execute(f"TRUNCATE TABLE {tabla}")
    cur.execute("SET FOREIGN_KEY_CHECKS = 1")

    cur.executemany("INSERT INTO usuarios (id, nombre_usuario, correo, contrasena_hash, rol) VALUES (%s,%s,%s,%s,%s)", [
        (1, 'admin', 'admin@prueba.com', _HASH_ADMIN, 'ADMINISTRADOR'),
        (2, 'aux', 'aux@prueba.com', _HASH_AUX, 'AUXILIAR'),
    ])
    cur.executemany("INSERT INTO categorias (id, nombre, costo_por_minuto) VALUES (%s,%s,%s)", [
        (1, 'Bicicleta', 2.00),
        (2, 'Scooter', 5.00),
    ])
    cur.executemany("""INSERT INTO articulos (id, numero_articulo, categoria_id, aplica_bateria, minutos_bateria_restante, estado)
                       VALUES (%s,%s,%s,%s,%s,%s)""", [
        (1, 'B01', 1, 0, None, 'DISPONIBLE'),
        (2, 'B02', 1, 0, None, 'DISPONIBLE'),
        (3, 'S01', 2, 1, 100, 'DISPONIBLE'),
        (4, 'S02', 2, 1, 10, 'GUARDADO'),
        (5, 'S03', 2, 1, None, 'DISPONIBLE'),   # eléctrico sin dato de batería
        (6, 'S04', 2, 1, 35, 'DISPONIBLE'),
    ])
    conn.commit()
    conn.close()
    yield


@pytest.fixture
def db():
    return DatabaseConnection(**CFG)


@pytest.fixture
def sql():
    """Ejecuta una consulta directa en la base de prueba y devuelve las filas como dict."""
    def ejecutar(consulta, params=()):
        conn = _conectar()
        cur = conn.cursor(dictionary=True)
        cur.execute(consulta, params)
        filas = cur.fetchall() if cur.with_rows else None
        conn.commit()
        conn.close()
        return filas
    return ejecutar


ADMIN = {'id': 1, 'rol': 'ADMINISTRADOR'}
AUX = {'id': 2, 'rol': 'AUXILIAR'}


@pytest.fixture
def app():
    from app import create_app
    return create_app({'DB': CFG, 'MAIL': {}, 'TESTING': True, 'SECRET_KEY': 'pruebas'})


@pytest.fixture
def client(app):
    return app.test_client()


def iniciar_sesion(client, usuario='admin', clave=CLAVE_ADMIN):
    """Inicia sesión por el formulario real (con su token CSRF) y devuelve el token."""
    client.get('/')
    with client.session_transaction() as s:
        token = s['_csrf']
    resp = client.post('/', data={'usuario': usuario, 'contrasena': clave, '_csrf': token})
    with client.session_transaction() as s:
        s['_csrf'] = token  # el login limpia la sesión; se conserva el token para las siguientes peticiones
    return resp, token
