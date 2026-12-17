# Evidencia: usuarios, roles y privilegios de MySQL

Generado: 28/10/2026 00:49 · Base: `amistoso` · Servidor: `localhost`

**Resultado: 31 de 31 comprobaciones correctas.**

Cada fila es una conexión real a MySQL con el usuario indicado. "Negar" significa que MySQL debe rechazar la operación por falta de privilegios.

| Usuario | Operación | Esperado | Resultado | Detalle | ✓ |
|---|---|---|---|---|---|
| `pr_app` | Conectarse a la base | Permitir | Permitido | conectado a localhost | ✅ |
| `pr_app` | Consultar artículos (SELECT) | Permitir | Permitido | ejecutado | ✅ |
| `pr_app` | Registrar una categoría (INSERT) | Permitir | Permitido | ejecutado | ✅ |
| `pr_app` | Cambiar un artículo (UPDATE) | Permitir | Permitido | ejecutado | ✅ |
| `pr_app` | Ejecutar procedimiento (EXECUTE) | Permitir | Permitido | ejecutado | ✅ |
| `pr_app` | Borrar rentas (DELETE) | Negar | Negado | denegado (1142) | ✅ |
| `pr_app` | Eliminar tablas (DROP) | Negar | Negado | denegado (1142) | ✅ |
| `pr_app` | Modificar estructura (ALTER) | Negar | Negado | denegado (1142) | ✅ |
| `pr_app` | Crear usuarios de MySQL | Negar | Negado | denegado (1227) | ✅ |
| `pr_app` | Leer cuentas del servidor (mysql.user) | Negar | Negado | denegado (1142) | ✅ |
| `pr_app` | Ver otras bases de datos | Negar | Negado | denegado (1044) | ✅ |
| `pr_reportes` | Conectarse a la base | Permitir | Permitido | conectado a localhost | ✅ |
| `pr_reportes` | Consultar rentas (SELECT) | Permitir | Permitido | ejecutado | ✅ |
| `pr_reportes` | Consultar historial de batería | Permitir | Permitido | ejecutado | ✅ |
| `pr_reportes` | Ver nombre y rol de usuarios | Permitir | Permitido | ejecutado | ✅ |
| `pr_reportes` | Ver contraseñas cifradas de usuarios | Negar | Negado | denegado (1143) | ✅ |
| `pr_reportes` | Cambiar un artículo (UPDATE) | Negar | Negado | denegado (1142) | ✅ |
| `pr_reportes` | Registrar una categoría (INSERT) | Negar | Negado | denegado (1142) | ✅ |
| `pr_reportes` | Ejecutar procedimiento (EXECUTE) | Negar | Negado | denegado (1370) | ✅ |
| `pr_respaldo` | Conectarse a la base | Permitir | Permitido | conectado a localhost | ✅ |
| `pr_respaldo` | Leer tablas para respaldar (SELECT) | Permitir | Permitido | ejecutado | ✅ |
| `pr_respaldo` | Bloquear tablas durante el respaldo | Permitir | Permitido | ejecutado | ✅ |
| `pr_respaldo` | Leer código de procedimientos | Permitir | Permitido | ejecutado | ✅ |
| `pr_respaldo` | Registrar una categoría (INSERT) | Negar | Negado | denegado (1142) | ✅ |
| `pr_respaldo` | Borrar rentas (DELETE) | Negar | Negado | denegado (1142) | ✅ |
| `pr_dba` | Conectarse a la base | Permitir | Permitido | conectado a localhost | ✅ |
| `pr_dba` | Crear y eliminar tablas | Permitir | Permitido | ejecutado | ✅ |
| `pr_dba` | Borrar rentas (DELETE) | Permitir | Permitido | ejecutado | ✅ |
| `pr_dba` | Crear usuarios de MySQL | Negar | Negado | denegado (1227) | ✅ |
| `pr_dba` | Leer cuentas del servidor (mysql.user) | Negar | Negado | denegado (1142) | ✅ |
| `pr_dba` | Ver otras bases de datos | Negar | Negado | denegado (1044) | ✅ |

## Privilegios de cada usuario (SHOW GRANTS)

### `pr_app` — rol `rol_aplicacion@%`

```sql
GRANT USAGE ON *.* TO `pr_app`@`%`;
GRANT SELECT, INSERT, UPDATE, EXECUTE ON `amistoso`.* TO `pr_app`@`%`;
GRANT `rol_aplicacion`@`%` TO `pr_app`@`%`;
```

### `pr_reportes` — rol `rol_reportes@%`

```sql
GRANT USAGE ON *.* TO `pr_reportes`@`%`;
GRANT SELECT ON `amistoso`.`articulos` TO `pr_reportes`@`%`;
GRANT SELECT ON `amistoso`.`auditoria_login` TO `pr_reportes`@`%`;
GRANT SELECT ON `amistoso`.`categorias` TO `pr_reportes`@`%`;
GRANT SELECT ON `amistoso`.`historial_bateria` TO `pr_reportes`@`%`;
GRANT SELECT ON `amistoso`.`renta_detalles` TO `pr_reportes`@`%`;
GRANT SELECT ON `amistoso`.`rentas` TO `pr_reportes`@`%`;
GRANT SELECT (`activo`, `creado_en`, `id`, `nombre_usuario`, `rol`) ON `amistoso`.`usuarios` TO `pr_reportes`@`%`;
GRANT `rol_reportes`@`%` TO `pr_reportes`@`%`;
```

### `pr_respaldo` — rol `rol_respaldo@%`

```sql
GRANT USAGE ON *.* TO `pr_respaldo`@`%`;
GRANT SHOW_ROUTINE ON *.* TO `pr_respaldo`@`%`;
GRANT SELECT, LOCK TABLES, SHOW VIEW, EVENT, TRIGGER ON `amistoso`.* TO `pr_respaldo`@`%`;
GRANT `rol_respaldo`@`%` TO `pr_respaldo`@`%`;
```

### `pr_dba` — rol `rol_dba@%`

```sql
GRANT USAGE ON *.* TO `pr_dba`@`%`;
GRANT ALL PRIVILEGES ON `amistoso`.* TO `pr_dba`@`%`;
GRANT `rol_dba`@`%` TO `pr_dba`@`%`;
```
