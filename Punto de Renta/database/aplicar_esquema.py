"""Crea o actualiza la base de datos ejecutando database/schema.sql (con la cuenta DB_ADMIN_USER).

Uso:
    py database/aplicar_esquema.py              # usa DB_NAME del archivo .env
    py database/aplicar_esquema.py otra_base    # aplica el esquema a otra base
"""
import os
import re
import sys

import mysql.connector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import Config  # noqa: E402

RUTA_ESQUEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'schema.sql')


def leer_sentencias(nombre_base: str) -> list:
    """Divide schema.sql en sentencias, respetando los bloques DELIMITER ;; de los procedimientos."""
    with open(RUTA_ESQUEMA, encoding='utf-8') as f:
        texto = f.read()
    texto = re.sub(r'\bamistoso\b', nombre_base, texto)

    sentencias, actual, delimitador = [], [], ';'
    for linea in texto.splitlines():
        limpia = linea.strip()
        if limpia.upper().startswith('DELIMITER'):
            delimitador = limpia.split()[1]
            continue
        if not actual and (not limpia or limpia.startswith('--')):
            continue
        actual.append(linea)
        if limpia.endswith(delimitador):
            sentencia = '\n'.join(actual).rstrip()[:-len(delimitador)].strip()
            if sentencia:
                sentencias.append(sentencia)
            actual = []
    return sentencias


def aplicar_esquema(nombre_base: str, cfg: dict = None) -> None:
    cfg = dict(cfg or Config.DB_ADMIN)
    cfg.pop('database', None)
    conn = mysql.connector.connect(**cfg)
    try:
        cursor = conn.cursor()
        for sentencia in leer_sentencias(nombre_base):
            cursor.execute(sentencia)
        conn.commit()
        cursor.close()
    finally:
        conn.close()


if __name__ == '__main__':
    base = sys.argv[1] if len(sys.argv) > 1 else Config.DB['database']
    aplicar_esquema(base)
    print(f"Esquema aplicado correctamente a la base '{base}'.")
