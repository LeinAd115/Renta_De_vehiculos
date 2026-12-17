"""Crea los roles y usuarios de MySQL definidos en database/usuarios_roles.sql.

Las contraseñas salen del archivo .env (DB_PASSWORD, DB_REPORTES_PASSWORD, ...).
Se ejecuta con la cuenta administrativa (DB_ADMIN_USER), nunca con la de la app.

Uso:
    py database/crear_usuarios_bd.py
"""
import os
import re
import sys

import mysql.connector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import Config  # noqa: E402

RUTA_SQL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'usuarios_roles.sql')
USUARIOS = ('pr_app', 'pr_reportes', 'pr_respaldo', 'pr_dba')
ROLES = ('rol_aplicacion', 'rol_reportes', 'rol_respaldo', 'rol_dba')


def leer_sentencias(nombre_base: str, contrasenas: dict, sufijo: str = '') -> list:
    """Devuelve las sentencias del script ya con la base, las contraseñas y, para las
    pruebas, un sufijo en usuarios y roles (pr_app_test) para no tocar las cuentas reales."""
    with open(RUTA_SQL, encoding='utf-8') as f:
        texto = f.read()
    texto = re.sub(r'\bamistoso\b', nombre_base, texto)
    for nombre in USUARIOS + ROLES:
        texto = re.sub(rf'\b{nombre}\b', nombre + sufijo, texto)
    marcadores = {
        '{PASS_APP}': contrasenas['pr_app'],
        '{PASS_REPORTES}': contrasenas['pr_reportes'],
        '{PASS_RESPALDO}': contrasenas['pr_respaldo'],
        '{PASS_DBA}': contrasenas['pr_dba'],
    }
    for marcador, valor in marcadores.items():
        if not valor:
            raise SystemExit(f"Falta la contraseña para {marcador} en el archivo .env")
        texto = texto.replace(marcador, valor.replace("'", "''"))

    sin_comentarios = '\n'.join(l for l in texto.splitlines() if not l.strip().startswith('--'))
    return [s.strip() for s in sin_comentarios.split(';') if s.strip()]


def crear_usuarios(nombre_base: str = None, contrasenas: dict = None, sufijo: str = '', cfg_admin: dict = None):
    nombre_base = nombre_base or Config.DB['database']
    cfg = dict(cfg_admin or Config.DB_ADMIN)
    cfg.pop('database', None)
    conn = mysql.connector.connect(**cfg)
    try:
        cursor = conn.cursor()
        for sentencia in leer_sentencias(nombre_base, contrasenas or Config.DB_USUARIOS, sufijo):
            cursor.execute(sentencia)
        conn.commit()
        cursor.close()
    finally:
        conn.close()


def borrar_usuarios(sufijo: str, cfg_admin: dict = None):
    cfg = dict(cfg_admin or Config.DB_ADMIN)
    cfg.pop('database', None)
    conn = mysql.connector.connect(**cfg)
    try:
        cursor = conn.cursor()
        cursor.execute("DROP USER IF EXISTS " + ', '.join(f"'{u}{sufijo}'@'%'" for u in USUARIOS))
        cursor.execute("DROP ROLE IF EXISTS " + ', '.join(r + sufijo for r in ROLES))
        conn.commit()
    finally:
        conn.close()


if __name__ == '__main__':
    crear_usuarios()
    print(f"Roles y usuarios creados para la base '{Config.DB['database']}':")
    for usuario, rol in zip(USUARIOS, ROLES):
        print(f"   {usuario:<12} -> {rol}")
    print("Comprueba los permisos con:  py database/comprobar_permisos.py")
