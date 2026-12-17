# Evidencia · Modos de operación y recuperación del SGBD
MySQL 26.7.0 · generado el 02/12/2026 15:44 con `py database/modos_recuperacion.py`

## 1. Modos de operación de MySQL

| Modo | Cómo se activa | Cuándo se usa | Efecto |
|---|---|---|---|
| Normal (lectura y escritura) | read_only=OFF, offline_mode=OFF, innodb_force_recovery=0 | Operación diaria del punto de renta. | Es el modo por defecto. |
| Solo lectura | SET GLOBAL read_only = ON; (super_read_only bloquea también a root) | Mantenimiento, auditorías, sacar reportes mientras se migra o respalda, réplica de lectura. | Las cuentas sin privilegio de administrador pueden consultar pero no modificar. |
| Fuera de línea (mantenimiento) | SET GLOBAL offline_mode = ON; | Trabajos de mantenimiento: índices, cambios de estructura, restauraciones. | Desconecta y rechaza a los usuarios normales; solo entra el administrador. |
| Recuperación forzada de InnoDB | innodb_force_recovery = 1…6 en my.ini y reiniciar | Cuando una tabla está dañada y el servidor no arranca. | Arranca en modo de rescate para sacar un respaldo con mysqldump; del 4 en adelante solo lectura. |
| Sin tablas de permisos | mysqld --skip-grant-tables --skip-networking | Se perdió la contraseña de root. | Cualquiera entra sin contraseña; solo para emergencias y sin red. |
| Recuperación automática (crash recovery) | Automático al arrancar | Después de un apagón o de apagar la PC sin detener MySQL. | InnoDB reaplica el redo log (cambios confirmados) y deshace con el undo log lo no confirmado. |

### Modo actual del servidor

| Variable | Valor | Significado |
|---|---|---|
| read_only | OFF | OFF = se puede escribir |
| super_read_only | OFF | OFF = root también puede escribir |
| offline_mode | OFF | OFF = acepta conexiones de todos |
| innodb_force_recovery | 0 | 0 = arranque normal, sin modo de rescate |
| autocommit (global) | ON | La aplicación confirma cada venta con COMMIT explícito |
| transaction_isolation | REPEATABLE-READ | Lecturas consistentes dentro de una transacción |
| innodb_flush_log_at_trx_commit | 1 | 1 = cada COMMIT se escribe en disco (durabilidad) |
| sync_binlog | 1 | 1 = el log binario se sincroniza en cada COMMIT |
| log_bin | ON | Permite recuperación a un punto en el tiempo |
| gtid_mode | ON | Cada transacción tiene un identificador global único |

## 2. Demostración: modo solo lectura

Se activó `SET GLOBAL read_only = ON` unos segundos y se probó con el usuario de la aplicación:

| Modo | Operación | Resultado |
|---|---|---|
| Normal | pr_app consulta artículos | permitido (4 artículos) |
| Normal | pr_app modifica un artículo | permitido |
| Solo lectura | pr_app consulta artículos | permitido (4 artículos) |
| Solo lectura | pr_app modifica un artículo | rechazado · error 1290: The MySQL server is running with the --read-only option so it cannot execute this statement |
| Normal otra vez | pr_app modifica un artículo | permitido |

## 3. Demostración: modo fuera de línea (mantenimiento)

Se activó `SET GLOBAL offline_mode = ON` unos segundos:

| Modo | Operación | Resultado |
|---|---|---|
| Fuera de línea | pr_app intenta conectarse | rechazado · error 3032: The server is currently in offline mode |
| Fuera de línea | administrador se conecta | permitido |
| Normal otra vez | pr_app intenta conectarse | permitido |

Si alguna vez quedara activo por error: `SET GLOBAL read_only = OFF; SET GLOBAL offline_mode = OFF;`

## 4. Demostración: transacción atómica (ROLLBACK)

Una venta que falla a la mitad no deja datos a medias: todo se confirma o todo se deshace (undo log).

| Momento | Filas en movimientos |
|---|---|
| Antes | 5 |
| Dentro de la transacción, después del INSERT | 6 |
| Después de ROLLBACK | 5 |

## 5. Recuperación automática tras caídas (crash recovery)

Arranques del servidor que no tuvieron un apagado limpio antes (tomado del log de errores):

| Fecha | Situación | Tiempo hasta estar listo | Resultado |
|---|---|---|---|
| 28/09/2026 02:11:19 | Arranque sin apagado limpio previo | 2.0 s | Listo para conexiones, sin pérdida |
| 28/09/2026 03:18:21 | Arranque sin apagado limpio previo | 8.2 s | Listo para conexiones, sin pérdida |
| 12/10/2026 02:28:24 | Arranque sin apagado limpio previo | 2.2 s | Listo para conexiones, sin pérdida |

InnoDB reaplicó el redo log y deshizo lo no confirmado con el undo log; no fue necesaria intervención.

## 6. Demostración: recuperación a un punto en el tiempo (PITR)

Se usó la base de prueba `pr_demo_recuperacion` para no tocar los datos reales.

| Paso | Acción | Filas en movimientos |
|---|---|---|
| 1 | Operación normal: se registran 3 ventas | 3 |
| 2 | Respaldo completo con mysqldump (2.5 KB). Posición del binlog: EDUARDO87F-bin.000014:1585 | 3 |
| 3 | Después del respaldo se registran 2 ventas más (solo están en el log binario) | 5 |
| 4 | ACCIDENTE: alguien ejecuta DROP TABLE movimientos (binlog en EDUARDO87F-bin.000014:1977) | error 1146: la tabla no existe |
| 5 | Se restaura el respaldo completo: vuelven las 3 ventas, faltan 2 | 3 |
| 6 | Se reaplica el log binario de 1585 a 1977 (justo antes del DROP) | 5 |

Datos finales recuperados:

| id | Descripción | Monto |
|---|---|---|
| 1 | Renta scooter 001 · 30 min | 90.00 |
| 2 | Renta bicicleta 004 · 20 min | 40.00 |
| 3 | Extensión scooter 001 · 10 min | 30.00 |
| 4 | Renta scooter 002 · 40 min | 120.00 |
| 5 | Cargo por retraso bicicleta 004 | 15.00 |

**Resultado:** se recuperaron las 5 ventas, incluso las 2 que no estaban en el respaldo.

Archivos generados:
- Respaldo completo: `database/respaldos/pr_demo_recuperacion_completo.sql`
- Cambios reaplicados desde el log binario: `database/respaldos/pr_demo_recuperacion_binlog.sql`

Comandos equivalentes para hacerlo a mano (`admin.cnf` contiene usuario y contraseña de root):
```bash
mysqldump --defaults-extra-file=admin.cnf --single-transaction --set-gtid-purged=OFF --databases pr_demo_recuperacion > completo.sql
# ... ocurre el error ...
mysql --defaults-extra-file=admin.cnf < completo.sql
mysqlbinlog --defaults-extra-file=admin.cnf --read-from-remote-server --skip-gtids --database=pr_demo_recuperacion --start-position=1585 --stop-position=1977 EDUARDO87F-bin.000014 | mysql --defaults-extra-file=admin.cnf
```

## 7. Plan de recuperación del punto de renta

| Situación | Qué se hace | Herramienta |
|---|---|---|
| Apagón o PC apagada sin detener MySQL | Nada: InnoDB se recupera solo al arrancar | redo log + undo log |
| Borrado o cambio por error | Restaurar el último respaldo y reaplicar el log binario hasta antes del error | mysqldump + mysqlbinlog |
| Tabla dañada, el servidor no arranca | innodb_force_recovery=1 (subir hasta que arranque), respaldar, reinstalar y restaurar | my.ini + mysqldump |
| Se perdió la contraseña de root | Arrancar con --skip-grant-tables sin red y cambiarla | mysqld |
| Se pierde o daña la computadora | Instalar MySQL en otro equipo o en la nube y restaurar | Respaldo fuera del equipo |
| Mantenimiento planeado | offline_mode=ON, trabajar, offline_mode=OFF | SET GLOBAL |

Respaldos diarios: `py database/respaldar.py` (usuario `pr_respaldo`, solo lectura). El log binario se conserva 30 días, por lo que cualquier momento de ese periodo es recuperable.
