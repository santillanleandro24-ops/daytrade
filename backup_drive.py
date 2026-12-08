"""Backup del bot a Google Drive (Drive para escritorio, G:\\My Drive\\Backup bot trading).

Zip de toda la carpeta daytrading + los .bat del escritorio, SIN .env (claves de Alpaca) ni __pycache__.
Guarda una copia local en ..\\backups y otra en Drive; en Drive deja solo los ultimos KEEP.
Lo corre weekly_report.py al cierre de cada dia. Manual: python backup_drive.py
"""
import zipfile
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCAL = HERE.parent / "backups"
DRIVE = Path(r"G:\My Drive\Backup bot trading")
DESKTOP = Path(r"C:\Users\lean2\Desktop")
KEEP = 30


def main():
    LOCAL.mkdir(exist_ok=True)
    z = LOCAL / f"daytrading_backup_{date.today():%Y-%m-%d}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for p in HERE.rglob("*"):
            if p.is_file() and p.name != ".env" and "__pycache__" not in p.parts:
                f.write(p, p.relative_to(HERE.parent).as_posix())
        for b in ("BOTON TRADING.bat", "GESTIONAR LIVE.bat"):
            if (DESKTOP / b).exists():
                f.write(DESKTOP / b, f"escritorio/{b}")
    print(f"Backup local: {z} ({z.stat().st_size // 1024} KB)")
    if not DRIVE.parent.exists():
        print("AVISO: no encuentro Google Drive (G:\\My Drive). Backup solo local.")
        return
    DRIVE.mkdir(exist_ok=True)
    (DRIVE / z.name).write_bytes(z.read_bytes())
    viejos = sorted(DRIVE.glob("daytrading_backup_*.zip"))[:-KEEP]
    for v in viejos:
        v.unlink()
    print(f"Backup en Drive: {DRIVE / z.name}" + (f" ({len(viejos)} viejos borrados)" if viejos else ""))


if __name__ == "__main__":
    main()
