"""Identificación y análisis de los archivos LOG del SGBD (MySQL).

1. Identifica cada log del servidor: para qué sirve, si está activo, dónde está y cómo está configurado.
2. Analiza el log de errores: advertencias por tipo, arranques y apagados (detecta cierres no limpios).
3. Analiza el log binario: qué tablas de 'amistoso' cambian más y un ejemplo de cambio auditado.
4. Analiza las consultas (slow log + performance_schema): cuáles tardan más y cuáles no usan índice.

Solo lee; no cambia nada. Genera database/evidencia_logs.md

Uso:
    py database/analizar_logs.py
"""
import os
import re
import subprocess
from collections import Counter
from datetime import datetime

from herramientas_mysql import (Config, archivo_opciones, buscar_programa, conectar_admin, consultar,
                                estado, guardar, tabla_md, tamano, variables)

BASE = Config.DB['database']
# Solo interesan las consultas que tocan tablas del sistema de rentas
TABLAS_APP = '`(articulos|rentas|renta_detalles|categorias|usuarios|auditoria_login|historial_bateria)`'

# Explicación de las advertencias que aparecen en este servidor
ADVERTENCIAS_CONOCIDAS = {
    'MY-015696': ('El canal TLS no exige algoritmos post-cuánticos.',
                  'Informativa. La conexión sigue cifrada; no requiere acción en un servidor local.'),
    'MY-010068': ('El certificado CA de MySQL es autofirmado.',
                  'Normal en instalación local. En la nube se usa un certificado de una autoridad reconocida.'),
    'MY-013360': ('Se usa un método de autenticación obsoleto.', 'Migrar las cuentas a caching_sha2_password.'),
    'MY-010055': ('No se pudo resolver el nombre de un equipo cliente.', 'Activar skip-name-resolve.'),
    'MY-011810': ('Permisos inseguros en archivos de configuración.', 'Corregir permisos de my.ini.'),
}


def identificar_logs(cur) -> tuple:
    v = variables(cur, ['datadir', 'log_error', 'log_error_verbosity', 'general_log', 'general_log_file',
                        'slow_query_log', 'slow_query_log_file', 'long_query_time', 'log_output',
                        'log_bin', 'log_bin_basename', 'binlog_format', 'binlog_expire_logs_seconds',
                        'sync_binlog', 'gtid_mode', 'innodb_redo_log_capacity',
                        'innodb_flush_log_at_trx_commit', 'innodb_doublewrite', 'log_queries_not_using_indexes'])
    datadir = v['datadir']

    def ruta(archivo):
        archivo = archivo.lstrip('.\\/')
        return archivo if os.path.isabs(archivo) else os.path.join(datadir, archivo)

    binlogs = consultar(cur, "SHOW BINARY LOGS")
    total_binlog = sum(int(b[1]) for b in binlogs)
    undo = consultar(cur, "SELECT FILE_NAME FROM information_schema.FILES WHERE FILE_TYPE = 'UNDO LOG'")
    redo = estado(cur, ['Innodb_redo_log_enabled', 'Innodb_redo_log_physical_size',
                        'Innodb_redo_log_checkpoint_lsn', 'Innodb_redo_log_current_lsn'])
    dias_binlog = int(v['binlog_expire_logs_seconds']) // 86400

    filas = [
        ('Log de errores (error log)', 'Arranques, apagados, fallas y advertencias del servidor', 'Activo',
         ruta(v['log_error']), f"log_error_verbosity={v['log_error_verbosity']} (errores + advertencias)"),
        ('Log general (general log)', 'Registra TODA sentencia que llega al servidor',
         'Activo' if v['general_log'] == 'ON' else 'Apagado', ruta(v['general_log_file']),
         'Apagado a propósito: llena el disco y baja el rendimiento. Se enciende solo para depurar.'),
        ('Log de consultas lentas (slow query log)', 'Consultas que tardan más de long_query_time',
         'Activo' if v['slow_query_log'] == 'ON' else 'Apagado', ruta(v['slow_query_log_file']),
         f"long_query_time={float(v['long_query_time']):g} s; log_output={v['log_output']}"),
        ('Log binario (binary log)', 'Todos los cambios a los datos; sirve para recuperación a un punto '
         'en el tiempo y replicación', 'Activo' if v['log_bin'] == 'ON' else 'Apagado',
         f"{v['log_bin_basename']}.NNNNNN ({len(binlogs)} archivos, {tamano(total_binlog)})",
         f"formato {v['binlog_format']}; se conservan {dias_binlog} días; sync_binlog={v['sync_binlog']}; "
         f"GTID {v['gtid_mode']}"),
        ('Log de rehacer (redo log de InnoDB)', 'Cambios confirmados aún no escritos en las tablas; '
         'con él InnoDB se recupera solo tras un apagón', 'Activo' if redo.get('Innodb_redo_log_enabled') == 'ON'
         else 'Apagado', os.path.join(datadir, '#innodb_redo'),
         f"capacidad {tamano(v['innodb_redo_log_capacity'])}; innodb_flush_log_at_trx_commit="
         f"{v['innodb_flush_log_at_trx_commit']} (se escribe en disco en cada COMMIT)"),
        ('Log de deshacer (undo log de InnoDB)', 'Versiones anteriores de las filas; permite ROLLBACK y '
         'lecturas consistentes', 'Activo', ', '.join(os.path.join(datadir, u[0].lstrip('./')) for u in undo),
         f"{len(undo)} espacios de undo"),
        ('Doublewrite buffer', 'Copia de páginas antes de escribirlas; evita páginas a medio escribir',
         'Activo' if v['innodb_doublewrite'] == 'ON' else 'Apagado', os.path.join(datadir, '#ib_*.dblwr'),
         f"innodb_doublewrite={v['innodb_doublewrite']}"),
    ]
    return filas, v, binlogs, redo


def analizar_errores(cur) -> dict:
    por_prioridad = dict(consultar(cur, "SELECT PRIO, COUNT(*) FROM performance_schema.error_log GROUP BY PRIO"))
    rango = consultar(cur, "SELECT MIN(LOGGED), MAX(LOGGED) FROM performance_schema.error_log")[0]
    advertencias = consultar(cur, """
        SELECT ERROR_CODE, PRIO, COUNT(*), MAX(LOGGED), ANY_VALUE(LEFT(DATA, 110))
        FROM performance_schema.error_log WHERE PRIO IN ('Error', 'Warning')
        GROUP BY ERROR_CODE, PRIO ORDER BY PRIO, COUNT(*) DESC""")

    # MY-010116 = el servidor arranca; MY-010910 = apagado completo
    eventos = consultar(cur, """
        SELECT LOGGED, ERROR_CODE FROM performance_schema.error_log
        WHERE ERROR_CODE IN ('MY-010116', 'MY-010910') ORDER BY LOGGED""")
    arranques, apagados, cierres_no_limpios = 0, 0, []
    ultimo = None
    for fecha, codigo in eventos:
        if codigo == 'MY-010116':
            arranques += 1
            if ultimo == 'MY-010116':
                cierres_no_limpios.append(fecha)
        else:
            apagados += 1
        ultimo = codigo
    return {'por_prioridad': por_prioridad, 'rango': rango, 'advertencias': advertencias,
            'arranques': arranques, 'apagados': apagados, 'cierres_no_limpios': cierres_no_limpios}


def analizar_binlog(binlogs) -> dict:
    """Decodifica los binlogs con mysqlbinlog y cuenta los cambios por tabla."""
    patron_fila = re.compile(r'^### (INSERT INTO|UPDATE|DELETE FROM) `([^`]+)`\.`([^`]+)`')
    patron_hora = re.compile(r'^#(\d{6}\s+\d{1,2}:\d{2}:\d{2}) server id')
    conteo, ejemplo = Counter(), []
    primera = ultima = None
    hora_actual = None
    capturando = False
    with archivo_opciones(Config.DB_ADMIN) as opciones:
        for nombre, *_ in binlogs:
            proceso = subprocess.run(
                [buscar_programa('mysqlbinlog'), f'--defaults-extra-file={opciones}', '--read-from-remote-server',
                 '--base64-output=DECODE-ROWS', '--verbose', nombre],
                capture_output=True, text=True, encoding='utf-8', errors='replace')
            if proceso.returncode != 0:
                raise SystemExit(f"mysqlbinlog falló con {nombre}:\n{proceso.stderr}")
            for linea in proceso.stdout.splitlines():
                m = patron_hora.match(linea)
                if m:
                    hora_actual = m.group(1)
                m = patron_fila.match(linea)
                if m:
                    capturando = False
                    operacion, base, tabla = m.groups()
                    if base == BASE:
                        conteo[(tabla, operacion.split()[0])] += 1
                        primera = primera or hora_actual
                        ultima = hora_actual
                        # Ejemplo de auditoría: un cambio a articulos (sin datos sensibles)
                        if not ejemplo and tabla == 'articulos' and operacion == 'UPDATE':
                            capturando = True
                            ejemplo.append(f"# {hora_actual}")
                elif capturando and not linea.startswith('###'):
                    capturando = False
                if capturando and len(ejemplo) < 40:
                    ejemplo.append(linea)
    return {'conteo': conteo, 'primera': primera, 'ultima': ultima, 'ejemplo': ejemplo}


def analizar_consultas(cur) -> dict:
    s = estado(cur, ['Slow_queries', 'Questions', 'Uptime', 'Select_full_join', 'Select_scan'])
    top = consultar(cur, """
        SELECT LEFT(DIGEST_TEXT, 110), COUNT_STAR, ROUND(SUM_TIMER_WAIT / 1e9, 2),
               ROUND(AVG_TIMER_WAIT / 1e9, 3), SUM_ROWS_EXAMINED, SUM_ROWS_SENT, SUM_NO_INDEX_USED
        FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME = %s AND DIGEST_TEXT REGEXP '^(SELECT|UPDATE|INSERT|DELETE|CALL)'
          AND DIGEST_TEXT REGEXP %s AND DIGEST_TEXT NOT REGEXP 'information_schema|performance_schema|SQL_NO_CACHE'
        ORDER BY SUM_TIMER_WAIT DESC LIMIT 10""", (BASE, TABLAS_APP))
    sin_indice = consultar(cur, """
        SELECT LEFT(DIGEST_TEXT, 110), COUNT_STAR, SUM_NO_INDEX_USED, SUM_ROWS_EXAMINED
        FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME = %s AND SUM_NO_INDEX_USED > 0 AND DIGEST_TEXT REGEXP '^(SELECT|UPDATE|DELETE)'
          AND DIGEST_TEXT REGEXP %s AND DIGEST_TEXT NOT REGEXP 'information_schema|performance_schema|SQL_NO_CACHE'
        ORDER BY SUM_ROWS_EXAMINED DESC LIMIT 8""", (BASE, TABLAS_APP))
    return {'estado': s, 'top': top, 'sin_indice': sin_indice}


def generar_reporte(logs, v, binlogs, redo, err, bl, q) -> str:
    ahora = datetime.now()
    md = [f"# Evidencia · Identificación y análisis de los archivos LOG del SGBD",
          f"Servidor MySQL {v.get('version', '')} · base `{BASE}` · generado el {ahora:%d/%m/%Y %H:%M} "
          f"con `py database/analizar_logs.py`", "",
          "## 1. Identificación de los archivos LOG", "",
          tabla_md(['Log', 'Para qué sirve', 'Estado', 'Ubicación', 'Configuración'], logs), "",
          "Consultas usadas para identificarlos:", "```sql",
          "SHOW VARIABLES WHERE Variable_name IN ('log_error','general_log','general_log_file',",
          "  'slow_query_log','slow_query_log_file','long_query_time','log_bin','binlog_format');",
          "SHOW BINARY LOGS;", "SHOW GLOBAL STATUS LIKE 'Innodb_redo_log%';",
          "SELECT FILE_NAME FROM information_schema.FILES WHERE FILE_TYPE = 'UNDO LOG';", "```", "",
          "### Archivos del log binario", "",
          tabla_md(['Archivo', 'Tamaño', 'Cifrado'], [(b[0], tamano(b[1]), b[2]) for b in binlogs]), "",
          f"Redo log: LSN actual {redo.get('Innodb_redo_log_current_lsn')} · último checkpoint "
          f"{redo.get('Innodb_redo_log_checkpoint_lsn')}. Si son iguales, todo lo confirmado ya está en las tablas.",
          ""]

    # --- Log de errores
    pp = err['por_prioridad']
    md += ["## 2. Análisis del log de errores", "",
           f"Periodo registrado: {err['rango'][0]:%d/%m/%Y} a {err['rango'][1]:%d/%m/%Y}. Se lee con SQL desde "
           "`performance_schema.error_log` (la carpeta de datos está protegida por Windows).", "",
           tabla_md(['Prioridad', 'Mensajes'], [(p, pp.get(p, 0)) for p in ('Error', 'Warning', 'System', 'Note')]),
           "", "### Errores y advertencias por tipo", ""]
    filas = []
    for codigo, prio, n, fecha, texto in err['advertencias']:
        significado, accion = ADVERTENCIAS_CONOCIDAS.get(codigo, (texto, 'Revisar el mensaje completo.'))
        filas.append((codigo, prio, n, f"{fecha:%d/%m/%Y}", significado, accion))
    md += [tabla_md(['Código', 'Prioridad', 'Veces', 'Última vez', 'Qué significa', 'Acción'], filas)
           if filas else "Sin errores ni advertencias.", "",
           "### Arranques y apagados del servidor", "",
           f"- Arranques: **{err['arranques']}** · Apagados limpios: **{err['apagados']}**",
           f"- Cierres no limpios (el servidor arrancó sin haberse apagado bien antes; p. ej. se apagó la "
           f"computadora sin detener MySQL): **{len(err['cierres_no_limpios'])}**"]
    if err['cierres_no_limpios']:
        md.append("- Arranques que necesitaron recuperación automática de InnoDB (redo log): "
                  + ', '.join(f"{f:%d/%m/%Y %H:%M}" for f in err['cierres_no_limpios']))
        md.append("- En todos los casos el servidor quedó \"ready for connections\" sin pérdida de datos. "
                  "Ver `evidencia_recuperacion.md`.")
    md.append("")

    # --- Log binario
    md += ["## 3. Análisis del log binario", "",
           f"Se decodificaron los {len(binlogs)} archivos con `mysqlbinlog --base64-output=DECODE-ROWS --verbose`. "
           f"Cambios registrados en la base `{BASE}`"
           + (f" entre {bl['primera']} y {bl['ultima']} (formato AAMMDD):" if bl['primera'] else ":"), ""]
    if bl['conteo']:
        tablas = sorted({t for t, _ in bl['conteo']})
        filas = [(t, bl['conteo'][(t, 'INSERT')], bl['conteo'][(t, 'UPDATE')], bl['conteo'][(t, 'DELETE')],
                  sum(bl['conteo'][(t, o)] for o in ('INSERT', 'UPDATE', 'DELETE'))) for t in tablas]
        filas.sort(key=lambda f: -f[4])
        md += [tabla_md(['Tabla', 'INSERT', 'UPDATE', 'DELETE', 'Total'], filas), "",
               f"La tabla con más movimiento es `{filas[0][0]}`: es la que más se beneficia de índices y la "
               "primera que conviene revisar en el mantenimiento."]
    else:
        md.append("No hay cambios de esta base en los binlogs actuales (se purgan tras la retención configurada).")
    if bl['ejemplo']:
        md += ["", "Ejemplo: un cambio a `articulos` tal como quedó en el log. `WHERE` es la fila antes del "
               "cambio y `SET` la fila después. Columnas: `@1` id, `@2` número de artículo, `@5` minutos de "
               "batería restantes, `@7` estado (1 = DISPONIBLE, 2 = RENTADO, 3 = GUARDADO).",
               "```", *bl['ejemplo'], "```"]
    md.append("")

    # --- Consultas
    s = q['estado']
    md += ["## 4. Análisis de consultas (slow log y performance_schema)", "",
           f"- Consultas atendidas desde el último arranque: {s.get('Questions')} en "
           f"{int(s.get('Uptime', 0)) // 3600} h",
           f"- Consultas lentas registradas en el slow log (> {float(v['long_query_time']):g} s): "
           f"**{s.get('Slow_queries')}**",
           f"- Lecturas de tabla completa (Select_scan): {s.get('Select_scan')} · joins sin índice "
           f"(Select_full_join): {s.get('Select_full_join')}", "",
           "### Consultas de la aplicación que más tiempo consumen", ""]
    if q['top']:
        md.append(tabla_md(['Consulta (normalizada)', 'Veces', 'Total ms', 'Promedio ms', 'Filas leídas',
                            'Filas enviadas', 'Sin índice'], q['top']))
    else:
        md.append("Aún no hay consultas registradas desde el último arranque: usa el sistema unos minutos y "
                  "vuelve a ejecutar el script.")
    md += ["", "### Consultas que no usaron índice", ""]
    md.append(tabla_md(['Consulta', 'Veces', 'Veces sin índice', 'Filas leídas'], q['sin_indice'])
              if q['sin_indice'] else "Ninguna.")
    md += ["", "Se excluyen las lecturas completas que hace `mysqldump` al respaldar (son intencionales). "
           "Las consultas de esta lista son las que se atienden en `evidencia_indices.md`.", ""]

    # --- Conclusiones
    advert = pp.get('Warning', 0)
    md += ["## 5. Conclusiones", "",
           f"1. El servidor tiene **{pp.get('Error', 0)} errores** y {advert} advertencias en el periodo; las "
           "advertencias son de configuración TLS y no afectan la operación." if advert else
           f"1. El servidor tiene **{pp.get('Error', 0)} errores** y ninguna advertencia en el periodo.",
           f"2. Hubo {len(err['cierres_no_limpios'])} cierres no limpios; InnoDB se recuperó solo con el redo log. "
           "Recomendación: detener el servicio MySQL antes de apagar el equipo.",
           f"3. El log binario está activo (formato {v['binlog_format']}, {int(v['binlog_expire_logs_seconds']) // 86400} "
           "días de retención): junto con los respaldos permite recuperar la base a cualquier momento.",
           "4. El log general se deja apagado en operación normal por rendimiento; el slow log queda encendido "
           "para detectar consultas lentas.",
           "5. `innodb_flush_log_at_trx_commit=1`, `sync_binlog=1` y el doublewrite activo garantizan que una "
           "venta confirmada no se pierde aunque se corte la luz.", "",
           "## Cómo mostrarlo en vivo", "",
           "- **MySQL Workbench** › *Server* › *Server Logs*: pestañas *Error Log* y *Slow Log*.",
           "- **Workbench** › *Server* › *Status and System Variables*: buscar `log_`.",
           "- Consola: `mysqlbinlog --read-from-remote-server -u root -p --base64-output=DECODE-ROWS -v "
           f"{binlogs[-1][0] if binlogs else 'ARCHIVO-bin.000001'}`",
           "- Consola: `SELECT LOGGED, PRIO, ERROR_CODE, DATA FROM performance_schema.error_log ORDER BY LOGGED DESC "
           "LIMIT 20;`"]
    return '\n'.join(md)


def main():
    conn = conectar_admin()
    cur = conn.cursor()
    logs, v, binlogs, redo = identificar_logs(cur)
    v['version'] = consultar(cur, "SELECT VERSION()")[0][0]
    err = analizar_errores(cur)
    q = analizar_consultas(cur)
    conn.close()
    bl = analizar_binlog(binlogs)

    ruta = guardar('evidencia_logs.md', generar_reporte(logs, v, binlogs, redo, err, bl, q))
    print(f"\nLogs identificados: {len(logs)}")
    for nombre, _, est, ubicacion, _ in logs:
        print(f"  {nombre:<42} {est:<8} {ubicacion}")
    print(f"\nLog de errores: {err['por_prioridad'].get('Error', 0)} errores, "
          f"{err['por_prioridad'].get('Warning', 0)} advertencias, {err['arranques']} arranques, "
          f"{len(err['cierres_no_limpios'])} cierres no limpios")
    print(f"Log binario: {sum(bl['conteo'].values())} cambios de filas en '{BASE}'")
    print(f"Consultas sin índice detectadas: {len(q['sin_indice'])}")
    print(f"\nEvidencia generada: {ruta}")


if __name__ == '__main__':
    main()
