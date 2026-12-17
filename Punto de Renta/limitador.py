import threading
import time
from collections import defaultdict, deque


class LimitadorIntentos:
    """Cuenta intentos fallidos por clave (IP, usuario…) dentro de una ventana de tiempo.
    Vive en memoria: se reinicia junto con el servidor, suficiente para frenar ataques de fuerza bruta."""

    def __init__(self, maximo: int, ventana_segundos: int, reloj=time.monotonic):
        self.maximo = maximo
        self.ventana = ventana_segundos
        self.reloj = reloj
        self._intentos = defaultdict(deque)
        self._lock = threading.Lock()

    def _limpiar(self, clave):
        limite = self.reloj() - self.ventana
        cola = self._intentos[clave]
        while cola and cola[0] < limite:
            cola.popleft()
        return cola

    def bloqueado(self, *claves) -> int:
        """Segundos que faltan para desbloquear (0 si ninguna clave está bloqueada)."""
        with self._lock:
            espera = 0
            for clave in claves:
                cola = self._limpiar(clave)
                if len(cola) >= self.maximo:
                    espera = max(espera, int(cola[0] + self.ventana - self.reloj()) + 1)
            return espera

    def registrar_fallo(self, *claves):
        with self._lock:
            for clave in claves:
                self._limpiar(clave).append(self.reloj())

    def reiniciar(self, *claves):
        with self._lock:
            for clave in claves:
                self._intentos.pop(clave, None)
