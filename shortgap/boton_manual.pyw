"""Boton de escritorio para los trades MANUALES de Lean en la cuenta Reddit paper (PA34IWQOLVVB).

Ventana chica, siempre arriba. Lee las posiciones de la cuenta Reddit cada 3 s y el precio en vivo (IEX) cada
1 s, y muestra un boton por cada posicion manual: "VENDER HPQ  844 acc.  +$220 / @ 31.06 (entrada 30.80)". Un clic cancela el target/stop de esa accion y vende todo
a mercado en un solo paso (salir.py). Las posiciones del bot Reddit (journal_paper.csv) no tienen boton.
Abrir con doble clic en "VENDER MANUAL" (escritorio) o: pythonw boton_manual.pyw
"""
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import salir as S  # noqa: E402

VERDE, AMBAR, GRIS = "#1a7f37", "#b7791f", "#9aa09b"
FONDO = "#f6f7f5"


class App:
    def __init__(self, root):
        self.root, self.selling, self.btns = root, False, {}
        root.title("Reddit paper - VENDER MANUAL")
        root.geometry("420x360")
        root.attributes("-topmost", True)
        root.configure(bg=FONDO)
        tk.Label(root, text="Trades manuales - cuenta Reddit (PAPER)", font=("Segoe UI", 11, "bold"),
                 bg=FONDO, fg="#2b2f2c").pack(pady=(10, 2))
        self.estado = tk.Label(root, text="Conectando...", font=("Segoe UI", 9), bg=FONDO, fg="#858b86")
        self.estado.pack()
        self.frame = tk.Frame(root, bg=FONDO)
        self.frame.pack(fill="x", padx=14, pady=8)
        self.vacio = tk.Label(self.frame, text="Sin posiciones manuales abiertas", font=("Segoe UI", 14, "bold"),
                              fg="white", bg=GRIS, height=2)
        self.vacio.pack(fill="x")
        self.log = tk.Text(root, font=("Consolas", 9), height=8, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.tick()

    def escribir(self, texto):
        self.log.configure(state="normal")
        self.log.insert("end", texto + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def tick(self):
        # Cada 1 s: precio en vivo (IEX) para la ganancia. Cada 3 s: posiciones (acciones y precio de entrada).
        self.n = getattr(self, "n", 0) + 1
        if not getattr(self, "leyendo", False):
            self.leyendo = True
            threading.Thread(target=self.leer, args=(self.n % 3 == 1,), daemon=True).start()
        self.root.after(1000, self.tick)

    def leer(self, refrescar_pos):
        try:
            if refrescar_pos or getattr(self, "pos", None) is None:
                bot = S.tickers_del_bot()
                self.pos = [p for p in S.posiciones() if p["symbol"].upper() not in bot]
            pos = [dict(p) for p in self.pos]
            precios = S.ultimos_precios([p["symbol"] for p in pos])
            for p in pos:
                if p["symbol"] in precios:
                    signo = 1 if p["side"] == "long" else -1
                    p["unrealized_pl"] = (precios[p["symbol"]] - float(p["avg_entry_price"])) * \
                        abs(float(p["qty"])) * signo
                    p["current_price"] = precios[p["symbol"]]
            self.root.after(0, self.mostrar, pos, None)
        except SystemExit as e:
            self.root.after(0, self.mostrar, [], str(e))
        except Exception as e:  # sin red: reintenta en 1 s
            self.root.after(0, self.mostrar, None, f"sin conexion ({type(e).__name__})")
        finally:
            self.leyendo = False

    def mostrar(self, pos, error):
        hora = datetime.now(S.CT).strftime("%H:%M:%S")
        self.estado.configure(text=f"{hora} CT" + (f"  |  {error}" if error else ""),
                              fg="#c93a3a" if error else "#858b86")
        if pos is None:
            return
        vivos = {p["symbol"] for p in pos}
        for sym in list(self.btns):
            if sym not in vivos:
                self.btns.pop(sym).destroy()
        for p in pos:
            sym, pl = p["symbol"], float(p["unrealized_pl"])
            lado = "VENDER" if p["side"] == "long" else "RECOMPRAR"
            txt = (f"{lado} {sym}   {abs(float(p['qty'])):g} acc.   {'+' if pl >= 0 else '-'}${abs(pl):,.0f}"
                   f"\n@ {float(p['current_price']):.2f}  (entrada {float(p['avg_entry_price']):.2f})")
            if sym not in self.btns:
                b = tk.Button(self.frame, font=("Segoe UI", 15, "bold"), fg="white", relief="flat", height=2,
                              command=lambda s=sym: self.vender(s))
                b.pack(fill="x", pady=(0, 6))
                self.btns[sym] = b
            col = VERDE if pl >= 0 else AMBAR
            self.btns[sym].configure(text="Vendiendo..." if self.selling == sym else txt, bg=col,
                                     activebackground=col, state="disabled" if self.selling else "normal")
        if pos:
            self.vacio.pack_forget()
        elif not self.vacio.winfo_ismapped():
            self.vacio.pack(fill="x")

    def vender(self, sym):
        if self.selling:
            return
        self.selling = sym
        for b in self.btns.values():
            b.configure(state="disabled")
        self.escribir(f"--- {datetime.now(S.CT):%H:%M:%S} CT: vender {sym}")
        threading.Thread(target=self.correr, args=(sym,), daemon=True).start()

    def correr(self, sym):
        try:
            S.salir(sym, out=lambda t: self.root.after(0, self.escribir, t))
        except Exception as e:
            self.root.after(0, self.escribir, f"ERROR: {e}. Avisale a Claude.")
        self.root.after(0, self.fin)

    def fin(self):
        self.selling = False
        self.pos = None  # fuerza a releer las posiciones ya (no mostrar 3 s la que se acaba de vender)


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
