@echo off
REM 
REM 
REM 
net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
powershell -NoProfile -Command "Get-NetConnectionProfile | Where-Object { $_.IPv4Connectivity -eq 'Internet' } | Set-NetConnectionProfile -NetworkCategory Private"
netsh advfirewall firewall delete rule name="Punto de Renta MySQL (3306)" >nul 2>&1
netsh advfirewall firewall add rule name="Punto de Renta MySQL (3306)" dir=in action=allow protocol=TCP localport=3306 profile=private
echo.
echo Listo. Desde otra computadora en el mismo Wi-Fi conectate con:
for /f "tokens=2 delims=:" %%i in ('ipconfig ^| findstr /c:"IPv4"') do echo    Servidor:%%i   Puerto: 3306   Usuario: pr_reportes / pr_dba
pause
