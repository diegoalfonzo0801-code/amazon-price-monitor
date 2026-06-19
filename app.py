"""
app.py - Amazon Price Monitor Desktop App

App de escritorio con CustomTkinter que muestra el historial de precios,
un countdown en tiempo real, y una grafica. El monitor corre en un hilo
aparte y envia alertas a Telegram cuando el precio baja del objetivo.

    python app.py
"""

import sys
import os

# Fix Windows console encoding for emoji/unicode output
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

import threading
from datetime import datetime

import customtkinter as ctk
from tkinter import ttk

import matplotlib
matplotlib.use('TkAgg')
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from monitor import (
    cargar_historial,
    estado_monitor,
    iniciar_monitor,
    PRECIO_OBJETIVO,
    AMAZON_URLS,
)

# ============================================================
#  Color palette
# ============================================================
BG_PRIMARY = "#0b0f1a"
BG_CARD = "#111827"
BG_CARD_HOVER = "#1a2234"
BORDER = "#1e293b"
TEXT_PRIMARY = "#f1f5f9"
TEXT_SECONDARY = "#94a3b8"
TEXT_MUTED = "#64748b"
ACCENT_INDIGO = "#818cf8"
ACCENT_PURPLE = "#a78bfa"
ACCENT_PINK = "#f472b6"
ACCENT_GREEN = "#34d399"
ACCENT_RED = "#f87171"
ACCENT_AMBER = "#fbbf24"
ACCENT_CYAN = "#38bdf8"

# Pre-blended backgrounds (simulating alpha on dark bg, since Tkinter has no alpha)
BG_BADGE_AMBER = "#2a2518"
BG_BADGE_GREEN = "#162820"
BG_BADGE_RED = "#2a1820"
BG_ICON_DIM = "#191e2e"
BORDER_AMBER_DIM = "#4a3d1a"


# ============================================================
#  Stat Card Widget
# ============================================================
class StatCard(ctk.CTkFrame):
    """A single stat display card with icon, label, and value."""

    def __init__(self, master, icon, label, value="--", accent=ACCENT_INDIGO, **kwargs):
        super().__init__(
            master,
            fg_color=BG_CARD,
            corner_radius=16,
            border_width=1,
            border_color=BORDER,
            **kwargs,
        )

        self.grid_columnconfigure(1, weight=1)

        # Icon
        icon_frame = ctk.CTkFrame(self, fg_color=BG_ICON_DIM, corner_radius=12,
                                   width=48, height=48)
        icon_frame.grid(row=0, column=0, rowspan=2, padx=(16, 10), pady=16)
        icon_frame.grid_propagate(False)
        icon_label = ctk.CTkLabel(icon_frame, text=icon, font=("Segoe UI Emoji", 20),
                                   text_color=TEXT_PRIMARY)
        icon_label.place(relx=0.5, rely=0.5, anchor="center")

        # Label
        self._label = ctk.CTkLabel(self, text=label, font=("Inter", 11, "bold"),
                                    text_color=TEXT_MUTED)
        self._label.grid(row=0, column=1, sticky="sw", padx=(0, 16), pady=(16, 0))

        # Value
        self._value_label = ctk.CTkLabel(self, text=value,
                                          font=("Inter", 22, "bold"),
                                          text_color=TEXT_PRIMARY)
        self._value_label.grid(row=1, column=1, sticky="nw", padx=(0, 16), pady=(0, 16))

        # Optional sub-label (used by countdown)
        self._sub_label = None

    def set_value(self, text, color=None):
        """Update the displayed value."""
        self._value_label.configure(text=text)
        if color:
            self._value_label.configure(text_color=color)

    def set_sub(self, text):
        """Show a small sub-text below the value (e.g. exact time)."""
        if self._sub_label is None:
            self._sub_label = ctk.CTkLabel(self, text=text, font=("Inter", 10),
                                            text_color=TEXT_MUTED)
            self._sub_label.grid(row=2, column=1, sticky="nw", padx=(0, 16), pady=(0, 10))
        else:
            self._sub_label.configure(text=text)

    def set_border_glow(self, color):
        """Highlight the card border with a color."""
        self.configure(border_color=color)


# ============================================================
#  Main Application
# ============================================================
class PriceMonitorApp(ctk.CTk):
    """Desktop GUI for the Amazon Price Monitor."""

    def __init__(self):
        super().__init__()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("Amazon Price Monitor")
        self.geometry("980x780")
        self.minsize(820, 620)
        self.configure(fg_color=BG_PRIMARY)

        # Track last known data length to detect new entries
        self._last_hist_len = 0

        self._build_header()
        self._build_stats()
        self._build_chart()
        self._build_table()
        self._build_logs()

        # Start monitor in background
        self._monitor_thread = threading.Thread(target=iniciar_monitor, daemon=True)
        self._monitor_thread.start()

        # Start periodic updates
        self._tick_countdown()
        self._refresh_data()

        # Clean exit
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---- UI Building ----

    def _build_header(self):
        """Top bar with title and status badge."""
        header = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=0, height=50)
        header.pack(fill="x")
        header.pack_propagate(False)

        # Left side: pulse dot + title
        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", padx=20)

        self._pulse_dot = ctk.CTkLabel(left, text="●", font=("Inter", 14),
                                        text_color=ACCENT_GREEN)
        self._pulse_dot.pack(side="left", padx=(0, 8))

        ctk.CTkLabel(left, text="Price Monitor", font=("Inter", 16, "bold"),
                     text_color=ACCENT_INDIGO).pack(side="left")

        # Right side: status badge
        self._status_badge = ctk.CTkLabel(
            header, text="  INICIANDO...  ", font=("Inter", 11, "bold"),
            text_color=ACCENT_AMBER, fg_color=BG_BADGE_AMBER,
            corner_radius=12,
        )
        self._status_badge.pack(side="right", padx=20)

    def _build_stats(self):
        """Five stat cards in a row."""
        stats_frame = ctk.CTkFrame(self, fg_color="transparent")
        stats_frame.pack(fill="x", padx=20, pady=(20, 10))
        for i in range(5):
            stats_frame.grid_columnconfigure(i, weight=1)

        self.card_precio_azul = StatCard(stats_frame, icon="🔵",
                                     label="PRECIO AZUL", accent=ACCENT_CYAN)
        self.card_precio_azul.grid(row=0, column=0, padx=(0, 8), sticky="nsew")

        self.card_precio_negro = StatCard(stats_frame, icon="⚫",
                                     label="PRECIO NEGRO", accent=TEXT_SECONDARY)
        self.card_precio_negro.grid(row=0, column=1, padx=8, sticky="nsew")

        self.card_objetivo = StatCard(stats_frame, icon="!",
                                       label="PRECIO OBJETIVO", accent=ACCENT_PINK)
        self.card_objetivo.grid(row=0, column=2, padx=8, sticky="nsew")
        self.card_objetivo.set_value("$" + str(PRECIO_OBJETIVO), ACCENT_PINK)

        self.card_ultima = StatCard(stats_frame, icon="@",
                                     label="ULTIMA REVISION", accent=ACCENT_AMBER)
        self.card_ultima.grid(row=0, column=3, padx=8, sticky="nsew")

        self.card_countdown = StatCard(stats_frame, icon="#",
                                        label="PROXIMA REVISION", accent=ACCENT_GREEN)
        self.card_countdown.grid(row=0, column=4, padx=(8, 0), sticky="nsew")

    def _build_chart(self):
        """Matplotlib chart embedded in a card."""
        chart_card = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=16,
                                   border_width=1, border_color=BORDER)
        chart_card.pack(fill="both", expand=True, padx=20, pady=10)

        # Title
        title_frame = ctk.CTkFrame(chart_card, fg_color="transparent")
        title_frame.pack(fill="x", padx=20, pady=(14, 0))
        ctk.CTkLabel(title_frame, text="Historial de Precios",
                     font=("Inter", 14, "bold"), text_color=TEXT_PRIMARY).pack(side="left")
        self._chart_count = ctk.CTkLabel(title_frame, text="0 revisiones",
                                          font=("Inter", 11), text_color=TEXT_MUTED)
        self._chart_count.pack(side="right")

        # Matplotlib figure
        self._fig = Figure(figsize=(9, 2.8), dpi=100, facecolor=BG_CARD)
        self._ax = self._fig.add_subplot(111)
        self._style_axes()

        self._canvas = FigureCanvasTkAgg(self._fig, master=chart_card)
        self._canvas.get_tk_widget().pack(fill="both", expand=True, padx=14, pady=(4, 14))

    def _build_table(self):
        """Price history table with ttk.Treeview."""
        table_card = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=16,
                                   border_width=1, border_color=BORDER)
        table_card.pack(fill="both", expand=True, padx=20, pady=(10, 20))

        ctk.CTkLabel(table_card, text="Registro de Revisiones",
                     font=("Inter", 14, "bold"), text_color=TEXT_PRIMARY).pack(
            anchor="w", padx=20, pady=(14, 8))

        # Style the Treeview for dark theme
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Dark.Treeview",
                         background=BG_CARD,
                         foreground=TEXT_SECONDARY,
                         fieldbackground=BG_CARD,
                         bordercolor=BORDER,
                         font=("Inter", 11),
                         rowheight=32)
        style.configure("Dark.Treeview.Heading",
                         background=BG_PRIMARY,
                         foreground=TEXT_MUTED,
                         bordercolor=BORDER,
                         font=("Inter", 10, "bold"),
                         relief="flat")
        style.map("Dark.Treeview",
                   background=[("selected", "#1e293b")],
                   foreground=[("selected", TEXT_PRIMARY)])
        style.map("Dark.Treeview.Heading",
                   background=[("active", BG_CARD_HOVER)])

        cols = ("#", "Fecha & Hora", "Precio Azul", "Precio Negro", "Estado")
        self._tree = ttk.Treeview(table_card, columns=cols, show="headings",
                                   style="Dark.Treeview", height=6)

        widths = [50, 220, 110, 110, 110]
        for col, w in zip(cols, widths):
            self._tree.heading(col, text=col, anchor="w")
            self._tree.column(col, width=w, minwidth=w, anchor="w")

        scrollbar = ctk.CTkScrollbar(table_card, command=self._tree.yview)
        self._tree.configure(yscrollcommand=scrollbar.set)

        self._tree.pack(fill="both", expand=True, padx=(20, 0), pady=(0, 14), side="left")
        scrollbar.pack(fill="y", padx=(0, 14), pady=(0, 14), side="right")

    def _build_logs(self):
        """Textbox to show raw logs from monitor.log."""
        logs_card = ctk.CTkFrame(self, fg_color=BG_CARD, corner_radius=16,
                                  border_width=1, border_color=BORDER)
        logs_card.pack(fill="both", expand=True, padx=20, pady=(0, 20))

        ctk.CTkLabel(logs_card, text="Logs del Sistema",
                     font=("Inter", 14, "bold"), text_color=TEXT_PRIMARY).pack(
            anchor="w", padx=20, pady=(14, 8))

        self._textbox = ctk.CTkTextbox(logs_card, font=("Consolas", 11),
                                        fg_color=BG_PRIMARY, text_color=TEXT_SECONDARY,
                                        border_width=1, border_color=BORDER)
        self._textbox.pack(fill="both", expand=True, padx=20, pady=(0, 14))
        self._textbox.configure(state="disabled")

    # ---- Chart helpers ----

    def _style_axes(self):
        """Apply dark styling to the matplotlib axes."""
        ax = self._ax
        ax.set_facecolor("#0d1321")
        for spine in ax.spines.values():
            spine.set_color(BORDER)
        ax.tick_params(colors=TEXT_MUTED, labelsize=9)
        ax.grid(True, color="#1e293b", linewidth=0.5, alpha=0.5)

    def _update_chart(self, historial):
        """Redraw the chart with new data."""
        valid = [e for e in historial if isinstance(e.get("precio"), dict)]
        if not valid:
            return

        ax = self._ax
        ax.clear()
        self._style_axes()

        fechas = list(range(len(valid)))
        precios_azul = [e["precio"].get("Azul") for e in valid]
        precios_negro = [e["precio"].get("Negro") for e in valid]
        objetivo = valid[0].get("objetivo", PRECIO_OBJETIVO)

        # Filtrar Nones para graficar solo los que tienen datos
        fechas_azul = [f for f, p in zip(fechas, precios_azul) if p is not None]
        val_azul = [p for p in precios_azul if p is not None]
        
        fechas_negro = [f for f, p in zip(fechas, precios_negro) if p is not None]
        val_negro = [p for p in precios_negro if p is not None]

        # Price line Azul
        if val_azul:
            ax.plot(fechas_azul, val_azul, color=ACCENT_CYAN, linewidth=2, marker="o",
                    markersize=6, markerfacecolor=ACCENT_CYAN, markeredgecolor=BG_PRIMARY,
                    markeredgewidth=2, zorder=3, label="Azul")

        # Price line Negro
        if val_negro:
            ax.plot(fechas_negro, val_negro, color=TEXT_SECONDARY, linewidth=2, marker="s",
                    markersize=6, markerfacecolor=TEXT_SECONDARY, markeredgecolor=BG_PRIMARY,
                    markeredgewidth=2, zorder=3, label="Negro")

        # Target line
        ax.axhline(y=objetivo, color=ACCENT_PINK, linewidth=1.5, linestyle="--",
                    label="Objetivo $" + str(objetivo), zorder=2)

        # X-axis labels: short timestamps
        labels = []
        for e in valid:
            try:
                d = datetime.fromisoformat(e["timestamp"])
                labels.append(d.strftime("%d/%m\n%H:%M"))
            except (ValueError, KeyError):
                labels.append("?")
        ax.set_xticks(fechas)
        ax.set_xticklabels(labels, fontsize=8, color=TEXT_MUTED)

        ax.set_ylabel("Precio ($)", fontsize=10, color=TEXT_MUTED)
        ax.legend(loc="upper right", fontsize=9, facecolor=BG_CARD,
                   edgecolor=BORDER, labelcolor=TEXT_SECONDARY)

        self._fig.tight_layout(pad=1.5)
        self._canvas.draw_idle()

    # ---- Data refresh ----

    def _refresh_data(self):
        """Periodically update all UI elements with latest data."""
        try:
            historial = cargar_historial()
            estado = estado_monitor

            # Status badge
            if estado.get("errores_consecutivos", 0) >= 3:
                self._status_badge.configure(text="  ERRORES DETECTADOS  ",
                                              text_color=ACCENT_RED,
                                              fg_color=BG_BADGE_RED)
                self._pulse_dot.configure(text_color=ACCENT_RED)
            elif estado.get("ultima_revision"):
                self._status_badge.configure(text="  MONITOR ACTIVO  ",
                                              text_color=ACCENT_GREEN,
                                              fg_color=BG_BADGE_GREEN)
                self._pulse_dot.configure(text_color=ACCENT_GREEN)

            # Last prices
            precios = estado.get("ultimo_precio", {})
            precio_azul = precios.get("Azul") if isinstance(precios, dict) else None
            precio_negro = precios.get("Negro") if isinstance(precios, dict) else None

            if precio_azul is not None:
                color = ACCENT_GREEN if precio_azul <= PRECIO_OBJETIVO else ACCENT_AMBER
                self.card_precio_azul.set_value("$" + format(precio_azul, ".2f"), color)
            else:
                self.card_precio_azul.set_value("--", TEXT_MUTED)

            if precio_negro is not None:
                color = ACCENT_GREEN if precio_negro <= PRECIO_OBJETIVO else ACCENT_AMBER
                self.card_precio_negro.set_value("$" + format(precio_negro, ".2f"), color)
            else:
                self.card_precio_negro.set_value("--", TEXT_MUTED)

            # Last check time
            ultima = estado.get("ultima_revision")
            if ultima:
                try:
                    d = datetime.fromisoformat(ultima)
                    self.card_ultima.set_value(d.strftime("%H:%M:%S"), TEXT_PRIMARY)
                    self.card_ultima.set_sub(d.strftime("%d/%m/%Y"))
                except ValueError:
                    self.card_ultima.set_value("--", TEXT_MUTED)

            # Chart
            valid_count = len([e for e in historial if e.get("precio") is not None])
            self._chart_count.configure(text=str(valid_count) + " revisiones")
            self._update_chart(historial)

            # Table
            self._update_table(historial)

            # Logs
            self._update_logs()

        except Exception as e:
            print("Error refreshing UI:", e)

        self.after(10000, self._refresh_data)  # Refresh every 10s

    def _update_table(self, historial):
        """Rebuild the table rows."""
        # Only update if data changed
        if len(historial) == self._last_hist_len:
            return
        self._last_hist_len = len(historial)

        # Clear
        for item in self._tree.get_children():
            self._tree.delete(item)

        # Insert newest first
        for i, entry in enumerate(reversed(historial)):
            num = len(historial) - i
            try:
                d = datetime.fromisoformat(entry["timestamp"])
                fecha = d.strftime("%d/%m/%Y  %H:%M:%S")
            except (ValueError, KeyError):
                fecha = "?"

            precios = entry.get("precio", {})
            precio_azul = precios.get("Azul") if isinstance(precios, dict) else None
            precio_negro = precios.get("Negro") if isinstance(precios, dict) else None

            str_azul = "$" + format(precio_azul, ".2f") if precio_azul is not None else "--"
            str_negro = "$" + format(precio_negro, ".2f") if precio_negro is not None else "--"

            if entry.get("error"):
                estado_str = "Error"
            elif (precio_azul is not None and precio_azul <= entry.get("objetivo", PRECIO_OBJETIVO)) or \
                 (precio_negro is not None and precio_negro <= entry.get("objetivo", PRECIO_OBJETIVO)):
                estado_str = "Objetivo!"
            else:
                estado_str = "Esperando"

            tag = "error" if entry.get("error") else ("hit" if estado_str == "Objetivo!" else "normal")

            self._tree.insert("", "end", values=(num, fecha, str_azul, str_negro, estado_str),
                               tags=(tag,))

        # Tag colors
        self._tree.tag_configure("error", foreground=ACCENT_RED)
        self._tree.tag_configure("hit", foreground=ACCENT_GREEN)
        self._tree.tag_configure("normal", foreground=TEXT_SECONDARY)

    def _update_logs(self):
        """Read monitor.log and update textbox."""
        log_file = "monitor.log"
        if not os.path.exists(log_file):
            return
            
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                # Get last 50 lines
                lines = f.readlines()
                text = "".join(lines[-50:])
                
            self._textbox.configure(state="normal")
            self._textbox.delete("1.0", "end")
            self._textbox.insert("1.0", text)
            self._textbox.see("end")
            self._textbox.configure(state="disabled")
        except Exception:
            pass

    # ---- Countdown ----

    def _tick_countdown(self):
        """Update the countdown timer every second."""
        proxima = estado_monitor.get("proxima_revision")
        if proxima:
            try:
                target = datetime.fromisoformat(proxima)
                ahora = datetime.now()
                restante = (target - ahora).total_seconds()

                if restante <= 0:
                    self.card_countdown.set_value("Revisando...", ACCENT_CYAN)
                    self.card_countdown.set_border_glow(ACCENT_CYAN)
                else:
                    h = int(restante // 3600)
                    m = int((restante % 3600) // 60)
                    s = int(restante % 60)
                    parts = []
                    if h > 0:
                        parts.append(str(h) + "h")
                    parts.append(str(m) + "m")
                    parts.append(str(s) + "s")
                    texto = " ".join(parts)

                    # Color based on time remaining
                    if restante <= 60:
                        color = ACCENT_GREEN
                        self.card_countdown.set_border_glow(ACCENT_GREEN)
                    elif restante <= 300:
                        color = ACCENT_AMBER
                        self.card_countdown.set_border_glow(BORDER_AMBER_DIM)
                    else:
                        color = ACCENT_PURPLE
                        self.card_countdown.set_border_glow(BORDER)

                    self.card_countdown.set_value(texto, color)
                    self.card_countdown.set_sub(target.strftime("%H:%M:%S"))

            except ValueError:
                self.card_countdown.set_value("--", TEXT_MUTED)
        else:
            self.card_countdown.set_value("Esperando...", TEXT_MUTED)

        self.after(1000, self._tick_countdown)

    # ---- Cleanup ----

    def _on_close(self):
        """Clean shutdown."""
        estado_monitor["activo"] = False
        self.destroy()


# ============================================================
#  Entry point
# ============================================================
if __name__ == "__main__":
    app = PriceMonitorApp()
    app.mainloop()
