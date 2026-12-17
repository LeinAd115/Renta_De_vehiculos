from decimal import Decimal
from database import DatabaseConnection
from auth_guard import AuthGuard


class RentaActivaService:
    def __init__(self, db: DatabaseConnection):
        self.db = db

    def listar_rentas_activas(self, usuario_sesion: dict) -> list:
        AuthGuard.verificar_acceso(usuario_sesion, 'RENTA_ACTIVA')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT
                        rd.id AS detalle_id,
                        a.numero_articulo,
                        c.nombre AS categoria,
                        c.costo_por_minuto,
                        rd.estado AS estado_renta,
                        rd.tiempo_rentado_minutos,
                        rd.hora_inicio,
                        rd.hora_entrega_programada,
                        rd.hora_pausa_actual,
                        TIMESTAMPDIFF(SECOND, COALESCE(rd.hora_pausa_actual, NOW()), rd.hora_entrega_programada) AS segundos_restantes,
                        a.aplica_bateria,
                        a.minutos_bateria_restante,
                        CASE
                            WHEN a.aplica_bateria = FALSE THEN 'No aplica'
                            WHEN a.minutos_bateria_restante >= 40 THEN 'Disponible 40+ min'
                            WHEN a.minutos_bateria_restante >= 30 THEN 'Disponible 30 min'
                            WHEN a.minutos_bateria_restante >= 20 THEN 'Disponible 20 min'
                            ELSE 'Guardar (sin batería suficiente)'
                        END AS estado_bateria_diagnostico
                    FROM renta_detalles rd
                    JOIN articulos a ON rd.articulo_id = a.id
                    JOIN categorias c ON a.categoria_id = c.id
                    WHERE rd.estado IN ('ACTIVA', 'PAUSADA')
                    ORDER BY rd.hora_entrega_programada ASC
                """)
                return cursor.fetchall()
            finally:
                cursor.close()

    def pausar(self, usuario_sesion: dict, detalle_id: int):
        AuthGuard.verificar_acceso(usuario_sesion, 'RENTA_ACTIVA')
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.callproc('sp_pausar_renta_articulo', (detalle_id,))
                conn.commit()
            finally:
                cursor.close()

    def reanudar(self, usuario_sesion: dict, detalle_id: int):
        AuthGuard.verificar_acceso(usuario_sesion, 'RENTA_ACTIVA')
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.callproc('sp_reanudar_renta_articulo', (detalle_id,))
                conn.commit()
            finally:
                cursor.close()

    def entregar(self, usuario_sesion: dict, detalle_id: int) -> dict:
        AuthGuard.verificar_acceso(usuario_sesion, 'RENTA_ACTIVA')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.callproc('sp_entregar_articulo', (detalle_id,))
                resultado = None
                for r in cursor.stored_results():
                    resultado = r.fetchone()
                conn.commit()
                return resultado
            finally:
                cursor.close()

    def extender_tiempo(self, usuario_sesion: dict, detalle_id: int, minutos_extra: int, monto_pagado) -> dict:
        AuthGuard.verificar_acceso(usuario_sesion, 'PUNTO_RENTA')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.callproc('sp_extender_tiempo_articulo',
                                (detalle_id, minutos_extra, Decimal(str(monto_pagado)), usuario_sesion['id']))
                resultado = None
                for r in cursor.stored_results():
                    resultado = r.fetchone()
                conn.commit()
                return resultado
            finally:
                cursor.close()

    def listar_guardados(self, usuario_sesion: dict) -> list:
        AuthGuard.verificar_acceso(usuario_sesion, 'GUARDADOS')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT a.id, a.numero_articulo, c.nombre AS categoria, a.aplica_bateria,
                           a.minutos_bateria_restante, a.minutos_bateria_minima, a.estado
                    FROM articulos a
                    JOIN categorias c ON a.categoria_id = c.id
                    WHERE a.estado = 'GUARDADO'
                    ORDER BY a.numero_articulo
                """)
                return cursor.fetchall()
            finally:
                cursor.close()

    def recargar_bateria(self, usuario_sesion: dict, articulo_id: int, minutos_bateria: int):
        """Registra la carga de un artículo guardado y lo regresa a DISPONIBLE."""
        AuthGuard.verificar_acceso(usuario_sesion, 'GUARDADOS')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT minutos_bateria_minima FROM articulos
                    WHERE id = %s AND estado = 'GUARDADO' FOR UPDATE
                """, (articulo_id,))
                art = cursor.fetchone()
                if not art:
                    raise ValueError("El artículo no está guardado.")
                if minutos_bateria < art['minutos_bateria_minima']:
                    raise ValueError(f"La batería debe ser de al menos {art['minutos_bateria_minima']} min "
                                     f"para volver a rentarse.")
                cursor.execute("""
                    UPDATE articulos SET minutos_bateria_restante = %s, estado = 'DISPONIBLE'
                    WHERE id = %s
                """, (minutos_bateria, articulo_id))
                conn.commit()
            finally:
                cursor.close()
