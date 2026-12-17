"""Arranca Punto de Renta en modo producción con Waitress.

A diferencia de `py app.py` (servidor de desarrollo de Flask), Waitress atiende
varias personas a la vez y es seguro para dejarlo encendido.

Uso:
    py servidor.py
"""
import socket
import logging

from waitress import serve

from app import app
from config import Config


def ip_local() -> str:
    """IP de la laptop dentro de la red Wi-Fi (la que usan los celulares conectados a la misma red)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))
        return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        s.close()


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    puerto = Config.SERVER_PORT
    print("=" * 60)
    print(" Punto de Renta - servidor encendido")
    print(f"   En esta laptop:          http://localhost:{puerto}")
    if Config.SERVER_HOST == '0.0.0.0':
        print(f"   Celulares en tu Wi-Fi:   http://{ip_local()}:{puerto}")
    print(" Cierra esta ventana o presiona Ctrl+C para apagarlo.")
    print("=" * 60)
    serve(app, host=Config.SERVER_HOST, port=puerto, threads=8, ident='PuntoRenta')
