# Evidencia · Administración de índices y mantenimiento de la base de datos
Base `amistoso` · generado el 02/12/2026 15:48 con `py database/mantenimiento_indices.py`

Respaldo previo a los cambios: `database/respaldos/amistoso_2026-12-02_1548.sql`

## 1. Índices existentes antes del mantenimiento

| Tabla | Índice | Columnas | Único | Cardinalidad | Tipo |
|---|---|---|---|---|---|
| articulos | PRIMARY | id | Sí | 4 | BTREE |
| articulos | categoria_id | categoria_id | No | 4 | BTREE |
| articulos | numero_articulo | numero_articulo | Sí | 4 | BTREE |
| auditoria_login | PRIMARY | id | Sí | 32 | BTREE |
| auditoria_login | usuario_id | usuario_id | No | 4 | BTREE |
| categorias | PRIMARY | id | Sí | 4 | BTREE |
| categorias | nombre | nombre | Sí | 4 | BTREE |
| historial_bateria | PRIMARY | id | Sí | 6 | BTREE |
| historial_bateria | idx_historial_articulo_fecha | articulo_id, fecha_hora | No | 6 | BTREE |
| historial_bateria | renta_detalle_id | renta_detalle_id | No | 3 | BTREE |
| renta_detalles | PRIMARY | id | Sí | 8 | BTREE |
| renta_detalles | articulo_id | articulo_id | No | 3 | BTREE |
| renta_detalles | renta_id | renta_id | No | 7 | BTREE |
| rentas | PRIMARY | id | Sí | 7 | BTREE |
| rentas | usuario_id | usuario_id | No | 1 | BTREE |
| usuarios | PRIMARY | id | Sí | 3 | BTREE |
| usuarios | nombre_usuario | nombre_usuario | Sí | 3 | BTREE |

Las llaves primarias y `UNIQUE` evitan duplicados; los índices de llaves foráneas los crea InnoDB para validar las relaciones. Ninguno cubría los filtros por fecha o por estado que usa el sistema.

## 2. Prueba de rendimiento: sin índice vs con índice (200,000 rentas simuladas)

Base de prueba `pr_demo_indices` con dos años de operación (una renta cada 5 minutos). Tiempo = mediana de 7 ejecuciones.

| Consulta | EXPLAIN sin índice (tipo · índice · filas) | EXPLAIN con índice | Tiempo sin índice | Tiempo con índice | Resultado |
|---|---|---|---|---|---|
| Corte de caja · forma anterior: DATE(fecha_renta) = día | ALL · — · 200,096 | ALL · — · 200,096 | 53.0 ms | 51.47 ms | sin mejora |
| Corte de caja · rango de fechas | ALL · — · 200,096 | range · idx_rentas_fecha · 274 | 52.6 ms | 0.82 ms | 64× más rápida |
| Rentas activas por hora de entrega | ALL · — · 199,826 | range · idx_detalles_estado_entrega · 8 | 55.0 ms | 0.36 ms | 152× más rápida |
| Entregas tarde del día | ALL · — · 199,826 | range · idx_detalles_entrega_real · 274 | 54.0 ms | 0.77 ms | 70× más rápida |

Cómo leer `EXPLAIN`: `ALL` = lee la tabla completa; `range`/`ref` = va directo a las filas con el índice. *filas* es cuántas filas estima revisar MySQL.

**Hallazgo:** con `DATE(fecha_renta) = día` MySQL no puede usar el índice porque aplica una función a la columna (sigue en `ALL`). Por eso se cambió el corte de caja (`corte_service.py`) a un rango `fecha_renta >= día AND fecha_renta < día + 1`, que sí lo aprovecha.

Consultas probadas:
```sql
SELECT COUNT(*), SUM(monto_total) FROM rentas WHERE DATE(fecha_renta) = '2026-06-15';
SELECT COUNT(*), SUM(monto_total) FROM rentas WHERE fecha_renta >= '2026-06-15' AND fecha_renta < '2026-06-15' + INTERVAL 1 DAY;
SELECT id, renta_id, hora_entrega_programada FROM renta_detalles WHERE estado IN ('ACTIVA','PAUSADA') ORDER BY hora_entrega_programada;
SELECT COUNT(*), COALESCE(SUM(minutos_excedidos), 0) FROM renta_detalles WHERE hora_entrega_real >= '2026-06-15' AND hora_entrega_real < '2026-06-15' + INTERVAL 1 DAY AND minutos_excedidos > 0;
```

## 3. Índices creados en la base del sistema

| Tabla | Índice | Columnas | Consulta que lo usa | Resultado |
|---|---|---|---|---|
| rentas | idx_rentas_fecha | fecha_renta | Corte de caja: ventas del día | Creado |
| renta_detalles | idx_detalles_estado_entrega | estado, hora_entrega_programada | Rentas activas ordenadas por hora de entrega y conteo de rentas en curso | Creado |
| renta_detalles | idx_detalles_entrega_real | hora_entrega_real | Corte de caja: entregas tarde del día | Creado |
| articulos | idx_articulos_estado | estado | Artículos disponibles (nueva renta) y guardados | Creado |
| auditoria_login | idx_auditoria_usuario_exito | usuario_id, exitoso, fecha_hora | Último acceso de cada usuario en Configuración | Creado |

Se crean con `ALGORITHM=INPLACE, LOCK=NONE`: el sistema sigue funcionando mientras se construyen. También quedaron en `database/schema.sql` para instalaciones nuevas.

## 4. Mantenimiento de tablas

| Tabla | CHECK (integridad) | ANALYZE (estadísticas) | OPTIMIZE (desfragmentar) |
|---|---|---|---|
| articulos | OK | OK | OK |
| auditoria_login | OK | OK | OK |
| categorias | OK | OK | OK |
| historial_bateria | OK | OK | OK |
| renta_detalles | OK | OK | OK |
| rentas | OK | OK | OK |
| usuarios | OK | OK | OK |

- **CHECK TABLE**: verifica que la tabla y sus índices no estén dañados.
- **ANALYZE TABLE**: actualiza las estadísticas que usa el optimizador para elegir índice.
- **OPTIMIZE TABLE**: en InnoDB reconstruye la tabla (de ahí la nota *doing recreate + analyze*) y libera el espacio que dejaron filas borradas.

### Tamaño de las tablas antes y después

| Tabla | Filas (aprox.) | Datos | Índices antes | Índices después | Espacio libre antes | Espacio libre después |
|---|---|---|---|---|---|---|
| articulos | 4 | 16.0 KB | 48.0 KB | 48.0 KB | 0 B | 0 B |
| auditoria_login | 32 | 16.0 KB | 32.0 KB | 16.0 KB | 0 B | 0 B |
| categorias | 4 | 16.0 KB | 16.0 KB | 16.0 KB | 0 B | 0 B |
| historial_bateria | 6 | 16.0 KB | 32.0 KB | 32.0 KB | 0 B | 0 B |
| renta_detalles | 8 | 16.0 KB | 64.0 KB | 64.0 KB | 0 B | 0 B |
| rentas | 7 | 16.0 KB | 32.0 KB | 32.0 KB | 0 B | 0 B |
| usuarios | 3 | 16.0 KB | 16.0 KB | 16.0 KB | 0 B | 0 B |

Los índices nuevos ocupan unos KB y a cambio evitan leer tablas completas conforme crezcan las rentas.

## 5. Uso de los índices

### Índices más usados desde el último arranque

Aún sin lecturas registradas desde el último arranque.

### Índices redundantes (revisados con sys.schema_redundant_indexes)

Un índice es redundante cuando sus columnas ya están al inicio de otro: MySQL puede usar el otro y el redundante solo ocupa espacio y hace más lentas las escrituras.

| Tabla | Índice redundante | Columnas | Lo cubre | Acción |
|---|---|---|---|---|
| auditoria_login | usuario_id | usuario_id | idx_auditoria_usuario_exito (usuario_id,exitoso,fecha_hora) | Eliminado |

### Índices sin uso desde el último arranque

| Tabla | Índice |
|---|---|
| articulos | categoria_id |
| articulos | idx_articulos_estado |
| auditoria_login | idx_auditoria_usuario_exito |
| historial_bateria | idx_historial_articulo_fecha |
| historial_bateria | renta_detalle_id |
| renta_detalles | renta_id |
| renta_detalles | articulo_id |
| renta_detalles | idx_detalles_estado_entrega |
| renta_detalles | idx_detalles_entrega_real |
| rentas | usuario_id |
| rentas | idx_rentas_fecha |

Se conservan: la mayoría respaldan llaves foráneas o `UNIQUE` (integridad), y el contador se reinicia con cada arranque del servidor. Se revisan de nuevo tras un mes de operación.

## 6. Índices finales

| Tabla | Índice | Columnas | Único | Cardinalidad | Tipo |
|---|---|---|---|---|---|
| articulos | PRIMARY | id | Sí | 4 | BTREE |
| articulos | categoria_id | categoria_id | No | 4 | BTREE |
| articulos | idx_articulos_estado | estado | No | 2 | BTREE |
| articulos | numero_articulo | numero_articulo | Sí | 4 | BTREE |
| auditoria_login | PRIMARY | id | Sí | 32 | BTREE |
| auditoria_login | idx_auditoria_usuario_exito | usuario_id, exitoso, fecha_hora | No | 32 | BTREE |
| categorias | PRIMARY | id | Sí | 4 | BTREE |
| categorias | nombre | nombre | Sí | 4 | BTREE |
| historial_bateria | PRIMARY | id | Sí | 6 | BTREE |
| historial_bateria | idx_historial_articulo_fecha | articulo_id, fecha_hora | No | 6 | BTREE |
| historial_bateria | renta_detalle_id | renta_detalle_id | No | 3 | BTREE |
| renta_detalles | PRIMARY | id | Sí | 8 | BTREE |
| renta_detalles | articulo_id | articulo_id | No | 3 | BTREE |
| renta_detalles | idx_detalles_entrega_real | hora_entrega_real | No | 8 | BTREE |
| renta_detalles | idx_detalles_estado_entrega | estado, hora_entrega_programada | No | 8 | BTREE |
| renta_detalles | renta_id | renta_id | No | 7 | BTREE |
| rentas | PRIMARY | id | Sí | 7 | BTREE |
| rentas | idx_rentas_fecha | fecha_renta | No | 7 | BTREE |
| rentas | usuario_id | usuario_id | No | 1 | BTREE |
| usuarios | PRIMARY | id | Sí | 3 | BTREE |
| usuarios | nombre_usuario | nombre_usuario | Sí | 3 | BTREE |

## 7. Plan de mantenimiento

| Frecuencia | Tarea | Comando |
|---|---|---|
| Diario | Respaldo completo | py database/respaldar.py |
| Semanal | Revisar integridad y actualizar estadísticas | mysqlcheck -u root -p --check --analyze amistoso |
| Mensual | Desfragmentar tablas con más movimiento | mysqlcheck -u root -p --optimize amistoso |
| Mensual | Revisar logs, consultas lentas e índices sin uso | py database/analizar_logs.py y este script |
| Cuando cambie una consulta | Revisar su plan | EXPLAIN SELECT ... |

Todo el mantenimiento completo se repite con: `py database/mantenimiento_indices.py`
