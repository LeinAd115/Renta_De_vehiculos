import pytest

from conftest import CLAVE_AUX, iniciar_sesion


def flashes(client):
    with client.session_transaction() as s:
        return [m for _, m in s.get('_flashes', [])]


class TestLogin:
    def test_pagina_de_login(self, client):
        resp = client.get('/')
        assert resp.status_code == 200
        assert 'Bienvenido' in resp.get_data(as_text=True)

    def test_admin_entra_al_punto_de_renta(self, client):
        resp, _ = iniciar_sesion(client)
        assert resp.status_code == 302
        assert resp.headers['Location'].endswith('/punto-renta')

    def test_auxiliar_entra_a_renta_activa(self, client):
        resp, _ = iniciar_sesion(client, 'aux', CLAVE_AUX)
        assert resp.headers['Location'].endswith('/renta-activa')

    def test_credenciales_incorrectas(self, client):
        resp, _ = iniciar_sesion(client, 'admin', 'mala')
        assert resp.status_code == 200
        assert 'Usuario o contraseña incorrectos' in resp.get_data(as_text=True)

    def test_login_sin_token_csrf_se_rechaza(self, client):
        resp = client.post('/', data={'usuario': 'admin', 'contrasena': 'Admin123'})
        assert resp.status_code == 302
        with client.session_transaction() as s:
            assert 'usuario' not in s

    def test_restablecer_con_correo_incorrecto(self, client):
        client.get('/')
        with client.session_transaction() as s:
            token = s['_csrf']
        client.post('/restablecer', data={'usuario': 'admin', 'correo': 'x@x.com', '_csrf': token})
        assert any('no coinciden' in m for m in flashes(client))

    def test_logout(self, client):
        iniciar_sesion(client)
        client.get('/logout')
        assert client.get('/renta-activa').status_code == 302


class TestPermisos:
    @pytest.mark.parametrize('ruta', ['/punto-renta', '/renta-activa', '/guardados', '/corte', '/configuraciones'])
    def test_sin_sesion_redirige_al_login(self, client, ruta):
        resp = client.get(ruta)
        assert resp.status_code == 302
        assert resp.headers['Location'].endswith('/')

    @pytest.mark.parametrize('ruta', ['/punto-renta', '/corte', '/configuraciones'])
    def test_auxiliar_no_entra_a_modulos_de_admin(self, client, ruta):
        iniciar_sesion(client, 'aux', CLAVE_AUX)
        resp = client.get(ruta)
        assert resp.headers['Location'].endswith('/renta-activa')

    def test_auxiliar_no_puede_cobrar_por_api(self, client):
        _, token = iniciar_sesion(client, 'aux', CLAVE_AUX)
        resp = client.post('/punto-renta', json={'articulos': [{'numero_articulo': 'B01', 'minutos': 10}], 'monto_pagado': 100},
                           headers={'X-CSRF-Token': token})
        assert resp.status_code == 302


class TestFlujoCompleto:
    def test_todas_las_pantallas_cargan_con_datos(self, client, sql):
        _, token = iniciar_sesion(client)
        h = {'X-CSRF-Token': token}
        client.post('/punto-renta', json={'articulos': [{'numero_articulo': 'B01', 'minutos': 30}], 'monto_pagado': 100}, headers=h)
        client.post('/punto-renta', json={'articulos': [{'numero_articulo': 'S01', 'minutos': 20}], 'monto_pagado': 100}, headers=h)
        det = sql("SELECT id FROM renta_detalles ORDER BY id DESC LIMIT 1")[0]['id']
        client.post(f'/renta-activa/pausar/{det}', data={'_csrf': token})

        for ruta, texto in [('/punto-renta', 'Venta actual'), ('/renta-activa', 'B01'), ('/guardados', 'S02'),
                            ('/corte', 'Movimientos'), ('/configuraciones', 'Artículos'),
                            ('/configuraciones?pestana=usuarios', 'admin@prueba.com'),
                            ('/configuraciones?pestana=categorias', 'Bicicleta'), ('/configuraciones?pestana=bateria', 'Bitácora de eventos'),
                            ('/corte?fecha=2020-01-01', 'Sin movimientos'), ('/corte?fecha=basura', 'Corte de caja')]:
            resp = client.get(ruta)
            assert resp.status_code == 200, ruta
            assert texto in resp.get_data(as_text=True), ruta

    def test_renta_por_api(self, client, sql):
        _, token = iniciar_sesion(client)
        resp = client.post('/punto-renta', json={'articulos': [{'numero_articulo': 'B01', 'minutos': 30}], 'monto_pagado': 100},
                           headers={'X-CSRF-Token': token})
        datos = resp.get_json()
        assert datos['success'] and datos['data']['cambio'] == 40.0

        resp = client.post('/punto-renta', json={'articulos': [{'numero_articulo': 'B01', 'minutos': 30}], 'monto_pagado': 100},
                           headers={'X-CSRF-Token': token})
        assert resp.status_code == 400
        assert 'no está disponible' in resp.get_json()['error']

    def test_api_sin_csrf_se_rechaza(self, client, sql):
        iniciar_sesion(client)
        resp = client.post('/punto-renta', json={'articulos': [{'numero_articulo': 'B01', 'minutos': 30}], 'monto_pagado': 100})
        assert resp.status_code == 400
        assert sql("SELECT COUNT(*) AS n FROM rentas")[0]['n'] == 0

    def test_api_con_cuerpo_invalido(self, client):
        _, token = iniciar_sesion(client)
        resp = client.post('/punto-renta', data='no es json', headers={'X-CSRF-Token': token, 'Content-Type': 'application/json'})
        assert resp.status_code == 400

    def test_entrega_tarde_avisa_el_cobro(self, client, sql):
        _, token = iniciar_sesion(client)
        client.post('/punto-renta', json={'articulos': [{'numero_articulo': 'S01', 'minutos': 20}], 'monto_pagado': 100},
                    headers={'X-CSRF-Token': token})
        det = sql("SELECT id FROM renta_detalles")[0]['id']
        sql("UPDATE renta_detalles SET hora_entrega_programada = NOW() - INTERVAL 4 MINUTE WHERE id = %s", (det,))
        client.post(f'/renta-activa/entregar/{det}', data={'_csrf': token})
        assert any('Cobra un extra de $20.00' in m for m in flashes(client))

        client.post(f'/renta-activa/entregar/{det}', data={'_csrf': token})
        assert any('ya fue finalizada' in m for m in flashes(client))

    def test_extender_desde_la_pantalla(self, client, sql):
        _, token = iniciar_sesion(client)
        client.post('/punto-renta', json={'articulos': [{'numero_articulo': 'B01', 'minutos': 20}], 'monto_pagado': 100},
                    headers={'X-CSRF-Token': token})
        det = sql("SELECT id FROM renta_detalles")[0]['id']
        client.post(f'/renta-activa/extender/{det}', data={'_csrf': token, 'minutos_extra': '15', 'monto_pagado': '50'})
        assert any('Cobrado: $30.00' in m for m in flashes(client))
        assert sql("SELECT tiempo_rentado_minutos AS m FROM renta_detalles")[0]['m'] == 35

    def test_formularios_de_configuracion(self, client, sql):
        _, token = iniciar_sesion(client)
        post = lambda **d: client.post('/configuraciones', data={'_csrf': token, **d})

        post(accion='crear_categoria', nombre='Patines', costo_minuto='1.5')
        post(accion='registrar_articulo', numero_articulo='P01', categoria_id='3')
        post(accion='registrar_articulo', numero_articulo='P02', categoria_id='3', aplica_bateria='on', bateria_minutos='90')
        post(accion='crear_categoria', nombre='Patines', costo_minuto='abc')
        assert any('Revisa los datos' in m for m in flashes(client))

        post(accion='cambiar_estado', articulo_id='1', nuevo_estado='FUERA_DE_SERVICIO')
        post(accion='crear_usuario', nombre_usuario='cajero2', correo='c2@x.com', rol='AUXILIAR', contrasena='Cajero123')
        post(accion='editar_articulo', articulo_id='2', categoria_id='2', estado='DISPONIBLE', aplica_bateria='on', bateria_minutos='60')

        arts = {a['numero_articulo']: a for a in sql("SELECT * FROM articulos")}
        assert arts['P01']['aplica_bateria'] == 0
        assert arts['P02']['minutos_bateria_restante'] == 90
        assert arts['B01']['estado'] == 'FUERA_DE_SERVICIO'
        assert arts['B02']['categoria_id'] == 2 and arts['B02']['minutos_bateria_restante'] == 60
        assert sql("SELECT COUNT(*) AS n FROM usuarios WHERE nombre_usuario = 'cajero2'")[0]['n'] == 1

    def test_recargar_desde_guardados(self, client, sql):
        _, token = iniciar_sesion(client, 'aux', CLAVE_AUX)
        client.post('/guardados/recargar/4', data={'_csrf': token, 'minutos_bateria': '110'})
        assert sql("SELECT estado FROM articulos WHERE id = 4")[0]['estado'] == 'DISPONIBLE'

    def test_cambiar_contrasena_desde_el_menu(self, client):
        _, token = iniciar_sesion(client)
        client.post('/cuenta/contrasena', data={'_csrf': token, 'actual': 'Admin123', 'nueva': 'Otra1234', 'confirmar': 'Otra1234'})
        assert 'Contraseña actualizada.' in flashes(client)


class TestPublicacion:
    """Lo necesario para exponer el servidor a internet."""

    def test_bloquea_tras_intentos_fallidos(self, client):
        for _ in range(5):
            resp, _ = iniciar_sesion(client, 'admin', 'mala')
            assert resp.status_code == 200
        resp, _ = iniciar_sesion(client, 'admin', 'Admin123')   # ni con la clave correcta
        assert resp.status_code == 429
        assert 'Demasiados intentos' in resp.get_data(as_text=True)

    def test_login_correcto_reinicia_el_contador(self, client):
        for _ in range(4):
            iniciar_sesion(client, 'admin', 'mala')
        resp, _ = iniciar_sesion(client)
        assert resp.status_code == 302
        client.get('/logout')
        for _ in range(4):
            resp, _ = iniciar_sesion(client, 'admin', 'mala')
        assert resp.status_code == 200

    def test_limite_de_restablecer(self, client):
        client.get('/')
        with client.session_transaction() as s:
            token = s['_csrf']
        for _ in range(4):
            client.post('/restablecer', data={'usuario': 'admin', 'correo': 'x@x.com', '_csrf': token})
        assert any('varias solicitudes' in m for m in flashes(client))

    def test_cabeceras_de_seguridad_y_manifest(self, client):
        resp = client.get('/')
        assert resp.headers['X-Frame-Options'] == 'DENY'
        assert resp.headers['X-Content-Type-Options'] == 'nosniff'
        html = resp.get_data(as_text=True)
        assert 'rel="manifest"' in html and 'apple-touch-icon' in html

        m = client.get('/manifest.webmanifest')
        assert m.status_code == 200
        assert m.mimetype == 'application/manifest+json'
        assert m.get_json()['display'] == 'standalone'
        for icono in m.get_json()['icons']:
            assert client.get(icono['src']).status_code == 200

    def test_detras_de_proxy_usa_ip_real_y_https(self, sql):
        from app import create_app
        from conftest import CFG
        app = create_app({'DB': CFG, 'MAIL': {}, 'SECRET_KEY': 'x', 'DETRAS_DE_PROXY': True})
        c = app.test_client()
        cab = {'X-Forwarded-For': '203.0.113.7', 'X-Forwarded-Proto': 'https'}
        resp = c.get('/', headers=cab)
        assert 'Strict-Transport-Security' in resp.headers
        # El bloqueo se aplica a la IP del cliente, no a la del proxy
        with c.session_transaction() as s:
            token = s['_csrf']
        for _ in range(5):
            c.post('/', data={'usuario': f'u{_}', 'contrasena': 'x', '_csrf': token}, headers=cab)
        assert c.post('/', data={'usuario': 'otro', 'contrasena': 'x', '_csrf': token}, headers=cab).status_code == 429
        otra = {'X-Forwarded-For': '198.51.100.9', 'X-Forwarded-Proto': 'https'}
        assert c.post('/', data={'usuario': 'otro2', 'contrasena': 'x', '_csrf': token}, headers=otra).status_code == 200

    def test_proxy_sin_ip_real_no_bloquea_a_todos(self, client):
        # Peticiones que llegan desde 127.0.0.1 (proxy local sin X-Forwarded-For)
        for i in range(6):
            iniciar_sesion(client, f'falso{i}', 'x')
        resp, _ = iniciar_sesion(client)
        assert resp.status_code == 302
