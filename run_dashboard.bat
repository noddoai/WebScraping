@echo off
cd /d "%~dp0"
echo ===================================================
echo   Iniciando Dashboard de noddo Prospector...
echo   Se abrira la interfaz en tu navegador por defecto.
echo ===================================================
echo.
start http://localhost:5000
.venv\Scripts\python.exe app.py
pause
