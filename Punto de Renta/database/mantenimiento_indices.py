"""Administración de índices y mantenimiento de la base de datos.

1. Respalda la base antes de tocar nada (usuario pr_respaldo).
2. Prueba de rendimiento: en la base aparte 'pr_demo_indices' genera 200 000 rentas y mide las consultas
   del sistema SIN índice y CON índice (EXPLAIN + tiempo).
3. Crea en 'amistoso' los índices que necesitan las consultas del sistema (si no existen).
4. Mantenimiento: CHECK TABLE, ANALYZE TABLE y OPTIMIZE TABLE en todas las tablas, con tamaños antes y después.
5. Revisa índices sin uso y redundantes.

Genera database/evidencia_indices.md

Uso:
    py database/mantenimiento_indices.py
    py database/mantenimiento_indices.py --sin-respaldo
"""
import os
import statistics
import sys
import time
from datetime import datetime

from herramientas_mysql import Config, conectar_admin, consultar, guardar, tabla_md, tamano

BASE = Config.DB['database']
BASE_DEMO = 'pr_demo_indices'
RENTAS_DEMO = 200_000
DIA = '2026-06-15'

# Índices que necesitan las consultas del sistema: (tabla, nombre, columnas, consulta que lo usa)
INDICES = [
    ('rentas', 'idx_rentas_fecha', 'fecha_renta', 'Corte de caja: ventas del día'),
    ('renta_detalles', 'idx_detalles_estado_entrega', 'estado, hora_entrega_programada',
     'Rentas activas ordenadas por hora de entrega y conteo de rentas en curso'),
    ('renta_detalles', 'idx_detalles_entrega_real', 'hora_entrega_real', 'Corte de caja: entregas tarde del día'),
    ('articulos', 'idx_articulos_estado', 'estado', 'Artículos disponibles (nueva renta) y guardados'),
    ('auditoria_login', 'idx_auditoria_usuario_exito', 'usuario_id, exitoso, fecha_hora',
     'Último acceso de cada usuario en Configuración'),
]

# (nombre, sql, índice que debería usar)
CONSULTAS_DEMO = [
    ('Corte de caja · forma anterior: DATE(fecha_renta) = día',
     f"SELECT COUNT(*), SUM(monto_total) FROM rentas WHERE DATE(fecha_renta) = '{DIA}'"),
    ('Corte de caja · rango de fechas',
     f"SELECT COUNT(*), SUM(monto_total) FROM rentas "
     f"WHERE fecha_renta >= '{DIA}' AND fecha_renta < '{DIA}' + INTERVAL 1 DAY"),
    ('Rentas activas por hora de entrega',
     "SELECT id, renta_id, hora_entrega_programada FROM renta_detalles "
     "WHERE estado IN ('ACTIVA','PAUSADA') ORDER BY hora_entrega_programada"),
    ('Entregas tarde del día',
     f"SELECT COUNT(*), COALESCE(SUM(minutos_excedidos), 0) FROM renta_detalles "
     f"WHERE hora_entrega_real >= '{DIA}' AND hora_entrega_real < '{DIA}' + INTERVAL 1 DAY "
     f"AND minutos_excedidos > 0"),
]


def medir(cur, sql: str, veces: int = 7) -> tuple:
    cur.execute("EXPLAIN FORMAT=TRADITIONAL " + sql)
    columnas = [c[0] for c in cur.description]
    plan = dict(zip(columnas, cur.fetchone()))
    tiempos = []
    for _ in range(veces):
        inicio = time.perf_counter()
        cur.execute(sql)
        cur.fetchall()
        tiempos.append((time.perf_counter() - inicio) * 1000)
    return plan, statistics.median(tiempos)


def prueba_rendimiento(cur) -> list:
    cur.execute(f"DROP DATABASE IF EXISTS {BASE_DEMO}")
    cur.execute(f"CREATE DATABASE {BASE_DEMO}")
    cur.execute(f"USE {BASE_DEMO}")
    cur.execute("""CREATE TABLE rentas (
                       id INT AUTO_INCREMENT PRIMARY KEY, usuario_id INT NOT NULL,
                       monto_total DECIMAL(10,2) NOT NULL, fecha_renta TIMESTAMP NULL) ENGINE=InnoDB""")
    cur.execute("""CREATE TABLE renta_detalles (
                       id INT AUTO_INCREMENT PRIMARY KEY, renta_id INT NOT NULL, articulo_id INT NOT NULL,
                       hora_entrega_programada TIMESTAMP NULL, hora_entrega_real TIMESTAMP NULL,
                       minutos_excedidos INT NOT NULL DEFAULT 0,
                       estado ENUM('ACTIVA','PAUSADA','FINALIZADA') DEFAULT 'ACTIVA') ENGINE=InnoDB""")
    cur.execute(f"SET SESSION cte_max_recursion_depth = {RENTAS_DEMO + 1}")
    # Dos años de operación: una renta cada ~5 minutos
    cur.execute(f"""INSERT INTO rentas (usuario_id, monto_total, fecha_renta)
                    WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < {RENTAS_DEMO})
                    SELECT 1 + i % 3, 30 + (i % 10) * 15, TIMESTAMP('2025-01-01') + INTERVAL i * 315 SECOND FROM n""")
    cur.execute(f"""INSERT INTO renta_detalles (renta_id, articulo_id, hora_entrega_programada,
                                                 hora_entrega_real, minutos_excedidos, estado)
                    SELECT id, 1 + id % 40, fecha_renta + INTERVAL 30 MINUTE,
                           IF(id > {RENTAS_DEMO - 8}, NULL, fecha_renta + INTERVAL 30 + (id % 7) MINUTE),
                           IF(id > {RENTAS_DEMO - 8}, 0, GREATEST(id % 7 - 2, 0)),
                           CASE WHEN id > {RENTAS_DEMO - 3} THEN 'PAUSADA'
                                WHEN id > {RENTAS_DEMO - 8} THEN 'ACTIVA' ELSE 'FINALIZADA' END
                    FROM rentas""")
    cur.execute("ANALYZE TABLE rentas, renta_detalles")
    cur.fetchall()

    antes = [medir(cur, sql) for _, sql in CONSULTAS_DEMO]
    cur.execute("ALTER TABLE rentas ADD INDEX idx_rentas_fecha (fecha_renta)")
    cur.execute("ALTER TABLE renta_detalles ADD INDEX idx_detalles_estado_entrega (estado, hora_entrega_programada),"
                " ADD INDEX idx_detalles_entrega_real (hora_entrega_real)")
    cur.execute("ANALYZE TABLE rentas, renta_detalles")
    cur.fetchall()
    despues = [medir(cur, sql) for _, sql in CONSULTAS_DEMO]
    cur.execute(f"USE {BASE}")
    return [(nombre, sql, a, d) for (nombre, sql), a, d in zip(CONSULTAS_DEMO, antes, despues)]


def indices_actuales(cur) -> list:
    return consultar(cur, """
        SELECT TABLE_NAME, INDEX_NAME, GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX SEPARATOR ', '),
               IF(NON_UNIQUE = 0, 'Sí', 'No'), MAX(CARDINALITY), INDEX_TYPE
        FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = %s
        GROUP BY TABLE_NAME, INDEX_NAME, NON_UNIQUE, INDEX_TYPE
        ORDER BY TABLE_NAME, INDEX_NAME = 'PRIMARY' DESC, INDEX_NAME""", (BASE,))


def aplicar_indices(cur) -> list:
    filas = []
    for tabla, nombre, columnas, motivo in INDICES:
        existe = consultar(cur, """SELECT 1 FROM information_schema.STATISTICS
                                   WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND INDEX_NAME = %s LIMIT 1""",
                           (BASE, tabla, nombre))
        if existe:
            filas.append((tabla, nombre, columnas, motivo, 'Ya existía'))
            continue
        # En línea: la aplicación puede seguir leyendo y escribiendo mientras se crea
        cur.execute(f"ALTER TABLE {BASE}.{tabla} ADD INDEX {nombre} ({columnas}), ALGORITHM=INPLACE, LOCK=NONE")
        filas.append((tabla, nombre, columnas, motivo, 'Creado'))
    return filas


def eliminar_redundantes(cur) -> list:
    """Quita índices cuyas columnas ya están al inicio de otro índice: gastan espacio y frenan las escrituras."""
    filas = []
    for tabla, redundante, cols, dominante, cols_dom in consultar(cur, """
            SELECT table_name, redundant_index_name, redundant_index_columns, dominant_index_name,
                   dominant_index_columns
            FROM sys.schema_redundant_indexes WHERE table_schema = %s""", (BASE,)):
        # La llave foránea sigue respaldada por el índice dominante, que empieza con las mismas columnas
        cur.execute(f"ALTER TABLE {BASE}.{tabla} DROP INDEX {redundante}, ALGORITHM=INPLACE, LOCK=NONE")
        filas.append((tabla, redundante, cols, f"{dominante} ({cols_dom})", 'Eliminado'))
    return filas


def tamanos(cur) -> dict:
    return {f[0]: f[1:] for f in consultar(cur, """
        SELECT TABLE_NAME, TABLE_ROWS, DATA_LENGTH, INDEX_LENGTH, DATA_FREE
        FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE'
        ORDER BY TABLE_NAME""", (BASE,))}


def mantenimiento(cur, tablas) -> dict:
    lista = ', '.join(f'{BASE}.{t}' for t in tablas)
    resultado = {}
    for operacion in ('CHECK', 'ANALYZE', 'OPTIMIZE'):
        filas = consultar(cur, f"{operacion} TABLE {lista}")
        for tabla, _, tipo, mensaje in filas:
            tabla = tabla.split('.')[-1]
            actual = resultado.setdefault(tabla, {})
            # OPTIMIZE en InnoDB responde con una nota (reconstruye la tabla) y luego 'OK'
            if tipo == 'status' or operacion not in actual:
                actual[operacion] = mensaje
    return resultado


def revisar_uso(cur) -> tuple:
    sin_uso = consultar(cur, "SELECT object_name, index_name FROM sys.schema_unused_indexes "
                             "WHERE object_schema = %s ORDER BY object_name", (BASE,))
    uso = consultar(cur, """
        SELECT OBJECT_NAME, INDEX_NAME, COUNT_READ, COUNT_WRITE
        FROM performance_schema.table_io_waits_summary_by_index_usage
        WHERE OBJECT_SCHEMA = %s AND INDEX_NAME IS NOT NULL AND COUNT_STAR > 0
        ORDER BY COUNT_READ DESC LIMIT 12""", (BASE,))
    return sin_uso, uso


def generar_reporte(respaldo, antes_idx, rendimiento, aplicados, t_antes, mant, t_despues, sin_uso,
                    redundantes, uso, despues_idx) -> str:
    md = ["# Evidencia · Administración de índices y mantenimiento de la base de datos",
          f"Base `{BASE}` · generado el {datetime.now():%d/%m/%Y %H:%M} con `py database/mantenimiento_indices.py`",
          "", f"Respaldo previo a los cambios: {respaldo}", "",
          "## 1. Índices existentes antes del mantenimiento", "",
          tabla_md(['Tabla', 'Índice', 'Columnas', 'Único', 'Cardinalidad', 'Tipo'], antes_idx), "",
          "Las llaves primarias y `UNIQUE` evitan duplicados; los índices de llaves foráneas los crea InnoDB "
          "para validar las relaciones. Ninguno cubría los filtros por fecha o por estado que usa el sistema.", "",
          f"## 2. Prueba de rendimiento: sin índice vs con índice ({RENTAS_DEMO:,} rentas simuladas)", "",
          f"Base de prueba `{BASE_DEMO}` con dos años de operación (una renta cada 5 minutos). "
          "Tiempo = mediana de 7 ejecuciones.", ""]
    filas = []
    for nombre, _, (p_a, t_a), (p_d, t_d) in rendimiento:
        mejora = f"{t_a / t_d:.0f}× más rápida" if t_d > 0 and t_a / t_d >= 1.5 else 'sin mejora'
        filas.append((nombre, f"{p_a['type']} · {p_a['key'] or '—'} · {p_a['rows']:,}",
                      f"{p_d['type']} · {p_d['key'] or '—'} · {p_d['rows']:,}",
                      f"{t_a:.1f} ms", f"{t_d:.2f} ms", mejora))
    md += [tabla_md(['Consulta', 'EXPLAIN sin índice (tipo · índice · filas)', 'EXPLAIN con índice',
                     'Tiempo sin índice', 'Tiempo con índice', 'Resultado'], filas), "",
           "Cómo leer `EXPLAIN`: `ALL` = lee la tabla completa; `range`/`ref` = va directo a las filas con el "
           "índice. *filas* es cuántas filas estima revisar MySQL.", "",
           "**Hallazgo:** con `DATE(fecha_renta) = día` MySQL no puede usar el índice porque aplica una función "
           "a la columna (sigue en `ALL`). Por eso se cambió el corte de caja (`corte_service.py`) a un rango "
           "`fecha_renta >= día AND fecha_renta < día + 1`, que sí lo aprovecha.", "",
           "Consultas probadas:", "```sql", *[sql + ';' for _, sql, _, _ in rendimiento], "```", "",
           "## 3. Índices creados en la base del sistema", "",
           tabla_md(['Tabla', 'Índice', 'Columnas', 'Consulta que lo usa', 'Resultado'], aplicados), "",
           "Se crean con `ALGORITHM=INPLACE, LOCK=NONE`: el sistema sigue funcionando mientras se construyen. "
           "También quedaron en `database/schema.sql` para instalaciones nuevas.", "",
           "## 4. Mantenimiento de tablas", "",
           tabla_md(['Tabla', 'CHECK (integridad)', 'ANALYZE (estadísticas)', 'OPTIMIZE (desfragmentar)'],
                    [(t, m.get('CHECK'), m.get('ANALYZE'), m.get('OPTIMIZE')) for t, m in sorted(mant.items())]),
           "", "- **CHECK TABLE**: verifica que la tabla y sus índices no estén dañados.",
           "- **ANALYZE TABLE**: actualiza las estadísticas que usa el optimizador para elegir índice.",
           "- **OPTIMIZE TABLE**: en InnoDB reconstruye la tabla (de ahí la nota *doing recreate + analyze*) "
           "y libera el espacio que dejaron filas borradas.", "",
           "### Tamaño de las tablas antes y después", ""]
    filas = []
    for t in sorted(t_antes):
        a, d = t_antes[t], t_despues.get(t, t_antes[t])
        filas.append((t, d[0], tamano(a[1]), tamano(a[2]), tamano(d[2]), tamano(a[3]), tamano(d[3])))
    md += [tabla_md(['Tabla', 'Filas (aprox.)', 'Datos', 'Índices antes', 'Índices después',
                     'Espacio libre antes', 'Espacio libre después'], filas), "",
           "Los índices nuevos ocupan unos KB y a cambio evitan leer tablas completas conforme crezcan las rentas.",
           "", "## 5. Uso de los índices", "", "### Índices más usados desde el último arranque", ""]
    md.append(tabla_md(['Tabla', 'Índice', 'Lecturas', 'Escrituras'], uso) if uso else
              "Aún sin lecturas registradas desde el último arranque.")
    md += ["", "### Índices redundantes (revisados con sys.schema_redundant_indexes)", ""]
    if redundantes:
        md += ["Un índice es redundante cuando sus columnas ya están al inicio de otro: MySQL puede usar el otro "
               "y el redundante solo ocupa espacio y hace más lentas las escrituras.", "",
               tabla_md(['Tabla', 'Índice redundante', 'Columnas', 'Lo cubre', 'Acción'], redundantes)]
    else:
        md.append("Ninguno: no hay índices duplicados que gasten espacio sin aportar.")
    md += ["", "### Índices sin uso desde el último arranque", ""]
    if sin_uso:
        md += [tabla_md(['Tabla', 'Índice'], sin_uso), "",
               "Se conservan: la mayoría respaldan llaves foráneas o `UNIQUE` (integridad), y el contador se "
               "reinicia con cada arranque del servidor. Se revisan de nuevo tras un mes de operación."]
    else:
        md.append("Todos los índices se han usado.")
    md += ["", "## 6. Índices finales", "",
           tabla_md(['Tabla', 'Índice', 'Columnas', 'Único', 'Cardinalidad', 'Tipo'], despues_idx), "",
           "## 7. Plan de mantenimiento", "",
           tabla_md(['Frecuencia', 'Tarea', 'Comando'], [
               ('Diario', 'Respaldo completo', 'py database/respaldar.py'),
               ('Semanal', 'Revisar integridad y actualizar estadísticas',
                f'mysqlcheck -u root -p --check --analyze {BASE}'),
               ('Mensual', 'Desfragmentar tablas con más movimiento',
                f'mysqlcheck -u root -p --optimize {BASE}'),
               ('Mensual', 'Revisar logs, consultas lentas e índices sin uso',
                'py database/analizar_logs.py y este script'),
               ('Cuando cambie una consulta', 'Revisar su plan', 'EXPLAIN SELECT ...'),
           ]), "",
           "Todo el mantenimiento completo se repite con: `py database/mantenimiento_indices.py`"]
    return '\n'.join(md)


def main():
    if '--sin-respaldo' in sys.argv:
        respaldo = 'omitido (--sin-respaldo)'
    else:
        from respaldar import respaldar
        respaldo = f"`database/respaldos/{os.path.basename(respaldar())}`"
        print(f"Respaldo creado: {respaldo}")

    conn = conectar_admin(BASE)
    cur = conn.cursor()
    cur.execute("SET SESSION information_schema_stats_expiry = 0")  # tamaños al momento, sin caché
    antes_idx = indices_actuales(cur)
    t_antes = tamanos(cur)
    print(f"Prueba de rendimiento con {RENTAS_DEMO:,} rentas (tarda unos segundos)...")
    rendimiento = prueba_rendimiento(cur)
    print("Creando índices en la base del sistema...")
    aplicados = aplicar_indices(cur)
    redundantes = eliminar_redundantes(cur)
    print("CHECK, ANALYZE y OPTIMIZE...")
    mant = mantenimiento(cur, list(t_antes))
    t_despues = tamanos(cur)
    sin_uso, uso = revisar_uso(cur)
    despues_idx = indices_actuales(cur)
    conn.close()

    ruta = guardar('evidencia_indices.md', generar_reporte(respaldo, antes_idx, rendimiento, aplicados, t_antes,
                                                           mant, t_despues, sin_uso, redundantes, uso, despues_idx))
    print()
    for nombre, _, (p_a, t_a), (p_d, t_d) in rendimiento:
        print(f"  {nombre[:52]:<52} {p_a['type']:>5} {t_a:8.1f} ms  ->  {p_d['type']:>5} {t_d:7.2f} ms")
    print()
    for tabla, nombre, _, _, res in aplicados:
        print(f"  {tabla:<16} {nombre:<30} {res}")
    print(f"\nEvidencia generada: {ruta}")


if __name__ == '__main__':
    main()
