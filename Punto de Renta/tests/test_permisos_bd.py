"""Administración de base de datos: usuarios, roles, privilegios y conectividad."""
import mysql.connector
import pytest

from conftest import CFG, CLAVES_BD, NOMBRE_BD, SUFIJO, CFG_ADMIN
from comprobar_permisos import comprobar


def test_todas_las_comprobaciones_de_permisos(capsys):
    r = comprobar(NOMBRE_BD, CLAVES_BD, SUFIJO, cfg_admin=CFG_ADMIN)
    malas = [f for f in r['filas'] if f[2] != f[3]]
    assert not malas, malas
    assert r['total'] >= 30


def test_la_app_no_usa_root():
    from config import Config
    assert Config.DB['user'] != 'root', "La aplicación debe conectarse con un usuario de privilegios mínimos"


def test_roles_activos_al_conectarse():
    conn = mysql.connector.connect(**CFG)
    cur = conn.cursor()
    cur.execute("SELECT CURRENT_USER(), CURRENT_ROLE()")
    usuario, rol = cur.fetchone()
    conn.close()
    assert usuario.startswith('pr_app' + SUFIJO)
    assert 'rol_aplicacion' + SUFIJO in rol


def test_contrasena_incorrecta_rechazada():
    with pytest.raises(mysql.connector.Error) as e:
        mysql.connector.connect(**{**CFG, 'password': 'incorrecta'})
    assert e.value.errno == 1045


def test_la_app_funciona_con_privilegios_minimos(client):
    """Flujo completo de la app web conectada como pr_app_test (no root)."""
    from conftest import iniciar_sesion
    _, token = iniciar_sesion(client)
    resp = client.post('/punto-renta', json={'articulos': [{'numero_articulo': 'S01', 'minutos': 20}], 'monto_pagado': 100},
                       headers={'X-CSRF-Token': token})
    assert resp.get_json()['success']
    for ruta in ('/renta-activa', '/corte', '/configuraciones'):
        assert client.get(ruta).status_code == 200
