from datetime import date
from database import DatabaseConnection
from auth_guard import AuthGuard


class CorteService:
    """Resumen de caja de un día: lo cobrado en rentas y extensiones, más los cargos por retraso generados."""

    def __init__(self, db: DatabaseConnection):
        self.db = db

    def resumen_del_dia(self, usuario_sesion: dict, dia: date) -> dict:
        AuthGuard.verificar_acceso(usuario_sesion, 'CORTE')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT r.id, r.fecha_renta, u.nombre_usuario, r.monto_total, r.monto_pagado,
                           r.cambio_devuelto, COUNT(rd.id) AS articulos,
                           GROUP_CONCAT(a.numero_articulo ORDER BY a.numero_articulo SEPARATOR ', ') AS numeros
                    FROM rentas r
                    JOIN usuarios u ON u.id = r.usuario_id
                    LEFT JOIN renta_detalles rd ON rd.renta_id = r.id
                    LEFT JOIN articulos a ON a.id = rd.articulo_id
                    WHERE r.fecha_renta >= %s AND r.fecha_renta < %s + INTERVAL 1 DAY
                    GROUP BY r.id, r.fecha_renta, u.nombre_usuario, r.monto_total, r.monto_pagado, r.cambio_devuelto
                    ORDER BY r.fecha_renta DESC
                """, (dia, dia))
                transacciones = cursor.fetchall()

                cursor.execute("""
                    SELECT c.nombre AS categoria, COUNT(*) AS rentas,
                           SUM(rd.tiempo_rentado_minutos) AS minutos,
                           SUM(rd.tiempo_rentado_minutos * c.costo_por_minuto) AS importe
                    FROM renta_detalles rd
                    JOIN articulos a ON a.id = rd.articulo_id
                    JOIN categorias c ON c.id = a.categoria_id
                    JOIN rentas r ON r.id = rd.renta_id
                    WHERE r.fecha_renta >= %s AND r.fecha_renta < %s + INTERVAL 1 DAY
                    GROUP BY c.nombre
                    ORDER BY importe DESC
                """, (dia, dia))
                por_categoria = cursor.fetchall()

                cursor.execute("""
                    SELECT COUNT(*) AS entregas_tarde,
                           COALESCE(SUM(minutos_excedidos), 0) AS minutos_excedidos,
                           COALESCE(SUM(cargo_extra), 0) AS cargos_retraso
                    FROM renta_detalles
                    WHERE hora_entrega_real >= %s AND hora_entrega_real < %s + INTERVAL 1 DAY
                      AND minutos_excedidos > 0
                """, (dia, dia))
                retrasos = cursor.fetchone()

                cursor.execute("SELECT COUNT(*) AS en_curso FROM renta_detalles WHERE estado IN ('ACTIVA','PAUSADA')")
                en_curso = cursor.fetchone()['en_curso']

                rentas = [t for t in transacciones if t['articulos'] > 0]
                extensiones = [t for t in transacciones if t['articulos'] == 0]
                return {
                    'dia': dia,
                    'transacciones': transacciones,
                    'por_categoria': por_categoria,
                    'total_cobrado': sum(float(t['monto_total']) for t in transacciones),
                    'total_rentas': sum(float(t['monto_total']) for t in rentas),
                    'total_extensiones': sum(float(t['monto_total']) for t in extensiones),
                    'num_rentas': len(rentas),
                    'num_extensiones': len(extensiones),
                    'articulos_rentados': sum(t['articulos'] for t in rentas),
                    'entregas_tarde': retrasos['entregas_tarde'],
                    'cargos_retraso': float(retrasos['cargos_retraso']),
                    'en_curso': en_curso,
                }
            finally:
                cursor.close()
