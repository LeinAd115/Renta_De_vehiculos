@echo off
REM Permite que celulares conectados al mismo Wi-Fi entren a Punto de Renta (puerto 8080).
REM Necesita permisos de administrador: Windows pedira confirmacion.
net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
echo Marcando la red Wi-Fi actual como Privada (red de confianza de tu casa)...
powershell -NoProfile -Command "Get-NetConnectionProfile | Where-Object { $_.IPv4Connectivity -eq 'Internet' } | Set-NetConnectionProfile -NetworkCategory Private"
echo Abriendo el puerto 8080 solo para redes privadas...
netsh advfirewall firewall delete rule name="Punto de Renta (8080)" >nul 2>&1
netsh advfirewall firewall add rule name="Punto de Renta (8080)" dir=in action=allow protocol=TCP localport=8080 profile=private
echo.
echo Listo. Desde un celular en el mismo Wi-Fi abre la direccion que muestra iniciar_servidor.bat
pause
