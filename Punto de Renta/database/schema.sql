

CREATE DATABASE IF NOT EXISTS amistoso
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE amistoso;

-- -----------------------------------------------------------------------------
-- Tablas
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS usuarios (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    nombre_usuario  VARCHAR(50)  NOT NULL UNIQUE,
    correo          VARCHAR(150) NOT NULL,
    contrasena_hash VARCHAR(255) NOT NULL,
    rol             ENUM('ADMINISTRADOR','AUXILIAR') NOT NULL DEFAULT 'AUXILIAR',
    activo          TINYINT(1)   NOT NULL DEFAULT 1,
    creado_en       TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS auditoria_login (
    id             INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id     INT NULL,
    nombre_usuario VARCHAR(50) NOT NULL,
    exitoso        TINYINT(1)  NOT NULL,
    fecha_hora     TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_auditoria_usuario_exito (usuario_id, exitoso, fecha_hora),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS categorias (
    id               INT AUTO_INCREMENT PRIMARY KEY,
    nombre           VARCHAR(100)  NOT NULL UNIQUE,
    costo_por_minuto DECIMAL(10,2) NOT NULL DEFAULT 0.00,
    creado_en        TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS articulos (
    id                       INT AUTO_INCREMENT PRIMARY KEY,
    numero_articulo          VARCHAR(50) NOT NULL UNIQUE,
    categoria_id             INT NOT NULL,
    aplica_bateria           TINYINT(1) NOT NULL DEFAULT 0,
    minutos_bateria_restante INT NULL,
    minutos_bateria_minima   INT NOT NULL DEFAULT 20,
    estado ENUM('DISPONIBLE','RENTADO','GUARDADO','FUERA_DE_SERVICIO','DADO_DE_BAJA')
           NOT NULL DEFAULT 'DISPONIBLE',
    creado_en TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_articulos_estado (estado),
    FOREIGN KEY (categoria_id) REFERENCES categorias(id) ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Una fila por cobro: una renta nueva (con sus renta_detalles) o una extensión de tiempo (sin detalles)
CREATE TABLE IF NOT EXISTS rentas (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    usuario_id      INT NOT NULL,
    monto_total     DECIMAL(10,2) DEFAULT 0.00,
    monto_pagado    DECIMAL(10,2) DEFAULT 0.00,
    cambio_devuelto DECIMAL(10,2) DEFAULT 0.00,
    fecha_renta     TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_rentas_fecha (fecha_renta),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS renta_detalles (
    id                      INT AUTO_INCREMENT PRIMARY KEY,
    renta_id                INT NOT NULL,
    articulo_id             INT NOT NULL,
    tiempo_rentado_minutos  INT NOT NULL,
    hora_inicio             TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    hora_entrega_programada TIMESTAMP NOT NULL,
    hora_pausa_actual       TIMESTAMP NULL DEFAULT NULL,
    segundos_pausados       INT NOT NULL DEFAULT 0,
    hora_entrega_real       TIMESTAMP NULL DEFAULT NULL,
    minutos_excedidos       INT NOT NULL DEFAULT 0,
    cargo_extra             DECIMAL(10,2) DEFAULT 0.00,
    estado ENUM('ACTIVA','PAUSADA','FINALIZADA') DEFAULT 'ACTIVA',
    KEY idx_detalles_estado_entrega (estado, hora_entrega_programada),
    KEY idx_detalles_entrega_real (hora_entrega_real),
    FOREIGN KEY (renta_id)    REFERENCES rentas(id)    ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (articulo_id) REFERENCES articulos(id) ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


CREATE TABLE IF NOT EXISTS historial_bateria (
    id               INT AUTO_INCREMENT PRIMARY KEY,
    articulo_id      INT NOT NULL,
    tipo             ENUM('ALTA','USO','CARGA','AJUSTE') NOT NULL,
    minutos_antes    INT NULL,
    minutos_despues  INT NULL,
    diferencia       INT NOT NULL DEFAULT 0,
    renta_detalle_id INT NULL,
    estado_articulo  VARCHAR(20) NOT NULL,
    fecha_hora       TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_historial_articulo_fecha (articulo_id, fecha_hora),
    FOREIGN KEY (articulo_id)      REFERENCES articulos(id)      ON UPDATE CASCADE,
    FOREIGN KEY (renta_detalle_id) REFERENCES renta_detalles(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Lectura inicial para los artículos eléctricos que existían antes del historial
INSERT INTO historial_bateria (articulo_id, tipo, minutos_antes, minutos_despues, diferencia, estado_articulo)
SELECT a.id, 'ALTA', NULL, a.minutos_bateria_restante, 0, a.estado
FROM articulos a
WHERE a.aplica_bateria = TRUE
  AND NOT EXISTS (SELECT 1 FROM historial_bateria h WHERE h.articulo_id = a.id);



DROP PROCEDURE IF EXISTS sp_autenticar_usuario;
DROP PROCEDURE IF EXISTS sp_registrar_auditoria_login;
DROP PROCEDURE IF EXISTS sp_restablecer_contrasena;
DROP PROCEDURE IF EXISTS sp_pausar_renta_articulo;
DROP PROCEDURE IF EXISTS sp_reanudar_renta_articulo;
DROP PROCEDURE IF EXISTS sp_entregar_articulo;
DROP PROCEDURE IF EXISTS sp_extender_tiempo_articulo;
DROP TRIGGER IF EXISTS trg_articulos_alta_bateria;
DROP TRIGGER IF EXISTS trg_articulos_cambio_bateria;

DELIMITER ;;

CREATE PROCEDURE sp_autenticar_usuario(
    IN p_nombre_usuario VARCHAR(50),
    IN p_ip VARCHAR(45)
)
BEGIN
    SELECT id, nombre_usuario, correo, contrasena_hash, rol, activo
    FROM usuarios
    WHERE nombre_usuario = p_nombre_usuario AND activo = TRUE;
END ;;

CREATE PROCEDURE sp_registrar_auditoria_login(
    IN p_nombre_usuario VARCHAR(50),
    IN p_exitoso BOOLEAN,
    IN p_ip VARCHAR(45)
)
BEGIN
    DECLARE v_usuario_id INT DEFAULT NULL;

    SELECT id INTO v_usuario_id
    FROM usuarios WHERE nombre_usuario = p_nombre_usuario LIMIT 1;

    INSERT INTO auditoria_login (usuario_id, nombre_usuario, exitoso, fecha_hora)
    VALUES (v_usuario_id, p_nombre_usuario, p_exitoso, NOW());
END ;;

-- Solo cambia la contraseña si el usuario existe, está activo y el correo coincide.
-- Devuelve el correo (o NULL si no se cambió nada).
CREATE PROCEDURE sp_restablecer_contrasena(
    IN p_nombre_usuario VARCHAR(50),
    IN p_correo VARCHAR(150),
    IN p_contrasena_hash VARCHAR(255)
)
BEGIN
    UPDATE usuarios
    SET contrasena_hash = p_contrasena_hash
    WHERE nombre_usuario = p_nombre_usuario
      AND correo = p_correo
      AND activo = TRUE;

    IF ROW_COUNT() > 0 THEN
        SELECT correo FROM usuarios WHERE nombre_usuario = p_nombre_usuario;
    ELSE
        SELECT NULL AS correo;
    END IF;
END ;;

CREATE PROCEDURE sp_pausar_renta_articulo(IN p_detalle_id INT)
BEGIN
    UPDATE renta_detalles
    SET estado = 'PAUSADA', hora_pausa_actual = NOW()
    WHERE id = p_detalle_id AND estado = 'ACTIVA';
END ;;

-- Al reanudar, la hora de entrega se recorre lo mismo que duró la pausa
CREATE PROCEDURE sp_reanudar_renta_articulo(IN p_detalle_id INT)
BEGIN
    DECLARE v_hora_pausa DATETIME;
    DECLARE v_segundos_pausa INT DEFAULT 0;

    SELECT hora_pausa_actual INTO v_hora_pausa
    FROM renta_detalles
    WHERE id = p_detalle_id AND estado = 'PAUSADA'
    LIMIT 1;

    IF v_hora_pausa IS NOT NULL THEN
        SET v_segundos_pausa = TIMESTAMPDIFF(SECOND, v_hora_pausa, NOW());

        UPDATE renta_detalles
        SET hora_entrega_programada = DATE_ADD(hora_entrega_programada, INTERVAL v_segundos_pausa SECOND),
            segundos_pausados = segundos_pausados + v_segundos_pausa,
            hora_pausa_actual = NULL,
            estado = 'ACTIVA'
        WHERE id = p_detalle_id AND estado = 'PAUSADA';
    END IF;
END ;;

-- Finaliza la renta, calcula el retraso y el cobro extra (minutos excedidos x costo
-- por minuto) y deja el artículo DISPONIBLE o GUARDADO según su batería.
CREATE PROCEDURE sp_entregar_articulo(IN p_detalle_id INT)
BEGIN
    DECLARE v_articulo_id INT;
    DECLARE v_entrega DATETIME;
    DECLARE v_minutos_retraso INT DEFAULT 0;
    DECLARE v_costo_minuto DECIMAL(10,2) DEFAULT 0.00;
    DECLARE v_cargo DECIMAL(10,2) DEFAULT 0.00;
    DECLARE v_estado_articulo VARCHAR(20);

    -- Si está pausada, el tiempo de la pausa en curso no cuenta como retraso
    SELECT rd.articulo_id,
           CASE WHEN rd.estado = 'PAUSADA' AND rd.hora_pausa_actual IS NOT NULL
                THEN DATE_ADD(rd.hora_entrega_programada,
                              INTERVAL TIMESTAMPDIFF(SECOND, rd.hora_pausa_actual, NOW()) SECOND)
                ELSE rd.hora_entrega_programada END,
           c.costo_por_minuto
      INTO v_articulo_id, v_entrega, v_costo_minuto
    FROM renta_detalles rd
    JOIN articulos a  ON a.id = rd.articulo_id
    JOIN categorias c ON c.id = a.categoria_id
    WHERE rd.id = p_detalle_id AND rd.estado IN ('ACTIVA','PAUSADA')
    LIMIT 1
    FOR UPDATE;

    IF v_articulo_id IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'La renta no existe o ya fue finalizada.';
    END IF;

    SET v_minutos_retraso = GREATEST(0, TIMESTAMPDIFF(MINUTE, v_entrega, NOW()));
    SET v_cargo = v_minutos_retraso * v_costo_minuto;

    UPDATE renta_detalles
    SET estado = 'FINALIZADA',
        hora_entrega_real = NOW(),
        hora_pausa_actual = NULL,
        minutos_excedidos = v_minutos_retraso,
        cargo_extra = v_cargo
    WHERE id = p_detalle_id;

    UPDATE articulos
    SET estado = CASE
        WHEN aplica_bateria = TRUE
             AND COALESCE(minutos_bateria_restante, 0) < minutos_bateria_minima
        THEN 'GUARDADO'
        ELSE 'DISPONIBLE'
    END
    WHERE id = v_articulo_id;

    SELECT estado INTO v_estado_articulo FROM articulos WHERE id = v_articulo_id;

    SELECT 'Artículo entregado correctamente.' AS mensaje,
           v_articulo_id    AS articulo_id,
           v_minutos_retraso AS minutos_retraso,
           v_cargo          AS cobro_extra,
           v_estado_articulo AS estado_articulo;
END ;;

-- Cobra y agrega minutos a una renta en curso. El cobro queda como una fila en
-- `rentas` (sin detalles) para que aparezca en el corte de caja.
CREATE PROCEDURE sp_extender_tiempo_articulo(
    IN p_detalle_id INT,
    IN p_minutos_extra INT,
    IN p_monto_pagado DECIMAL(10,2),
    IN p_usuario_id INT
)
BEGIN
    DECLARE v_articulo_id INT;
    DECLARE v_costo_minuto DECIMAL(10,2) DEFAULT 0.00;
    DECLARE v_aplica_bateria TINYINT(1) DEFAULT 0;
    DECLARE v_bateria INT DEFAULT 0;
    DECLARE v_cargo DECIMAL(10,2) DEFAULT 0.00;

    IF p_minutos_extra IS NULL OR p_minutos_extra <= 0 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Los minutos extra deben ser mayores a cero.';
    END IF;

    SELECT a.id, c.costo_por_minuto, a.aplica_bateria, COALESCE(a.minutos_bateria_restante, 0)
      INTO v_articulo_id, v_costo_minuto, v_aplica_bateria, v_bateria
    FROM renta_detalles rd
    JOIN articulos a  ON a.id = rd.articulo_id
    JOIN categorias c ON c.id = a.categoria_id
    WHERE rd.id = p_detalle_id AND rd.estado IN ('ACTIVA','PAUSADA')
    LIMIT 1
    FOR UPDATE;

    IF v_articulo_id IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'La renta no existe o ya fue finalizada.';
    END IF;

    IF v_aplica_bateria AND v_bateria < p_minutos_extra THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'El artículo no tiene batería suficiente para ese tiempo extra.';
    END IF;

    SET v_cargo = v_costo_minuto * p_minutos_extra;

    IF p_monto_pagado < v_cargo THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'El monto pagado no cubre el costo de la extensión.';
    END IF;

    UPDATE renta_detalles
    SET hora_entrega_programada = DATE_ADD(hora_entrega_programada, INTERVAL p_minutos_extra MINUTE),
        tiempo_rentado_minutos = tiempo_rentado_minutos + p_minutos_extra
    WHERE id = p_detalle_id;

    IF v_aplica_bateria THEN
        UPDATE articulos
        SET minutos_bateria_restante = minutos_bateria_restante - p_minutos_extra
        WHERE id = v_articulo_id;
    END IF;

    INSERT INTO rentas (usuario_id, monto_total, monto_pagado, cambio_devuelto)
    VALUES (p_usuario_id, v_cargo, p_monto_pagado, p_monto_pagado - v_cargo);

    SELECT 'Tiempo extendido correctamente.' AS mensaje,
           p_minutos_extra AS minutos_extra,
           v_cargo AS cargo,
           p_monto_pagado AS monto_pagado,
           p_monto_pagado - v_cargo AS cambio;
END ;;

-- ── Triggers del historial de batería ────────────────────────────────────────

CREATE TRIGGER trg_articulos_alta_bateria
AFTER INSERT ON articulos FOR EACH ROW
BEGIN
    IF NEW.aplica_bateria THEN
        INSERT INTO historial_bateria (articulo_id, tipo, minutos_antes, minutos_despues, diferencia, estado_articulo)
        VALUES (NEW.id, 'ALTA', NULL, NEW.minutos_bateria_restante, 0, NEW.estado);
    END IF;
END ;;

-- Baja la batería = USO (se liga a la renta en curso), sube con el artículo guardado = CARGA,
-- cualquier otro cambio (edición en Configuración) = AJUSTE.
CREATE TRIGGER trg_articulos_cambio_bateria
AFTER UPDATE ON articulos FOR EACH ROW
BEGIN
    DECLARE v_tipo VARCHAR(10);
    DECLARE v_detalle INT DEFAULT NULL;

    IF NEW.aplica_bateria AND NOT (OLD.minutos_bateria_restante <=> NEW.minutos_bateria_restante) THEN
        IF OLD.minutos_bateria_restante IS NOT NULL AND NEW.minutos_bateria_restante < OLD.minutos_bateria_restante
           AND NEW.estado = 'RENTADO' THEN
            SET v_tipo = 'USO';
            SELECT id INTO v_detalle FROM renta_detalles
            WHERE articulo_id = NEW.id AND estado IN ('ACTIVA','PAUSADA')
            ORDER BY id DESC LIMIT 1;
        ELSEIF OLD.estado = 'GUARDADO' AND NEW.minutos_bateria_restante > COALESCE(OLD.minutos_bateria_restante, 0) THEN
            SET v_tipo = 'CARGA';
        ELSE
            SET v_tipo = 'AJUSTE';
        END IF;

        INSERT INTO historial_bateria (articulo_id, tipo, minutos_antes, minutos_despues, diferencia, renta_detalle_id, estado_articulo)
        VALUES (NEW.id, v_tipo, OLD.minutos_bateria_restante, NEW.minutos_bateria_restante,
                COALESCE(NEW.minutos_bateria_restante, 0) - COALESCE(OLD.minutos_bateria_restante, 0),
                v_detalle, NEW.estado);
    END IF;
END ;;

DELIMITER ;
