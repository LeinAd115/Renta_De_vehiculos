"""Respaldo completo de la base (datos, procedimientos y triggers) con el usuario pr_respaldo.

Uso:
    py database/respaldar.py
Genera database/respaldos/amistoso_AAAA-MM-DD_HHMM.sql
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import Config  # noqa: E402

CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'respaldos')


def buscar_mysqldump() -> str:
    ruta = shutil.which('mysqldump')
    if ruta:
        return ruta
    candidatos = sorted(glob.glob(r'C:\Program Files\MySQL\MySQL Server *\bin\mysqldump.exe'))
    if candidatos:
        return candidatos[-1]
    raise SystemExit("No se encontró mysqldump. Agrega la carpeta bin de MySQL al PATH.")


def respaldar(usuario: str = 'pr_respaldo', contrasena: str = None, base: str = None) -> str:
    base = base or Config.DB['database']
    contrasena = contrasena or Config.DB_USUARIOS['pr_respaldo']
    os.makedirs(CARPETA, exist_ok=True)
    destino = os.path.join(CARPETA, f"{base}_{datetime.now():%Y-%m-%d_%H%M}.sql")

    # La contraseña va en un archivo de opciones temporal, no en la línea de comandos
    with tempfile.NamedTemporaryFile('w', suffix='.cnf', delete=False) as opciones:
        opciones.write(f"[client]\nuser={usuario}\npassword=\"{contrasena}\"\n"
                       f"host={Config.DB['host']}\nport={Config.DB['port']}\n")
    try:
        with open(destino, 'w', encoding='utf-8') as salida:
            proceso = subprocess.run(
                [buscar_mysqldump(), f'--defaults-extra-file={opciones.name}',
                 '--single-transaction', '--routines', '--triggers', '--events',
                 '--no-tablespaces', '--set-gtid-purged=OFF', base],
                stdout=salida, stderr=subprocess.PIPE, text=True)
    finally:
        os.remove(opciones.name)

    if proceso.returncode != 0:
        os.remove(destino)
        raise SystemExit(f"El respaldo falló:\n{proceso.stderr}")
    return destino


if __name__ == '__main__':
    ruta = respaldar()
    print(f"Respaldo creado con el usuario pr_respaldo: {ruta} ({os.path.getsize(ruta) // 1024} KB)")
