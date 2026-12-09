@echo off
REM Sombra IPOs (ipo/shadow.py, SOLO LECTURA, sin ordenes). Recalcula las senales desde el 20/11 y reescribe ipo/journal_sombra.csv.
REM Programador de tareas "Sombra IPO cierre" L-V 15:22 CT (pedido de Lean 09/12); tarda segundos. ipos.csv se refresca a mano cada semana.
cd /d C:\Users\lean2\projects\openclaw\daytrading\ipo
if not exist logs mkdir logs
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set HOY=%%i
"C:\Users\lean2\AppData\Local\Programs\Python\Python313\python.exe" -u shadow.py >> logs\sombra_%HOY%.txt 2>&1
