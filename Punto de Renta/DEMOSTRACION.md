# Guion de demostración · 2do seguimiento (28 de octubre de 2026)

Proyecto: *Sistema de renta inteligente de vehículos eléctricos para predicción de desgaste de baterías mediante una red neuronal* — Los Amistosos.

Antes de empezar:
1. Doble clic en `iniciar_servidor.bat` (deja la ventana abierta).
2. Ten a mano un celular conectado al mismo Wi-Fi (o la dirección `.ts.net` si ya publicaste con Tailscale).

---

## Programación Web

### 1. Interfaz y navegación integrada
| Mostrar | Dónde |
|---|---|
| Inicio de sesión con identidad de **Los Amistosos** | `http://localhost:8080` |
| Navegación según el rol: el **Administrador** ve 5 módulos; el **Auxiliar** solo *Rentas activas* y *Guardados* | Entra con cada usuario |
| La misma página en el **celular**: barra de navegación inferior, instalable como app | Celular › dirección del servidor › *Instalar app* / *Agregar a inicio* |
| Si un auxiliar escribe `/configuraciones` en la barra, el sistema lo regresa con "Acceso denegado" | Sesión de auxiliar |

### 2. Funcionalidades principales y manejo de datos
Flujo sugerido (5 minutos):
1. **Configuración › Categorías**: muestra las tarifas por minuto.
2. **Nueva renta**: agrega un scooter y una bicicleta, cambia los minutos, paga con $500 → cambio automático → comprobante.
3. **Rentas activas**: cuenta regresiva en vivo; **pausar** y **reanudar** (la hora de entrega se recorre); **+Tiempo** cobra la extensión.
4. **Entregar**: si pasó el tiempo, cobra los minutos excedidos; si la batería quedó baja, el vehículo se va a **Guardados**.
5. **Guardados › Cargado**: vuelve a estar disponible.
6. **Configuración › Historial de batería**: cada uso y carga quedó registrado solo (trigger de MySQL). Son los datos que alimentarán la red neuronal.
7. **Corte de caja**: total del día, ventas por categoría y movimientos.

Validaciones que puedes provocar en vivo: pagar menos del total, rentar un vehículo sin batería suficiente, cambiar un artículo mientras está rentado, 5 contraseñas incorrectas (bloqueo de 15 min).

### 3. Pruebas y demostración de avance
```bash
py -m pytest -v
```
Son 80 pruebas automáticas sobre una base temporal (nunca la real): ventas, retrasos, pausas, extensiones, batería, historial, permisos por rol, CSRF, bloqueo de intentos y permisos de MySQL.

---

## Administración de Base de Datos

### 1. Despliegue de la base de datos en el servidor remoto
- La laptop es el **servidor**: MySQL 8 como servicio de Windows con inicio automático, escuchando en red (`bind_address = *`, puerto 3306).
- Esquema completo y reproducible: `database/schema.sql` (7 tablas, 7 procedimientos almacenados, 2 triggers).
  ```bash
  py database/aplicar_esquema.py
  ```
- Conexión **por red** desde otra computadora del Wi-Fi: ejecuta `scripts\abrir_mysql_red_local.bat` (una vez) y conéctate desde MySQL Workbench a la IP de la laptop con `pr_reportes` o `pr_dba`.
- Respaldo con un usuario dedicado:
  ```bash
  py database/respaldar.py
  ```

### 2. Administración de usuarios, roles y privilegios
Archivo para explicar: **`database/usuarios_roles.sql`** (las contraseñas viven en `.env`, no en el código).

| Rol | Usuario | Puede | No puede |
|---|---|---|---|
| `rol_aplicacion` | `pr_app` | SELECT, INSERT, UPDATE, EXECUTE en `amistoso` | DELETE, DROP, ALTER, crear usuarios, ver otras bases |
| `rol_reportes` | `pr_reportes` | Solo lectura | Ver `contrasena_hash` ni `correo` (privilegio **por columna**), escribir |
| `rol_respaldo` | `pr_respaldo` | Lo necesario para `mysqldump` | Escribir datos |
| `rol_dba` | `pr_dba` | Todo dentro de `amistoso` | Crear usuarios, ver otras bases del servidor |

Además:
- Límite de conexiones por usuario.
- Bloqueo de 1 día tras 5 contraseñas incorrectas (`FAILED_LOGIN_ATTEMPTS`).
- Roles activos por defecto (`SET DEFAULT ROLE`).

Dentro de la app hay un segundo nivel de roles: **Administrador** y **Auxiliar** (tabla `usuarios`, contraseñas con bcrypt).

Para recrearlos:
```bash
py database/crear_usuarios_bd.py
```

### 3. Conectividad de la aplicación y comprobación de permisos
- La aplicación **ya no usa root**: se conecta como `pr_app` (`DB_USER` en `.env`).
- Comprobación en vivo, con conexiones reales como cada usuario:
  ```bash
  py database/comprobar_permisos.py
  ```
  Resultado esperado: **31 de 31 comprobaciones correctas**. También genera `database/evidencia_permisos.md` con la tabla de resultados y el `SHOW GRANTS` de cada usuario (para imprimir o anexar).
- Las pruebas automáticas corren la app completa con un usuario de privilegios mínimos (`tests/test_permisos_bd.py`).

---

# Administración de Base de Datos · 3er seguimiento

Cada punto tiene un script que **demuestra en vivo** y genera su evidencia en `database/` (para imprimir o anexar). Ejecutar desde la carpeta `Punto de Renta`:

| Punto | Comando | Evidencia | Tarda |
|---|---|---|---|
| 1. Archivos LOG | `py database/analizar_logs.py` | `database/evidencia_logs.md` | ~5 s |
| 2. Modos de operación y recuperación | `py database/modos_recuperacion.py` | `database/evidencia_recuperacion.md` | ~5 s |
| 3. Índices y mantenimiento | `py database/mantenimiento_indices.py` | `database/evidencia_indices.md` | ~20 s |

### 1. Identificación y análisis de los archivos LOG del SGBD
Qué mostrar:
- **Identificación**: tabla con los 7 logs de MySQL (errores, general, consultas lentas, binario, redo, undo, doublewrite): para qué sirve, si está activo y en qué archivo está.
- **Análisis del log de errores**: 0 errores; advertencias agrupadas por código con su explicación; arranques contra apagados limpios → detecta las veces que se apagó la PC sin detener MySQL.
- **Análisis del log binario**: cuántos INSERT/UPDATE/DELETE tuvo cada tabla y un cambio real auditado (artículo que pasó de DISPONIBLE a RENTADO y su batería de 40 a 10 min).
- **Análisis de consultas**: consultas lentas y consultas que no usan índice.
- En vivo en **Workbench › Server › Server Logs**.

### 2. Modos de operación y recuperación del SGBD
El script hace, de verdad y en este orden:
1. Muestra el modo actual (`read_only`, `offline_mode`, `innodb_force_recovery`…).
2. **Modo solo lectura** unos segundos: `pr_app` puede consultar pero al modificar recibe *error 1290*. Luego regresa a normal.
3. **Modo fuera de línea**: `pr_app` no puede conectarse (*error 3032*), el administrador sí. Luego regresa a normal.
4. **Transacción con ROLLBACK**: una venta cancelada no deja rastro.
5. **Recuperación automática**: lista los arranques tras apagados no limpios en los que InnoDB se recuperó solo.
6. **Recuperación a un punto en el tiempo** en la base de prueba `pr_demo_recuperacion` (no toca `amistoso`):
   3 ventas → respaldo → 2 ventas más → **DROP TABLE accidental** → restaurar respaldo (3) → reaplicar log binario → **5 ventas recuperadas**.
7. Tabla con el plan de recuperación para cada tipo de falla.

### 3. Administración de índices y mantenimiento de la base de datos
1. Respaldo automático antes de tocar nada.
2. **Prueba de rendimiento con 200 000 rentas simuladas** (base `pr_demo_indices`): `EXPLAIN` y tiempo sin índice contra con índice. Resultado: de ~53 ms a menos de 1 ms (64 a 150 veces más rápido).
3. Hallazgo: `DATE(fecha_renta) = día` **no usa índice**; por eso el corte de caja (`corte_service.py`) se cambió a rango de fechas.
4. Crea 5 índices en `amistoso` en línea (`ALGORITHM=INPLACE, LOCK=NONE`) y elimina el índice redundante que detecta `sys.schema_redundant_indexes`.
5. `CHECK TABLE`, `ANALYZE TABLE` y `OPTIMIZE TABLE` en todas las tablas, con tamaños antes y después.
6. Plan de mantenimiento (diario, semanal, mensual).

Para mostrar un `EXPLAIN` en vivo en Workbench:
```sql
USE pr_demo_indices;
EXPLAIN SELECT COUNT(*) FROM rentas WHERE DATE(fecha_renta) = '2026-06-15';                                   -- ALL: 200 000 filas
EXPLAIN SELECT COUNT(*) FROM rentas WHERE fecha_renta >= '2026-06-15' AND fecha_renta < '2026-06-16';          -- range: ~274 filas
```

Al terminar la presentación se pueden borrar las bases de prueba: `DROP DATABASE pr_demo_indices; DROP DATABASE pr_demo_recuperacion;`
