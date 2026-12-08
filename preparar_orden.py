"""Deja una orden lista para el boton EJECUTAR ORDEN (no envia nada).

Uso: los mismos argumentos que order.py, sin --dry-run:
  python preparar_orden.py XYZ 25.40 25.20 25.80 --setup VWAP --signal 08:31 --reason "..." [--live]

Corre order.py con --dry-run. Si pasa todos los chequeos ("[DRY-RUN] se enviaria"), guarda la orden en
orden_pendiente.json con vencimiento (VENCE_MIN). Si algo frena, no deja nada pendiente.
El envio real lo hace el usuario con EJECUTAR ORDEN.bat (ejecutar_pendiente.py).
"""
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
PENDIENTE = HERE / "orden_pendiente.json"
VENCE_MIN = 5            # VWAP: entrada limit en el rebote, el precio se mueve rapido
VENCE_MIN_RUPTURA = 10   # ORB/HOD: stop-limit que espera la ruptura
CT = ZoneInfo("America/Chicago")


def main():
    args = [a for a in sys.argv[1:] if a != "--dry-run"]
    if len(args) < 4:
        sys.exit(__doc__)
    if PENDIENTE.exists():
        old = json.loads(PENDIENTE.read_text(encoding="utf-8"))
        if datetime.fromisoformat(old["vence"]) > datetime.now(CT):
            sys.exit(f"Ya hay una orden pendiente sin vencer ({old['ticker']}). No se prepara otra.")
    res = subprocess.run([sys.executable, str(HERE / "order.py"), *args, "--dry-run"],
                         cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    salida = (res.stdout or "") + (res.stderr or "")
    print(salida)
    if res.returncode != 0 or "[DRY-RUN] se enviaria" not in salida:
        sys.exit("NO se dejo orden pendiente: el dry-run no paso los chequeos.")
    now = datetime.now(CT)
    # Rupturas (ORB/HOD): la stop-limit queda esperando en Alpaca y order.py repite todos los chequeos al clic,
    # asi que conviene prepararlas antes y darles mas margen (12/11: SMCI se perdio por 1 min de demora).
    setup = args[args.index("--setup") + 1].upper() if "--setup" in args else ""
    vence_min = VENCE_MIN_RUPTURA if setup in ("ORB", "HOD") else VENCE_MIN
    pend = {
        "ticker": args[0].upper(),
        "args": args,
        "live": "--live" in args,
        "creada": now.isoformat(timespec="seconds"),
        "vence": (now + timedelta(minutes=vence_min)).isoformat(timespec="seconds"),
        "resumen": salida.strip(),
    }
    PENDIENTE.write_text(json.dumps(pend, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.path.insert(0, str(HERE))
    from ejecutar_pendiente import log  # mide la demora preparada -> clic (ENVIADA) en ordenes_boton.log
    log(f"PREPARADA {pend['ticker']} ({'REAL' if pend['live'] else 'PAPER'}) vence {pend['vence'][11:16]}")
    print(f"\nOrden pendiente lista: {pend['ticker']} ({'REAL' if pend['live'] else 'PAPER'}), "
          f"vence {now + timedelta(minutes=vence_min):%H:%M} CT.")


if __name__ == "__main__":
    main()
