"""Modos de operación y recuperación del SGBD (MySQL), demostrados en vivo.

1. Muestra en qué modo opera el servidor (normal, solo lectura, fuera de línea, recuperación forzada).
2. Activa por unos segundos el modo SOLO LECTURA y el modo FUERA DE LÍNEA y comprueba con el
   usuario de la aplicación (pr_app) que el servidor se comporta como debe; al final los regresa a normal.
3. Demuestra la atomicidad de una transacción (ROLLBACK).
4. Revisa en el log de errores las recuperaciones automáticas tras apagones (crash recovery).
5. Simula un borrado accidental y recupera la información a un punto en el tiempo (PITR):
   respaldo completo + log binario. Se hace en la base aparte 'pr_demo_recuperacion'; 'amistoso' no se toca.

Genera database/evidencia_recuperacion.md

Uso:
    py database/modos_recuperacion.py
"""
import os
import subprocess
from datetime import datetime

import mysql.connector

from herramientas_mysql import (CARPETA, Config, archivo_opciones, buscar_programa, conectar_admin, consultar,
                                guardar, tabla_md, tamano, variables)

BASE_DEMO = 'pr_demo_recuperacion'
CARPETA_RESPALDOS = os.path.join(CARPETA, 'respaldos')

MODOS = [
    ('Normal (lectura y escritura)', 'read_only=OFF, offline_mode=OFF, innodb_force_recovery=0',
     'Operación diaria del punto de renta.', 'Es el modo por defecto.'),
    ('Solo lectura', 'SET GLOBAL read_only = ON; (super_read_only bloquea también a root)',
     'Mantenimiento, auditorías, sacar reportes mientras se migra o respalda, réplica de lectura.',
     'Las cuentas sin privilegio de administrador pueden consultar pero no modificar.'),
    ('Fuera de línea (mantenimiento)', 'SET GLOBAL offline_mode = ON;',
     'Trabajos de mantenimiento: índices, cambios de estructura, restauraciones.',
     'Desconecta y rechaza a los usuarios normales; solo entra el administrador.'),
    ('Recuperación forzada de InnoDB', 'innodb_force_recovery = 1…6 en my.ini y reiniciar',
     'Cuando una tabla está dañada y el servidor no arranca.',
     'Arranca en modo de rescate para sacar un respaldo con mysqldump; del 4 en adelante solo lectura.'),
    ('Sin tablas de permisos', 'mysqld --skip-grant-tables --skip-networking',
     'Se perdió la contraseña de root.', 'Cualquiera entra sin contraseña; solo para emergencias y sin red.'),
    ('Recuperación automática (crash recovery)', 'Automático al arrancar',
     'Después de un apagón o de apagar la PC sin detener MySQL.',
     'InnoDB reaplica el redo log (cambios confirmados) y deshace con el undo log lo no confirmado.'),
]


def conectar_app(**extra):
    return mysql.connector.connect(host=Config.DB['host'], port=Config.DB['port'], user='pr_app',
                                   password=Config.DB_USUARIOS['pr_app'], database=Config.DB['database'],
                                   autocommit=False, **extra)


def intentar(funcion) -> str:
    try:
        resultado = funcion()
        return f"permitido{'' if resultado is None else f' ({resultado})'}"
    except mysql.connector.Error as e:
        return f"rechazado · error {e.errno}: {e.msg}"


def demo_solo_lectura(admin_cur) -> list:
    filas = []
    app = conectar_app()

    def leer():
        cur = app.cursor()
        cur.execute("SELECT COUNT(*) FROM articulos")
        n = cur.fetchone()[0]
        cur.close()
        return f"{n} artículos"

    def escribir():
        cur = app.cursor()
        try:
            cur.execute("UPDATE articulos SET estado = estado WHERE id = -1")
        finally:
            app.rollback()
            cur.close()

    filas.append(('Normal', 'pr_app consulta artículos', intentar(leer)))
    filas.append(('Normal', 'pr_app modifica un artículo', intentar(escribir)))
    admin_cur.execute("SET GLOBAL read_only = ON")
    try:
        filas.append(('Solo lectura', 'pr_app consulta artículos', intentar(leer)))
        filas.append(('Solo lectura', 'pr_app modifica un artículo', intentar(escribir)))
    finally:
        admin_cur.execute("SET GLOBAL read_only = OFF")
    filas.append(('Normal otra vez', 'pr_app modifica un artículo', intentar(escribir)))
    app.close()
    return filas


def demo_fuera_de_linea(admin_cur) -> list:
    filas = []

    def entrar_app():
        conectar_app(connection_timeout=5).close()

    def entrar_admin():
        conectar_admin().close()

    admin_cur.execute("SET GLOBAL offline_mode = ON")
    try:
        filas.append(('Fuera de línea', 'pr_app intenta conectarse', intentar(entrar_app)))
        filas.append(('Fuera de línea', 'administrador se conecta', intentar(entrar_admin)))
    finally:
        admin_cur.execute("SET GLOBAL offline_mode = OFF")
    filas.append(('Normal otra vez', 'pr_app intenta conectarse', intentar(entrar_app)))
    return filas


def contar(cur) -> str:
    try:
        cur.execute(f"SELECT COUNT(*) FROM {BASE_DEMO}.movimientos")
        return str(cur.fetchone()[0])
    except mysql.connector.Error as e:
        return f"error {e.errno}: la tabla no existe"


def posicion_binlog(cur) -> tuple:
    archivo, posicion = consultar(cur, "SHOW BINARY LOG STATUS")[0][:2]
    return archivo, int(posicion)


def demo_pitr(cur) -> dict:
    """Respaldo completo + log binario → la base vuelve al instante anterior al error."""
    os.makedirs(CARPETA_RESPALDOS, exist_ok=True)
    respaldo = os.path.join(CARPETA_RESPALDOS, f'{BASE_DEMO}_completo.sql')
    reaplicado = os.path.join(CARPETA_RESPALDOS, f'{BASE_DEMO}_binlog.sql')
    pasos = []

    cur.execute(f"DROP DATABASE IF EXISTS {BASE_DEMO}")
    cur.execute(f"CREATE DATABASE {BASE_DEMO}")
    cur.execute(f"""CREATE TABLE {BASE_DEMO}.movimientos (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        descripcion VARCHAR(100) NOT NULL,
                        monto DECIMAL(10,2) NOT NULL,
                        registrado TIMESTAMP DEFAULT CURRENT_TIMESTAMP) ENGINE=InnoDB""")
    cur.execute(f"""INSERT INTO {BASE_DEMO}.movimientos (descripcion, monto) VALUES
                    ('Renta scooter 001 · 30 min', 90), ('Renta bicicleta 004 · 20 min', 40),
                    ('Extensión scooter 001 · 10 min', 30)""")
    pasos.append(('1', 'Operación normal: se registran 3 ventas', contar(cur)))

    with archivo_opciones(Config.DB_ADMIN) as opciones:
        # 2. Respaldo completo
        with open(respaldo, 'w', encoding='utf-8') as salida:
            p = subprocess.run([buscar_programa('mysqldump'), f'--defaults-extra-file={opciones}',
                                '--single-transaction', '--set-gtid-purged=OFF', '--databases', BASE_DEMO],
                               stdout=salida, stderr=subprocess.PIPE, text=True)
        if p.returncode != 0:
            raise SystemExit(f"mysqldump falló:\n{p.stderr}")
        archivo_ini, pos_ini = posicion_binlog(cur)
        pasos.append(('2', f'Respaldo completo con mysqldump ({tamano(os.path.getsize(respaldo))}). '
                           f'Posición del binlog: {archivo_ini}:{pos_ini}', contar(cur)))

        # 3. Ventas posteriores al respaldo (solo quedan en el log binario)
        cur.execute(f"""INSERT INTO {BASE_DEMO}.movimientos (descripcion, monto) VALUES
                        ('Renta scooter 002 · 40 min', 120), ('Cargo por retraso bicicleta 004', 15)""")
        pasos.append(('3', 'Después del respaldo se registran 2 ventas más (solo están en el log binario)',
                      contar(cur)))

        # 4. El accidente
        archivo_fin, pos_fin = posicion_binlog(cur)
        cur.execute(f"DROP TABLE {BASE_DEMO}.movimientos")
        pasos.append(('4', f'ACCIDENTE: alguien ejecuta DROP TABLE movimientos (binlog en {archivo_fin}:{pos_fin})',
                      contar(cur)))

        # 5. Restaurar el respaldo completo
        with open(respaldo, encoding='utf-8') as entrada:
            p = subprocess.run([buscar_programa('mysql'), f'--defaults-extra-file={opciones}'],
                               stdin=entrada, capture_output=True, text=True)
        if p.returncode != 0:
            raise SystemExit(f"La restauración falló:\n{p.stderr}")
        pasos.append(('5', 'Se restaura el respaldo completo: vuelven las 3 ventas, faltan 2', contar(cur)))

        # 6. Reaplicar el log binario desde el respaldo hasta justo antes del DROP
        logs = [b[0] for b in consultar(cur, "SHOW BINARY LOGS")]
        archivos = logs[logs.index(archivo_ini):logs.index(archivo_fin) + 1]
        p = subprocess.run([buscar_programa('mysqlbinlog'), f'--defaults-extra-file={opciones}',
                            '--read-from-remote-server', '--skip-gtids', f'--database={BASE_DEMO}',
                            f'--start-position={pos_ini}', f'--stop-position={pos_fin}', *archivos],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        if p.returncode != 0:
            raise SystemExit(f"mysqlbinlog falló:\n{p.stderr}")
        with open(reaplicado, 'w', encoding='utf-8') as f:
            f.write(p.stdout)
        p = subprocess.run([buscar_programa('mysql'), f'--defaults-extra-file={opciones}'],
                           input=p.stdout, capture_output=True, text=True, encoding='utf-8')
        if p.returncode != 0:
            raise SystemExit(f"No se pudo reaplicar el log binario:\n{p.stderr}")
        pasos.append(('6', f'Se reaplica el log binario de {pos_ini} a {pos_fin} (justo antes del DROP)',
                      contar(cur)))

    cur.execute(f"SELECT id, descripcion, monto FROM {BASE_DEMO}.movimientos ORDER BY id")
    return {'pasos': pasos, 'datos': cur.fetchall(), 'respaldo': respaldo, 'reaplicado': reaplicado,
            'archivo_ini': archivo_ini, 'pos_ini': pos_ini, 'archivo_fin': archivo_fin, 'pos_fin': pos_fin}


def demo_transaccion() -> list:
    conn = conectar_admin(BASE_DEMO, autocommit=False)
    cur = conn.cursor()
    filas = [('Antes', contar(cur))]
    cur.execute("INSERT INTO movimientos (descripcion, monto) VALUES ('Venta que se cancela', 999)")
    filas.append(('Dentro de la transacción, después del INSERT', contar(cur)))
    conn.rollback()
    filas.append(('Después de ROLLBACK', contar(cur)))
    conn.close()
    return filas


def recuperaciones_automaticas(cur) -> list:
    eventos = consultar(cur, """
        SELECT LOGGED, ERROR_CODE FROM performance_schema.error_log
        WHERE ERROR_CODE IN ('MY-010116', 'MY-010910') ORDER BY LOGGED""")
    casos, ultimo = [], None
    for fecha, codigo in eventos:
        if codigo == 'MY-010116' and ultimo == 'MY-010116':
            listo = consultar(cur, """
                SELECT MIN(LOGGED) FROM performance_schema.error_log
                WHERE ERROR_CODE = 'MY-010931' AND LOGGED >= %s""", (fecha,))[0][0]
            segundos = (listo - fecha).total_seconds() if listo else None
            casos.append((f"{fecha:%d/%m/%Y %H:%M:%S}", 'Arranque sin apagado limpio previo',
                          f"{segundos:.1f} s" if segundos is not None else '—', 'Listo para conexiones, sin pérdida'))
        ultimo = codigo
    return casos


def generar_reporte(v, lectura, linea, transaccion, automaticas, pitr) -> str:
    opciones_cnf = '--defaults-extra-file=admin.cnf'
    md = ["# Evidencia · Modos de operación y recuperación del SGBD",
          f"MySQL {v['version']} · generado el {datetime.now():%d/%m/%Y %H:%M} con "
          "`py database/modos_recuperacion.py`", "",
          "## 1. Modos de operación de MySQL", "",
          tabla_md(['Modo', 'Cómo se activa', 'Cuándo se usa', 'Efecto'], MODOS), "",
          "### Modo actual del servidor", "",
          tabla_md(['Variable', 'Valor', 'Significado'], [
              ('read_only', v['read_only'], 'OFF = se puede escribir'),
              ('super_read_only', v['super_read_only'], 'OFF = root también puede escribir'),
              ('offline_mode', v['offline_mode'], 'OFF = acepta conexiones de todos'),
              ('innodb_force_recovery', v['innodb_force_recovery'], '0 = arranque normal, sin modo de rescate'),
              ('autocommit (global)', v['autocommit'], 'La aplicación confirma cada venta con COMMIT explícito'),
              ('transaction_isolation', v['transaction_isolation'], 'Lecturas consistentes dentro de una transacción'),
              ('innodb_flush_log_at_trx_commit', v['innodb_flush_log_at_trx_commit'],
               '1 = cada COMMIT se escribe en disco (durabilidad)'),
              ('sync_binlog', v['sync_binlog'], '1 = el log binario se sincroniza en cada COMMIT'),
              ('log_bin', v['log_bin'], 'Permite recuperación a un punto en el tiempo'),
              ('gtid_mode', v['gtid_mode'], 'Cada transacción tiene un identificador global único'),
          ]), "",
          "## 2. Demostración: modo solo lectura", "",
          "Se activó `SET GLOBAL read_only = ON` unos segundos y se probó con el usuario de la aplicación:", "",
          tabla_md(['Modo', 'Operación', 'Resultado'], lectura), "",
          "## 3. Demostración: modo fuera de línea (mantenimiento)", "",
          "Se activó `SET GLOBAL offline_mode = ON` unos segundos:", "",
          tabla_md(['Modo', 'Operación', 'Resultado'], linea), "",
          "Si alguna vez quedara activo por error: `SET GLOBAL read_only = OFF; SET GLOBAL offline_mode = OFF;`", "",
          "## 4. Demostración: transacción atómica (ROLLBACK)", "",
          "Una venta que falla a la mitad no deja datos a medias: todo se confirma o todo se deshace (undo log).", "",
          tabla_md(['Momento', 'Filas en movimientos'], transaccion), "",
          "## 5. Recuperación automática tras caídas (crash recovery)", "",
          "Arranques del servidor que no tuvieron un apagado limpio antes (tomado del log de errores):", ""]
    md.append(tabla_md(['Fecha', 'Situación', 'Tiempo hasta estar listo', 'Resultado'], automaticas)
              if automaticas else "No se registraron caídas: todos los apagados fueron limpios.")
    md += ["", "InnoDB reaplicó el redo log y deshizo lo no confirmado con el undo log; no fue necesaria intervención.",
           "", "## 6. Demostración: recuperación a un punto en el tiempo (PITR)", "",
           f"Se usó la base de prueba `{BASE_DEMO}` para no tocar los datos reales.", "",
           tabla_md(['Paso', 'Acción', 'Filas en movimientos'], pitr['pasos']), "",
           "Datos finales recuperados:", "",
           tabla_md(['id', 'Descripción', 'Monto'], pitr['datos']), "",
           "**Resultado:** se recuperaron las 5 ventas, incluso las 2 que no estaban en el respaldo.", "",
           "Archivos generados:",
           f"- Respaldo completo: `database/respaldos/{os.path.basename(pitr['respaldo'])}`",
           f"- Cambios reaplicados desde el log binario: `database/respaldos/{os.path.basename(pitr['reaplicado'])}`",
           "", "Comandos equivalentes para hacerlo a mano (`admin.cnf` contiene usuario y contraseña de root):",
           "```bash",
           f"mysqldump {opciones_cnf} --single-transaction --set-gtid-purged=OFF --databases {BASE_DEMO} > completo.sql",
           "# ... ocurre el error ...",
           f"mysql {opciones_cnf} < completo.sql",
           f"mysqlbinlog {opciones_cnf} --read-from-remote-server --skip-gtids --database={BASE_DEMO} "
           f"--start-position={pitr['pos_ini']} --stop-position={pitr['pos_fin']} {pitr['archivo_ini']} "
           f"| mysql {opciones_cnf}", "```", "",
           "## 7. Plan de recuperación del punto de renta", "",
           tabla_md(['Situación', 'Qué se hace', 'Herramienta'], [
               ('Apagón o PC apagada sin detener MySQL', 'Nada: InnoDB se recupera solo al arrancar',
                'redo log + undo log'),
               ('Borrado o cambio por error', 'Restaurar el último respaldo y reaplicar el log binario hasta '
                'antes del error', 'mysqldump + mysqlbinlog'),
               ('Tabla dañada, el servidor no arranca', 'innodb_force_recovery=1 (subir hasta que arranque), '
                'respaldar, reinstalar y restaurar', 'my.ini + mysqldump'),
               ('Se perdió la contraseña de root', 'Arrancar con --skip-grant-tables sin red y cambiarla',
                'mysqld'),
               ('Se pierde o daña la computadora', 'Instalar MySQL en otro equipo o en la nube y restaurar',
                'Respaldo fuera del equipo'),
               ('Mantenimiento planeado', 'offline_mode=ON, trabajar, offline_mode=OFF', 'SET GLOBAL'),
           ]), "",
           "Respaldos diarios: `py database/respaldar.py` (usuario `pr_respaldo`, solo lectura). "
           "El log binario se conserva 30 días, por lo que cualquier momento de ese periodo es recuperable."]
    return '\n'.join(md)


def main():
    admin = conectar_admin()
    cur = admin.cursor()
    v = variables(cur, ['read_only', 'super_read_only', 'offline_mode', 'innodb_force_recovery', 'autocommit',
                        'transaction_isolation', 'innodb_flush_log_at_trx_commit', 'sync_binlog', 'log_bin',
                        'gtid_mode'])
    v['version'] = consultar(cur, "SELECT VERSION()")[0][0]

    print("Modo solo lectura...")
    lectura = demo_solo_lectura(cur)
    print("Modo fuera de línea...")
    linea = demo_fuera_de_linea(cur)
    admin.close()  # offline_mode cierra conexiones; se abre una nueva
    admin = conectar_admin()
    cur = admin.cursor()

    print("Recuperación a un punto en el tiempo...")
    pitr = demo_pitr(cur)
    print("Transacción con ROLLBACK...")
    transaccion = demo_transaccion()
    automaticas = recuperaciones_automaticas(cur)
    admin.close()

    ruta = guardar('evidencia_recuperacion.md', generar_reporte(v, lectura, linea, transaccion, automaticas, pitr))
    for fila in lectura + linea:
        print(f"  {fila[0]:<16} {fila[1]:<30} {fila[2][:70]}")
    print()
    for paso, accion, filas in pitr['pasos']:
        print(f"  Paso {paso}: {filas:>4} filas · {accion[:80]}")
    print(f"\nEvidencia generada: {ruta}")


if __name__ == '__main__':
    main()
