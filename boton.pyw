"""Boton de escritorio para enviar la orden que dejo preparar_orden.py.

Ventana chica, siempre arriba. Revisa orden_pendiente.json cada 2 s:
  - sin orden: boton gris "Sin orden pendiente"
  - con orden: se pone verde, suena, muestra resumen y cuenta regresiva; un clic en EJECUTAR la envia
Al enviar: borra la pendiente antes (no se puede mandar dos veces), corre order.py (repite todos los
chequeos) y, si hace falta, arranca manage.py. Una pendiente con "solo_prueba" corre en --dry-run.
Abrir con doble clic en "BOTON TRADING" (escritorio) o: pythonw boton.pyw
"""
import csv
import json
import os
import subprocess
import sys
import threading
import tkinter as tk
import winsound
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, scrolledtext
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ejecutar_pendiente import PENDIENTE, log, manage_corriendo  # noqa: E402
sys.path.insert(0, str(HERE / "shortgap"))
import salir as MAN  # noqa: E402  (trades manuales de Lean en la cuenta Reddit PAPER, desde 25/11)

CT = ZoneInfo("America/Chicago")
PY = Path(sys.executable).with_name("python.exe")  # consola real para order.py / manage.py
GRIS, VERDE, ROJO, AMBAR = "#9aa09b", "#1a7f37", "#c93a3a", "#b7791f"
AZUL, AZUL_PERD = "#1f5fa8", "#7a6a2a"  # botones PAPER


class App:
    def __init__(self, root):
        self.root, self.cur, self.busy, self.selling = root, None, False, False
        root.title("Jarvis - EJECUTAR ORDEN")
        root.geometry("460x720")
        root.attributes("-topmost", True)
        root.configure(bg="#f6f7f5")
        self.estado = tk.Label(root, text="", font=("Segoe UI", 11), bg="#f6f7f5", fg="#4f5550")
        self.estado.pack(pady=(10, 4))
        self.btn = tk.Button(root, text="Sin orden pendiente", font=("Segoe UI", 20, "bold"), fg="white",
                             bg=GRIS, activebackground=GRIS, relief="flat", height=2, state="disabled",
                             command=self.ejecutar)
        self.btn.pack(fill="x", padx=14, pady=6)
        self.cancel = tk.Button(root, text="Cancelar orden", font=("Segoe UI", 10), relief="flat",
                                state="disabled", command=self.cancelar)
        self.cancel.pack(pady=(0, 6))
        self.vender = tk.Button(root, text="VENDER TODO (REAL)", font=("Segoe UI", 12, "bold"), fg="white",
                                bg=ROJO, activebackground=ROJO, relief="flat", command=self.vender_todo)
        self.vender.pack(side="bottom", fill="x", padx=14, pady=(0, 12))
        self.posf = tk.Frame(root, bg="#f6f7f5")  # un boton VENDER <TICKER> por posicion del bot en la real
        self.posf.pack(side="bottom", fill="x", padx=14)
        self.posbtns = {}
        # Desde 25/11: trades MANUALES de Lean en la cuenta Reddit PAPER (un clic, sin confirmacion).
        self.manf = tk.Frame(root, bg="#f6f7f5")
        self.manf.pack(side="bottom", fill="x", padx=14)
        self.manlbl = tk.Label(self.manf, text="", font=("Segoe UI", 9), bg="#f6f7f5", fg="#1f5fa8")
        self.manlbl.pack(anchor="w")
        self.manbtns, self.man_selling, self.manpos = {}, False, None
        self.txt = scrolledtext.ScrolledText(root, font=("Consolas", 9), height=18, wrap="word")
        self.txt.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.mostrar("Esperando ordenes. Cuando haya una, el boton se pone verde y suena.")
        self.tick()
        self.pos_tick()

    def mostrar(self, texto):
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.insert("end", texto)
        self.txt.configure(state="disabled")

    def agregar(self, texto):
        self.txt.configure(state="normal")
        self.txt.insert("end", texto)
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def leer(self):
        try:
            return json.loads(PENDIENTE.read_text(encoding="utf-8")) if PENDIENTE.exists() else None
        except Exception:
            return None

    def tick(self):
        if not self.busy:
            p = self.leer()
            now = datetime.now(CT)
            if p and datetime.fromisoformat(p["vence"]) <= now:
                PENDIENTE.unlink(missing_ok=True)
                log(f"VENCIDA {p['ticker']} (boton)")
                self.mostrar(f"La orden de {p['ticker']} vencio sin ejecutarse. No se envio nada.")
                p = None
            if p:
                if not self.cur or self.cur.get("creada") != p.get("creada"):
                    self.cur = p
                    cuenta = "PRUEBA (no se envia)" if p.get("solo_prueba") else (
                        "CUENTA REAL - dinero real" if p["live"] else "PAPER (simulada)")
                    self.mostrar(f"{p['ticker']}  |  {cuenta}\n\n{p['resumen']}")
                    threading.Thread(target=lambda: [winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                                                     for _ in range(3)], daemon=True).start()
                    self.root.deiconify()
                    self.root.lift()
                rest = int((datetime.fromisoformat(p["vence"]) - now).total_seconds())
                self.btn.configure(text=f"EJECUTAR {p['ticker']}", bg=VERDE, activebackground=VERDE, state="normal")
                self.cancel.configure(state="normal")
                self.estado.configure(text=f"Vence en {rest // 60}:{rest % 60:02d}",
                                      fg=ROJO if rest < 60 else "#4f5550")
            else:
                if self.cur:
                    self.cur = None
                self.btn.configure(text="Sin orden pendiente", bg=GRIS, activebackground=GRIS, state="disabled")
                self.cancel.configure(state="disabled")
                self.estado.configure(text=f"{datetime.now(CT):%H:%M:%S} CT - sin ordenes", fg="#858b86")
        self.root.after(2000, self.tick)

    def cancelar(self):
        p = self.leer()
        if p:
            PENDIENTE.unlink(missing_ok=True)
            log(f"CANCELADA {p['ticker']} (boton)")
            self.mostrar(f"Orden de {p['ticker']} cancelada. No se envio nada.")
        self.cur = None

    def ejecutar(self):
        p = self.leer()
        if not p or datetime.fromisoformat(p["vence"]) <= datetime.now(CT):
            self.mostrar("No hay orden vigente. No se envio nada.")
            return
        prueba = bool(p.get("solo_prueba"))
        self.busy = True
        self.btn.configure(text="Enviando...", bg=AMBAR, activebackground=AMBAR, state="disabled")
        self.cancel.configure(state="disabled")
        if not prueba:
            PENDIENTE.unlink(missing_ok=True)  # antes de enviar: no se puede mandar dos veces
            log(f"ENVIADA {p['ticker']} {' '.join(p['args'])} (boton)")
        self.mostrar(f"{'Prueba (dry-run)' if prueba else 'Enviando'} {p['ticker']}...\n\n")
        threading.Thread(target=self.correr, args=(p, prueba), daemon=True).start()

    def correr(self, p, prueba):
        cmd = [str(PY), "-u", str(HERE / "order.py"), *p["args"]] + (["--dry-run"] if prueba else [])
        proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        for line in proc.stdout:
            self.root.after(0, self.agregar, line)
        ok = proc.wait() == 0
        fin = ""
        if prueba:
            fin = "\n[PRUEBA] No se envio nada."
        elif ok and not manage_corriendo(p["live"]):
            mcmd = [str(PY), str(HERE / "manage.py")] + (["--live"] if p["live"] else [])
            subprocess.Popen(mcmd, cwd=HERE, creationflags=subprocess.CREATE_NEW_CONSOLE)
            fin = "\nmanage.py arrancado en otra ventana (gestiona la posicion; no la cierres)."
        elif ok:
            fin = "\nmanage.py ya estaba corriendo: va a tomar esta posicion."
        else:
            fin = "\nLa orden NO se envio (ver arriba)."
        self.root.after(0, self.terminar, fin)

    def pos_tick(self):
        # Desde 25/11: cada 1 s precio en vivo (IEX) para la ganancia; cada 3 s posiciones (antes todo cada 10 s).
        self.pos_n = getattr(self, "pos_n", 0) + 1
        if not getattr(self, "pos_leyendo", False):
            self.pos_leyendo = True
            threading.Thread(target=self.leer_posiciones, args=(self.pos_n % 3 == 1,), daemon=True).start()
        self.root.after(1000, self.pos_tick)

    def leer_posiciones(self, refrescar=True):
        """Solo lectura: posiciones de la CUENTA REAL de los tickers del bot (journal_real.csv sin salida)."""
        try:
            if refrescar or getattr(self, "realpos", None) is None:
                with open(HERE / "journal_real.csv", encoding="utf-8-sig", newline="") as f:
                    mine = {r["Ticker"].upper() for r in csv.DictReader(f)
                            if r["Ticker"] and not r["Motivo salida"]}
                pos = []
                if mine:
                    load_dotenv(HERE / ".env", override=True)
                    self.h_live = {"APCA-API-KEY-ID": os.environ["APCA_LIVE_API_KEY_ID"],
                                   "APCA-API-SECRET-KEY": os.environ["APCA_LIVE_API_SECRET_KEY"]}
                    r = requests.get("https://api.alpaca.markets/v2/positions", headers=self.h_live, timeout=8)
                    r.raise_for_status()
                    pos = [p for p in r.json() if p["symbol"].upper() in mine]
                self.realpos = pos
            pos = [dict(p) for p in self.realpos]
            if pos:
                r = requests.get("https://data.alpaca.markets/v2/stocks/trades/latest", headers=self.h_live,
                                 params={"symbols": ",".join(p["symbol"] for p in pos), "feed": "iex"}, timeout=5)
                if r.ok:
                    last = {s: float(t["p"]) for s, t in r.json().get("trades", {}).items()}
                    for p in pos:
                        if p["symbol"] in last:
                            signo = 1 if p.get("side", "long") == "long" else -1
                            p["unrealized_pl"] = (last[p["symbol"]] - float(p["avg_entry_price"])) *                                 abs(float(p["qty"])) * signo
            self.root.after(0, self.mostrar_posiciones, pos)
        except Exception:
            pass  # sin red o sin journal: se reintenta en 1 s
        try:
            self.leer_manuales(refrescar)
        except Exception:
            pass
        finally:
            self.pos_leyendo = False

    def leer_manuales(self, refrescar):
        """Solo lectura: posiciones MANUALES de la cuenta Reddit PAPER (sin las del bot Reddit) + precio IEX."""
        if refrescar or self.manpos is None:
            bot = MAN.tickers_del_bot()
            self.manpos = [p for p in MAN.posiciones() if p["symbol"].upper() not in bot]
        pos = [dict(p) for p in self.manpos]
        last = MAN.ultimos_precios([p["symbol"] for p in pos])
        for p in pos:
            if p["symbol"] in last:
                signo = 1 if p["side"] == "long" else -1
                p["unrealized_pl"] = (last[p["symbol"]] - float(p["avg_entry_price"])) * abs(float(p["qty"])) * signo
                p["current_price"] = last[p["symbol"]]
        self.root.after(0, self.mostrar_manuales, pos)

    def mostrar_manuales(self, pos):
        vivos = {p["symbol"] for p in pos}
        for sym in list(self.manbtns):
            if sym not in vivos:
                self.manbtns.pop(sym).destroy()
        self.manlbl.configure(text="Tus trades manuales - Reddit PAPER (un clic vende, sin confirmar):" if pos else "")
        for p in pos:
            sym, pl = p["symbol"], float(p["unrealized_pl"])
            lado = "VENDER" if p["side"] == "long" else "RECOMPRAR"
            txt = (f"PAPER  {lado} {sym}   {abs(float(p['qty'])):g} acc.   {'+' if pl >= 0 else '-'}${abs(pl):,.0f}"
                   f"\n@ {float(p['current_price']):.2f}  (entrada {float(p['avg_entry_price']):.2f})")
            if sym not in self.manbtns:
                b = tk.Button(self.manf, font=("Segoe UI", 12, "bold"), fg="white", relief="flat",
                              command=lambda s=sym: self.vender_manual(s))
                b.pack(fill="x", pady=(0, 6))
                self.manbtns[sym] = b
            col = AZUL if pl >= 0 else AZUL_PERD
            self.manbtns[sym].configure(text="Vendiendo..." if self.man_selling == sym else txt, bg=col,
                                        activebackground=col, state="disabled" if self.man_selling else "normal")

    def vender_manual(self, sym):
        """Cierra a mercado una posicion MANUAL en la cuenta Reddit PAPER: cancela target/stop y vende (salir.py)."""
        if self.man_selling:
            return
        self.man_selling = sym
        for b in self.manbtns.values():
            b.configure(state="disabled")
        log(f"VENDER {sym} (PAPER Reddit manual, boton)")
        self.mostrar(f"Vendiendo {sym} en la cuenta Reddit PAPER...\n\n")
        threading.Thread(target=self.correr_vender_manual, args=(sym,), daemon=True).start()

    def correr_vender_manual(self, sym):
        try:
            ok = MAN.salir(sym, out=lambda t: self.root.after(0, self.agregar, t + "\n"))
            log(f"VENDER {sym} (PAPER Reddit manual) {'OK' if ok else 'sin venta'}")
        except Exception as e:
            self.root.after(0, self.agregar, f"ERROR: {e}. Avisale a Claude.\n")
        self.root.after(0, self.fin_vender_manual)

    def fin_vender_manual(self):
        self.man_selling = False
        self.manpos = None  # releer ya: no mostrar la que se acaba de vender

    def mostrar_posiciones(self, pos):
        vivos = {p["symbol"] for p in pos}
        for sym in list(self.posbtns):
            if sym not in vivos:
                self.posbtns.pop(sym).destroy()
        for p in pos:
            sym, pl = p["symbol"], float(p["unrealized_pl"])
            txt = f"VENDER {sym}   {p['qty']} acc.   {'+' if pl >= 0 else '-'}${abs(pl):,.0f}"
            if sym not in self.posbtns:
                b = tk.Button(self.posf, font=("Segoe UI", 12, "bold"), fg="white", relief="flat",
                              command=lambda s=sym: self.vender_todo(s))
                b.pack(fill="x", pady=(0, 6))
                self.posbtns[sym] = b
            col = VERDE if pl >= 0 else AMBAR
            self.posbtns[sym].configure(text=txt, bg=col, activebackground=col,
                                        state="disabled" if self.selling else "normal")

    def vender_todo(self, sym=None):
        """Cierra a mercado en la CUENTA REAL un ticker (sym) o todo lo del bot (flatten.py --live --force)."""
        if self.selling:
            return
        que = sym or "TODAS las posiciones del bot"
        if not messagebox.askyesno(f"Vender {sym or 'todo'} - CUENTA REAL",
                                   f"Vender YA a mercado {que} en la CUENTA REAL\n"
                                   "y cancelar sus ordenes (stop y target)?\n\n(Tus otras acciones no se tocan.)",
                                   icon="warning", parent=self.root):
            return
        self.selling = True
        self.vender.configure(text="Vendiendo...", state="disabled")
        for b in self.posbtns.values():
            b.configure(state="disabled")
        etiqueta = f"VENDER {sym or 'TODO'} (REAL)"
        log(f"{etiqueta} (boton)")
        self.mostrar(f"Vendiendo {que} en la cuenta REAL...\n\n")
        threading.Thread(target=self.correr_vender, args=(sym, etiqueta), daemon=True).start()

    def correr_vender(self, sym, etiqueta):
        cmd = [str(PY), "-u", str(HERE / "flatten.py"), "--live", "--force"] + (["--only", sym] if sym else [])
        proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        out = ""
        for line in proc.stdout:
            out += line
            self.root.after(0, self.agregar, line)
        ok = proc.wait() == 0
        log(f"{etiqueta} {'OK' if ok else 'ERROR'}: " + " | ".join(out.strip().splitlines()[-4:]))
        self.root.after(0, self.fin_vender, "\nListo." if ok else "\nERROR: revisa arriba y avisale a Claude.")

    def fin_vender(self, fin):
        self.agregar(fin)
        self.vender.configure(text="VENDER TODO (REAL)", state="normal")
        self.selling = False
        self.realpos = None  # releer ya: no mostrar la que se acaba de vender

    def terminar(self, fin):
        self.agregar(fin)
        self.busy = False
        self.cur = None


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
