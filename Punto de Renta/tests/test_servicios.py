from datetime import date

import mysql.connector
import pytest

from conftest import ADMIN, AUX, CLAVE_ADMIN
from auth_service import AuthService, generar_contrasena_temporal, validar_complejidad
from configuracion_service import ConfiguracionService
from corte_service import CorteService
from punto_renta_service import PuntoRentaService
from renta_activa_service import RentaActivaService


def articulo(sql, numero):
    return sql("SELECT * FROM articulos WHERE numero_articulo = %s", (numero,))[0]


def rentar(db, numero='B01', minutos=30, pago=1000):
    return PuntoRentaService(db).procesar_renta(ADMIN, [{'numero_articulo': numero, 'minutos': minutos}], pago)


def detalle_de(sql, numero):
    return sql("""SELECT rd.* FROM renta_detalles rd JOIN articulos a ON a.id = rd.articulo_id
                  WHERE a.numero_articulo = %s ORDER BY rd.id DESC LIMIT 1""", (numero,))[0]


# ── Punto de renta ────────────────────────────────────────────────────────────

class TestProcesarRenta:
    def test_renta_correcta_calcula_total_cambio_y_actualiza_inventario(self, db, sql):
        res = PuntoRentaService(db).procesar_renta(ADMIN, [
            {'numero_articulo': 'B01', 'minutos': 30},   # 30 x $2 = 60
            {'numero_articulo': 'S01', 'minutos': 20},   # 20 x $5 = 100
        ], 200)

        assert res['total'] == 160.0
        assert res['cambio'] == 40.0
        assert res['articulos_procesados'] == 2
        assert articulo(sql, 'B01')['estado'] == 'RENTADO'
        s01 = articulo(sql, 'S01')
        assert s01['estado'] == 'RENTADO'
        assert s01['minutos_bateria_restante'] == 80

        renta = sql("SELECT * FROM rentas")[0]
        assert float(renta['monto_total']) == 160.0
        assert float(renta['cambio_devuelto']) == 40.0

    def test_hora_de_entrega_incluye_3_minutos_de_gracia(self, db, sql):
        rentar(db, 'B01', 30)
        fila = sql("""SELECT TIMESTAMPDIFF(SECOND, hora_inicio, hora_entrega_programada) AS s
                      FROM renta_detalles""")[0]
        assert 33 * 60 - 2 <= fila['s'] <= 33 * 60 + 2

    @pytest.mark.parametrize('minutos', [0, -30, 'abc', None, 601])
    def test_rechaza_minutos_invalidos(self, db, sql, minutos):
        with pytest.raises(ValueError):
            rentar(db, 'B01', minutos)
        assert sql("SELECT COUNT(*) AS n FROM rentas")[0]['n'] == 0
        assert articulo(sql, 'B01')['estado'] == 'DISPONIBLE'

    def test_rechaza_articulo_repetido_en_la_misma_venta(self, db, sql):
        with pytest.raises(ValueError, match='repetido'):
            PuntoRentaService(db).procesar_renta(ADMIN, [
                {'numero_articulo': 'B01', 'minutos': 30},
                {'numero_articulo': 'B01', 'minutos': 31},
            ], 1000)
        assert sql("SELECT COUNT(*) AS n FROM renta_detalles")[0]['n'] == 0

    def test_electrico_sin_dato_de_bateria_no_truena(self, db):
        with pytest.raises(ValueError, match='batería'):
            rentar(db, 'S03', 10)

    def test_bateria_insuficiente(self, db):
        with pytest.raises(ValueError, match='batería'):
            rentar(db, 'S04', 40)

    def test_pago_insuficiente_no_registra_nada(self, db, sql):
        with pytest.raises(ValueError, match='insuficiente'):
            rentar(db, 'B01', 30, pago=59.99)
        assert sql("SELECT COUNT(*) AS n FROM rentas")[0]['n'] == 0
        assert articulo(sql, 'B01')['estado'] == 'DISPONIBLE'

    def test_falla_a_mitad_de_lista_revierte_todo(self, db, sql):
        with pytest.raises(ValueError, match='no está disponible'):
            PuntoRentaService(db).procesar_renta(ADMIN, [
                {'numero_articulo': 'B01', 'minutos': 30},
                {'numero_articulo': 'S02', 'minutos': 5},   # GUARDADO
            ], 1000)
        assert articulo(sql, 'B01')['estado'] == 'DISPONIBLE'

    def test_articulo_inexistente(self, db):
        with pytest.raises(ValueError, match='no existe'):
            rentar(db, 'NOEXISTE')

    def test_pago_negativo_o_no_numerico(self, db):
        with pytest.raises(ValueError):
            rentar(db, 'B01', 10, pago=-5)
        with pytest.raises(ValueError):
            rentar(db, 'B01', 10, pago='mucho')

    def test_auxiliar_no_puede_cobrar(self, db):
        with pytest.raises(PermissionError):
            PuntoRentaService(db).procesar_renta(AUX, [{'numero_articulo': 'B01', 'minutos': 10}], 100)

    def test_catalogo_solo_muestra_disponibles(self, db):
        numeros = [a['numero_articulo'] for a in PuntoRentaService(db).listar_disponibles(ADMIN)]
        assert 'S02' not in numeros
        assert {'B01', 'B02', 'S01', 'S03', 'S04'} <= set(numeros)


# ── Renta activa ──────────────────────────────────────────────────────────────

class TestRentaActiva:
    def test_listado_incluye_segundos_restantes(self, db):
        rentar(db, 'B01', 30)
        rentas = RentaActivaService(db).listar_rentas_activas(AUX)
        assert len(rentas) == 1
        assert 33 * 60 - 5 <= rentas[0]['segundos_restantes'] <= 33 * 60

    def test_pausar_congela_y_reanudar_recorre_la_entrega(self, db, sql):
        rentar(db, 'B01', 30)
        srv = RentaActivaService(db)
        det = detalle_de(sql, 'B01')
        srv.pausar(AUX, det['id'])
        # Simula que la pausa empezó hace 10 minutos
        sql("UPDATE renta_detalles SET hora_pausa_actual = NOW() - INTERVAL 10 MINUTE WHERE id = %s", (det['id'],))
        srv.reanudar(AUX, det['id'])

        despues = detalle_de(sql, 'B01')
        assert despues['estado'] == 'ACTIVA'
        diferencia = (despues['hora_entrega_programada'] - det['hora_entrega_programada']).total_seconds()
        assert 598 <= diferencia <= 602
        assert despues['segundos_pausados'] >= 598

    def test_entrega_a_tiempo_sin_cargo(self, db, sql):
        rentar(db, 'B01', 30)
        res = RentaActivaService(db).entregar(AUX, detalle_de(sql, 'B01')['id'])
        assert res['minutos_retraso'] == 0
        assert float(res['cobro_extra']) == 0
        assert res['estado_articulo'] == 'DISPONIBLE'
        assert articulo(sql, 'B01')['estado'] == 'DISPONIBLE'

    def test_entrega_tarde_cobra_minutos_excedidos(self, db, sql):
        rentar(db, 'S01', 20)
        det = detalle_de(sql, 'S01')
        sql("UPDATE renta_detalles SET hora_entrega_programada = NOW() - INTERVAL 10 MINUTE WHERE id = %s", (det['id'],))
        res = RentaActivaService(db).entregar(AUX, det['id'])
        assert res['minutos_retraso'] == 10
        assert float(res['cobro_extra']) == 50.0     # 10 min x $5
        assert float(detalle_de(sql, 'S01')['cargo_extra']) == 50.0

    def test_la_pausa_en_curso_no_cuenta_como_retraso(self, db, sql):
        rentar(db, 'B01', 30)
        det = detalle_de(sql, 'B01')
        # Debía entregarse hace 5 min, pero lleva 8 min en pausa: no hay retraso
        sql("""UPDATE renta_detalles SET estado = 'PAUSADA',
                   hora_entrega_programada = NOW() - INTERVAL 5 MINUTE,
                   hora_pausa_actual = NOW() - INTERVAL 8 MINUTE WHERE id = %s""", (det['id'],))
        res = RentaActivaService(db).entregar(AUX, det['id'])
        assert res['minutos_retraso'] == 0

    def test_entrega_con_bateria_baja_va_a_guardados(self, db, sql):
        rentar(db, 'S04', 30)   # 35 - 30 = 5 min < 20 mínimo
        res = RentaActivaService(db).entregar(AUX, detalle_de(sql, 'S04')['id'])
        assert res['estado_articulo'] == 'GUARDADO'
        assert 'S04' in [g['numero_articulo'] for g in RentaActivaService(db).listar_guardados(AUX)]

    def test_no_se_puede_entregar_dos_veces(self, db, sql):
        rentar(db, 'B01', 30)
        det_id = detalle_de(sql, 'B01')['id']
        RentaActivaService(db).entregar(AUX, det_id)
        with pytest.raises(mysql.connector.Error) as e:
            RentaActivaService(db).entregar(AUX, det_id)
        assert e.value.sqlstate == '45000'
        assert 'finalizada' in e.value.msg

    def test_extender_cobra_y_agrega_tiempo(self, db, sql):
        rentar(db, 'S01', 20)
        det = detalle_de(sql, 'S01')
        res = RentaActivaService(db).extender_tiempo(ADMIN, det['id'], 10, 100)
        assert float(res['cargo']) == 50.0
        assert float(res['cambio']) == 50.0

        despues = detalle_de(sql, 'S01')
        assert despues['tiempo_rentado_minutos'] == 30
        assert (despues['hora_entrega_programada'] - det['hora_entrega_programada']).total_seconds() == 600
        assert articulo(sql, 'S01')['minutos_bateria_restante'] == 70
        assert sql("SELECT COUNT(*) AS n FROM rentas")[0]['n'] == 2

    def test_extender_valida_pago_y_bateria(self, db, sql):
        rentar(db, 'S04', 30)   # le quedan 5 min de batería
        det_id = detalle_de(sql, 'S04')['id']
        srv = RentaActivaService(db)
        with pytest.raises(mysql.connector.Error, match='batería'):
            srv.extender_tiempo(ADMIN, det_id, 10, 1000)
        with pytest.raises(mysql.connector.Error, match='no cubre'):
            srv.extender_tiempo(ADMIN, det_id, 5, 1)
        with pytest.raises(mysql.connector.Error, match='mayores a cero'):
            srv.extender_tiempo(ADMIN, det_id, 0, 100)

    def test_auxiliar_no_puede_extender(self, db, sql):
        rentar(db, 'B01', 30)
        with pytest.raises(PermissionError):
            RentaActivaService(db).extender_tiempo(AUX, detalle_de(sql, 'B01')['id'], 10, 100)

    def test_recargar_bateria_devuelve_a_disponible(self, db, sql):
        srv = RentaActivaService(db)
        with pytest.raises(ValueError, match='al menos'):
            srv.recargar_bateria(AUX, 4, 15)
        srv.recargar_bateria(AUX, 4, 120)
        s02 = articulo(sql, 'S02')
        assert s02['estado'] == 'DISPONIBLE'
        assert s02['minutos_bateria_restante'] == 120
        with pytest.raises(ValueError, match='no está guardado'):
            srv.recargar_bateria(AUX, 4, 120)


# ── Autenticación ─────────────────────────────────────────────────────────────

class TestAutenticacion:
    def test_login_correcto_e_incorrecto_quedan_auditados(self, db, sql):
        srv = AuthService(db)
        assert srv.login('admin', CLAVE_ADMIN)['rol'] == 'ADMINISTRADOR'
        assert srv.login('admin', 'mala') is None
        assert srv.login('nadie', 'x') is None
        assert [r['exitoso'] for r in sql("SELECT exitoso FROM auditoria_login ORDER BY id")] == [1, 0, 0]

    def test_usuario_inactivo_no_entra(self, db, sql):
        sql("UPDATE usuarios SET activo = 0 WHERE id = 1")
        assert AuthService(db).login('admin', CLAVE_ADMIN) is None

    def test_restablecer_exige_correo_correcto(self, db, sql):
        antes = sql("SELECT contrasena_hash FROM usuarios WHERE id = 1")[0]['contrasena_hash']
        with pytest.raises(ValueError, match='no coinciden'):
            AuthService(db).restablecer_contrasena('admin', 'otro@correo.com')
        assert sql("SELECT contrasena_hash FROM usuarios WHERE id = 1")[0]['contrasena_hash'] == antes

    def test_restablecer_genera_clave_que_funciona(self, db, capsys):
        srv = AuthService(db)
        res = srv.restablecer_contrasena('admin', 'admin@prueba.com')
        assert res['nueva_clave'] in capsys.readouterr().out   # sin SMTP se imprime en consola
        assert srv.login('admin', res['nueva_clave']) is not None
        assert srv.login('admin', CLAVE_ADMIN) is None

    def test_si_falla_el_correo_la_clave_no_cambia(self, db, sql):
        srv = AuthService(db, {'username': 'x', 'password': 'x', 'sender': 'x', 'server': '127.0.0.1', 'port': 1})
        with pytest.raises(OSError):
            srv.restablecer_contrasena('admin', 'admin@prueba.com')
        assert srv.login('admin', CLAVE_ADMIN) is not None

    def test_cambiar_contrasena(self, db):
        srv = AuthService(db)
        with pytest.raises(ValueError, match='actual'):
            srv.cambiar_contrasena(1, 'mala', 'Nueva1234')
        with pytest.raises(ValueError, match='mayúscula'):
            srv.cambiar_contrasena(1, CLAVE_ADMIN, 'nueva1234')
        srv.cambiar_contrasena(1, CLAVE_ADMIN, 'Nueva1234')
        assert srv.login('admin', 'Nueva1234') is not None

    def test_politica_de_contrasena(self):
        for mala in ('Ab1', 'sinmayuscula1', 'SinNumero'):
            with pytest.raises(ValueError):
                validar_complejidad(mala)
        for _ in range(50):
            validar_complejidad(generar_contrasena_temporal())


# ── Configuración ─────────────────────────────────────────────────────────────

class TestConfiguracion:
    def test_categorias(self, db, sql):
        srv = ConfiguracionService(db)
        srv.crear_categoria(ADMIN, 'Patines', 1.5)
        with pytest.raises(ValueError, match='Ya existe'):
            srv.crear_categoria(ADMIN, 'Patines', 2)
        with pytest.raises(ValueError, match='mayor a cero'):
            srv.crear_categoria(ADMIN, 'Gratis', 0)
        srv.editar_categoria(ADMIN, 1, 'Bici', 2.5)
        assert float(sql("SELECT costo_por_minuto FROM categorias WHERE id = 1")[0]['costo_por_minuto']) == 2.5

    def test_registrar_articulo(self, db, sql):
        srv = ConfiguracionService(db)
        srv.registrar_articulo(ADMIN, 'S10', 2, True, 120)
        srv.registrar_articulo(ADMIN, 'S11', 2, True, 5)      # poca batería: nace guardado
        srv.registrar_articulo(ADMIN, 'B10', 1, False, None)
        assert articulo(sql, 'S10')['estado'] == 'DISPONIBLE'
        assert articulo(sql, 'S11')['estado'] == 'GUARDADO'
        assert articulo(sql, 'B10')['estado'] == 'DISPONIBLE'
        with pytest.raises(ValueError, match='Ya existe'):
            srv.registrar_articulo(ADMIN, 'B10', 1, False, None)
        with pytest.raises(ValueError, match='batería'):
            srv.registrar_articulo(ADMIN, 'S12', 2, True, None)

    def test_no_se_modifica_un_articulo_rentado(self, db, sql):
        rentar(db, 'B01', 30)
        srv = ConfiguracionService(db)
        with pytest.raises(ValueError, match='rentado'):
            srv.cambiar_estado_articulo(ADMIN, 1, 'DISPONIBLE')
        with pytest.raises(ValueError, match='rentado'):
            srv.editar_articulo(ADMIN, 1, 1, False, None, 'DISPONIBLE')
        with pytest.raises(ValueError, match='no válido'):
            srv.cambiar_estado_articulo(ADMIN, 2, 'RENTADO')

    def test_usuarios(self, db):
        srv = ConfiguracionService(db)
        with pytest.raises(ValueError):
            srv.crear_usuario(ADMIN, 'nuevo', 'nuevo@x.com', 'AUXILIAR', 'debil')
        srv.crear_usuario(ADMIN, 'nuevo', 'nuevo@x.com', 'AUXILIAR', 'Fuerte123')
        with pytest.raises(ValueError, match='ya existe'):
            srv.crear_usuario(ADMIN, 'nuevo', 'nuevo@x.com', 'AUXILIAR', 'Fuerte123')
        assert AuthService(db).login('nuevo', 'Fuerte123')['rol'] == 'AUXILIAR'
        with pytest.raises(ValueError, match='propio'):
            srv.cambiar_activo_usuario(ADMIN, 1, False)
        srv.cambiar_activo_usuario(ADMIN, 2, False)
        assert not [u for u in srv.listar_usuarios(ADMIN) if u['id'] == 2][0]['activo']

    def test_auxiliar_sin_acceso(self, db):
        with pytest.raises(PermissionError):
            ConfiguracionService(db).listar_articulos_completos(AUX)


# ── Corte de caja ─────────────────────────────────────────────────────────────

def test_corte_suma_rentas_extensiones_y_retrasos(db, sql):
    rentar(db, 'B01', 30, pago=100)        # $60
    rentar(db, 'S01', 20, pago=100)        # $100
    det = detalle_de(sql, 'S01')
    RentaActivaService(db).extender_tiempo(ADMIN, det['id'], 4, 20)   # $20
    sql("UPDATE renta_detalles SET hora_entrega_programada = NOW() - INTERVAL 3 MINUTE WHERE id = %s", (det['id'],))
    RentaActivaService(db).entregar(AUX, det['id'])                   # 3 min x $5 = $15

    r = CorteService(db).resumen_del_dia(ADMIN, date.today())
    assert r['total_rentas'] == 160.0
    assert r['total_extensiones'] == 20.0
    assert r['total_cobrado'] == 180.0
    assert r['num_rentas'] == 2 and r['num_extensiones'] == 1
    assert r['cargos_retraso'] == 15.0
    assert r['en_curso'] == 1
    assert {c['categoria'] for c in r['por_categoria']} == {'Bicicleta', 'Scooter'}

    with pytest.raises(PermissionError):
        CorteService(db).resumen_del_dia(AUX, date.today())


# ── Historial de batería (triggers) ───────────────────────────────────────────

class TestHistorialBateria:
    def eventos(self, sql, numero, incluir_alta=False):
        """Eventos de un artículo; por defecto sin el ALTA que generan los datos de la fixture."""
        return sql("""SELECT h.* FROM historial_bateria h JOIN articulos a ON a.id = h.articulo_id
                      WHERE a.numero_articulo = %s AND (%s OR h.tipo <> 'ALTA') ORDER BY h.id""",
                   (numero, incluir_alta))

    def test_alta_de_articulo_electrico(self, db, sql):
        ConfiguracionService(db).registrar_articulo(ADMIN, 'S20', 2, True, 90)
        ConfiguracionService(db).registrar_articulo(ADMIN, 'B20', 1, False, None)
        assert [(e['tipo'], e['minutos_despues']) for e in self.eventos(sql, 'S20', True)] == [('ALTA', 90)]
        assert self.eventos(sql, 'B20', True) == []

    def test_uso_en_renta_y_extension_ligados_a_la_renta(self, db, sql):
        rentar(db, 'S01', 20)
        det = detalle_de(sql, 'S01')
        RentaActivaService(db).extender_tiempo(ADMIN, det['id'], 10, 100)
        ev = self.eventos(sql, 'S01')
        assert [(e['tipo'], e['minutos_antes'], e['minutos_despues'], e['diferencia']) for e in ev] == \
               [('USO', 100, 80, -20), ('USO', 80, 70, -10)]
        assert all(e['renta_detalle_id'] == det['id'] for e in ev)

    def test_carga_y_ajuste(self, db, sql):
        RentaActivaService(db).recargar_bateria(AUX, 4, 120)                           # S02 guardado: carga
        ConfiguracionService(db).editar_articulo(ADMIN, 6, 2, True, 50, 'DISPONIBLE')  # S04: ajuste manual
        assert [(e['tipo'], e['diferencia']) for e in self.eventos(sql, 'S02')] == [('CARGA', 110)]
        assert [(e['tipo'], e['diferencia']) for e in self.eventos(sql, 'S04')] == [('AJUSTE', 15)]

    def test_resumen_para_la_pantalla(self, db):
        rentar(db, 'S01', 20)
        RentaActivaService(db).recargar_bateria(AUX, 4, 120)
        h = ConfiguracionService(db).historial_bateria(ADMIN)
        por_numero = {r['numero_articulo']: r for r in h['resumen']}
        assert int(por_numero['S01']['minutos_uso']) == 20 and por_numero['S01']['rentas'] == 1
        assert int(por_numero['S02']['cargas']) == 1
        assert [e['tipo'] for e in h['eventos']][:2] == ['CARGA', 'USO']   # más recientes primero
        with pytest.raises(PermissionError):
            ConfiguracionService(db).historial_bateria(AUX)
