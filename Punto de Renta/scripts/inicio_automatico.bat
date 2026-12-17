@echo off
REM Hace que el servidor arranque solo al iniciar sesion en Windows (y evita que la laptop se suspenda conectada a la corriente).
set "DESTINO=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Punto de Renta.lnk"
powershell -NoProfile -Command "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%DESTINO%'); $s.TargetPath = '%~dp0..\iniciar_servidor.bat'; $s.WorkingDirectory = '%~dp0..'; $s.WindowStyle = 7; $s.Save()"
powercfg /change standby-timeout-ac 0
echo Listo:
echo  - El servidor se abrira minimizado cada vez que inicies sesion.
echo  - La laptop ya no se suspende mientras este conectada a la corriente.
echo Para quitarlo borra el acceso directo: %DESTINO%
pause
