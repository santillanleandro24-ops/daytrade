@echo off
REM Sombra Qullamaggie (qull/sombra.py, SOLO LECTURA, sin ordenes). Arma qull/watchlist.csv para el ejecutor paper del dia siguiente.
REM Pensado para el Programador de tareas "Sombra Qull cierre" L-V 16:30 CT; tarda ~1 min.
cd /d C:\Users\lean2\projects\openclaw\daytrading
if not exist qull\logs mkdir qull\logs
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set HOY=%%i
"C:\Users\lean2\AppData\Local\Programs\Python\Python313\python.exe" -u qull\sombra.py >> qull\logs\sombra_%HOY%.txt 2>&1