import mysql.connector
from database import DatabaseConnection
from auth_guard import AuthGuard
from auth_service import validar_complejidad, hashear

ESTADOS_EDITABLES = ('DISPONIBLE', 'GUARDADO', 'FUERA_DE_SERVICIO', 'DADO_DE_BAJA')
ROLES = ('ADMINISTRADOR', 'AUXILIAR')


def _validar_bateria(aplica_bateria: bool, bateria_minutos):
    if aplica_bateria and (bateria_minutos is None or bateria_minutos < 0):
        raise ValueError("Indica los minutos de batería (0 o más).")


class ConfiguracionService:
    def __init__(self, db: DatabaseConnection):
        self.db = db

    # ── Categorías ────────────────────────────────────────────────────────────

    def listar_categorias(self, usuario_sesion: dict) -> list:
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT c.id, c.nombre, c.costo_por_minuto, COUNT(a.id) AS total_articulos
                    FROM categorias c
                    LEFT JOIN articulos a ON a.categoria_id = c.id AND a.estado <> 'DADO_DE_BAJA'
                    GROUP BY c.id, c.nombre, c.costo_por_minuto
                    ORDER BY c.nombre ASC
                """)
                return cursor.fetchall()
            finally:
                cursor.close()

    def crear_categoria(self, usuario_sesion: dict, nombre: str, costo_por_minuto: float):
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        nombre = (nombre or '').strip()
        if not nombre:
            raise ValueError("El nombre de la categoría es obligatorio.")
        if costo_por_minuto <= 0:
            raise ValueError("El costo por minuto debe ser mayor a cero.")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("INSERT INTO categorias (nombre, costo_por_minuto) VALUES (%s, %s)", (nombre, costo_por_minuto))
                conn.commit()
            except mysql.connector.IntegrityError:
                raise ValueError(f"Ya existe una categoría llamada '{nombre}'.")
            finally:
                cursor.close()

    def editar_categoria(self, usuario_sesion: dict, categoria_id: int, nombre: str, costo_por_minuto: float):
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        nombre = (nombre or '').strip()
        if not nombre:
            raise ValueError("El nombre de la categoría es obligatorio.")
        if costo_por_minuto <= 0:
            raise ValueError("El costo por minuto debe ser mayor a cero.")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("UPDATE categorias SET nombre = %s, costo_por_minuto = %s WHERE id = %s",
                               (nombre, costo_por_minuto, categoria_id))
                conn.commit()
            except mysql.connector.IntegrityError:
                raise ValueError(f"Ya existe una categoría llamada '{nombre}'.")
            finally:
                cursor.close()

    # ── Artículos ─────────────────────────────────────────────────────────────

    def listar_articulos_completos(self, usuario_sesion: dict) -> list:
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT
                        a.id,
                        a.numero_articulo,
                        a.categoria_id,
                        c.nombre AS categoria_nombre,
                        c.costo_por_minuto,
                        a.aplica_bateria,
                        a.minutos_bateria_restante,
                        a.minutos_bateria_minima,
                        a.estado
                    FROM articulos a
                    JOIN categorias c ON a.categoria_id = c.id
                    ORDER BY a.numero_articulo ASC
                """)
                return cursor.fetchall()
            finally:
                cursor.close()

    def registrar_articulo(self, usuario_sesion: dict, numero_articulo: str, categoria_id: int, aplica_bateria: bool, bateria_minutos: int = None):
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        numero_articulo = (numero_articulo or '').strip()
        if not numero_articulo:
            raise ValueError("El número de artículo es obligatorio.")
        _validar_bateria(aplica_bateria, bateria_minutos)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                # Si nace con poca batería queda GUARDADO hasta que se cargue
                cursor.execute("""
                    INSERT INTO articulos (numero_articulo, categoria_id, aplica_bateria, minutos_bateria_restante, estado)
                    VALUES (%s, %s, %s, %s,
                            IF(%s AND %s < minutos_bateria_minima, 'GUARDADO', 'DISPONIBLE'))
                """, (numero_articulo, categoria_id, aplica_bateria, bateria_minutos,
                      aplica_bateria, bateria_minutos or 0))
                conn.commit()
            except mysql.connector.IntegrityError:
                raise ValueError(f"Ya existe un artículo con el número '{numero_articulo}'.")
            finally:
                cursor.close()

    def _verificar_no_rentado(self, cursor, articulo_id: int):
        cursor.execute("SELECT estado FROM articulos WHERE id = %s FOR UPDATE", (articulo_id,))
        row = cursor.fetchone()
        if not row:
            raise ValueError("El artículo no existe.")
        if row[0] == 'RENTADO':
            raise ValueError("No se puede modificar un artículo mientras está rentado. Entrégalo primero.")

    def editar_articulo(self, usuario_sesion: dict, articulo_id: int, categoria_id: int, aplica_bateria: bool, bateria_minutos: int, estado: str):
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        if estado not in ESTADOS_EDITABLES:
            raise ValueError("Estado no válido.")
        _validar_bateria(aplica_bateria, bateria_minutos)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                self._verificar_no_rentado(cursor, articulo_id)
                cursor.execute("""
                    UPDATE articulos
                    SET categoria_id = %s,
                        aplica_bateria = %s,
                        minutos_bateria_restante = %s,
                        estado = %s
                    WHERE id = %s
                """, (categoria_id, aplica_bateria, bateria_minutos if aplica_bateria else None, estado, articulo_id))
                conn.commit()
            finally:
                cursor.close()

    def cambiar_estado_articulo(self, usuario_sesion: dict, articulo_id: int, nuevo_estado: str):
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        if nuevo_estado not in ESTADOS_EDITABLES:
            raise ValueError("Estado no válido.")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                self._verificar_no_rentado(cursor, articulo_id)
                cursor.execute("UPDATE articulos SET estado = %s WHERE id = %s", (nuevo_estado, articulo_id))
                conn.commit()
            finally:
                cursor.close()

    # ── Usuarios ──────────────────────────────────────────────────────────────

    def listar_usuarios(self, usuario_sesion: dict) -> list:
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT u.id, u.nombre_usuario, u.correo, u.rol, u.activo,
                           (SELECT MAX(fecha_hora) FROM auditoria_login l
                             WHERE l.usuario_id = u.id AND l.exitoso = TRUE) AS ultimo_acceso
                    FROM usuarios u
                    ORDER BY u.rol, u.nombre_usuario
                """)
                return cursor.fetchall()
            finally:
                cursor.close()

    def crear_usuario(self, usuario_sesion: dict, nombre_usuario: str, correo: str, rol: str, contrasena: str):
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        nombre_usuario = (nombre_usuario or '').strip()
        correo = (correo or '').strip()
        if not nombre_usuario or '@' not in correo:
            raise ValueError("Indica un nombre de usuario y un correo válido.")
        if rol not in ROLES:
            raise ValueError("Rol no válido.")
        validar_complejidad(contrasena)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    INSERT INTO usuarios (nombre_usuario, correo, contrasena_hash, rol)
                    VALUES (%s, %s, %s, %s)
                """, (nombre_usuario, correo, hashear(contrasena), rol))
                conn.commit()
            except mysql.connector.IntegrityError:
                raise ValueError(f"El usuario '{nombre_usuario}' ya existe.")
            finally:
                cursor.close()

    def cambiar_activo_usuario(self, usuario_sesion: dict, usuario_id: int, activo: bool):
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        if usuario_id == usuario_sesion.get('id') and not activo:
            raise ValueError("No puedes desactivar tu propio usuario.")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("UPDATE usuarios SET activo = %s WHERE id = %s", (activo, usuario_id))
                conn.commit()
            finally:
                cursor.close()

    # ── Historial de batería (datos para la red neuronal) ─────────────────────

    def historial_bateria(self, usuario_sesion: dict, limite: int = 200) -> dict:
        AuthGuard.verificar_acceso(usuario_sesion, 'CONFIGURACION')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT a.id, a.numero_articulo, c.nombre AS categoria, a.minutos_bateria_restante, a.estado,
                           SUM(h.tipo = 'CARGA') AS cargas,
                           COALESCE(-SUM(CASE WHEN h.tipo = 'USO' THEN h.diferencia END), 0) AS minutos_uso,
                           COUNT(DISTINCT h.renta_detalle_id) AS rentas
                    FROM articulos a
                    JOIN categorias c ON c.id = a.categoria_id
                    LEFT JOIN historial_bateria h ON h.articulo_id = a.id
                    WHERE a.aplica_bateria = TRUE
                    GROUP BY a.id, a.numero_articulo, c.nombre, a.minutos_bateria_restante, a.estado
                    ORDER BY a.numero_articulo
                """)
                resumen = cursor.fetchall()
                cursor.execute("""
                    SELECT h.fecha_hora, a.numero_articulo, h.tipo, h.minutos_antes, h.minutos_despues,
                           h.diferencia, h.renta_detalle_id, h.estado_articulo
                    FROM historial_bateria h
                    JOIN articulos a ON a.id = h.articulo_id
                    ORDER BY h.id DESC
                    LIMIT %s
                """, (limite,))
                return {'resumen': resumen, 'eventos': cursor.fetchall()}
            finally:
                cursor.close()
