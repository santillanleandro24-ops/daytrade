"""Boton EJECUTAR ORDEN: envia la orden que dejo preparar_orden.py, despues de que el usuario confirma.

Uso: doble clic en "EJECUTAR ORDEN.bat" (o python ejecutar_pendiente.py [--prueba]).
  --prueba  corre order.py con --dry-run en vez de enviar (no manda nada, no borra la pendiente).

Pasos: lee orden_pendiente.json -> si no hay, vencio o ya se uso, no hace nada -> muestra el resumen ->
ENTER envia / ESC cancela -> borra la pendiente ANTES de enviar (no se puede mandar dos veces) ->
corre order.py (que repite todos los chequeos) -> si no esta corriendo, arranca manage.py en otra ventana.
"""
import json
import msvcrt
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
PENDIENTE = HERE / "orden_pendiente.json"
USADAS = HERE / "logs" / "ordenes_boton.log"
CT = ZoneInfo("America/Chicago")


def log(texto):
    USADAS.parent.mkdir(exist_ok=True)
    with USADAS.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now(CT):%Y-%m-%d %H:%M:%S} CT  {texto}\n")


def manage_corriendo(live=False):
    """True si ya corre un manage.py del MISMO modo (el de paper no gestiona la cuenta real y viceversa)."""
    cond = ("$_.CommandLine -match '--live'") if live else ("$_.CommandLine -notmatch '--live'")
    ps = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
          "Where-Object { $_.CommandLine -match 'manage\\.py' -and " + cond + " } | "
          "Measure-Object | Select-Object -ExpandProperty Count")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=20)
        return int((out.stdout or "0").strip() or 0) > 0
    except Exception:
        return False


def esperar_tecla():
    print("\n  ENTER = ENVIAR      ESC = cancelar")
    while True:
        k = msvcrt.getwch()
        if k == "\r":
            return True
        if k == "\x1b":
            return False


def main():
    prueba = "--prueba" in sys.argv
    if PENDIENTE.exists() and json.loads(PENDIENTE.read_text(encoding="utf-8")).get("solo_prueba"):
        prueba = True  # orden de prueba: nunca se envia, aunque se use EJECUTAR ORDEN
    print("=" * 70)
    print("  EJECUTAR ORDEN" + ("   [PRUEBA: no se envia nada]" if prueba else ""))
    print("=" * 70)
    if not PENDIENTE.exists():
        print("\nNo hay ninguna orden pendiente. No se hace nada.")
        return
    p = json.loads(PENDIENTE.read_text(encoding="utf-8"))
    vence = datetime.fromisoformat(p["vence"])
    if datetime.now(CT) > vence:
        print(f"\nLa orden de {p['ticker']} VENCIO a las {vence:%H:%M} CT. No se envia.")
        if not prueba:
            PENDIENTE.unlink()
            log(f"VENCIDA {p['ticker']}")
        return
    cuenta = "REAL (dinero real)" if p["live"] else "PAPER (simulada)"
    print(f"\n  {p['ticker']}   cuenta {cuenta}   vence {vence:%H:%M:%S} CT\n")
    print(p["resumen"])
    if not esperar_tecla():
        print("\nCancelada. No se envio nada.")
        if not prueba:
            PENDIENTE.unlink()
            log(f"CANCELADA {p['ticker']}")
        return
    cmd = [sys.executable, str(HERE / "order.py"), *p["args"]] + (["--dry-run"] if prueba else [])
    if not prueba:
        PENDIENTE.unlink()  # antes de enviar: aunque falle algo, no se puede mandar dos veces
        log(f"ENVIADA {p['ticker']} {' '.join(p['args'])}")
    print("\nEnviando..." if not prueba else "\nPrueba (dry-run)...")
    res = subprocess.run(cmd, cwd=HERE)
    if prueba:
        print("\n[PRUEBA] No se envio nada. La orden pendiente sigue guardada.")
        return
    if res.returncode == 0 and not manage_corriendo(p["live"]):
        mcmd = [sys.executable, str(HERE / "manage.py")] + (["--live"] if p["live"] else [])
        subprocess.Popen(mcmd, cwd=HERE, creationflags=subprocess.CREATE_NEW_CONSOLE)
        print("\nmanage.py arrancado en otra ventana (gestiona la posicion; no la cierres).")
    elif res.returncode == 0:
        print("\nmanage.py ya estaba corriendo: va a tomar esta posicion.")


if __name__ == "__main__":
    try:
        main()
    finally:
        print()
        input("Apreta ENTER para cerrar esta ventana...")
