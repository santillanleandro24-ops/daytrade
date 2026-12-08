@echo off
REM Sombra en vivo estilo Ross (pilares/vivo.py). SOLO LECTURA: no manda ordenes.
REM La arranca el Programador de tareas "Sombra Ross vivo" L-V 05:50 CT; termina sola 10:15 CT.
cd /d C:\Users\lean2\projects\openclaw\daytrading
if not exist pilares\logs mkdir pilares\logs
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set HOY=%%i
"C:\Users\lean2\AppData\Local\Programs\Python\Python313\python.exe" -u pilares\vivo.py >> pilares\logs\vivo_%HOY%.txt 2>&1
