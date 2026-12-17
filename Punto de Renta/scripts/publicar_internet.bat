@echo off
REM 
REM 
title Punto de Renta - Publicar en internet
where tailscale >nul 2>&1
if %errorlevel% neq 0 (
    if exist "%ProgramFiles%\Tailscale\tailscale.exe" (
        set "PATH=%PATH%;%ProgramFiles%\Tailscale"
    ) else (
        echo 
        pause
        exit /b 1
    )
)
echo Publicando el puerto 8080 en internet...
echo (La primera vez puede mostrar un enlace para activar Funnel en tu cuenta: abrelo, activalo y vuelve a ejecutar este archivo.)
tailscale funnel --bg 8080
echo.
tailscale funnel status
echo.
echo La direccion https://....ts.net de arriba es la que debes abrir en cualquier celular.
echo Queda publicada aunque cierres esta ventana o reinicies; para quitarla ejecuta: tailscale funnel --https=443 off
pause
