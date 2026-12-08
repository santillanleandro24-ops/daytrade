@echo off
REM Bot "segunda pierna" (sp-) en MODO SOMBRA (pilares/segunda_pierna_bot.py). SOLO LECTURA: no manda ordenes.
REM Arrancar L-V 05:45 CT; termina solo ~10:50 CT (despues de simular las salidas con SIP).
cd /d C:\Users\lean2\projects\openclaw\daytrading
if not exist pilares\logs mkdir pilares\logs
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set HOY=%%i
"C:\Users\lean2\AppData\Local\Programs\Python\Python313\python.exe" -u pilares\segunda_pierna_bot.py >> pilares\logs\sp_%HOY%.txt 2>&1
