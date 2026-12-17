import re
import bcrypt
import secrets
import smtplib
import string
from email.message import EmailMessage
from database import DatabaseConnection


def validar_complejidad(contrasena: str):
    """Mínimo 8 caracteres, al menos 1 mayúscula y 1 número. Lanza ValueError si no cumple."""
    if len(contrasena) < 8:
        raise ValueError('La contraseña debe tener al menos 8 caracteres.')
    if not re.search(r'[A-Z]', contrasena):
        raise ValueError('La contraseña debe tener al menos una mayúscula.')
    if not re.search(r'\d', contrasena):
        raise ValueError('La contraseña debe tener al menos un número.')


def hashear(contrasena: str) -> str:
    return bcrypt.hashpw(contrasena.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def generar_contrasena_temporal() -> str:
    """10 caracteres que siempre cumplen la política (mayúscula + número)."""
    caracteres = [secrets.choice(string.ascii_uppercase), secrets.choice(string.digits)]
    caracteres += [secrets.choice(string.ascii_letters + string.digits) for _ in range(8)]
    secrets.SystemRandom().shuffle(caracteres)
    return ''.join(caracteres)


class AuthService:
    def __init__(self, db: DatabaseConnection, mail_config: dict = None):
        self.db = db
        self.mail = mail_config or {}

    def login(self, nombre_usuario: str, contrasena: str, ip: str = None) -> dict:
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.callproc('sp_autenticar_usuario', (nombre_usuario, ip))
                user_record = None
                for result in cursor.stored_results():
                    user_record = result.fetchone()

                es_valido = False
                user_data = None

                if user_record and bcrypt.checkpw(contrasena.encode('utf-8'), user_record['contrasena_hash'].encode('utf-8')):
                    es_valido = True
                    user_data = {
                        'id': user_record['id'],
                        'usuario': user_record['nombre_usuario'],
                        'rol': user_record['rol'],
                        'correo': user_record['correo']
                    }

                cursor.callproc('sp_registrar_auditoria_login', (nombre_usuario, es_valido, ip))
                conn.commit()

                return user_data
            finally:
                cursor.close()

    def restablecer_contrasena(self, nombre_usuario: str, correo: str) -> dict:
        """Genera una contraseña temporal y la envía por correo. Solo procede si el
        usuario y el correo registrado coinciden; si el correo no se puede enviar,
        la contraseña anterior se conserva."""
        nueva_clave = generar_contrasena_temporal()

        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.callproc('sp_restablecer_contrasena', (nombre_usuario, correo, hashear(nueva_clave)))
                correo_destino = None
                for result in cursor.stored_results():
                    row = result.fetchone()
                    if row:
                        correo_destino = row['correo']

                if not correo_destino:
                    conn.rollback()
                    raise ValueError("El usuario y el correo no coinciden con ninguna cuenta activa.")

                self._enviar_correo(correo_destino, nombre_usuario, nueva_clave)
                conn.commit()
                return {"correo": correo_destino, "nueva_clave": nueva_clave}
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()

    def cambiar_contrasena(self, usuario_id: int, actual: str, nueva: str):
        validar_complejidad(nueva)
        with self.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("SELECT contrasena_hash FROM usuarios WHERE id = %s", (usuario_id,))
                row = cursor.fetchone()
                if not row or not bcrypt.checkpw(actual.encode('utf-8'), row['contrasena_hash'].encode('utf-8')):
                    raise ValueError("La contraseña actual es incorrecta.")
                cursor.execute("UPDATE usuarios SET contrasena_hash = %s WHERE id = %s", (hashear(nueva), usuario_id))
                conn.commit()
            finally:
                cursor.close()

    def _enviar_correo(self, correo: str, nombre_usuario: str, clave: str):
        if not self.mail.get('username'):
            print(f"[Correo no configurado] Nueva contraseña para '{nombre_usuario}' ({correo}): {clave}")
            return

        msg = EmailMessage()
        msg['Subject'] = 'Recuperación de contraseña - Punto de Renta'
        msg['From'] = self.mail['sender']
        msg['To'] = correo
        msg.set_content(
            f"Hola {nombre_usuario},\n\n"
            f"Tu contraseña temporal es: {clave}\n\n"
            f"Por seguridad, cámbiala desde el menú de tu usuario al iniciar sesión."
        )
        with smtplib.SMTP(self.mail['server'], self.mail['port'], timeout=15) as smtp:
            smtp.starttls()
            smtp.login(self.mail['username'], self.mail['password'])
            smtp.send_message(msg)
