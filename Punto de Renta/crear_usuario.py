"""Crea un usuario desde la consola (útil para el primer administrador).

Uso:
    py crear_usuario.py
"""
import getpass

import mysql.connector

from auth_service import validar_complejidad, hashear
from config import Config


def main():
    print("== Crear usuario de Punto de Renta ==")
    nombre = input("Usuario: ").strip()
    correo = input("Correo: ").strip()
    rol = input("Rol [ADMINISTRADOR/AUXILIAR] (ADMINISTRADOR): ").strip().upper() or 'ADMINISTRADOR'
    if rol not in ('ADMINISTRADOR', 'AUXILIAR'):
        raise SystemExit("Rol no válido.")

    contrasena = getpass.getpass("Contraseña: ")
    if contrasena != getpass.getpass("Repite la contraseña: "):
        raise SystemExit("Las contraseñas no coinciden.")
    try:
        validar_complejidad(contrasena)
    except ValueError as e:
        raise SystemExit(str(e))

    conn = mysql.connector.connect(**Config.DB)
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO usuarios (nombre_usuario, correo, contrasena_hash, rol) VALUES (%s, %s, %s, %s)",
            (nombre, correo, hashear(contrasena), rol))
        conn.commit()
        print(f"Usuario '{nombre}' creado con rol {rol}.")
    except mysql.connector.IntegrityError:
        raise SystemExit(f"El usuario '{nombre}' ya existe.")
    finally:
        conn.close()


if __name__ == '__main__':
    main()
