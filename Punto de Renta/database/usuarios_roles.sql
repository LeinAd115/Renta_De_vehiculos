
-- ── Roles ────────────────────────────────────────────────────────────────────
DROP ROLE IF EXISTS rol_aplicacion, rol_reportes, rol_respaldo, rol_dba;
CREATE ROLE rol_aplicacion, rol_reportes, rol_respaldo, rol_dba;


GRANT SELECT, INSERT, UPDATE ON amistoso.* TO rol_aplicacion;
GRANT EXECUTE ON amistoso.* TO rol_aplicacion;

-- Reportes: solo lectura. En `usuarios` solo ciertas columnas: nunca ve contraseña_hash ni correo.
GRANT SELECT ON amistoso.categorias      TO rol_reportes;
GRANT SELECT ON amistoso.articulos       TO rol_reportes;
GRANT SELECT ON amistoso.rentas          TO rol_reportes;
GRANT SELECT ON amistoso.renta_detalles  TO rol_reportes;
GRANT SELECT ON amistoso.historial_bateria TO rol_reportes;
GRANT SELECT ON amistoso.auditoria_login TO rol_reportes;
GRANT SELECT (id, nombre_usuario, rol, activo, creado_en) ON amistoso.usuarios TO rol_reportes;

-- Respaldo: lo mínimo que necesita mysqldump (tablas, vistas, triggers, eventos y procedimientos)
GRANT SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT ON amistoso.* TO rol_respaldo;
GRANT SHOW_ROUTINE ON *.* TO rol_respaldo;

-- DBA: control total de la base amistoso, pero no del servidor (no crea usuarios ni ve otras bases)
GRANT ALL PRIVILEGES ON amistoso.* TO rol_dba;

-- ── Usuarios ─────────────────────────────────────────────────────────────────
-- '%' permite conectarse desde otra computadora de la red (servidor remoto).
-- Se bloquean 1 día tras 5 contraseñas incorrectas seguidas.
DROP USER IF EXISTS 'pr_app'@'%', 'pr_reportes'@'%', 'pr_respaldo'@'%', 'pr_dba'@'%';

CREATE USER 'pr_app'@'%' IDENTIFIED BY '{PASS_APP}'
    WITH MAX_USER_CONNECTIONS 30
    FAILED_LOGIN_ATTEMPTS 5 PASSWORD_LOCK_TIME 1;
CREATE USER 'pr_reportes'@'%' IDENTIFIED BY '{PASS_REPORTES}'
    WITH MAX_USER_CONNECTIONS 5
    FAILED_LOGIN_ATTEMPTS 5 PASSWORD_LOCK_TIME 1;
CREATE USER 'pr_respaldo'@'%' IDENTIFIED BY '{PASS_RESPALDO}'
    WITH MAX_USER_CONNECTIONS 2
    FAILED_LOGIN_ATTEMPTS 5 PASSWORD_LOCK_TIME 1;
CREATE USER 'pr_dba'@'%' IDENTIFIED BY '{PASS_DBA}'
    WITH MAX_USER_CONNECTIONS 5
    FAILED_LOGIN_ATTEMPTS 5 PASSWORD_LOCK_TIME 1;

GRANT rol_aplicacion TO 'pr_app'@'%';
GRANT rol_reportes   TO 'pr_reportes'@'%';
GRANT rol_respaldo   TO 'pr_respaldo'@'%';
GRANT rol_dba        TO 'pr_dba'@'%';

-- Los roles quedan activos automáticamente al iniciar sesión
SET DEFAULT ROLE ALL TO 'pr_app'@'%', 'pr_reportes'@'%', 'pr_respaldo'@'%', 'pr_dba'@'%';
