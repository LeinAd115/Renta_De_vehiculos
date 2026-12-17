"""Comprueba, conectándose como cada usuario de MySQL, que puede hacer lo que le toca
y que NO puede hacer lo demás. Imprime una tabla y genera database/evidencia_permisos.md.

Las escrituras se revierten (ROLLBACK) y las operaciones peligrosas (DROP, ALTER) apuntan a
tablas inexistentes: si un permiso estuviera mal dado, la prueba falla sin dañar datos.

Uso:
    py database/comprobar_permisos.py
"""
import os
import sys
from datetime import datetime

import mysql.connector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import Config  # noqa: E402

RUTA_REPORTE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'evidencia_permisos.md')

# Códigos de MySQL que significan "no tienes permiso"
ERRORES_DE_PERMISO = {1044, 1142, 1143, 1227, 1370, 1410}

# (descripción, sentencias, ¿debe estar permitido?)
PRUEBAS = {
    'pr_app': [
        ('Consultar artículos (SELECT)', ["SELECT COUNT(*) FROM articulos"], True),
        ('Registrar una categoría (INSERT)', ["INSERT INTO categorias (nombre, costo_por_minuto) VALUES ('__prueba_permisos', 1)"], True),
        ('Cambiar un artículo (UPDATE)', ["UPDATE articulos SET estado = estado WHERE id = -1"], True),
        ('Ejecutar procedimiento (EXECUTE)', ["CALL sp_pausar_renta_articulo(-1)"], True),
        ('Borrar rentas (DELETE)', ["DELETE FROM rentas WHERE id = -1"], False),
        ('Eliminar tablas (DROP)', ["DROP TABLE tabla_inexistente_permisos"], False),
        ('Modificar estructura (ALTER)', ["ALTER TABLE tabla_inexistente_permisos ADD x INT"], False),
        ('Crear usuarios de MySQL', ["CREATE USER '__prueba_permisos'@'localhost'"], False),
        ('Leer cuentas del servidor (mysql.user)', ["SELECT user FROM mysql.user"], False),
        ('Ver otras bases de datos', ["SHOW TABLES FROM mysql"], False),
    ],
    'pr_reportes': [
        ('Consultar rentas (SELECT)', ["SELECT COUNT(*) FROM rentas"], True),
        ('Consultar historial de batería', ["SELECT COUNT(*) FROM historial_bateria"], True),
        ('Ver nombre y rol de usuarios', ["SELECT nombre_usuario, rol FROM usuarios"], True),
        ('Ver contraseñas cifradas de usuarios', ["SELECT contrasena_hash FROM usuarios"], False),
        ('Cambiar un artículo (UPDATE)', ["UPDATE articulos SET estado = estado WHERE id = -1"], False),
        ('Registrar una categoría (INSERT)', ["INSERT INTO categorias (nombre, costo_por_minuto) VALUES ('__prueba_permisos', 1)"], False),
        ('Ejecutar procedimiento (EXECUTE)', ["CALL sp_pausar_renta_articulo(-1)"], False),
    ],
    'pr_respaldo': [
        ('Leer tablas para respaldar (SELECT)', ["SELECT COUNT(*) FROM articulos"], True),
        ('Bloquear tablas durante el respaldo', ["LOCK TABLES articulos READ", "UNLOCK TABLES"], True),
        ('Leer código de procedimientos', ["SHOW CREATE PROCEDURE sp_entregar_articulo"], True),
        ('Registrar una categoría (INSERT)', ["INSERT INTO categorias (nombre, costo_por_minuto) VALUES ('__prueba_permisos', 1)"], False),
        ('Borrar rentas (DELETE)', ["DELETE FROM rentas WHERE id = -1"], False),
    ],
    'pr_dba': [
        ('Crear y eliminar tablas', ["CREATE TABLE __prueba_dba (id INT)", "DROP TABLE __prueba_dba"], True),
        ('Borrar rentas (DELETE)', ["DELETE FROM rentas WHERE id = -1"], True),
        ('Crear usuarios de MySQL', ["CREATE USER '__prueba_permisos'@'localhost'"], False),
        ('Leer cuentas del servidor (mysql.user)', ["SELECT user FROM mysql.user"], False),
        ('Ver otras bases de datos', ["SHOW TABLES FROM mysql"], False),
    ],
}


def _ejecutar(conn, sentencias) -> tuple:
    """Devuelve (permitido, detalle)."""
    cursor = conn.cursor()
    try:
        for sql in sentencias:
            cursor.execute(sql)
            if cursor.with_rows:
                cursor.fetchall()
        return True, 'ejecutado'
    except mysql.connector.Error as e:
        if e.errno in ERRORES_DE_PERMISO:
            return False, f'denegado ({e.errno})'
        return True, f'permitido; error ajeno al permiso ({e.errno})'
    finally:
        try:
            conn.rollback()
        except mysql.connector.Error:
            pass
        cursor.close()


def comprobar(nombre_base: str = None, contrasenas: dict = None, sufijo: str = '', host: str = None,
              cfg_admin: dict = None) -> dict:
    nombre_base = nombre_base or Config.DB['database']
    contrasenas = contrasenas or Config.DB_USUARIOS
    resultados = {'filas': [], 'permisos': {}, 'base': nombre_base, 'host': host or Config.DB['host']}

    for usuario, pruebas in PRUEBAS.items():
        cuenta = usuario + sufijo
        try:
            conn = mysql.connector.connect(host=resultados['host'], port=Config.DB['port'], user=cuenta,
                                           password=contrasenas[usuario], database=nombre_base, autocommit=False)
        except mysql.connector.Error as e:
            resultados['filas'].append((cuenta, 'Conectarse a la base', True, False, f'error {e.errno}: {e.msg}'))
            continue
        resultados['filas'].append((cuenta, 'Conectarse a la base', True, True, f'conectado a {resultados["host"]}'))

        cur = conn.cursor()
        cur.execute("SELECT CURRENT_ROLE()")
        rol = cur.fetchone()[0].replace('`', '')
        cur.execute("SHOW GRANTS FOR CURRENT_USER() USING " + rol.split('@')[0])
        resultados['permisos'][cuenta] = (rol, [g[0] for g in cur.fetchall()])
        cur.close()

        for descripcion, sentencias, esperado in pruebas:
            permitido, detalle = _ejecutar(conn, sentencias)
            resultados['filas'].append((cuenta, descripcion, esperado, permitido, detalle))
        conn.close()

    # Si algo que debía negarse se ejecutó, limpia lo que haya creado
    if cfg_admin is not False:
        try:
            cfg = dict(cfg_admin or Config.DB_ADMIN)
            cfg.pop('database', None)
            admin = mysql.connector.connect(**cfg)
            admin.cursor().execute("DROP USER IF EXISTS '__prueba_permisos'@'localhost'")
            admin.close()
        except mysql.connector.Error:
            pass

    resultados['correctas'] = sum(1 for f in resultados['filas'] if f[2] == f[3])
    resultados['total'] = len(resultados['filas'])
    return resultados


def imprimir(r: dict):
    print(f"\nComprobación de permisos · base '{r['base']}' en {r['host']}\n")
    print(f"{'Usuario':<17} {'Operación':<42} {'Esperado':<10} {'Resultado':<10} ")
    print('-' * 84)
    for cuenta, desc, esperado, permitido, _ in r['filas']:
        marca = 'OK ' if esperado == permitido else 'MAL'
        print(f"{cuenta:<17} {desc:<42} {'permitir' if esperado else 'negar':<10} "
              f"{'permitido' if permitido else 'negado':<10} [{marca}]")
    print('-' * 84)
    print(f"{r['correctas']} de {r['total']} comprobaciones correctas\n")


def generar_reporte(r: dict, ruta: str = RUTA_REPORTE):
    lineas = [
        '# Evidencia: usuarios, roles y privilegios de MySQL',
        '',
        f"Generado: {datetime.now():%d/%m/%Y %H:%M} · Base: `{r['base']}` · Servidor: `{r['host']}`",
        '',
        f"**Resultado: {r['correctas']} de {r['total']} comprobaciones correctas.**",
        '',
        'Cada fila es una conexión real a MySQL con el usuario indicado. "Negar" significa que MySQL '
        'debe rechazar la operación por falta de privilegios.',
        '',
        '| Usuario | Operación | Esperado | Resultado | Detalle | ✓ |',
        '|---|---|---|---|---|---|',
    ]
    for cuenta, desc, esperado, permitido, detalle in r['filas']:
        lineas.append(f"| `{cuenta}` | {desc} | {'Permitir' if esperado else 'Negar'} | "
                      f"{'Permitido' if permitido else 'Negado'} | {detalle} | {'✅' if esperado == permitido else '❌'} |")
    lineas += ['', '## Privilegios de cada usuario (SHOW GRANTS)', '']
    for cuenta, (rol, grants) in r['permisos'].items():
        lineas += [f"### `{cuenta}` — rol `{rol}`", '', '```sql'] + [g + ';' for g in grants] + ['```', '']
    with open(ruta, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lineas))


if __name__ == '__main__':
    resultado = comprobar()
    imprimir(resultado)
    generar_reporte(resultado)
    print(f"Reporte guardado en {RUTA_REPORTE}")
    sys.exit(0 if resultado['correctas'] == resultado['total'] else 1)
