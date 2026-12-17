"""Funciones compartidas por los scripts de administración de la base de datos."""
import glob
import os
import shutil
import sys
import tempfile
from contextlib import contextmanager

import mysql.connector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import Config  # noqa: E402

CARPETA = os.path.dirname(os.path.abspath(__file__))


def buscar_programa(nombre: str) -> str:
    """Ruta de un programa de MySQL (mysql, mysqldump, mysqlbinlog...)."""
    ruta = shutil.which(nombre)
    if ruta:
        return ruta
    candidatos = sorted(glob.glob(rf'C:\Program Files\MySQL\MySQL Server *\bin\{nombre}.exe'))
    if candidatos:
        return candidatos[-1]
    raise SystemExit(f"No se encontró {nombre}. Agrega la carpeta bin de MySQL al PATH.")


@contextmanager
def archivo_opciones(cfg: dict):
    """Archivo .cnf temporal: la contraseña no queda visible en la línea de comandos."""
    with tempfile.NamedTemporaryFile('w', suffix='.cnf', delete=False) as f:
        f.write(f"[client]\nuser={cfg['user']}\npassword=\"{cfg['password']}\"\n"
                f"host={cfg['host']}\nport={cfg['port']}\n")
    try:
        yield f.name
    finally:
        os.remove(f.name)


def conectar_admin(base: str = None, autocommit: bool = True):
    cfg = dict(Config.DB_ADMIN)
    if base is None:
        cfg.pop('database', None)
    else:
        cfg['database'] = base
    return mysql.connector.connect(**cfg, autocommit=autocommit)


def consultar(cur, sql: str, params=None) -> list:
    cur.execute(sql, params or ())
    return cur.fetchall() if cur.with_rows else []


def variables(cur, nombres) -> dict:
    marcas = ', '.join(['%s'] * len(nombres))
    return dict(consultar(cur, f"SHOW GLOBAL VARIABLES WHERE Variable_name IN ({marcas})", tuple(nombres)))


def estado(cur, nombres) -> dict:
    marcas = ', '.join(['%s'] * len(nombres))
    return dict(consultar(cur, f"SHOW GLOBAL STATUS WHERE Variable_name IN ({marcas})", tuple(nombres)))


def tabla_md(encabezados, filas) -> str:
    def celda(v):
        return str(v).replace('|', '\\|').replace('\n', ' ')
    lineas = ['| ' + ' | '.join(encabezados) + ' |', '|' + '---|' * len(encabezados)]
    lineas += ['| ' + ' | '.join(celda(v) for v in fila) + ' |' for fila in filas]
    return '\n'.join(lineas)


def tamano(bytes_: int) -> str:
    bytes_ = int(bytes_ or 0)
    for unidad in ('B', 'KB', 'MB', 'GB'):
        if bytes_ < 1024 or unidad == 'GB':
            return f"{bytes_:.0f} {unidad}" if unidad == 'B' else f"{bytes_:.1f} {unidad}"
        bytes_ /= 1024


def guardar(nombre_archivo: str, texto: str) -> str:
    ruta = os.path.join(CARPETA, nombre_archivo)
    with open(ruta, 'w', encoding='utf-8') as f:
        f.write(texto.rstrip() + '\n')
    return ruta
