# Evidencia · Identificación y análisis de los archivos LOG del SGBD
Servidor MySQL 26.7.0 · base `amistoso` · generado el 02/12/2026 15:48 con `py database/analizar_logs.py`

## 1. Identificación de los archivos LOG

| Log | Para qué sirve | Estado | Ubicación | Configuración |
|---|---|---|---|---|
| Log de errores (error log) | Arranques, apagados, fallas y advertencias del servidor | Activo | C:\ProgramData\MySQL\MySQL Server 26.7\Data\EDUARDO87F.err | log_error_verbosity=2 (errores + advertencias) |
| Log general (general log) | Registra TODA sentencia que llega al servidor | Apagado | C:\ProgramData\MySQL\MySQL Server 26.7\Data\EDUARDO87F.log | Apagado a propósito: llena el disco y baja el rendimiento. Se enciende solo para depurar. |
| Log de consultas lentas (slow query log) | Consultas que tardan más de long_query_time | Activo | C:\ProgramData\MySQL\MySQL Server 26.7\Data\EDUARDO87F-slow.log | long_query_time=10 s; log_output=FILE |
| Log binario (binary log) | Todos los cambios a los datos; sirve para recuperación a un punto en el tiempo y replicación | Activo | C:\ProgramData\MySQL\MySQL Server 26.7\Data\EDUARDO87F-bin.NNNNNN (6 archivos, 27.6 MB) | formato ROW; se conservan 30 días; sync_binlog=1; GTID ON |
| Log de rehacer (redo log de InnoDB) | Cambios confirmados aún no escritos en las tablas; con él InnoDB se recupera solo tras un apagón | Activo | C:\ProgramData\MySQL\MySQL Server 26.7\Data\#innodb_redo | capacidad 100.0 MB; innodb_flush_log_at_trx_commit=1 (se escribe en disco en cada COMMIT) |
| Log de deshacer (undo log de InnoDB) | Versiones anteriores de las filas; permite ROLLBACK y lecturas consistentes | Activo | C:\ProgramData\MySQL\MySQL Server 26.7\Data\undo_001, C:\ProgramData\MySQL\MySQL Server 26.7\Data\undo_002 | 2 espacios de undo |
| Doublewrite buffer | Copia de páginas antes de escribirlas; evita páginas a medio escribir | Activo | C:\ProgramData\MySQL\MySQL Server 26.7\Data\#ib_*.dblwr | innodb_doublewrite=ON |

Consultas usadas para identificarlos:
```sql
SHOW VARIABLES WHERE Variable_name IN ('log_error','general_log','general_log_file',
  'slow_query_log','slow_query_log_file','long_query_time','log_bin','binlog_format');
SHOW BINARY LOGS;
SHOW GLOBAL STATUS LIKE 'Innodb_redo_log%';
SELECT FILE_NAME FROM information_schema.FILES WHERE FILE_TYPE = 'UNDO LOG';
```

### Archivos del log binario

| Archivo | Tamaño | Cifrado |
|---|---|---|
| EDUARDO87F-bin.000009 | 2.0 MB | No |
| EDUARDO87F-bin.000010 | 221 B | No |
| EDUARDO87F-bin.000011 | 221 B | No |
| EDUARDO87F-bin.000012 | 221 B | No |
| EDUARDO87F-bin.000013 | 221 B | No |
| EDUARDO87F-bin.000014 | 25.6 MB | No |

Redo log: LSN actual 226430827 · último checkpoint 226430827. Si son iguales, todo lo confirmado ya está en las tablas.

## 2. Análisis del log de errores

Periodo registrado: 21/09/2026 a 01/12/2026. Se lee con SQL desde `performance_schema.error_log` (la carpeta de datos está protegida por Windows).

| Prioridad | Mensajes |
|---|---|
| Error | 0 |
| Warning | 39 |
| System | 150 |
| Note | 0 |

### Errores y advertencias por tipo

| Código | Prioridad | Veces | Última vez | Qué significa | Acción |
|---|---|---|---|---|---|
| MY-015696 | Warning | 26 | 01/12/2026 | El canal TLS no exige algoritmos post-cuánticos. | Informativa. La conexión sigue cifrada; no requiere acción en un servidor local. |
| MY-010068 | Warning | 13 | 01/12/2026 | El certificado CA de MySQL es autofirmado. | Normal en instalación local. En la nube se usa un certificado de una autoridad reconocida. |

### Arranques y apagados del servidor

- Arranques: **13** · Apagados limpios: **9**
- Cierres no limpios (el servidor arrancó sin haberse apagado bien antes; p. ej. se apagó la computadora sin detener MySQL): **3**
- Arranques que necesitaron recuperación automática de InnoDB (redo log): 28/09/2026 02:11, 28/09/2026 03:18, 12/10/2026 02:28
- En todos los casos el servidor quedó "ready for connections" sin pérdida de datos. Ver `evidencia_recuperacion.md`.

## 3. Análisis del log binario

Se decodificaron los 6 archivos con `mysqlbinlog --base64-output=DECODE-ROWS --verbose`. Cambios registrados en la base `amistoso` entre 261027 23:54:12 y 261028 10:46:51 (formato AAMMDD):

| Tabla | INSERT | UPDATE | DELETE | Total |
|---|---|---|---|---|
| auditoria_login | 26 | 0 | 0 | 26 |
| articulos | 0 | 13 | 0 | 13 |
| renta_detalles | 4 | 6 | 0 | 10 |
| historial_bateria | 6 | 0 | 0 | 6 |
| rentas | 4 | 0 | 0 | 4 |
| usuarios | 2 | 0 | 0 | 2 |

La tabla con más movimiento es `auditoria_login`: es la que más se beneficia de índices y la primera que conviene revisar en el mantenimiento.

Ejemplo: un cambio a `articulos` tal como quedó en el log. `WHERE` es la fila antes del cambio y `SET` la fila después. Columnas: `@1` id, `@2` número de artículo, `@5` minutos de batería restantes, `@7` estado (1 = DISPONIBLE, 2 = RENTADO, 3 = GUARDADO).
```
# 261027 23:55:07
### UPDATE `amistoso`.`articulos`
### WHERE
###   @1=1
###   @2='001'
###   @3=1
###   @4=1
###   @5=40
###   @6=20
###   @7=1
###   @8=1790024872
### SET
###   @1=1
###   @2='001'
###   @3=1
###   @4=1
###   @5=10
###   @6=20
###   @7=2
###   @8=1790024872
```

## 4. Análisis de consultas (slow log y performance_schema)

- Consultas atendidas desde el último arranque: 3883 en 22 h
- Consultas lentas registradas en el slow log (> 10 s): **0**
- Lecturas de tabla completa (Select_scan): 362 · joins sin índice (Select_full_join): 46

### Consultas de la aplicación que más tiempo consumen

| Consulta (normalizada) | Veces | Total ms | Promedio ms | Filas leídas | Filas enviadas | Sin índice |
|---|---|---|---|---|---|---|
| SELECT COUNT ( * ) FROM `articulos` | 2 | 91.57 | 45.784 | 0 | 2 | 0 |
| UPDATE `articulos` SET `estado` = `estado` WHERE `id` = ? | 3 | 15.61 | 5.203 | 0 | 0 | 0 |

### Consultas que no usaron índice

Ninguna.

Se excluyen las lecturas completas que hace `mysqldump` al respaldar (son intencionales). Las consultas de esta lista son las que se atienden en `evidencia_indices.md`.

## 5. Conclusiones

1. El servidor tiene **0 errores** y 39 advertencias en el periodo; las advertencias son de configuración TLS y no afectan la operación.
2. Hubo 3 cierres no limpios; InnoDB se recuperó solo con el redo log. Recomendación: detener el servicio MySQL antes de apagar el equipo.
3. El log binario está activo (formato ROW, 30 días de retención): junto con los respaldos permite recuperar la base a cualquier momento.
4. El log general se deja apagado en operación normal por rendimiento; el slow log queda encendido para detectar consultas lentas.
5. `innodb_flush_log_at_trx_commit=1`, `sync_binlog=1` y el doublewrite activo garantizan que una venta confirmada no se pierde aunque se corte la luz.

## Cómo mostrarlo en vivo

- **MySQL Workbench** › *Server* › *Server Logs*: pestañas *Error Log* y *Slow Log*.
- **Workbench** › *Server* › *Status and System Variables*: buscar `log_`.
- Consola: `mysqlbinlog --read-from-remote-server -u root -p --base64-output=DECODE-ROWS -v EDUARDO87F-bin.000014`
- Consola: `SELECT LOGGED, PRIO, ERROR_CODE, DATA FROM performance_schema.error_log ORDER BY LOGGED DESC LIMIT 20;`
