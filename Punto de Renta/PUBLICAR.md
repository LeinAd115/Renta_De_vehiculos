# Publicar Punto de Renta en internet desde una laptop

Objetivo: la laptop funciona como servidor y cualquier persona abre la página desde Android, iPhone o una computadora, con una dirección fija y HTTPS (el candado del navegador).

```
 Celular (datos o cualquier Wi-Fi)
        │  https://puntorenta.tuXXXX.ts.net
        ▼
   Tailscale Funnel  ── túnel cifrado ──▶  Laptop: servidor.py (puerto 8080) ──▶ MySQL
```

## ¿Por qué no DuckDNS?

DuckDNS solo le pone un nombre a la **IP pública de tu módem**. Para que funcione, el módem tiene que tener una IP pública propia y hay que abrir puertos en él.

Esta red usa **Starlink**, que en el plan residencial trabaja con **CGNAT**: tu módem comparte la IP pública con otros clientes (por eso en `tracert` aparece `100.64.0.1`). Las conexiones que llegan desde internet se quedan en Starlink y nunca llegan a tu laptop, aunque abras puertos. Starlink no quita el CGNAT en planes residenciales.

DuckDNS sí te serviría con un internet que tenga IP pública (muchos planes de Telmex, Izzi o Totalplay la dan si la pides). Con Starlink, la opción que funciona es un **túnel**: la laptop abre una conexión hacia afuera y el servicio del túnel le reenvía las visitas. Usamos **Tailscale Funnel** porque:

- es gratis;
- da una dirección **fija** (no cambia al reiniciar);
- incluye HTTPS automático;
- no hay que configurar el módem.

---

## Paso 0 · Probar en tu Wi-Fi (5 minutos)

1. Ejecuta **`scripts\abrir_red_local.bat`** (una sola vez; pide permiso de administrador). Marca tu Wi-Fi como red privada y abre el puerto 8080 solo en redes privadas.
2. Abre **`iniciar_servidor.bat`**. La ventana muestra algo como:
   ```
   Celulares en tu Wi-Fi:   http://192.168.1.248:8080
   ```
3. En un celular conectado **al mismo Wi-Fi**, abre esa dirección.

## Paso 1 · Instalar Tailscale (una sola vez)

1. Descarga e instala Tailscale para Windows: https://tailscale.com/download/windows
2. Al terminar, inicia sesión (con Google, Microsoft o GitHub). Es tu cuenta de administrador del túnel; las personas que entren a la página **no** necesitan Tailscale.
3. Opcional, para que la dirección sea más bonita: en https://login.tailscale.com/admin/machines abre los tres puntos de tu laptop › **Edit machine name** y ponle `puntorenta`.

## Paso 2 · Configurar el `.env`

Abre el archivo `.env` y cambia:

```
DETRAS_DE_PROXY=1
```

Así la app toma la IP real de cada visitante, que hace falta para bloquear a quien intente adivinar contraseñas.

## Paso 3 · Publicar

1. Abre **`iniciar_servidor.bat`** y déjalo abierto.
2. Ejecuta **`scripts\publicar_internet.bat`**.
   - La primera vez, Tailscale muestra un enlace para **activar Funnel y los certificados HTTPS** en tu cuenta. Ábrelo, acepta y vuelve a ejecutar el `.bat`.
3. Te muestra la dirección pública, por ejemplo:
   ```
   https://puntorenta.tail1a2b3c.ts.net
   ```
   Esa es la dirección para cualquier celular, con datos móviles o cualquier Wi-Fi.

La publicación queda guardada: aunque reinicies la laptop, basta con que el servidor esté encendido. Para quitarla: `tailscale funnel --https=443 off`.

## Paso 4 · Instalar la página como app en el celular

- **Android (Chrome):** abre la dirección › menú ⋮ › **Instalar app** (o *Agregar a la pantalla principal*).
- **iPhone (Safari):** abre la dirección › botón **Compartir** › **Agregar a inicio**.

Queda un ícono en la pantalla principal y se abre a pantalla completa, sin barra del navegador. En el celular la navegación está abajo, como en una app.

## Paso 5 · Dejarlo siempre encendido

- Ejecuta **`scripts\inicio_automatico.bat`**: el servidor arranca solo al iniciar sesión en Windows y la laptop deja de suspenderse mientras esté conectada a la corriente.
- Si vas a cerrar la tapa: *Panel de control › Opciones de energía › Elegir el comportamiento del cierre de la tapa › Conectado: **No hacer nada***.
- MySQL ya arranca solo con Windows (servicio `MySQL267`, inicio automático).
- La página solo funciona mientras la laptop esté **encendida, con internet y con el servidor abierto**.

---

## Seguridad (la página queda abierta a todo internet)

Ya incluido en la app:

- HTTPS de punta a punta con Tailscale.
- Bloqueo de 15 minutos tras 5 contraseñas incorrectas (por usuario y por IP).
- Límite de solicitudes de "olvidé mi contraseña".
- Protección CSRF en todos los formularios y cabeceras de seguridad.
- Sesión que se cierra tras 30 minutos sin uso.
- Servidor de producción (Waitress) con `FLASK_DEBUG=0`.

Lo que te toca a ti:

1. Usa contraseñas fuertes. Crea una cuenta **Auxiliar** para cada empleado; no compartas la de administrador.
2. Cambia la contraseña de aplicación de Gmail que estuvo escrita en el código viejo y ponla en `MAIL_PASSWORD` del `.env`.
3. No compartas el archivo `.env`.

## ¿Y si quiero un dominio propio (por ejemplo `puntorenta.com`)?

Con Starlink la alternativa es **Cloudflare Tunnel** con un dominio comprado (aprox. 200 MXN al año). Funciona igual que Tailscale Funnel, pero con tu propio nombre. DuckDNS no sirve aquí porque sus subdominios no pueden apuntar a un túnel.

## Problemas comunes

| Síntoma | Solución |
|---|---|
| El celular en el Wi-Fi no abre la página | Ejecuta `scripts\abrir_red_local.bat` y revisa que el celular esté en el mismo Wi-Fi |
| `publicar_internet.bat` dice que Funnel no está activado | Abre el enlace que muestra, actívalo en tu cuenta y vuelve a ejecutarlo |
| La página `.ts.net` no carga | ¿Está abierto `iniciar_servidor.bat`? ¿La laptop tiene internet? |
| "Error de base de datos" | El servicio de MySQL está apagado: `services.msc` › MySQL267 › Iniciar |
| "Demasiados intentos fallidos" | Espera 15 minutos o reinicia el servidor |
