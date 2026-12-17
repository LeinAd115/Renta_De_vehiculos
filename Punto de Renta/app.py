import functools
import secrets
from datetime import date, datetime

import mysql.connector
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from database import DatabaseConnection
from auth_guard import AuthGuard
from auth_service import AuthService
from punto_renta_service import PuntoRentaService
from renta_activa_service import RentaActivaService
from configuracion_service import ConfiguracionService
from corte_service import CorteService
from limitador import LimitadorIntentos


def mensaje_error(e: Exception) -> str:
    """Texto legible para el usuario; los errores SIGNAL de los procedimientos traen su propio mensaje."""
    if isinstance(e, mysql.connector.Error):
        if e.sqlstate == '45000':
            return e.msg
        return "Error de base de datos. Verifica que MySQL esté encendido e inténtalo de nuevo."
    return str(e)


def create_app(config_overrides: dict = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config['DB'] = dict(Config.DB)
    app.config['MAIL'] = dict(Config.MAIL)
    if config_overrides:
        app.config.update(config_overrides)

    if app.config['DETRAS_DE_PROXY']:

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    ventana_login = app.config['LOGIN_BLOQUEO_MINUTOS'] * 60
    limitador_login = LimitadorIntentos(app.config['LOGIN_INTENTOS_MAX'], ventana_login)
    limitador_restablecer = LimitadorIntentos(3, 3600)

    db = DatabaseConnection(**app.config['DB'])
    auth_srv = AuthService(db, app.config['MAIL'])
    renta_srv = PuntoRentaService(db)
    activa_srv = RentaActivaService(db)
    config_srv = ConfiguracionService(db)
    corte_srv = CorteService(db)

    # ── Sesión y seguridad ────────────────────────────────────────────────────

    def sesion_actual() -> dict:
        return {'id': session['usuario_id'], 'rol': session['rol']}

    def csrf_token() -> str:
        if '_csrf' not in session:
            session['_csrf'] = secrets.token_hex(16)
        return session['_csrf']

    app.jinja_env.globals['csrf_token'] = csrf_token

    @app.before_request
    def verificar_csrf():
        if request.method == 'POST' and not app.config.get('TESTING_SIN_CSRF'):
            enviado = request.form.get('_csrf') or request.headers.get('X-CSRF-Token')
            if not enviado or enviado != session.get('_csrf'):
                if request.is_json:
                    return jsonify({'success': False, 'error': 'La sesión expiró. Recarga la página.'}), 400
                flash("La sesión expiró o el formulario ya no es válido. Inténtalo de nuevo.", "warning")
                return redirect(request.referrer or url_for('vista_login'))

    @app.after_request
    def cabeceras_seguridad(resp):
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('X-Frame-Options', 'DENY')
        resp.headers.setdefault('Referrer-Policy', 'same-origin')
        if request.is_secure:
            resp.headers.setdefault('Strict-Transport-Security', 'max-age=31536000')
        return resp

    @app.context_processor
    def datos_comunes():
        return {'ahora': datetime.now()}

    def login_required(modulo_solicitado):
        def decorator(view_func):
            @functools.wraps(view_func)
            def wrapper(*args, **kwargs):
                if 'usuario' not in session:
                    flash("Debes iniciar sesión para acceder.", "warning")
                    return redirect(url_for('vista_login'))
                try:
                    AuthGuard.verificar_acceso(sesion_actual(), modulo_solicitado)
                except PermissionError:
                    flash("Acceso denegado a este módulo para tu rol.", "danger")
                    return redirect(url_for('vista_renta_activa'))
                return view_func(*args, **kwargs)
            return wrapper
        return decorator

    def pagina_inicio():
        if session.get('rol') == 'ADMINISTRADOR':
            return redirect(url_for('vista_punto_renta'))
        return redirect(url_for('vista_renta_activa'))

    # ── Autenticación ─────────────────────────────────────────────────────────

    @app.route('/', methods=['GET', 'POST'])
    def vista_login():
        if request.method == 'GET' and 'usuario' in session:
            return pagina_inicio()

        if request.method == 'POST':
            user = request.form.get('usuario', '').strip()
            pwd = request.form.get('contrasena', '')
            claves = [f"usuario:{user.lower()}"]
            # Si la IP es la del propio servidor (proxy sin X-Forwarded-For) no se usa: bloquearía a todos a la vez
            if request.remote_addr not in ('127.0.0.1', '::1'):
                claves.append(f"ip:{request.remote_addr}")
            datos_usuario = None

            espera = limitador_login.bloqueado(*claves)
            if espera:
                flash(f"Demasiados intentos fallidos. Espera {espera // 60 + 1} min e inténtalo de nuevo.", "danger")
                return render_template('login.html'), 429
            try:
                datos_usuario = auth_srv.login(user, pwd, request.remote_addr)
            except Exception as e:
                flash(mensaje_error(e), "danger")
            else:
                if not datos_usuario:
                    limitador_login.registrar_fallo(*claves)
                    flash("Usuario o contraseña incorrectos.", "danger")

            if datos_usuario:
                limitador_login.reiniciar(*claves)
                session.clear()
                session.permanent = True
                session['usuario_id'] = datos_usuario['id']
                session['usuario'] = datos_usuario['usuario']
                session['rol'] = datos_usuario['rol']
                return pagina_inicio()

        return render_template('login.html')

    @app.route('/restablecer', methods=['POST'])
    def restablecer():
        user = request.form.get('usuario', '').strip()
        correo = request.form.get('correo', '').strip()
        clave_ip = f"ip:{request.remote_addr}"
        if limitador_restablecer.bloqueado(clave_ip):
            flash("Ya hiciste varias solicitudes. Inténtalo más tarde o avisa al administrador.", "danger")
            return redirect(url_for('vista_login'))
        limitador_restablecer.registrar_fallo(clave_ip)
        try:
            auth_srv.restablecer_contrasena(user, correo)
            flash("Te enviamos una contraseña temporal a tu correo registrado.", "info")
        except Exception as e:
            flash(mensaje_error(e) if not isinstance(e, OSError) else
                  "No se pudo enviar el correo. Tu contraseña no cambió; avisa al administrador.", "danger")
        return redirect(url_for('vista_login'))

    @app.route('/manifest.webmanifest')
    def manifest():
        return send_from_directory(app.static_folder, 'manifest.webmanifest', mimetype='application/manifest+json')

    @app.route('/logout')
    def logout():
        session.clear()
        flash("Sesión cerrada.", "info")
        return redirect(url_for('vista_login'))

    @app.route('/cuenta/contrasena', methods=['POST'])
    def cambiar_contrasena():
        if 'usuario' not in session:
            return redirect(url_for('vista_login'))
        nueva = request.form.get('nueva', '')
        if nueva != request.form.get('confirmar', ''):
            flash("La confirmación no coincide con la contraseña nueva.", "danger")
        else:
            try:
                auth_srv.cambiar_contrasena(session['usuario_id'], request.form.get('actual', ''), nueva)
                flash("Contraseña actualizada.", "success")
            except Exception as e:
                flash(mensaje_error(e), "danger")
        return redirect(request.referrer or url_for('vista_login'))

    # ── Punto de renta ────────────────────────────────────────────────────────

    @app.route('/punto-renta', methods=['GET', 'POST'])
    @login_required('PUNTO_RENTA')
    def vista_punto_renta():
        if request.method == 'POST':
            datos = request.get_json(silent=True) or {}
            try:
                res = renta_srv.procesar_renta(sesion_actual(), datos.get('articulos', []), datos.get('monto_pagado', 0))
                return jsonify({'success': True, 'data': res})
            except Exception as e:
                return jsonify({'success': False, 'error': mensaje_error(e)}), 400

        catalogo = renta_srv.listar_disponibles(sesion_actual())
        return render_template('punto_renta.html', catalogo=catalogo)

    # ── Renta activa ──────────────────────────────────────────────────────────

    @app.route('/renta-activa')
    @login_required('RENTA_ACTIVA')
    def vista_renta_activa():
        articulos_rentados = activa_srv.listar_rentas_activas(sesion_actual())
        return render_template('renta_activa.html', rentas=articulos_rentados)

    def accion_renta(funcion, *args):
        try:
            return funcion(sesion_actual(), *args)
        except Exception as e:
            flash(mensaje_error(e), "danger")
            return None

    @app.route('/renta-activa/pausar/<int:detalle_id>', methods=['POST'])
    @login_required('RENTA_ACTIVA')
    def pausar(detalle_id):
        accion_renta(activa_srv.pausar, detalle_id)
        return redirect(url_for('vista_renta_activa'))

    @app.route('/renta-activa/reanudar/<int:detalle_id>', methods=['POST'])
    @login_required('RENTA_ACTIVA')
    def reanudar(detalle_id):
        accion_renta(activa_srv.reanudar, detalle_id)
        return redirect(url_for('vista_renta_activa'))

    @app.route('/renta-activa/entregar/<int:detalle_id>', methods=['POST'])
    @login_required('RENTA_ACTIVA')
    def entregar(detalle_id):
        resultado = accion_renta(activa_srv.entregar, detalle_id)
        if resultado:
            if float(resultado.get('cobro_extra') or 0) > 0:
                flash(f"Artículo entregado con {resultado['minutos_retraso']} min de retraso. "
                      f"Cobra un extra de ${float(resultado['cobro_extra']):.2f}.", "warning")
            else:
                flash("Artículo entregado a tiempo.", "success")
            if resultado.get('estado_articulo') == 'GUARDADO':
                flash("El artículo no tiene batería suficiente: se movió a Guardados para cargarlo.", "info")
        return redirect(url_for('vista_renta_activa'))

    @app.route('/renta-activa/extender/<int:detalle_id>', methods=['POST'])
    @login_required('PUNTO_RENTA')
    def extender(detalle_id):
        try:
            minutos = int(request.form.get('minutos_extra', 0))
            monto = float(request.form.get('monto_pagado', 0))
        except ValueError:
            flash("Indica minutos y monto válidos.", "danger")
            return redirect(url_for('vista_renta_activa'))
        resultado = accion_renta(activa_srv.extender_tiempo, detalle_id, minutos, monto)
        if resultado:
            flash(f"Se agregaron {minutos} min. Cobrado: ${float(resultado['cargo']):.2f} · "
                  f"Cambio: ${float(resultado['cambio']):.2f}", "success")
        return redirect(url_for('vista_renta_activa'))

    # ── Guardados ─────────────────────────────────────────────────────────────

    @app.route('/guardados')
    @login_required('GUARDADOS')
    def vista_guardados():
        articulos_guardados = activa_srv.listar_guardados(sesion_actual())
        return render_template('guardados.html', guardados=articulos_guardados)

    @app.route('/guardados/recargar/<int:articulo_id>', methods=['POST'])
    @login_required('GUARDADOS')
    def recargar(articulo_id):
        try:
            minutos = int(request.form.get('minutos_bateria', 0))
        except ValueError:
            flash("Indica los minutos de batería.", "danger")
            return redirect(url_for('vista_guardados'))
        try:
            activa_srv.recargar_bateria(sesion_actual(), articulo_id, minutos)
            flash("Batería registrada. El artículo vuelve a estar disponible.", "success")
        except Exception as e:
            flash(mensaje_error(e), "danger")
        return redirect(url_for('vista_guardados'))

    # ── Corte de caja ─────────────────────────────────────────────────────────

    @app.route('/corte')
    @login_required('CORTE')
    def vista_corte():
        try:
            dia = date.fromisoformat(request.args.get('fecha', '')) if request.args.get('fecha') else date.today()
        except ValueError:
            dia = date.today()
        resumen = corte_srv.resumen_del_dia(sesion_actual(), dia)
        return render_template('corte.html', r=resumen, hoy=date.today())

    # ── Configuraciones ───────────────────────────────────────────────────────

    def campo(nombre: str, tipo=str):
        """Lee un campo del formulario; si falta o no es del tipo esperado lanza un ValueError legible."""
        try:
            return tipo(request.form[nombre])
        except (KeyError, ValueError):
            raise ValueError("Revisa los datos del formulario.")

    def _bateria_formulario():
        aplica_bat = 'aplica_bateria' in request.form
        bat_min = campo('bateria_minutos', int) if aplica_bat and request.form.get('bateria_minutos') else None
        return aplica_bat, bat_min

    @app.route('/configuraciones', methods=['GET', 'POST'])
    @login_required('CONFIGURACION')
    def vista_configuraciones():
        sesion_dict = sesion_actual()

        if request.method == 'POST':
            accion = request.form.get('accion')
            pestana = request.form.get('pestana', 'articulos')
            try:
                if accion == 'crear_categoria':
                    config_srv.crear_categoria(sesion_dict, campo('nombre'), campo('costo_minuto', float))
                    flash("Categoría creada con éxito.", "success")

                elif accion == 'editar_categoria':
                    config_srv.editar_categoria(sesion_dict, campo('categoria_id', int),
                                                campo('nombre'), campo('costo_minuto', float))
                    flash("Categoría actualizada.", "success")

                elif accion == 'registrar_articulo':
                    aplica_bat, bat_min = _bateria_formulario()
                    config_srv.registrar_articulo(sesion_dict, campo('numero_articulo'), campo('categoria_id', int), aplica_bat, bat_min)
                    flash("Artículo registrado exitosamente.", "success")

                elif accion == 'editar_articulo':
                    aplica_bat, bat_min = _bateria_formulario()
                    config_srv.editar_articulo(sesion_dict, campo('articulo_id', int), campo('categoria_id', int),
                                               aplica_bat, bat_min, campo('estado'))
                    flash("Artículo actualizado correctamente.", "success")

                elif accion == 'cambiar_estado':
                    nuevo_estado = campo('nuevo_estado')
                    config_srv.cambiar_estado_articulo(sesion_dict, campo('articulo_id', int), nuevo_estado)
                    flash(f"Estado del artículo cambiado a {nuevo_estado.replace('_', ' ')}.", "info")

                elif accion == 'crear_usuario':
                    config_srv.crear_usuario(sesion_dict, campo('nombre_usuario'), campo('correo'),
                                             campo('rol'), campo('contrasena'))
                    flash("Usuario creado.", "success")

                elif accion == 'cambiar_activo_usuario':
                    activo = campo('activo') == '1'
                    config_srv.cambiar_activo_usuario(sesion_dict, campo('usuario_id', int), activo)
                    flash("Usuario activado." if activo else "Usuario desactivado.", "info")

                else:
                    raise ValueError("Acción no válida.")

            except Exception as e:
                flash(mensaje_error(e), "danger")

            return redirect(url_for('vista_configuraciones', pestana=pestana))

        return render_template('configuraciones.html',
                               articulos=config_srv.listar_articulos_completos(sesion_dict),
                               categorias=config_srv.listar_categorias(sesion_dict),
                               usuarios=config_srv.listar_usuarios(sesion_dict),
                               historial=config_srv.historial_bateria(sesion_dict),
                               pestana=request.args.get('pestana', 'articulos'))

    @app.errorhandler(mysql.connector.Error)
    def error_bd(e):
        app.logger.exception(e)
        return render_template('error.html', mensaje=mensaje_error(e)), 500

    return app


app = create_app()

if __name__ == '__main__':
    app.run(debug=app.config['DEBUG'], port=5000)
