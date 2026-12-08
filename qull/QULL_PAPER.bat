@echo off
REM Ejecutor PAPER Qullamaggie selectiva en la cuenta Reddit (qull/ejecutor_reddit.py --enviar).
REM Pensado para el Programador de tareas "Qull paper Reddit" L-V 08:15 CT; termina solo ~15:05 CT.
cd /d C:\Users\lean2\projects\openclaw\daytrading
if not exist qull\logs mkdir qull\logs
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set HOY=%%i
"C:\Users\lean2\AppData\Local\Programs\Python\Python313\python.exe" -u qull\ejecutor_reddit.py --enviar >> qull\logs\paper_%HOY%.txt 2>&1
