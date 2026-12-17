# Punto de Renta

Sistema web para rentar vehículos por minuto (bicicletas, scooters, carritos…): venta en caja, tiempos en vivo, control de batería y corte de caja.

Hecho con **Flask + MySQL**. Todo el código está en la carpeta [`Punto de Renta/`](Punto%20de%20Renta/).

## Módulos

| Módulo | Qué hace | Roles |
|---|---|---|
| **Nueva renta** | Catálogo de vehículos disponibles, ticket con tiempo por vehículo, cobro con cálculo de cambio y comprobante imprimible. | Administrador |
| **Rentas activas** | Cuenta regresiva en vivo por vehículo, pausar/reanudar, agregar tiempo (con cobro) y entregar (calcula el cobro por retraso). | Administrador, Auxiliar |
| **Guardados** | Vehículos apartados por batería baja; se registra la carga y vuelven a estar disponibles. | Administrador, Auxiliar |
| **Corte de caja** | Total cobrado del día, ventas por categoría, movimientos y cargos por retraso. | Administrador |
| **Configuración** | Artículos, categorías con su tarifa por minuto y usuarios. | Administrador |

Reglas principales:
- Cada renta incluye **3 minutos de tolerancia**; después se cobra cada minuto excedido con la tarifa de la categoría.
- El tiempo en pausa no cuenta.
- Al entregar un vehículo eléctrico con menos batería que su mínimo (20 min por defecto), pasa a **Guardados**.

## Instalación

Requisitos: Python 3.10 o superior y MySQL 8 o superior.

```bash
cd "Punto de Renta"

# 1. Librerías
py -m pip install -r requirements.txt

# 2. Configuración: copia el ejemplo y pon tu contraseña de MySQL
copy .env.example .env      # en Linux/Mac: cp .env.example .env

# 3. Base de datos (crea la base "amistoso", tablas, procedimientos y triggers)
py database/aplicar_esquema.py
py database/crear_usuarios_bd.py      # usuarios y roles de MySQL (la app usa pr_app, no root)

# 4. Primer usuario administrador
py crear_usuario.py

# 5. Arrancar (modo desarrollo)
py app.py
```

Abre http://127.0.0.1:5000 en el navegador.

### Usarlo como servidor (celulares, internet)

Para dejarlo encendido y que entren varias personas, usa el servidor de producción: doble clic en **`iniciar_servidor.bat`** (o `py servidor.py`). Atiende en el puerto 8080 y muestra la dirección para los celulares de tu Wi-Fi.

Para publicarlo en internet con una dirección fija y HTTPS, sigue **[PUBLICAR.md](Punto%20de%20Renta/PUBLICAR.md)**. Ahí también se explica por qué DuckDNS no funciona con Starlink.

La página es responsiva y se puede instalar como app en Android e iPhone.

### Base de datos: usuarios, roles y permisos

La aplicación se conecta con `pr_app` (privilegios mínimos). Los roles están definidos en [`database/usuarios_roles.sql`](Punto%20de%20Renta/database/usuarios_roles.sql):

| Usuario | Rol | Uso |
|---|---|---|
| `pr_app` | `rol_aplicacion` | La app web: SELECT/INSERT/UPDATE/EXECUTE, sin DELETE ni DDL |
| `pr_reportes` | `rol_reportes` | Solo lectura, sin ver contraseñas (privilegio por columna) |
| `pr_respaldo` | `rol_respaldo` | Respaldos (`py database/respaldar.py`) |
| `pr_dba` | `rol_dba` | Administración de la base `amistoso` |

Comprobación en vivo: `py database/comprobar_permisos.py`, que genera `database/evidencia_permisos.md`. Para presentar el avance, sigue [DEMOSTRACION.md](Punto%20de%20Renta/DEMOSTRACION.md).

### Configuración (`.env`)

| Variable | Para qué sirve |
|---|---|
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | Conexión de la app a MySQL (`pr_app`) |
| `DB_ADMIN_USER`, `DB_ADMIN_PASSWORD` | Cuenta administrativa: esquema, usuarios y pruebas. La app no la usa |
| `DB_REPORTES_PASSWORD`, `DB_RESPALDO_PASSWORD`, `DB_DBA_PASSWORD` | Contraseñas de los demás usuarios de MySQL |
| `SECRET_KEY` | Firma de las sesiones; usa una cadena larga y aleatoria |
| `FLASK_DEBUG` | `1` para desarrollo, `0` en producción |
| `MAIL_*` | Cuenta SMTP para enviar las contraseñas restablecidas. Si `MAIL_USERNAME` está vacío, la contraseña se imprime en la consola del servidor |
| `SESSION_MINUTES` | Minutos de inactividad antes de cerrar la sesión |
| `DB_TEST_NAME` | Base temporal que usan las pruebas (nunca la real) |

> El archivo `.env` tiene contraseñas: está en `.gitignore` y **no debe subirse a GitHub**.

## Pruebas

```bash
cd "Punto de Renta"
py -m pytest
```

Las pruebas crean una base temporal (`amistoso_test`) desde `database/schema.sql`, la llenan con datos de ejemplo y la borran al terminar. Cubren los servicios (rentas, entregas, retrasos, pausas, extensiones, batería, usuarios, corte) y las pantallas (permisos por rol, CSRF, formularios).

## Estructura

```
Punto de Renta/
├── app.py                    # Rutas de Flask
├── servidor.py               # Servidor de producción (Waitress)
├── iniciar_servidor.bat      # Arranca servidor.py con doble clic
├── limitador.py              # Bloqueo por intentos fallidos
├── PUBLICAR.md               # Guía para publicarlo en internet
├── scripts/                  # Firewall, publicar con Tailscale, inicio automático
├── config.py                 # Lee el archivo .env
├── auth_service.py           # Login, contraseñas, correo
├── punto_renta_service.py    # Venta
├── renta_activa_service.py   # Pausar, reanudar, entregar, extender, guardados
├── configuracion_service.py  # Artículos, categorías, usuarios
├── corte_service.py          # Corte de caja
├── auth_guard.py             # Permisos por rol
├── crear_usuario.py          # Crear usuarios desde la consola
├── database/
│   ├── schema.sql            # Tablas y procedimientos almacenados
│   └── aplicar_esquema.py    # Ejecuta schema.sql
├── templates/                # Pantallas (Jinja + Bootstrap 5)
├── static/css, static/js     # Estilos y lógica de las pantallas
├── tests/                    # Pruebas automáticas (pytest)
└── legacy/                   # Versión anterior (loginpy.py), ya no se usa
```
