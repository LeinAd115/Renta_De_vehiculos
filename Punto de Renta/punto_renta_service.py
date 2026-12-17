from decimal import Decimal, InvalidOperation
from database import DatabaseConnection
from auth_guard import AuthGuard

MINUTOS_MAXIMOS = 600
MINUTOS_GRACIA = 3


def _a_decimal(valor, nombre: str) -> Decimal:
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, TypeError):
        raise ValueError(f"{nombre} no es un número válido.")
    if not numero.is_finite():
        raise ValueError(f"{nombre} no es un número válido.")
    return numero


class PuntoRentaService:
    def __init__(self, db: DatabaseConnection):
        self.db = db

    def listar_disponibles(self, usuario_sesion: dict) -> list:
        """Catálogo para la pantalla de venta: artículos listos para rentarse."""
        AuthGuard.verificar_acceso(usuario_sesion, 'PUNTO_RENTA')
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT a.numero_articulo, c.nombre AS categoria, c.costo_por_minuto,
                           a.aplica_bateria, a.minutos_bateria_restante
                    FROM articulos a
                    JOIN categorias c ON a.categoria_id = c.id
                    WHERE a.estado = 'DISPONIBLE'
                    ORDER BY c.nombre, a.numero_articulo
                """)
                return cursor.fetchall()
            finally:
                cursor.close()

    def procesar_renta(self, usuario_sesion: dict, articulos_a_rentar: list, monto_pagado) -> dict:
        AuthGuard.verificar_acceso(usuario_sesion, 'PUNTO_RENTA')

        if not articulos_a_rentar:
            raise ValueError("Debes añadir al menos un artículo.")

        monto_pagado = _a_decimal(monto_pagado, "El monto pagado")
        if monto_pagado < 0:
            raise ValueError("El monto pagado no puede ser negativo.")

        # Validación de los datos recibidos antes de tocar la base
        solicitud = []
        vistos = set()
        for item in articulos_a_rentar:
            numero = str(item.get('numero_articulo', '')).strip()
            try:
                minutos = int(item.get('minutos'))
            except (TypeError, ValueError):
                raise ValueError(f"El tiempo del artículo '{numero}' no es válido.")
            if not numero:
                raise ValueError("Hay un artículo sin número.")
            if minutos <= 0 or minutos > MINUTOS_MAXIMOS:
                raise ValueError(f"El tiempo del artículo '{numero}' debe estar entre 1 y {MINUTOS_MAXIMOS} minutos.")
            if numero in vistos:
                raise ValueError(f"El artículo '{numero}' está repetido en la lista.")
            vistos.add(numero)
            solicitud.append({'numero_articulo': numero, 'minutos': minutos})

        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                total_acumulado = Decimal('0.00')
                articulos_validados = []

                # Validación de artículos, inventario y batería
                for item in solicitud:
                    cursor.execute("""
                        SELECT a.id, a.numero_articulo, a.estado, a.aplica_bateria,
                               a.minutos_bateria_restante, c.costo_por_minuto
                        FROM articulos a
                        JOIN categorias c ON a.categoria_id = c.id
                        WHERE a.numero_articulo = %s FOR UPDATE
                    """, (item['numero_articulo'],))
                    art = cursor.fetchone()

                    if not art:
                        raise ValueError(f"El artículo '{item['numero_articulo']}' no existe.")
                    if art['estado'] != 'DISPONIBLE':
                        raise ValueError(f"El artículo '{item['numero_articulo']}' no está disponible ({art['estado']}).")
                    if art['aplica_bateria'] and (art['minutos_bateria_restante'] or 0) < item['minutos']:
                        raise ValueError(f"Artículo '{item['numero_articulo']}' sin batería suficiente "
                                         f"({art['minutos_bateria_restante'] or 0} min disponibles).")

                    total_acumulado += Decimal(art['costo_por_minuto']) * item['minutos']
                    articulos_validados.append({
                        'id': art['id'],
                        'minutos': item['minutos'],
                        'aplica_bateria': art['aplica_bateria']
                    })

                if monto_pagado < total_acumulado:
                    raise ValueError(f"Monto insuficiente. Total: ${total_acumulado:.2f}, Pagado: ${monto_pagado:.2f}")

                cambio = monto_pagado - total_acumulado

                # Registrar transacción principal
                cursor.execute("""
                    INSERT INTO rentas (usuario_id, monto_total, monto_pagado, cambio_devuelto)
                    VALUES (%s, %s, %s, %s)
                """, (usuario_sesion['id'], total_acumulado, monto_pagado, cambio))
                renta_id = cursor.lastrowid

                # Registrar detalles con los minutos de gracia
                for art in articulos_validados:
                    cursor.execute("""
                        INSERT INTO renta_detalles (
                            renta_id, articulo_id, tiempo_rentado_minutos, hora_entrega_programada
                        ) VALUES (
                            %s, %s, %s, DATE_ADD(NOW(), INTERVAL %s MINUTE)
                        )
                    """, (renta_id, art['id'], art['minutos'], art['minutos'] + MINUTOS_GRACIA))

                    if art['aplica_bateria']:
                        cursor.execute("""
                            UPDATE articulos
                            SET estado = 'RENTADO',
                                minutos_bateria_restante = minutos_bateria_restante - %s
                            WHERE id = %s
                        """, (art['minutos'], art['id']))
                    else:
                        cursor.execute("UPDATE articulos SET estado = 'RENTADO' WHERE id = %s", (art['id'],))

                conn.commit()
                return {
                    'renta_id': renta_id,
                    'total': float(total_acumulado),
                    'pagado': float(monto_pagado),
                    'cambio': float(cambio),
                    'articulos_procesados': len(articulos_validados)
                }
            except Exception as e:
                conn.rollback()
                raise e
            finally:
                cursor.close()
